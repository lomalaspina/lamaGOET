"""Portable ELMO evidence contracts, no proprietary program or library needed."""
from pathlib import Path
import json,os,shlex,shutil,subprocess,sys,tempfile,unittest
from lamagoet_tools import elmo_archive_contract as c
from lamagoet_qt import qc_elmo_archive as q
from test_qc_gaussian_archive import fixture
from test_runner_regressions import RUNNERS,function_body
ROOT=Path(__file__).resolve().parents[1]


def pdb_rows():
    return ''.join(f'ATOM  {i:5d}  {label:<3} GLY     1    {0:8.3f}{0:8.3f}{z:8.3f}{1:6.2f}{0:6.2f}\n'
                   for i,label,z in [(1,'H1',0.),(2,'H2',1.)])+'END\n'


class ElmoArchive(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='elmo archive ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.lib=self.root/'data';(self.lib/'BASIS-SETS').mkdir(parents=True);(self.lib/'LIBRARIES').mkdir()
        (self.lib/'BASIS-SETS/basis').write_text('basis');(self.lib/'LIBRARIES/gly').write_text('orbitals')
        self.pdb=self.root/'job.pdb';self.pdb.write_text(pdb_rows())
        self.exe=self.root/'binary';self.exe.write_text('#!'+sys.executable+'\nimport os,pathlib,shutil,sys\n'
            'text=sys.stdin.read()\n'
            f'shutil.copy2({str(self.root/"1.elmodb.cycle.job/1.job.elmodb.fchk")!r},"job.fchk")\n'
            f'print(pathlib.Path({str(self.root/"1.elmodb.cycle.job/1.job.elmodb.out")!r}).read_text())\n'
            'pathlib.Path("mock-transfer-called").write_text(text)\n'
            'sys.exit(int(os.environ.get("ELMO_MOCK_EXIT","0")))\n');self.exe.chmod(0o700)
        self.inp=self.root/'job.elmodb.inp';self.inp.write_text(
            f" $INPUT_METHOD job_title='job' basis_set='6-31G(d,p)' iprint_level=1 ncpus=1 alloc_mem=100 bset_path='{self.lib}/' lib_path='{self.lib}/' nci=.true. $END\n"
            f" $INPUT_STRUCTURE pdb_file='{self.pdb}' ntail=0 max_atail=50 max_frtail=50 nssbond=0 $END\n")
        self.snapshot=self.root/'input.json';self.args=dict(input_file=str(self.inp),executable=str(self.exe))
        c.capture(self.snapshot,**self.args)
        self.arc=self.root/'1.elmodb.cycle.job';self.arc.mkdir();self.stem=self.arc/'1.job'
        self.ai=Path(str(self.stem)+'.elmodb.inp');self.ai.write_bytes(self.inp.read_bytes())
        self.ap=Path(str(self.stem)+'.elmodb.pdb');self.ap.write_bytes(self.pdb.read_bytes())
        self.out=Path(str(self.stem)+'.elmodb.out');self.out.write_text(''' JOB NAME: job
 - Standard basis-set : 6-31g(d,p)
 - Reading XYZ file : NO
 - Reading CIF file : NO
 - Computing overlap integrals : YES
 - Fchk file for NCI analysis : YES
 - Global charge of the system : 0
 - Total number of basis functions: 2
 1 H1 H 0.000000 0.000000 0.000000
 2 H2 H 0.000000 0.000000 1.000000
 NUMBER OF ELECTRONS : 2.0000000000
 CONGRATULATIONS: THE ELMO-TRANSFERs ENDED GRACEFULLY!!!
 "SUCCESS IS NOT FINAL, FAILURE IS NOT FATAL"
''')
        self.wave=Path(str(self.stem)+'.elmodb.fchk')
        self.wave.write_text('\n'.join(row for row in fixture().splitlines() if not row.startswith(('SCF Energy','Total Energy')))+'\n')
        self.receipt=Path(str(self.stem)+'.elmo-archive.json');self.complete()

    def complete(self,exit_code=0):return c.archive(self.snapshot,self.ai,self.ap,self.out,self.wave,self.receipt,exit_code)
    def inspect(self):return q.inspect_archive(self.arc,'job',self.snapshot)

    def test_compressed_scf_receipt_and_damage(self):
        import gzip
        path=self.out
        original=path.read_bytes()
        hashes=self.inspect()['hashes']
        packed=path.with_suffix('.out.gz')
        packed.write_bytes(gzip.compress(original))
        self.assertEqual(self.inspect()['hashes'],hashes)
        path.write_bytes(original+b'conflict')
        with self.assertRaisesRegex(ValueError,'disagree'):self.inspect()
        path.unlink()
        self.assertEqual(self.inspect()['hashes'],hashes)
        packed.write_bytes(packed.read_bytes()[:-3])
        with self.assertRaises(ValueError):self.inspect()

    def test_complete_transfer_does_not_invent_energy(self):
        r=self.inspect();self.assertIsNone(r['energy']);self.assertEqual(r['electrons'],2)
        self.assertEqual(r['energy_status'],'not_applicable_ELMO_transfer_is_not_an_SCF')

    def test_missing_energy_still_rejected_for_gaussian_and_occ(self):
        for args in ({},{'require_total_energy':False}):
            with self.subTest(args=args),self.assertRaisesRegex(ValueError,'scalar'):
                q.molecular.read_fchk(self.wave,**args)

    def test_historical_archive_not_certified(self):
        self.receipt.unlink()
        with self.assertRaisesRegex(ValueError,'artifact'):self.inspect()
        self.assertFalse(self.receipt.exists())

    def test_source_dependencies_are_bound(self):
        for p in [self.pdb,self.exe,self.lib/'BASIS-SETS/basis',self.lib/'LIBRARIES/gly']:
            old=p.read_bytes();p.write_bytes(old+b'\nchanged')
            with self.subTest(path=p),self.assertRaisesRegex(ValueError,'changed'):self.inspect()
            p.write_bytes(old)

    def test_artifact_changes_and_failed_exit_rejected(self):
        for p in [self.ai,self.ap,self.wave,self.out]:
            old=p.read_bytes();p.write_bytes(old+b'changed')
            with self.subTest(path=p),self.assertRaisesRegex(ValueError,'changed'):self.inspect()
            p.write_bytes(old)
        self.receipt.unlink()
        with self.assertRaisesRegex(ValueError,'exit'):self.complete(9)

    def test_no_overwrite_existing_evidence(self):
        with self.assertRaisesRegex(ValueError,'already exists'):self.complete()
        with self.assertRaisesRegex(ValueError,'already exists'):c.capture(self.snapshot,**self.args)

    def test_output_geometry_spin_basis_failure(self):
        settings=c.current_input(self.snapshot);old=self.out.read_text()
        for a,b in [('functions: 2','functions: 3'),('1.000000','2.000000'),(' : 6-31g(d,p)',' : sto-3g'),('ELECTRONS : 2','ELECTRONS : 3'),('GRACEFULLY!!!','unsuccessfully'),('JOB NAME: job','JOB NAME: other')]:
            self.out.write_text(old.replace(a,b))
            with self.subTest(a=a),self.assertRaises(ValueError):q.validate_outputs(self.pdb,self.out,self.wave,settings)
        for extra in ['\nERROR: transfer failed\n','\nSIGSEGV\n','\nNaN\n']:
            self.out.write_text(old+extra)
            with self.subTest(extra=extra),self.assertRaises(ValueError):q.validate_outputs(self.pdb,self.out,self.wave,settings)

    def test_nonregular_dependencies_and_occupancy(self):
        (self.lib/'LIBRARIES/link').symlink_to(self.pdb)
        with self.assertRaisesRegex(ValueError,'Symlinked'):c.current_input(self.snapshot)
        (self.lib/'LIBRARIES/link').unlink()
        self.pdb.write_text(self.pdb.read_text().replace('  1.00','  0.50'))
        with self.assertRaisesRegex(ValueError,'occupancy'):c.current_input(self.snapshot)

    def test_unknown_modes_and_settings_rejected(self):
        old=self.inp.read_text()
        for a,b in [('nci=.true.','nci=.false.'),('ntail=0','ntail=1'),('nssbond=0','nssbond=1'),('nci=.true.','nci=.true. xyz=.true.'),('nci=.true.','nci=.true. nci=.true.')]:
            self.inp.write_text(old.replace(a,b))
            with self.subTest(a=a,b=b),self.assertRaises(ValueError):c.current_input(self.snapshot)
        self.inp.write_text(old)
        with self.assertRaisesRegex(ValueError,'singlet'):c.contract(**self.args,multiplicity='3')

    def test_path_relocation_preserves_content_contract(self):
        other=self.root/'moved';other.mkdir();shutil.copytree(self.lib,other/'data');shutil.copy2(self.pdb,other/'job.pdb')
        deck=self.inp.read_text().replace(str(self.lib),str(other/'data')).replace(str(self.pdb),str(other/'job.pdb'))
        inp=other/'input';inp.write_text(deck)
        self.assertEqual(c.current_input(self.snapshot),c.contract(inp,str(self.exe)))

    def test_staging_retries_do_not_consume_cycles(self):
        candidate=self.inspect();before={p.name:c.sha(p) for p in self.arc.iterdir()}
        paths=[]
        for _ in range(2):
            result=q.molecular.stage(candidate,self.root,'job',self.snapshot,self.pdb,2,q.inspect_archive)
            paths.append(result['wavefunction']);self.assertIsNone(result['energy'])
            self.assertIn('generated_pdb_sha256',result);self.assertNotIn('generated_cif_sha256',result)
        self.assertNotEqual(*paths)
        self.assertEqual(q.molecular.next_cycle(self.root,'job','elmodb'),2)
        self.assertEqual(before,{p.name:c.sha(p) for p in self.arc.iterdir()})

    def shell(self,runner,answer,root,extra=''):
        wrapper=root/'python-adapter';wrapper.write_text('#!/bin/bash\nif [ "${1:-}" = -m ] && [ "${2:-}" = lamagoet_qt.qc_elmo_archive ]; then\nshift 2\nexec '+shlex.quote(sys.executable)+' -c '+shlex.quote(
            'import sys; from lamagoet_qt import qc_gaussian_archive as m; from lamagoet_qt import qc_elmo_archive as e; m.question=lambda *args: '+str(answer)+'; sys.exit(e.main())')+' "$@"\nfi\nexec '+shlex.quote(sys.executable)+' "$@"\n');wrapper.chmod(0o700)
        text=runner.read_text()
        script='source "$LAMAGOET_DIR/lamagoet_shell_env.sh"\nsource '+shlex.quote(str(ROOT/'lamagoet_qc_archive.sh'))+'\n'
        script+='_lamagoet_qc_python(){ printf "%s\\n" '+shlex.quote(str(wrapper))+'; }\n'
        script+='ELMODB(){\n'+function_body(text,'ELMODB')+'\n'
        script+='I=0; J=0; JOBNAME=job; SCFCALCPROG=elmodb; CHARGE=0; MULTIPLICITY=1\n'
        for key,value in dict(SCFCALC_BIN=self.exe,BASISSETDIR=self.lib/'BASIS-SETS',ELMOLIB=self.lib/'LIBRARIES',PDB=self.pdb,BASISSETG='6-31G(d,p)',NUMPROC=1,MEM=100,NTAIL=0,ATAIL=50,FRTAIL=50,NSSBOND=0,USENOSPHERA2='false',INITADP='false',IAMTONTO='false',USEGAMESS='false').items():
            script+=key+'='+shlex.quote(str(value))+'\n'
        script+='ELMODB\nprintf "INITIAL %s %s\\n" "$I" "$J"\n'+extra
        return subprocess.run(['bash','-e','-c',script],cwd=root,text=True,capture_output=True,env=os.environ|dict(PYTHONPATH=str(ROOT),LAMAGOET_DIR=str(ROOT)))

    def test_both_runner_consent_counters_and_next_transfer(self):
        before={p.name:c.sha(p) for p in self.arc.iterdir()}
        for runner in RUNNERS:
            for answer in (False,True):
                with self.subTest(runner=runner.name,answer=answer),tempfile.TemporaryDirectory(prefix='ELMO handoff ') as tmp:
                    dest=Path(tmp);shutil.copytree(self.arc,dest/self.arc.name)
                    p=self.shell(runner,answer,dest,'J=$((J+1)); printf "FIRST_FIT %s\\n" "$J"\nprintf "2\\ngeometry fixture\\nH 0 0 0\\nH 0 0 1\\n" > job.xyz\nELMODB\nprintf "NEXT_TRANSFER %s\\n" "$I"\n' if answer else '')
                    if answer:
                        self.assertEqual(p.returncode,0,p.stderr);self.assertIn('INITIAL 1 1',p.stdout)
                        self.assertIn('FIRST_FIT 2',p.stdout);self.assertIn('NEXT_TRANSFER 2',p.stdout)
                        self.assertTrue((dest/'2.elmodb.cycle.job/2.job.elmodb.fchk').is_file())
                        self.assertNotIn('xyz=.true.',(dest/'1.elmodb.cycle.job/1.job.elmodb.inp').read_text())
                        self.assertIn('xyz=.true.',(dest/'mock-transfer-called').read_text())
                    else:
                        self.assertNotEqual(p.returncode,0);self.assertIn('counters unchanged',p.stderr)
                        self.assertFalse((dest/'mock-transfer-called').exists())
                    self.assertEqual(before,{p.name:c.sha(p) for p in (dest/self.arc.name).iterdir()})

    def test_both_initial_fit_builders_do_not_load_stale_cycle_cif(self):
        for runner in RUNNERS:
            with self.subTest(runner=runner.name),tempfile.TemporaryDirectory(prefix='ELMO fit ') as tmp:
                dest=Path(tmp);shutil.copytree(self.arc,dest/self.arc.name)
                body=function_body(runner.read_text(),'SCF_TO_TONTO').split('        if [[ "$NUMPROCTONTO"')[0]
                stubs='\n'.join(n+'(){ :; }' for n in ['DEFINE_JOB_NAME','CHARGE_MULT','CRYSTAL_BLOCK','PUT_GEOM','BECKE_GRID','SCF_BLOCK_NOT_TONTO','DISPERSION_COEF','TONTO_IAM_BLOCK'])
                extra='TONTO_HEADER(){ : > stdin; }\nPROCESS_CIF(){ echo STALE_CIF >> stdin; }\nTONTO_IAM_ONLY_INPUT(){ return 1; }\n'+stubs+'\n'
                extra+='READ_ELMO_FCHK(){\n'+function_body(runner.read_text(),'READ_ELMO_FCHK')+'\n'
                extra+='SCF_TO_TONTO(){\n'+body+'\n}\nSCF_TO_TONTO\n'
                p=self.shell(runner,True,dest,extra)
                self.assertEqual(p.returncode,0,p.stderr)
                generated=(dest/'stdin').read_text();self.assertNotIn('STALE_CIF',generated)
                self.assertIn('read_elmo_fchk_file',generated)
                self.assertNotIn('read_g09_fchk_file',generated)
                self.assertIn('.lamagoet_qc_reuse/2.tonto_cycle.job.attempt-',generated)
                self.assertIn('Running Tonto, cycle number 2',p.stdout)

    def test_reused_initial_fit_retains_crystal_cell(self):
        for runner in RUNNERS:
            for cycle,initial,wanted in [(0,False,True),(7,True,True),(7,False,False)]:
                with self.subTest(runner=runner.name,cycle=cycle,initial=initial),tempfile.TemporaryDirectory() as tmp:
                    stubs='\n'.join(n+'(){ :; }' for n in ['WRITE_TONTO_WEIGHTING_OPTIONS','WRITE_TONTO_SOLVER_OPTIONS',
                        'WRITE_EXTINCTION_OPTIONS','WRITE_LAMBDA_HALF_OPTIONS','WRITE_FLACK_OPTIONS','WRITE_TONTO_CUTOFF_OPTION','WRITE_OMIT_REFLECTIONS_OPTION'])
                    script=stubs+'\nCRYSTAL_BLOCK(){\n'+function_body(runner.read_text(),'CRYSTAL_BLOCK')+'\n'
                    script+=f'SCFCALCPROG=elmodb; INITADP=false; J={cycle}; LAMAGOET_ELMO_INITIAL_FIT={str(initial).lower()}\nCRYSTAL_BLOCK\n'
                    p=subprocess.run(['bash','-e','-c',script],cwd=tmp,text=True,capture_output=True)
                    self.assertEqual(p.returncode,0,p.stderr)
                    self.assertEqual('REDIRECT tonto.cell' in (Path(tmp)/'stdin').read_text(),wanted)

    def test_fresh_producer_archive(self):
        for runner in RUNNERS:
            with self.subTest(runner=runner.name),tempfile.TemporaryDirectory(prefix='ELMO fresh ') as tmp:
                dest=Path(tmp);p=self.shell(runner,False,dest)
                self.assertEqual(p.returncode,0,p.stderr)
                self.assertTrue((dest/'1.elmodb.cycle.job/1.job.elmodb.out.gz').is_file())
                self.assertTrue((dest/'1.elmodb.cycle.job/1.job.elmo-archive.json').is_file())
                self.assertIn('INITIAL 1 0',p.stdout)

    def test_success_banner_with_failed_process_not_certified(self):
        from unittest.mock import patch
        for runner in RUNNERS:
            with self.subTest(runner=runner.name),tempfile.TemporaryDirectory() as tmp,patch.dict(os.environ,{'ELMO_MOCK_EXIT':'9'}):
                dest=Path(tmp);p=self.shell(runner,False,dest)
                self.assertNotEqual(p.returncode,0)
                self.assertFalse((dest/'1.elmodb.cycle.job/1.job.elmo-archive.json').exists())

if __name__=='__main__':unittest.main()
