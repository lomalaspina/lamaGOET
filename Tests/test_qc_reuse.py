"""Completed QC reuse validates identity before any copy or external launch."""
from pathlib import Path
import gzip,json,tempfile,unittest
from unittest.mock import patch
from lamagoet_qt.qc_reuse import validate_options,inspect_bundle,stage,digest,discover_near_cif
from lamagoet_qt.job_options import save_job_options,load_job_options

class ReuseTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name);self.source=self.base/'source';self.dest=self.base/'new'
        self.source.mkdir();self.dest.mkdir();self.name='old'
        save_job_options(self.source/'job_options.txt',{'JOBNAME':'old','SCFCALCPROG':'Crystal14'})
        self.archive=self.source/'1.Crystal14.cycle.old';self.archive.mkdir()
        zero=self.source/'0.tonto_cycle.old';zero.mkdir();self.cif=zero/'0.old.fractional.cif1'
        self.cif.write_text('data_test\n_cell_length_a 5\n_cell_length_b 5\n_cell_length_c 5\n_cell_angle_alpha 90\n_cell_angle_beta 90\n_cell_angle_gamma 90\n_space_group_IT_number 1\nloop_\n_atom_site_label\n_atom_site_fract_x\n_atom_site_fract_y\n_atom_site_fract_z\nH1 0 0 0\n')
        self.input=self.dest/'new.d12';self.input.write_text('new\nCRYSTAL\n0 0 0\n1\n5 5 5 90 90 90\n1\n1 0 0 0\nBASISSET\nPOB\nEND\nSHRINK\n2 2\nEND\n')
        (self.archive/'1.old.d12').write_text(self.input.read_text().replace('new\n','old\n',1))
        (self.archive/'1.old.out').write_text('SCF ENDED - CONVERGENCE ON ENERGY\nTOTAL ENERGY(DFT)(AU)( 10) -3.2E+00 DE-1.0E-08\nEEEEEEEEEE TERMINATION\n')
        for ext in ('f9','f98'):(self.archive/('1.old.'+ext)).write_bytes(b'density data')
        self.gred=b'GRED fixture'
        with gzip.open(self.archive/'1.old.GRED.gz','wb') as f:f.write(self.gred)
        self.order={'ordered_input_sha256':digest(self.archive/'1.old.d12'),'source_cif_sha256':digest(self.cif),
                    'output_order':[{'label':'H1','atomic_number':1}]}
        self.orderfile=self.archive/'1.old.atom-order.json';self.orderfile.write_text(json.dumps(self.order))
        self.options={'QC_REUSE_DIRECTORY':str(self.source),'SCFCALCPROG':'Crystal14'}
    def test_exact_stage_no_overwrite(self):
        before={p: digest(p) for p in self.source.rglob('*') if p.is_file()}
        r=stage(self.options,self.input,self.cif,self.dest,'new')
        self.assertIn('no_SCF',r['status']);self.assertEqual((self.dest/'GenerateXML_dat.GRED').read_bytes(),self.gred)
        self.assertEqual(before,{p:digest(p) for p in before})
        self.assertFalse(json.loads((self.dest/'new.d12.atom-order.json').read_text())['restart_certified'])
        with self.assertRaisesRegex(ValueError,'overwrite'):stage(self.options,self.input,self.cif,self.dest,'new')
    def test_reject_geometry_basis_label_hash_convergence_and_density(self):
        original=self.input.read_text()
        for changed in [original.replace('1 0 0 0\nBASIS','1 .1 0 0\nBASIS'),original.replace('POB','OTHER')]:
            self.input.write_text(changed)
            with self.assertRaisesRegex(ValueError,'differs'):inspect_bundle(self.options,self.input,self.cif,self.dest)
        self.input.write_text(original)
        self.order['output_order'][0]['label']='H2';self.orderfile.write_text(json.dumps(self.order))
        with self.assertRaisesRegex(ValueError,'labels'):inspect_bundle(self.options,self.input,self.cif,self.dest)
        self.order['output_order'][0]['label']='H1';self.orderfile.write_text(json.dumps(self.order))
        loose=self.source/'GenerateXML_dat.GRED';loose.write_bytes(b'wrong cycle')
        with self.assertRaisesRegex(ValueError,'Loose GRED'):inspect_bundle(self.options,self.input,self.cif,self.dest)
        loose.write_bytes(self.gred)
        (self.archive/'1.old.out').write_text('SCF FAILED')
        with self.assertRaisesRegex(ValueError,'convergence'):inspect_bundle(self.options,self.input,self.cif,self.dest)
        self.order['ordered_input_sha256']='wrong';self.orderfile.write_text(json.dumps(self.order))
        with self.assertRaisesRegex(ValueError,'hashes'):inspect_bundle(self.options,self.input,self.cif,self.dest)
        self.assertFalse((self.dest/'qc-reuse.json').exists())
    def test_options_are_explicit_and_roundtrip(self):
        self.assertIsNone(validate_options({}))
        with self.assertRaisesRegex(ValueError,'different'):validate_options(self.options,self.source)
        for values in ({'SCFCALCPROG':'Gaussian'},{'SCFCALCPROG':'CP2K'},{'SCCHARGES':'true'},
                       {'CRYSTAL_DENSITY_INTERFACE':'xml'},{'CURVED_MODEL':'surface'}):
            with self.assertRaises(ValueError):validate_options({**self.options,**values},self.dest)
        p=self.dest/'job_options.txt';save_job_options(p,self.options)
        self.assertEqual(load_job_options(p)['QC_REUSE_DIRECTORY'],str(self.source))
    def test_both_runners_skip_only_first_call_before_qc(self):
        root=Path(__file__).resolve().parents[1]
        for name in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            text=(root/name).read_text();function=text.split('TONTO_TO_CRYSTAL(){',1)[1].split('GET_FREQ(){',1)[0]
            branch=function.index('"$I" == "1" && -n "${QC_REUSE_DIRECTORY:-}"')
            self.assertLess(branch,function.index('_lamagoet_crystal_cycle_zero'))
            self.assertIn('return 0',function[branch:function.index('_lamagoet_crystal_cycle_zero')])
            self.assertIn('qc_reuse check-options',text)
    def test_gui_roundtrip_and_unsupported_backend(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.main_window import MainWindow
        app=QApplication.instance() or QApplication([])
        path=self.dest/'job_options.txt';save_job_options(path,self.options)
        win=MainWindow(path)
        self.assertEqual(win.qc_reuse_directory.text(),str(self.source))
        self.assertEqual(win._current_values()['QC_REUSE_DIRECTORY'],str(self.source))
        win.program.setCurrentIndex(win.program.findData('Gaussian'))
        with self.assertRaisesRegex(ValueError,'Crystal23 GRED only'):win._current_values()
        win.qc_reuse_directory.clear();self.assertEqual(win._current_values()['QC_REUSE_DIRECTORY'],'');win.close()

    def test_discovery_is_geometry_based_and_prompt_defaults_no(self):
        from PySide6.QtWidgets import QApplication,QMessageBox
        from lamagoet_qt.main_window import MainWindow
        app=QApplication.instance() or QApplication([])
        selected=self.source/'input.cif';selected.write_text(self.cif.read_text())
        self.assertEqual(discover_near_cif(selected),self.source)
        self.assertEqual(discover_near_cif(self.cif),self.source)
        win=MainWindow(self.dest/'options.txt')
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No) as ask:
            win._offer_existing_qc(selected)
            self.assertEqual(win.qc_reuse_directory.text(),'')
            self.assertEqual(ask.call_args.args[-1],QMessageBox.StandardButton.No)
        with patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            win._offer_existing_qc(selected)
            self.assertEqual(win.qc_reuse_directory.text(),str(self.source))
        for altered in [self.cif.read_text().replace('H1 0 0 0','H1 .01 0 0'),
                        self.cif.read_text().replace('_cell_length_a 5','_cell_length_a 6')]:
            selected.write_text(altered);self.assertIsNone(discover_near_cif(selected))
        win.close()

if __name__=='__main__':unittest.main()
