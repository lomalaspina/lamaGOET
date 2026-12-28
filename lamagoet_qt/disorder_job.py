"""Guarded launcher for the separately validated molecular disorder tools.

No ordinary job options, input CIF or Tonto executable is modified. This is
an explicit verified initial plan or accepted ensemble, not PART/FVAR import.
"""
from pathlib import Path
import argparse
import datetime
import hashlib
import json
import os
import signal
import subprocess
import sys

if __package__:
    from .disorder_populations import occupancy_information, configuration_lines
else:  # Direct invocation of disorder_job.py.
    from disorder_populations import occupancy_information, configuration_lines


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def deployment(path):
    path = Path(path).expanduser().resolve()
    data = json.loads(path.read_text())
    installed = data.get('installed_sha256', {})
    require({'disorder_har.py', 'disorder_har_consistency.py'} <= set(installed),
            'Select a validated complete molecular disorder HAR deployment, not the one-cycle tools.')
    contract = 'disorder_observation_contract.py'
    require(not (path.parent/contract).exists() or contract in installed,
            'Unverified disorder observation module. Select a complete validated deployment.')
    for name, expected in installed.items():
        require(Path(name).name == name and name.endswith('.py'), 'Invalid deployment file name')
        require(digest(path.parent/name) == expected, 'Installed tool changed: '+name)
    for key in ('source_executable', 'fit_executable'):
        binary = Path(data[key])
        require(binary.is_absolute() and binary.is_file() and os.access(binary, os.X_OK), 'Missing executable: '+key)
        require(digest(binary) == data[key+'_sha256'], 'Executable differs from validated deployment: '+key)
    require(Path(data['python']).is_absolute() and os.access(data['python'], os.X_OK), 'Missing deployment Python')
    require(Path(data['basis_library']).is_dir(), 'Missing validated basis library')
    return path, data


# Run the native verifier in its own Python environment. The GUI does not
# substitute its CIF parser, repair covariance or turn unchecked JSON into proof.
INSPECT_CODE = '''
import json,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,sys.argv[1])
from disorder_har_consistency import verified_workflow
record,state,source=verified_workflow(sys.argv[2])
if record['options'].get('schema')=='tonto_verified_fullcell_riding_fixed_density_fit_v3':
    from disorder_fullcell_workflow import require_outer_policy,riding_preview
    require_outer_policy(record['options'])
    riding=riding_preview(record['options'])
else:
    riding=dict(model=None,groups=0,linked_H_Uiso=False)
observation = None
if (Path(sys.argv[1])/'disorder_observation_contract.py').is_file():
    from disorder_observation_contract import observation_preview
    observation = observation_preview(record['options'], state)
na=len(state['labels']);no=len(state['orbit_weights']);nc=len(state['probabilities'])
nt=len(state.get('riding_model',{}).get('angles',[]))
cov=state['expanded_covariance'];population_offset=9*na+nt;offset=population_offset+no+nc
sites=[]
for i,label in enumerate(state['labels']):
    full=int(np.flatnonzero(state['parent']==i)[0])
    sites.append(dict(label=label,q=float(state['q_asu'][i]),
        conditional_esd=float(np.sqrt(cov[offset+full,offset+full]))))
orbits=[dict(index=i+1,population=float(p),conditional_esd=float(np.sqrt(cov[population_offset+i,population_offset+i])),
            configuration_count=int(np.count_nonzero(state['orbit']==i)))
        for i,p in enumerate(state['orbit_weights'])]
print(json.dumps(dict(schema='lamagoet_disorder_preview_v1',
    verified=True,source_QM_verified=True,free_population_parameters=no-1,
    configuration_orbits=state['orbit'].tolist(),configuration_probabilities=state['probabilities'].tolist(),
    configuration_esds=np.sqrt(np.diag(cov)[population_offset+no:offset]).tolist(),
    states=nc,orbits=orbits,sites=sites,reflections=len(state['reflections']),
    independent_parameters=state['independent_parameters'],riding=riding,
    self_consistent_HAR=False,scope='Accepted inner fit; outer HAR not inferred',
    observation=observation,
    uncertainty='Covariance conditional on the electronic densities and final weights; not calibrated population intervals'),allow_nan=False))
'''


INITIAL_INSPECT_CODE = '''
import json,sys
sys.path.insert(0,sys.argv[1])
from disorder_har_start import inspect_initial_plan
print(json.dumps(inspect_initial_plan(sys.argv[2]),allow_nan=False))
'''

PREPARED_INSPECT_CODE = '''
import json,sys
sys.path.insert(0,sys.argv[1])
from disorder_prepared_har import inspect_prepared
print(json.dumps(inspect_prepared(sys.argv[2]),allow_nan=False))
'''


