"""Execute one joint ha_fit on the ordinary runner's numbered HAR input.

Periodic jobs import the current density. Molecular Tonto performs its SCF
in the same invocation. Neither path substitutes a harmonic fit or IAM.
"""
from __future__ import annotations

import argparse
import hashlib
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

from functools import partial

from .curved_job import enabled, validate_options, harmonic_start_block
from .job_options import load_job_options
from .positive_cycle import _digest, cycle_shift
from .normal_ha import labels as target_labels, make_namelist
from .normal_cycle import read_cycle
from .final_ha import verify_convergence, stage_profile, publish_maps


def _save(path, data):
    with path.open('x') as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write('\n')


def _energy(path):
    # Some unrestricted CRYSTAL logs are many GB. Never load one in RAM
    # just to check the last SCF record; a failed last record wins.
    pattern = re.compile(rb'SCF ENDED\s*-\s*([^\n]*?)\s+E\(AU\)\s+([-+.0-9ED]+)', re.I)
    last = None
    with path.open('rb') as stream:
        for line in stream:
            if b'SCF ENDED' in line.upper():
                last = pattern.search(line)
    if last is None or not last[1].upper().startswith(b'CONVERGENCE'):
        raise ValueError('The CRYSTAL density lacks a successful final SCF')
    value = float(last[2].upper().replace(b'D', b'E'))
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


def _cp2k_density(text, job, density, cycle):
    """Bind this input to one restricted native density, not scratch from another cycle."""
    from .qc_cp2k_archive import artifact_files, converged_energy

    def path(key):
        fields = re.findall(r'(?im)^\s*'+key+r'\s*=\s*(\S+)\s*$', text)
        if len(fields) != 1 or not Path(fields[0]).is_absolute():
            raise ValueError('Missing or ambiguous CP2K input: '+key)
        return Path(fields[0])

    output = path('cp2k_output_file_name')
    base = output.parent
    mokp = path('cp2k_mokp_file_name')
    if (base.is_symlink() or base.resolve() != base or output.name != f'{density}.{job}.cp2k.out'
            or mokp != base/(job+'.mokp') or path('cp2k_csr_prefix') != base/'native-'
            or path('basis_directory') != base):
        raise ValueError('CP2K native input does not reference one matching density')
    receipt = None
    if base != Path.cwd()/f'{density}.CP2K.cycle.{job}':
        if not base.is_relative_to(Path.cwd()/'.lamagoet_qc_reuse'):
            raise ValueError('Wrong CP2K density directory')
        receipt = json.loads((base/'qc-reuse.json').read_text())
        if (receipt['status'] != 'reused_completed_SCF_no_new_SCF'
                or receipt['cycle'] != density or receipt['first_tonto_cycle'] != cycle
                or receipt['evidence_directory'] != str(base)
                or (base/'REUSE_TRANSACTION_PENDING').exists()):
            raise ValueError('Wrong completed CP2K density receipt')
    files = artifact_files(output, mokp)
    hashes = {name:_digest(p) for name,p in files.items()}
    if receipt and any(receipt['hashes'].get(k) != v for k,v in hashes.items()):
        raise ValueError('Reused CP2K density changed')
    return converged_energy(output.read_text()), hashes, mokp


