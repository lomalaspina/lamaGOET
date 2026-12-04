#!/usr/bin/env python3
"""TOLDEE persistence/placement and per-program usable startup widths."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from pathlib import Path
import tempfile
import unittest
from PySide6.QtWidgets import QApplication, QScrollArea
from lamagoet_qt.main_window import MainWindow, PROGRAMS
from lamagoet_qt.job_options import save_job_options, load_job_options


class ToldeeLayoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def settle(self):
        for _ in range(3):
            self.app.processEvents()

    def test_default_row_placement_and_saved_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"job_options.txt"
            path.write_text('SCFCALCPROG="Crystal14"\n')
            w = MainWindow(path)
            self.assertEqual(w.crystal_toldee.value(), 7)
            self.assertIs(w.crystal_toldee.parent(), w.crystal_tolinteg.parent())
            layout = w.crystal_group.layout()
            self.assertEqual(layout.indexOf(w.crystal_tolerances_row), layout.indexOf(w.crystal_parameters_row) + 1)
            w.crystal_toldee.setValue(11)
            save_job_options(path, w._current_values())
            self.assertEqual(load_job_options(path)["CRYSTAL_TOLDEE"], "11")
            reopened = MainWindow(path)
            reopened.resize(1420, 900); reopened.show(); self.settle()
            self.assertEqual(reopened.crystal_toldee.value(), 11)
            self.assert_setup_fits(reopened)
            reopened.close(); w.close()

    def assert_setup_fits(self, w):
        tabs = w.main_splitter.widget(0)
        for tab in range(tabs.count()):
            tabs.setCurrentIndex(tab); self.settle()
            scroll = tabs.widget(tab)
            if isinstance(scroll, QScrollArea):
                self.assertEqual(scroll.horizontalScrollBar().maximum(), 0,
                    (w.program.currentData(), tabs.tabText(tab), w.main_splitter.sizes(),
                     scroll.viewport().width(), scroll.widget().minimumSizeHint().width()))

    def test_all_programs_and_manual_divider(self):
        with tempfile.TemporaryDirectory() as tmp:
            for width in (1420, 1700):
                w = MainWindow(Path(tmp)/"job_options.txt")
                w.resize(width, 900); w.show(); self.settle()
                for label, value in PROGRAMS:
                    with self.subTest(width=width, program=label):
                        w.program.setCurrentIndex(w.program.findData(value)); self.settle()
                        self.assert_setup_fits(w)
                # Selecting Crystal sizes its form, but neither repaint nor
                # tab changes must undo a subsequent manual divider movement.
                w.program.setCurrentIndex(w.program.findData("Crystal14")); self.settle()
                w.main_splitter.moveSplitter(370, 1); self.settle()
                left = w.main_splitter.sizes()[0]
                self.assertLessEqual(left, 390)
                w.main_splitter.widget(0).setCurrentIndex(0); self.settle()
                self.assertEqual(w.main_splitter.sizes()[0], left)
                w.hide(); w.show(); self.settle()
                self.assertEqual(w.main_splitter.sizes()[0], left)
                scroll = w.main_splitter.widget(0).widget(0)
                self.assertGreater(scroll.horizontalScrollBar().maximum(), 0)
                scroll.horizontalScrollBar().setValue(scroll.horizontalScrollBar().maximum())
                self.assertEqual(scroll.horizontalScrollBar().value(), scroll.horizontalScrollBar().maximum())
                w.close()


if __name__ == "__main__":
    unittest.main()
