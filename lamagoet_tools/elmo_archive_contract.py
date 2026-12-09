"""Producer-bound ELMO transfer evidence, not an SCF convergence certificate.

Initial generated PDB mode only. No retrospective certification from today's
libraries, GAMESS overlaps, custom residues, XYZ updates or external inputs.
"""
from pathlib import Path
import argparse
import json
import os
import re
import shutil
from .occ_archive_contract import sha


def regular(path):
    p=Path(path)
    if p.is_symlink() or not p.is_file() or not p.stat().st_size:
        raise ValueError('Missing/nonregular ELMO artifact: '+str(p))
    return p


def parse_input(path):
    text=regular(path).read_text()
    sections=list(re.finditer(r'\$INPUT_(METHOD|STRUCTURE)\b(.*?)\$END',text,re.I|re.S))
    if [m[1].upper() for m in sections]!=['METHOD','STRUCTURE'] or re.sub(r'\$INPUT_(?:METHOD|STRUCTURE)\b.*?\$END','',text,flags=re.I|re.S).strip():
        raise ValueError('ELMO reuse requires exactly the two generated namelists')
    groups={}
    for section in sections:
        pairs={};body=section[2];end=0
        for m in re.finditer(r"([A-Za-z][A-Za-z0-9_]*)\s*=\s*('[^'\r\n]*'|\.[A-Za-z]+\.|[+-]?\d+(?:\.\d+)?)",body):
            if body[end:m.start()].strip(' \t\r\n,'):raise ValueError('Unsupported ELMO namelist text')
            key=m[1].lower()
            if key in pairs:raise ValueError('Duplicate ELMO setting: '+key)
            pairs[key]=m[2];end=m.end()
        if body[end:].strip(' \t\r\n,'):raise ValueError('Unsupported ELMO namelist suffix')
        groups[section[1].lower()]=pairs
    method=groups['method'];structure=groups['structure']
    if set(method)!={'job_title','basis_set','iprint_level','ncpus','alloc_mem','bset_path','lib_path','nci'}:
        raise ValueError('Only generated initial PDB-mode ELMO settings are certified')
    if set(structure)!={'pdb_file','ntail','max_atail','max_frtail','nssbond'}:
        raise ValueError('Only generated standard-residue ELMO inputs are certified')
    if method['nci'].lower()!='.true.' or method['iprint_level']!='1' or any(int(structure[k])!=0 for k in ('ntail','nssbond')):
        raise ValueError('Custom residues, disulfides or incomplete ELMO density output unsupported')
    for k in ('ncpus','alloc_mem'):
        if float(method[k])<=0:raise ValueError('Invalid ELMO resource value')
    for k in ('job_title','basis_set','bset_path','lib_path'):
        if not method[k].startswith("'") or not method[k][1:-1]:raise ValueError('Invalid ELMO string setting')
    if not structure['pdb_file'].startswith("'"):raise ValueError('Invalid ELMO PDB filename')
    return groups


def tree_hashes(root):
    root=Path(root)
    if root.is_symlink() or not root.is_dir():raise ValueError('Nonregular ELMO dependency directory')
    found={}
    for p in sorted(root.rglob('*')):
        if p.is_symlink():raise ValueError('Symlinked ELMO library dependency unsupported')
        if p.is_file():found[str(p.relative_to(root))]=sha(p)
    if not found:raise ValueError('Empty ELMO dependency directory')
    return found


