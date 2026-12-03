#!/usr/bin/env python3
"""Exercise the shared writer and both real d12 prefixes without running QM."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_runner_regressions import ROOT, RUNNERS, function_body


@unittest.skipUnless(os.name == "posix", "requires bash")
class OpenShellWriterTest(unittest.TestCase):
    def write(self, method, multiplicity="5", cycles="30"):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "spin input.d12"
            path.write_text("prefix\n")
            result = subprocess.run(
                ["bash", "-c", 'source "$1"; _lamagoet_write_crystal_hamiltonian "$2" "$3" "$4" "$5"',
                 "test", str(ROOT / "lamagoet_shell_env.sh"), str(path), method, multiplicity, cycles],
                capture_output=True, text=True)
            return result, path.read_text()

    def test_all_functional_families_get_spin_inside_dft(self):
        for method in ("PBE0", "PBE", "BLYP", "B3LYP", "SVWN", "HSE06", "CAM-B3LYP",
                       "M06", "SCAN", "r2SCAN", "pbe0"):
            with self.subTest(method=method):
                result, text = self.write(method)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(text, f"prefix\nDFT\nSPIN\n{method}\nEND\nSPINLOCK\n4 30\n")

    def test_singlet_preserves_existing_dft_without_lock(self):
        result, text = self.write("PBE0", "1", "ignored")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(text, "prefix\nDFT\nPBE0\nEND\n")

    def test_custom_cycles_doublet_and_legacy_defaults(self):
        for mult, cycles, expected in (("2", "75", "1 75"), ("5", "", "4 30")):
            result, text = self.write("PBE0", mult, cycles)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(text.endswith(expected + "\n"))
        self.assertEqual(self.write("PBE0", "", "")[1], "prefix\nDFT\nPBE0\nEND\n")

    def test_hf_never_enters_dft(self):
        for method in ("rhf", "RHF", "HF"):
            self.assertEqual(self.write(method, "1")[1], "prefix\n")
            result, text = self.write(method)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("choose UHF", result.stderr)
            self.assertEqual(text, "prefix\n")
        for method in ("uhf", "UHF"):
            self.assertEqual(self.write(method)[1], f"prefix\n{method}\nSPINLOCK\n4 30\n")
            self.assertEqual(self.write(method, "1")[1], f"prefix\n{method}\n")

    def test_invalid_values_fail_before_appending(self):
        for bad in ("0", "-1", "3.5", "04", "1;STOP", "2 3", "2147483648", "9" * 32):
            for mult, cycles in ((bad, "30"), ("5", bad)):
                with self.subTest(mult=mult, cycles=cycles):
                    result, text = self.write("PBE0", mult, cycles)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertEqual(text, "prefix\n")
        self.assertNotEqual(self.write("PBE0\nEND\nSPINLOCK")[0].returncode, 0)

    def test_actual_local_and_cluster_d12_for_two_har_cycles(self):
        for runner in RUNNERS:
            # Execute the actual geometry/basis/Hamiltonian/control writer,
            # stopping before cycle zero, restart staging or external programs.
            prefix = function_body(runner.read_text(), "TONTO_TO_CRYSTAL").split(
                '\tif [[ "$I" == "1" && -n "${QC_REUSE_DIRECTORY:-}" ]]; then')[0]
            self.assertIn('_lamagoet_write_crystal_hamiltonian "$JOBNAME.d12"', prefix)
            self.assertIn('echo "MAXCYCLE"', prefix)
            for initial_cycle in (0, 1):
                with self.subTest(runner=runner.name, initial_cycle=initial_cycle):
                    with tempfile.TemporaryDirectory() as tmp:
                        root = Path(tmp)
                        (root / "input.cif").write_text("_space_group_IT_number 1\n")
                        (root / "spin.xyz").write_text("1\nO atom test\n8 0.1 0.2 0.3\n")
                        (root / "stdout").write_text(
                            "a cell parameter ............ 10\nb cell parameter ............ 11\n"
                            "c cell parameter ............ 12\nalpha angle ................. 90\n"
                            "beta  angle ................. 90\ngamma angle ................. 90\n")
                        script = 'source "$1"\nTONTO_TO_CRYSTAL(){\n' + prefix + '\n}\nTONTO_TO_CRYSTAL\n'
                        env = dict(os.environ, JOBNAME="spin", CIF="input.cif", I=str(initial_cycle),
                                   SPACEGROUPHM="P 1", XTALSETTING="0", BASISSETG="STO-3G", METHOD="PBE0",
                                   MULTIPLICITY="5", CRYSTAL_SPINLOCK_CYCLES="47", MAXXTALCYCLE="100",
                                   SHRINKA="2", SHRINKB="2", USEHMSYM="false", SUPERCON="false", GAUSGEN="false")
                        result = subprocess.run(["bash", "-c", script, "test", str(ROOT / "lamagoet_shell_env.sh")],
                                                cwd=root, env=env, capture_output=True, text=True)
                        self.assertEqual(result.returncode, 0, result.stderr)
                        text = (root / "spin.d12").read_text()
                        self.assertIn("BASISSET\nSTO-3G\nDFT\nSPIN\nPBE0\nEND\nSPINLOCK\n4 47\nSHRINK\n", text)
                        self.assertTrue(text.endswith("MAXCYCLE\n100\nEND\n"))
                        self.assertEqual(text.splitlines().count("SPINLOCK"), 1)


if __name__ == "__main__":
    unittest.main()
