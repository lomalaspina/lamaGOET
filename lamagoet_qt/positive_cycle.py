"""Joint positive-ADP HAR handoff. Never use display (total) U as local U."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

import gemmi
import numpy as np

from .adp_cloud import CloudModel, model_paths
from .angular_cycle import BOHR, PAIRS, _finite, _same, joint_shift

# CRYSTAL's probe.d12 6/7/8 Å cell is written as 11.338356803528 /
# 13.228082937449 / 15.117809071370 bohr in the archived spin GRED.
# This conversion is ONLY for identifying its original input lattice.
CRYSTAL23_BOHR = 0.5291772083


@dataclass
class Atom:
    label: str
    element: str
    z: int
    asym: int
    representative: int
    isotropic: bool
    occupancy: float
    xyz: np.ndarray
    local: np.ndarray
    total: np.ndarray


@dataclass
class PositiveCycle:
    labels: list[str]
    targets: list[tuple]
    parameters: np.ndarray
    covariance: np.ndarray
    direct: np.ndarray
    asymmetric: list[Atom]
    fragment: list[Atom]
    local_cif: str
    provenance: dict

    def xyz(self, *, crystal):
        """CRYSTAL reads fractional ASU; molecular programs read Cartesian Å."""
        atoms = self.asymmetric if crystal else self.fragment
        rows = [str(len(atoms)), 'Tonto positive-ADP ' + (
            'fractional asymmetric unit' if crystal else 'Cartesian fragment, angstrom')]
        for a in atoms:
            point = np.linalg.solve(self.direct, a.xyz) if crystal else a.xyz
            rows.append(str(a.z) + ' ' + ' '.join(f'{v:.15f}' for v in point))
        return '\n'.join(rows) + '\n'


def _tensor(values):
    u = np.zeros((3, 3))
    for (i, j), value in zip(PAIRS, values, strict=True):
        u[i, j] = u[j, i] = value * BOHR**2
    if np.linalg.eigvalsh(u).min() <= 0:
        raise ValueError('Nonpositive HAR displacement covariance')
    return u


def _geometry(path):
    lines = path.read_text().splitlines()
    if len(lines) < 7 or lines[0] != 'TONTO_POSITIVE_HAR_GEOMETRY_V1':
        raise ValueError('Missing joint HAR geometry header')
    na, nf, units = lines[1].split()
    na, nf = int(na), int(nf)
    if units != 'cartesian_bohr_local_U_total_U_bohr2' or not 1 <= na <= nf or len(lines) != 5 + na + nf:
        raise ValueError('Incorrect HAR geometry dimensions or units')
    direct = BOHR * _finite([line.split() for line in lines[2:5]], (3, 3))
    if np.linalg.det(direct) <= 0:
        raise ValueError('Invalid direct cell')
    atoms = []
    for line in lines[5:]:
        label, el, z, a, rep, iso, *numbers = line.split()
        z, a, rep = int(z), int(a), int(rep)
        values = _finite(numbers, (16,))
        if (not re.fullmatch(r'[A-Za-z0-9_.()-]+', label) or not 1 <= a <= na
                or iso not in ('0', '1') or not 0 <= rep <= na or z <= 0
                or gemmi.Element(el).atomic_number != z or not 0 < values[0] <= 1):
            raise ValueError('Invalid HAR atom identity, occupancy or mapping')
        atom = Atom(label, el, z, a, rep, iso == '1', values[0], BOHR * values[1:4],
                    _tensor(values[4:10]), _tensor(values[10:]))
        if atom.isotropic:
            _same(atom.local, np.eye(3) * np.trace(atom.local) / 3, 'Nonisotropic local U flagged isotropic')
        atoms.append(atom)
    asu, fragment = atoms[:na], atoms[na:]
    for group in (asu, fragment):
        if len({a.label.casefold() for a in group}) != len(group):
            raise ValueError('Duplicated HAR atom label')
    if any(a.asym != i or a.representative for i, a in enumerate(asu, 1)):
        raise ValueError('Invalid ASU order')
    for a in fragment:
        b = asu[a.asym - 1]
        if (a.z, a.isotropic, a.occupancy) != (b.z, b.isotropic, b.occupancy):
            raise ValueError('Fragment differs from asymmetric atom')
    reps = sorted((a for a in fragment if a.representative), key=lambda a: a.representative)
    if [a.representative for a in reps] != list(range(1, na+1)) or len({a.asym for a in reps}) != na:
        raise ValueError('Incomplete unique-fragment mapping')
    return direct, asu, fragment, reps


def _local_cif(source, display, direct, asu, crystal23):
    """Retain the cell setting and anomalous coefficients, not old statistics."""
    doc = gemmi.cif.Document()
    block = doc.add_new_block('positive_HAR_local_input')
    keys = ('length_a', 'length_b', 'length_c', 'angle_alpha', 'angle_beta', 'angle_gamma')
    for name in keys:
        key = '_cell_' + name
        block.set_pair(key, source.find_value(key))
    cell = gemmi.UnitCell(*(gemmi.cif.as_number(source.find_value('_cell_' + k)) for k in keys))
    # A rotated Cartesian frame is allowed, a different metric is not.
    native = np.linalg.cholesky(direct.T @ direct).T
    shown = gemmi.UnitCell(*(gemmi.cif.as_number(display.find_value('_cell_' + k)) for k in keys))
    _same(np.array(shown.orth.mat), native, 'Display and native cell differ')
    expected = native * (CRYSTAL23_BOHR / BOHR) if crystal23 else native
    _same(np.array(cell.orth.mat), expected, 'HAR CIF and native cell differ')
    block.set_pair('_tonto_positive_covariance_role', 'local_Gaussian_not_total')
    block.set_pair('_symmetry_Int_Tables_number', display.find_value('_space_group_IT_number'))
    hm = source.find_value('_symmetry_space_group_name_H-M') or source.find_value('_space_group_name_H-M_alt')
    if hm:
        block.set_pair('_symmetry_space_group_name_H-M', hm)
    ops = list(display.find_values('_space_group_symop_operation_xyz'))
    if not ops:
        raise ValueError('Missing HAR symmetry operations')
    sym = block.init_loop('_symmetry_', ['equiv_pos_as_xyz'])
    for op in ops:
        sym.add_row([op])
    names = ['symbol', 'scat_dispersion_real', 'scat_dispersion_imag']
    dispersion = source.find('_atom_type_', names)
    if dispersion:
        loop = block.init_loop('_atom_type_', names)
        for row in dispersion:
            loop.add_row(list(row))
    site = block.init_loop('_atom_site_', ['label', 'type_symbol', 'fract_x', 'fract_y', 'fract_z',
                                          'U_iso_or_equiv', 'adp_type', 'occupancy'])
    aniso = block.init_loop('_atom_site_aniso_', ['label', 'U_11', 'U_22', 'U_33', 'U_12', 'U_13', 'U_23'])
    inv = np.linalg.inv(direct)
    reciprocal = np.linalg.norm(inv, axis=1)
    for a in asu:
        site.add_row([a.label, a.element, *(f'{v:.17g}' for v in inv @ a.xyz),
                      f'{np.trace(a.local)/3:.17g}', 'Uiso' if a.isotropic else 'Uani', f'{a.occupancy:.17g}'])
        if not a.isotropic:
            u = (inv @ a.local @ inv.T) / np.outer(reciprocal, reciprocal)
            aniso.add_row([a.label, *(f'{u[i,j]:.17g}' for i, j in PAIRS)])
    return doc.as_string()


def _digest(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def read_accepted_cycle(directory, source_cif, *, crystal23=False):
    folder = Path(directory)
    summary = {}
    for line in (folder/'positive.summary').read_text().splitlines():
        key, val = line.split(maxsplit=1)
        if key in summary:
            raise ValueError('Duplicated HAR summary field')
        summary[key] = val
    accepted = dict(status='converged', electronic_source='current_har',
                    electronic_model='fixed_static_electronic_density', har_geometry='positive.har_geometry',
                    uncertainty_status='exported_joint_frozen_weight_approximation')
    if any(summary.get(k) != v for k, v in accepted.items()):
        raise ValueError('Only an interior, converged current-density HAR fit can be continued')
    for k, bound in [('undamped_metric', 1e-9), ('relative_undamped_step', 1e-9), ('outer_weight_change', 1e-8)]:
        if not 0 <= float(summary[k]) < bound:
            raise ValueError('Missing HAR convergence certificate: ' + k)
    direct, asu, fragment, reps = _geometry(folder/'positive.har_geometry')
    labels = [a.label for a in reps]
    manifest = folder/'positive.model.json'
    index = json.loads(manifest.read_text())
    unc = json.loads((folder/'positive.uncertainty.json').read_text())
    target = summary.get('least_squares_target', 'f2')
    exti = 'extinction_factor' in summary
    order = 'all atoms x y z local_U11 U22 U33 U12 U13 U23; target shape blocks; common intensity_scale'
    if target not in ('f', 'f2') or target != unc.get('least_squares_target', 'f2'):
        raise ValueError('HAR observation target does not match covariance')
    if exti:
        order += '; zachariasen_extinction'
        if not float(summary['extinction_factor']) > 0 or not unc.get('extinction_factor_esd', 0) > 0:
            raise ValueError('Missing interior HAR extinction estimate or uncertainty')
        _same(float(summary['extinction_factor']), unc['extinction_factor'], 'HAR extinction differs from covariance')
    dual = 'lambda_half_fraction' in summary
    if dual != ('lambda_half_fraction' in unc):
        raise ValueError('HAR λ/2 setting differs from covariance')
    if dual:
        order += '; lambda_half_fraction'
        if not float(summary['lambda_half_fraction']) > 0 or not unc.get('lambda_half_fraction_esd', 0) > 0:
            raise ValueError('Missing interior HAR λ/2 estimate or uncertainty')
        _same(float(summary['lambda_half_fraction']), unc['lambda_half_fraction'], 'Inconsistent HAR λ/2 estimate')
    if (index.get('schema') != 'tonto.multi-positive-adp' or index.get('joint_refinement') is not True
            or index.get('fit_status') != 'converged' or unc.get('version') != 1
            or unc.get('schema') != 'tonto.multi-positive-adp-uncertainty'
            or unc.get('atom_labels') != labels or index.get('electronic_model') != summary['electronic_model']
            or unc.get('parameter_order') != order):
        raise ValueError('Unsupported model, covariance or atom ordering')
    children = model_paths(manifest)
    if ([label for label, _ in children] != unc['target_labels_in_parameter_order']
            or len(children) != int(summary['independent_targets'])):
        raise ValueError('Joint HAR targets and covariance differ')
    targets, shapes, units, counts = [], [], [], []
    files = ['positive.' + name for name in ('summary', 'har_geometry', 'model.json', 'uncertainty.json',
                                              'cif', 'factors', 'fcf', 'restart')]
    restart = (folder/'positive.restart').read_text().splitlines()
    if (restart[0] != 'TONTO_MULTI_POSITIVE_ADP_RESTART_V1' or int(restart[1]) != len(children)
            or len(restart) != len(children)+2):
        raise ValueError('Invalid joint HAR restart')
    for i, (label, path) in enumerate(children, 1):
        prefix = f'positive.target-{i:06d}'
        if path.name != prefix+'.model.json' or restart[i+1] != prefix+'.restart':
            raise ValueError('HAR restart file order differs from the model')
        files.extend([path.name, restart[i+1]])
        cloud = CloudModel.read(path)
        data = cloud.data
        model = {'tonto.shared-u-mixture-adp':'mixture',
                 'tonto.independent-overtone-adp':'independent_overtone'}[data['schema']]
        if (model != summary['model'] or data['target_label'] != label or data['fit_status'] != 'converged'
                or data['electronic_model'] != summary['electronic_model']):
            raise ValueError('Wrong HAR target model or density')
        atom = reps[labels.index(label)]
        _same(cloud.direct, direct, 'Cloud and restart cells differ')
        _same(cloud.mean, atom.xyz, 'Cloud and restart means differ')
        _same(cloud.local_u, atom.local, 'Cloud and restart local U differ')
        _same(cloud.total_u, atom.total, 'Cloud and restart total U differ')
        if i == 1:
            if [row['label'] for row in data['atoms']] != labels:
                raise ValueError('Cloud atom ordering differs from the joint state')
            for row, a in zip(data['atoms'], reps, strict=True):
                if row['element'] != a.element or abs(row['occupancy']-a.occupancy) > 1e-12:
                    raise ValueError('Cloud atom identity or occupancy changed')
                _same(row['mean_cartesian'], a.xyz, 'Inconsistent fragment mean')
                _same(row['total_covariance'], a.total, 'Inconsistent fragment total tensor')
        enabled = tuple(data.get('overtone_enabled', ()))
        count = 4 if model == 'mixture' else data['dimensions'] + sum(enabled) + 3
        if index['targets'][i-1]['shape_parameter_count'] != count:
            raise ValueError('Incorrect shape block size')
        targets.append((label, model, enabled))
        shapes.extend(_finite(data['shape_parameters'], (count,)))
        units.extend(data['shape_parameter_units'])
        counts.append(count)
    if counts != unc['target_shape_parameter_counts'] or units != unc['shape_parameter_units']:
        raise ValueError('HAR covariance shape order or units differ')
    _same(shapes, unc['shape_parameters'], 'Shape mismatch in covariance')
    scale = float(summary['intensity_scale'])
    if not np.isfinite(scale) or scale <= 0:
        raise ValueError('Invalid HAR intensity scale')
    structural = [[*a.xyz, *(a.local[i,j] for i,j in PAIRS)] for a in reps]
    if target == 'f':
        _same(float(summary['amplitude_scale']), np.sqrt(scale), 'Amplitude and intensity scales differ')
    nuisance = [scale]
    nuisance_esds = [unc['intensity_scale_esd']]
    if exti:
        nuisance.append(float(summary['extinction_factor']))
        nuisance_esds.append(unc['extinction_factor_esd'])
    if dual:
        nuisance.append(float(summary['lambda_half_fraction']))
        nuisance_esds.append(unc['lambda_half_fraction_esd'])
    p = np.r_[np.ravel(structural), shapes, nuisance]
    covariance = _finite(unc['joint_covariance'], (p.size, p.size))
    _same(covariance, covariance.T, 'Non-symmetric HAR covariance', atol=1e-12)
    if np.any(covariance[np.diag(covariance) == 0] != 0):
        raise ValueError('Nonzero covariance with a fixed HAR parameter')
    if np.any(np.diag(covariance) < 0):
        raise ValueError('Negative HAR parameter variance')
    _same(np.sqrt(np.diag(covariance)[9*len(reps):]), [*unc['shape_parameter_esds'], *nuisance_esds],
          'Invalid joint parameter uncertainties')
    source = gemmi.cif.read_file(str(source_cif)).sole_block()
    display = gemmi.cif.read_file(str(folder/'positive.cif')).sole_block()
    _same(float(display.find_value('_tonto_F2_scale_factor')), scale, 'Inconsistent HAR scale')
    if target == 'f' or exti or dual:
        if display.find_value('_refine_ls_structure_factor_coef') != ('F' if target == 'f' else 'Fsqd'):
            raise ValueError('Inconsistent HAR CIF target')
        if exti:
            _same(float(display.find_value('_refine_ls_extinction_coef')), nuisance[1], 'Inconsistent HAR CIF extinction')
        if dual:
            _same(float(display.find_value('_tonto_lambda_half_fraction')), nuisance[-1], 'Inconsistent HAR CIF λ/2')
    local = _local_cif(source, display, direct, asu, crystal23)
    provenance = dict(schema='tonto.positive-har-cycle-state', version=1, outer_convergence_claim=False,
                      source_directory=str(folder.resolve()), source_cif_sha256=_digest(Path(source_cif)),
                      sha256={name:_digest(folder/name) for name in files})
    if target == 'f' or exti or dual:
        provenance.update(least_squares_target=target, refine_extinction=exti)
    if dual:
        provenance['refine_lambda_half'] = True
    state = PositiveCycle(labels, targets, p, covariance, direct, asu, fragment, local, provenance)
    diagnostic = joint_shift(state, state)
    if diagnostic['covariance_rank'] != int(summary['parameters_including_scale']):
        raise ValueError('Joint HAR covariance rank differs from independent parameter count')
    return state


def cycle_shift(previous, current):
    for key in ('least_squares_target', 'refine_extinction', 'refine_lambda_half'):
        if previous.provenance.get(key) != current.provenance.get(key):
            raise ValueError('Positive HAR target, extinction or λ/2 setting changed')
    if previous.labels != current.labels or previous.targets != current.targets:
        raise ValueError('Positive HAR atom or model identity changed')
    _same(previous.direct, current.direct, 'Cell changed between HAR cycles')
    def identity(state):
        return [(a.label, a.z, a.asym, a.representative, a.isotropic, a.occupancy)
                for a in state.asymmetric + state.fragment]
    if identity(previous) != identity(current):
        raise ValueError('Positive HAR atom mapping or refinement constraints changed')
    return joint_shift(previous, current)


def stage_restart(state, destination):
    """Copy the bounded native restart set into a new child directory only."""
    source = Path(state.provenance['source_directory'])
    hashes = state.provenance['sha256']
    for name, expected in hashes.items():
        if _digest(source/name) != expected:
            raise ValueError('Accepted positive HAR result changed: ' + name)
    previous = Path(destination)/'previous'
    previous.mkdir()
    for name, expected in hashes.items():
        if name.endswith('.restart'):
            content = (source/name).read_bytes()
            if hashlib.sha256(content).hexdigest() != expected:
                raise ValueError('HAR restart changed while staging')
            with (previous/name).open('xb') as out:
                out.write(content)
