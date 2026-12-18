"""Exact XYZ + recorded CLI/dependency reuse for ordinary restricted OCC HAR."""
from pathlib import Path
from .qc_output import artifact_hashes, read_log, select_log
import json
import re
from . import qc_gaussian_archive as molecular
from .qc_archive_restart import safe_job,sha
from lamagoet_tools.occ_archive_contract import current_input,regular
from lamagoet_tools.crystal_geometry import ELEMENTS


def geometry(path):
    rows=Path(path).read_text().splitlines()
    if len(rows)<3:raise ValueError('Truncated OCC XYZ')
    n=int(rows[0]);atoms=[]
    if n<1 or len(rows[2:])<n or any(x.strip() for x in rows[2+n:]):raise ValueError('Wrong OCC XYZ atom count')
    for row in rows[2:2+n]:
        fields=row.split()
        if len(fields)!=4:raise ValueError('Unsupported OCC XYZ row')
        m=re.fullmatch(r'([A-Z][a-z]?)(?:\d+[A-Za-z0-9_]*)?',fields[0])
        if not m or m[1] not in ELEMENTS[1:]:raise ValueError('Unsupported OCC atomic label')
        atoms.append((ELEMENTS.index(m[1]),tuple(molecular.numeric(x) for x in fields[1:])))
    return atoms


def validate_outputs(xyz,out,fchk,settings):
    if settings.get('schema')!='lamagoet-occ-input-v1':raise ValueError('Missing OCC CLI/dependency evidence')
    if settings['input_files']!={'xyz':sha(xyz)}:raise ValueError('Changed XYZ or embedded-charge input unsupported')
    charge=molecular.numeric(settings['charge'])
    if charge!=int(charge) or settings['multiplicity']!=1 or settings['unrestricted_option']:
        raise ValueError('OCC archive reuse currently requires a restricted integer-charge singlet')
    if re.search(r'mp2|ccsd|cis|td[a-]?dft|xtb',settings['method'],re.I):raise ValueError('Post-SCF/semiempirical OCC reuse unsupported')
    atoms=geometry(xyz);text=read_log(out)
    if text.count('A job well done')!=1 or len(re.findall(r'^restricted spinorbital SCF energy converged after ',text,re.M))!=1:
        raise ValueError('OCC output lacks one successfully converged restricted SCF')
    if re.search(r'SIGSEGV|SIGABRT|\bNaN\b|SCF.*(?:not converged|failed)|terminated with error',text,re.I):
        raise ValueError('OCC output contains a failure')
    for key,value in [('Method string',settings['method']),('Basis name',settings['basis']),('Shell kind','spherical'),('Net charge',settings['charge']),('Multiplicity','1')]:
        matches=re.findall(r'^'+re.escape(key)+r'\s+([^\n]+)$',text,re.M)
        if len(matches)!=1 or matches[0].strip()!=value:raise ValueError('OCC output setting mismatch: '+key)
    energies=re.findall(r'^total\s+('+molecular.NUMBER+r')\s*$',text,re.M)
    if len(energies)!=1:raise ValueError('Expected one OCC total SCF energy')
    # OCC's FCHK writer has SCF Energy but no Total Energy or Gaussian Route.
    # Keep Gaussian's stricter requirements unchanged in its own adapter.
    wave=molecular.read_fchk(fchk,require_total_energy=False)
    if wave['method'].casefold()!=settings['method'].casefold():raise ValueError('OCC FCHK method mismatch')
    with Path(fchk).open() as stream:
        next(stream);header=next(stream)
    if header[41:].strip().casefold()!=Path(settings['basis']).name.casefold():
        raise ValueError('OCC FCHK basis name mismatch')
    if abs(molecular.numeric(energies[0])-wave['SCF Energy'])>1e-7:raise ValueError('OCC FCHK/output energies disagree')
    if 'Total Energy' in wave and abs(wave['Total Energy']-wave['SCF Energy'])>1e-9:
        raise ValueError('OCC FCHK includes a post-SCF energy')
    if wave['Charge']!=charge or wave['Multiplicity']!=1:raise ValueError('OCC FCHK charge/multiplicity mismatch')
    if wave['Atomic numbers']!=[z for z,_ in atoms]:raise ValueError('OCC FCHK atom identities/order mismatch')
    blocks=re.findall(r"^Geometry '[^\n]*' \(au\)[^\n]*\n(.*?)^Inertia tensor",text,re.M|re.S)
    if len(blocks)!=1:raise ValueError('Missing unique OCC output geometry')
    printed=[]
    for row in blocks[0].splitlines():
        fields=row.split()
        if len(fields)!=4 or fields[0] not in ELEMENTS[1:]:raise ValueError('Malformed OCC output geometry')
        printed.append((ELEMENTS.index(fields[0]),tuple(molecular.numeric(v) for v in fields[1:])))
    if len(printed)!=len(atoms) or any(a[0]!=b[0] or any(abs(x/molecular.BOHR_ANGSTROM-y)>5.1e-7 for x,y in zip(a[1],b[1])) for a,b in zip(atoms,printed)):
        raise ValueError('OCC output geometry does not match XYZ print precision')
    if wave['Number of electrons']!=sum(z for z,_ in atoms)-charge:raise ValueError('OCC electron count/ECP unsupported')
    cart=[v for _,point in atoms for v in point]
    delta=max(abs(a-molecular.BOHR_ANGSTROM*b) for a,b in zip(cart,wave['Current cartesian coordinates']))
    if delta>molecular.GEOMETRY_PRINT_TOLERANCE:raise ValueError('OCC FCHK/XYZ geometry mismatch')
    dims=re.findall(r'^Number of\s+basis functions:\s*(\d+)\s*$',text,re.M)
    if len(dims)!=1 or int(dims[0])!=wave['Number of basis functions']:raise ValueError('OCC output/FCHK basis dimension mismatch')
    dimension=0
    for l in wave['Shell types']:
        if l==-1:dimension+=4
        elif l<0:dimension+=2*abs(l)+1
        else:dimension+=(l+1)*(l+2)//2
    if dimension!=wave['Number of basis functions']:raise ValueError('OCC FCHK shell/basis dimension mismatch')
    if any(k in wave['array_counts'] for k in ('Beta MO coefficients','Spin SCF Density')):
        raise ValueError('Unexpected unrestricted OCC wavefunction')
    return dict(energy=wave['SCF Energy'],atoms=len(atoms),electrons=wave['Number of electrons'],
                multiplicity=1,basis_functions=dimension,geometry_max_A=delta)


