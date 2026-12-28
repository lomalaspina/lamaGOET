"""Bind final-SCF maps to one accepted model, not a new least-squares fit."""
import json
import math
import os
from pathlib import Path
import shutil

import numpy as np

from .curved_job import enabled
from .normal_cycle import _summary
from .positive_cycle import _digest
from .residual_cif import update, read_residuals


def verify_convergence(prior, info):
    if (info['converged'] is not True or info['step'] < 2
            or (prior/'converged.json').is_symlink()
            or (prior/'converged.json').read_bytes() != (prior/'accepted.json').read_bytes()):
        raise ValueError('No matching converged HAR fit for final SCF')


def stage_profile(prior, folder, state):
    report, _ = _summary(prior/'ha_adp.summary')
    names = ['intensity_scale', 'extinction_factor', 'lambda_half_fraction']
    flags = ' '.join('T' if key in report else 'F' for key in names)
    values = ' '.join(report.get(key, '0' if key!='intensity_scale' else '1') for key in names)
    obs = folder/'accepted.observations'
    shutil.copyfile(prior/'ha_adp.observations', obs)
    if (_digest(obs) != state.provenance['sha256']['ha_adp.observations'] or
            _digest(prior/'ha_adp.summary') != state.provenance['sha256']['ha_adp.summary']):
        raise ValueError('Changed map inputs')
    with obs.open() as stream:
        count = sum(1 for _ in stream)-1
    profile = folder/'accepted.profile'
    profile.write_text(f"TONTO_HA_FINAL_V1\n{count} {report['target']} {flags}\n{values}\n")
    return {'observations': _digest(obs), 'profile': _digest(profile)}


def publish_maps(opts, folder, prior, info, inputs, cycle, density, energy):
    """Publish new electronic factors and a copy of the fitted CIF, never new ESDs."""
    job = opts['JOBNAME']
    report, _ = _summary(prior/'ha_adp.summary')
    accepted = info['result']['sha256']
    names = (job+'.archive.cif', 'ha_adp.restart','ha_adp.summary','ha_adp.observations')
    if any(_digest(prior/name) != accepted[name] for name in names):
        raise ValueError('Fit changed during final calculation')
    if any((folder/k).exists() for k in ('ha_adp.summary','ha_adp.covariance','ha_adp.restart','accepted.json')):
        raise ValueError('Unexpected refinement during final evaluation')
    fields = dict(line.split(maxsplit=1) for line in (folder/'ha_adp.map_summary').read_text().splitlines())
    if (fields['status'] != 'evaluated_without_refinement' or
            any(fields[k] != report[k] for k in ('family','target','shape')) or
            any(float(fields[k]) != float(report.get(k, default)) for k,default in
                [('intensity_scale',1), ('extinction_factor',0), ('lambda_half_fraction',0)])):
        raise ValueError('Final HA parameters changed')
    if opts['SCFCALCPROG']=='Tonto':
        energy = float(fields['scf_energy_hartree'])
    if not math.isfinite(energy):
        raise ValueError('Invalid final SCF energy')
    checks = {'cycle.nml':'namelist','accepted.observations':'observations','accepted.profile':'profile',
              'input.cif':'cif','reflections':'reflections','stdin':'stdin'}
    if any(_digest(folder/k)!=inputs[key] for k,key in checks.items()):
        raise ValueError('Changed final inputs')
    rows = np.loadtxt(folder/'ha_adp.map_factors',ndmin=2)
    hkl = np.loadtxt(folder/'accepted.observations',ndmin=2,usecols=(0,1,2))
    if (rows.shape!=(len(hkl),8 if 'lambda_half_fraction' in report else 6) or
            not np.isfinite(rows).all() or not np.array_equal(rows[:,:3],hkl)):
        raise ValueError('Wrong final prediction set')
    stems = [job+'.archive.cif', job+'.archive.fcf', job+'.residual_density,cell.cube']
    if enabled(opts.get('SHELXL_RESIDUAL_MAP')):
        stems.append(job+'.shelxl_residual_density,cell.cube')
        with (folder/'stdout').open(errors='replace') as log:
            read_residuals(log, job, section='Unit cell nominal FMAP 2 coefficient map:')
    # Keep the signed-off original immutable. Only its density tags change.
    cif = folder/stems[0]
    if os.path.lexists(cif):
        raise ValueError('Unexpected CIF from residual-only evaluation')
    shutil.copyfile(prior/cif.name, cif)
    if _digest(cif) != accepted[cif.name]:
        raise ValueError('Invalid original fit CIF')
    values = update(folder, job)
    files = stems + ['stdout','stdin','ha_adp.map_factors','ha_adp.map_summary']
    hashes = {}
    for key in files:
        src = folder/key
        if src.is_symlink() or not src.is_file() or not src.stat().st_size:
            raise ValueError('Missing final HAR result: '+key)
        hashes[key] = _digest(src)
        if key not in ('ha_adp.map_factors','ha_adp.map_summary'):
            shutil.copyfile(src,folder/f'{cycle}.{key}')
    if opts.get('FACTOR_MODE') == 'save':
        from .factor_archive import archive_partitions
        archive_partitions(folder/'atomic.tsf',folder/f'{cycle}.{job}.tsf')
    result = dict(status='final_scf_residuals_only',cycle=cycle,density_cycle=density,
                  scf_energy_hartree=energy,fit_cycle=info['cycle'],fit_sha256=_digest(prior/'accepted.json'),
                  inputs=inputs,output_sha256=hashes,reflection_count=len(rows),residuals=values)
    with (folder/'residuals.json').open('x') as stream:
        json.dump(result,stream,indent=2,allow_nan=False)
        stream.write('\n')
    return True
