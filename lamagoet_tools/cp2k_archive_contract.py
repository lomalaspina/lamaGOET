"""Producer evidence for the generated restricted native CP2K ENERGY deck.

Only dependency path relocation is normalized. Included bytes, external basis,
executable and every other input byte remain part of the identity. This is not
a general CP2K preprocessor and never upgrades old archives retrospectively.
"""
from pathlib import Path
import argparse
import json
import os
import re
import shlex
import shutil

from lamagoet_qt.qc_archive_restart import sha
from lamagoet_tools.crystal_geometry import ELEMENTS


def regular(path, empty=False):
    path=Path(path)
    if path.is_symlink() or not path.is_file() or (not empty and not path.stat().st_size):
        raise ValueError('Missing/nonregular CP2K artifact: '+str(path))
    return path


def numeric(value):
    import math
    number=float(value.replace('D','E').replace('d','e'))
    if not math.isfinite(number):raise ValueError('Nonfinite CP2K value')
    return number


def subsystem(text):
    """Read only the converter's explicit all-electron periodic cell form."""
    stack=[];cell={};atoms=[];kinds={};scaled=False;periodic=False
    for raw in text.splitlines():
        fields=raw.split('!',1)[0].split()
        if not fields:continue
        key=fields[0].upper();args=fields[1:]
        if key=='&END':
            if not stack or args!=[stack[-1][0]]:raise ValueError('Malformed CP2K subsystem section')
            stack.pop();continue
        if key.startswith('&'):
            section=key[1:]
            if (not stack and section!='SUBSYS') or (stack and stack[-1][0]!='SUBSYS'):
                raise ValueError('Unsupported nested CP2K subsystem')
            if section not in ('SUBSYS','CELL','COORD','KIND'):raise ValueError('Unsupported subsystem section')
            if section=='KIND':
                if len(args)!=1 or args[0] in kinds:raise ValueError('Invalid CP2K KIND')
                kinds[args[0]]={}
            elif args:raise ValueError('Unsupported subsystem arguments')
            stack.append((section,args[0] if args else ''));continue
        if not stack:raise ValueError('CP2K subsystem data outside section')
        section,label=stack[-1]
        if section=='CELL':
            if key in ('A','B','C') and len(args)==3 and key not in cell:cell[key]=list(map(numeric,args))
            elif key=='PERIODIC' and args==['XYZ'] and not periodic:periodic=True
            else:raise ValueError('Unsupported or duplicate CP2K cell keyword')
        elif section=='COORD':
            if key=='SCALED' and args==['T'] and not scaled:scaled=True
            elif len(args)==3:atoms.append((fields[0],list(map(numeric,args))))
            else:raise ValueError('Unsupported CP2K coordinate row')
        elif section=='KIND':
            if key not in ('ELEMENT','BASIS_SET','POTENTIAL') or len(args)!=1 or key in kinds[label]:
                raise ValueError('Unsupported CP2K KIND keyword')
            kinds[label][key]=args[0]
        else:raise ValueError('Unsupported CP2K subsystem keyword')
    if stack or set(cell)!={'A','B','C'} or not scaled or not periodic or not atoms:
        raise ValueError('Incomplete explicit CP2K periodic subsystem')
    for kind in kinds.values():
        if set(kind)!={'ELEMENT','BASIS_SET','POTENTIAL'} or kind['POTENTIAL']!='ALL' or kind['ELEMENT'] not in ELEMENTS[1:]:
            raise ValueError('CP2K archive reuse requires explicit all-electron KINDs')
    if any(a not in kinds for a,_ in atoms):raise ValueError('Missing CP2K atom KIND')
    return dict(cell_A=[cell[a] for a in 'ABC'],atoms=[dict(element=kinds[a]['ELEMENT'],fractional=f) for a,f in atoms])


