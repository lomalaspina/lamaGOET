"""Lossless, verified gzip archives for CRYSTAL interchange files.

Keep working densities until every consumer has finished. A completed log
or an offline file may be removed after the gzip round trip is verified.
Numbered archives are immutable. Only the rolling JOBNAME.outp.gz is replaced.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import zlib


def _signature(value):
    return (value.st_dev, value.st_ino, value.st_size,
            value.st_mtime_ns, value.st_ctime_ns)


def _digest(stream):
    result = hashlib.sha256()
    size = 0
    while True:
        block = stream.read(1024 * 1024)
        if not block:
            return result.hexdigest(), size
        result.update(block)
        size += len(block)


def _regular(path):
    value = path.lstat()
    if not stat.S_ISREG(value.st_mode):
        raise ValueError(f"Not a regular non-symlink file: {path}")
    return value


def archive_file(source, destination, *, remove_source=False, latest_outp=False):
    source, destination = Path(source), Path(destination)
    before = _regular(source)
    if latest_outp:
        if (source.suffix != '.outp' or not before.st_size or
                destination != source.with_name(source.name + '.gz')):
            raise ValueError("Expected nonempty JOBNAME.outp and adjacent JOBNAME.outp.gz")
        remove_source = True
    if remove_source and before.st_nlink != 1:
        raise ValueError(f"Refusing to remove a multiply linked source: {source}")
    if source.absolute() == destination.absolute():
        raise ValueError("Source and archive must differ")
    if not destination.parent.is_dir() or (remove_source and destination.parent.is_symlink()):
        raise ValueError("Invalid archive directory")
    temporary = None
    existing = destination.exists() or destination.is_symlink()
    previous = None
    if latest_outp and existing:
        previous = _regular(destination)
        if previous.st_nlink != 1:
            raise ValueError("Refusing to replace a multiply linked log")
        with gzip.open(destination, 'rb') as old_log:
            if not old_log.read(1):
                raise ValueError("Unexpected empty previous properties log")
        existing = False  # Always verify a new gzip before rotating the log.
    try:
        with source.open('rb') as original:
            if _signature(os.fstat(original.fileno())) != _signature(before):
                raise ValueError("Source changed before opening")
            if existing:
                _regular(destination)
                expected, size = _digest(original)
            else:
                # Worst-case gzip expansion plus margin. Never fill the volume
                # merely because a very compressible source was expected.
                if shutil.disk_usage(destination.parent).free < before.st_size * 1.01 + 64 * 1024**2:
                    raise OSError("Insufficient free space for safe temporary gzip archive")
                fd, temporary = tempfile.mkstemp(prefix='.' + destination.name + '.', suffix='.partial', dir=destination.parent)
                digest = hashlib.sha256()
                size = 0
                with os.fdopen(fd, 'wb') as output:
                    with gzip.GzipFile(filename='', mode='wb', fileobj=output, compresslevel=6, mtime=0) as packed:
                        while True:
                            block = original.read(1024 * 1024)
                            if not block:
                                break
                            packed.write(block)
                            digest.update(block)
                            size += len(block)
                    output.flush()
                    os.fsync(output.fileno())
                expected = digest.hexdigest()
            if _signature(os.fstat(original.fileno())) != _signature(before):
                raise ValueError("Source changed while archiving")
        candidate = Path(temporary) if temporary else destination
        archived_before = _regular(candidate)
        with gzip.open(candidate, 'rb') as restored:
            actual, restored_size = _digest(restored)
        if (actual, restored_size) != (expected, size):
            raise ValueError("Archive does not reproduce source bytes; original retained")
        if _signature(_regular(candidate)) != _signature(archived_before):
            raise ValueError("Archive changed during verification")
        if _signature(_regular(source)) != _signature(before):
            raise ValueError("Source changed during verification")
        if temporary:
            os.chmod(temporary, stat.S_IMODE(before.st_mode))
            os.utime(temporary, ns=(before.st_atime_ns, before.st_mtime_ns))
            if previous is None:
                # Atomic no-clobber publication, even if another writer arrives.
                os.link(temporary, destination)
                os.unlink(temporary)
            else:
                if _signature(_regular(destination)) != _signature(previous):
                    raise ValueError("Previous properties log changed while archiving")
                os.replace(temporary, destination)
            temporary = None
        if remove_source:
            # Verify the published name still identifies the file we checked.
            published = _regular(destination)
            if ((published.st_dev, published.st_ino, published.st_size) !=
                    (archived_before.st_dev, archived_before.st_ino, archived_before.st_size)):
                raise ValueError("Archive changed before source removal")
            if _signature(_regular(source)) != _signature(before):
                raise ValueError("Source changed before removal")
            source.unlink()
        return dict(source=str(source), archive=str(destination), sha256=expected,
                    source_bytes=size, archive_bytes=destination.stat().st_size,
                    reused_existing=existing, removed_source=remove_source)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def finish_cycle(job, prefix):
    """Retire only this runner's final GRED/KRED, never a whole directory.

    Re-read the published backups and check the whole set before unlinking
    either member. A missing archive must not be created from a stale input.
    """
    job, prefix = Path(job), Path(prefix)
    if prefix.parent.is_symlink() or not prefix.parent.is_dir():
        raise ValueError("Invalid cycle directory")
    pending = []
    for ext in ('GRED', 'KRED'):
        source = job.with_name(f'{job.name}.{ext}')
        destination = prefix.with_name(f'{prefix.name}.{ext}.gz')
        if not source.exists() and not source.is_symlink():
            if destination.exists() or destination.is_symlink():
                raise ValueError(f"Missing working copy: {source}")
            continue
        before = _regular(source)
        if before.st_nlink != 1 or not before.st_size:
            raise ValueError(f"Unsafe working copy: {source}")
        packed = _regular(destination)
        with source.open('rb') as original, gzip.open(destination, 'rb') as restored:
            if _digest(original) != _digest(restored):
                raise ValueError(f"Archive does not reproduce working copy: {source}")
        pending.append((source, _signature(before), destination, _signature(packed)))
    for src, original, dest, packed in pending:
        if _signature(_regular(src)) != original or _signature(_regular(dest)) != packed:
            raise ValueError("Working copy or archive changed during verification")
    for src, original, dest, packed in pending:
        if _signature(_regular(src)) != original or _signature(_regular(dest)) != packed:
            raise ValueError("Working copy or archive changed before removal")
        src.unlink()
    return dict(archived=[str(item[2]) for item in pending])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    action = parser.add_mutually_exclusive_group()
    action.add_argument('--remove-source', action='store_true',
                        help='Remove an inactive original after verified round trip')
    action.add_argument('--finish-cycle', action='store_true',
                        help='Runner only: verify existing backups at destination prefix and retire working densities')
    action.add_argument('--latest-outp', action='store_true',
                        help='Replace only the rolling JOBNAME.outp.gz after verification and retire JOBNAME.outp')
    parser.add_argument('--quiet', action='store_true',
                        help='Suppress successful JSON output; errors remain visible')
    args = parser.parse_args()
    try:
        if args.finish_cycle:
            result = finish_cycle(args.source, args.destination)
        else:
            result = archive_file(args.source, args.destination, remove_source=args.remove_source,
                                  latest_outp=args.latest_outp)
        if not args.quiet:
            print(json.dumps(result))
    except (OSError, ValueError, EOFError, zlib.error) as error:
        message = 'check retained files' if args.finish_cycle else 'original retained'
        parser.exit(2, f'CRYSTAL archive failed; {message}: {error}\n')


if __name__ == '__main__':
    main()
