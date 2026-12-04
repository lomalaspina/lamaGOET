#!/usr/bin/env python3
"""Validate both actual d12 writers, without starting any quantum job."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_runner_regressions import ROOT, RUNNERS, function_body


@unittest.skipUnless(os.name == "posix", "requires bash")
class ToldeeWriterTest(unittest.TestCase):
    def test_helper_defaults_and_validation_without_partial_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input file.d12"
            for value, expected in (("", "7"), ("1", "1"), ("7", "7"), ("11", "11"), ("99", "99")):
                path.write_text("prefix\n")
                result = subprocess.run(["bash", "-c", 'source "$1"; _lamagoet_write_crystal_toldee "$2" "$3"',
                    "test", str(ROOT / "lamagoet_shell_env.sh"), str(path), value], capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(path.read_text(), f"prefix\nTOLDEE\n{expected}\n")
            for value in ("0", "-1", "100", "07", "7.5", "auto", "1e-9", "9 10", "9\nEND", "9;STOP", "9" * 100):
                with self.subTest(value=value):
                    path.write_text("prefix\n")
                    result = subprocess.run(["bash", "-c", 'source "$1"; _lamagoet_write_crystal_toldee "$2" "$3"',
                        "test", str(ROOT / "lamagoet_shell_env.sh"), str(path), value], capture_output=True, text=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("invalid CRYSTAL_TOLDEE", result.stderr)
                    self.assertEqual(path.read_text(), "prefix\n")

    def test_actual_local_cluster_first_and_later_cycle_inputs(self):
        for runner in RUNNERS:
            prefix = function_body(runner.read_text(), "TONTO_TO_CRYSTAL").split(
                '\tif [[ "$I" == "1" && -n "${QC_REUSE_DIRECTORY:-}" ]]; then')[0]
            self.assertIn('_lamagoet_write_crystal_toldee "$JOBNAME.d12"', prefix)
            for initial_cycle in (0, 1):
                for value in (None, "9", "12", "invalid"):
                    with self.subTest(runner=runner.name, cycle=initial_cycle, value=value), tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        (root / "input.cif").write_text("_space_group_IT_number 1\n")
                        (root / "test.xyz").write_text("1\nO atom\n8 0.1 0.2 0.3\n")
                        (root / "stdout").write_text(
                            "a cell parameter ............ 10\nb cell parameter ............ 11\n"
                            "c cell parameter ............ 12\nalpha angle ................. 90\n"
                            "beta  angle ................. 90\ngamma angle ................. 90\n")
                        script = 'source "$1"\nTONTO_TO_CRYSTAL(){\n' + prefix + '\n}\nTONTO_TO_CRYSTAL\n'
                        env = dict(os.environ, JOBNAME="test", CIF="input.cif", I=str(initial_cycle),
                            SPACEGROUPHM="P 1", XTALSETTING="0", BASISSETG="STO-3G", METHOD="PBE0",
                            MULTIPLICITY="1", MAXXTALCYCLE="100", SHRINKA="2", SHRINKB="2",
                            USEHMSYM="false", SUPERCON="false", GAUSGEN="false", CRYSTAL_TOLINTEG="8 8 8 8 16")
                        env.pop("CRYSTAL_TOLDEE", None)
                        if value is not None:
                            env["CRYSTAL_TOLDEE"] = value
                        result = subprocess.run(["bash", "-c", script, "test", str(ROOT / "lamagoet_shell_env.sh")],
                            cwd=root, env=env, capture_output=True, text=True)
                        text = (root / "test.d12").read_text()
                        if value == "invalid":
                            self.assertNotEqual(result.returncode, 0)
                            self.assertNotIn("TOLDEE\n", text)
                            continue
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(text.splitlines().count("TOLDEE"), 1)
                        self.assertIn(f"TOLINTEG\n8 8 8 8 16\nTOLDEE\n{value or '7'}\nMAXCYCLE\n100\nEND\n", text)


if __name__ == "__main__":
    unittest.main()
