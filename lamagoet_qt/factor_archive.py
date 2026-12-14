"""Protect completed HAR cycle backups. No scan of older cycle folders."""
import argparse
import gzip
import os
from pathlib import Path
import re
import shutil
import struct
import zlib

from lamagoet_tools.crystal_archive import archive_file, _regular, _signature
from .saved_factors import geometry, expected_size, _HEADER


def archive_partitions(source, target):
    """Compress a newly completed series; remove plain files only after verification."""
    source, target = Path(source), Path(target)
    if (source.suffix != '.tsf' or target.suffix != '.tsf' or
            source.parent.is_symlink() or target.parent.is_symlink()):
        raise ValueError('Expected a new Tonto cycle and a plain .tsf name')
    pattern = re.compile(re.escape(source.name) + r'\.part-([1-9][0-9]*)\.tsf')
    items = {1: source}
    for file in source.parent.iterdir():
        match = pattern.fullmatch(file.name)
        if match:
            index = int(match[1])
            if index < 2:
                raise ValueError('Unexpected partition index')
            items[index] = file
    if max(items) != len(items):
        raise ValueError('Missing intermediate atomic factor partition')
    batch = []
    for index, src in sorted(items.items()):
        info = _regular(src)
        if info.st_nlink != 1:
            raise ValueError('Cannot archive a multiply linked partition')
        dst = target.with_name(target.name + src.name[len(source.name):] + '.gz')
        if dst.exists() or dst.is_symlink():
            raise ValueError('Refusing to replace a previous partition archive')
        geometry(src)  # verify TSF dimensions, reference identities and internal CRC
        batch.append((src, _signature(info), dst))

    archived = []
    for src, before, dst in batch:
        if _signature(_regular(src)) != before:
            raise ValueError('Atomic factors changed before compression')
        archive_file(src, dst)  # no-clobber, gzip readback, size and SHA-256
        archived.append((src, before, dst, _signature(_regular(dst))))
    for src, before, dst, packed in archived:
        if _signature(_regular(src)) != before or _signature(_regular(dst)) != packed:
            raise ValueError('Partition or archive changed; plain files retained')
    for src, before, dst, packed in archived:
        if _signature(_regular(src)) != before or _signature(_regular(dst)) != packed:
            raise ValueError('Partition or archive changed during cleanup')
        src.unlink()
    return [dst for _, _, dst, _ in archived]


def restore(source, destination):
    """Restore into a new private replay directory. Never use gzip filenames."""
    source, destination = Path(source), Path(destination)
    info = _regular(source)
    with gzip.open(source, 'rb') as raw:
        header = raw.read(_HEADER.size)
        length = expected_size(header)
        if length + 64 * 1024**2 > shutil.disk_usage(destination.parent).free:
            raise OSError('Not enough space to unpack the selected TSF')
        with destination.open('xb') as output:
            try:
                output.write(header)
                remaining = length - len(header)
                while remaining:
                    block = raw.read(min(remaining, 1048576))
                    if not block:
                        raise ValueError('Truncated TSF archive')
                    remaining -= len(block)
                    output.write(block)
                if raw.read(1):
                    raise ValueError('TSF archive exceeds the declared size')
                output.flush()
                if _signature(info) != _signature(_regular(source)):
                    raise ValueError('TSF archive changed during restore')
                geometry(destination)  # independent TSF CRC before replay
            except BaseException:
                output.close()
                destination.unlink()
                raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('operation', choices=['archive', 'restore'])
    parser.add_argument('source', type=Path)
    parser.add_argument('target', type=Path)
    args = parser.parse_args()
    try:
        if args.operation == 'archive':
            archive_partitions(args.source, args.target)
        else:
            restore(args.source, args.target)
    except (ValueError, OSError, EOFError, struct.error, zlib.error) as exc:
        parser.error(str(exc))
