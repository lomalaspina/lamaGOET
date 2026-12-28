"""Read the ordinary ha_fit certificate and its joint, native-unit covariance."""
import json
import re
from pathlib import Path

import gemmi
import numpy as np

from .adp_cloud import model_paths
from .angular_cycle import BOHR, PAIRS, _same, joint_shift
from .normal_ha import FAMILIES, labels
from .curved_job import enabled
from .positive_cycle import PositiveCycle, _digest, _geometry, _local_cif


def _summary(path):
    result = {}
    ordered = []
    for line in path.read_text().splitlines():
        key, value = line.split(maxsplit=1)
        if key == 'total_U_fragment_bohr2':
            ordered.append(value.split()[0])
        elif key in result:
            raise ValueError('Repeated joint ha_fit summary field')
        else:
            result[key] = value
    metric, relative, weights, ratio = map(float, result['certificate'].split())
    if (result['status'] not in ('converged', 'constrained_converged') or not 0 <= metric < 1e-9 or
            not 0 <= relative < 1e-9 or not 0 <= weights < 1e-8 or not 0 < ratio <= 1):
        raise ValueError('Missing or invalid joint ha_fit convergence certificate')
    return result, ordered


def _site_chart(rotations):
    """Recognize the same full Cartesian stabilizers as Tonto; not just order."""
    ops = np.asarray(rotations, float)
    if ops.ndim != 3 or ops.shape[1:] != (3, 3) or not len(ops) or not np.isfinite(ops).all():
        raise ValueError('Invalid mixture site rotations')
    eye = np.eye(3)
    turn = np.array([[0,-1,0],[1,0,0],[0,0,1]])
    four = [np.linalg.matrix_power(turn,i) for i in range(4)]
    for group in ([eye,-eye], four, four+[-op for op in four]):
        if len(ops) == len(group) and all(np.any(np.max(abs(ops-g), axis=(1,2)) < 1e-12) for g in group):
            return len(group)
    return 0


def _boundary(report, counts, shape, nx, rank, cov, path):
    """Verify the native symmetry chart. Missing directions never have ESDs."""
    keys = {'uncertainty', 'excluded_shape_indices', 'free_shape_parameters',
            'site_chart_orders', 'boundary_slopes', 'boundary_quartics'}
    if report['status'] == 'converged':
        if keys.intersection(report):
            raise ValueError('Unexpected boundary data on a regular fit')
        return {}, None
    if (report['family'] != 'mixture' or not keys.issubset(report)
            or report['uncertainty'] != 'tangent_only' or set(counts) != {4}):
        raise ValueError('Missing or unsupported normal HAR tangent certificate')
    orders = list(map(int, report['site_chart_orders'].split()))
    slopes = list(map(float, report['boundary_slopes'].split()))
    quartics = np.asarray(report['boundary_quartics'].split(),float).reshape(len(counts),5)
    if not np.isfinite(quartics).all():
        raise ValueError('Nonfinite symmetry quartic')
    if len(orders) != len(counts) or len(slopes) != len(counts) or not np.isfinite(slopes).all():
        raise ValueError('Incomplete boundary certificate')
    excluded, kinds = [], []
    for i, (order, slope) in enumerate(zip(orders, slopes)):
        j = 4*i
        axis = order in (4,8) and shape[j] == shape[j+1] == 0
        equal = order in (2,8) and shape[j+3] == 0
        if order not in (0, 2, 4, 8) or (axis and shape[j+3] == 0 and not equal):
            raise ValueError('Unsupported fourfold site')
        if axis:
            excluded.extend([j, j+1])
        if equal:
            excluded.append(j+3)
        # Same cutoffs as axis_certificate: transverse Hessian = 2*slope.
        if (equal and slope <= 1e-9 or axis and 2*slope <= 1e-9
                or not (equal or axis) and slope != 0):
            raise ValueError('Invalid boundary curvature')
        c, u, v, a, b = quartics[i]
        if equal and axis:
            lower = c - np.hypot(u,v)
            if (lower <= 1e-9 or a <= 1e-9 or b + 2*np.sqrt(a)*np.sqrt(lower) <= 1e-9
                    or not np.isclose(slope,lower,rtol=1e-12,atol=0)):
                raise ValueError('Invalid mixed population/transverse quartic')
            kinds.append('joint_quartic')
        elif equal and order == 2:
            if a != slope or any((c,u,v,b)):
                raise ValueError('Invalid inversion-site quartic')
            kinds.append('population_quartic')
        else:
            if np.any(quartics[i]):
                raise ValueError('Unexpected quartic on ordinary boundary')
            kinds.append('population_quadratic' if equal else 'transverse_quadratic' if axis else 'regular')
    indices = [v+1 for v in excluded]
    free = len(shape)-len(excluded)
    if (not excluded or list(map(int, report['excluded_shape_indices'].split())) != indices
            or int(report['free_shape_parameters']) != free or np.any(cov[nx+np.array(excluded)] != 0)):
        raise ValueError('Invalid boundary covariance mask')
    rows, masks = [], []
    with path.open() as stream:
        for line in stream:
            if not line.startswith('#'):
                break
            if line.startswith('# Tangent only;'):
                masks.append(list(map(int, line.split(':', 1)[1].split())))
            if line.startswith('# Structural tangent:'):
                rows.append(list(map(float, line.split(':', 1)[1].split())))
    jac = np.asarray(rows)
    n = rank-free-(len(cov)-nx-len(shape))
    if (masks != [indices] or n <= 0 or jac.shape != (nx,n)
            or not np.isfinite(jac).all() or np.linalg.matrix_rank(jac) != n):
        raise ValueError('Invalid structural tangent or mask')
    recon = jac @ np.linalg.lstsq(jac, cov[:nx], rcond=None)[0]
    if not np.allclose(recon, cov[:nx], rtol=1e-11, atol=1e-14):
        raise ValueError('Covariance outside structural tangent')
    return dict(uncertainty='tangent_only', tangent_rank=rank, site_chart_orders=orders,
                boundary_quartics=quartics.tolist(), boundary_kinds=kinds,
                boundary_slopes=slopes, normal_shape_indices_zero_based=excluded), jac