def _stage_input(folder, job, *, molecular=False, cp2k=False, external=None, final=False):
    """Use the ordinary runner's input, changing only file references."""
    text = Path('stdin').read_text()
    wave = {'Orca':'read_molden_file','OCC':'read_occ_fchk_file'}.get(external,'read_g09_fchk_file')
    required = ((r'process_cif',r'partition_model\s*=\s*oc-hirshfeld',r'scf') if molecular else
                (r'process_cif_and_cp2k_native' if cp2k else r'process_cif_and_c23_gred',
                 r'partition_model\s*=\s*oc-crystal23',
                 r'stockholder_model\s*=\s*periodic',r'phar_defragment'))
    if external:
        required = (r'process_cif',r'partition_model\s*=\s*oc-hirshfeld')
        if re.search(r'(?im)^\s*(?:scf|phar_defragment)\s*$',text):
            raise ValueError('An imported molecular density cannot be replaced by a new SCF')
    expected = 'ha_residuals_only' if final else 'ha_fit'
    actions = re.findall(r'(?im)^\s*(ha_fit|ha_residuals_only|ha_residuals_saved|fit_saved_factors)\b', text)
    if (not all(re.search(r'(?im)^\s*'+key+r'\s*$',text) for key in required)
            or [k.lower() for k in actions] != [expected]
            or len(re.findall(r'(?im)^\s*put_minmax_residual_density\b', text)) != int(final)
            or re.search(r'(?im)^\s*(?:refine_hirshfeld_atoms|fit_hirshfeld_atoms|write_xtal23_xyz_file|process_cif_and_c23_xml)\b', text)):
        raise ValueError('Expected the selected density and exactly one joint '+expected)
    def replace(key, new_name):
        nonlocal text
        pattern = r'(?im)^([ \t]*(?:' + key + r')[ \t]+)(\S+)[ \t]*$'
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous native input: ' + key)
        match = matches[0]
        source = Path(match[2].strip('"\'')).expanduser().absolute()
        if external and key == wave and source.resolve(strict=True) != source:
            raise ValueError('Ambiguous or indirect wavefunction: '+key)
        text = text[:match.start(2)] + new_name + text[match.end(2):]
        return source.resolve(strict=True)
    cif = replace(r'file_name\s*=', 'input.cif')
    density = None
    if external:
        from .molecular_ha import EXTENSIONS
        density = replace(wave, 'density.'+EXTENSIONS[external][1])
    gred = None if molecular or cp2k else replace(r'c23_gred_file_name\s*=', 'density.GRED')
    reflections = replace(r'redirect|read_fcf_file', 'reflections')
    if gred is not None and gred != Path(job+'.GRED').resolve(strict=True):
        raise ValueError('Wrong current density file')
    evidence = {}
    if re.search(r'(?im)^\s*check_har_kred\s*=', text):
        kred = replace(r'check_har_kred\s*=', 'density.KRED')
        if gred is None or kred != Path(job+'.KRED').absolute():
            raise ValueError('Wrong KRED file for the current GRED')
        evidence['kred'] = _digest(kred)
    shutil.copy2(cif, folder/'input.cif')
    shutil.copy2(reflections, folder/'reflections')
    (folder/'stdin').write_text(text)
    return {'cif': _digest(folder/'input.cif'), 'reflections': _digest(folder/'reflections'),
            'density': None if gred is None else _digest(gred), 'stdin': _digest(folder/'stdin'), **evidence}, density


def _next_density(info):
    """After reuse, number the next new SCF after existing results, not the old density."""
    source, cycle = info['density_cycle'], info['cycle']
    if source < 1 or source > cycle or (info['step'] != 1 and cycle-source > 1):
        raise ValueError('Unexpected previous HAR density sequence')
    return cycle if source < cycle else cycle+1


def _previous(folder, reader, crystal23):
    accepted = json.loads((folder/'accepted.json').read_text())
    state = reader(folder, folder/'input.cif', crystal23=crystal23)
    if state.provenance != accepted['result']:
        raise ValueError('The previous accepted positive HAR state changed')
    staged = json.loads((folder/'inputs.json').read_text())
    files = {'cif':'input.cif', 'reflections':'reflections', 'stdin':'stdin', 'namelist':'cycle.nml'}
    if 'geometry_from_input' in staged['inputs']:
        files['geometry_from_input'] = 'geometry-from-input.mokp'
    if 'wave_file' in staged['inputs']:
        name = staged['inputs']['wave_file']
        if name not in ('density.fchk','density.molden.input'):
            raise ValueError('Invalid previous wavefunction filename')
        files['density'] = name
    if (any(staged[key] != accepted[key] for key in ('inputs','cycle','density_cycle'))
            or any(_digest(folder/name) != staged['inputs'][key] for key, name in files.items())
            or accepted['energy'] != (staged['energy'] if staged['energy'] is not None
                                      else state.provenance['scf_energy_hartree'])
            or accepted['local_cif_sha256'] != hashlib.sha256(state.local_cif.encode()).hexdigest()):
        raise ValueError('The previous joint HAR inputs, handoff or energy changed')
    return accepted, state


