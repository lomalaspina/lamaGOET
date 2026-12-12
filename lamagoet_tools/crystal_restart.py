"""Guarded GUESSYMP support with explicitly scoped scientific/runtime checks.

Production callers must preserve the fresh-SCF input and retry only the explicitly
recognized pre-SCF missing-vector refusal. Unknown cases always fail closed.
"""
from __future__ import annotations
import argparse,hashlib,json,math,os,re,shutil,subprocess,sys,tempfile
from pathlib import Path
from . import crystal_geometry as cg
from .crystal_restart_impl import guessymp_checks as checks
from .crystal_restart_impl import guessymp_provenance as provenance
from .crystal_restart_impl import provenance_contract as common
from .crystal_restart_impl import restart_contract as contract

ENGINE_SHA='b3b997c94cc2172fc9169c687df6beb35fd5f116360b9bac9af6c244b76ce195'
SERIAL_ENGINE_SHA='567b0f02d382682845f3088556a0fd162347160ca1ce846b1b74d2c087df1d00'
SERIAL_DRIVER_SHA='99f1a250fc7b104f46a78505499344df0e75073103b15995991165e321c02b0c'
PROPERTIES_SHA='2c906ad3cd233e1322feacdd11a175dd459d8e343e20eafe988d6aabb2219305'
DRIVER_SHA='ae7f1a331d54044b593f09d3f324e4e415cd0a9064027310e72e6c2e88627012'
ADAPTED_SHA='fd7362164a426c48e205580c5f3fac36f7ee256d5828e47dfd43102ba6719cf2'
# Exact cell, numeric space group, ordered elements, basis and SCF settings of
# both validated Natrolite comparisons. Coordinates and labels are NOT in this
# hash: they are checked independently against the preceding source geometry.
NATROLITE_INVARIANTS_SHA='5942869cf8947144fe539877616e4e99977dfab69ef49a971302bf1c705d5a58'
SERIAL_UKS_INVARIANTS_SHA='a0037bcfe8022a2d961947dcf2a1374609f8565bf4a50aaecda7f6e689fb74ed'
# Serial Co/V: unchanged-geometry and saved HAR8->9 charge/spin controls pass.
# HAR7->8 is a documented pre-SCF missing-vector refusal, not a passing test.
SERIAL_CO_UKS_INVARIANTS_SHA='372db80eeef69811ee22be9984446d79b82790a34124559532fc5b1fd83346d1'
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
    require(sep and nproc in ('1','2'),'Changed-geometry reuse requires a validated serial or two-rank runtime')
    configured_path=shutil.which(configured) or configured
    configured_path=Path(configured_path).resolve()
    require(configured_path.is_file() and configured_path.name=='runcry23','Unsupported configured CRYSTAL driver')
    driver=(configured_path if nproc=='1' else Path(os.environ.get('CRYSTAL_PARALLEL_BIN') or configured_path.with_name('runPcry23')).resolve())
    version=os.environ.get('VERSION','v1.0.1')
    require(version=='v1.0.1','Unvalidated CRYSTAL version')
    executable_root=os.environ.get('CRY23_EXEDIR','')
    require(executable_root and Path(executable_root).is_absolute(),
            'CRY23_EXEDIR must name the configured absolute CRYSTAL installation; load its cry23.bashrc')
    exedir=Path(executable_root)/version
    engine=exedir/('crystal' if nproc=='1' else 'Pcrystal');properties=exedir/'properties'
    require(sha(driver)==(SERIAL_DRIVER_SHA if nproc=='1' else DRIVER_SHA) and
            sha(engine)==(SERIAL_ENGINE_SHA if nproc=='1' else ENGINE_SHA) and sha(properties)==PROPERTIES_SHA,
            'Runtime differs from a validated CRYSTAL23 installation; use a fresh SCF from scratch')
    context=dict(runner_sha256=sha(driver),executable_sha256=sha(engine),
                 properties_sha256=sha(properties),nproc=int(nproc),version=version)
    return context,driver,properties

