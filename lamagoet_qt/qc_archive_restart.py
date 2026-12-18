"""Discover exact-input CRYSTAL archives after writing/ordering the new input.

Completed-density reuse is distinct from a previous-density initial SCF guess.
No geometry tolerance or changed-basis shortcut is used. The job title and
the sign of exact zero in an atomic coordinate field are not scientific differences.
Other electronic backends require their own validated artifact adapters.
"""
from __future__ import annotations
import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
from .qc_output import artifact_hashes, copy_artifact, read_log, select_log
import re
import shutil
import sys
import tempfile
import uuid

from lamagoet_tools.crystal_geometry import identify,ELEMENTS


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''): h.update(block)
    return h.hexdigest()


def safe_job(job):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]*', job):
        raise ValueError('Unsafe job name')


def density_digest(path):
    """Validate raw or gzip bytes, including gzip trailer/CRC, without changing them."""
    path=Path(path)
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError('Missing/nonregular archive artifact: '+str(path))
    h=hashlib.sha256();size=0
    opener=gzip.open if path.suffix=='.gz' else open
    with opener(path,'rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block);size+=len(block)
    if not size:raise ValueError('Empty archived density: '+str(path))
    return h.hexdigest(),size


def archive_label_mapping(old,new):
    """Only the established sole-element X/X1 alias, with identical AO rows.

    Byte-identical d12 and the unique current geometry mapping are prerequisites.
    No permutation or arbitrary same-element relabelling is accepted here.
    """
    if not isinstance(old,list) or len(old)!=len(new) or any(not isinstance(a,dict) for a in old):
        raise ValueError('Archived ordered atom identities do not match')
    aliases={}
    for left,right in zip(old,new):
        if not isinstance(left,dict) or left.get('atomic_number')!=right['atomic_number']:
            raise ValueError('Archived ordered elements do not match')
        z=right['atomic_number'];before=left.get('label');after=right['label']
        if not isinstance(before,str) or not before or before in aliases:
            raise ValueError('Invalid or duplicate archived atom identity')
        if before!=after:
            sole=sum(a.get('atomic_number')==z for a in old)==1 and sum(a['atomic_number']==z for a in new)==1
            if not sole or {before,after}!={ELEMENTS[z],ELEMENTS[z]+'1'}:
                raise ValueError('Archived ordered atom labels do not match unambiguous element aliases')
        aliases[before]=after
    return aliases


def next_cycle(root, job, program='Crystal14'):
    """Number physical result directories, not abandoned reuse attempts."""
    safe_job(job)
    expression = re.compile(r'^(\d+)\.(?:'+re.escape(program)+r'\.cycle|tonto_cycle)\.'+re.escape(job)+r'$')
    cycles = [int(m[1]) for p in Path(root).iterdir() if (m := expression.fullmatch(p.name))]
    evidence=Path(root)/'.lamagoet_qc_reuse'
    if evidence.is_symlink():raise ValueError('Nonregular reuse evidence directory')
    if evidence.exists():
        if not evidence.is_dir():raise ValueError('Nonregular reuse evidence directory')
    return max(cycles, default=0)+1


def evidence_directory(root, job, number):
    """Allocate a name independent of counters; retain old flat-layout receipts."""
    safe_job(job)
    evidence=Path(root)/'.lamagoet_qc_reuse'
    if evidence.is_symlink() or (evidence.exists() and not evidence.is_dir()):
        raise ValueError('Nonregular reuse evidence directory')
    return evidence/f'{number}.tonto_cycle.{job}.attempt-{uuid.uuid4().hex}'


def print_stage_result(record, as_json):
    number=record['first_tonto_cycle']
    if as_json:
        print(json.dumps(dict(cycle=number,receipt=str(Path(record['evidence_directory'])/'qc-reuse.json'))))
    else:
        print(number)


def inspect_archive(archive, job, input_path, cif_path, interface='gred'):
    """Fail closed on stale identity evidence, missing artifacts or failed output."""
    safe_job(job)
    if interface not in ('gred','gred+kred','xml'): raise ValueError('Unknown density interface; no fallback')
    archive = Path(archive)
    match = re.fullmatch(r'(\d+)\.Crystal14\.cycle\.'+re.escape(job), archive.name)
    if not match or archive.is_symlink(): raise ValueError('Not a regular CRYSTAL cycle archive')
    if any((archive/name).exists() for name in ('FAILED_REUSE_TRANSACTION','REUSE_TRANSACTION_PENDING')):
        raise ValueError('Incomplete previous reuse transaction')
    cycle = int(match[1]); stem = f'{cycle}.{job}'
    required = ['d12', 'out', 'f9', 'f98', 'atom-order.json']
    files = {ext: archive/(stem+'.'+ext) for ext in required}
    files['out'] = select_log(files['out'])
    for path in files.values():
        if path.is_symlink() or not path.is_file() or not path.stat().st_size:
            raise ValueError('Missing/nonregular archive artifact: '+str(path))
    # Compare the scientific deck, but still hash the archived bytes unmodified.
    from .qc_crystal_input_match import input_match
    match_kind=input_match(files['d12'],input_path)
    deck = Path(input_path).read_text()
    if any(line.strip().upper() in {'EXTERNAL','EXTPOT','GHOSTS','OPTGEOM','FREQCALC'} for line in deck.splitlines()):
        raise ValueError('External/optimized input dependencies not validated for archive reuse')
    output = read_log(files['out'],errors='replace')
    if ('SCF ENDED - CONVERGENCE ON ENERGY' not in output or
        'EEEEEEEEEE TERMINATION' not in output or
        re.search(r'ERROR\s*\*|SIGSEGV|SIGABRT|\bNaN\b', output, re.I)):
        raise ValueError('Archived SCF did not finish successfully')
    order = json.loads(files['atom-order.json'].read_text())
    if not isinstance(order,dict): raise ValueError('Malformed atom-order record')
    _, identities, _ = identify(input_path, cif_path)
    if order.get('ordered_input_sha256') != sha(files['d12']):
        from .qc_revalidated_mapping import read_revalidated_mapping
        order, certificate = read_revalidated_mapping(archive,stem,order,sha)
        files['atom-order-revalidated.json']=certificate
    aliases=archive_label_mapping(order.get('output_order'),identities)
    for ext in ('GRED','KRED','XML'):
        paths=[archive/(stem+'.'+ext+suffix) for suffix in ('.gz','')]
        present=[p for p in paths if p.exists() or p.is_symlink()]
        if not present:
            if ext in interface.upper().split('+'):
                raise ValueError('Missing density archive: '+str(paths[0])+' or '+str(paths[1]))
            continue
        digests=[density_digest(path) for path in present]
        if any(digest!=digests[0] for digest in digests):
            raise ValueError('Raw and compressed '+ext+' archives disagree; no automatic choice')
        # Prefer compressed evidence when both verified representations exist.
        path=present[0];files[ext+('.gz' if path.suffix=='.gz' else '')]=path
    return dict(cycle=cycle, source_job=job, archive=str(archive.resolve()), files=files,input_match=match_kind,
                hashes=artifact_hashes(files,sha), identities=identities,label_aliases=aliases)


def discover(root, job, input_path, cif_path, interface='gred'):
    safe_job(job)
    candidates = []; rejected = []
    for folder in Path(root).iterdir():
        match = re.fullmatch(r'([1-9][0-9]*)\.Crystal14\.cycle\.([A-Za-z0-9][A-Za-z0-9_.+-]*)',folder.name)
        if not match: continue
        try: candidates.append(inspect_archive(folder,match[2],input_path,cif_path,interface))
        except (OSError,ValueError,EOFError,KeyError) as exc:
            rejected.append(dict(folder=folder.name, reason=str(exc)))
    # Prefer the current series; offer a different name only as a fallback.
    return sorted(candidates,key=lambda x:(x['source_job']!=job,-x['cycle'],x['archive'])), rejected


def resume_number(root, job, candidate):
    return max(candidate['cycle']+1, next_cycle(root,job))


def question(candidate, next_number):
    # No hidden auto-consent for a detached/cluster run.
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')): return False
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    if candidate.get('program')=='elmodb':
        text=(f'A successful ELMO transfer with the same PDB geometry, settings and libraries was found in folder\n'
              f'"{candidate["archive"]}".\n\nUse its transferred density and continue from cycle {next_number}?\n\n'
              'All existing folders will be kept. The first ELMO transfer will be skipped. '
              f'Tonto and the following new ELMO transfer will both use cycle {next_number}. '
              'ELMO transfer is not an SCF calculation; no SCF energy is implied.')
        return QMessageBox.question(None,'Matching successful ELMO transfer found',text,
                QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes
    text = (f'A successful SCF file with the same geometry and level of theory was found in folder\n'
            f'"{candidate["archive"]}".\n\nWould you like to use that as input and continue '
            f'the counting from cycle {next_number}?\n\n'
            'All existing cycle folders will be kept. The first SCF and properties calculation '
            'will be skipped. The first Tonto refinement and the following new SCF '
            f'will both use cycle {next_number}; subsequent HAR cycles calculate normally.')
    if next_number != candidate['cycle']+1:
        text += '\nLater cycle folders already exist; the first unused number avoids overwriting them.'
    aliases={old:new for old,new in candidate.get('label_aliases',{}).items() if old!=new}
    if aliases:
        text += '\n\nUnique-element label aliases verified: '+', '.join(old+' -> '+new for old,new in aliases.items())+'. Your current CIF labels are retained.'
    if 'atom-order-revalidated.json' in candidate.get('files',{}):
        text += '\n\nThis older archive has a separate, validated atom-mapping audit. Its original uncertified record is retained; this does not certify a future SCF guess.'
    if candidate.get('input_match') in ('title_only','title_and_coordinate_signed_zero'):
        text += '\nThe CRYSTAL title differs. Results will use the current job name.'
    if candidate.get('input_match') in ('coordinate_signed_zero_only','title_and_coordinate_signed_zero'):
        text += '\nThe sign of exact coordinate zero differs (-0 and 0); no nonzero coordinate or method setting differs.'
    return QMessageBox.question(None,'Matching successful SCF found',text,
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes


def stage(candidate, root, job, input_path, cif_path, number, interface='gred'):
    """Publish immutable reuse evidence, then restore working files.

    Revalidate after the prompt. Existing numbered directories are never reused.
    Files in the source archive are only read. Root outputs are replaceable work
    products; their previous values are backed up inside the new evidence folder.
    """
    root = Path(root)
    safe_job(job)
    if Path(candidate['archive']).parent != root.resolve():
        raise ValueError('Archive must be in the current working directory')
    checked = inspect_archive(candidate['archive'],candidate['source_job'],input_path,cif_path,interface)
    if checked['hashes'] != candidate['hashes']: raise ValueError('Archive changed while awaiting the answer')
    if resume_number(root,job,checked) != number: raise ValueError('A new cycle appeared while awaiting the answer')
    # Do NOT create a numbered SCF archive for a calculation that was not run.
    # That number belongs to the new SCF after the first resumed Tonto fit.
    evidence=root/'.lamagoet_qc_reuse'
    if evidence.is_symlink() or (evidence.exists() and not evidence.is_dir()):
        raise ValueError('Nonregular reuse evidence directory')
    dest = evidence_directory(root,job,number)
    # Check all working targets before publishing or replacing any of them.
    extensions = ('out','f9','f98','GRED','KRED','XML')
    for ext in extensions:
        work = root/f'{job}.{ext}'
        if work.is_symlink() or (work.exists() and not work.is_file()):
            raise ValueError('Nonregular working artifact: '+str(work))
    temporary = Path(tempfile.mkdtemp(prefix='.qc-reuse-', dir=root))
    published = False
    replaced = []
    previous = {}
    try:
        for ext, source in checked['files'].items():
            copy_artifact(source,temporary/f'{number}.{job}.{ext}')
            if sha(temporary/f'{number}.{job}.{ext}') != checked['hashes'][ext]:
                raise ValueError('Archived file changed while staging')
        # Preserve source evidence, but describe the NEW archive with the labels
        # of its current, independently mapped CIF. Never rename the user's CIF.
        order_path=temporary/f'{number}.{job}.atom-order.json'
        order=json.loads(order_path.read_text())
        order.update(output_order=checked['identities'],input_order=checked['identities'],
                     current_label_for_initial_label=checked['label_aliases'],
                     source_cif_sha256=sha(cif_path),restart_certified=False,
                     reused_source_order_sha256=checked['hashes']['atom-order.json'])
        if 'atom-order-revalidated.json' in checked['files']:
            order.update(status='reused_independently_revalidated_archive_mapping',
                         ordered_input_sha256=sha(checked['files']['d12']),
                         revalidated_source_sha256=checked['hashes']['atom-order-revalidated.json'])
        order_path.write_text(json.dumps(order,indent=2)+'\n')
        for ext in ('GRED','KRED','XML'):
            compressed=temporary/f'{number}.{job}.{ext}.gz'
            raw=temporary/f'{number}.{job}.{ext}'
            if ext in checked['files']:
                # Normalize only this NEW evidence copy. The source archive is
                # untouched; subsequent cycle archives remain compressed.
                with raw.open('rb') as inp,gzip.open(compressed,'xb') as out:
                    shutil.copyfileobj(inp,out,1024*1024)
                if density_digest(compressed)!=density_digest(raw):
                    raise ValueError('Compressed staging copy differs from raw source')
                raw.unlink()
            if ext in checked['files'] or ext+'.gz' in checked['files']:
                with gzip.open(compressed,'rb') as inp,(temporary/f'{job}.{ext}').open('xb') as out:
                    shutil.copyfileobj(inp,out,1024*1024)
        restored_hashes = {}
        for ext in extensions:
            source = temporary/(f'{job}.{ext}' if ext in ('GRED','KRED','XML') else f'{number}.{job}.{ext}')
            if source.exists(): restored_hashes[ext] = sha(source)
        record = dict(status='reused_completed_SCF_no_new_SCF_or_properties',source=checked['archive'],
            source_job=checked['source_job'], destination_job=job,
            source_cycle=checked['cycle'], new_cycle=number, source_hashes=checked['hashes'],
            current_scf_counter=number-1,first_tonto_cycle=number,next_new_scf_cycle=number,
            evidence_directory=str(dest.resolve()),
            restored_working_hashes=restored_hashes,
            generated_input_sha256=sha(input_path), generated_cif_sha256=sha(cif_path),
            source_label_to_current_label=checked['label_aliases'],
            input_match=checked['input_match'],
            policy='Exact input bytes except CRYSTAL title and signed coordinate zero; labelled geometry; user consent; no GUESSP certification')
        (temporary/'REUSE_TRANSACTION_PENDING').write_text('Working artifacts not yet restored.\n')
        # mkdir, not rename over a potentially raced directory.
        evidence.mkdir(exist_ok=True)
        dest.mkdir()
        published = True
        for path in temporary.iterdir(): shutil.move(str(path),dest/path.name)
        backup = dest/'previous-working-files'; backup.mkdir()
        # Complete and verify every backup before modifying the first target.
        for ext in extensions:
            work = root/f'{job}.{ext}'
            if work.exists() or work.is_symlink():
                if work.is_symlink() or not work.is_file(): raise ValueError('Nonregular working artifact: '+str(work))
                shutil.copy2(work,backup/work.name)
                previous[ext] = sha(work)
                if sha(backup/work.name) != previous[ext]: raise ValueError('Working backup verification failed')
        for ext in extensions:
            work = root/f'{job}.{ext}'
            source = dest/(f'{job}.{ext}' if ext in ('GRED','KRED','XML') else f'{number}.{job}.{ext}')
            if work.is_symlink() or (work.exists() and not work.is_file()):
                raise ValueError('Working artifact changed during staging')
            if (sha(work) if work.exists() else None) != previous.get(ext):
                raise ValueError('Working artifact changed during staging')
            if source.exists():
                with tempfile.NamedTemporaryFile(dir=root,delete=False,prefix='.qc-stage-') as f:
                    staged = Path(f.name)
                try:
                    shutil.copy2(source,staged)
                    if sha(staged) != restored_hashes[ext]: raise ValueError('Working copy verification failed')
                    os.replace(staged,work); replaced.append(ext)
                finally: staged.unlink(missing_ok=True)
            elif work.exists():
                # Never let an absent optional channel reuse a stale root file.
                work.unlink(); replaced.append(ext)
        record['previous_working_hashes'] = previous
        (dest/'qc-reuse.json').write_text(json.dumps(record,indent=2)+'\n')
        (dest/'REUSE_TRANSACTION_PENDING').unlink()
        # The compressed numbered evidence suffices; avoid retaining a second
        # uncompressed density alongside the restored working file.
        for ext in ('GRED','KRED','XML'):
            (dest/f'{job}.{ext}').unlink(missing_ok=True)
        return record
    except Exception:
        # Keep a published failed transaction for diagnosis, never certify reuse.
        if published:
            (dest/'FAILED_REUSE_TRANSACTION').write_text('Working-file staging failed; inspect before restart.\n')
            for ext in reversed(replaced):
                work = root/f'{job}.{ext}'
                if ext in previous:
                    shutil.copy2(dest/'previous-working-files'/work.name,work)
                else:
                    work.unlink(missing_ok=True)
        raise
    finally:
        if temporary.resolve().parent != root.resolve():
            raise RuntimeError('Temporary staging path left the working directory')
        shutil.rmtree(temporary)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--job',required=True);p.add_argument('--input',required=True)
    p.add_argument('--cif',required=True);p.add_argument('--root',default='.')
    p.add_argument('--interface',choices=['gred','gred+kred','xml'],default='gred')
    p.add_argument('--result-json',action='store_true',help='Return the exact receipt path as well as the cycle')
    a=p.parse_args()
    try:
        candidates, rejected = discover(a.root,a.job,a.input,a.cif,a.interface)
        number=resume_number(a.root,a.job,candidates[0]) if candidates else next_cycle(a.root,a.job)
        audit=Path(a.root)/'.lamagoet_qc_discovery';audit.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=audit,prefix=a.job+'.',suffix='.json',mode='w',delete=False) as f:
            json.dump(dict(input_sha256=sha(a.input),candidates=[c['archive'] for c in candidates],
                           rejected=rejected,next_cycle=number),f,indent=2)
        if not candidates:
            for item in rejected:
                print('Completed-QC archive not reused: '+item['folder']+': '+item['reason'],file=sys.stderr)
            return 1
        if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
            print('Matching completed QC found, but no graphical display is available for consent; no density reused and cycle counters unchanged.',file=sys.stderr)
            return 1
        if not question(candidates[0],number):
            print('Completed-QC reuse declined; no density reused and cycle counters unchanged.',file=sys.stderr)
            return 1
        record=stage(candidates[0],a.root,a.job,a.input,a.cif,number,a.interface)
        print_stage_result(record,a.result_json)
        return 0
    except (OSError,ValueError,EOFError,KeyError) as exc:
        p.exit(2,'Completed-QC reuse refused: '+str(exc)+'\n')

if __name__=='__main__': raise SystemExit(main())
