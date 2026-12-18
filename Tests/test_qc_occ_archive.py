"""Synthetic OCC archive contracts and both actual runner handoffs; no OCC SCF."""
from pathlib import Path
import json,os,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
from lamagoet_qt import qc_occ_archive as q
from lamagoet_tools import occ_archive_contract as contract
from test_qc_gaussian_archive import fixture,scalar
from test_runner_regressions import RUNNERS,function_body
ROOT=Path(__file__).resolve().parents[1]


class OccArchive(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);old=Path.cwd();os.chdir(self.root);self.addCleanup(os.chdir,old)
        self.data=self.root/'data';(self.data/'basis').mkdir(parents=True)
        (self.data/'basis/fixture.json').write_text('basis data')
        self.basis=self.root/'external.json';self.basis.write_text('external basis')
        self.exe=self.root/'mock-occ';self.exe.write_text('#!/bin/sh\nexit 99\n');self.exe.chmod(0o755)
        self.xyz=self.root/'test.xyz';self.xyz.write_text('2\nfixture\nH1 0 0 0\nH2 0 0 1\n')
        self.kwargs=dict(executable=str(self.exe),xyz=str(self.xyz),method='rhf',basis=str(self.basis),charge='0',multiplicity='1',data_directory=str(self.data))
        self.snapshot=self.root/'input.json';contract.write_input(self.snapshot,**self.kwargs)
        self.archive=self.root/'1.OCC.cycle.test';self.archive.mkdir();self.stem=self.archive/'1.test'
        self.ax=self.archive/'1.test.xyz';self.ax.write_bytes(self.xyz.read_bytes())
        self.out=self.archive/'1.test.out';self.out.write_text('Method string rhf\nBasis name '+str(self.basis)+'\nShell kind spherical\nNet charge 0\nMultiplicity 1\n'+
            "Geometry 'test.xyz' (au) ----\n H 0.000000 0.000000 0.000000\n H 0.000000 0.000000 1.889726\nInertia tensor\n"+
            'Number of  basis functions: 2\nrestricted spinorbital SCF energy converged after 1 seconds\ntotal -1.1\nA job well done\n')
        fchk=fixture().splitlines(keepends=True);fchk[1]=f'{"SP":10s} {"rhf":30s} {self.basis.name:>30s}\n'
        self.wave=self.archive/'1.test.fchk';self.wave.write_text(''.join(fchk).replace(scalar('Total Energy',-1.1,'R'),''))
        self.receipt=self.archive/'1.test.occ-archive.json';self.complete()
    def complete(self,code=0):
        return contract.archive(self.snapshot,self.ax,self.out,self.wave,self.receipt,code)
    def inspect(self):return q.inspect_archive(self.archive,'test',self.snapshot)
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

    def test_valid_read_only_archive_and_missing_total_energy(self):
        before={p:q.sha(p) for p in self.archive.iterdir()}
        self.assertEqual(self.inspect()['electrons'],2)
        self.assertEqual(before,{p:q.sha(p) for p in before})
    def test_no_historical_receipt_is_not_reconstructed(self):
        self.receipt.unlink()
        with self.assertRaisesRegex(ValueError,'Missing/nonregular'):self.inspect()
        self.assertFalse(self.receipt.exists())
    def test_basis_data_binary_and_xyz_changes_refused(self):
        for p in (self.basis,self.data/'basis/fixture.json',self.exe,self.xyz):
            old=p.read_bytes();p.write_bytes(old+b'changed')
            with self.subTest(path=p),self.assertRaisesRegex(ValueError,'changed'):self.inspect()
            p.write_bytes(old)
    def test_post_scf_dependency_change_refused(self):
        self.receipt.unlink();self.basis.write_text('new basis')
        with self.assertRaisesRegex(ValueError,'changed'):self.complete()
        self.assertFalse(self.receipt.exists())
    def test_output_or_wave_changed_after_receipt_refused(self):
        for p in (self.out,self.wave,self.ax):
            old=p.read_bytes();p.write_bytes(old+b'changed')
            with self.subTest(path=p),self.assertRaisesRegex(ValueError,'changed'):self.inspect()
            p.write_bytes(old)
    def test_no_overwrite_input_or_receipt(self):
        with self.assertRaisesRegex(ValueError,'already'):contract.write_input(self.snapshot,**self.kwargs)
        with self.assertRaisesRegex(ValueError,'already'):self.complete()
    def test_nonzero_exit_cannot_certify_a_success_banner(self):
        self.receipt.unlink()
        with self.assertRaisesRegex(ValueError,'exit'):self.complete(99)
        self.assertFalse(self.receipt.exists())
    def test_false_completion_setting_energy_and_dimension_rejected(self):
        original=self.out.read_text();self.receipt.unlink()
        for old,new in [('converged after','not converged after'),('total -1.1','total -1.2'),('Basis name '+str(self.basis),'Basis name other'),('functions: 2','functions: 4'),('A job well done','A job well done\nA job well done')]:
            self.out.write_text(original.replace(old,new))
            with self.subTest(old=old),self.assertRaises(ValueError):self.complete()
        self.out.write_text(original)
    def test_spin_embedding_and_post_scf_are_explicitly_unsupported(self):
        s=contract.current_input(self.snapshot)
        for changes in (dict(multiplicity=3),dict(unrestricted_option=True),dict(method='mp2'),dict(input_files={'xyz':q.sha(self.ax),'point-charges':'fixture'})):
            with self.subTest(changes=changes),self.assertRaises(ValueError):q.validate_outputs(self.ax,self.out,self.wave,s|changes)
    def test_nonregular_dependency_and_archive_rejected(self):
        (self.data/'link').symlink_to(self.basis)
        with self.assertRaisesRegex(ValueError,'Symlinked'):contract.current_input(self.snapshot)
        (self.data/'link').unlink();self.wave.rename(self.root/'wave');self.wave.symlink_to(self.root/'wave')
        with self.assertRaisesRegex(ValueError,'nonregular'):self.inspect()
    def test_repeated_staging_keeps_same_counter_and_separate_evidence(self):
        cif=self.root/'current.cif';cif.write_text('current generated CIF')
        c=self.inspect();a=q.molecular.stage(c,self.root,'test',self.snapshot,cif,2,q.inspect_archive)
        b=q.molecular.stage(c,self.root,'test',self.snapshot,cif,2,q.inspect_archive)
        self.assertNotEqual(a['wavefunction'],b['wavefunction'])
        self.assertEqual(q.molecular.next_cycle(self.root,'test','OCC'),2)
        self.assertTrue(Path(a['wavefunction']).is_file())
    def test_fresh_initial_and_next_cycle_both_write_validated_receipts(self):
        self.exe.write_text('#!'+sys.executable+'\nimport os,pathlib,shutil,sys\n'
            f'shutil.copy2({str(self.wave)!r},"test.owf.fchk")\n'
            f'print(pathlib.Path({str(self.out)!r}).read_text())\n'
            'raise SystemExit(int(os.environ.get("MOCK_EXIT","0")))\n')
        for runner in RUNNERS:
            for exit_code in (0,7):
                with self.subTest(runner=runner.name,exit_code=exit_code),tempfile.TemporaryDirectory() as temp:
                    dest=Path(temp);(dest/'test.xyz').write_bytes(self.xyz.read_bytes())
                    text=runner.read_text();start=text.index('\t\t\tI=$"1"\n\t\t\t_lamagoet_prepare_occ_data_path')
                    end=text.index('\n\t\t\tCHECK_ENERGY',start)+len('\n\t\t\tCHECK_ENERGY')
                    script='source "$LAMAGOET_DIR/lamagoet_shell_env.sh"\nsource "$LAMAGOET_DIR/lamagoet_qc_archive.sh"\n'+'''
_lamagoet_qc_python(){ printf '%s\n' "$TEST_PYTHON"; }
_lamagoet_prepare_occ_data_path(){ :; }
SCF_TO_TONTO(){ J=$((J+1)); }
CHECK_ENERGY(){ :; }
TONTO_TO_OCC(){
'''+function_body(text,'TONTO_TO_OCC')+'''
I=1; J=0; JOBNAME=test; SCFCALCPROG=OCC; SCCHARGES=false
POWDER_HAR=false; QC_ARCHIVE_DISCOVERY=false
'''+text[start:end]
                    env=os.environ|dict(LAMAGOET_DIR=str(ROOT),PYTHONPATH=str(ROOT),TEST_PYTHON=sys.executable,SCFCALC_BIN=str(self.exe),METHOD='rhf',BASISSETG=str(self.basis),CHARGE='0',MULTIPLICITY='1',OCC_DATA_PATH=str(self.data),MOCK_EXIT=str(exit_code))
                    p=subprocess.run(['bash','-c',script],cwd=dest,env=env,text=True,capture_output=True,timeout=30)
                    if exit_code:
                        self.assertEqual(p.returncode,1,p.stderr+p.stdout)
                        self.assertFalse(list(dest.glob('*.OCC.cycle.test')))
                    else:
                        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
                        for n in (1,2):
                            self.assertTrue((dest/f'{n}.OCC.cycle.test/{n}.test.out.gz').is_file())
                            receipt=json.loads((dest/f'{n}.OCC.cycle.test/{n}.test.occ-archive.json').read_text())
                            self.assertEqual(receipt['status'],'validated_completed_SCF_with_unchanged_dependencies')
    def test_both_runner_reuse_no_and_missing_display(self):
        # Run exact initial OCC branch with real discovery/staging. Only consent
        # and expensive chemistry are stubbed; mock-occ must never execute.
        for runner in RUNNERS:
            for answer in ('yes','no','no-display'):
                with self.subTest(runner=runner.name,answer=answer),tempfile.TemporaryDirectory() as temp:
                    dest=Path(temp);shutil.copytree(self.archive,dest/self.archive.name)
                    (dest/'test.xyz').write_bytes(self.xyz.read_bytes());zero=dest/'0.tonto_cycle.test';zero.mkdir()
                    (zero/'0.test.fractional.cif1').write_text('NEW CIF')
                    text=runner.read_text();start=text.index('\t\t\tI=$"1"\n\t\t\t_lamagoet_prepare_occ_data_path')
                    end=text.index('\n\t\t\tCHECK_ENERGY',start)+len('\n\t\t\tCHECK_ENERGY');block=text[start:end]
                    py=dest/'prompt-python';py.write_text('#!'+sys.executable+'\nimport os,sys\n'
                        'if sys.argv[1:3]==["-m","lamagoet_qt.qc_occ_archive"]:\n'
                        ' from lamagoet_qt import qc_gaussian_archive as m\n'
                        ' from lamagoet_qt import qc_occ_archive as q\n'
                        ' if os.environ["ANSWER"]!="no-display": m.question=lambda *args: os.environ["ANSWER"]=="yes"\n'
                        ' sys.argv=sys.argv[2:]\n raise SystemExit(q.main())\n'
                        'os.execv(sys.executable,[sys.executable]+sys.argv[1:])\n');py.chmod(0o755)
                    script='source "$LAMAGOET_DIR/lamagoet_shell_env.sh"\nsource "$LAMAGOET_DIR/lamagoet_qc_archive.sh"\n'+'''
_lamagoet_qc_python(){ printf '%s\n' "$PWD/prompt-python"; }
_lamagoet_prepare_occ_data_path(){ :; }
READ_GAUSSIAN_FCHK(){
'''+function_body(text,'READ_GAUSSIAN_FCHK')+'''
PROCESS_CIF(){
'''+function_body(text,'PROCESS_CIF')+'''
SCF_TO_TONTO(){ READ_GAUSSIAN_FCHK; PROCESS_CIF; J=$((J+1)); printf '%s %s\n' "$I" "$J" > first-fit; }
TONTO_TO_OCC(){ I=$((I+1)); printf '%s %s\n' "$I" "$J" > next-scf; }
CHECK_ENERGY(){ :; }
I=1; J=0; JOBNAME=test; SCFCALCPROG=OCC; SCCHARGES=false
POWDER_HAR=false; COMPLETESTRUCT=true; EXPLICITMOL=false
LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.test
'''+block
                    env=os.environ|dict(LAMAGOET_DIR=str(ROOT),PYTHONPATH=str(ROOT),SCFCALC_BIN=str(self.exe),METHOD='rhf',BASISSETG=str(self.basis),CHARGE='0',MULTIPLICITY='1',OCC_DATA_PATH=str(self.data),ANSWER=answer,DISPLAY='',WAYLAND_DISPLAY='')
                    p=subprocess.run(['bash','-c',script],cwd=dest,env=env,text=True,capture_output=True,timeout=30)
                    if answer=='yes':
                        self.assertEqual(p.returncode,0,p.stderr+p.stdout)
                        self.assertEqual((dest/'first-fit').read_text().strip(),'1 2')
                        self.assertEqual((dest/'next-scf').read_text().strip(),'2 2')
                        receipts=list((dest/'.lamagoet_qc_reuse').glob('*/qc-reuse.json'));self.assertEqual(len(receipts),1)
                        receipt=json.loads(receipts[0].read_text());stdin=(dest/'stdin').read_text()
                        self.assertIn('read_occ_fchk_file '+receipt['wavefunction'],stdin)
                        self.assertNotIn('read_g09_fchk_file',stdin)
                        self.assertIn('0.tonto_cycle.test/0.test.fractional.cif1',stdin)
                        self.assertNotIn('Running OCC',p.stdout)
                    else:
                        self.assertEqual(p.returncode,2,p.stderr+p.stdout)
                        self.assertFalse((dest/'first-fit').exists());self.assertFalse((dest/'.lamagoet_qc_reuse').exists())

if __name__=='__main__':unittest.main()
