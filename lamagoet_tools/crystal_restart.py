"""Guarded, initially Natrolite-scoped GUESSYMP restart support.

Production callers must preserve the cold input and retry only the explicitly
recognized pre-SCF missing-vector refusal. Unknown cases always fail closed.
"""
from __future__ import annotations
import argparse,hashlib,json,os,re,shutil,subprocess,sys,tempfile
from pathlib import Path
from . import crystal_geometry as cg
from .crystal_restart_impl import guessymp_checks as checks
from .crystal_restart_impl import guessymp_provenance as provenance
from .crystal_restart_impl import provenance_contract as common
from .crystal_restart_impl import restart_contract as contract

ENGINE_SHA='b3b997c94cc2172fc9169c687df6beb35fd5f116360b9bac9af6c244b76ce195'
PROPERTIES_SHA='2c906ad3cd233e1322feacdd11a175dd459d8e343e20eafe988d6aabb2219305'
DRIVER_SHA='ae7f1a331d54044b593f09d3f324e4e415cd0a9064027310e72e6c2e88627012'
ADAPTED_SHA='fd7362164a426c48e205580c5f3fac36f7ee256d5828e47dfd43102ba6719cf2'
# Exact cell, numeric space group, ordered elements, basis and SCF settings of
# both validated Natrolite comparisons. Coordinates and labels are NOT in this
# hash: they are checked independently against the preceding source geometry.
NATROLITE_INVARIANTS_SHA='5942869cf8947144fe539877616e4e99977dfab69ef49a971302bf1c705d5a58'
BAD_COPY=' cp -f $INPDIR/"$F9PREFIX".f13 ${n}:$TMPDIR/fort.13'
GOOD_COPY=' cp -f $INPDIR/"$F9PREFIX".f13 $TMPDIR/fort.13'
require=contract.require
sha=checks.sha

def save(path,record):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(dir=path.parent,prefix=path.name+'.')
    try:
        with os.fdopen(fd,'w') as f:
            json.dump(record,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if Path(name).exists():Path(name).unlink()

def atomic_text(path,text):
    atomic_bytes(path,text.encode())

def atomic_bytes(path,data):
    path=Path(path);fd,name=tempfile.mkstemp(dir=path.parent,prefix=path.name+'.')
    try:
        with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(name,path)
    finally:
        if Path(name).exists():Path(name).unlink()

def paths(job):
    require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]*',job) is not None,'Unsupported restart job name')
    base=Path('.lamagoet_crystal_mpi');base.mkdir(exist_ok=True)
    return base,base/(job+'.guessymp-provenance.json'),base/(job+'.guessymp-candidate.json')

def owned(path,base):
    result=Path(path).resolve()
    require(result.is_relative_to(base.resolve()),'Restart evidence leaves the job-local evidence directory')
    return result

def runtime(config):
    configured,sep,nproc=config.rpartition('|')
    require(sep and nproc=='2','Changed-geometry reuse currently validated for two MPI ranks only')
    configured_path=shutil.which(configured) or configured
    configured_path=Path(configured_path).resolve()
    require(configured_path.is_file() and configured_path.name=='runcry23','Unsupported configured CRYSTAL driver')
    driver=Path(os.environ.get('CRYSTAL_PARALLEL_BIN') or configured_path.with_name('runPcry23')).resolve()
    version=os.environ.get('VERSION','v1.0.1')
    require(version=='v1.0.1','Unvalidated CRYSTAL version')
    exedir=Path(os.environ.get('CRY23_EXEDIR',''))/version
    engine=exedir/'Pcrystal';properties=exedir/'properties'
    require(sha(driver)==DRIVER_SHA and sha(engine)==ENGINE_SHA and sha(properties)==PROPERTIES_SHA,
            'Runtime differs from the validated Natrolite CRYSTAL23 installation; use cold SCF')
    context=dict(runner_sha256=sha(driver),executable_sha256=sha(engine),
                 properties_sha256=sha(properties),nproc=2,version=version)
    return context,driver,properties

def adapted_driver(config,base):
    _,driver,_=runtime(config)
    text=driver.read_text();require(text.count(BAD_COPY)==1,'Unknown vendor f13 staging layout')
    text=text.replace(BAD_COPY,GOOD_COPY)
    require(hashlib.sha256(text.encode()).hexdigest()==ADAPTED_SHA,'Unexpected local adapter content')
    target=base/('runPcry23-f13-'+DRIVER_SHA[:16])
    if not target.exists():
        with target.open('x') as f:f.write(text)
        target.chmod(0o755)
    require(sha(target)==ADAPTED_SHA,'Local staging adapter changed')
    return target.resolve()