def _fit_failure(folder, model, cycle, exc):
    """A stopped native fit is not an accepted cycle, even if it wrote a CIF."""
    summary = folder/(model+'.summary')
    diagnostic = folder/'process.log'
    detail = ('time limit exceeded' if isinstance(exc, subprocess.TimeoutExpired)
              else f'Tonto exit status {exc.returncode}')
    try:
        if diagnostic.is_file() and not diagnostic.is_symlink():
            with diagnostic.open('rb') as stream:
                stream.seek(max(0, diagnostic.stat().st_size-65536))
                tail = stream.read().decode(errors='replace')
            errors = re.findall(r'(?im)^\s*(?:ERROR STOP|FATAL ERROR)\s*:?\s*([^\n]+)', tail)
            if errors and errors[-1].isprintable():
                detail += ': '+errors[-1][:320]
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


def _run_native(folder, exe, limit, gred, option, *, save=False, kred=None):
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1')
    for key in ('TONTO_SAVE_FACTORS','TONTO_READ_FACTORS'):
        env.pop(key, None)
    if save:
        env['TONTO_SAVE_FACTORS'] = str((folder/'atomic.tsf').resolve())
    with (folder/'process.log').open('xb') as log:
        # The ordinary runner archives GRED as gzip. A persistent link to
        # scratch would silently point to the following cycle's density.
        links = []
        try:
            for ext, source in (('GRED', gred), ('KRED', kred)):
                if source is not None:
                    link = folder/('density.'+ext)
                    link.symlink_to(source.resolve(strict=True))
                    links.append(link)
            subprocess.run([str(exe), option, 'cycle.nml'], cwd=folder,
                           env=env,
                           stdout=log, stderr=subprocess.STDOUT, timeout=limit, check=True)
        finally:
            for link in links:
                if link.is_symlink():
                    link.unlink()


def _restored_crystal_source(receipt, job, cycle, inputs):
    """The archived SCF and the safe destination counter can be many cycles apart."""
    base = receipt.parent
    if (receipt.name != 'qc-reuse.json' or receipt.resolve(strict=True) != receipt
            or base.parent != Path.cwd()/'.lamagoet_qc_reuse'
            or (base/'REUSE_TRANSACTION_PENDING').exists()
            or (base/'FAILED_REUSE_TRANSACTION').exists()):
        raise ValueError('Invalid CRYSTAL reuse evidence')
    record = json.loads(receipt.read_text())
    source = record['source_cycle']
    hashes = record['restored_working_hashes']
    if (record['status'] != 'reused_completed_SCF_no_new_SCF_or_properties'
            or record['destination_job'] != job or record['first_tonto_cycle'] != cycle
            or record['evidence_directory'] != str(base)
            or not isinstance(source, int) or not 0 < source < cycle
            or record['generated_cif_sha256'] != inputs['cif']
            or ('kred' in inputs and hashes.get('KRED') != inputs['kred'])
            or hashes['GRED'] != inputs['density'] or hashes['out'] != _digest(Path(job+'.out'))):
        raise ValueError('CRYSTAL reuse receipt does not match current density, geometry or cycle')
    return source


def check_final(opts, run, step, cycle, reflections):
    """Do not pay for another wavefunction if the structural handoff is invalid."""
    if step is None or cycle is None or not 2 <= step <= int(opts['MAXCYCLE']):
        raise ValueError('Invalid post-HAR step')
    job = opts['JOBNAME']
    prior = Path(f'{cycle}.tonto_cycle.{job}')
    if prior.is_symlink() or json.loads((prior/'run.json').read_text()) != run:
        raise ValueError('Wrong final HAR run')
    crystal = opts['SCFCALCPROG'] == 'Crystal14'
    info, state = _previous(prior, partial(read_cycle, opts=opts), crystal)
    verify_convergence(prior, info)
    if reflections is None or _digest(reflections) != info['inputs']['reflections']:
        raise ValueError('Changed working reflection file before final SCF')
    if (step != info['step'] or cycle != info['cycle'] or
            (prior/f'{cycle}.{job}.fractional.cif1').read_text() != state.local_cif or
            Path(job+'.xyz').read_text() != state.xyz(crystal=crystal)):
        raise ValueError('Changed final geometry or cycle')
    for dest in (f'{cycle+1}.tonto_cycle.{job}', f"{_next_density(info)}.{opts['SCFCALCPROG']}.cycle.{job}"):
        if os.path.lexists(dest):
            raise ValueError('Existing final cycle preserved: '+dest)


