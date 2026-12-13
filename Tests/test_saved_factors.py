"""Source selection, reference geometry, checksum and cycle archive handling."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
import zlib
import struct

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from lamagoet_qt.main_window import MainWindow
from lamagoet_qt.saved_factors import geometry, validate, _HEADER, _ATOM
from lamagoet_qt.job_options import save_job_options

ROOT = Path(__file__).resolve().parents[1]


class SavedFactors(unittest.TestCase):
    def test_reference_and_damage(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'model.tsf'
            header = _HEADER.pack(b'TONTO_ATOMIC_FF_V1_BOHR'.ljust(32), 1, 1, 1, 16, b'p 1'.ljust(128), b'oc-hirshfeld'.ljust(128),
                                  10, 0, 0, 0, 10, 0, 0, 0, 10)
            atom = _ATOM.pack(b'O1'.ljust(128), 8, 1, 1, 2.5, 5, 7.5, .1, 0, 0, 0, .2, 0, 0, 0, .3)
            identity = struct.pack('<16d', *(i % 5 == 0 for i in range(16)))
            data = header + atom + identity + bytes(40)
            data += struct.pack('<I', zlib.crc32(data))
            p.write_bytes(data)
            self.assertIn('O1 O 0.25 0.5 0.75', geometry(p))
            self.assertIn("1 'x,y,z'", geometry(p))
            for bad in (data[:-1], data + b'x', data[:-8] + b'X' + data[-7:]):
                p.write_bytes(bad)
                with self.assertRaises(ValueError):
                    geometry(p)

    def test_screw_axis_reference(self):
        from lamagoet_qt.crystal import CrystalStructure
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)/'screw.tsf'
            header = _HEADER.pack(b'TONTO_ATOMIC_FF_V1_BOHR'.ljust(32), 1, 1, 2, 32,
                                  b'p 21'.ljust(128), b'oc-hirshfeld'.ljust(128),
                                  10, 0, 0, 0, 10, 0, 0, 0, 10)
            atom = _ATOM.pack(b'O1'.ljust(128), 8, 1, 1, 2.5, 5, 7.5, .1, 0, 0, 0, .2, 0, 0, 0, .3)
            operations = struct.pack('<32d', *(i % 5 == 0 for i in range(16)),
                                     -1,0,0,0, 0,1,0,0, 0,0,-1,0, 0,.5,0,1)
            data = header + atom + operations + bytes(40)
            p.write_bytes(data + struct.pack('<I', zlib.crc32(data)))
            cif = p.with_suffix('.cif')
            cif.write_text(geometry(p))
            ops = CrystalStructure.from_cif(cif).symmetry_operations
            self.assertEqual(len(ops), 2)
            self.assertEqual(ops[1].apply((.25, 0., .75)), (.75, .5, .25))

    def test_run_modes(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as td:
            path = save_job_options(Path(td)/'job_options.txt', dict(FACTOR_MODE='save'))
            gui = MainWindow(path)
            self.assertTrue(gui.save_factors.isChecked())
            self.assertFalse(gui.replay_factors.isChecked())
            gui.replay_factors.setChecked(True)
            self.assertFalse(gui.save_factors.isEnabled())
            self.assertFalse(gui.factor_file.isHidden())
            self.assertTrue(gui.curved_controls.saved_partition)
            gui.replay_factors.setChecked(False)
            self.assertTrue(gui.save_factors.isEnabled())
            self.assertTrue(gui.factor_file.isHidden())
            gui.close()
            app.processEvents()
        for bad in (dict(FACTOR_MODE='replay'), dict(FACTOR_MODE='save', NUMPROCTONTO='2'),
                    dict(FACTOR_MODE='save', CURVED_MODEL='shared_u_mixture', CURVED_ELECTRONIC_SOURCE='iam'),
                    dict(FACTOR_MODE='replay', FACTOR_FILE='x', XCW='true')):
            with self.assertRaises(ValueError):
                validate(bad)

    def test_numbering_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as td:
            script = 'FACTOR_MODE=off; source "$1"; JOBNAME=urea; J=$2; _lamagoet_factor_path || exit 2; echo "$TONTO_SAVE_FACTORS"'
            def run(j):
                return subprocess.run(['bash', '-c', script, 'test', ROOT/'lamagoet_saved_factors.sh', str(j)],
                                      cwd=td, capture_output=True, text=True)
            for j in (1, 2):
                p = Path(td)/f'{j}.tonto_cycle.urea'/f'{j}.urea.tsf'
                self.assertIn(str(p), run(j).stdout)
                p.write_bytes(b'original')
                self.assertNotEqual(run(j).returncode, 0)
                self.assertEqual(p.read_bytes(), b'original')


if __name__ == '__main__':
    unittest.main()
