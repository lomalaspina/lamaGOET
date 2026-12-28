"""Run the real joint HAR loop with inexpensive electronic/fit stand-ins."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which("bash") and shutil.which("tee"), "requires bash and tee")
class FinalCycle(unittest.TestCase):
    def invoke(self, program, fail="", start=0):
        runner = (Path(__file__).resolve().parents[1]/"lamaGOET.sh").read_text()
        loop = runner[runner.index('_lamagoet_joint_cycles() {'):runner.index('_lamagoet_joint_har() {')]
        stubs = r"""
set -u
SCFCALCPROG=$1
fail=$2
I=$3
J=$3
MAXCYCLE=2
RESDENS=false
SHELXL_RESIDUAL_MAP=false
HKL='working.hkl'
JOBNAME=fixture
_joint_run=test
_joint_final=0
scf(){
    I=$((I+1))
    echo "QC $I $_joint_final"
    [[ "$_joint_final" != 1 || "$fail" != scf ]]
}
TONTO_TO_CRYSTAL(){ scf; }
TONTO_TO_CP2K(){ scf; }
TONTO_TO_GAUSSIAN(){ scf; }
TONTO_TO_ORCA(){ scf; }
TONTO_TO_OCC(){ scf; }
_lamagoet_finish_crystal_density(){ echo 'finish'; }
_lamagoet_list_result(){ echo "list $*"; }
_lamagoet_joint_har(){
    echo "preflight $*"
    [[ "$fail" != handoff && "$1" == check-final && "${!#}" == working.hkl ]]
}
SCF_TO_TONTO(){
    J=$((J+1))
    local d="$J.tonto_cycle.fixture"
    mkdir "$d" || return 1
    if (( _joint_final )); then
        echo "map $I $J"
        [[ "$fail" == map ]] || echo done > "$d/residuals.json"
    else
        echo "fit $I $J"
        echo ok > "$d/accepted.json"
        if (( _joint_step == 2 )) && [[ "$fail" != convergence ]]; then
            cp "$d/accepted.json" "$d/converged.json"
        fi
    fi
    return 0
}
case "$SCFCALCPROG" in Gaussian|Orca|OCC) scf ;; esac
"""
        with tempfile.TemporaryDirectory() as work:
            return subprocess.run(["bash", "-c", stubs + loop + "_lamagoet_joint_cycles",
                                   "test", program, fail, str(start)], cwd=work, text=True,
                                  capture_output=True, timeout=10)

    def test_final_even_at_cycle_limit_without_any_plot_flag(self):
        for program in ("Crystal14", "CP2K", "Gaussian", "Orca", "OCC", "Tonto"):
            with self.subTest(program=program):
                p = self.invoke(program)
                self.assertEqual(p.returncode, 0, p.stderr + p.stdout)
                self.assertEqual([l for l in p.stdout.splitlines() if l.startswith(("fit ", "map "))],
                                 ["fit 1 1", "fit 2 2", "map 3 3"])
                self.assertIn("--fit --cycle 2 --joint", p.stdout)
                self.assertIn("3.tonto_cycle.fixture/stdout --map required", p.stdout)
                if program != "Tonto":  # Tonto SCF is inside SCF_TO_TONTO.
                    self.assertLess(p.stdout.index("preflight"), p.stdout.index("QC 3 1"))
                    self.assertLess(p.stdout.index("QC 3 1"), p.stdout.index("map 3 3"))

    def test_no_false_finish(self):
        for fail in ("handoff", "convergence", "scf", "map"):
            with self.subTest(fail=fail):
                p = self.invoke("Crystal14", fail, 7)
                self.assertNotEqual(p.returncode, 0)
                self.assertNotIn("Joint HAR complete", p.stdout)
                if fail != "map":
                    self.assertNotIn("map 10 10", p.stdout)
                if fail in ("handoff", "convergence"):
                    self.assertNotIn("QC 10", p.stdout)


if __name__ == '__main__':
    unittest.main()
