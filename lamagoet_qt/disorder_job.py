"""Guarded launcher for the separately validated molecular disorder tools.

No ordinary job options, input CIF or Tonto executable is modified. This is
continuation of an explicit accepted ensemble, not automatic PART/FVAR import.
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
import numpy as np
sys.path.insert(0,sys.argv[1])
from disorder_har_consistency import verified_workflow
record,state,source=verified_workflow(sys.argv[2])
na=len(state['labels']);no=len(state['orbit_weights']);nc=len(state['probabilities'])
cov=state['expanded_covariance'];offset=9*na+no+nc
sites=[]
for i,label in enumerate(state['labels']):
    full=int(np.flatnonzero(state['parent']==i)[0])
    sites.append(dict(label=label,q=float(state['q_asu'][i]),
        conditional_esd=float(np.sqrt(cov[offset+full,offset+full]))))
orbits=[dict(index=i+1,population=float(p),conditional_esd=float(np.sqrt(cov[9*na+i,9*na+i])),
            configuration_count=int(np.count_nonzero(state['orbit']==i)))
        for i,p in enumerate(state['orbit_weights'])]
print(json.dumps(dict(schema='lamagoet_disorder_preview_v1',
    verified=True,source_QM_verified=True,free_population_parameters=no-1,
    states=nc,orbits=orbits,sites=sites,reflections=len(state['reflections']),
    independent_parameters=state['independent_parameters'],
    self_consistent_HAR=False,scope='Accepted inner fit; outer HAR not inferred',
    uncertainty='Conditional-density, absolute-sigma Gaussian covariance; not calibrated population intervals'),allow_nan=False))
'''


def inspect_workflow(deployment_file, previous):
    path, data = deployment(deployment_file)
    previous = Path(previous).expanduser().resolve()
    require((previous/'workflow.json').is_file(), 'Choose the accepted fit directory containing workflow.json')
    process = subprocess.run([data['python'], '-c', INSPECT_CODE, str(path.parent), str(previous)],
        capture_output=True, text=True, timeout=120,
        env={**os.environ, 'OPENBLAS_NUM_THREADS':'1', 'OMP_NUM_THREADS':'1'})
    require(process.returncode == 0, 'Native provenance/symmetry/covariance verification failed:\n'+process.stderr[-6000:])
    result = json.loads(process.stdout)
    require(result.get('schema') == 'lamagoet_disorder_preview_v1' and result.get('verified') is True,
            'No authoritative native preview returned')
    result.update(deployment=str(path), deployment_sha256=digest(path),
                  previous_workflow=str(previous), workflow_sha256=digest(previous/'workflow.json'),
                  can_continue=not (previous/'outer-har-execution.lock').exists())
    return result


def bounds(max_cycles, source_timeout, fit_timeout, job_timeout):
    require(type(max_cycles) is int and 1 <= max_cycles <= 100, 'Cycle bound must be 1..100')
    for value in (source_timeout, fit_timeout, job_timeout):
        require(type(value) is int and value > 0, 'Positive integer time limits required')


def accepted_status(returncode, result):
    return (returncode == 0 and result.get('schema') == 'tonto_complete_molecular_disorder_HAR_v1'
            and result.get('status') == 'converged_complete_molecular_disorder_HAR'
            and result.get('self_consistent_HAR') is True)


def run_job(deployment_file, previous, output, max_cycles=20, source_timeout=600,
            fit_timeout=3600, job_timeout=86400):
    require(os.name != 'nt', 'Run this experimental local workflow from lamaGOET inside Linux/WSL.')
    bounds(max_cycles, source_timeout, fit_timeout, job_timeout)
    output = Path(output).expanduser().resolve(); previous = Path(previous).expanduser().resolve()
    require(not output.exists(), 'Result directory already exists; results are never overwritten')
    path, data = deployment(deployment_file)
    require(not output.is_relative_to(previous) and not output.is_relative_to(path.parent),
            'Choose a new result directory outside the accepted input and deployment')
    preview = inspect_workflow(path, previous)
    require(preview['can_continue'], 'This seed already started a continuation; inspect its retained lock/output')
    output.mkdir(parents=True, exist_ok=False)
    command = [data['python'], str(path.parent/'disorder_har.py'), str(previous), str(output/'HAR'),
        '--source-executable', data['source_executable'], '--basis-library', data['basis_library'],
        '--fit-executable', data['fit_executable'], '--max-cycles', str(max_cycles),
        '--source-timeout', str(source_timeout), '--fit-timeout', str(fit_timeout)]
    record = dict(schema='lamagoet_molecular_disorder_job_v1', status='starting', pid=os.getpid(),
        started_UTC=datetime.datetime.now(datetime.timezone.utc).isoformat(), command=command,
        preview=preview, job_timeout=job_timeout, authoritative_record=str(output/'HAR/har.json'))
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
        authoritative=json.loads((output/'HAR/har.json').read_text()) if (output/'HAR/har.json').exists() else {}
        record.update(returncode=rc, native_status=authoritative.get('status','missing'),
            status='converged' if accepted_status(rc,authoritative) else 'not_accepted_inspect_native_record')
        if (output/'HAR/har.json').exists():record['native_record_sha256']=digest(output/'HAR/har.json')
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
    p.add_argument('--output');p.add_argument('--max-cycles',type=int,default=20)
    p.add_argument('--source-timeout',type=int,default=600);p.add_argument('--fit-timeout',type=int,default=3600)
    p.add_argument('--job-timeout',type=int,default=86400);a=p.parse_args()
    if a.action=='inspect':result=inspect_workflow(a.deployment,a.previous)
    else:
        require(bool(a.output),'A new result directory is required')
        result=run_job(a.deployment,a.previous,a.output,a.max_cycles,a.source_timeout,a.fit_timeout,a.job_timeout)
    print(json.dumps(result,indent=2))
    return 0 if a.action=='inspect' or result['status']=='converged' else 2


if __name__=='__main__':
    raise SystemExit(main())