def inspect_archive(archive,job,generated_input):
    safe_job(job);archive=Path(archive)
    match=re.fullmatch(r'(\d+)\.OCC\.cycle\.'+re.escape(job),archive.name)
    if not match or archive.is_symlink() or not archive.is_dir():raise ValueError('Not a regular OCC cycle archive')
    cycle=int(match[1]);stem=f'{cycle}.{job}'
    files={ext:regular(select_log(archive/(stem+'.out')) if ext=='out' else archive/(stem+'.'+ext)) for ext in ('xyz','out','fchk','occ-archive.json')}
    before=artifact_hashes(files,sha)
    receipt=json.loads(files['occ-archive.json'].read_text());settings=current_input(generated_input)
    if receipt.get('schema')!='lamagoet-occ-output-v1':raise ValueError('Unknown OCC archive receipt')
    if receipt.get('status')!='validated_completed_SCF_with_unchanged_dependencies' or receipt.get('exit_code')!=0:
        raise ValueError('OCC archive lacks successful producer evidence')
    if receipt.get('input')!=settings:raise ValueError('OCC XYZ/CLI/executable/dependencies differ')
    if receipt.get('archived_files_sha256')!={k:before[k] for k in ('xyz','out','fchk')}:
        raise ValueError('OCC archived artifacts changed')
    validation=validate_outputs(files['xyz'],files['out'],files['fchk'],settings)
    if before!=artifact_hashes(files,sha):raise ValueError('OCC archive changed while inspecting')
    return dict(program='OCC',cycle=cycle,archive=str(archive.resolve()),files=files,hashes=before,**validation)


def main():return molecular.main('OCC',inspect_archive)
if __name__=='__main__':raise SystemExit(main())
