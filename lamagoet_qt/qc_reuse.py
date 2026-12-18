"""Fail-closed reuse of a completed first CRYSTAL23/GRED calculation.

This is not GUESSP and never reorders a density matrix. A new job's generated
ordered input must match the archived calculation, including basis and SCF
settings. Only the initial single point/properties are skipped.
"""
from pathlib import Path
from .qc_output import select_log, read_log, copy_artifact, artifact_hashes
import argparse
import gzip
import hashlib
import json
import re
import shutil
from .job_options import load_job_options
from lamagoet_tools.crystal_geometry import identify, digest


def validate_options(options, destination=None):
    source = str(options.get('QC_REUSE_DIRECTORY', '')).strip()
    if not source: return None
    if options.get('SCFCALCPROG') != 'Crystal14':
        raise ValueError('Completed-QC reuse currently supports Crystal23 GRED only; other backends are not yet validated')
    if options.get('CRYSTAL_DENSITY_INTERFACE', 'gred') != 'gred':
        raise ValueError('Completed-QC reuse requires the native GRED density interface')
    for flag in ('ONLYIAMTONTO','IAMTONTO','SCCHARGES','COMPLETESTRUCT','EXPLICITMOL',
                 'POWDER_HAR','USENOSPHERA2','XHALONG','INITADP','XCWONLY','XWR','PLOT_TONTO'):
        if str(options.get(flag,'false')).lower()=='true':
            raise ValueError('Completed-QC reuse does not support '+flag)
    if options.get('CURVED_MODEL','off')!='off':
        raise ValueError('Completed-QC reuse belongs to the ordinary HAR loop, not a separate ADP command')
    root=Path(source).expanduser().resolve()
    if not (root/'job_options.txt').is_file():
        raise ValueError('Select the completed lamaGOET QC job folder containing job_options.txt')
    if destination is not None and root==Path(destination).resolve():
        raise ValueError('Reuse requires a different result directory; the original job must remain untouched')
    return root


def _fingerprint(path):
    # Ignore title and whitespace only. No geometric tolerance, rounding,
    # species permutation, GUESSP removal or SCF-setting changes are allowed.
    rows=Path(path).read_text().splitlines()
    return tuple(tuple(row.split()) for row in rows[1:] if row.strip())


def discover_near_cif(cif):
    """Suggest, never activate, an intact nearby first-cycle CRYSTAL archive.

    Compare means/cell/symmetry/chemical identities, not ADPs. No directory
    crawl, automatic import, coordinate wrapping or guesses based on filenames.
    The stronger generated-input check still runs before density reuse.
    """
    from .crystal import CrystalStructure
    import numpy as np
    path=Path(cif).expanduser().resolve()
    try:selected=CrystalStructure.from_cif(path)
    except (ValueError,OSError):return None
    roots=[path.parent]
    if re.match(r'^\d+\.tonto_cycle\.',path.parent.name):roots.append(path.parent.parent)
    for root in roots:
        try:
            options=load_job_options(root/'job_options.txt');name=options.get('JOBNAME','')
            if options.get('SCFCALCPROG')!='Crystal14' or not re.fullmatch(r'[A-Za-z0-9_.-]+',name):continue
            archive=root/f'1.Crystal14.cycle.{name}';zero=root/f'0.tonto_cycle.{name}'/f'0.{name}.fractional.cif1'
            order=json.loads((archive/f'1.{name}.atom-order.json').read_text())
            if order.get('source_cif_sha256')!=digest(zero) or order.get('ordered_input_sha256')!=digest(archive/f'1.{name}.d12'):continue
            if any(not (archive/f'1.{name}.{ext}').is_file() for ext in ('GRED.gz','f9','f98')):continue
            output=read_log(select_log(archive/f'1.{name}.out'),errors='replace')
            if 'SCF ENDED - CONVERGENCE ON ENERGY' not in output or 'EEEEEEEEEE TERMINATION' not in output:continue
            saved=CrystalStructure.from_cif(zero)
            if not np.allclose(selected.cell.vectors,saved.cell.vectors,atol=1e-8,rtol=0):continue
            if sorted((r.matrix,r.translation) for r in selected.symmetry_operations)!=sorted((r.matrix,r.translation) for r in saved.symmetry_operations):continue
            a={x.label:x for x in selected.asymmetric_atoms};b={x.label:x for x in saved.asymmetric_atoms}
            if a.keys()!=b.keys():continue
            if any(a[k].element!=b[k].element or a[k].occupancy!=b[k].occupancy or a[k].disorder_group!=b[k].disorder_group or
                   not np.allclose(a[k].fractional,b[k].fractional,atol=1e-8,rtol=0) for k in a):continue
            return root
        except (ValueError,OSError,KeyError):continue
    return None


def _stream_hash(stream):
    h=hashlib.sha256()
    for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
    return h.hexdigest()


