"""Restricted standard-residue ELMO transfer validation; no invented SCF energy."""
from pathlib import Path
from .qc_output import artifact_hashes, read_log, select_log
import json
import re
from . import qc_gaussian_archive as molecular
from .qc_archive_restart import safe_job,sha
from lamagoet_tools.elmo_archive_contract import regular,current_input
from lamagoet_tools.crystal_geometry import ELEMENTS

STANDARD_RESIDUES=set('ALA ARG ASN ASP CYS GLN GLU GLY HIS ILE LEU LYS MET PHE PRO SER THR TRP TYR VAL'.split())


def pdb_geometry(path):
    atoms=[];identities=set()
    for row in Path(path).read_text().splitlines():
        if row.startswith(('MODEL ','ENDMDL')):raise ValueError('Multiple-model PDB unsupported for ELMO reuse')
        if not row.startswith(('ATOM  ','HETATM')):continue
        if len(row)<54 or row[16:17].strip() or row[17:20].strip() not in STANDARD_RESIDUES:
            raise ValueError('Only unambiguous standard amino-acid PDB atoms are certified')
        label=row[12:16].strip();symbol=label.lstrip('0123456789')[:1]
        if symbol not in ('H','C','N','O','S'):raise ValueError('Unsupported PDB atomic label')
        if row[76:78].strip() and row[76:78].strip().capitalize()!=symbol:
            raise ValueError('PDB element/label mismatch')
        identity=(row[21:27],label)
        if identity in identities:raise ValueError('Duplicate PDB atom identity')
        identities.add(identity)
        if row[54:60].strip() and molecular.numeric(row[54:60])!=1:raise ValueError('Partial PDB occupancy not certified')
        atoms.append(dict(label=label,z=ELEMENTS.index(symbol),xyz=[molecular.numeric(row[i:i+8]) for i in (30,38,46)]))
    if not atoms:raise ValueError('PDB contains no supported atoms')
    return atoms