def fit(opts, exe, step, cycle, density, remaining, *, run, crystal_receipt=None, final=False):
    if not run:
        raise ValueError('Missing HAR launch receipt')
    job = opts['JOBNAME']
    program = opts['SCFCALCPROG']
    crystal23, cp2k = program == 'Crystal14', program == 'CP2K'
    from .molecular_ha import EXTENSIONS, verified_wave
    external = program if program in EXTENSIONS else None
    if not (crystal23 or cp2k or program == 'Tonto' or external):
        raise ValueError('Unsupported HAR density source')
    reader = partial(read_cycle, opts=opts)
    archive = Path(f'{cycle}.tonto_cycle.{job}')
    if archive.exists() or archive.is_symlink():
        raise ValueError(f'Existing Tonto cycle preserved: {archive}')
    previous = None
    if step > 1:
        prior = Path(f'{cycle-1}.tonto_cycle.{job}')
        if prior.is_symlink() or json.loads((prior/'run.json').read_text()) != run:
            raise ValueError('Previous Tonto cycle belongs to another run')
        info, previous = _previous(prior, reader, crystal23)
        if (info['converged'] is not final or step != info['step']+1 or cycle != info['cycle']+1
                or density != _next_density(info)):
            raise ValueError('Unexpected HAR cycle sequence')
    if final:
        if previous is None or crystal_receipt is not None:
            raise ValueError('Final residuals need a converged HAR and a new density')
        verify_convergence(prior, info)
    folder = archive
    folder.mkdir()  # exclusive; an interrupted fit has no accepted.json
    _save(folder/'run.json', run)
    energy = _energy(Path(job+'.out')) if crystal23 else None
    gred = Path(job+'.GRED') if crystal23 else None
    inputs, path = _stage_input(folder, job, molecular=program=='Tonto' or bool(external), cp2k=cp2k, external=external, final=final)
    if crystal_receipt is not None:
        if not crystal23 or step != 1 or density != cycle-1:
            raise ValueError('Unexpected CRYSTAL archive receipt')
        density = _restored_crystal_source(crystal_receipt, job, cycle, inputs)
    if external:
        inputs['wave_file'] = 'density.'+EXTENSIONS[program][1]
        energy, inputs['density'] = verified_wave(folder,job,program,density,cycle,path)
    if cp2k:
        from .cp2k_ha import stage_geometry
        original = (folder/'stdin').read_text()
        energy, inputs['density'], mokp = _cp2k_density(original, job, density, cycle)
        precise = stage_geometry(folder, mokp, density, job)
        inputs['geometry_from_input'] = _digest(precise)
        (folder/'stdin').rename(folder/'cp2k-source.stdin')
        (folder/'stdin').write_text(original.replace(str(mokp),str(precise)))
        inputs['stdin'] = _digest(folder/'stdin')
    if previous is not None:
        if info['local_cif_sha256'] != inputs['cif'] or info['inputs']['reflections'] != inputs['reflections']:
            raise ValueError('Changed HAR local-U input or reflection file')
        restart = (prior/'ha_adp.restart').read_bytes()
        if hashlib.sha256(restart).hexdigest() != previous.provenance['sha256']['ha_adp.restart']:
            raise ValueError('Previous restart changed while staging')
        (folder/'cycle.nml').write_bytes(restart)
    else:
        (folder/'cycle.nml').write_text(make_namelist(opts, folder/'input.cif'))
    inputs['namelist'] = _digest(folder/'cycle.nml')
    if final:
        inputs.update(stage_profile(prior, folder, previous))
    _save(folder/'inputs.json', dict(inputs=inputs, density_cycle=density, cycle=cycle, energy=energy))
    extra = {'save': True} if opts.get('FACTOR_MODE') == 'save' else {}
    if crystal23 and enabled(opts.get('CRYSTAL_CHECK_KRED')) != ('kred' in inputs):
        raise ValueError('HAR KRED setting and Tonto input disagree')
    if 'kred' in inputs:
        extra['kred'] = Path(job+'.KRED')
    try:
        _run_native(folder, exe, remaining, gred, '--ha-adp', **extra)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        message = _fit_failure(folder, 'ha_adp', cycle, exc)
        try:
            with Path(job+'.lst').open('a') as stream:
                stream.write(message+'\n')
        except OSError:
            pass
        raise RuntimeError(message) from exc
    if crystal23 and inputs['density'] != _digest(gred):
        raise ValueError('Current GRED changed during the fit')
    if external and inputs['density'] != _digest(folder/('density.'+EXTENSIONS[program][1])):
        raise ValueError('External wavefunction changed during the fit')
    if cp2k and ((energy,inputs['density'],mokp) != _cp2k_density(original, job, density, cycle)
                 or _digest(precise) != inputs['geometry_from_input']):
        raise ValueError('Current CP2K density changed during the fit')
    if final:
        return publish_maps(opts, folder, prior, info, inputs, cycle, density, energy)
    return _accept_fit(opts, folder, step, cycle, density, inputs, energy, previous, info if previous is not None else None)


