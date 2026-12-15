"""Execute one certified joint positive fit using a normal CRYSTAL23 HAR input.

The shell owns SCF generation and numbering. The fit never runs an SCF,
rebuilds IAM factors, or invokes the ordinary harmonic residual calculation.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

import gemmi
import numpy as np

from .curved_job import (enabled, validate_options, angular_targets, harmonic_start_block,
                         make_namelist as angular_namelist)
from .angular_periodic import read_periodic_angular
from .job_options import load_job_options
from .positive_cycle import _digest, cycle_shift, read_accepted_cycle, stage_restart
from .positive_options import make_namelist, site_start_enabled, target_labels as positive_labels


def target_labels(opts):
    if opts.get('CURVED_MODEL') == 'free_surface':
        return [row['target'] for row in angular_targets(opts)]
    return positive_labels(opts)


def _save(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')


def _energy(path):
    values = re.findall(r'SCF ENDED\s*-\s*([^\n]*?)\s+E\(AU\)\s+([-+.0-9ED]+)',
                        path.read_text(errors='replace'), re.I)
    if not values or not values[-1][0].upper().startswith('CONVERGENCE'):
        raise ValueError('The CRYSTAL density lacks a successful final SCF')
    value = float(values[-1][1].replace('D', 'E'))
    if not math.isfinite(value):
        raise ValueError('Invalid CRYSTAL energy')
    return value


def _check_start(opts):
    """Reject bad targets and previously broadened tensors before any SCF."""
    path = Path(opts['CIF']).expanduser()
    block = harmonic_start_block(path)
    labels = [gemmi.cif.as_string(x) for x in block.find_values('_atom_site_label')]
    if not labels or len({x.casefold() for x in labels}) != len(labels):
        raise ValueError('The asymmetric unit must have unique atom labels')
    for label in target_labels(opts):
        if label not in labels:
            raise ValueError(f'Target {label} is not in the asymmetric unit')
        if not re.fullmatch(r'[A-Za-z0-9_.-]+', label):
            raise ValueError(f'Unsupported joint HAR target label: {label}')
        types = list(block.find_values('_atom_site_type_symbol'))
        symbol = gemmi.cif.as_string(types[labels.index(label)]) if types else label
        if re.fullmatch(r'[HD](?:[0-9_].*)?', symbol, re.I) and (
                enabled(opts['HADP']) or not enabled(opts['REFHADP'])):
            raise ValueError('Hydrogen targets require free anisotropic hydrogen ADPs')


def _stage_input(folder, job):
    """Use the ordinary runner's input, changing only file references."""
    text = Path('stdin').read_text()
    if (not re.search(r'(?im)^\s*process_cif_and_c23_gred\s*$', text)
            or not re.search(r'(?im)^\s*partition_model\s*=\s*oc-crystal23\s*$', text)
            or not re.search(r'(?im)^\s*stockholder_model\s*=\s*periodic\s*$', text)
            or re.search(r'(?im)^\s*(?:ha_fit|fit_hirshfeld_atoms|write_xtal23_xyz_file|process_cif_and_c23_xml)\b', text)):
        raise ValueError('Expected periodic GRED import without a separate harmonic fit')
    def replace(key, new_name):
        nonlocal text
        pattern = r'(?im)^([ \t]*(?:' + key + r')[ \t]+)(\S+)[ \t]*$'
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous native input: ' + key)
        match = matches[0]
        source = Path(match[2].strip('"\'')).expanduser().resolve(strict=True)
        text = text[:match.start(2)] + new_name + text[match.end(2):]
        return source
    cif = replace(r'file_name\s*=', 'input.cif')
    gred = replace(r'c23_gred_file_name\s*=', 'density.GRED')
    reflections = replace(r'redirect|read_fcf_file', 'reflections')
    if gred != Path(job+'.GRED').resolve(strict=True):
        raise ValueError('Wrong current density file')
    shutil.copy2(cif, folder/'input.cif')
    shutil.copy2(reflections, folder/'reflections')
    (folder/'stdin').write_text(text)
    return {'cif': _digest(folder/'input.cif'), 'reflections': _digest(folder/'reflections'),
            'density': _digest(gred), 'stdin': _digest(folder/'stdin')}


