"""Replay a static atomic partition. No job scripts or paths are read from the file."""
import argparse
from fractions import Fraction
import gzip
import math
from pathlib import Path
import re
import struct
import zlib
import numpy as np

from .cube_grid import ELEMENTS
from .job_options import load_job_options

_HEADER = struct.Struct("<32s4i128s128s9d")
_ATOM = struct.Struct("<128s2i13d")
_BOHR = .5291772108  # Tonto's conversion, not the displayer's rounded value


def _symmetry_xyz(matrix):
    """Express a stored fractional Seitz operation, including its setting."""
    rotation = matrix[:3, :3]
    if (not np.isfinite(matrix).all() or not np.array_equal(matrix[3], [0, 0, 0, 1])
            or np.any(np.abs(rotation) > 3) or np.any(rotation != np.rint(rotation))
            or abs(round(np.linalg.det(rotation))) != 1):
        raise ValueError('Invalid symmetry operation in saved factors')
    xyz = []
    for row, offset in zip(rotation.astype(int), matrix[:3, 3]):
        terms = ''.join(('+' if k > 0 else '-') + ('' if abs(k) == 1 else f'{abs(k)}*') + axis
                        for k, axis in zip(row, 'xyz') if k)
        translation = Fraction(float(offset)).limit_denominator(144)
        if abs(offset - float(translation)) > 1e-12:
            # Keep a non-standard origin shift, not an approximate fraction.
            translation = float(offset)
        if translation:
            terms += ('+' if translation > 0 else '') + str(translation)
        xyz.append(terms.lstrip('+'))
    return ','.join(xyz)


def expected_size(header):
    """Bound a gzip expansion using the same V1 dimensions as plain input."""
    if len(header) != _HEADER.size:
        raise ValueError('Incomplete atomic factor header')
    magic, n, count, ops, ns, *_ = _HEADER.unpack(header)
    if (magic.rstrip() != b'TONTO_ATOMIC_FF_V1_BOHR' or min(n, count, ops) < 1
            or count > 100000 or ns != ops * 16):
        raise ValueError('Invalid or incompatible Tonto atomic factor file')
    return _HEADER.size + 4 + count * _ATOM.size + ns * 8 + (24 + 16 * count) * n


def reference_sites(path):
    """Read just the ASU records for preflight, not the large factor array.

    This is not an integrity check. Restore/geometry still verify the complete
    table before use, and Tonto checks the reference again.
    """
    opener = gzip.open if Path(path).suffix.lower() == '.gz' else open
    try:
        with opener(path, 'rb') as stream:
            header = stream.read(_HEADER.size)
            expected_size(header)
            count = _HEADER.unpack(header)[2]
            sites = []
            for _ in range(count):
                record = stream.read(_ATOM.size)
                if len(record) != _ATOM.size:
                    raise ValueError('Incomplete atomic factor site records')
                label, z, *_ = _ATOM.unpack(record)
                if not 0 < z < len(ELEMENTS):
                    raise ValueError('Invalid atomic number in saved factor site records')
                sites.append((label.decode('ascii').strip(), ELEMENTS[z]))
            return sites
    except (EOFError, zlib.error, gzip.BadGzipFile) as exc:
        raise ValueError('Cannot read compressed atomic factor site records') from exc


def reference_labels(path):
    return [label for label, _ in reference_sites(path)]


