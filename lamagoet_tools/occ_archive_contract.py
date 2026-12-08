"""Record OCC's actual CLI/dependencies and bind completed artifacts.

Old XYZ-only archives are not upgraded from current basis files. This helper
never runs OCC or modifies dependencies.
"""
from pathlib import Path
import argparse
import hashlib
import json
import os
import shutil
import tempfile


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''): h.update(block)
    return h.hexdigest()


def regular(path):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError('Missing/nonregular OCC input dependency: '+str(path))
    return path


def contract(executable, xyz, method, basis, charge, multiplicity, data_directory, point_charges=None):
    binary=shutil.which(executable) or executable
    binary=Path(binary).resolve(strict=True)
    if not binary.is_file() or not os.access(binary,os.X_OK): raise ValueError('OCC executable unavailable')
    xyz=regular(xyz);data=Path(data_directory).resolve(strict=True)
    if not (data/'basis').is_dir(): raise ValueError('Explicit OCC data/basis directory required')
    dependencies={}
    # Include the whole small data tree: auxiliary bases, method definitions,
    # dispersion data, etc. Never traverse a symlink into unrelated storage.
    for path in sorted(data.rglob('*')):
        if path.is_symlink(): raise ValueError('Symlinked OCC data dependency unsupported')
        if path.is_file(): dependencies[str(path.relative_to(data))]=sha(path)
    if not dependencies: raise ValueError('Empty OCC data dependency set')
    basis_file=Path(basis)
    if basis_file.exists(): dependencies['external-basis']=sha(regular(basis_file))
    elif '/' in basis or '\\' in basis or basis.lower().endswith('.json'):
        raise ValueError('Specified external OCC basis is missing')
    inputs={'xyz':sha(xyz)}
    if point_charges: inputs['point-charges']=sha(regular(point_charges))
    if int(multiplicity)<1 or not method.strip() or not basis.strip(): raise ValueError('Invalid OCC settings')
    # Match the existing runner's actual options, including not passing -u.
    # This provenance feature must not change restricted/unrestricted physics.
    return dict(schema='lamagoet-occ-input-v1',program='OCC',executable_sha256=sha(binary),
                method=str(method),basis=str(basis),charge=str(charge),multiplicity=int(multiplicity),
                spherical=True,output_format='fchk',unrestricted_option=False,
                input_files=inputs,data_files=dependencies)


def write_input(path, **kwargs):
    output=Path(path)
    if output.is_symlink() or (output.exists() and (not output.is_file() or output.stat().st_size)):
        raise ValueError('OCC input-record target already contains evidence')
    record=dict(schema='lamagoet-occ-snapshot-v1',input=contract(**kwargs),sources=kwargs)
    with tempfile.NamedTemporaryFile(dir=output.parent,mode='w',delete=False) as f:
        temporary=Path(f.name);json.dump(record,f,sort_keys=True,indent=2);f.write('\n')
    try:os.replace(temporary,output)
    finally:temporary.unlink(missing_ok=True)
    return record


def current_input(path):
    snapshot=json.loads(regular(path).read_text())
    if snapshot.get('schema')!='lamagoet-occ-snapshot-v1': raise ValueError('Unknown OCC input snapshot')
    if contract(**snapshot['sources'])!=snapshot['input']:
        raise ValueError('OCC input/dependencies changed since capture')
    return snapshot['input']


def archive(input_record, archived_xyz, archived_output, archived_fchk, destination, exit_code):
    if int(exit_code)!=0: raise ValueError('OCC process did not exit successfully')
    source=regular(input_record);settings=current_input(source)
    xyz=regular(archived_xyz);out=regular(archived_output);wave=regular(archived_fchk)
    from lamagoet_qt.qc_occ_archive import validate_outputs
    before=dict(xyz=sha(xyz),out=sha(out),fchk=sha(wave))
    validation=validate_outputs(xyz,out,wave,settings)
    if before!=dict(xyz=sha(xyz),out=sha(out),fchk=sha(wave)):
        raise ValueError('OCC artifacts changed during archive validation')
    if current_input(source)!=settings: raise ValueError('OCC dependencies changed during validation')
    dest=Path(destination)
    if dest.exists() or dest.is_symlink(): raise ValueError('OCC archive evidence already exists; never overwrite')
    receipt=dict(schema='lamagoet-occ-output-v1',input=settings,input_record_sha256=sha(source),
                 archived_files_sha256=before,validation=validation,exit_code=0,
                 status='validated_completed_SCF_with_unchanged_dependencies')
    with dest.open('x') as f: f.write(json.dumps(receipt,sort_keys=True,indent=2)+'\n')
    return receipt


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='action',required=True)
    write=sub.add_parser('write')
    for flag in ('executable','xyz','method','basis','charge','multiplicity','data-directory','output'):write.add_argument('--'+flag,required=True)
    write.add_argument('--point-charges')
    complete=sub.add_parser('archive')
    for flag in ('input-record','archived-xyz','archived-output','archived-fchk','destination','exit-code'):complete.add_argument('--'+flag,required=True)
    a=vars(p.parse_args());action=a.pop('action')
    try:
        if action=='write':write_input(a.pop('output'),**a)
        else:archive(**a)
    except (ValueError,OSError,KeyError,TypeError) as exc:p.exit(2,'OCC archive evidence unavailable: '+str(exc)+'\n')


if __name__=='__main__':main()