def contract(input_path, executable):
    path=regular(input_path);text=path.read_text();lines=text.splitlines(keepends=True)
    binary=Path(shutil.which(executable) or executable).resolve(strict=True)
    if not binary.is_file() or not os.access(binary,os.X_OK):raise ValueError('CP2K executable unavailable')
    if not text.startswith('! Generated directly by instalation_July19/lamaGOET.sh\n'):
        raise ValueError('Only the generated lamaGOET CP2K deck is supported')
    deps={};normalized=[]
    for raw in lines:
        fields=shlex.split(raw,comments=True)
        if not fields or fields[0].startswith('!'):normalized.append(raw);continue
        key=fields[0].upper()
        if key in ('@INCLUDE','BASIS_SET_FILE_NAME'):
            if len(fields)!=2 or key in deps:raise ValueError('Ambiguous CP2K dependency')
            dependency=Path(fields[1])
            if not dependency.is_absolute():dependency=path.parent/dependency
            dependency=regular(dependency)
            deps[key]=dict(sha256=sha(dependency),path=str(dependency.absolute()))
            normalized.append(re.sub(re.escape(fields[1]),'<'+key+'>',raw));continue
        if key.startswith('@') or '${' in raw or '_FILE' in key or 'FILENAME' in key and key!='FILENAME':
            raise ValueError('Unbound CP2K input dependency/preprocessor instruction')
        normalized.append(raw)
    if set(deps)!={'@INCLUDE','BASIS_SET_FILE_NAME'}:raise ValueError('Missing CP2K dependencies')
    def one(key):
        values=re.findall(r'^\s*'+re.escape(key)+r'\s+([^!\n]+)',text,re.M)
        if len(values)!=1:raise ValueError('Expected one CP2K '+key)
        return values[0].strip()
    if one('RUN_TYPE')!='ENERGY' or one('SCF_GUESS')!='ATOMIC' or one('MULTIPLICITY')!='1' or re.search(r'^\s*UKS\b',text,re.M):
        raise ValueError('CP2K reuse currently requires restricted atomic-start ENERGY')
    charge=numeric(one('CHARGE'))
    if charge!=int(charge):raise ValueError('Noninteger CP2K charge unsupported')
    project=one('PROJECT')
    if one('AO_EXPORT_TYPE')!='GTO_BASIS' or one('UNIT')!='BOHR':raise ValueError('Native CP2K MO_KP export required')
    for kind in ('P','S','KS'):
        blocks=re.findall(r'&'+kind+r'_CSR_WRITE ON\s*\n(.*?)&END '+kind+r'_CSR_WRITE',text,re.S)
        expected='REAL_SPACE T BINARY F UPPER_TRIANGULAR F THRESHOLD 0.0 FILENAME ./native COMMON_ITERATION_LEVELS 100 ADD_LAST NO'
        if len(blocks)!=1 or ' '.join(blocks[0].split())!=expected:raise ValueError('Complete native CP2K CSR print contract required')
    subpath=Path(deps['@INCLUDE']['path']);subtext=subpath.read_text()
    if '@' in subtext or '$' in subtext:raise ValueError('Nested CP2K dependencies unsupported')
    geom=subsystem(subtext)
    return dict(schema='lamagoet-cp2k-input-v1',executable_sha256=sha(binary),
                deck=''.join(normalized),subsystem_sha256=deps['@INCLUDE']['sha256'],
                basis_sha256=deps['BASIS_SET_FILE_NAME']['sha256'],project=project,
                charge=int(charge),multiplicity=1,geometry=geom)


def capture(destination,input_path,executable):
    record=dict(schema='lamagoet-cp2k-snapshot-v1',sources=dict(input_path=str(Path(input_path).absolute()),executable=str(Path(executable).resolve())),
                input=contract(input_path,executable))
    with Path(destination).open('x') as f:json.dump(record,f,indent=2);f.write('\n')
    return record


def current_input(snapshot):
    record=json.loads(regular(snapshot).read_text())
    if record.get('schema')!='lamagoet-cp2k-snapshot-v1':raise ValueError('Unknown CP2K input snapshot')
    if contract(**record['sources'])!=record['input']:raise ValueError('CP2K input/dependencies changed since capture')
    return record['input']


def archive(snapshot,output,mokp,destination,exit_code):
    if int(exit_code)!=0:raise ValueError('CP2K did not exit successfully')
    from lamagoet_qt.qc_cp2k_archive import validate_outputs,artifact_files
    settings=current_input(snapshot)
    files=artifact_files(Path(output),Path(mokp));before={k:sha(v) for k,v in files.items()}
    validation=validate_outputs(output,mokp,settings)
    if before!={k:sha(v) for k,v in artifact_files(Path(output),Path(mokp)).items()} or current_input(snapshot)!=settings:
        raise ValueError('CP2K artifacts/dependencies changed during certification')
    record=dict(schema='lamagoet-cp2k-output-v1',input=settings,files=before,
                raw_input_sha256=sha(json.loads(Path(snapshot).read_text())['sources']['input_path']),
                subsystem_sha256=settings['subsystem_sha256'],
                output_name=Path(output).name,mokp_name=Path(mokp).name,
                exit_code=0,status='validated_completed_SCF_with_unchanged_dependencies',validation=validation)
    with Path(destination).open('x') as f:json.dump(record,f,indent=2);f.write('\n')
    return record


def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='action',required=True)
    c=s.add_parser('capture')
    for name in ('destination','input-path','executable'):c.add_argument('--'+name,required=True)
    a=s.add_parser('archive')
    for name in ('snapshot','output','mokp','destination','exit-code'):a.add_argument('--'+name,required=True)
    args=vars(p.parse_args());action=args.pop('action')
    try:globals()[action](**args)
    except (ValueError,OSError,KeyError,TypeError) as exc:p.exit(2,'CP2K archive evidence unavailable: '+str(exc)+'\n')


if __name__=='__main__':main()