def contract(input_file,executable,charge='0',multiplicity='1'):
    inp=regular(input_file);groups=parse_input(inp);method=groups['method'];structure=groups['structure']
    binary=Path(shutil.which(executable) or executable).resolve(strict=True)
    if not binary.is_file() or not os.access(binary,os.X_OK):raise ValueError('ELMO executable unavailable')
    if float(charge)!=int(charge) or int(multiplicity)!=1:raise ValueError('ELMO reuse requires an integer-charge singlet')
    def resolve(value):
        path=Path(value[1:-1]);return path if path.is_absolute() else inp.parent/path
    pdb=regular(resolve(structure['pdb_file']))
    from lamagoet_qt.qc_elmo_archive import pdb_geometry
    atoms=pdb_geometry(pdb)
    basis=resolve(method['bset_path'])/'BASIS-SETS'
    libraries=resolve(method['lib_path'])/'LIBRARIES'
    canonical=json.loads(json.dumps(groups))
    canonical['method']['bset_path']='<bound-basis-tree>'
    canonical['method']['lib_path']='<bound-library-tree>'
    canonical['structure']['pdb_file']='<bound-pdb>'
    return dict(schema='lamagoet-elmo-input-v1',program='elmodb',parameters=canonical,
                executable_sha256=sha(binary),pdb_sha256=sha(pdb),atoms=atoms,
                charge=int(charge),multiplicity=1,
                basis_files=tree_hashes(basis),library_files=tree_hashes(libraries))


def capture(path,**sources):
    p=Path(path)
    if p.exists() or p.is_symlink():raise ValueError('ELMO snapshot already exists')
    sources['input_file']=str(Path(sources['input_file']).absolute())
    sources['executable']=str(Path(shutil.which(sources['executable']) or sources['executable']).resolve(strict=True))
    record=dict(schema='lamagoet-elmo-snapshot-v1',sources=sources,input=contract(**sources))
    with p.open('x') as f:f.write(json.dumps(record,indent=2)+'\n')
    return record


def current_input(path):
    record=json.loads(regular(path).read_text())
    if record.get('schema')!='lamagoet-elmo-snapshot-v1':raise ValueError('Unknown ELMO input snapshot')
    if contract(**record['sources'])!=record['input']:raise ValueError('ELMO input/dependencies changed since capture')
    return record['input']


def archive(snapshot,input_file,pdb_file,output_file,fchk_file,destination,exit_code):
    if int(exit_code)!=0:raise ValueError('ELMO process did not exit successfully')
    s=current_input(snapshot)
    files={k:regular(v) for k,v in dict(inp=input_file,pdb=pdb_file,out=output_file,fchk=fchk_file).items()}
    hashes={k:sha(p) for k,p in files.items()}
    source=json.loads(regular(snapshot).read_text())
    if hashes['inp']!=sha(source['sources']['input_file']) or hashes['pdb']!=s['pdb_sha256']:
        raise ValueError('ELMO archived input differs from captured producer input')
    from lamagoet_qt.qc_elmo_archive import validate_outputs
    validation=validate_outputs(files['pdb'],files['out'],files['fchk'],s)
    if hashes!={k:sha(p) for k,p in files.items()} or current_input(snapshot)!=s:
        raise ValueError('ELMO files/dependencies changed during validation')
    receipt=dict(schema='lamagoet-elmo-output-v1',input=s,input_record_sha256=sha(snapshot),
                 archived_files_sha256=hashes,validation=validation,exit_code=0,
                 status='validated_completed_ELMO_transfer_with_unchanged_dependencies')
    dest=Path(destination)
    if dest.exists() or dest.is_symlink():raise ValueError('ELMO archive receipt already exists')
    with dest.open('x') as f:f.write(json.dumps(receipt,indent=2)+'\n')
    return receipt


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    c=sub.add_parser('capture')
    for k in ('input-file','executable','charge','multiplicity','destination'):c.add_argument('--'+k,required=True)
    a=sub.add_parser('archive')
    for k in ('snapshot','input-file','pdb-file','output-file','fchk-file','destination','exit-code'):a.add_argument('--'+k,required=True)
    args=vars(p.parse_args());action=args.pop('action')
    try:
        if action=='capture':capture(args.pop('destination'),**args)
        else:archive(**args)
    except (ValueError,OSError,KeyError,TypeError) as e:p.exit(2,'ELMO archive evidence unavailable: '+str(e)+'\n')
if __name__=='__main__':main()
