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
    if (result['status'] != 'converged' or not 0 <= metric < 1e-9 or
            not 0 <= relative < 1e-9 or not 0 <= weights < 1e-8 or not 0 < ratio <= 1):
        raise ValueError('Missing or invalid joint ha_fit convergence certificate')
    return result, ordered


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
    paths = model_paths(manifest)
    by_name = {names[a.asym-1]:a for a in reps}
    if [label for label,_ in paths] != [by_name[t].label for t in tags]:
        raise ValueError('Cloud and ASU targets do not correspond')
    for tag, (label,path) in zip(tags,paths):
        cloud = json.loads(path.read_text())
        if cloud.get('target_label') != label or cloud.get('fit_status') != 'converged':
            raise ValueError('Invalid normal HAR target model')
        atom = by_name[tag]
        _same(cloud['local_covariance'],atom.local,'Local U and model disagree')
        _same(cloud['total_covariance'],atom.total,'Total U and model disagree')
        _same(cloud['mean_cartesian'],atom.xyz,'Cloud mean and fragment disagree')
    files = [folder/('ha_adp.'+kind) for kind in (
        'summary','observations','geometry','covariance','local.cif','fragment.cif1','restart')]
    files += [manifest, *(path for _,path in paths), Path(source_cif)]
    files += [folder/(opts['JOBNAME']+'.archive.'+kind) for kind in ('fcf','cif')]
    compare = enabled(opts.get('SHELXL_RESIDUAL_MAP'))
    if compare or enabled(opts.get('RESDENS')):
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
    state = PositiveCycle(names, list(zip(tags,[family]*len(tags),counts)), np.array(values),
                          cov, direct, asu, fragment, local_cif, provenance)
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
