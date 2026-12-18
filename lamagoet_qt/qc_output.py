"""Logical QC output bytes; unlike density-file receipts, log hashes predate gzip."""
import gzip
import hashlib
from pathlib import Path
import shutil
import zlib


def _compressed(path):
    return Path(path).name.endswith('.out.gz')


def _stream(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        raise ValueError('Missing/nonregular SCF log: '+str(path))
    return gzip.open(path, 'rb') if _compressed(path) else path.open('rb')


def log_hash(path):
    try:
        with _stream(path) as stream:
            digest = hashlib.file_digest(stream, 'sha256') if hasattr(hashlib, 'file_digest') else None
            if digest is None:
                digest = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024*1024), b''):
                    digest.update(chunk)
            return digest.hexdigest()
    except (EOFError, OSError, zlib.error) as exc:
        raise ValueError('Damaged archived SCF log: '+str(path)) from exc


def select_log(raw):
    raw = Path(raw)
    if raw.suffix != '.out':
        raise ValueError('Expected a logical .out file')
    packed = raw.with_name(raw.name+'.gz')
    if not (packed.exists() or packed.is_symlink()):
        return raw  # Existing per-program missing-file diagnostics apply.
    if packed.is_symlink() or not packed.is_file() or not packed.stat().st_size:
        raise ValueError('Nonregular compressed SCF log')
    if (raw.exists() or raw.is_symlink()) and log_hash(raw) != log_hash(packed):
        raise ValueError('Raw and compressed SCF logs disagree')
    return packed


def read_log(path, errors='strict'):
    try:
        with _stream(path) as stream:
            return stream.read().decode('utf-8', errors).replace('\r\n','\n').replace('\r','\n')
    except (EOFError, OSError, zlib.error) as exc:
        raise ValueError('Damaged archived SCF log: '+str(path)) from exc


def artifact_hashes(files, sha):
    return {key:log_hash(p) if _compressed(p) else sha(p) for key,p in files.items()}


def copy_artifact(source, destination):
    """Stage an ordinary .out for existing consumers, never expand in place."""
    if not _compressed(source):
        return shutil.copy2(source, destination)
    if Path(destination).suffix != '.out':
        raise ValueError('Expected uncompressed SCF staging destination')
    with _stream(source) as inp, Path(destination).open('xb') as out:
        shutil.copyfileobj(inp, out, 1024*1024)
