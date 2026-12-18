"""Transfer a completed Tonto unit-cell difference map to its own result CIFs.

The writer can finish the CIFs before put_minmax_residual_density. Never
re-serialize the CIF: precision, loop order, free text and ESDs must survive.
This module also runs as a standalone script on non-GUI compute nodes.
"""
from __future__ import annotations

import math
import os
from pathlib import Path
import re
import stat
import sys
import tempfile

_FIELDS = {"Maximum": "max", "Minimum": "min", "RMS": "rms"}
_NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[EeDd][+-]?\d+)?"
_MEASURE = re.compile(r"(Maximum|Minimum|RMS)\s*(?:\.{2,}|=)\s*(" + _NUMBER + r")")
_END = re.compile(r'Wall-clock time taken for job\s+"([^"]+)"\s+is\b.*')
_TAG = re.compile(r"(\s*_refine_diff_density_(max|min|rms)[ \t]+)(?:" + _NUMBER +
                  r"|[.?])([ \t]*(?:#[^\r\n]*)?)(\r?\n)?", re.I)


def read_residuals(lines, job, *, section="Unit cell residual density:"):
    """Read one named unit-cell map; the CIF always uses the standard one."""
    result = None
    reading = finished = False
    for line in lines:
        line = line.strip()
        if line == section:
            if finished or reading:
                raise ValueError("incomplete or misplaced residual-density block")
            result, reading = {}, True
        elif line.startswith("Wall-clock time taken for job"):
            footer = _END.fullmatch(line)
            if not footer or finished or footer[1] != job:
                raise ValueError("unexpected Tonto job or multiple runs in stdout")
            finished = True
            reading = False
        elif reading and line and not line.startswith(("- nearest atom", "- distance to it")):
            match = _MEASURE.fullmatch(line)
            if not match or match[1] != tuple(_FIELDS)[len(result)]:
                raise ValueError("invalid or incomplete unit-cell residuals")
            number = match[2].replace("D", "E").replace("d", "e")
            if not math.isfinite(float(number)):
                raise ValueError("nonfinite unit-cell residual")
            result[_FIELDS[match[1]]] = number
            reading = match[1] != "RMS"
    if not finished or not result or len(result) != 3:
        raise ValueError("missing completed Tonto unit-cell residuals")
    low, high, rms = (float(result[key]) for key in ("min", "max", "rms"))
    if high < low or rms < 0 or rms > max(abs(low), abs(high)):
        raise ValueError("inconsistent unit-cell extrema or RMS")
    return result


def _rewrite(source, dest, job, values):
    """Copy verbatim except the three single-line fields in Tonto's data block.

    In particular, never load or reformat the large CIF2 covariance arrays.
    """
    block = in_text = has_fit = changed = False
    found = set()
    newline = b"\n"
    for raw in source:
        if raw.startswith(b";"):
            in_text = not in_text
        elif not in_text and raw.lstrip().startswith((b"_", b"d", b"D")):
            key = raw.split(None, 1)[0].lower()
            if key.startswith(b"data_"):
                if block or key != b"data_" + job.encode().lower():
                    raise ValueError("ambiguous or wrong Tonto CIF data block")
                block = True
                if raw.endswith(b"\r\n"):
                    newline = b"\r\n"
            elif key == b"_refine_ls_number_reflns":
                has_fit = True
            elif key in (b"_refine_diff_density_max", b"_refine_diff_density_min", b"_refine_diff_density_rms"):
                m = _TAG.fullmatch(raw.decode("latin1"))
                if not m or not block or m[2].lower() in found:
                    raise ValueError("duplicate or unsupported residual tag layout")
                field = m[2].lower()
                found.add(field)
                patched = (m[1] + values[field] + m[3] + (m[4] or "")).encode("latin1")
                changed |= patched != raw
                raw = patched
        dest.write(raw)
    if not block or in_text:
        raise ValueError("not a complete single-block Tonto CIF")
    if found and found != set(values):
        raise ValueError("partially written residual-density tags")
    if not found and has_fit:
        dest.write(newline)
        for key, value in values.items():
            dest.write(f"_refine_diff_density_{key:<15}{value}".encode() + newline)
        changed = True
    return changed


def _identity(path):
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1:
        raise ValueError(f"expected a regular, unlinked Tonto file: {path}")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_mode


def update(directory, job):
    """Called only after a successful run, before archival and fingerprinting."""
    if not job or Path(job).name != job:
        raise ValueError("expected the Tonto job name, not a path")
    directory = Path(directory)
    output = directory / "stdout"
    log_identity = _identity(output)
    with output.open(encoding="utf-8", errors="replace") as stream:
        values = read_residuals(stream, job)
    # Check the whole family before replacing any file. Do not glob earlier
    # cycles or touch user-supplied JOBNAME.cif / model restart files.
    with tempfile.TemporaryDirectory(dir=directory, prefix=".residual-cifs-") as tmp:
        pending = {}
        for suffix in ("archive.cif", "fractional.cif1", "cartesian.cif2"):
            path = directory / f"{job}.{suffix}"
            if suffix != "archive.cif" and not os.path.lexists(path):
                continue
            identity = _identity(path)
            staged = Path(tmp) / path.name
            with path.open("rb") as source, staged.open("xb") as dest:
                changed = _rewrite(source, dest, job, values)
            if changed:
                staged.chmod(stat.S_IMODE(identity[-1]))
                pending[path] = identity
        if _identity(output) != log_identity:
            raise ValueError("Tonto output changed during residual update")
        for path, initial in pending.items():
            if _identity(path) != initial:
                raise ValueError(f"CIF changed during residual update: {path}")
        for path in pending:
            os.replace(Path(tmp) / path.name, path)
    return values


if __name__ == "__main__":
    try:
        update(Path.cwd(), sys.argv[1])
    except (OSError, ValueError, IndexError) as exc:
        sys.exit(f"Cannot update Tonto residual-density CIF fields: {exc}")
