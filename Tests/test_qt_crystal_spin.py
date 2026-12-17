#!/usr/bin/env python3
"""Real Qt spin-control visibility, placement and persistent options."""
import os
from pathlib import Path
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    raise SystemExit(77)
from lamagoet_qt.main_window import MainWindow
from lamagoet_qt.job_options import save_job_options, load_job_options


class CrystalSpinGuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_visibility_placement_and_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "job_options.txt"
            window = MainWindow(path)
            self.assertEqual(window.crystal_spinlock_cycles.value(), 30)
            self.assertTrue(window.crystal_spinlock_cycles.isHidden())
            window.program.setCurrentIndex(window.program.findData("Crystal14"))
            self.assertTrue(window.crystal_spinlock_cycles.isHidden())
            window.multiplicity.setValue(5)
            self.assertFalse(window.crystal_spinlock_cycles.isHidden())
            self.assertFalse(window.crystal_spinlock_label.isHidden())
            form = window.multiplicity.parentWidget().layout()
            row = form.getWidgetPosition(window.multiplicity)[0]
            self.assertEqual(form.getWidgetPosition(window.crystal_spinlock_cycles)[0], row + 1)
            window.crystal_spinlock_cycles.setValue(47)
            window.method.setEditText("PBE0")
            save_job_options(path, window._current_values())
            self.assertEqual(load_job_options(path)["CRYSTAL_SPINLOCK_CYCLES"], "47")
            reopened = MainWindow(path)
            self.assertEqual(reopened.multiplicity.value(), 5)
            self.assertEqual(reopened.crystal_spinlock_cycles.value(), 47)
            self.assertFalse(reopened.crystal_spinlock_cycles.isHidden())
            reopened.close()
            for program in ("Gaussian", "Tonto", "CP2K", "Orca"):
                window.program.setCurrentIndex(window.program.findData(program))
                self.assertTrue(window.crystal_spinlock_cycles.isHidden())
                self.assertTrue(window.crystal_spinlock_label.isHidden())
            window.program.setCurrentIndex(window.program.findData("Crystal14"))
            self.assertFalse(window.crystal_spinlock_cycles.isHidden())
            window.multiplicity.setValue(1)
            self.assertTrue(window.crystal_spinlock_cycles.isHidden())
            self.assertEqual(window.crystal_spinlock_cycles.value(), 47)
            window.close()

    def test_legacy_file_defaults_to_thirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "job_options.txt"
            path.write_text('SCFCALCPROG="Crystal14"\nMULTIPLICITY="3"\nMETHOD="PBE"\n')
            window = MainWindow(path)
            self.assertEqual(window.crystal_spinlock_cycles.value(), 30)
            self.assertFalse(window.crystal_spinlock_cycles.isHidden())
            window.close()

    def test_kred_is_optional_and_gred_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "job_options.txt"
            window = MainWindow(path)
            window.program.setCurrentIndex(window.program.findData("Crystal14"))
            self.assertFalse(window.crystal_check_kred.isChecked())
            window.multiplicity.setValue(2)
            window.method.setEditText("PBE")
            window.crystal_check_kred.setChecked(True)
            save_job_options(path, window._current_values())
            reopened = MainWindow(path)
            self.assertTrue(reopened.crystal_check_kred.isChecked())
            reopened.close()
            window.crystal_density_interface.setCurrentIndex(window.crystal_density_interface.findData("xml"))
            self.assertFalse(window.crystal_check_kred.isEnabled())
            self.assertEqual(window._current_values()["CRYSTAL_CHECK_KRED"], "false")
            window.close()


if __name__ == "__main__":
    unittest.main()