def adapted_driver(config,base):
    context,driver,_=runtime(config)
    if context['nproc']==1:
        # Serial vendor staging needs no patch. Retain an immutable job-local
        # copy for transaction checks; the configured serial launcher has the
        # same verified hash and is the one used by the shell wrapper.
        target=base/('runcry23-serial-'+SERIAL_DRIVER_SHA[:16])
        if not target.exists():
            with target.open('xb') as f:f.write(driver.read_bytes())
            target.chmod(0o755)
        require(sha(target)==SERIAL_DRIVER_SHA,'Local serial launcher evidence changed')
        return target.resolve()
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
    resource.setrlimit(resource.RLIMIT_FSIZE,(128*1024**2,128*1024**2))

def bind_archive_geometry(folder,expected):
    """Bind the binary to its archived formatted wavefunction and SCF geometry.

    FMWF/EXTPRT operate on a copy with no SCF. This is an import certificate,
    not a claim that the present executable produced the archived calculation.
    """
    require(sha(folder/'fort.98')==expected['f98_sha256'],
            'Archived binary and formatted wavefunctions do not describe the same state')
    rows=(folder/'fort.34').read_text().splitlines()
    head=rows[0].split()
    require(len(head)>=5 and head[3]=='E' and math.isfinite(float(head[4])),
            'Missing wavefunction-bound EXTPRT energy')
    require(abs(float(head[4])-expected['energy_Ha'])<=1e-10,
            'Archived wavefunction energy differs from its completed SCF output')
    # Properties appends E/DE metadata to the ordinary three-integer header.
    # Normalize only a NEW evidence copy for the established geometry reader.
    derived=folder/'properties-geometry.gui'
    with derived.open('x') as f:f.write(' '.join(head[:3])+'\n'+'\n'.join(rows[1:])+'\n')
    actual=cg.inspect_gui(derived);table=expected['geometry']
    lattice=table['lattice'];volume=cg.determinant(lattice)
    require(abs(volume)>1e-8,'Singular source geometry')
    require(actual['symmetry_operations']==len(table['operations']),'Source symmetry count mismatch')
    require(max(abs(x-y) for a,b in zip(actual['primitive_lattice_angstrom'],lattice) for x,y in zip(a,b))<2e-9,
            'Source wavefunction lattice differs from its SCF output')
    require([a['atomic_number'] for a in actual['primitive_atoms']]==[a['z'] for a in table['atoms']],
            'Source wavefunction ordered atoms differ from its SCF output')
    def cross(a,b):return [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]]
    reciprocals=[cross(lattice[(i+1)%3],lattice[(i+2)%3]) for i in range(3)]
    errors=[]
    for atom,reference in zip(actual['primitive_atoms'],table['atoms']):
        ref=[sum(reference['xyz'][j]*lattice[j][i] for j in range(3)) for i in range(3)]
        delta=[x-y for x,y in zip(atom['cartesian_angstrom'],ref)]
        fractional=[sum(x*y for x,y in zip(delta,row))/volume for row in reciprocals]
        wrapped=[x-round(x) for x in fractional]
        errors.append(math.sqrt(sum(sum(wrapped[j]*lattice[j][i] for j in range(3))**2 for i in range(3))))
    require(max(errors)<2e-9,'Source wavefunction atom geometry differs from its SCF output')
    return dict(formatted_wavefunction_sha256=sha(folder/'fort.98'),geometry_file_sha256=sha(folder/'fort.34'),
                maximum_ordered_periodic_geometry_error_A=max(errors),energy_Ha=float(head[4]))

