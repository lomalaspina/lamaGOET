"""Synthetic CIF-only disorder inventory and Qt handoff. No electronic work."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import QApplication
from lamagoet_qt import disorder_cif as model
from lamagoet_qt.disorder_groups import load_recipe
from lamagoet_qt.disorder_cif_dialog import CifGroupsDialog, DisorderCifDialog
from lamagoet_qt.disorder_prepare_dialog import DisorderPrepareDialog

HEADER = """data_test
_cell_length_a 9
_cell_length_b 10
_cell_length_c 11
_cell_angle_alpha 90
_cell_angle_beta 94
_cell_angle_gamma 90
_diffrn_radiation_wavelength .71073(1)
loop_
_space_group_symop_operation_xyz
'x,y,z'
loop_
_atom_site_label
_atom_site_type_symbol
_atom_site_fract_x
_atom_site_fract_y
_atom_site_fract_z
_atom_site_occupancy
_atom_site_disorder_assembly
_atom_site_disorder_group
"""
COMMON = """N1 N 1.23456789012345 0 .22 1 . .
H1 H 1.14 0 .23 1 . .
H2 H 1.3 0 .29 1 . .
"""
SPLIT = HEADER + COMMON + """H3 H 1.2 .08 .18 .4 A 1
H4 H 1.2 -.08 .18 .6 A 2
"""
MIRROR = HEADER.replace("'x,y,z'", "'x,-y,z'\n'x,y,z'")+COMMON+"H3 H 1.2 .08 .18 .5 . .\n"


DISPERSION = """loop_
_atom_type_symbol
_atom_type_scat_dispersion_real
_atom_type_scat_dispersion_imag
N .014 .006
H 0 0
"""


class NewRecipe(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cif = self.root/'sample.cif'
        self.obs = self.root/'signed.hkl'
        self.obs.write_text('1 2 3 -2.5 1.2\n')
        self.out = self.root/'new.json'

    def begin(self, text=SPLIT):
        self.cif.write_text(text)
        return model.begin(self.cif, self.obs, 'DZP', '', False, 75)

    def test_sigma_dispersion_is_not_implicit_zero(self):
        for table in ('', DISPERSION.replace('H 0 0',''), DISPERSION.replace('.014','?'),
                      DISPERSION+'N 0 0\n'):
            self.cif.write_text(SPLIT+table)
            with self.assertRaisesRegex(ValueError,'dispersion'):
                model.begin(self.cif,self.obs,'DZP','',True,55)
        self.cif.write_text(SPLIT+DISPERSION)
        settings=model.begin(self.cif,self.obs,'DZP','',True,55)['fit_options']
        self.assertTrue(settings['correct_dispersion'])
        self.assertNotIn('observation_model',settings)

    def test_p1_group_starts_no_clipping_or_rewrapping(self):
        d = self.begin()
        self.assertEqual(d['states'], [dict(choices={'A':'1'},probability=.4),dict(choices={'A':'2'},probability=.6)])
        f = model.recipe(d, d['rows'], ['0 0 0']*5, d['states'])
        self.assertEqual(f['fullcell']['fractional_sites'][0][0], 1.23456789012345)
        self.assertEqual(f['fit_options']['wavelength_A'], .71073)
        self.assertFalse(f['fit_options']['correct_dispersion'])
        self.assertNotIn('complete_molecules_confirmed', f)

    def test_identity_first_fixed_sites_once_and_generated_labels_do_not_collide(self):
        d = self.begin(MIRROR.replace('H1 H','H3_s2 H'))
        self.assertEqual([s['label'] for s in d['sites']], ['N1', 'H3_s2', 'H2', 'H3', 'H3_s3'])
        self.assertEqual(d['sites'][-1]['operation'], 'x,-y,z')
        self.assertAlmostEqual(d['sites'][-1]['xyz'][1], -.08)
        self.assertEqual(d['states'], [])
        self.assertTrue(all(not a and not g for _,a,g in d['rows']))

    def test_no_implicit_joint_probabilities_or_signed_part(self):
        d = self.begin(SPLIT.replace('H2 H 1.3 0 .29 1 . .','H2 H 1.3 0 .29 .5 B 1\nH5 H 1.3 .01 .29 .5 B 2'))
        self.assertFalse(d['states'])
        self.assertFalse(self.begin(SPLIT.replace('A 1', 'A -1'))['states'])
        self.assertFalse(self.begin(SPLIT.replace('A 1','? ?'))['states'])

    def test_invalid_inventory(self):
        for text in (SPLIT.replace('H4 H', 'h3 H'), SPLIT.replace('.4 A', '? A'),
                     SPLIT.replace('-.08', '.08'), SPLIT.replace('H3 H','H3 D'),
                     MIRROR.replace("'x,-y,z'", "'x,y,z'"), MIRROR.replace('x,-y,z','y,x,z'),
                     SPLIT.replace('_atom_site_occupancy','_other_tag'), SPLIT+SPLIT.replace('data_test','data_two')):
            with self.subTest(cif=text), self.assertRaises((RuntimeError, ValueError)):
                self.begin(text)

    def test_reject_changed_marginals_composition_and_electron_count(self):
        for text, problem in [(SPLIT.replace('.4 A', '.45 A'), 'occupancy'),
                              (SPLIT.replace('H4 H','H4 F'), 'composition'),
                              (SPLIT.replace('N1 N','N1 C'), 'Odd electron')]:
            d = self.begin(text)
            with self.assertRaisesRegex(ValueError, problem):
                model.recipe(d, d['rows'], ['0 0 0']*5,
                             [dict(choices={'A':'1'},probability=.4), dict(choices={'A':'2'},probability=.6)])

    def test_provenance_and_exclusive_output(self):
        d = self.begin()
        def write(flag=True):
            return model.save(d, d['rows'], ['0 0 0']*5, d['states'], self.out, confirmed=flag)
        with self.assertRaisesRegex(ValueError, 'Confirm'):
            write(False)
        self.assertFalse(self.out.exists())
        self.obs.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Input changed'):
            write()
        d = self.begin()
        self.cif.write_text('changed')
        with self.assertRaisesRegex(ValueError, 'Input changed'):
            write()
        self.out.write_text('retained')
        with self.assertRaisesRegex(ValueError, 'new recipe'):
            write()
        self.assertEqual(self.out.read_text(), 'retained')

    def test_shift_requires_three_integers(self):
        for text in ('0 0', '.5 0 0', '0 0 NaN', '0 0 0 1'):
            with self.assertRaises(ValueError):
                model.shifted([.1, .2, .3], text)


class CifDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.cif = self.root/'sample.cif'
        self.obs = self.root/'signed.hkl'
        self.obs.write_text('1 2 3 -2.5 1.2\n')
        self.out = self.root/'new.json'

    def test_extinction_and_weights_require_uncorrected_data(self):
        self.cif.write_text(SPLIT)
        editor=DisorderCifDialog()
        self.addCleanup(self.dispose,editor)
        self.assertFalse(editor.wght.isEnabled() or editor.exti_start.isEnabled())
        editor.cif.setText(str(self.cif))
        editor.observations.setText(str(self.obs))
        editor.basis.setText('DZP')
        editor.exti.setChecked(True)
        editor.use_wght.setChecked(True)
        editor.wght.setText('.02 .31')
        editor.exti_start.setText('.001')
        self.assertTrue(editor.wght.isEnabled() and editor.exti_start.isEnabled())
        with patch('lamagoet_qt.disorder_cif_dialog.QMessageBox.warning') as warning:
            editor.review_selected()
            self.assertIn('uncorrected',warning.call_args.args[-1])
            editor.uncorrected.setChecked(True)
            editor.review_selected()
            self.assertIn('dispersion',warning.call_args.args[-1])
        editor.dispersion.setChecked(False)
        def save(d):
            d.confirm.setChecked(True)
            d.save_path(self.out)
        with patch.object(CifGroupsDialog,'exec',save):
            editor.review_selected()
        opt=json.loads(self.out.read_text())['fit_options']['observation_model']
        self.assertEqual(opt,dict(extinction_start=.001,refine_extinction=True,wght=[.02,.31,0.,0.,0.,1./3],
                                  uncorrected_intensities_confirmed=True))
        for bad in ('1','0 0 inf 0 0 1','0 0 0 0 0 2'):
            with self.assertRaises((ValueError,RuntimeError)):
                model.begin(self.cif,self.obs,'DZP','',False,50,wght=bad,uncorrected=True)

    def test_mirror_group_review_and_confirmation(self):
        self.cif.write_text(MIRROR + DISPERSION)
        d = CifGroupsDialog(model.begin(self.cif, self.obs, 'DZP', '', True, 55))
        self.addCleanup(self.dispose, d)
        self.assertFalse(d.save.isEnabled())
        self.assertFalse(d.sites.item(4, 0).flags() & Qt.ItemFlag.ItemIsEditable)
        for i, g in enumerate(('+','-'),3):
            d.sites.item(i, 3).setText('H')
            d.sites.item(i, 4).setText(g)
        d.sync_columns()
        for i, g in enumerate(('+','-')):
            d.add_empty_state()
            d.states.setItem(i, 0, d.item(g))
            d.states.setItem(i, 1, d.item('.5'))
        d.confirm.setChecked(True)
        d.sites.item(4, 5).setText('0 1 0')
        self.assertFalse(d.save.isEnabled())
        d.confirm.setChecked(True)
        d.save_path(self.out)
        spec = load_recipe(self.out)['spec']
        self.assertEqual(spec['fullcell']['fractional_sites'][4][1], .92)
        self.assertEqual(spec['fit_options']['max_iterations'], 55)
        self.assertEqual(self.cif.read_text(), MIRROR + DISPERSION)

    def dispose(self, window):
        window.close()
        window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_new_cif_returns_unprepared_recipe_only(self):
        self.cif.write_text(SPLIT + DISPERSION)
        p = DisorderPrepareDialog()
        self.addCleanup(self.dispose, p)
        p.confirm.setChecked(True)
        def choose(d):
            d.cif.setText(str(self.cif))
            d.observations.setText(str(self.obs))
            d.basis.setText('DZP')
            d.review_selected()
        def save(d):
            d.confirm.setChecked(True)
            d.save_path(self.out)
        with patch.object(DisorderCifDialog, 'exec', choose), patch.object(CifGroupsDialog, 'exec', save), \
                patch('subprocess.Popen',side_effect=AssertionError('No external job')):
            p.from_cif()
        self.assertEqual(p.recipe.text(), str(self.out))
        self.assertFalse(p.confirm.isChecked() or p.busy() or p.use_prepared.isEnabled())
        self.assertIsNone(p.result)


if __name__ == '__main__':
    unittest.main()