def inspect_workflow(deployment_file, previous, source_mode='continue'):
    require(source_mode in ('continue','initial','prepared'), 'Unknown disorder input mode')
    path, data = deployment(deployment_file)
    previous = Path(previous).expanduser().resolve()
    if source_mode == 'prepared':
        require(data.get('prepared_plan_supported') is True and 'disorder_prepared_har.py' in data['installed_sha256'],
                'Select a validated prepared-source HAR deployment; this deployment cannot submit prepared inputs.')
        require((previous/'preparation.json').is_file(), 'Choose the prepared directory containing preparation.json')
        code=PREPARED_INSPECT_CODE; expected_schema='tonto_prepared_molecular_disorder_preview_v1'
    elif source_mode == 'initial':
        require(data.get('initial_plan_supported') is True and 'disorder_har_start.py' in data['installed_sha256'],
                'This deployment supports continuation only. Select a validated initial-plan deployment.')
        require(previous.is_file(), 'Choose a verified initial fit-plan JSON file')
        code=INITIAL_INSPECT_CODE; expected_schema='tonto_disorder_initial_plan_preview_v1'
    else:
        require((previous/'workflow.json').is_file(), 'Choose the accepted fit directory containing workflow.json')
        code=INSPECT_CODE; expected_schema='lamagoet_disorder_preview_v1'
    process = subprocess.run([data['python'], '-c', code, str(path.parent), str(previous)],
        capture_output=True, text=True, timeout=120,
        env={**os.environ, 'OPENBLAS_NUM_THREADS':'1', 'OMP_NUM_THREADS':'1'})
    require(process.returncode == 0, 'Native provenance/symmetry/covariance verification failed:\n'+process.stderr[-6000:])
    result = json.loads(process.stdout)
    require(result.get('schema') == expected_schema, 'No authoritative native preview returned')
    if source_mode=='prepared':
        # Input integrity is not a QM certificate. Preserve the native distinction.
        verified=result.get('source_QM_verified')
        require(type(verified) is bool and type(result.get('can_start')) is bool and
                result.get('self_consistent_HAR') is False and
                result.get('initial_source_action') == ('reuse_verified' if verified else 'run_once'),
                'No authoritative prepared source-state audit returned')
        if 'preparation_sha256' in result:
            record_path=previous/'preparation.json'
            payload=record_path.read_bytes()
            require(hashlib.sha256(payload).hexdigest()==result['preparation_sha256'],
                    'Prepared input record changed during preview')
            record=json.loads(payload)
            source=(previous/'fullcell-sources.json').read_bytes()
            require(hashlib.sha256(source).hexdigest()==record['generated_sha256']['fullcell-sources.json'] and
                    record['free_population_parameters']==result['free_population_parameters'],
                    'Prepared population inputs changed during preview')
            result['occupancy_information']=occupancy_information(record,json.loads(source))
        result['can_continue']=result['can_start']
    else:
        require(result.get('verified') is True, 'No authoritative native preview returned')
    receipt=(previous if source_mode=='initial' else previous/('preparation.json' if source_mode=='prepared' else 'workflow.json'))
    result.update(deployment=str(path), deployment_sha256=digest(path),
                  input_path=str(previous), source_mode=source_mode,
                  input_sha256=digest(receipt))
    if source_mode=='continue':
        result.update(previous_workflow=str(previous),workflow_sha256=result['input_sha256'],
                      can_continue=not (previous/'outer-har-execution.lock').exists(), site_scope='ASU sites')
    configuration_lines(result)  # Reject conflicting state/orbit evidence before launch.
    return result


def bounds(max_cycles, source_timeout, fit_timeout, job_timeout):
    require(type(max_cycles) is int and 1 <= max_cycles <= 100, 'Cycle bound must be 1..100')
    for value in (source_timeout, fit_timeout, job_timeout):
        require(value is None or (type(value) is int and value > 0), 'Optional time bounds must be positive integers')


def accepted_status(returncode, result, source_mode='continue'):
    schema={'continue':'tonto_complete_molecular_disorder_HAR_v1',
            'initial':'tonto_complete_molecular_disorder_initial_HAR_v1',
            'prepared':'tonto_prepared_molecular_disorder_HAR_v1'}.get(source_mode)
    require(schema is not None,'Unknown disorder input mode')
    return (returncode == 0 and result.get('schema') == schema
            and result.get('status') == 'converged_complete_molecular_disorder_HAR'
            and result.get('self_consistent_HAR') is True)


