"""Synthetic paired disorder alternatives. No SCF or measured files."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QDialog
from lamagoet_qt import disorder_cif as cif, disorder_pairs as model
from lamagoet_qt.disorder_groups import load_recipe
from lamagoet_qt.disorder_cif_dialog import CifGroupsDialog
from lamagoet_qt.disorder_pairs_dialog import LinkedPartsDialog
from test_disorder_cif import HEADER


MIRROR = HEADER.replace("'x,y,z'", "'x,y,z'\n'x,-y,z'") + """O1 O .25 0 .2 1 . .
A H .29 .08 .2 .5 X -1
B H .21 .07 .2 .5 X -2
"""
ORDINARY = MIRROR.replace('X -1', 'X 1').replace('X -2', 'X 2')
PAIRED = HEADER + """C C .3 .2 .3 1 . .
A1 H .2 .2 .3 .4 X 1
A2 H .21 .23 .3 .6 X 2
B1 H .4 .2 .3 .4 Y 3
B2 H .41 .24 .3 .6 Y 4
"""


class Linked(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.hkl = self.path/'test.hkl'
        self.hkl.write_text('1 2 3 -1 2\n')

    def draft(self, text):
        p = self.path/'test.cif'
        p.write_text(text)
        return cif.begin(p, self.hkl, 'DZP', '', False, 50)

    def test_whole_parts_and_mixed_family(self):
        sites = self.draft(PAIRED)['sites']
        pairs = model.ordinary_pairs(sites)
        rows, states = model.compile_pairs(sites, pairs)
        self.assertEqual(rows[0], ('C','',''))
        self.assertEqual([list(s['choices'].values()) for s in states], [['1','3'],['2','4']])
        self.assertEqual([s['probability'] for s in states], [.4,.6])
        _, joint = model.compile_pairs(sites, pairs, .1)
        for state, weight in zip(joint, [.3,.1,.1,.5]):
            self.assertAlmostEqual(state['probability'], weight)
        for value in (0, -.1, .4, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                model.compile_pairs(sites, pairs, value)

    def test_invalid_assignments(self):
        sites = self.draft(PAIRED)['sites']
        pairs = model.ordinary_pairs(sites)
        for row in [('X_1','3','B1','4','B2'), ('Y','3','B1','3','B2'),
                    ('Y','3','B1, C','4','B2'), ('Y','3','B1, A1','4','B2'),
                    ('Y','3','B2','4','B1'), ('Y','3','B1','4','B3')]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                model.compile_pairs(sites, [pairs[0], row])
        with self.assertRaisesRegex(ValueError, 'Missing'):
            model.compile_pairs(sites, pairs[:1])
        with self.assertRaisesRegex(ValueError, 'two half'):
            model.exclusive_pairs(sites)

    def test_no_negative_tag_shortcut_or_edited_table_bypass(self):
        d = self.draft(MIRROR)
        with self.assertRaisesRegex(ValueError, 'Ordinary'):
            model.ordinary_pairs(d['sites'])
        other = self.draft(ORDINARY)
        rows, states = model.compile_pairs(other['sites'], model.ordinary_pairs(other['sites']))
        with self.assertRaisesRegex(ValueError, 'mutually exclusive'):
            cif.recipe(d, rows, ['0 0 0']*5, states)
        self.assertEqual(len(cif.recipe(other, rows, ['0 0 0']*5, states)['joint_states']), 2)

    def test_crossed_atoms_and_identity_roundtrip(self):
        draft = self.draft(MIRROR)
        parent = CifGroupsDialog(draft)
        parent.sites.item(1, 5).setText('1 0 0')
        parent.confirm.setChecked(True)

        def choose(dialog):
            dialog.exclusive.click()
            dialog.review.setChecked(True)
            dialog.table.cellWidget(1, 5).click()
            self.assertFalse(dialog.apply.isEnabled())
            self.assertIn('A B_s2', dialog.summary.toPlainText())
            dialog.review.setChecked(True)
            dialog.apply.click()
            return dialog.result()

        with patch.object(LinkedPartsDialog, 'exec', choose):
            parent.link_parts.click()
        self.assertFalse(parent.confirm.isChecked())
        self.assertEqual(parent.sites.item(1, 5).text(), '1 0 0')
        self.assertEqual(parent.state_rows()[0]['choices'], {'A':'A','B':'B_s2'})
        parent.confirm.setChecked(True)
        out = self.path/'paired.json'
        parent.save_path(out)
        loaded = load_recipe(out)
        full = loaded['spec']['fullcell']
        self.assertEqual(full['fractional_sites'][1][0], 1.29)
        full['site_labels'][3] = 'different'
        sites = model.mapped_sites(loaded)
        self.assertEqual(model.exclusive_pairs(sites)[0][4], 'different')
        full['atomic_numbers'][3] = 6
        with self.assertRaisesRegex(ValueError, 'unique CIF image'):
            model.mapped_sites(loaded)
        before = parent.state_rows()
        with patch.object(LinkedPartsDialog, 'exec', return_value=QDialog.DialogCode.Rejected):
            parent.link_parts.click()
        self.assertEqual(parent.state_rows(), before)
        self.assertTrue(parent.confirm.isChecked())
        parent.close()

    def test_manual_blocks_and_approval(self):
        dialog = LinkedPartsDialog(self.draft(PAIRED)['sites'])
        self.assertFalse(dialog.apply.isEnabled())
        for j, value in enumerate(('One','I','A1, B1','II','A2 B2')):
            dialog.table.item(0,j).setText(value)
        dialog.review.setChecked(True)
        self.assertTrue(dialog.apply.isEnabled())
        dialog.four.click()
        self.assertFalse(dialog.apply.isEnabled())
        dialog.t.setText('.1')
        self.assertIsNone(dialog.proposal)
        dialog.four.click()
        self.assertFalse(dialog.apply.isEnabled())
        dialog.remove_row()
        self.assertIsNone(dialog.proposal)
        dialog.close()


if __name__ == '__main__':
    unittest.main()
