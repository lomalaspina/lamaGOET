"""Synthetic archive validation; no Gaussian executable or proprietary data."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from lamagoet_qt import qc_gaussian_archive as adapter
from test_runner_regressions import RUNNERS, function_body

ROOT=Path(__file__).resolve().parents[1]


def scalar(name, value, kind='I'):
    return f'{name:40s}   {kind}     {value}\n'


def array(name, values, kind='I'):
    return f'{name:40s}   {kind}   N= {len(values)}\n'+' '.join(map(str,values))+'\n'


def fixture(unrestricted=False):
    text = 'test\n'+f'{"SP":10s}{("UHF" if unrestricted else "RHF"):30s}{"STO-3G":30s}\n'
    route = '# '+('uhf' if unrestricted else 'rhf')+'/sto-3g nosymm output=wfn fchk'
    count = (len(route)+11)//12
    text += f'{"Route":40s}   C   N= {count}\n'+route.ljust(count*12)+'\n'
    data = {'Number of atoms':2, 'Charge':0, 'Multiplicity':3 if unrestricted else 1,
            'Number of electrons':2, 'Number of alpha electrons':2 if unrestricted else 1,
            'Number of beta electrons':0 if unrestricted else 1, 'Number of basis functions':2,
            'Number of independent functions':2, 'Number of contracted shells':2,
            'Number of primitive shells':2}
    for name,value in data.items(): text += scalar(name,value)
    text += scalar('SCF Energy',-1.1,'R')+scalar('Total Energy',-1.1,'R')
    text += array('Atomic numbers',[1,1])+array('Current cartesian coordinates',[0,0,0,0,0,1/adapter.BOHR_ANGSTROM],'R')
    for name,values in [('Shell types',[0,0]),('Shell to atom map',[1,2]),('Number of primitives per shell',[1,1])]:
        text += array(name,values)
    for name,values in [('Primitive exponents',[1,1]),('Contraction coefficients',[1,1]),
                        ('Alpha MO coefficients',[1,0,0,1]),('Alpha Orbital Energies',[-1,.1]),
                        ('Total SCF Density',[1,0,1])]: text += array(name,values,'R')
    if unrestricted:
        text += array('Beta MO coefficients',[1,0,0,1],'R')+array('Beta Orbital Energies',[-1,.1],'R')+array('Spin SCF Density',[1,0,1],'R')
    return text


class GaussianArchive(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name); self.archive = self.root/'1.Gaussian.cycle.test'; self.archive.mkdir()
        self.input = self.root/'test.com'
        self.deck = '%chk=./test.chk\n# rhf/sto-3g nosymm output=wfn fchk\n\ntest\n\n0 1\nH1 0 0 0\nH2 0 0 1\n\ntest.wfn\n\n'
        self.input.write_text(self.deck); (self.archive/'1.test.com').write_text(self.deck)
        self.wave = self.archive/'1.test.fchk'; self.wave.write_text(fixture())
        self.output = self.archive/'1.test.log'
        self.output.write_text('SCF Done: E(RHF) = -1.100000000 A.U.\nNormal termination of Gaussian 16\n')

    def inspect(self): return adapter.inspect_archive(self.archive,'test',self.input)

    def change_deck(self,old,new):
        altered=self.deck.replace(old,new)
        self.input.write_text(altered); (self.archive/'1.test.com').write_text(altered)

    def test_valid_and_read_only(self):
        before = {p:adapter.sha(p) for p in self.archive.iterdir()}
        result=self.inspect();self.assertEqual(result['atoms'],2);self.assertEqual(result['basis_functions'],2)
        self.assertEqual(before,{p:adapter.sha(p) for p in before})

    def test_exact_input_required_even_title(self):
        self.input.write_text(self.deck.replace('\ntest\n','\nnewtitle\n'))
        with self.assertRaisesRegex(ValueError,'byte-identical'): self.inspect()

    def test_output_failure_and_multiple_jobs(self):
        original=self.output.read_text()
        for bad in ('Error termination','Convergence failure','NaN',original):
            with self.subTest(bad=bad):
                self.output.write_text(original+'\n'+bad)
                with self.assertRaises(ValueError): self.inspect()

    def test_external_and_non_single_point_routes(self):
        for keyword in ('opt','freq','units=bohr','guess=read','geom=allcheck','density=mp2','external=command'):
            with self.subTest(keyword=keyword):
                self.change_deck('nosymm', 'nosymm '+keyword)
                with self.assertRaises(ValueError): self.inspect()
        self.change_deck('test.wfn','@otherbasis\ntest.wfn')
        with self.assertRaises(ValueError): self.inspect()

    def test_missing_nosymm_refused(self):
        self.change_deck('nosymm','')
        with self.assertRaisesRegex(ValueError,'nosymm'): self.inspect()

    def test_wrong_energy_geometry_spin_or_order(self):
        original=fixture()
        edits=[(scalar('SCF Energy',-1.1,'R'),scalar('SCF Energy',-1.2,'R')),
               (scalar('Charge',0),scalar('Charge',1)),
               (array('Atomic numbers',[1,1]),array('Atomic numbers',[1,2])),
               (array('Current cartesian coordinates',[0,0,0,0,0,1/adapter.BOHR_ANGSTROM],'R'),array('Current cartesian coordinates',[0,0,0,0,0,2],'R')),
               (scalar('Number of alpha electrons',1),scalar('Number of alpha electrons',2))]
        for old,new in edits:
            with self.subTest(old=old):
                self.wave.write_text(original.replace(old,new))
                with self.assertRaises(ValueError): self.inspect()

    def test_missing_truncated_duplicate_nonfinite_arrays(self):
        original=fixture()
        for bad in (original[:original.index('Total SCF Density')],
                    original.rsplit('\n',2)[0]+'\n',
                    original+array('Total SCF Density',[1,0,1],'R'),
                    original.replace('1 0 1\n','nan 0 1\n')):
            with self.subTest(bad=bad[-100:]):
                self.wave.write_text(bad)
                with self.assertRaises(ValueError): self.inspect()

    def test_unrestricted_requires_both_spin_channels(self):
        self.deck=self.deck.replace('rhf','uhf')
        self.change_deck('\n0 1\n','\n0 3\n'); self.wave.write_text(fixture(True))
        self.assertEqual(self.inspect()['multiplicity'],3)
        text=fixture(True); self.wave.write_text(text[:text.index('Beta MO coefficients')])
        with self.assertRaisesRegex(ValueError,'arrays'): self.inspect()

    def test_symlinks_and_incomplete_receipt_refused(self):
        other=self.root/'real.fchk'; self.wave.rename(other); self.wave.symlink_to(other)
        with self.assertRaisesRegex(ValueError,'nonregular'): self.inspect()
        self.wave.unlink(); other.rename(self.wave)
        (self.archive/'REUSE_TRANSACTION_PENDING').touch()
        with self.assertRaisesRegex(ValueError,'Incomplete'): self.inspect()

    def test_invalid_shell_map(self):
        self.wave.write_text(fixture().replace(array('Shell to atom map',[1,2]),array('Shell to atom map',[1,3])))
        with self.assertRaisesRegex(ValueError,'atom-shell'): self.inspect()

    def test_hydrogen_letter_suffix_and_settings_binding(self):
        self.change_deck('H2 0 0 1','H2A 0 0 1')
        self.assertEqual(self.inspect()['atoms'],2)
        self.wave.write_text(fixture().replace('rhf/sto-3g','rhf/6-31g*'))
        with self.assertRaisesRegex(ValueError,'route'): self.inspect()

    def test_stage_preserves_sources_and_reserves_only_evidence(self):
        cif=self.root/'new.cif';cif.write_text('generated current CIF')
        candidate=self.inspect();before={p:adapter.sha(p) for p in self.archive.iterdir()}
        record=adapter.stage(candidate,self.root,'test',self.input,cif,2)
        self.assertEqual(record['first_tonto_cycle'],2)
        self.assertTrue(Path(record['fchk']).is_file())
        self.assertFalse((self.root/'2.Gaussian.cycle.test').exists())
        self.assertEqual(before,{p:adapter.sha(p) for p in before})
        prior={p:adapter.sha(p) for p in Path(record['evidence_directory']).rglob('*') if p.is_file()}
        retry=adapter.stage(candidate,self.root,'test',self.input,cif,2)
        self.assertNotEqual(retry['evidence_directory'],record['evidence_directory'])
        self.assertEqual(prior,{p:adapter.sha(p) for p in prior})
        self.assertEqual(adapter.next_cycle(self.root,'test','Gaussian'),2)
        (self.root/'2.tonto_cycle.test').mkdir()
        with self.assertRaisesRegex(ValueError,'new cycle'):
            adapter.stage(candidate,self.root,'test',self.input,cif,2)

    def test_stage_revalidates_after_question(self):
        cif=self.root/'new.cif';cif.write_text('generated current CIF')
        candidate=self.inspect();candidate['cif_sha256']=adapter.sha(cif)
        cif.write_text('changed CIF')
        with self.assertRaisesRegex(ValueError,'CIF changed'):
            adapter.stage(candidate,self.root,'test',self.input,cif,2)
        self.assertFalse((self.root/'.lamagoet_qc_reuse').exists())
        candidate.pop('cif_sha256');self.output.write_text(self.output.read_text()+'new comment\n')
        with self.assertRaisesRegex(ValueError,'awaiting'):
            adapter.stage(candidate,self.root,'test',self.input,cif,2)

    def test_no_display_is_not_consent(self):
        with patch.dict(os.environ,{'DISPLAY':'','WAYLAND_DISPLAY':''}):
            self.assertFalse(adapter.question(self.inspect(),2))

    def test_both_runner_first_fit_and_following_cycle(self):
        # Execute the actual initial branch and input emitters; mock only
        # explicit GUI answer and chemistry executables. No new SCF is allowed.
        program=getattr(self,'program','Gaussian')
        lower=program.lower();ext='com' if program=='Gaussian' else 'inp'
        wave='fchk' if program=='Gaussian' else 'molden.input'
        reader='READ_GAUSSIAN_FCHK' if program=='Gaussian' else 'READ_ORCA_FCHK'
        keyword='read_g09_fchk_file' if program=='Gaussian' else 'read_molden_file'
        next_writer='TONTO_TO_'+program.upper()
        original_wave=(self.archive/f'1.test.{wave}').read_bytes()
        for runner in RUNNERS:
            for consent in ('yes','no','no-display'):
                with self.subTest(runner=runner.name,consent=consent),tempfile.TemporaryDirectory() as directory:
                    root=Path(directory);text=runner.read_text()
                    begin=text.index('\t\t\tI=$"1"\n\t\t\tif _lamagoet_try_completed_'+lower+';')
                    end=text.index('\n\t\t\tCHECK_ENERGY',begin)+len('\n\t\t\tCHECK_ENERGY')
                    block=text[begin:end]
                    zero=root/'0.tonto_cycle.test';zero.mkdir()
                    (zero/'0.test.fractional.cif1').write_text('NEW generated CIF')
                    archive=root/f'1.{program}.cycle.test';archive.mkdir()
                    for p in self.archive.iterdir(): (archive/p.name).write_bytes(p.read_bytes())
                    (root/f'test.{ext}').write_text(self.input.read_text())
                    py=root/'prompt-python'
                    py.write_text('#!'+sys.executable+'\nimport os,sys\n'
                        f'if sys.argv[1:3]==["-m","lamagoet_qt.qc_{lower}_archive"]:\n'
                        ' from lamagoet_qt import qc_gaussian_archive as q\n'
                        ' if os.environ["QC_TEST_ANSWER"]!="no-display":\n'
                        '  def answer(*args):\n'
                        '   open("prompt-reached","w").write("yes/no")\n'
                        '   return os.environ["QC_TEST_ANSWER"]=="yes"\n'
                        '  q.question=answer\n'
                        ' sys.argv=sys.argv[2:]\n'+
                        (' raise SystemExit(q.main())\n' if program=='Gaussian' else
                         ' from lamagoet_qt.qc_orca_archive import inspect_archive\n raise SystemExit(q.main("Orca",inspect_archive))\n')+
                        'os.execv(sys.executable,[sys.executable]+sys.argv[1:])\n')
                    py.chmod(0o755)
                    definitions=reader+'(){\n'+function_body(text,reader)
                    definitions+='PROCESS_CIF(){\n'+function_body(text,'PROCESS_CIF')
                    script='set -e\nsource "$LAMAGOET_DIR/lamagoet_qc_archive.sh"\n'+definitions+'''
_lamagoet_qc_python(){ printf '%s\\n' "$PWD/prompt-python"; }
SCF_TO_TONTO(){
 READ_GAUSSIAN_FCHK
 PROCESS_CIF
 J=$((J+1))
 printf '%s %s\\n' "$I" "$J" > first-fit-counters
 unset LAMAGOET_FIRST_FIT_FCHK LAMAGOET_FIRST_FIT_MOLDEN LAMAGOET_FIRST_FIT_CIF
}
TONTO_TO_GAUSSIAN(){
 I=$((I+1))
 printf '%s %s\\n' "$I" "$J" > next-scf-counters
 READ_GAUSSIAN_FCHK
}
CHECK_ENERGY(){ :; }
JOBNAME=test; SCFCALCPROG=Gaussian; J=0; I=1
LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.test
POWDER_HAR=false; COMPLETESTRUCT=true; EXPLICITMOL=false
XHALONG=false; SCCHARGES=false; USENOSPHERA2=false
SCFCALC_BIN=false
'''+block
                    if program=='Orca':
                        script=script.replace('READ_GAUSSIAN_FCHK','READ_ORCA_FCHK').replace('TONTO_TO_GAUSSIAN','TONTO_TO_ORCA').replace('SCFCALCPROG=Gaussian','SCFCALCPROG=Orca')
                    env=os.environ|{'LAMAGOET_DIR':str(ROOT),'PYTHONPATH':str(ROOT),'QC_TEST_ANSWER':consent,'DISPLAY':'','WAYLAND_DISPLAY':''}
                    result=subprocess.run(['bash','-c',script],cwd=root,env=env,text=True,capture_output=True,timeout=30)
                    if consent=='yes':
                        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                        self.assertTrue((root/'prompt-reached').exists())
                        self.assertEqual((root/'first-fit-counters').read_text().strip(),'1 2')
                        self.assertEqual((root/'next-scf-counters').read_text().strip(),'2 2')
                        stdin=(root/'stdin').read_text()
                        records=list((root/'.lamagoet_qc_reuse').glob('*/qc-reuse.json'))
                        self.assertEqual(len(records),1)
                        receipt=json.loads(records[0].read_text())
                        self.assertIn(f'{keyword} '+receipt['wavefunction'],stdin)
                        self.assertIn('file_name= 0.tonto_cycle.test/0.test.fractional.cif1',stdin)
                        self.assertIn(f'{keyword} 2.{program}.cycle.test/2.test.{wave}',stdin)
                        self.assertFalse((root/f'2.{program}.cycle.test').exists())
                    else:
                        self.assertEqual(result.returncode,2,result.stdout+result.stderr)
                        self.assertFalse((root/'first-fit-counters').exists())
                        self.assertFalse((root/'.lamagoet_qc_reuse').exists())
                    self.assertEqual((archive/f'1.test.{wave}').read_bytes(),original_wave)


if __name__=='__main__': unittest.main()
