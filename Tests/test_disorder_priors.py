"""Manual variance sigmas and explicit native ADP restraint rows."""
from copy import deepcopy
import unittest

from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import QApplication
from lamagoet_qt.disorder_priors import apply_rows, prior_rows
from lamagoet_qt.restraint_table import parse_restraints
from lamagoet_qt.riding_tab import RidingTab


def manual(kind='SIMU', names='C1 C2', **kw):
    return dict(dict(kind=kind, labels=names.split(), value=None, sigma='.04',
                     origin='manual', issues=[], selected=True), **kw)


class Priors(unittest.TestCase):
    def setUp(self):
        self.labels = ['C1', 'C2', 'O1', 'O2']
        self.original = dict(kind='isotropy', first='O2', second=None, sigma_cartesian_bohr2=.015)
        self.recipe = dict(fit_options=dict(priors=[self.original], absolute_prior_sigmas_confirmed=True))

    def apply(self, *rows):
        return apply_rows(self.recipe, rows, self.labels)['fit_options']

    def test_metrics_and_distance(self):
        copy = deepcopy(self.recipe)
        opts = self.apply(manual('DFIX', value=1.53, sigma=.02), manual(),
                          manual('ISOR', 'C2 O1'), manual('rigid_bond_cartesian', 'C1 O2 C2 O1'))
        self.assertEqual(copy, self.recipe)
        self.assertEqual(opts['distance_restraints'][0]['sigma_A'], .02)
        old, sim, i1, i2, rb1, rb2 = opts['priors']
        self.assertEqual(old, self.original)
        self.assertIsNone(i1['second'])
        self.assertEqual((i2['first'], rb2['second']), ('O1', 'O1'))
        for prior in (sim, i1, i2):
            self.assertAlmostEqual(prior['sigma_component_bohr2']*.5291772108**2, .04)
        for prior in (rb1, rb2):
            self.assertAlmostEqual(prior['sigma_cartesian_bohr2']*.5291772108**2, .04)

    def test_no_inferred_units_or_contacts(self):
        for row in (manual(value=.2), manual('DELU'), manual('SIMU', 'C1 C1'),
                    manual('ISOR','Q3'), manual('SIMU','O1'), manual('ISOR',''),
                    manual('ISOR','O2 O2'), manual(origin='embedded RES'),
                    *(manual(sigma=v) for v in ('nan', -1, 0, 'inf', '1e308', ''))):
            with self.subTest(row=row), self.assertRaises(ValueError):
                self.apply(row)
        with self.assertRaises(ValueError):
            self.apply(manual(), manual(names='C2 C1'))
        self.recipe['fit_options']['absolute_prior_sigmas_confirmed'] = False
        with self.assertRaises(ValueError):
            self.apply(manual())

    def test_inspection_only(self):
        for row in parse_restraints('SIMU .04 C1 C2\nISOR .2 O1\nDELU .1 C1 C2', self.labels):
            self.assertTrue(row['issues'])
            with self.assertRaises(ValueError):
                self.apply(row)

    def test_edit_prior_not_an_image_or_a_distance(self):
        self.recipe['fit_options'] = self.apply(manual(), manual('ISOR', 'O1'),
                                                manual('DFIX', value=1.4))
        pair, site = prior_rows(self.recipe)
        self.assertEqual(self.apply(pair, site), self.recipe['fit_options'])
        edited = self.apply(dict(pair, sigma='.064'))
        self.assertEqual(edited['distance_restraints'], self.recipe['fit_options']['distance_restraints'])
        self.assertAlmostEqual(edited['priors'][1]['sigma_component_bohr2']*.5291772108**2, .064)
        self.assertEqual(edited['priors'][2], site['native_prior'])
        for bad in (manual(), dict(pair, labels=['C1', 'O2']), dict(pair, kind='SADI')):
            with self.assertRaises(ValueError):
                self.apply(bad)

    def test_noncoexisting_sites(self):
        self.recipe.update(schema='tonto_explicit_general_disorder_groups_v1',
            assemblies=[dict(id='A', groups=[dict(id=str(i), sites=['O'+str(i)]) for i in (1, 2)])],
            joint_states=[dict(choices={'A':str(i)}) for i in (1, 2)])
        with self.assertRaisesRegex(ValueError, 'coexist'):
            self.apply(manual('rigid_bond_cartesian','O1 O2'))
        self.apply(manual('SIMU','O1 O2'), manual('rigid_bond_cartesian','O1 C1'))

    def test_no_accidental_distance_sigma(self):
        app = QApplication.instance() or QApplication([])
        tab = RidingTab(lambda: '')
        try:
            tab.display_restraints([manual('DFIX', value=1.5, sigma=.02)])
            table = tab.restraints
            table.cellWidget(0, 1).setCurrentText('ISOR')
            self.assertEqual(table.item(0, 0).checkState(), Qt.CheckState.Unchecked)
            self.assertEqual([table.item(0, j).text() for j in (2, 3)], ['', ''])
            self.assertIn('Å²', table.item(0, 6).text())
            self.recipe['fit_options'] = self.apply(manual())
            tab.display_restraints(list(prior_rows(self.recipe)))
            self.assertFalse(table.cellWidget(0, 1).isEnabled())
            table.item(0, 0).setCheckState(Qt.CheckState.Checked)
            table.item(0, 3).setText('.025')
            out = self.apply(*tab.restraint_rows(selected=True))
            self.assertAlmostEqual(out['priors'][1]['sigma_component_bohr2']*.5291772108**2, .025)
        finally:
            tab.close()
            tab.deleteLater()
            app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
