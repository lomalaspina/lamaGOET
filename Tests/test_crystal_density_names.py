"""Job-named publication: exercise real shell helper without running CRYSTAL."""
from pathlib import Path
import subprocess
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]

class DensityNamesTest(unittest.TestCase):
    def invoke(self, root):
        return subprocess.run(['bash','-c',
            f'source "{REPO}/lamagoet_shell_env.sh"\n'
            '_lamagoet_publish_crystal_density GenerateXML test-job'],
            cwd=root,capture_output=True,text=True)

    def test_publish_all_outputs_without_touching_scf(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for suffix in ['out','f9','f98']:
                (root/f'test-job.{suffix}').write_text('SCF checkpoint')
            for ext in ['GRED','KRED','XML']:
                source = root/('GenerateXML.XML' if ext=='XML' else 'GenerateXML_dat.'+ext)
                source.write_bytes(ext.encode())
            p = self.invoke(root)
            self.assertEqual(p.returncode,0,p.stderr)
            for ext in ['GRED','KRED','XML']:
                self.assertEqual((root/f'test-job.{ext}').read_bytes(),ext.encode())
            self.assertFalse(list(root.glob('GenerateXML*')))
            for suffix in ['out','f9','f98']:
                self.assertEqual((root/f'test-job.{suffix}').read_text(),'SCF checkpoint')
            (root/'GenerateXML_dat.GRED').write_text('another result')
            self.assertNotEqual(self.invoke(root).returncode,0)
            self.assertEqual((root/'test-job.GRED').read_bytes(),b'GRED')

    def test_missing_optional_kred_and_symlink_refusal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/'GenerateXML_dat.GRED').write_bytes(b'current')
            (root/'GenerateXML.XML').symlink_to(root/'GenerateXML_dat.GRED')
            self.assertNotEqual(self.invoke(root).returncode,0)
            self.assertFalse((root/'test-job.GRED').exists())
            (root/'GenerateXML.XML').unlink()
            self.assertEqual(self.invoke(root).returncode,0)
            self.assertFalse((root/'test-job.KRED').exists())

if __name__=='__main__': unittest.main()