def _previous(folder, reader=read_accepted_cycle):
    accepted = json.loads((folder/'accepted.json').read_text())
    state = reader(folder, folder/'input.cif', crystal23=True)
    if state.provenance != accepted['result']:
        raise ValueError('The previous accepted positive HAR state changed')
    return accepted, state


def _fit_failure(folder, model, cycle, exc):
    """A stopped native fit is not an accepted cycle, even if it wrote a CIF."""
    summary = folder/(model+'.summary')
    diagnostic = folder/'process.log'
    detail = ('time limit exceeded' if isinstance(exc, subprocess.TimeoutExpired)
              else f'Tonto exit status {exc.returncode}')
    try:
        if summary.is_file() and not summary.is_symlink() and summary.stat().st_size <= 65536:
            fields = {}
            for line in summary.read_text(errors='replace').splitlines():
                parts = line.split(maxsplit=1)
                if len(parts) == 2:
                    fields[parts[0]] = parts[1]
            if fields.get('status') == 'not_converged':
                diagnostic = summary
                reason = fields.get('reason', 'not converged')
                if reason.isprintable():
                    detail += ': '+reason[:320]
                for key, label in [('undamped_metric', 'undamped metric'),
                                   ('relative_undamped_step', 'relative step')]:
                    if key in fields:
                        value = float(fields[key])
                        if math.isfinite(value):
                            detail += f'; {label}={value:.4g}'
    except (OSError, ValueError):
        pass
    return (f'Tonto cycle {cycle} not accepted ({detail}). '
            f'No next SCF was started. See {diagnostic.resolve()}')


def _run_native(folder, exe, limit, gred, option='--positive-adp', *, save=False):
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    if save:
        env['TONTO_SAVE_FACTORS'] = str((folder/'atomic.tsf').resolve())
    with (folder/'process.log').open('xb') as log:
        # The ordinary runner archives GRED as gzip. A persistent link to
        # scratch would silently point to the following cycle's density.
        (folder/'density.GRED').symlink_to(gred.resolve(strict=True))
        try:
            subprocess.run([str(exe), option, 'cycle.nml'], cwd=folder,
                           env=env,
                           stdout=log, stderr=subprocess.STDOUT, timeout=limit, check=True)
        finally:
            link = folder/'density.GRED'
            if link.is_symlink():
                link.unlink()


