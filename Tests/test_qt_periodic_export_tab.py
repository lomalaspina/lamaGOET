"""Periodic export controls belong to XCW without enabling an XCW job."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
os.environ.setdefault('LAMAGOET_QT_NO_BOOTSTRAP','true')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
try:
    from PySide6.QtWidgets import QApplication,QTabWidget
    from lamagoet_qt.main_window import MainWindow
    from lamagoet_qt.job_options import save_job_options
except ImportError:
    QApplication=None


@unittest.skipIf(QApplication is None,'PySide6 unavailable')
class PeriodicExportTab(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_tab_ownership_visibility_and_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=MainWindow(Path(tmp)/'job_options.txt',submission_mode='local')
            self.addCleanup(w.close)
            tabs=next(t for t in w.findChildren(QTabWidget) if any(t.tabText(i)=='HAR' for i in range(t.count())))
            har=next(tabs.widget(i) for i in range(tabs.count()) if tabs.tabText(i)=='HAR')
            xcw=next(tabs.widget(i) for i in range(tabs.count()) if tabs.tabText(i)=='XCW')
            self.assertTrue(xcw.isAncestorOf(w.periodic_wavefunction_group))
            self.assertFalse(har.isAncestorOf(w.periodic_wavefunction_group))
            self.assertTrue(w.periodic_wavefunction_group.isAncestorOf(w.finite_wavefunction_options))
            # Relocation must not change the saved toggles when tabs change.
            w.periodic_wavefunction_export.setChecked(True)
            w.finite_prepare_only.setChecked(True)
            for i in range(tabs.count()):tabs.setCurrentIndex(i)
            self.assertTrue(w.periodic_wavefunction_export.isChecked())
            self.assertTrue(w.finite_prepare_only.isChecked())
            self.assertFalse(w.xcw_only.isChecked())
            self.assertFalse(w.xray_restrained.isChecked())
            for program in ('Crystal14','CP2K','Gaussian','Tonto'):
                index=w.program.findData(program)
                self.assertGreaterEqual(index,0,program)
                w.program.setCurrentIndex(index);self.app.processEvents()
                self.assertEqual(not w.periodic_wavefunction_group.isHidden(),program in ('Crystal14','CP2K'))
            w.program.setCurrentIndex(w.program.findData('Crystal14'))
            w.periodic_wavefunction_export.setChecked(True)
            w.finite_prepare_only.setChecked(True)
            save_job_options(Path(tmp)/'saved.txt',w._current_values())
            reopened=MainWindow(Path(tmp)/'saved.txt',submission_mode='local')
            self.addCleanup(reopened.close)
            self.assertTrue(reopened.periodic_wavefunction_export.isChecked())
            self.assertTrue(reopened.finite_prepare_only.isChecked())
            self.assertFalse(reopened.xcw_only.isChecked())
            self.assertFalse(reopened.xray_restrained.isChecked())


if __name__=='__main__':unittest.main()
