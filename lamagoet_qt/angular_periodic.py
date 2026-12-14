"""Certify a target-only inner fit for the next CRYSTAL23 HAR step."""
import json
from pathlib import Path

import gemmi
import numpy as np

from .angular_cycle import BOHR, PAIRS, _same, read_accepted_cycle
from .adp_cloud import CloudModel, model_paths
from .positive_cycle import PositiveCycle, _digest, _geometry, _local_cif


def read_periodic_angular(folder, source_cif, *, crystal23=True):
    folder = Path(folder)
    result = read_accepted_cycle(folder)
    if any(row['model'] != 'free_surface' for row in result.targets):
        raise ValueError('Periodic angular HAR requires target-only models')
    summary = {}
    for line in (folder/'curved.summary').read_text().splitlines():
        key, value = line.split(maxsplit=1)
        if key in summary:
            raise ValueError('Duplicate angular summary field')
        summary[key] = value
    if (summary.get('electronic_source') != 'current_har' or
            summary.get('electronic_model') != 'fixed_static_electronic_density'):
        raise ValueError('Not a current-density angular HAR fit')
    files = ['curved.har_geometry', 'curved.uncertainty.json', 'curved.fcf', 'curved.factors']
    target = summary['least_squares_target']
    exti = 'extinction_factor' in summary
    dual = 'lambda_half_fraction' in summary
    if target == 'f2' and not exti and not dual:
        # The original F² solver logs the certificate at the start of each iteration.
        files.append('curved.iterations')
        certificate = np.loadtxt(folder/files[-1], ndmin=2)[-1, 1:4]
    else:
        certificate = [float(summary[k]) for k in
                       ('undamped_metric', 'relative_undamped_step', 'outer_weight_change')]
    if len(certificate) != 3 or not all(0 <= x < lim for x, lim in zip(certificate, (1e-9, 1e-9, 1e-8))):
        raise ValueError('Failed angular HAR convergence certificate')
    unc = json.loads((folder/'curved.uncertainty.json').read_text())
    targets = [(row['target'], row['model']) for row in result.targets]
    if (target not in ('f', 'f2') or target != unc['least_squares_target'] or
            exti != ('extinction_factor' in unc) or not 0 < unc['scaled_design_min_max_singular_ratio'] <= 1
            or len(targets) != int(summary['independent_angular_targets'])):
        raise ValueError('Inconsistent joint angular HAR uncertainty')
    if len(targets) > 1 and unc['target_labels_in_parameter_order'] != [t[0] for t in targets]:
        raise ValueError('Wrong angular covariance target order')
    if exti:
        _same(float(summary['extinction_factor']), unc['extinction_factor'], 'Inconsistent extinction')
    errors = [unc['intensity_scale_esd']] + ([unc['extinction_factor_esd']] if exti else [])
    if dual != ('lambda_half_fraction' in unc):
        raise ValueError('Inconsistent angular λ/2 setting')
    if dual:
        _same(float(summary['lambda_half_fraction']), unc['lambda_half_fraction'], 'Inconsistent angular λ/2 estimate')
        errors.append(unc['lambda_half_fraction_esd'])
    if not all(e > 0 for e in errors) or not np.allclose(
            np.sqrt(np.diag(result.covariance)[-len(errors):]), errors, rtol=1e-10, atol=0):
        raise ValueError('Inconsistent scale/extinction uncertainty')
    direct, asu, fragment, reps = _geometry(folder/'curved.har_geometry')
    if [a.label for a in reps] != result.labels:
        raise ValueError('Inconsistent angular HAR representative order')
    for label, path in model_paths(folder/'curved.model.json'):
        cloud = CloudModel.read(path)
        _same(cloud.direct, direct, 'Angular model cell mismatch')
        atom = reps[result.labels.index(label)]
        _same(cloud.local_u, atom.local, 'Angular local U mismatch')
        for item, a in zip(cloud.data['atoms'], reps, strict=True):
            if (a.label != item['label'] or a.element != item['element']
                    or abs(a.occupancy - item['occupancy']) > 1e-12):
                raise ValueError('Angular HAR atom or occupancy changed')
            _same(item['mean_cartesian'], a.xyz, 'Angular mean mismatch')
            _same(item['total_covariance'], a.total, 'Angular total U mismatch')
    structural = [[*(a.xyz/BOHR), *(a.local[i,j]/BOHR**2 for i,j in PAIRS)] for a in reps]
    _same(result.parameters[:9*len(reps)], np.ravel(structural), 'Angular local state mismatch')
    source = gemmi.cif.read_file(str(source_cif)).sole_block()
    display = gemmi.cif.read_file(str(folder/'curved.cif')).sole_block()
    cif = _local_cif(source, display, direct, asu, crystal23)
    provenance = result.provenance
    if dual:
        _same(float(display.find_value('_tonto_lambda_half_fraction')), unc['lambda_half_fraction'], 'Inconsistent angular CIF λ/2')
        provenance['refine_lambda_half'] = True
    provenance.update(least_squares_target=target, refine_extinction=exti, angular_restart=result.targets)
    provenance['sha256'].update({name: _digest(folder/name) for name in files})
    return PositiveCycle(result.labels, targets, result.parameters, result.covariance, direct,
                         asu, fragment, cif, provenance)
