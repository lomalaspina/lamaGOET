"""Tests for the unbroadened displacement view: no SCF, no fit."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from Tests.test_adp_cloud import artifact
from Tests.test_lissajous_cloud import lissajous_artifact
from Tests.test_mixture_cloud import mixture_artifact
from Tests.test_overtone_cloud import overtone_artifact
from lamagoet_qt.adp_cloud import CloudModel
from lamagoet_qt.adp_cloud_dialog import AdpCloudDialog
from PySide6.QtWidgets import QApplication


class MotionTests(unittest.TestCase):
    def test_site_orbits_moments_and_broadening(self):
        for data in (artifact(), artifact([[.15,0,0],[-.15,0,0]]),
                     mixture_artifact(inverted=True), lissajous_artifact(3, True),
                     overtone_artifact(2, True), overtone_artifact(3)):
            with self.subTest(model=data['model']):
                m = CloudModel(data)
                support = m.motion
                self.assertAlmostEqual(support.masses.sum(), 1.)
                np.testing.assert_allclose(support.masses @ support.offsets, 0, atol=1e-12)
                u = support.offsets.T @ (support.masses[:, None] * support.offsets)
                np.testing.assert_allclose(u, m.total_u - m.local_u, atol=2e-13)
                for rotation in m.rotations:
                    np.testing.assert_allclose(rotation @ u @ rotation.T, u, atol=2e-13)
                for key in ('local_covariance', 'total_covariance'):
                    data[key] = (np.array(data[key]) + .01*np.eye(3)).tolist()
                data['atoms'][0]['total_covariance'] = data['total_covariance']
                other = CloudModel(data)
                np.testing.assert_array_equal(other.motion.offsets, support.offsets)
                np.testing.assert_array_equal(other.motion.covariance, u)

    def test_mixture_orbit_coincidences_and_zero_width(self):
        m = CloudModel(mixture_artifact(.5, (0,0,.2), True))
        self.assertEqual(len(m.nodes), 4)
        self.assertEqual(len(m.motion.offsets), 2)
        np.testing.assert_array_equal(m.motion.masses, [.5, .5])
        self.assertEqual(np.linalg.matrix_rank(m.motion.covariance), 1)
        unequal = CloudModel(mixture_artifact(.2, (.2,0,0)))
        np.testing.assert_allclose(unequal.motion.masses, [.8,.2])
        zero = CloudModel(mixture_artifact(.2, (0,0,0)))
        np.testing.assert_array_equal(zero.motion.masses, [1.])
        np.testing.assert_array_equal(zero.motion.covariance, np.zeros((3,3)))

    def test_views_without_pdf_and_with_late_worker(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'model.json'
            for data in (artifact(), lissajous_artifact(2), overtone_artifact(3), mixture_artifact()):
                path.write_text(json.dumps(data))
                with patch.object(AdpCloudDialog, 'rebuild'):
                    dlg = AdpCloudDialog(path)
                dlg.show()
                dlg.mode.setCurrentIndex(2)
                app.processEvents()
                self.assertTrue(dlg.focus_target.isChecked())
                self.assertFalse(dlg.probability.isEnabled())
                self.assertFalse(dlg.export_cube.isEnabled())
                self.assertIs(dlg.viewer.motion_support[1], dlg.model.motion)
                self.assertFalse(dlg.viewer.show_probability_clouds)
                self.assertFalse(dlg.viewer.grab().isNull())
                dlg._failed('no grid')
                self.assertTrue(dlg.viewer.isEnabled())
                self.assertFalse(dlg.export_cube.isEnabled())
                dlg.mode.setCurrentIndex(3)
                self.assertIsNone(dlg.viewer.motion_support)
                np.testing.assert_allclose(dlg.viewer.atoms[0].u_cartesian[:3], np.diag(dlg.model.local_u))
                dlg.mode.setCurrentIndex(1)
                np.testing.assert_allclose(dlg.viewer.atoms[0].u_cartesian[:3], np.diag(dlg.model.total_u))
                dlg.close()
                dlg.deleteLater()
                app.processEvents()


if __name__ == '__main__':
    unittest.main()