def run_job(deployment_file, previous, output, max_cycles=20, source_timeout=None,
            fit_timeout=None, job_timeout=None, source_mode='continue'):
    require(os.name != 'nt', 'Run this experimental local workflow from lamaGOET inside Linux/WSL.')
    bounds(max_cycles, source_timeout, fit_timeout, job_timeout)
    output = Path(output).expanduser().resolve(); previous = Path(previous).expanduser().resolve()
    require(not output.exists(), 'Result directory already exists; results are never overwritten')
    path, data = deployment(deployment_file)
    require(not output.is_relative_to(previous) and not output.is_relative_to(path.parent),
            'Choose a new result directory outside the accepted input and deployment')
    preview = inspect_workflow(path, previous, source_mode=source_mode)
    require(preview['can_continue'], 'This seed already started a continuation; inspect its retained lock/output')
    if source_timeout is None or fit_timeout is None:
        require(data.get('automatic_wall_time_limits') is False,
                'Select an updated disorder deployment with no automatic SCF or fit time limit. '
                'The selected tools require fixed time limits; nothing was started.')
    output.mkdir(parents=True, exist_ok=False)
    script,subdir,receipt={'continue':('disorder_har.py','HAR','har.json'),
        'initial':('disorder_har_start.py','initial-HAR','start.json'),
        'prepared':('disorder_prepared_har.py','prepared-HAR','prepared-HAR.json')}[source_mode]
    native_dir=output/subdir
    native_record=native_dir/receipt
    command = [data['python'], str(path.parent/script), str(previous), str(native_dir),
        '--source-executable', data['source_executable'], '--basis-library', data['basis_library'],
        '--fit-executable', data['fit_executable'], '--max-cycles', str(max_cycles),
        # Explicitly signal no limit. Old integer-only tools must not silently
        # fall back to their short per-process defaults.
        '--source-timeout', str(source_timeout).lower(), '--fit-timeout', str(fit_timeout).lower()]
    record = dict(schema='lamagoet_molecular_disorder_job_v1', status='starting', pid=os.getpid(),
        started_UTC=datetime.datetime.now(datetime.timezone.utc).isoformat(), command=command,
        preview=preview, source_mode=source_mode, job_timeout=job_timeout, authoritative_record=str(native_record))
    def save():
        (output/'job.json').write_text(json.dumps(record, indent=2)+'\n')
    def interrupted(signum, frame):
        raise InterruptedError('User/process termination signal '+str(signum))
    old_handlers={s:signal.signal(s, interrupted) for s in (signal.SIGINT, signal.SIGTERM)}
    process=None;save()
    try:
        with (output/'process.log').open('x') as log:
            process=subprocess.Popen(command, cwd=output, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True, env={**os.environ, 'OPENBLAS_NUM_THREADS':'1', 'OMP_NUM_THREADS':'1'})
            record.update(status='running', child_pid=process.pid);save()
            rc=process.wait(timeout=job_timeout)
        authoritative=json.loads(native_record.read_text()) if native_record.exists() else {}
        record.update(returncode=rc, native_status=authoritative.get('status','missing'),
            status='converged' if accepted_status(rc,authoritative,source_mode) else 'not_accepted_inspect_native_record')
        if native_record.exists():record['native_record_sha256']=digest(native_record)
    except BaseException as exc:
        record.update(status='interrupted_or_failed_requires_inspection',error=repr(exc))
        if process is not None:
            # Descendants share this private process group. Never touch another job.
            try:os.killpg(process.pid,signal.SIGTERM)
            except ProcessLookupError:pass
            try:process.wait(timeout=5)
            except subprocess.TimeoutExpired:pass
            try:os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:pass
            process.wait()
        raise
    finally:
        for s,handler in old_handlers.items():signal.signal(s,handler)
        record['finished_UTC']=datetime.datetime.now(datetime.timezone.utc).isoformat();save()
    return record


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=('inspect','run'));p.add_argument('deployment');p.add_argument('previous')
    p.add_argument('--source-mode',choices=('continue','initial','prepared'),default='continue')
    p.add_argument('--output');p.add_argument('--max-cycles',type=int,default=20)
    p.add_argument('--source-timeout',type=int);p.add_argument('--fit-timeout',type=int)
    p.add_argument('--job-timeout',type=int);a=p.parse_args()
    if a.action=='inspect':result=inspect_workflow(a.deployment,a.previous,a.source_mode)
    else:
        require(bool(a.output),'A new result directory is required')
        result=run_job(a.deployment,a.previous,a.output,a.max_cycles,a.source_timeout,a.fit_timeout,a.job_timeout,a.source_mode)
    print(json.dumps(result,indent=2))
    return 0 if a.action=='inspect' or result['status']=='converged' else 2


if __name__=='__main__':
    raise SystemExit(main())
