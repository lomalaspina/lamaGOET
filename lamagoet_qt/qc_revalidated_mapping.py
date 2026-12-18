"""Consume an explicit retrospective mapping audit, never invent producer data."""
import hashlib,json,math
from pathlib import Path
from .qc_output import select_log, artifact_hashes

EXTENSIONS=('d12','out','f9','f98','atom-order.json','GRED','GRED.gz','KRED','KRED.gz','XML','XML.gz')

def read_revalidated_mapping(archive,stem,old,sha):
    if old.get('status')!='ordering_not_certified_fresh_scf_required' or old.get('ordered_input_sha256') or old.get('output_order'):
        raise ValueError('Archived ordered input hash does not match')
    path=Path(archive)/(stem+'.atom-order-revalidated.json')
    if path.is_symlink() or not path.is_file():
        raise ValueError('Archived atom mapping was not certified; explicit legacy mapping validation is required')
    record=json.loads(path.read_text())
    if not isinstance(record,dict):raise ValueError('Malformed revalidated mapping certificate')
    payload={k:v for k,v in record.items() if k!='payload_sha256'}
    digest=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    if digest!=record.get('payload_sha256'):raise ValueError('Revalidated mapping certificate changed')
    if (record.get('version')!=1 or record.get('status')!='independently_revalidated_archive_mapping'
        or record.get('no_SCF') is not True or record.get('restart_certified') is not False):
        raise ValueError('Unsupported revalidated mapping certificate')
    files={stem+'.'+ext:Path(archive)/(stem+'.'+ext) for ext in EXTENSIONS
           if (Path(archive)/(stem+'.'+ext)).exists() or (Path(archive)/(stem+'.'+ext)).is_symlink()}
    outname=stem+'.out'
    files[outname]=select_log(Path(archive)/outname)
    if any(p.is_symlink() or not p.is_file() or not p.stat().st_size for p in files.values()):
        raise ValueError('Nonregular revalidated archive artifact')
    if record.get('archive_artifact_sha256')!=artifact_hashes(files,sha):
        raise ValueError('Revalidated archive artifacts changed')
    if record.get('ordered_input_sha256')!=sha(files[stem+'.d12']):
        raise ValueError('Revalidated ordered input hash does not match')
    try:
        binding=record['binary_formatted_output_binding'];gred=record['GRED_geometry']
        metrics=[binding['maximum_ordered_periodic_geometry_error_A'],
                 gred['ordered_cartesian_error_A'],gred['lattice_error_A']]
        valid=(binding['formatted_wavefunction_sha256']==sha(files[stem+'.f98'])
               and math.isfinite(binding['energy_Ha'])
               and all(math.isfinite(v) and 0<=v<2e-9 for v in metrics)
               and gred['finite_density'] is True and gred['spin'] in (1,2)
               and gred['atoms']>0 and gred['basis']>0
               and any(stem+'.'+ext in files for ext in ('GRED','GRED.gz')))
    except (KeyError,TypeError,ValueError):valid=False
    if not valid:raise ValueError('Revalidated mapping lacks passing wavefunction/GRED checks')
    return record,path