def _flack_result(folder, job):
    """Record the CIF report, not a new least-squares parameter or an assumed zero."""
    text = (folder/'stdin').read_text()
    if not re.search(r'(?im)^\s*calculate_flack_parameter\s*=\s*true\s*$', text):
        raise ValueError('The requested post-refinement Flack analysis is missing from stdin')
    block = gemmi.cif.read_file(str(folder/(job+'.archive.cif'))).sole_block()
    value = block.find_value('_refine_ls_abs_structure_Flack')
    details = gemmi.cif.as_string(block.find_value('_refine_ls_abs_structure_details') or '')
    count = re.search(r'Flack x determined using\s+(\d+)\s+quotients', details)
    if value in ('.', '?') and not count:
        return {'status':'unavailable'}
    if (not count or int(count[1]) < 1 or not value
            or not np.isfinite(gemmi.cif.as_number(value))):
        raise ValueError('Invalid post-refinement Flack report in the archive CIF')
    return {'status':'reported', 'cif_value':value, 'quotients':int(count[1])}


def read_cycle(directory, source_cif, *, opts, crystal23=False):
    folder = Path(directory)
    family = FAMILIES[opts['CURVED_MODEL']]
    tags = labels(opts)
    report, ordered = _summary(folder/'ha_adp.summary')
    if (report['family'] != family or report['solver'] != opts['TONTO_LEAST_SQUARES_SOLVER']
            or report['target'] != opts['TONTO_REFINEMENT_TARGET'] or ordered != tags):
        raise ValueError('Normal ha_fit changed the model, solver, objective or ASU target order')
    if (('extinction_factor' in report) != enabled(opts.get('EXTI'))
            or ('lambda_half_fraction' in report) != enabled(opts.get('LAMBDA_HALF'))):
        raise ValueError('Tonto did not apply the selected extinction or λ/2 option')
    direct, asu, fragment, reps = _geometry(folder/'ha_adp.geometry')
    names = [a.label for a in asu]
    local = gemmi.cif.read_file(str(folder/'ha_adp.local.cif')).sole_block()
    source = gemmi.cif.read_file(str(source_cif)).sole_block()
    molecular = opts.get('SCFCALCPROG') in {'Tonto','OCC','Gaussian','Orca'} and opts.get('FACTOR_MODE') != 'replay'
    if molecular:
        if crystal23 or (opts['SCFCALCPROG'] == 'Tonto' and
                         not np.isfinite(float(report.get('scf_energy_hartree','nan')))):
            raise ValueError('Missing converged native molecular SCF')
        handoff = gemmi.cif.read_file(str(folder/'ha_adp.fragment.cif1')).sole_block()
        if (handoff.find_value('_tonto_ha_geometry_scope') != 'molecular_fragment'
                or handoff.find_value('_tonto_positive_covariance_role') != 'local_Gaussian_not_total'
                or [gemmi.cif.as_string(v) for v in handoff.find_values('_atom_site_label')]
                != [a.label for a in fragment]):
            raise ValueError('Incomplete molecular fragment or wrong local-U role')
    if (local.find_value('_tonto_ha_geometry_scope') != 'asymmetric_unit'
            or local.find_value('_tonto_positive_covariance_role') != 'local_Gaussian_not_total'
            or [gemmi.cif.as_string(v) for v in local.find_values('_atom_site_label')] != names
            or [gemmi.cif.as_string(v) for v in source.find_values('_atom_site_label')]
            != ([a.label for a in fragment] if molecular else names)):
        raise ValueError('Changed ASU labels, order or local tensor role')
    # Keep the input cell (CRYSTAL uses a slightly different bohr) and
    # transform native local U in the same frame as the refinement.
    local_cif = _local_cif(source, local, direct, asu, crystal23,
                           cp2k=opts.get('SCFCALCPROG') == 'CP2K' and opts.get('FACTOR_MODE') != 'replay')
    if molecular:
        local_cif = (folder/'ha_adp.fragment.cif1').read_text()
    restart = (folder/'ha_adp.restart').read_text()
    if ('TONTO_JOINT_HA_LOCAL_V2' not in restart or not restart.rstrip().endswith('END_LOCAL_V2')
            or re.findall(r"(?m)^targets\(\d+\)='([^']+)'", restart) != tags):
        raise ValueError('Missing or mismatched V2 local-U restart')
    counts = list(map(int, re.findall(r'(?m)^parameters\(1:(\d+),\d+\)=', restart)))
    nx, ns, rank = map(int, report['parameters'].split())
    shape = list(map(float, report['shape'].split()))
    if (nx != 9*len(reps) or len(counts) != len(tags) or ns != len(shape) or sum(counts) != ns):
        raise ValueError('Inconsistent normal ha_fit dimensions')
    values = []
    for a in reps:
        values.extend(a.xyz/BOHR)
        values.extend(a.local[i,j]/BOHR**2 for i,j in PAIRS)
    values.extend(shape)
    extra = ('intensity_scale', 'extinction_factor', 'lambda_half_fraction')
    values.extend(float(report[k]) for k in extra if k in report)
    covpath = folder/'ha_adp.covariance'
    with covpath.open() as stream:
        heading = stream.readline()
        flags = stream.readline().split()[-3:]
        atoms = [stream.readline().strip() for a in reps]
    if ('Unique fragment x y z U11 U22 U33 U12 U13 U23' not in heading
            or flags != ['T' if k in report else 'F' for k in extra]
            or atoms != [f'# Atom {i} {a.label}' for i,a in enumerate(reps, 1)]):
        raise ValueError('Wrong covariance layout, nuisance columns or fragment order')
    cov = np.loadtxt(covpath)
    if (cov.shape != (len(values),len(values)) or not np.isfinite(values).all()
            or not np.isfinite(cov).all() or np.any(np.diag(cov)<0) or not np.array_equal(cov, cov.T)):
        raise ValueError('Invalid joint covariance or parameter vector')
    if np.any(cov[np.diag(cov)==0] != 0):
        raise ValueError('Nonzero cross covariance for a zero-variance parameter')
    prefix = {'angular':'curved', 'lissajous':'lissajous'}.get(family,'positive')
    manifest = folder/(prefix+'.model.json')
    boundary, jac = _boundary(report, counts, shape, nx, rank, cov, covpath)
    if boundary and json.loads(manifest.read_text()).get('fit_status') != report['status']:
        raise ValueError('Boundary status and model disagree')
    paths = model_paths(manifest)
    by_name = {names[a.asym-1]:a for a in reps}
    if [label for label,_ in paths] != [by_name[t].label for t in tags]:
        raise ValueError('Cloud and ASU targets do not correspond')
    for i, (tag, (label,path)) in enumerate(zip(tags,paths)):
        cloud = json.loads(path.read_text())
        if boundary:
            if _site_chart(cloud.get('site_rotations')) != boundary['site_chart_orders'][i]:
                raise ValueError('Site chart and model stabilizer disagree')
            seed = np.asarray(shape[4*i:4*i+4])
            if (not np.allclose(cloud['separation_A'],seed[:3]*BOHR,rtol=1e-10,atol=1e-12)
                    or seed[3] > 0 or not np.isclose(cloud['mixture_weight'],
                        np.exp(seed[3])/(1+np.exp(seed[3])),rtol=1e-12,atol=0)):
                raise ValueError('Symmetry certificate and mixture parameters disagree')
        if cloud.get('target_label') != label or cloud.get('fit_status') != report['status']:
            raise ValueError('Invalid normal HAR target model')
        atom = by_name[tag]
        _same(cloud['local_covariance'],atom.local,'Local U and model disagree')
        _same(cloud['total_covariance'],atom.total,'Total U and model disagree')
        _same(cloud['mean_cartesian'],atom.xyz,'Cloud mean and fragment disagree')
    files = [folder/('ha_adp.'+kind) for kind in (
        'summary','observations','geometry','covariance','local.cif','fragment.cif1','restart')]
    files += [manifest, *(path for _,path in paths), Path(source_cif)]
    files += [folder/(opts['JOBNAME']+'.archive.'+kind) for kind in ('fcf','cif')]
    # A saved-factor fit has no QC loop. Only that route writes in-fit
    # maps. Current-density HAR evaluates them after the last SCF.
    replay = opts.get('FACTOR_MODE') == 'replay'
    compare = replay and enabled(opts.get('SHELXL_RESIDUAL_MAP'))
    if replay and (compare or enabled(opts.get('RESDENS'))):
        files.append(folder/(opts['JOBNAME']+'.residual_density,cell.cube'))
    if compare:
        files.append(folder/(opts['JOBNAME']+'.shelxl_residual_density,cell.cube'))
    if any(p.is_symlink() or not p.stat().st_size for p in files):
        raise ValueError('Invalid normal HAR output file')
    provenance = dict(least_squares_target=report['target'], solver=report['solver'],
                      refine_extinction='extinction_factor' in report,
                      refine_lambda_half='lambda_half_fraction' in report,
                      parameters=rank,sha256={p.name:_digest(p) for p in files})
    if molecular and opts['SCFCALCPROG']=='Tonto':
        provenance['scf_energy_hartree'] = float(report['scf_energy_hartree'])
    if enabled(opts.get('CALCULATE_FLACK_PARAMETER')):
        provenance['post_refinement_flack'] = _flack_result(folder, opts['JOBNAME'])
    provenance.update(boundary)
    state = PositiveCycle(names, list(zip(tags,[family]*len(tags),counts)), np.array(values),
                          cov, direct, asu, fragment, local_cif, provenance, structural_jacobian=jac)
    if joint_shift(state,state)['covariance_rank'] != rank:
        raise ValueError('Joint covariance rank differs from the refined parameter count')
    return state


def verify_replay(folder, opts):
    """Use the same certificate as an HAR cycle, without claiming outer convergence."""
    if opts.get('FACTOR_MODE') != 'replay':
        raise ValueError('Expected a saved-factor refinement')
    state = read_cycle(folder, folder/'reference.cif', opts=opts)
    return dict(mode='fit_saved_factors', outer_convergence_claim=False, result=state.provenance)


if __name__ == '__main__':
    from .job_options import load_job_options
    import sys
    try:
        receipt = verify_replay(Path.cwd(), load_job_options(Path('job_options.snapshot.txt')))
        with Path('verified-fit.json').open('x') as stream:
            json.dump(receipt, stream, indent=2, allow_nan=False)
            stream.write('\n')
    except (KeyError, OSError, ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
        sys.exit(f'Saved-factor result not certified: {exc}')
