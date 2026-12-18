"""Small offline tests; no Tonto, SCF or Qt window."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from lamagoet_qt.residual_cif import update

ROOT = Path(__file__).resolve().parents[1]
JOB = 'sample_12'
HEADER = b'data_sample_12\r\n_refine_ls_number_reflns 42\r\n'
FIELDS = (b'_refine_diff_density_max            0.0000  # retain\r\n'
          b'_refine_diff_density_min  ?\r\n_refine_diff_density_rms .\r\n')
OTHER = (b'_refine_diff_density_max_atom 0.50\r\n_publ_section_comment\r\n;\r\n'
         b'_refine_diff_density_min 1.0\r\ndata_example\r\n;\r\n'
         b'_asym_unit_covariance_mx\r\n[\r\n 1.11234567890E+01\r\n]\r\n')
MAP = """Unit cell residual density:

Maximum ..................... 0.191850
- nearest atom .............. O12
- distance to it ............ 0.42
Minimum ..................... -0.175546
RMS ......................... 3.8588D-02
"""
FMAP = """Unit cell nominal FMAP 2 coefficient map:
Maximum ........... 15
Minimum ........... -24
RMS ............... 8
"""
END = 'Wall-clock time taken for job "sample_12" is , 30 seconds.\n'


class ResidualCifTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'stdout'
        self.out.write_text(MAP+FMAP+END)
        self.paths = [self.root / (JOB+'.'+s) for s in ('archive.cif','fractional.cif1','cartesian.cif2')]
        for p in self.paths:
            p.write_bytes(HEADER+FIELDS+OTHER)
            p.chmod(0o640)

    def test_final_standard_block_only_and_idempotence(self):
        self.out.write_text(MAP.replace('0.191850','8.5')+MAP+FMAP+END)
        protect = self.root / (JOB+'.cif')
        protect.write_bytes(HEADER+FIELDS+OTHER)
        updated = update(self.root, JOB)
        self.assertEqual(updated, dict(max='0.191850',min='-0.175546',rms='3.8588E-02'))
        expected = FIELDS.replace(b'0.0000',b'0.191850').replace(b'?',b'-0.175546').replace(b' .\r',b' 3.8588E-02\r')
        for p in self.paths:
            self.assertEqual(p.read_bytes(), HEADER+expected+OTHER)
            if os.name == 'posix':
                self.assertEqual(p.stat().st_mode & 0o777,0o640)
        before = [p.stat().st_ino for p in self.paths]
        update(self.root, JOB)
        self.assertEqual(before, [p.stat().st_ino for p in self.paths])
        self.assertEqual(protect.read_bytes(), HEADER+FIELDS+OTHER)

    def test_reject_incomplete_invalid_or_wrong_job(self):
        for bad in (MAP, FMAP+END, MAP+END+MAP, MAP+END+END, MAP+END.replace(JOB,'other'),
                    MAP+MAP.split('RMS')[0]+END, MAP.replace('0.191850','NaN')+END,
                    MAP.replace('0.191850','1e999')+END, MAP.replace('3.8588D-02','-1')+END,
                    MAP.replace('-0.175546','2.0')+END, MAP.replace('0.191850','*****')+END):
            with self.subTest(log=bad):
                self.out.write_text(bad)
                with self.assertRaises(ValueError):
                    update(self.root, JOB)
                self.assertTrue(all(p.read_bytes()==HEADER+FIELDS+OTHER for p in self.paths))

    def test_no_partial_updates(self):
        for bad in (HEADER+FIELDS+FIELDS, HEADER+FIELDS.split(b'_refine_diff_density_min')[0],
                    HEADER+FIELDS+b'data_second\n', HEADER+FIELDS+b';\n', b'data_wrong\n'+FIELDS):
            self.paths[-1].write_bytes(bad)
            with self.assertRaises(ValueError):
                update(self.root, JOB)
            self.assertEqual(self.paths[0].read_bytes(),HEADER+FIELDS+OTHER)

    def test_new_tags_and_geometry_only(self):
        self.paths[0].write_bytes(HEADER)
        bare = b'data_sample_12\n_cell_length_a 3.4\n'
        self.paths[1].write_bytes(bare)
        self.paths[2].unlink()
        update(self.root, JOB)
        self.assertIn(b'_refine_diff_density_max', self.paths[0].read_bytes())
        self.assertEqual(self.paths[1].read_bytes(),bare)
        self.assertFalse(self.paths[2].exists())

    @unittest.skipUnless(os.name=='posix','bash runners')
    def test_final_copy_uses_completed_map(self):
        # Execute the real runner functions in isolation, replacing only the
        # input builders, scientific executable and unrelated export hooks.
        stub = """