def prepare_pair(job,base,properties,validation_scope='natrolite_closed_shell',archive_binding=None):
    folder=Path(tempfile.mkdtemp(prefix=job+'.source-pair.',dir=base))
    source=Path(job+'.f9');source_sha=sha(source)
    shutil.copy2(source,folder/'fort.9')
    extra='FMWF\nEXTPRT\n' if archive_binding is not None else ''
    (folder/'INPUT').write_text(extra+'XFAC\n1 0\n0 0 0\nEND\nEND\n')
    record=dict(status='running',source=str(source.resolve()),source_sha256=source_sha,
        executable_sha256=sha(properties),no_SCF=True,input_sha256=sha(folder/'INPUT'),
        command=[str(properties)],wall_limit_seconds=120,validation_scope=validation_scope)
    save(folder/'run.json',record)
    try:
        with (folder/'INPUT').open('rb') as inp,(folder/'stdout').open('xb') as out:
            result=subprocess.run([str(properties)],cwd=folder,stdin=inp,stdout=out,stderr=subprocess.STDOUT,
                timeout=120,preexec_fn=limits,
                env=dict(os.environ,OMP_NUM_THREADS='1',MKL_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1'))
        text=(folder/'stdout').read_text(errors='replace')
        require(result.returncode==0 and 'ENDPROP' in text and
                not re.search(r'ERROR\s*\*|\bNaN\b|\bInfinity\b',text,re.I),'Density preparation failed; inspect saved properties output')
        def fzero(section):
            tail=section.split('REAL PART   IMAG. PART    Fhkl',1)[1]
            row=next(line for line in tail.splitlines() if line.strip())
            require(tuple(int(row[j:j+3]) for j in (0,3,6))==(0,0,0),'Unexpected normalization probe')
            fields=row[9:].split();require(len(fields)==6,'Truncated normalization probe')
            return [float(fields[3]),float(fields[4])]
        is_spin='UNRESTRICTED OPEN SHELL' in text
        f000=fzero(text.split('ALPHA+BETA ELECTRONS',1)[1] if is_spin else text)
        spin000=fzero(text.split('ALPHA-BETA ELECTRONS',1)[1]) if is_spin else [0.0,0.0]
        dimensions={key:int(re.search(pattern,text)[1]) for key,pattern in {
            'atoms':r'N\. OF ATOMS PER CELL\s+(\d+)', 'shells':r'NUMBER OF SHELLS\s+(\d+)',
            'AOs':r'NUMBER OF AO\s+(\d+)'}.items()}
        record.update(status='pass_source_pair',exit_code=result.returncode,F000=f000,spin_F000=spin000,
            n_spin=2 if is_spin else 1,dimensions=dimensions,
            clean_properties_completion=True,reducible_sha256=sha(folder/'fort.13'),
            source_unchanged=sha(source)==source_sha,stdout_sha256=sha(folder/'stdout'))
        checks.verify_source_pair(record,source,folder/'fort.13')
        if archive_binding is not None:record['archive_binding']=bind_archive_geometry(folder,archive_binding)
    except BaseException as exc:
        record.update(status='failed',error=str(exc));raise
    finally:save(folder/'run.json',record)
    return folder,record

def record_source(job,config,import_receipt=None):
    base,path,_=paths(job);save(path,dict(status='invalid_no_completed_source_pair'))
    try:
        _record_source(job,config,import_receipt,base,path)
    except Exception as exc:
        # A failed certification must invalidate an older successful source,
        # but retain its actual refusal instead of leaving a missing-key error
        # for the next HAR cycle. No partial pair can become a restart source.
        save(path,dict(status='invalid_no_completed_source_pair',
                       reason=str(exc),failure_stage='source_certification'))
        raise

def _record_source(job,config,import_receipt,base,path):
    context,_,properties=runtime(config)
    submitted=Path(job+'.d12').read_text();plain=provenance.plain_input(submitted)
    scope=validated_scope(plain,context)
    output=Path(job+'.out').read_text(errors='replace')
    # Reject unsupported input/output BEFORE starting even a cheap properties step.
    source_geometry,source_energy,_=provenance.successful_output(output,contract.parse(plain))
    atoms,evidence=identities(job,Path(job+'.d12'))
    binding=None
    if import_receipt is not None:
        binding=dict(f98_sha256=sha(Path(job+'.f98')),geometry=source_geometry,energy_Ha=source_energy)
    folder,pair=prepare_pair(job,base,properties,scope,binding)
    result=provenance.make_record(submitted,output,atoms,pair,Path(job+'.f9'),folder/'fort.13',context,successful_exit=True)
    result.update(source_pair_file=str((folder/'fort.13').resolve()),identity_evidence=evidence,
                  producer_record_sha256=sha(folder/'run.json'))
    if import_receipt is not None:
        result.update(source_origin='archived_source_revalidated_no_new_SCF',
                      archive_receipt_sha256=sha(import_receipt),archive_binding=pair['archive_binding'])
    result['payload_sha256']=common.payload_hash(result);save(path,result)

def adopt(job,config,receipt):
    receipt=owned(receipt,Path('.lamagoet_qc_reuse'))
    require(receipt.name=='qc-reuse.json','Not an archive reuse receipt')
    record=json.loads(receipt.read_text())
    require(record.get('status')=='reused_completed_SCF_no_new_SCF_or_properties',
            'Completed archive was not successfully restored')
    require(not any((receipt.parent/name).exists() for name in ('REUSE_TRANSACTION_PENDING','FAILED_REUSE_TRANSACTION')),
            'Archive restore is incomplete')
    require(record.get('generated_input_sha256')==sha(Path(job+'.d12')),'Input changed since archive consent')
    for ext in ('f9','f98','out'):
        require(record.get('restored_working_hashes',{}).get(ext)==sha(Path(job+'.'+ext)),
                'Working '+ext+' differs from the verified archive restore')
    record_source(job,config,import_receipt=receipt)

def prepare(job,config):
    base,path,candidate_path=paths(job);save(candidate_path,dict(status='invalid_no_candidate'))
    require(path.is_file(),'No previous successful SCF has a certified GUESSYMP source pair')
    record=json.loads(path.read_text())
    require(isinstance(record,dict),'Invalid GUESSYMP source-pair record')
    require(record.get('status')=='verified_source_pair',
            'Previous SCF guess was not certified: '+str(record.get('reason') or
            'no completed source pair; inspect the preceding certification warning'))
    require(record.get('version')==3 and record.get('method')=='GUESSYMP' and
            record.get('payload_sha256')==common.payload_hash(record),
            'Invalid GUESSYMP source-pair provenance or checksum')
    require(isinstance(record.get('source_pair_file'),str) and bool(record['source_pair_file']),
            'Certified GUESSYMP source pair is missing its reducible-density path')
    source13=owned(record['source_pair_file'],base)
    context,_,_=runtime(config)
    current=Path(job+'.d12').read_text();atoms,evidence=identities(job,Path(job+'.d12'))
    validated_scope(current,context)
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

def validated_scope(plain,context=None):
    signature=hashlib.sha256(json.dumps(contract.parse(plain).invariants(),separators=(',',':')).encode()).hexdigest()
    supported={NATROLITE_INVARIANTS_SHA:('natrolite_closed_shell',2),
               SERIAL_UKS_INVARIANTS_SHA:('tetragonal_serial_uks',1),
               SERIAL_CO_UKS_INVARIANTS_SHA:('tetragonal_co_serial_uks',1)}
    require(signature in supported,'Changed-geometry reuse is outside the validated cell/basis/spin/SCF settings')
    name,nproc=supported[signature]
    require(context is None or context['nproc']==nproc,'This physical input has not been validated at the requested processor count')
    return name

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
    parser.add_argument('action',choices=('record','adopt','prepare','promote','driver','rollback','verify','invalidate'))
    parser.add_argument('job');parser.add_argument('context',nargs='?',default='')
    parser.add_argument('receipt',nargs='?',default='')
    args=parser.parse_args(argv)
    try:
        if args.action=='invalidate':
            _,path,_=paths(args.job);save(path,dict(status='invalid_no_completed_source_pair'))
        elif args.action=='record':record_source(args.job,args.context)
        elif args.action=='adopt':adopt(args.job,args.context,args.receipt)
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
