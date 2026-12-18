"""Exact-input completed ORCA wavefunction archive validation and reuse."""
from pathlib import Path
from .qc_output import artifact_hashes, read_log, select_log
import re
from .qc_archive_restart import safe_job, sha
from .qc_gaussian_archive import BOHR_ANGSTROM, ELEMENTS, NUMBER, numeric


def input_geometry(path):
    text=Path(path).read_text()
    if re.search(r'\b(?:xyzfile|pointcharges|moinp|moread|autostart|opt|optfreq|freq|numfreq|md|scan|mp2|ccsd|casscf|nevpt2)\b|\$new_job|["\'@]',text,re.I):
        raise ValueError('External, multiple-job or non-single-point ORCA input unsupported')
    match=list(re.finditer(r'(?im)^\s*\*\s+xyz\s+([-+]?\d+)\s+(\d+)\s*\n([\s\S]*?)^\s*\*\s*$',text))
    if len(match)!=1: raise ValueError('Expected one inline ORCA Cartesian geometry')
    atoms=[]
    for line in match[0][3].splitlines():
        if not line.strip(): continue
        parts=line.split()
        element=re.fullmatch(r'([A-Z][a-z]?)(?:\d+[A-Za-z0-9_]*)?',parts[0])
        if len(parts)!=4 or not element or element[1] not in ELEMENTS[1:]:
            raise ValueError('Unsupported ORCA atom syntax')
        atoms.append((ELEMENTS.index(element[1]),tuple(numeric(x) for x in parts[1:])))
    charge=int(match[0][1]);mult=int(match[0][2])
    if not atoms or mult<1: raise ValueError('Empty geometry or invalid spin')
    return dict(atoms=atoms,charge=charge,multiplicity=mult)


def read_molden(path):
    lines=Path(path).read_text().splitlines()
    if not lines or lines[0].strip().lower()!='[molden format]': raise ValueError('Missing Molden header')
    sections={}
    for i,line in enumerate(lines):
        match=re.match(r'^\s*\[([^]]+)\](.*)$',line)
        if match:
            key=match[1].lower()
            if key in sections: raise ValueError('Duplicate Molden section')
            sections[key]=(i,match[2].strip().lower())
    if not {'atoms','gto','mo'}<=sections.keys(): raise ValueError('Incomplete Molden wavefunction')
    unit=sections['atoms'][1]
    if unit not in ('au','angs'): raise ValueError('Unknown Molden coordinate unit')
    factor=BOHR_ANGSTROM if unit=='au' else 1
    def body(key):
        first=sections[key][0]+1
        last=min([i for i,_ in sections.values() if i>=first]+[len(lines)])
        return [row.strip() for row in lines[first:last] if row.strip()]
    atoms=[]
    for row in body('atoms'):
        parts=row.split()
        if len(parts)!=6 or int(parts[1])!=len(atoms)+1: raise ValueError('Invalid Molden atom row/order')
        z=int(parts[2])
        if z<1 or z>=len(ELEMENTS) or ELEMENTS[z].lower()!=parts[0].lower(): raise ValueError('Invalid Molden element')
        atoms.append((z,tuple(factor*numeric(v) for v in parts[3:])))
    dimensions={'s':1,'p':3,'sp':4,'d':6,'f':10,'g':15}
    if '5d' in sections or '5d7f' in sections: dimensions.update(d=5,f=7)
    if '5d10f' in sections: dimensions.update(d=5,f=10)
    if '7f' in sections: dimensions['f']=7
    if '9g' in sections: dimensions['g']=9
    basis=body('gto');i=0;nb=0;centres=set();active=None
    while i<len(basis):
        parts=basis[i].split();i+=1
        if parts[0].isdigit():
            active=int(parts[0])
            if len(parts)>2 or active<1 or active>len(atoms) or active in centres: raise ValueError('Invalid Molden basis centre')
            centres.add(active);continue
        shell=parts[0].lower()
        if active is None or shell not in dimensions or len(parts) not in (2,3): raise ValueError('Unsupported Molden shell')
        count=int(parts[1])
        if count<1 or i+count>len(basis): raise ValueError('Truncated Molden basis')
        if len(parts)==3 and numeric(parts[2])!=1: raise ValueError('Unsupported scaled Molden shell')
        for primitive in basis[i:i+count]:
            values=[numeric(v) for v in primitive.split()]
            if len(values)!=(3 if shell=='sp' else 2) or values[0]<=0: raise ValueError('Invalid Molden primitive')
        nb+=dimensions[shell];i+=count
    if centres!=set(range(1,len(atoms)+1)): raise ValueError('Missing Molden atom basis')
    orbitals=[];current=None
    def finish():
        if current is None: return
        if not {'energy','spin','occupation','n'}<=current.keys() or current['n']!=nb:
            raise ValueError('Incomplete Molden orbital')
        if current['spin'] not in ('alpha','beta') or not 0<=current['occupation']<=2:
            raise ValueError('Invalid Molden spin/occupation')
        orbitals.append(current.copy())
    for row in body('mo'):
        if row.lower().startswith('sym='):
            finish();current={'n':0};continue
        if current is None: raise ValueError('Missing Molden orbital header')
        match=re.match(r'^(Ene|Spin|Occup)\s*=\s*(\S+)\s*$',row,re.I)
        if match:
            key={'ene':'energy','spin':'spin','occup':'occupation'}[match[1].lower()]
            if key in current: raise ValueError('Duplicate Molden orbital field')
            current[key]=match[2].lower() if key=='spin' else numeric(match[2]);continue
        parts=row.split()
        if len(parts)!=2 or int(parts[0])!=current['n']+1: raise ValueError('Incomplete/out-of-order MO coefficients')
        numeric(parts[1]);current['n']+=1
    finish()
    if not orbitals or nb<1: raise ValueError('Empty Molden basis/orbitals')
    return dict(atoms=atoms,basis_functions=nb,orbitals=orbitals)


