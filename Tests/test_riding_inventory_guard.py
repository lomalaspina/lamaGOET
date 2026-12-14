"""Safety checks for imported rows, using only synthetic inputs."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from test_riding_table import RES, cif, recipe
from lamagoet_qt.riding_table import read_cif_inventory, update_explicit_recipe
from lamagoet_qt.riding_tab import RidingTab


class ImportedGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder/'model.cif'
        self.source = self.folder/'recipe.json'
        self.source.write_text(json.dumps(recipe()))
        self.tab = RidingTab(lambda: str(self.path))

    def tearDown(self):
        self.tab.close()
        self.tab.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_case_to_unique_cif_spelling(self):
        cif(self.path, RES.replace('C1 ', 'c1 ').replace('H1 ', 'h1 '))
        rows = read_cif_inventory(self.path)['rows']
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertFalse(row['issues'])
        self.assertEqual(row['source_labels'][:2], ['c1','h1'])
        self.assertEqual([row['parent'], *row['hydrogens']], ['C1','H1','H2','H3'])

    def test_flagged_afix_is_not_activatable(self):
        for text in (RES.replace('H1 2 .3', 'H1 2 .31'), RES.replace('C1 1 .2', 'C1 1 .20003'),
                     RES.replace('C1 1', 'c1 3'), RES.replace('HKLF', 'h1 2 .3 .3 .4 11 -1.5\nHKLF')):
            with self.subTest(text=text):
                cif(self.path, text)
                row = read_cif_inventory(self.path)['rows'][0]
                self.assertTrue(row['issues'])
                self.tab.display([row])
                self.assertFalse(self.tab.table.item(0,0).flags() & Qt.ItemFlag.ItemIsUserCheckable)
                with self.assertRaisesRegex(ValueError, 'Unverified embedded'):
                    update_explicit_recipe(recipe(), [dict(row, neighbors=['O1'])])

    def load(self):
        cif(self.path, RES+'\nDFIX 1.09 .02 C1 H1\nSIMU .04 C1 O1\n')
        self.tab.reload_cif()
        with patch.object(QFileDialog,'getOpenFileName',return_value=(str(self.source),'')), \
                patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.Yes):
            self.tab.load_recipe()

    def test_changed_recipe_and_different_cif(self):
        self.load()
        table = self.tab.restraints
        self.assertFalse(table.item(1,0).flags() & Qt.ItemFlag.ItemIsUserCheckable)
        table.item(0,0).setCheckState(Qt.CheckState.Checked)
        self.tab.table.item(0,0).setCheckState(Qt.CheckState.Checked)
        self.tab.check_sources(self.tab.rows(True), self.tab.restraint_rows(True))
        cif(self.path, RES.replace('H1 2 .3', 'H1 2 .31'))
        with self.assertRaisesRegex(ValueError, 'same CIF'):
            self.tab.check_sources(self.tab.rows(True), [])
        with self.assertRaisesRegex(ValueError, 'same CIF'):
            self.tab.check_sources([], self.tab.restraint_rows(True))
        self.source.write_text('{}')
        with patch.object(self.tab,'error') as err, patch.object(QFileDialog,'getSaveFileName') as dialog:
            self.tab.save_recipe()
            dialog.assert_not_called()
            self.assertIn('Source recipe changed',str(err.call_args.args[0]))

    def test_change_during_file_dialog(self):
        self.load()
        self.tab.table.item(0,0).setCheckState(Qt.CheckState.Checked)
        target = self.folder/'not-written.json'
        def change(*args):
            self.source.write_text('{}')
            return str(target), ''
        with patch.object(self.tab,'error') as err, patch.object(QFileDialog,'getSaveFileName',side_effect=change):
            self.tab.save_recipe()
            self.assertIn('Source recipe changed',str(err.call_args.args[0]))
        self.assertFalse(target.exists())


if __name__ == '__main__':
    unittest.main()