def geometry(path):
    """Recover the exact reference frame; native code independently verifies it."""
    with Path(path).open('rb') as stream:
        size = stream.seek(0, 2)
        if size < _HEADER.size + 4:
            raise ValueError('Incomplete atomic factor file')
        stream.seek(0)
        header = stream.read(_HEADER.size)
        if size != expected_size(header):
            raise ValueError('Invalid or incompatible Tonto atomic factor file')
        magic, n, count, ops, ns, group, partition, *cell = _HEADER.unpack(header)
        stream.seek(0)
        left, crc = size - 4, 0
        while left:
            block = stream.read(min(left, 1048576))
            if not block:
                raise ValueError('Incomplete atomic factor file')
            left -= len(block)
            crc = zlib.crc32(block, crc)
        if stream.read() != struct.pack('<I', crc):
            raise ValueError('Saved atomic factor checksum failed')
        stream.seek(_HEADER.size)
        group = group.decode('ascii').strip()
        if not re.fullmatch(r'[a-zA-Z0-9/ :.+_()-]+', group):
            raise ValueError('Unsupported Hermann–Mauguin setting')
        d = np.array(cell).reshape(3, 3).T
        inverse = np.linalg.inv(d)
        lengths = np.linalg.norm(d, axis=0)
        unit = d / lengths
        axes = inverse / np.linalg.norm(inverse, axis=1)[:, None]
        data = ['data_fixed_partition', f"_symmetry_space_group_name_H-M '{group}'"]
        for i, name in enumerate('abc'):
            data.append(f'_cell_length_{name} {lengths[i]*_BOHR:.16g}')
        for i, name in enumerate(('alpha', 'beta', 'gamma')):
            angle = math.degrees(math.acos(unit[:, (i+1)%3] @ unit[:, (i+2)%3]))
            data.append(f'_cell_angle_{name} {angle:.16g}')
        data += ['loop_'] + ['_atom_site_' + name for name in (
            'label', 'type_symbol', 'fract_x', 'fract_y', 'fract_z',
            'U_iso_or_equiv', 'adp_type', 'occupancy')]
        adps = ['loop_', '_atom_site_aniso_label'] + [
            '_atom_site_aniso_U_' + ij for ij in ('11','22','33','12','13','23')]
        labels = set()
        for _ in range(count):
            raw, z, mult, occ, *values = _ATOM.unpack(stream.read(_ATOM.size))
            label = raw.decode('ascii').strip()
            if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_'.()+-]*", label)
                    or label.casefold() in labels or not 0 < z < len(ELEMENTS)
                    or mult < 1 or not np.isfinite([occ, *values]).all()):
                raise ValueError('Invalid, duplicate or unsupported atomic factor label/site')
            labels.add(label.casefold())
            xyz = inverse @ values[:3]
            tensor = np.array(values[3:]).reshape(3,3) * _BOHR**2
            u = axes @ tensor @ axes.T
            data.append(' '.join([label, ELEMENTS[z], *(f'{v:.16g}' for v in xyz),
                                  f'{tensor.trace()/3:.16g}', 'Uani', f'{occ:.16g}']))
            adps.append(label + ' ' + ' '.join(f'{u[i,j]:.16g}' for i,j in
                                              [(0,0),(1,1),(2,2),(0,1),(0,2),(1,2)]))
        # The GUI resolves targets/bonds from explicit operations, never by
        # guessing a setting from the Hermann–Mauguin symbol. Fortran writes
        # (4,4,n) in column-major order, with translation in column four.
        matrices = np.frombuffer(stream.read(ns * 8), dtype='<f8').reshape(ops, 4, 4)
        symmetry = ['loop_', '_space_group_symop_id', '_space_group_symop_operation_xyz']
        symmetry.extend(f"{i} '{_symmetry_xyz(matrix.T)}'" for i, matrix in enumerate(matrices, 1))
        return '\n'.join(data + adps + symmetry) + '\n'


def validate(options):
    if options.get('FACTOR_MODE', 'off') not in ('save', 'replay'):
        raise ValueError('Unknown saved factor mode')
    from .curved_job import enabled
    for key in ('ONLYIAMTONTO', 'XCWONLY', 'XCW', 'XWR', 'POWDER_HAR', 'PLOT_TONTO'):
        if enabled(options.get(key)):
            raise ValueError(f'{key} is not a rigid-atom HAR refinement')
    if options.get('PARTITION_MODEL') in ('observed', 'oc-observed'):
        raise ValueError('Observed-density reconstruction cannot be replaced by static factors')
    if options['FACTOR_MODE'] == 'save':
        if (options.get('CURVED_MODEL', 'off') != 'off'
                and options.get('CURVED_ELECTRONIC_SOURCE') != 'current_har'):
            raise ValueError('Save factors in a normal HAR or a current-density joint HAR, not a standalone ADP job')
        if int(options.get('NUMPROCTONTO', 1)) != 1:
            raise ValueError('Use one Tonto process when saving atomic factors')
        return
    if not options.get('FACTOR_FILE'):
        raise ValueError('Choose the saved Tonto atomic factor file')
    if options.get('QC_REUSE_DIRECTORY'):
        raise ValueError('Choose either a QC archive or saved factors, not both')
    for key in ('FINITE_WAVEFUNCTION_EXPORT', 'PERIODIC_WAVEFUNCTION_EXPORT', 'OUTPUT_HIRSHFELD_ATOM_CUBES'):
        if enabled(options.get(key)):
            raise ValueError(f'{key} requires a wavefunction or density, not just atomic factors')


def prepare(options, source):
    """Build only trusted data, never executable input supplied by an archive."""
    from .curved_job import validate_options
    options = dict(options, CURVED_ELECTRONIC_SOURCE='current_har')
    validate(options)
    validate_options(options)
    cif = Path('reference.cif')
    with cif.open('x') as stream:
        stream.write(geometry(source))
    model = options['CURVED_MODEL']
    if model == 'off':
        return
    from . import normal_ha
    start = normal_ha.make_namelist(options, cif)
    with Path('model.nml').open('x') as stream:
        stream.write(start)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('options', type=Path)
    parser.add_argument('source', type=Path)
    args = parser.parse_args()
    try:
        prepare(load_job_options(args.options), args.source)
    except (ValueError, OSError, struct.error, np.linalg.LinAlgError) as exc:
        parser.error(str(exc))
