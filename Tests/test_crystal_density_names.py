"""Job-named publication: exercise real shell helper without running CRYSTAL."""
import gzip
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

    def test_job_named_crystal_properties_and_retry(self):
        # Exercise the real runner blocks with vendor-like serial/MPI
        # wrappers. A property writer can also emit a new .f98.
        for name in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            runner=(REPO/name).read_text()
            self.assertNotIn('GenerateXML',runner)
            start=runner.rindex('if [[ "${CRYSTAL_CHECK_KRED:-false}"',0,runner.index('kred_inputs=$(_lamagoet_kred_deck'))
            end=runner.index('if [[ "$I" == "1"',start)
            block=runner[start:end]
            self.assertIn('cp "$JOBNAME.d3" "$archive_dir/$JOBNAME.d3"',runner)
            for n,mode in ((1,'normal'),(2,'normal'),(2,'retry'),(2,'fail')):
                with self.subTest(name=name,n=n,mode=mode),tempfile.TemporaryDirectory() as td:
                    root=Path(td)
                    job='test-job'
                    previous = root/f'{job}.outp.gz'
                    previous.write_bytes(gzip.compress(b'previous success'))
                    for suffix in ('f9','f98','out'):
                        (root/f'{job}.{suffix}').write_text('original')
                    (root/'GenerateXML.d3').write_text('legacy')
                    (root/'GenerateXML_dat.GRED').write_text('old')
                    (root/f'{job}.GRED').write_text('previous cycle')
                    if n==2:
                        (root/f'{job}.d3').write_text('NEWK\nCRYAPI_OUT\nEND\n')
                    for wrapper in ('runcry23','runPcry23','runprop23','runPprop23'):
                        file=root/wrapper
                        file.write_text("""#!/usr/bin/env bash
set -eu
[[ "$PWD" != "$CRY23_INP" ]]
[[ "$1" != 2 ]] || shift
[[ "$1" == test-job && "$2" == "$1" ]]
grep -qx CRYAPI_OUT "$CRY23_INP/$1.d3"
grep -q original "$CRY23_INP/$2.f9"
echo "$0" >> "$CRY23_INP/attempts"
echo properties > "$1.outp"
echo formatted > "$1.f98"
echo property > "$1.f13"
echo properties-wrapper
if [[ "$mode" == fail || ( "$mode" == retry && "$0" == */runPprop23 ) ]]; then
    echo incomplete > "$1"_dat.GRED
    exit 1
fi
echo fresh > "$1"_dat.GRED
echo xml > "$1".XML
if grep -q NEWK "$CRY23_INP/$1.d3"; then echo newk > "$1"_dat.KRED; fi
""")
                        file.chmod(0o755)
                    cmd=f'''source "{REPO}/lamagoet_shell_env.sh"
unset CRYSTAL_PARALLEL_BIN
export mode={mode}
I=2
NUMPROC={n}
JOBNAME=test-job
SCFCALC_BIN=./runcry23
CRYSTAL_DENSITY_ARTIFACT_READY() {{ [[ -s "$JOBNAME.GRED" ]]; }}
CRYSTAL_GRED_IMPORT_SUPPORTED() {{ return 0; }}
'''+block+'''
[[ -s "$JOBNAME.outp" && -s "$JOBNAME.GRED" ]] || exit 42
_lamagoet_archive_properties_log "$JOBNAME" "2.Crystal14.cycle.$JOBNAME/2.$JOBNAME"
'''
                    p=subprocess.run(['bash','-c',cmd],cwd=root,capture_output=True,text=True)
                    self.assertEqual((root/'GenerateXML_dat.GRED').read_text(),'old')
                    self.assertEqual((root/'GenerateXML.d3').read_text(),'legacy')
                    self.assertTrue((root/'attempts').is_file(),(p.stdout,p.stderr))
                    self.assertEqual(len((root/'attempts').read_text().splitlines()),1 if mode=='normal' else 2)
                    for suffix in ('out','f9','f98'):
                        self.assertEqual((root/f'{job}.{suffix}').read_text(),'original')
                    if mode=='fail':
                        self.assertNotEqual(p.returncode,0)
                        self.assertFalse((root/f'{job}.GRED').exists())
                        self.assertEqual(gzip.decompress(previous.read_bytes()),b'previous success')
                        self.assertTrue(list((root/'.lamagoet_crystal_mpi').glob('*/test-job.outp')))
                        continue
                    self.assertEqual(p.returncode,0,p.stderr)
                    self.assertEqual((root/f'{job}.GRED').read_text(),'fresh\n')
                    self.assertEqual((root/f'{job}.XML').read_text(),'xml\n')
                    self.assertEqual((root/f'{job}.KRED').exists(),n==2)
                    self.assertFalse((root/f'{job}.outp').exists())
                    self.assertEqual(gzip.decompress(previous.read_bytes()),b'properties\n')
                    self.assertIn('properties-wrapper',(root/'.lamagoet_crystal_mpi'/f'{job}.properties-wrapper.log').read_text())

if __name__=='__main__': unittest.main()
