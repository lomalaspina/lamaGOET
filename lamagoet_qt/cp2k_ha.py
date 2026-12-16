"""Recover the actual CP2K input precision, not guessed digits from a MO_KP dump."""
from pathlib import Path
import json
import re
import shutil

import numpy as np

# CP2K physcon.F, not Tonto's Bohr radius.
CP2K_BOHR = 0.52917720859


def _exact_geometry(cif, geometry):
    from cif_to_cp2k import read_expanded_structure

    cell, atoms, _, _ = read_expanded_structure(Path(cif))
    # Match the input writer's SCALED representation exactly, including order.
    def printed(row):
        return [float(f'{v:.14f}') for v in row]

    expected = dict(cell_A=[printed(row) for row in cell], atoms=[
        dict(element=el, fractional=printed(pos)) for el, pos in atoms])
    if geometry != expected:
        raise ValueError('CP2K input cell or ordered atom geometry differs from the fit CIF')
    return np.array(geometry['cell_A']) / CP2K_BOHR, geometry['atoms']


def _restore_header(src, out, cell, atoms):
    """Verify all six-decimal round trips before supplying the exact coordinates."""
    def fields():
        return src.readline().decode('ascii').split()

    def vector(cols, expected):
        if len(cols) != 3 or any(not re.fullmatch(r'-?\d+\.\d{6}', x) for x in cols):
            raise ValueError('Unknown MO_KP coordinate precision')
        if any(float(x) != float(f'{v:.6f}') for x, v in zip(cols, expected)):
            raise ValueError('MO_KP geometry does not round-trip to the CP2K input')
        return [f'{v:.17g}' for v in expected]

    found = False
    for _ in range(32):
        line = src.readline()
        if not line:
            break
        out.write(line)
        if line.startswith(b'# DIMENSIONS:'):
            found = int(line.split(b'=')[1].split()[0]) == len(atoms)
        if line.strip() == b'# CELL_VECTORS [Bohr]':
            break
    if not found or line.strip() != b'# CELL_VECTORS [Bohr]':
        raise ValueError('Expected a matching native MO_KP cell and atom count')
    for row in cell:
        out.write((' '.join(vector(fields(), row))+'\n').encode())
    line = src.readline()
    if not line.startswith(b'# ATOM_LIST:') or b'X [Bohr]' not in line:
        raise ValueError('Unknown MO_KP atom list')
    out.write(line)
    for i, atom in enumerate(atoms, 1):
        row = fields()
        if len(row) != 9 or row[0] != str(i) or row[1] != atom['element']:
            raise ValueError('CP2K ordered MO_KP atom identity changed')
        row[4:7] = vector(row[4:7], np.asarray(atom['fractional']) @ cell)
        out.write((' '.join(row)+'\n').encode())
    # Basis and electronic data are opaque: never parse or rewrite any of them.
    shutil.copyfileobj(src, out, 1 << 20)


def stage_geometry(folder, mokp, density, job):
    from lamagoet_tools.cp2k_archive_contract import regular, subsystem
    base = mokp.parent
    stem = f'{density}.{job}'
    if (base/'qc-reuse.json').exists():
        receipt = json.loads(regular(base/(stem+'.cp2k-archive.json')).read_text())
        geometry = receipt['input']['geometry']
    else:
        geometry = subsystem(regular(base/(stem+'.subsys.inc')).read_text())
    cell, atoms = _exact_geometry(folder/'input.cif', geometry)
    target = folder/'geometry-from-input.mokp'
    with regular(mokp).open('rb') as src, target.open('xb') as out:
        _restore_header(src, out, cell, atoms)
    return target.resolve()