def fit(opts, exe, root, step, cycle, density, remaining, *, run=None):
    # A pre-upgrade shell may still request fit-N. Never switch a live
    # calculation to a different restart layout in the middle of its HAR.
    numbered = run is not None
    job = opts['JOBNAME']
    angular = opts['CURVED_MODEL'] == 'free_surface'
    reader = read_periodic_angular if angular else read_accepted_cycle
    model = 'curved' if angular else 'positive'
    archive = Path(f'{cycle}.tonto_cycle.{job}')
    if archive.exists() or archive.is_symlink():
        raise ValueError(f'Existing Tonto cycle preserved: {archive}')
    previous = None
    if step > 1:
        prior = Path(f'{cycle-1}.tonto_cycle.{job}') if numbered else root/f'fit-{step-1}'
        if prior.is_symlink() or (numbered and json.loads((prior/'run.json').read_text()) != run):
            raise ValueError('Previous Tonto cycle belongs to another run')
        info, previous = _previous(prior, reader)
        if (info['converged'] or step != info['step']+1 or cycle != info['cycle']+1
                or density != info['density_cycle']+1):
            raise ValueError('Unexpected HAR cycle sequence')
    folder = archive if numbered else root/f'fit-{step}'
    folder.mkdir()  # exclusive; an interrupted fit has no accepted.json
    if numbered:
        _save(folder/'run.json', run)
    energy = _energy(Path(job+'.out'))
    inputs = _stage_input(folder, job)
    if previous is not None:
        if info['local_cif_sha256'] != inputs['cif'] or info['inputs']['reflections'] != inputs['reflections']:
            raise ValueError('Changed HAR local-U input or reflection file')
        if not angular:
            stage_restart(previous, folder)
    if angular:
        # Geometry and local U come from the checked CIF. Only the first
        # cycle uses GUI shape seeds; never restart from the display tensor.
        rows = previous.provenance['angular_restart'] if previous else angular_targets(opts)
        if [r['target'] for r in rows] != target_labels(opts):
            raise ValueError('Angular restart target order changed')
        namelist = angular_namelist(opts, rows)
    else:
        namelist = make_namelist(opts, har_cycle=True, resume=previous is not None)
    (folder/'cycle.nml').write_text(namelist)
    inputs['namelist'] = _digest(folder/'cycle.nml')
    _save(folder/'inputs.json', dict(inputs=inputs, density_cycle=density, cycle=cycle, energy=energy))
    extra = {'save': True} if opts.get('FACTOR_MODE') == 'save' else {}
    try:
        _run_native(folder, exe, remaining, Path(job+'.GRED'), '--'+model+'-adp', **extra)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        message = _fit_failure(folder, model, cycle, exc)
        try:
            with Path(job+'.lst').open('a') as stream:
                stream.write(message+'\n')
        except OSError:
            pass
        raise RuntimeError(message) from exc
    if inputs['density'] != _digest(Path(job+'.GRED')):
        raise ValueError('Current GRED changed during the fit')
    state = reader(folder, folder/'input.cif', crystal23=True)
    if (state.provenance.get('least_squares_target', 'f2') != opts['TONTO_REFINEMENT_TARGET']
            or state.provenance.get('refine_extinction', False) != enabled(opts.get('EXTI'))
            or state.provenance.get('refine_lambda_half', False) != enabled(opts.get('LAMBDA_HALF'))):
        raise ValueError('Tonto did not apply the selected target, extinction or λ/2 option')
    if [row[0] for row in state.targets] != target_labels(opts):
        raise ValueError('Selected positive target order differs from Tonto')
    shift = delta = None
    converged = False
    if previous is not None:
        a, b = (np.loadtxt(f/(model+'.factors'), usecols=(0,1,2,3,4))
                for f in (prior, folder))
        if not np.array_equal(a, b):
            raise ValueError('Working reflections, observations or sigmas changed between HAR cycles')
        shift = cycle_shift(previous, state)
        delta = abs(energy-info['energy'])
        converged = (not shift.get('face_changed') and
                     shift['max_shift_over_esd'] <= float(opts['CONVTOL']) and delta <= float(opts['CONVTOLE']))
    if not numbered:
        archive.mkdir()
    prefix = archive/f'{cycle}.{job}'
    # Only the next fit receives local U; the normal result CIF carries total U.
    local = Path(str(prefix)+'.fractional.cif1')
    local.write_text(state.local_cif)
    xyz = state.xyz(crystal=True)
    Path(str(prefix)+'.xyz').write_text(xyz)
    for original, name in [(model+'.cif', f'{cycle}.{job}.archive.cif'),
                           (model+'.fcf', f'{cycle}.{job}.archive.fcf'),
                           ('stdout', f'{cycle}.stdout'), ('stdin', f'{cycle}.stdin')]:
        shutil.copy2(folder/original, archive/name)
    if opts.get('FACTOR_MODE') == 'save':
        from .factor_archive import archive_partitions
        archive_partitions(folder/'atomic.tsf', archive/f'{cycle}.{job}.tsf')
    scratch = Path(job+'.xyz')
    if scratch.is_symlink():
        raise ValueError('Refusing a linked CRYSTAL scratch geometry')
    scratch.write_text(xyz)
    result = dict(step=step, cycle=cycle, density_cycle=density, inputs=inputs, energy=energy,
                  abs_energy_change=delta, shift=shift, converged=converged, result=state.provenance,
                  local_cif_sha256=_digest(local))
    _save(folder/'accepted.json', result)
    if converged:
        _save((folder if numbered else root)/'converged.json', result)
    detail = ('first density; another cycle required' if shift is None else
              'symmetry boundary changed; another cycle required' if shift.get('face_changed') else
              f"max shift/esd={shift['max_shift_over_esd']:.8g}, |delta E|={delta:.8g} Eh")
    if state.provenance.get('uncertainty') == 'conditional_fourfold_tangent':
        detail += '; conditional fourfold tangent only (no ESDs normal to boundary)'
    family = 'multi-harmonic' if angular else 'positive'
    line = f'Joint {family} HAR {cycle} using CRYSTAL density {density}: {detail}. Results: {folder}'
    print(line)
    with Path(job+'.lst').open('a') as stream:
        stream.write(line+'\n')
    return converged


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('begin', 'fit'))
    parser.add_argument('--options', type=Path, required=True)
    parser.add_argument('--tonto', required=True)
    parser.add_argument('--step', type=int)
    parser.add_argument('--cycle', type=int)
    parser.add_argument('--density', type=int)
    parser.add_argument('--run-json', help='Launch receipt from begin, held by the HAR shell')
    args = parser.parse_args()
    opts = load_job_options(args.options)
    validate_options(opts)
    if opts.get('CURVED_ELECTRONIC_SOURCE') != 'current_har' or opts.get('CURVED_MODEL') == 'off':
        raise ValueError('No joint current HAR job selected')
    exe = Path(shutil.which(args.tonto) or args.tonto).resolve(strict=True)
    legacy_name = opts.get('CURVED_OUTPUT') or 'curved-refinement'
    root = Path(legacy_name)
    binding = dict(job=opts['JOBNAME'], executable=str(exe), binary=_digest(exe), options=_digest(args.options))
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', binding['job']):
        raise ValueError('Use a simple job name for periodic positive HAR')
    if args.action == 'begin':
        _check_start(opts)
        with tempfile.TemporaryDirectory() as probe:
            result = subprocess.run([str(exe), '--help'], cwd=probe, capture_output=True, text=True,
                                    timeout=30, check=True)
        angular = opts['CURVED_MODEL'] == 'free_surface'
        if enabled(opts.get('LAMBDA_HALF')) and 'adp_lambda_half_v1' not in result.stdout:
            raise ValueError('Update Tonto for joint HAR with λ/2 contamination')
        if angular and ('angular_har_geometry_v1' not in result.stdout or 'adp_observations_v1' not in result.stdout):
            raise ValueError('Update Tonto for periodic multi-harmonic HAR')
        if not angular and 'positive_adp_har_geometry_v1' not in result.stdout:
            raise ValueError('Tonto does not support joint positive HAR handoff')
        if not angular and opts['TONTO_REFINEMENT_TARGET'] == 'f' and 'positive_adp_f_zachariasen_v1' not in result.stdout:
            raise ValueError('Update Tonto to support joint positive HAR against F with optional Zachariasen extinction')
        if (opts['TONTO_REFINEMENT_TARGET'] == 'f2' and enabled(opts.get('EXTI'))
                and 'adp_observations_v1' not in result.stdout):
            raise ValueError('Update Tonto to support joint positive HAR against F² with extinction')
        if not angular and site_start_enabled(opts) and 'positive_adp_site_start_v1' not in result.stdout:
            raise ValueError('Update Tonto to support symmetry-aware positive HAR starting values')
        # The first Tonto number isn't known until QC archive discovery.
        # Retain the binding in the shell until then, not in a second tree.
        print(json.dumps(dict(binding=binding, started=time.time()), allow_nan=False))
        return
    if None in (args.step, args.cycle, args.density):
        raise ValueError('Need the HAR step, Tonto cycle and density number')
    if args.run_json is None:
        # Existing shells launched before the numbered layout only.
        if (not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', legacy_name)
                or root.is_symlink() or (root/'run.json').is_symlink()):
            raise ValueError('Missing HAR launch receipt')
        run = json.loads((root/'run.json').read_text())
    else:
        run = json.loads(args.run_json)
    if (not isinstance(run, dict) or not isinstance(run.get('started'), (int, float))
            or not 0 < run['started'] <= time.time()):
        raise ValueError('Invalid HAR launch receipt')
    if run['binding'] != binding or not 1 <= args.step <= int(opts['MAXCYCLE']) or min(args.cycle, args.density) < 1:
        raise ValueError('Job configuration, executable or run bounds changed')
    remaining = int(opts['CURVED_JOB_TIMEOUT']) - (time.time()-run['started'])
    if remaining <= 0:
        raise ValueError('Joint HAR time limit reached; not converged')
    fit(opts, exe, root, args.step, args.cycle, args.density, remaining,
        run=run if args.run_json is not None else None)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError, np.linalg.LinAlgError) as exc:
        sys.exit(f'Joint positive HAR stopped: {exc}')
