"""Lossless, verified gzip archives for CRYSTAL interchange files.

The runner copies to an archive and retains its working input. Offline cleanup
may explicitly remove a source only after the gzip round trip is verified.
Existing destinations are never overwritten; identical archives are reusable.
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


def archive_file(source, destination, *, remove_source=False):
    source, destination = Path(source), Path(destination)
    before = _regular(source)
    if remove_source and before.st_nlink != 1:
        raise ValueError(f"Refusing to remove a multiply linked source: {source}")
    if source.absolute() == destination.absolute():
        raise ValueError("Source and archive must differ")
    if not destination.parent.is_dir():
        raise ValueError("Archive directory must already exist")
    temporary = None
    existing = destination.exists() or destination.is_symlink()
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
            # Atomic no-clobber publication, even if another writer arrives.
            os.link(temporary, destination)
            os.unlink(temporary)
            temporary = None
        if remove_source:
            # Caller must also exclude active jobs; this is a stability check,
            # not a way of making live calculation inputs safe to remove.
            if _signature(_regular(source)) != _signature(before):
                raise ValueError("Source changed before removal")
            source.unlink()
        return dict(source=str(source), archive=str(destination), sha256=expected,
                    source_bytes=size, archive_bytes=destination.stat().st_size,
                    reused_existing=existing, removed_source=remove_source)
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--remove-source', action='store_true',
                        help='Offline only: remove original after verified round trip')
    parser.add_argument('--quiet', action='store_true',
                        help='Suppress successful JSON output; errors remain visible')
    args = parser.parse_args()
    try:
        result = archive_file(args.source, args.destination, remove_source=args.remove_source)
        if not args.quiet:
            print(json.dumps(result))
    except (OSError, ValueError, EOFError) as error:
        parser.exit(2, f'CRYSTAL archive failed; original retained: {error}\n')


if __name__ == '__main__':
    main()
