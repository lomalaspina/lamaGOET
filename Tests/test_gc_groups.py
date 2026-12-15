"""Mixed native GC selection, runner dispatch, and GUI persistence (no QM jobs)."""
from pathlib import Path
import json,os,re,subprocess,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt.gc_groups import groups_from_options,keywords,validate_targets
from lamagoet_qt.job_options import load_job_options,save_job_options

EXTRA=json.dumps([dict(atoms='O2 H2',third=False,fourth=True),dict(atoms='Cl1',third=True,fourth=True)])
CIF = """data_test
_cell_length_a 10
_cell_length_b 10
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 90
_cell_angle_gamma 90
_space_group_IT_number 2
loop_
_space_group_symop_operation_xyz
'x,y,z'
'-x,-y,-z'
loop_
_atom_site_label
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
Fe 0 0 0
S 0.1 0.2 0.3
S1 0.9 0.8 0.7
O1 0.6 0.7 0.8
"""

def mixed(s='S', fe='Fe'):
    return json.dumps([dict(atoms=s,third=True,fourth=False),
                       dict(atoms=fe,third=False,fourth=True)])

def definition(text,name):
    return re.search(rf'(?ms)^{name}\(\)\s*\{{.*?^\}}',text).group()

class Groups(unittest.TestCase):
    def test_source_labels(self):
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'input.cif'
            src.write_text(CIF)
            check=lambda labels: validate_targets(groups_from_options(labels,True,False,''),cif=src)
            check('S Fe O1')
            with self.assertRaisesRegex(ValueError,'S1, Fe1.*Fe, S, O1'):
                check('S1 Fe1')
            with self.assertRaisesRegex(ValueError,'fe'):
                check('fe')
            # Two truly independent sites, both with the same label.
            src.write_text(CIF.replace('S1 0.9','S 0.5'))
            with self.assertRaisesRegex(ValueError,'ambiguous'):
                check('S')
            src.write_text(CIF.replace("loop_\n_space_group_symop_operation_xyz\n'x,y,z'\n'-x,-y,-z'\n",""))
            check('Fe O1')
            with self.assertRaisesRegex(ValueError,'Fe1'):
                check('Fe1')

    def test_gui_checks_selected_file_not_old_display(self):
        from PySide6.QtWidgets import QApplication, QMessageBox
        from unittest.mock import patch
        from lamagoet_qt.main_window import MainWindow
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'job_options.txt'
            src=path.with_name('input.cif')
            src.write_text(CIF)
            w=MainWindow(path)
            try:
                w.cif_path.setText(src.name)
                w.refine_anharmonic.setChecked(True)
                w.gc_groups.load(mixed('S1','Fe1'))
                with patch.object(QMessageBox,'critical') as msg:
                    self.assertIsNone(w.save_options())
                    self.assertIn('S1, Fe1',msg.call_args.args[-1])
                    self.assertFalse(path.exists())
                w.gc_groups.load(mixed())
                self.assertEqual(json.loads(w._current_values()['ANHARMONIC_GROUPS_JSON']),json.loads(mixed()))
                w.gc_groups.load('')
                w.anharmonic_atoms.setText('S1')
                w.third_order.setChecked(True)
                with self.assertRaisesRegex(ValueError,'S1'):
                    w._current_values()
                w.refine_anharmonic.setChecked(False)
                self.assertEqual(w._current_values()['REFANHARM'],'false')
            finally:
                w.close()

    def test_native_keywords(self):
        text=keywords(groups_from_options('O1 H1',True,False,EXTRA))
        self.assertEqual(text.count('for_atoms='),3)
        self.assertIn('refine_4th_order_only_for_atoms= { O2 H2 }',text)
        self.assertIn('refine_3rd_and_4th_order_for_atoms= { Cl1 }',text)
        self.assertNotIn('refine_4th_order_only=',text)

    def test_invalid(self):
        for extra in ('{}','[{"atoms":"O1","third":true,"fourth":false}]',
          '[{"atoms":"O2","third":"false","fourth":true}]',
          '[{"atoms":"O2 } stop","third":false,"fourth":true}]',
          '[{"atoms":"O2","third":false,"fourth":false}]'):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                groups_from_options('O1',True,False,extra)

    def test_merge_same_orders_once(self):
        rows=groups_from_options('C1',True,False,json.dumps([dict(atoms='C2',third=True,fourth=False)]))
        self.assertEqual(keywords(rows).count('refine_3rd_order_for_atoms='),1)
        self.assertIn('{ C1 C2 }',keywords(rows))

    def test_runners_actual_blocks(self):
        for runner in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            text=(ROOT/runner).read_text()
            for block in ('TONTO_IAM_BLOCK','CRYSTAL_BLOCK'):
                with self.subTest(runner=runner,block=block),tempfile.TemporaryDirectory() as td:
                    opts=Path(td)/'opts';save_job_options(opts,dict(REFANHARM='true',ANHARMATOMS='O1 H1',
                     THIRDORD='true',FOURTHORD='false',ANHARMONIC_GROUPS_JSON=EXTRA,PLOT_TONTO='false',
                     SCFCALCPROG='Crystal14',JOBNAME='synthetic'))
                    body=definition(text,block)
                    # Other input writers are outside this fixture's scope; retain
                    # the actual complete block and actual GC helper implementation.
                    stubs='\n'.join(n+'(){ :; }' for n in sorted(set(re.findall(r'^\s*([A-Z][A-Z0-9_]+)(?:\s|$)',body,re.M))
                       -{block,'WRITE_GC_GROUP_OPTIONS'}))
                    script='set -e\nsource ./opts\n_lamagoet_env_dir='+str(ROOT)+'\n'+stubs+'\n'+definition(text,'WRITE_GC_GROUP_OPTIONS')+'\n'+body+'\n'+block
                    p=subprocess.run(['bash','-c',script],cwd=td,text=True,capture_output=True,timeout=20)
                    self.assertEqual(p.returncode,0,p.stderr)
                    actual=(Path(td)/'stdin').read_text()
                    self.assertIn(keywords(groups_from_options('O1 H1',True,False,EXTRA)),actual)
                    self.assertNotIn('refine_4th_order_only=',actual)

    def test_runners_reject_bad_selections_before_work(self):
        for runner in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            for extra in ('', mixed('S1','Fe1')):
                with self.subTest(runner=runner, extra=extra), tempfile.TemporaryDirectory() as td:
                    job = Path(td)
                    (job/'start.cif').write_text(CIF)
                    (job/'synthetic.lst').write_text('preserve')
                    save_job_options(job/'job_options.txt',dict(
                        CIF='start.cif',JOBNAME='synthetic',TONTO='/bin/false',
                        SCFCALCPROG='Crystal14',SCFCALC_BIN='/bin/false',
                        ANHARMATOMS='' if extra else 'S1',THIRDORD='true',
                        REFANHARM='true',ANHARMONIC_GROUPS_JSON=extra))
                    options = job/'job_options.txt'
                    original = options.read_bytes() + b'# preserve this comment\nEXIT="OK"\n'
                    options.write_bytes(original)
                    p = subprocess.run(['bash',ROOT/runner],cwd=job,timeout=20,
                                       capture_output=True,text=True)
                    self.assertEqual(p.returncode,2,p.stderr)
                    self.assertIn('input CIF: S1, Fe1' if extra else 'input CIF: S1.',p.stderr)
                    self.assertEqual(options.read_bytes(),original)
                    self.assertEqual((job/'synthetic.lst').read_text(),'preserve')
                    self.assertFalse((job/'stdin').exists())
                    self.assertFalse(list(job.glob('*.tonto_cycle.*')))

    def test_gui_persistence_and_reject_overlap(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.main_window import MainWindow
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'job_options.txt';w=MainWindow(path)
            w.refine_anharmonic.setChecked(True);w.anharmonic_atoms.setText('O1 H1');w.third_order.setChecked(True)
            w.gc_groups.load(EXTRA)
            self.assertTrue(w.gc_groups.isEnabled())
            values=w._current_values();save_job_options(path,values)
            self.assertEqual(json.loads(load_job_options(path)['ANHARMONIC_GROUPS_JSON']),json.loads(EXTRA))
            other=MainWindow(path)
            self.assertEqual(other.gc_groups.dump(),w.gc_groups.dump())
            w.gc_groups.add_group('o1',False,True)
            with self.assertRaisesRegex(ValueError,'disjoint'):w._current_values()
            other.close();w.close()

if __name__=='__main__':unittest.main()