def inspect_bundle(options, generated_input, generated_cif, destination):
    root=validate_options(options,destination)
    if root is None:raise ValueError('No completed QC source selected')
    old=load_job_options(root/'job_options.txt');name=old.get('JOBNAME','')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',name):raise ValueError('Unsafe/missing source job name')
    if old.get('SCFCALCPROG')!='Crystal14':raise ValueError('Source is not a Crystal23 job')
    archive=root/f'1.Crystal14.cycle.{name}'
    files={ext:archive/f'1.{name}.{ext}' for ext in ('d12','out','f9','f98','atom-order.json','GRED.gz')}
    files['out']=select_log(files['out'])
    source_cif=root/f'0.tonto_cycle.{name}'/f'0.{name}.fractional.cif1'
    for p in [*files.values(),source_cif]:
        if not p.is_file() or p.stat().st_size==0:raise ValueError('Missing completed-QC evidence: '+str(p))
    order=json.loads(files['atom-order.json'].read_text())
    if order.get('ordered_input_sha256')!=digest(files['d12']) or order.get('source_cif_sha256')!=digest(source_cif):
        raise ValueError('Archived input/CIF hashes do not match the atom-order record')
    if _fingerprint(generated_input)!=_fingerprint(files['d12']):
        raise ValueError('Completed QC input differs: geometry/order, cell, basis or SCF settings changed; reuse refused')
    _,current,_=identify(generated_input,generated_cif)
    if current!=order.get('output_order'):
        raise ValueError('Current CIF atom labels/elements do not match the archived QC ordering')
    out=read_log(files['out'],errors='replace')
    if 'SCF ENDED - CONVERGENCE ON ENERGY' not in out or 'EEEEEEEEEE TERMINATION' not in out:
        raise ValueError('Source CRYSTAL output does not certify SCF convergence and termination')
    energy=re.findall(r'TOTAL ENERGY[^\n]*?\)\s+([-+0-9.EeDd]+)\s+DE([-+0-9.EeDd]+)',out)
    if not energy:raise ValueError('Source final energy/delta is missing')
    with gzip.open(files['GRED.gz'],'rb') as f:gred_sha=_stream_hash(f)
    # If an unpacked density is present, it must belong to this archived round.
    for loose in (root/f'{name}.GRED',root/'GenerateXML_dat.GRED'):
        if loose.exists():
            with loose.open('rb') as f:
                if _stream_hash(f)!=gred_sha:raise ValueError('Loose GRED differs from the archived first QC cycle')
    return dict(source=str(root),files=files,order=order,gred_sha256=gred_sha,
                energy=energy[-1],source_cif=str(source_cif),source_options_sha256=digest(root/'job_options.txt'))


def stage(options,generated_input,generated_cif,destination,job_name):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+',job_name):raise ValueError('Unsafe destination job name')
    dest=Path(destination).resolve();data=inspect_bundle(options,generated_input,generated_cif,dest)
    archive=dest/f'1.Crystal14.cycle.{job_name}'
    targets=[dest/f'{job_name}.{ext}' for ext in ('out','f9','f98')]+[
        dest/f'{job_name}.GRED',dest/f'{job_name}.d12.atom-order.json',dest/'qc-reuse.json',archive]
    if any(p.exists() for p in targets):raise ValueError('QC reuse would overwrite existing results; choose a new result directory')
    archive.mkdir()
    for ext,source in data['files'].items():
        copy_artifact(source,archive/f'1.{job_name}.{ext}')
    for ext in ('out','f9','f98'):
        copy_artifact(data['files'][ext],dest/f'{job_name}.{ext}')
    with gzip.open(data['files']['GRED.gz'],'rb') as src,(dest/f'{job_name}.GRED').open('xb') as dst:shutil.copyfileobj(src,dst)
    order={**data['order'],'ordered_input_sha256':digest(generated_input),'source_cif_sha256':digest(generated_cif),
           'restart_certified':False,'reused_first_qc_source':data['source']}
    (dest/f'{job_name}.d12.atom-order.json').write_text(json.dumps(order,indent=2)+'\n')
    record={k:v for k,v in data.items() if k not in ('files','order')}
    record.update(status='first_QC_reused_no_SCF_or_properties_run',
        archived_files_sha256=artifact_hashes(data['files'],digest),
        generated_input_sha256=digest(generated_input),generated_cif_sha256=digest(generated_cif),
        policy='Exact ordered-input match excluding title/whitespace; labels verified; no GUESSP certification. Later HAR cycles calculate new densities normally.')
    (dest/'qc-reuse.json').write_text(json.dumps(record,indent=2)+'\n')
    return record


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['check-options','stage'])
    p.add_argument('--options',required=True);p.add_argument('--destination',default='.')
    p.add_argument('--input');p.add_argument('--cif');p.add_argument('--job-name');args=p.parse_args()
    try:
        options=load_job_options(args.options)
        if args.action=='check-options':validate_options(options,args.destination)
        else:stage(options,args.input,args.cif,args.destination,args.job_name)
    except (ValueError,OSError,KeyError) as e:p.exit(2,'QC reuse refused: '+str(e)+'\n')
if __name__=='__main__':main()
