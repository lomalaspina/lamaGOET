"""Archive integrity/refusal tests; no electronic calculation is launched."""
import gzip
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lamagoet_tools import crystal_archive as archive
from test_runner_regressions import RUNNERS, function_body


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
            end = source.index('\n}', begin)
            block = source[begin:end]
            self.assertIn('${JOBNAME}.KRED', block)
            dest = self.root/'1.Crystal14.cycle.test'
            dest.mkdir(exist_ok=True)
            for ext in ('GRED', 'KRED', 'XML', 'outp', 'out'):
                (self.root/('test.'+ext)).write_bytes(ext.encode()*20)
            script = f'source "{repo}/lamagoet_shell_env.sh"\nI=1; SCFCALCPROG=Crystal14; JOBNAME=test\nCRYSTAL_XML_RETENTION_ENABLED() {{ return 0; }}\n_lamagoet_current_outp=test.outp\n'+block
            script += '\n[[ -s test.GRED && -s test.KRED && ! -e test.outp ]] || exit 42\n_lamagoet_finish_crystal_density'
            p = subprocess.run(['bash','-c',script],cwd=self.root,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertEqual(gzip.decompress((self.root/'test.outp.gz').read_bytes()), b'outp'*20)
            self.assertFalse(list(dest.glob('*.outp*')))
            for ext in ('GRED','KRED','XML'):
                self.assertEqual(gzip.decompress((dest/f'1.test.{ext}.gz').read_bytes()),ext.encode()*20)
            for ext in ('GRED','KRED','outp'):
                self.assertFalse((self.root/f'test.{ext}').exists())
            self.assertFalse((dest/'1.test.out').exists())
            self.assertEqual(gzip.decompress((dest/'1.test.out.gz').read_bytes()), b'out'*20)
            self.assertEqual((self.root/'test.out').read_bytes(), b'out'*20)
            (self.root/'test.GRED').write_bytes(b'fresh')
            p = subprocess.run(['bash','-c','_lamagoet_gzip_verified(){ return 2; }; I=1; SCFCALCPROG=Crystal14; JOBNAME=test\n'+block],cwd=self.root,capture_output=True,text=True)
            self.assertEqual(p.returncode,1)
            self.assertEqual((self.root/'test.GRED').read_bytes(), b'fresh')
            self.assertEqual(source.count('_lamagoet_gzip_verified ${JOBNAME}.KRED'),2)

    def test_out_finalization_only_for_completed_own_logs(self):
        repo = Path(__file__).resolve().parents[1]
        for runner in RUNNERS:
            trap, = [x for x in runner.read_text().splitlines()
                     if 'trap ' in x and '_lamagoet_finish_cycle_logs' in x]
            for result in ('ok','changed','failed','reused'):
                with self.subTest(runner=runner.name, result=result), tempfile.TemporaryDirectory() as tmp:
                    root=Path(tmp)
                    folder=root/'1.Crystal14.cycle.test'
                    folder.mkdir()
                    backup=folder/'1.test.out'
                    working=root/'test.out'
                    working.write_bytes(b'scf evidence')
                    backup.write_bytes(working.read_bytes())
                    cp2k=root/'2.test.cp2k.out'
                    cp2k.write_bytes(b'last density input')
                    script = f"""source "{repo}/lamagoet_shell_env.sh"
I=1; SCFCALCPROG=Crystal14; JOBNAME=test
{trap}
[[ {result} != reused ]] || exit 0
_lamagoet_archive_cycle_out out || exit 3
_lamagoet_cp2k_logs+=("$PWD/2.test.cp2k.out")
[[ -s test.out && -s 2.test.cp2k.out ]] || exit 4
if [[ {result} == changed ]]; then echo changed >> test.out; fi
if [[ {result} == failed ]]; then exit 6; fi
exit 0
"""
                    p=subprocess.run(['bash','-c',script],cwd=root,capture_output=True,text=True)
                    self.assertEqual(p.returncode,dict(ok=0,failed=6,changed=2,reused=0)[result],p.stderr)
                    self.assertEqual(working.exists(),result!='ok')
                    self.assertEqual(cp2k.exists(),result in ('failed','reused'))
                    self.assertEqual(backup.exists(),result=='reused')
                    if result!='reused':
                        self.assertEqual(gzip.decompress(backup.with_suffix('.out.gz').read_bytes()),b'scf evidence')
                    if result=='ok':
                        self.assertEqual(gzip.decompress(cp2k.with_suffix('.out.gz').read_bytes()),b'last density input')

    def test_finish_checks_both_backups_before_removing_anything(self):
        job = self.root/'run'
        prefix = self.root/'1.run'
        raw = [self.root/f'run.{e}' for e in ('GRED','KRED')]
        saved = [self.root/f'1.run.{e}.gz' for e in ('GRED','KRED')]
        for i, (src, dest) in enumerate(zip(raw, saved)):
            src.write_bytes(b'working'+bytes([i]))
            archive.archive_file(src, dest)
        valid = saved[1].read_bytes()
        saved[1].unlink()
        for invalid in (None, valid[:-3], gzip.compress(b'wrong cycle')):
            if invalid is not None:
                saved[1].write_bytes(invalid)
            with self.assertRaises((OSError, ValueError, EOFError)):
                archive.finish_cycle(job, prefix)
            self.assertTrue(all(src.exists() for src in raw))
        saved[1].write_bytes(valid)
        hardlink = self.root/'another-job'
        os.link(raw[1], hardlink)
        with self.assertRaises(ValueError):
            archive.finish_cycle(job, prefix)
        self.assertTrue(all(src.exists() for src in raw))
        hardlink.unlink()
        archive.finish_cycle(job, prefix)
        self.assertTrue(all(not src.exists() for src in raw))
        self.assertTrue(all(dest.exists() for dest in saved))

    def test_gred_only_and_unrelated_previous_outp_are_safe(self):
        repo = Path(__file__).resolve().parents[1]
        (self.root/'test.GRED').write_bytes(b'current')
        (self.root/'test.outp').write_bytes(b'previous')
        folder = self.root/'2.Crystal14.cycle.test'
        folder.mkdir()
        archive.archive_file(self.root/'test.GRED', folder/'2.test.GRED.gz')
        script = f'''source "{repo}/lamagoet_shell_env.sh"
JOBNAME=test
_lamagoet_finish_crystal_density || exit 2
[[ -s test.GRED ]] || exit 3
_lamagoet_archive_properties_log test 2.Crystal14.cycle.test/2.test || exit 4
_lamagoet_finish_crystal_density || exit 5
_lamagoet_finish_crystal_density'''
        p = subprocess.run(['bash','-c',script],cwd=self.root,capture_output=True,text=True)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertFalse((self.root/'test.GRED').exists())
        self.assertFalse((self.root/'test.outp.gz').exists())
        self.assertEqual((self.root/'test.outp').read_bytes(), b'previous')

    def test_working_copies_live_until_successful_final_consumers(self):
        repo = Path(__file__).resolve().parents[1]
        for runner in RUNNERS:
            source = runner.read_text()
            residuals = function_body(source, 'GET_RESIDUALS')
            for command in ('EXPORT_FINAL_PERIODIC_WAVEFUNCTION', 'EXPORT_FINAL_FINITE_WAVEFUNCTION'):
                self.assertIn(command + ' || return 1', residuals)
            xcw = function_body(source, 'PERIODIC_XCW')
            self.assertLess(xcw.index('EXPORT_FINAL_PERIODIC_WAVEFUNCTION xcw'),
                            xcw.index('_lamagoet_finish_crystal_density'))
            finish = source.index('_lamagoet_finish_crystal_density || exit 1')
            start = source.rindex('GET_RESIDUALS || exit 1', 0, finish)
            end = source.index('\n', source.index('\n', finish)+1)
            block = source[start:end]
            for mode in ('success', 'stalled', 'failed', 'limit', 'xwr'):
                with self.subTest(runner=runner.name, mode=mode), tempfile.TemporaryDirectory() as td:
                    root = Path(td)
                    folder = root/'3.Crystal14.cycle.test'
                    folder.mkdir()
                    for ext in ('GRED','KRED'):
                        (root/f'test.{ext}').write_bytes(ext.encode())
                        (folder/f'3.test.{ext}.gz').write_bytes(gzip.compress(ext.encode()))
                    script = f'''source "{repo}/lamagoet_shell_env.sh"
JOBNAME=test; SCFCALCPROG=Crystal14; J=4; MAXCYCLE=10
HAR_WAVEFUNCTION_STALLED=false; XWR=false
_lamagoet_density_prefix=3.Crystal14.cycle.test/3.test
case {mode} in
    stalled) HAR_WAVEFUNCTION_STALLED=true ;;
    limit) J=10 ;;
    xwr) XWR=true ;;
esac
GET_RESIDUALS() {{ [[ -s test.GRED && -s test.KRED && {mode} != failed ]]; }}
APPEND_FINAL_RESIDUAL_SUMMARY() {{ [[ -s test.GRED && -s test.KRED ]] || exit 7; }}
'''+block
                    p = subprocess.run(['bash','-c',script],cwd=root,capture_output=True,text=True)
                    self.assertEqual(p.returncode, int(mode=='failed'), p.stderr)
                    for ext in ('GRED','KRED'):
                        self.assertEqual((root/f'test.{ext}').exists(), mode!='success')
                        self.assertTrue((folder/f'3.test.{ext}.gz').exists())

    def test_rolling_properties_log_is_atomic_and_log_only(self):
        log = self.root/'job.outp'
        current = self.root/'job.outp.gz'
        log.write_bytes(b'first cycle')
        archive.archive_file(log, current, latest_outp=True)
        self.assertFalse(log.exists())
        previous = current.read_bytes()
        log.write_bytes(b'next cycle')
        with patch.object(archive.os, 'replace', side_effect=OSError('test rotation failure')):
            with self.assertRaises(OSError):
                archive.archive_file(log, current, latest_outp=True)
        self.assertEqual(previous, current.read_bytes())
        self.assertEqual(log.read_bytes(), b'next cycle')
        self.assertFalse(list(self.root.glob('*.partial')))
        with self.assertRaises(ValueError):
            archive.archive_file(self.source, self.destination, latest_outp=True)
        with self.assertRaises(ValueError):
            archive.archive_file(log, self.root/'unrelated.outp.gz', latest_outp=True)
        archive.archive_file(log, current, latest_outp=True)
        self.assertFalse(log.exists())
        self.assertEqual(gzip.decompress(current.read_bytes()), b'next cycle')
        self.assertEqual(list(self.root.glob('*.outp*')), [current])

    def test_log_rejects_conflicts_and_changes(self):
        log, current = self.root/'job.outp', self.root/'job.outp.gz'
        log.write_bytes(b'next cycle')
        current.write_bytes(b'not our gzip')
        with self.assertRaises(OSError):
            archive.archive_file(log, current, latest_outp=True)
        self.assertEqual(current.read_bytes(), b'not our gzip')
        current.write_bytes(gzip.compress(b'previous'))
        digest = archive._digest
        def raced(stream):
            current.write_bytes(gzip.compress(b'other job'))
            return digest(stream)
        with patch.object(archive, '_digest', side_effect=raced):
            with self.assertRaisesRegex(ValueError, 'Previous properties log changed'):
                archive.archive_file(log, current, latest_outp=True)
        self.assertEqual(gzip.decompress(current.read_bytes()), b'other job')
        self.assertEqual(log.read_bytes(), b'next cycle')


if __name__ == '__main__':
    unittest.main()