source "$LAMAGOET_DIR/lamagoet_shell_env.sh" || exit 2
for f in TONTO_HEADER DEFINE_JOB_NAME PROCESS_FINAL_REFINED_CIF PROCESS_CIF \
    CRYSTAL_GRED_IMPORT_SUPPORTED CHARGE_MULT READ_CRYSTAL_WFN CRYSTAL_BLOCK \
    CP2K_TONTO_PERIODIC_SETUP PUT_GEOM _cp2k_log _cp2k_error RESIDUAL_DENSITY_GRID \
    APPEND_SHELXL_RESIDUAL_MAP WRITE_ANHARMONIC_PDF_OPTIONS EXPORT_FINAL_PERIODIC_WAVEFUNCTION \
    EXPORT_FINAL_FINITE_WAVEFUNCTION ARCHIVE_SHELXL_RESIDUAL_MAP \
    _lamagoet_archive_anharmonic_pdf_cubes _lamagoet_publish_latest_cif; do
    eval "$f() { :; }"
done
TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE() { return 1; }
PERIODIC_WAVEFUNCTION_EXPORT_ENABLED() { return 1; }
mock_tonto() { cp fixture stdout; return "$STATUS"; }
TONTO=mock_tonto
J=1
NUMPROCTONTO=1
"""
        for runner, fn in [('lamaGOET.sh','GET_RESIDUALS'),
                           ('RUN_lamaGOET_release.sh','GET_RESIDUALS'),
                           ('lamaGOET.sh','CP2K_FINAL_RESIDUALS')]:
            code = (ROOT/runner).read_text()
            body = code[code.index('\n'+fn+'()'):].split('\n}',1)[0]+'\n}\n'+fn
            cp2k = fn.startswith('CP2K')
            for status in (0,1):
                with self.subTest(runner=runner, fn=fn, status=status):
                    folder = Path(tempfile.mkdtemp(dir=self.root))
                    previous = folder/('1.tonto_cycle.'+JOB)
                    previous.mkdir()
                    (previous/'old.cif').write_bytes(HEADER+FIELDS)
                    (folder/'fixture').write_text(MAP+FMAP+END)
                    for p in self.paths:
                        (folder/p.name).write_bytes(HEADER+FIELDS+OTHER)
                    for ext in ('fcf','fco'):
                        (folder/(JOB+'.archive.'+ext)).touch()
                    proc = subprocess.run(['bash','-c',stub+body],cwd=folder,capture_output=True,
                         env=dict(PATH=os.environ['PATH'],LAMAGOET_DIR=str(ROOT),JOBNAME=JOB,
                                  SCFCALCPROG='CP2K' if cp2k else 'Crystal14',STATUS=str(status)))
                    self.assertEqual(proc.returncode,status,proc.stderr)
                    archive = folder/(('final.CP2K.residuals.' if cp2k else '2.tonto_cycle.')+JOB)
                    self.assertEqual((previous/'old.cif').read_bytes(),HEADER+FIELDS)
                    if status:
                        self.assertFalse(archive.exists())
                        self.assertTrue(all((folder/p.name).read_bytes()==HEADER+FIELDS+OTHER for p in self.paths))
                    else:
                        self.assertFalse(proc.stderr)
                        for p in self.paths:
                            result = (folder/p.name).read_bytes()
                            self.assertIn(b'0.191850',result)
                            self.assertIn(b'-0.175546',result)
                            self.assertIn(b'3.8588E-02',result)
                            self.assertEqual((archive/(('' if cp2k else '2.')+p.name)).read_bytes(),result)

    @unittest.skipUnless(os.name=='posix','bash and symlinks')
    def test_link_and_shared_runner(self):
        extra = self.root/'original'
        self.paths[-1].rename(extra)
        self.paths[-1].symlink_to(extra)
        with self.assertRaises(ValueError):
            update(self.root, JOB)
        self.paths[-1].unlink()
        subprocess.run(['bash','-c','source "$LAMAGOET_DIR/lamagoet_shell_env.sh" && _lamagoet_update_residual_cifs'],
                       cwd=self.root, env=dict(os.environ, LAMAGOET_DIR=str(ROOT), JOBNAME=JOB),check=True)
        self.assertIn(b'0.191850',self.paths[0].read_bytes())
        self.assertEqual(extra.read_bytes(),HEADER+FIELDS+OTHER)

    @unittest.skipUnless(os.name=='posix','hard links')
    def test_no_shared_files(self):
        for path in (self.out, self.paths[-1]):
            with self.subTest(name=path.name):
                alias = self.root/'other-file'
                os.link(path,alias)
                with self.assertRaises(ValueError):
                    update(self.root, JOB)
                self.assertTrue(all(p.read_bytes()==HEADER+FIELDS+OTHER for p in self.paths))
                alias.unlink()


if __name__=='__main__':
    unittest.main()
