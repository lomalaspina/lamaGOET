"""Mixed native GC selection, runner dispatch, and GUI persistence (no QM jobs)."""
from pathlib import Path
import json,os,re,subprocess,sys,tempfile,unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt.gc_groups import groups_from_options,keywords
from lamagoet_qt.job_options import load_job_options,save_job_options

EXTRA=json.dumps([dict(atoms='O2 H2',third=False,fourth=True),dict(atoms='Cl1',third=True,fourth=True)])
def definition(text,name):
    return re.search(rf'(?ms)^{name}\(\)\s*\{{.*?^\}}',text).group()

class Groups(unittest.TestCase):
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