def identities(job,input_path):
    failures=[]
    for path,archive in [(Path(job+'.archive.cif'),True),(Path(job+'.fractional.cif1'),False)]:
        if not path.is_file():continue
        try:
            _,atoms,_=cg.identify(input_path,path)
            if archive:require(len(cg.labelled_atoms(path))==len(atoms),'Archive has extra atoms')
            return atoms,dict(path=str(path.resolve()),sha256=sha(path),archive=archive)
        except (ValueError,KeyError,IndexError) as exc:failures.append(str(exc))
    raise ValueError('No unambiguous same-geometry atom labels: '+'; '.join(failures))

def limits():
    import resource  # Only invoked by the validated Linux properties route.
    resource.setrlimit(resource.RLIMIT_AS,(8*1024**3,8*1024**3))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_CPU,(120,120))

def prepare_pair(job,base,properties):
    folder=Path(tempfile.mkdtemp(prefix=job+'.source-pair.',dir=base))
    source=Path(job+'.f9');source_sha=sha(source)
    shutil.copy2(source,folder/'fort.9')
    (folder/'INPUT').write_text('XFAC\n1 0\n0 0 0\nEND\nEND\n')
    record=dict(status='running',source=str(source.resolve()),source_sha256=source_sha,
        executable_sha256=sha(properties),no_SCF=True,input_sha256=sha(folder/'INPUT'),
        command=[str(properties)],wall_limit_seconds=120)
    save(folder/'run.json',record)
    try:
        with (folder/'INPUT').open('rb') as inp,(folder/'stdout').open('xb') as out:
            result=subprocess.run([str(properties)],cwd=folder,stdin=inp,stdout=out,stderr=subprocess.STDOUT,
                timeout=120,preexec_fn=limits,
                env=dict(os.environ,OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'))
        text=(folder/'stdout').read_text(errors='replace')
        require(result.returncode==0 and 'ENDPROP' in text and
                not re.search(r'ERROR\s*\*|\bNaN\b|\bInfinity\b',text,re.I),'Density preparation failed; inspect saved properties output')
        section=text.split('REAL PART   IMAG. PART    Fhkl',1)[1].split('TTTTTT')[0]
        rows=[row for row in section.splitlines() if row.strip()]
        require(len(rows)==1 and tuple(int(rows[0][j:j+3]) for j in (0,3,6))==(0,0,0),'Unexpected normalization probe')
        fields=rows[0][9:].split();f000=[float(fields[3]),float(fields[4])]
        dimensions={key:int(re.search(pattern,text)[1]) for key,pattern in {
            'atoms':r'N\. OF ATOMS PER CELL\s+(\d+)', 'shells':r'NUMBER OF SHELLS\s+(\d+)',
            'AOs':r'NUMBER OF AO\s+(\d+)'}.items()}
        record.update(status='pass_source_pair',exit_code=result.returncode,F000=f000,dimensions=dimensions,
            clean_properties_completion=True,reducible_sha256=sha(folder/'fort.13'),
            source_unchanged=sha(source)==source_sha,stdout_sha256=sha(folder/'stdout'))
        checks.verify_source_pair(record,source,folder/'fort.13')
    except BaseException as exc:
        record.update(status='failed',error=str(exc));raise
    finally:save(folder/'run.json',record)
    return folder,record

def record_source(job,config):
    base,path,_=paths(job);save(path,dict(status='invalid_no_completed_source_pair'))
    context,_,properties=runtime(config)
    submitted=Path(job+'.d12').read_text();plain=provenance.plain_input(submitted)
    validated_scope(plain)
    output=Path(job+'.out').read_text(errors='replace')
    # Reject unsupported input/output BEFORE starting even a cheap properties step.
    provenance.successful_output(output,contract.parse(plain))
    atoms,evidence=identities(job,Path(job+'.d12'))
    folder,pair=prepare_pair(job,base,properties)
    result=provenance.make_record(submitted,output,atoms,pair,Path(job+'.f9'),folder/'fort.13',context,successful_exit=True)
    result.update(source_pair_file=str((folder/'fort.13').resolve()),identity_evidence=evidence,
                  producer_record_sha256=sha(folder/'run.json'))
    result['payload_sha256']=common.payload_hash(result);save(path,result)

def prepare(job,config):
    base,path,candidate_path=paths(job);save(candidate_path,dict(status='invalid_no_candidate'))
    context,_,_=runtime(config)
    record=json.loads(path.read_text());source13=owned(record['source_pair_file'],base)
    current=Path(job+'.d12').read_text();atoms,evidence=identities(job,Path(job+'.d12'))
    validated_scope(current)
    deck,audit=provenance.prepare(record,current,atoms,Path(job+'.f9'),source13,context)
    driver=adapted_driver(config,base)
    folder=Path(tempfile.mkdtemp(prefix=job+'.restart-attempt.',dir=base))
    shutil.copy2(job+'.f9',folder/'restart.f9');shutil.copy2(source13,folder/'restart.f13')
    (folder/'candidate.d12').write_text(deck)
    (folder/'cold.d12').write_bytes(Path(job+'.d12').read_bytes())
    candidate=dict(status='prepared',folder=str(folder.resolve()),context=context,
        source_wave_sha256=sha(folder/'restart.f9'),source_reducible_sha256=sha(folder/'restart.f13'),
        input_sha256=sha(Path(job+'.d12')),candidate_sha256=sha(folder/'candidate.d12'),
        parent_record_sha256=sha(path),identity_evidence=evidence,audit=audit,
        adapter=str(driver),adapter_sha256=sha(driver))
    candidate['payload_sha256']=common.payload_hash(candidate);save(candidate_path,candidate)

def candidate(job,config):
    base,_,path=paths(job);record=json.loads(path.read_text())
    require(record.get('status')=='prepared' and record.get('payload_sha256')==common.payload_hash(record),'No valid prepared candidate')
    context,_,_=runtime(config);require(context==record['context'],'Prepared runtime changed')
    folder=owned(record['folder'],base)
    for name,key in [('restart.f9','source_wave_sha256'),('restart.f13','source_reducible_sha256'),
                     ('candidate.d12','candidate_sha256'),('cold.d12','input_sha256')]:
        require(sha(folder/name)==record[key],'Prepared restart artifact changed')
    require(sha(owned(record['adapter'],base))==record['adapter_sha256'],'Prepared staging adapter changed')
    return record,folder

def promote(job,config):
    record,folder=candidate(job,config)
    require(sha(Path(job+'.d12'))==record['input_sha256'] and sha(Path(job+'.f9'))==record['source_wave_sha256'],
            'Input or wavefunction changed after restart decision')
    require(folder.is_relative_to(Path.cwd()),'Restart prefix is not job-relative')
    # A launcher that fails before writing output must not leave a stale success
    # available to the completion check. Preserve it, never silently discard it.
    if Path(job+'.out').exists():
        shutil.copy2(job+'.out',folder/'previous.out')
        Path(job+'.out').unlink()
    atomic_bytes(job+'.d12',(folder/'candidate.d12').read_bytes())
    return str(folder.relative_to(Path.cwd())/'restart')

def rollback_missing_vector(job,config):
    record,folder=candidate(job,config)
    output=Path(job+'.out').read_text(errors='replace')
    require(checks.is_pre_scf_missing_vector_failure(output),'Not the supported pre-SCF mapping refusal')
    require(sha(Path(job+'.d12'))==record['candidate_sha256'],'Attempt input changed')
    require(sha(Path(job+'.f9'))==record['source_wave_sha256'],'Failed attempt changed source wavefunction')
    # Preserve before restoring. Never bless the failed attempt or overwrite it.
    with (folder/'failed-restart.out').open('x') as f:f.write(output)
    wrapper=Path('.lamagoet_crystal_mpi')/(job+'.scf-wrapper.log')
    if wrapper.exists():shutil.copy2(wrapper,folder/'failed-wrapper.log')
    atomic_bytes(job+'.d12',(folder/'cold.d12').read_bytes())
    save(folder/'fallback.json',dict(status='restored_cold_input_after_pre_SCF_refusal',
        failed_output_sha256=sha(folder/'failed-restart.out'),restored_input_sha256=sha(Path(job+'.d12'))))

def validated_scope(plain):
    signature=hashlib.sha256(json.dumps(contract.parse(plain).invariants(),separators=(',',':')).encode()).hexdigest()
    require(signature==NATROLITE_INVARIANTS_SHA,
            'Changed-geometry reuse is limited to the validated Natrolite cell/basis/PBE0/SCF settings')

def verify_attempt(job,config):
    record,folder=candidate(job,config)
    require(sha(Path(job+'.d12'))==record['candidate_sha256'],'Completed attempt input changed')
    output=Path(job+'.out').read_text()
    result=provenance.verify_completed_attempt(Path(job+'.d12').read_text(),output,successful_exit=True)
    result.update(status='completed_geometry_and_mapping_checks',output_sha256=sha(Path(job+'.out')),
                  input_sha256=record['candidate_sha256'])
    save(folder/'completion.json',result)
    return result

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=('record','prepare','promote','driver','rollback','verify','invalidate'))
    parser.add_argument('job');parser.add_argument('context',nargs='?',default='')
    args=parser.parse_args(argv)
    try:
        if args.action=='invalidate':
            _,path,_=paths(args.job);save(path,dict(status='invalid_no_completed_source_pair'))
        elif args.action=='record':record_source(args.job,args.context)
        elif args.action=='prepare':prepare(args.job,args.context)
        elif args.action=='promote':print(promote(args.job,args.context))
        elif args.action=='driver':
            record,_=candidate(args.job,args.context);print(record['adapter'])
        elif args.action=='rollback':rollback_missing_vector(args.job,args.context)
        elif args.action=='verify':
            verify_attempt(args.job,args.context)
    except (OSError,ValueError,KeyError,IndexError,TypeError,AttributeError,subprocess.SubprocessError) as exc:
        print('GUESSYMP not certified: '+str(exc),file=sys.stderr);return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