def validate_outputs(pdb,out,fchk,settings):
    if settings.get('schema')!='lamagoet-elmo-input-v1':raise ValueError('Missing ELMO producer input evidence')
    atoms=pdb_geometry(pdb)
    if atoms!=settings['atoms'] or sha(pdb)!=settings['pdb_sha256']:raise ValueError('Changed ELMO PDB geometry/identity')
    text=read_log(regular(out))
    if text.count('CONGRATULATIONS: THE ELMO-TRANSFERs ENDED GRACEFULLY!!!')!=1:
        raise ValueError('ELMO output lacks one successful transfer')
    if re.search(r'\bNaN\b|SIGSEGV|SIGABRT|ERROR STOP|STOPPED|(?:^|\n)\s*(?:ERROR|FATAL)\b',text,re.I):
        raise ValueError('ELMO output contains a failure')
    def one(pattern):
        matches=re.findall(pattern,text,re.M)
        if len(matches)!=1:raise ValueError('Missing/ambiguous ELMO output setting: '+pattern)
        return matches[0].strip()
    method=settings['parameters']['method']
    if one(r'^ JOB NAME:\s*([^\n]+)$')!=method['job_title'][1:-1]:raise ValueError('ELMO output job mismatch')
    if one(r'^\s*- Standard basis-set\s*:\s*([^\n]+)$').casefold()!=method['basis_set'][1:-1].casefold():
        raise ValueError('ELMO output basis mismatch')
    for key,wanted in [('Reading XYZ file','NO'),('Reading CIF file','NO'),('Computing overlap integrals','YES'),('Fchk file for NCI analysis','YES')]:
        if one(r'^\s*- '+key+r'\s*:\s*([^\n]+)$')!=wanted:raise ValueError('Unsupported ELMO output mode: '+key)
    wave=molecular.read_fchk(fchk,require_total_energy=False,require_scf_energy=False)
    if wave['method']!='RHF' or wave['Multiplicity']!=1 or wave['Charge']!=settings['charge']:
        raise ValueError('ELMO FCHK charge/spin/method mismatch')
    if any(x in wave['array_counts'] for x in ('Beta MO coefficients','Spin SCF Density')):
        raise ValueError('Unexpected ELMO spin-channel data')
    if wave['Atomic numbers']!=[a['z'] for a in atoms]:raise ValueError('ELMO FCHK atom identities/order mismatch')
    delta=max(abs(a-b*molecular.BOHR_ANGSTROM) for a,b in zip([v for a in atoms for v in a['xyz']],wave['Current cartesian coordinates']))
    if delta>molecular.GEOMETRY_PRINT_TOLERANCE:raise ValueError('ELMO FCHK/PDB geometry mismatch')
    electrons=sum(a['z'] for a in atoms)-settings['charge']
    if wave['Number of electrons']!=electrons or abs(molecular.numeric(one(r'^ NUMBER OF ELECTRONS\s*:\s*([^\n]+)$'))-electrons)>1e-7:
        raise ValueError('ELMO transferred electron count mismatch')
    if int(one(r'^\s*- Global charge of the system\s*:\s*([^\n]+)$'))!=settings['charge']:
        raise ValueError('ELMO output charge mismatch')
    if int(one(r'^\s*- Total number of basis functions:\s*(\d+)\s*$'))!=wave['Number of basis functions']:
        raise ValueError('ELMO output/FCHK basis dimension mismatch')
    rows=re.findall(r'^\s*(\d+)\s+(\S+)\s+([HCNOS])\s+('+molecular.NUMBER+r')\s+('+molecular.NUMBER+r')\s+('+molecular.NUMBER+r')\s*$',text,re.M)
    if len(rows)!=len(atoms):raise ValueError('Missing unique ELMO output geometry')
    for i,(row,atom) in enumerate(zip(rows,atoms),1):
        if int(row[0])!=i or row[1]!=atom['label'] or ELEMENTS.index(row[2])!=atom['z'] or any(abs(molecular.numeric(v)-x)>5.1e-7 for v,x in zip(row[3:],atom['xyz'])):
            raise ValueError('ELMO output geometry/identity differs from PDB')
    dimension=sum(4 if l==-1 else 2*abs(l)+1 if l<0 else (l+1)*(l+2)//2 for l in wave['Shell types'])
    if dimension!=wave['Number of basis functions']:raise ValueError('ELMO FCHK shell dimension mismatch')
    return dict(atoms=len(atoms),electrons=electrons,basis_functions=dimension,geometry_max_A=delta,
                energy=None,energy_status='not_applicable_ELMO_transfer_is_not_an_SCF')


def inspect_archive(archive,job,generated_input):
    safe_job(job);archive=Path(archive)
    match=re.fullmatch(r'(\d+)\.elmodb\.cycle\.'+re.escape(job),archive.name)
    if not match or archive.is_symlink() or not archive.is_dir():raise ValueError('Not a regular ELMO archive')
    cycle=int(match[1]);stem=f'{cycle}.{job}'
    files={k:regular(select_log(archive/(stem+'.'+ext)) if k=='out' else archive/(stem+'.'+ext)) for k,ext in dict(inp='elmodb.inp',out='elmodb.out',fchk='elmodb.fchk',pdb='elmodb.pdb',receipt='elmo-archive.json').items()}
    before=artifact_hashes(files,sha);settings=current_input(generated_input)
    receipt=json.loads(files['receipt'].read_text())
    if receipt.get('schema')!='lamagoet-elmo-output-v1' or receipt.get('status')!='validated_completed_ELMO_transfer_with_unchanged_dependencies' or receipt.get('exit_code')!=0:
        raise ValueError('Missing successful ELMO producer evidence')
    if receipt.get('input')!=settings:raise ValueError('ELMO input/library/executable differs')
    if receipt.get('archived_files_sha256')!={k:v for k,v in before.items() if k!='receipt'}:
        raise ValueError('ELMO archived artifacts changed')
    valid=validate_outputs(files['pdb'],files['out'],files['fchk'],settings)
    if before!=artifact_hashes(files,sha):raise ValueError('ELMO artifacts changed during inspection')
    return dict(program='elmodb',cycle=cycle,archive=str(archive.resolve()),files=files,hashes=before,**valid)


def main():return molecular.main('elmodb',inspect_archive)
if __name__=='__main__':raise SystemExit(main())