def inspect_archive(archive,job,generated_input):
    safe_job(job);archive=Path(archive)
    match=re.fullmatch(r'(\d+)\.Orca\.cycle\.'+re.escape(job),archive.name)
    if not match or archive.is_symlink() or not archive.is_dir(): raise ValueError('Not a regular ORCA cycle archive')
    if any((archive/name).exists() for name in ('REUSE_TRANSACTION_PENDING','FAILED_REUSE_TRANSACTION')):
        raise ValueError('Incomplete previous reuse transaction')
    cycle=int(match[1]);stem=f'{cycle}.{job}'
    files={ext:archive/(stem+'.'+ext) for ext in ('inp','out','molden.input')}
    files['out']=select_log(files['out'])
    for p in files.values():
        if p.is_symlink() or not p.is_file() or not p.stat().st_size: raise ValueError('Missing/nonregular ORCA artifact')
    before=artifact_hashes(files,sha)
    if files['inp'].read_bytes()!=Path(generated_input).read_bytes(): raise ValueError('Generated input is not byte-identical')
    geometry=input_geometry(generated_input);output=read_log(files['out'],errors='replace')
    if output.count('ORCA TERMINATED NORMALLY')!=1 or re.search(r'SCF NOT CONVERGED|SCF did not converge|error termination|SIGSEGV|\bNaN\b',output,re.I):
        raise ValueError('ORCA did not finish successfully')
    if len(re.findall(r'SCF CONVERGED AFTER\s+\d+\s+CYCLES',output))!=1:
        raise ValueError('Expected one explicitly converged ORCA SCF')
    echo=re.findall(r'(?m)^\|\s*\d+> ?(.*)$',output)
    if echo and echo[-1].strip()=='****END OF INPUT****': echo.pop()
    if [x.rstrip() for x in echo]!=files['inp'].read_text().splitlines():
        if [x.strip() for x in echo if x.strip()]!=[x.strip() for x in files['inp'].read_text().splitlines() if x.strip()]:
            raise ValueError('Output echoed input does not match archive input')
    wave=read_molden(files['molden.input'])
    if [z for z,_ in geometry['atoms']]!=[z for z,_ in wave['atoms']]: raise ValueError('Molden atom order/elements disagree')
    discrepancy=max(abs(x-y) for (_,a),(_,b) in zip(geometry['atoms'],wave['atoms']) for x,y in zip(a,b))
    if discrepancy>1e-6: raise ValueError('Molden geometry disagrees with input')
    nb=wave['basis_functions']
    dimensions=re.findall(r'Number of basis functions\s*\.\.\.\s*(\d+)',output)
    if not dimensions or any(int(x)!=nb for x in dimensions): raise ValueError('Output/Molden basis sizes disagree')
    for label,pattern in [('charge',r'Total Charge\s+Charge\s+\.+\s*([-+]?\d+)'),('multiplicity',r'Multiplicity\s+Mult\s+\.+\s*(\d+)')]:
        values=re.findall(pattern,output)
        if not values or any(int(v)!=geometry[label] for v in values): raise ValueError('Output '+label+' disagrees')
    energies=re.findall(r'FINAL SINGLE POINT ENERGY\s+('+NUMBER+')',output)
    if len(energies)!=1: raise ValueError('Missing/multiple final energies')
    final=output[output.rindex('SCF CONVERGED AFTER'):]
    if final.count('ORBITAL ENERGIES')!=1: raise ValueError('Missing/ambiguous final orbital table')
    table=final.split('ORBITAL ENERGIES',1)[1].split('MOLECULAR ORBITALS',1)[0]
    reported=[];spin='alpha';index=0
    for line in table.splitlines():
        if 'SPIN DOWN ORBITALS' in line: spin='beta';index=0
        row=re.fullmatch(r'\s*(\d+)\s+('+NUMBER+r')\s+('+NUMBER+r')\s+('+NUMBER+r')\s*',line)
        if row:
            if int(row[1])!=index: raise ValueError('Nonsequential output orbital table')
            reported.append((spin,numeric(row[2]),numeric(row[3])));index+=1
    if len(reported)!=len(wave['orbitals']): raise ValueError('Output and Molden orbital counts disagree')
    for (spin,occ,energy),orbital in zip(reported,wave['orbitals']):
        if spin!=orbital['spin'] or abs(occ-orbital['occupation'])>5.1e-5 or abs(energy-orbital['energy'])>5.1e-7:
            raise ValueError('Output and Molden orbital energy/occupation/spin disagree')
    nels=re.findall(r'Number of Electrons\s+NEL\s+\.+\s*(\d+)',output)
    electrons=sum(o['occupation'] for o in wave['orbitals'])
    if not nels or any(abs(electrons-int(n))>1e-5 for n in nels): raise ValueError('Molden electron count disagrees')
    has_beta=any(o['spin']=='beta' for o in wave['orbitals'])
    if has_beta:
        if any(o['occupation']>1 for o in wave['orbitals']): raise ValueError('Invalid unrestricted orbital occupancy')
        spin=sum(o['occupation']*(1 if o['spin']=='alpha' else -1) for o in wave['orbitals'])
    else:
        if any(min(abs(o['occupation']-n) for n in (0,1,2))>1e-6 for o in wave['orbitals']):
            raise ValueError('Fractional restricted occupations unsupported')
        spin=sum(1 for o in wave['orbitals'] if abs(o['occupation']-1)<1e-6)
    if abs(spin-geometry['multiplicity']+1)>1e-5: raise ValueError('Molden spin populations disagree')
    if before!=artifact_hashes(files,sha): raise ValueError('Archive changed during inspection')
    return dict(program='Orca',cycle=cycle,archive=str(archive.resolve()),files=files,hashes=before,
                atoms=len(wave['atoms']),basis_functions=nb,electrons=electrons,
                energy=numeric(energies[0]),geometry_max_A=discrepancy)


def main():
    from .qc_gaussian_archive import main as molecular_main
    return molecular_main('Orca',inspect_archive)


if __name__=='__main__':raise SystemExit(main())
