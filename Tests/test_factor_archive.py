"""Completed cycles only: integrity, non-destructive failures and gzip replay."""
import gzip
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

from lamagoet_qt import factor_archive as fa
from lamagoet_qt.saved_factors import _HEADER, _ATOM, geometry


def tsf(marker=0):
    data = (_HEADER.pack(b'TONTO_ATOMIC_FF_V1_BOHR'.ljust(32), 1, 1, 1, 16,
                         b'p 1'.ljust(128), b'oc-hirshfeld'.ljust(128),
                         10, 0, 0, 0, 10, 0, 0, 0, 10)
            + _ATOM.pack(b'O1'.ljust(128), 8, 1, 1, 2.5, 5, 7.5,
                         .1, 0, 0, 0, .2, 0, 0, 0, .3)
            + struct.pack('<16d', *(i % 5 == 0 for i in range(16)))
            + struct.pack('<5d', 1, 2, 3, .2, marker))
    return data + struct.pack('<I', zlib.crc32(data))


class FactorArchive(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.raw = self.root/'3.example.tsf'
        self.part = self.root/'3.example.tsf.part-2.tsf'
        self.gz = self.root/'3.example.tsf.gz'
        self.out = self.root/'unpacked.tsf'
        self.raw.write_bytes(tsf())

    def test_series(self):
        self.part.write_bytes(tsf(2))
        other = self.root/'2.example.tsf'
        other.write_bytes(b'other cycle')
        series = fa.archive_partitions(self.raw, self.raw)
        self.assertEqual(series, [self.gz, Path(str(self.part)+'.gz')])
        self.assertFalse(self.raw.exists() or self.part.exists())
        self.assertEqual(other.read_bytes(), b'other cycle')
        for p, marker in zip(series, (0, 2)):
            fa.restore(p, self.out)
            self.assertEqual(self.out.read_bytes(), tsf(marker))
            self.assertIn('O1 O 0.25', geometry(self.out))
            self.out.unlink()

    def test_distinct_joint_cycle_destination(self):
        folder = self.root/'1.tonto_cycle.example'
        folder.mkdir()
        dst = folder/'1.example.tsf'
        files = fa.archive_partitions(self.raw, dst)
        self.assertEqual(files, [folder/'1.example.tsf.gz'])
        self.assertEqual(gzip.decompress(files[0].read_bytes()), tsf())
        self.assertFalse(self.raw.exists() or dst.exists())

    def test_no_overwrite(self):
        self.gz.write_bytes(gzip.compress(tsf(7)))
        with self.assertRaises(ValueError):
            fa.archive_partitions(self.raw, self.raw)
        self.assertEqual(gzip.decompress(self.gz.read_bytes()), tsf(7))
        self.assertEqual(self.raw.read_bytes(), tsf())
        with self.assertRaises(FileExistsError):
            fa.restore(self.gz, self.raw)
        self.assertEqual(self.raw.read_bytes(), tsf())

    def test_bad_late_partition_and_missing_partition(self):
        self.part.write_bytes(tsf()[:-1])
        with self.assertRaises(ValueError):
            fa.archive_partitions(self.raw, self.raw)
        self.part.rename(self.root/'3.example.tsf.part-3.tsf')
        with self.assertRaises(ValueError):
            fa.archive_partitions(self.raw, self.raw)
        self.assertTrue(self.raw.exists())
        self.assertFalse(self.gz.exists())

    def test_fail_closed(self):
        for data in (gzip.compress(tsf())[:-3], gzip.compress(tsf()+b'extra'),
                     gzip.compress(tsf()[:-4]+bytes(4)), gzip.compress(b'bad'), b'damaged'):
            self.gz.write_bytes(data)
            with self.assertRaises((ValueError, OSError, EOFError, zlib.error)):
                fa.restore(self.gz, self.out)
            self.assertFalse(self.out.exists())
            self.assertEqual(self.gz.read_bytes(), data)

    def test_disk_full(self):
        with patch.object(fa.shutil, 'disk_usage') as stat:
            stat.return_value.free = 0
            with self.assertRaises(OSError):
                fa.archive_partitions(self.raw, self.raw)
            self.assertFalse(self.gz.exists())
            self.gz.write_bytes(gzip.compress(tsf()))
            with self.assertRaises(OSError):
                fa.restore(self.gz, self.out)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.raw.read_bytes(), tsf())

    def test_second_compression_failure_keeps_originals(self):
        self.part.write_bytes(tsf(2))
        compress = fa.archive_file
        def fail(source, target):
            if source == self.part:
                raise OSError('interrupted')
            return compress(source, target)
        with patch.object(fa, 'archive_file', side_effect=fail), self.assertRaises(OSError):
            fa.archive_partitions(self.raw, self.raw)
        self.assertEqual(self.raw.read_bytes(), tsf())
        self.assertEqual(self.part.read_bytes(), tsf(2))
        self.assertEqual(gzip.decompress(self.gz.read_bytes()), tsf())


if __name__ == '__main__':
    unittest.main()
