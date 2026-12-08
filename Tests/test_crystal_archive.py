"""Archive integrity/refusal tests; no electronic calculation is launched."""
import gzip
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lamagoet_tools import crystal_archive as archive
from test_runner_regressions import RUNNERS


class CrystalArchiveTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root/'file with spaces.KRED'
        self.source.write_bytes((b'CRYSTAL spin alpha beta\n' + bytes(range(256))) * 400)
        self.destination = self.root/(self.source.name+'.gz')

    def test_round_trip_preserves_working_input_and_metadata(self):
        original = self.source.read_bytes()
        before = self.source.stat()
        result = archive.archive_file(self.source, self.destination)
        self.assertEqual(self.source.read_bytes(), original)
        self.assertEqual(gzip.decompress(self.destination.read_bytes()), original)
        self.assertFalse(result['removed_source'])
        self.assertEqual(self.destination.stat().st_mtime_ns, before.st_mtime_ns)
        self.assertEqual(result['source_bytes'], len(original))

    def test_quiet_cli_keeps_errors_visible(self):
        import sys
        args = [sys.executable, '-m', 'lamagoet_tools.crystal_archive', '--quiet',
                str(self.source), str(self.destination)]
        p = subprocess.run(args, capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, '')
        self.assertEqual(p.stderr, '')
        self.destination.write_bytes(b'corrupt archive')
        p = subprocess.run(args, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(p.stdout, '')
        self.assertIn('original retained', p.stderr)
        self.assertTrue(self.source.exists())

    def test_existing_identical_archive_can_remove_offline_original(self):
        archive.archive_file(self.source, self.destination)
        before = self.destination.read_bytes()
        result = archive.archive_file(self.source, self.destination, remove_source=True)
        self.assertTrue(result['reused_existing'])
        self.assertFalse(self.source.exists())
        self.assertEqual(self.destination.read_bytes(), before)

    def test_existing_different_or_corrupt_archive_never_overwritten(self):
        for content in (b'truncated', gzip.compress(b'other cycle')):
            self.destination.write_bytes(content)
            with self.assertRaises((ValueError, OSError, EOFError)):
                archive.archive_file(self.source, self.destination, remove_source=True)
            self.assertTrue(self.source.exists())
            self.assertEqual(self.destination.read_bytes(), content)

    def test_symlinks_refused(self):
        link = self.root/'alias.GRED'
        link.symlink_to(self.source)
        with self.assertRaises(ValueError):
            archive.archive_file(link, self.destination)
        self.destination.symlink_to(self.source)
        with self.assertRaises(ValueError):
            archive.archive_file(self.source, self.destination)

    def test_multiply_linked_source_not_removed(self):
        os.link(self.source, self.root/'second')
        with self.assertRaises(ValueError):
            archive.archive_file(self.source, self.destination, remove_source=True)
        self.assertTrue(self.source.exists())

    def test_short_disk_fails_before_temporary_file(self):
        usage = type('Usage', (), {'free':0})()
        with patch.object(archive.shutil, 'disk_usage', return_value=usage):
            with self.assertRaises(OSError):
                archive.archive_file(self.source, self.destination)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_write_failure_keeps_original_and_cleans_partial(self):
        with patch.object(archive.gzip.GzipFile, 'write', side_effect=OSError('test disk failure')):
            with self.assertRaises(OSError):
                archive.archive_file(self.source, self.destination, remove_source=True)
        self.assertEqual(list(self.root.iterdir()), [self.source])

    def test_source_change_during_round_trip_is_refused(self):
        real_digest = archive._digest
        def changed(stream):
            result = real_digest(stream)
            self.source.write_bytes(b'new cycle')
            return result
        with patch.object(archive, '_digest', side_effect=changed):
            with self.assertRaisesRegex(ValueError, 'Source changed'):
                archive.archive_file(self.source, self.destination, remove_source=True)
        self.assertEqual(self.source.read_bytes(), b'new cycle')
        self.assertFalse(self.destination.exists())

    def test_concurrent_destination_is_not_clobbered(self):
        real_link = os.link
        def raced(source, dest):
            Path(dest).write_bytes(b'another process archive')
            real_link(source, dest)
        with patch.object(archive.os, 'link', side_effect=raced):
            with self.assertRaises(FileExistsError):
                archive.archive_file(self.source, self.destination, remove_source=True)
        self.assertTrue(self.source.exists())
        self.assertEqual(self.destination.read_bytes(), b'another process archive')
        self.assertFalse(list(self.root.glob('*.partial')))

    def test_runner_archive_blocks_include_kred_and_fail_closed(self):
        repo = Path(__file__).resolve().parents[1]
        for runner in RUNNERS:
            source = runner.read_text()
            begin = source.index('\t\tif [[ -s ${JOBNAME}.GRED ]]; then')
            end = source.index('\n\tcp $JOBNAME.out', begin)
            block = source[begin:end]
            self.assertIn('${JOBNAME}.KRED', block)
            dest = self.root/'1.Crystal14.cycle.test'
            dest.mkdir(exist_ok=True)
            for ext in ('GRED', 'KRED', 'XML'):
                (self.root/('test.'+ext)).write_bytes(ext.encode()*20)
            script = f'source "{repo}/lamagoet_shell_env.sh"\nI=1; SCFCALCPROG=Crystal14; JOBNAME=test\nCRYSTAL_XML_RETENTION_ENABLED() {{ return 0; }}\n'+block
            p = subprocess.run(['bash','-c',script],cwd=self.root,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            for ext in ('GRED','KRED','XML'):
                self.assertEqual(gzip.decompress((dest/f'1.test.{ext}.gz').read_bytes()),ext.encode()*20)
            p = subprocess.run(['bash','-c','_lamagoet_gzip_verified(){ return 2; }; I=1; SCFCALCPROG=Crystal14; JOBNAME=test\n'+block],cwd=self.root,capture_output=True,text=True)
            self.assertEqual(p.returncode,1)
            self.assertEqual(source.count('_lamagoet_gzip_verified ${JOBNAME}.KRED'),2)


if __name__ == '__main__':
    unittest.main()