def _accept_fit(opts, folder, step, cycle, density, inputs, energy, previous, info):
    program, job = opts['SCFCALCPROG'], opts['JOBNAME']
    crystal23 = program == 'Crystal14'
    archive = folder
    state = read_cycle(folder, folder/'input.cif', opts=opts, crystal23=crystal23)
    if program == 'Tonto':
        energy = state.provenance['scf_energy_hartree']
    if [row[0] for row in state.targets] != target_labels(opts):
        raise ValueError('Selected positive target order differs from Tonto')
    shift = delta = None
    converged = False
    if previous is not None:
        key = 'ha_adp.observations'
        if previous.provenance['sha256'][key] != state.provenance['sha256'][key]:
            raise ValueError('Working reflections, observations or sigmas changed between HAR cycles')
        shift = cycle_shift(previous, state)
        delta = abs(energy-info['energy'])
        converged = (not shift.get('face_changed') and
                     shift['max_shift_over_esd'] <= float(opts['CONVTOL']) and delta <= float(opts['CONVTOLE']))
    prefix = archive/f'{cycle}.{job}'
    # Only the next fit receives local U; the normal result CIF carries total U.
    local = Path(str(prefix)+'.fractional.cif1')
    local.write_text(state.local_cif)
    xyz = state.xyz(crystal=crystal23)
    Path(str(prefix)+'.xyz').write_text(xyz)
    result_prefix = job+'.archive'
    for original, name in [(result_prefix+'.cif', f'{cycle}.{job}.archive.cif'),
                           (result_prefix+'.fcf', f'{cycle}.{job}.archive.fcf'),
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
        _save(folder/'converged.json', result)
    detail = ('first density; another cycle required' if shift is None else
              'symmetry boundary changed; another cycle required' if shift.get('face_changed') else
              f"max shift/esd={shift['max_shift_over_esd']:.8g}, |delta E|={delta:.8g} Eh")
    source = 'CRYSTAL' if crystal23 else 'molecular Tonto' if program=='Tonto' else program
    if state.provenance.get('uncertainty') == 'tangent_only':
        detail += '; conditional tangent uncertainties only; no ESDs for excluded shape directions'
    line = f'Joint normal ha_fit HAR {cycle} using {source} density {density}: {detail}. Results: {folder}'
    print(line)
    with Path(job+'.lst').open('a') as stream:
        stream.write(line+'\n')
    return converged


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('begin', 'complete', 'check-growth', 'fit', 'check-final', 'final'))
    parser.add_argument('--initial', type=Path)
    parser.add_argument('--options', type=Path, required=True)
    parser.add_argument('--tonto', required=True)
    parser.add_argument('--step', type=int)
    parser.add_argument('--cycle', type=int)
    parser.add_argument('--density', type=int)
    parser.add_argument('--reflections', type=Path, help='Runtime reflection file, including any SHELX conversion')
    parser.add_argument('--crystal-receipt', type=Path)
    parser.add_argument('--run-json', help='Launch receipt from begin, held by the HAR shell')
    args = parser.parse_args()
    opts = load_job_options(args.options)
    validate_options(opts)
    if opts.get('CURVED_ELECTRONIC_SOURCE') != 'current_har' or opts.get('CURVED_MODEL') == 'off':
        raise ValueError('No joint current HAR job selected')
    exe = Path(shutil.which(args.tonto) or args.tonto).resolve(strict=True)
    binding = dict(job=opts['JOBNAME'], executable=str(exe), binary=_digest(exe), options=_digest(args.options))
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', binding['job']):
        raise ValueError('Use a simple job name for joint HAR')
    if args.action == 'begin':
        _check_start(opts)
        with tempfile.TemporaryDirectory() as probe:
            result = subprocess.run([str(exe), '--help'], cwd=probe, capture_output=True, text=True,
                                    timeout=30, check=True)
        if 'capability: ha_adp_v2 ' not in result.stdout:
            raise ValueError('Normal ha_fit requires a Tonto build with ha_adp_v2')
        if 'capability: ha_adp_final_v1 ' not in result.stdout:
            raise ValueError('Final-SCF residuals need a Tonto build with ha_adp_final_v1')
        make_namelist(opts, opts['CIF'])
        # The first Tonto number isn't known until QC archive discovery.
        # Retain the binding in the shell until then, not in a second tree.
        print(json.dumps(dict(binding=binding, started=time.time()), allow_nan=False))
        return
    if args.run_json is None:
        raise ValueError('Missing HAR launch receipt')
    run = json.loads(args.run_json)
    if (not isinstance(run, dict) or not isinstance(run.get('started'), (int, float))
            or not 0 < run['started'] <= time.time()):
        raise ValueError('Invalid HAR launch receipt')
    if run['binding'] != binding:
        raise ValueError('Job configuration or executable changed')
    # A normal HAR can spend weeks in external SCFs. The standalone ADP
    # driver's wall timer is not a budget for this multi-cycle workflow.
    # Keep the launch receipt, MAXCYCLE and all normal solver checks.
    if args.action in ('complete', 'check-growth'):
        from .molecular_ha import complete_before_radius, check_fragment_labels
        complete, radius = enabled(opts['COMPLETESTRUCT']), enabled(opts['EXPLICITMOL'])
        if not (complete or radius) or args.initial is None or args.initial.is_symlink():
            raise ValueError('Invalid initial molecular growth directory')
        source = Path(opts['CIF']).expanduser()
        if args.action == 'complete':
            if not (complete and radius):
                raise ValueError('Expected completion followed by radius growth')
            print(complete_before_radius(args.initial/'completion', source, exe, None))
        else:
            grown = args.initial/('0.' + opts['JOBNAME'] + '.fractional.cif1')
            check_fragment_labels(source, grown)
            if complete and radius:
                check_fragment_labels(args.initial/'completion/complete.fractional.cif1', grown)
        return
    if args.action == 'check-final':
        check_final(opts, run, args.step, args.cycle, args.reflections)
        return
    final = args.action == 'final'
    if None in (args.step, args.cycle, args.density):
        raise ValueError('Need the HAR step, Tonto cycle and density number')
    if not 1 <= args.step <= int(opts['MAXCYCLE'])+int(final) or min(args.cycle, args.density) < 1:
        raise ValueError('Invalid HAR cycle bounds')
    fit(opts, exe, args.step, args.cycle, args.density, None, run=run,
        crystal_receipt=args.crystal_receipt, final=final)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError, RuntimeError, subprocess.SubprocessError, np.linalg.LinAlgError) as exc:
        sys.exit(f'Joint positive HAR stopped: {exc}')
