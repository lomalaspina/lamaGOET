"""Final listing regressions, including a restarted fit and map-only cycle."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

from lamagoet_qt.fit_listing import fit_report, map_report

ROOT = Path(__file__).resolve().parents[1]
JOB = "sample"
END = 'Wall-clock time taken for job "sample" is , 15 seconds.\n'
ITEM = """======================
Rigid-atom fit results
======================
Structure fit converged.

Model statistics based on structure factors:
R(F) .............................. 0.010172
Rw(F2) = undefined (zero F; singular propagated u(F2))
# of reflections,    N_r .......... 5142
# of fit parameters, N_p .......... 37
Final asymmetric unit parameter values:
_________________
# ID      - x -   - y -   - z -
1 O1      1.2(3)  1.2(3)  1.2(3)
_________________
=======================
ADP2s in ADP2 principal axis frame
=======================
Do not copy
"""
OUTLIERS = """=================
Worst reflections
=================
. Below are the 2 worst-fitted reflections
. The criteria is F_z = (F_calc-F_pred)/sigma, in sigma units
Number of reflections .... 2
Structure factors:
Model statistics based on structure factors:
R(F) ......................... 0.046299
Rw(F2) ....................... 0.062969
______________________________
 #    h   k   l       stl         d      F_calc     F_calc     F_pred      F_exp   F_sigma        F_z
                     /A^-1        /A          Re         Im
______________________________
 1    2   2  10  0.438728  1.139657   -0.793489   1.310950   1.559240   2.304344  0.090749   8.210566
 2   -1   5  -5  0.442132  1.130883   -7.584461  -0.384386   7.622162   7.205553  0.050835  -8.195364
______________________________
Do not copy
"""
BONDS = """=============================
Bond lengths & Hirshfeld test
=============================
O1--H1    1.001(3)
=============================
Fit statistics vs. angle
=============================
Do not copy
"""
MAP = """Residual density data
No. of X grid points ........ 63
Unit cell residual density:
Maximum ........... 0.979375
Minimum ........... -0.537741
RMS ............... 0.072733
keyword found --> put_fitting_plots
Do not copy
"""
NOMINAL = """Nominal SHELXL FMAP 2 coefficient map
Unit cell nominal FMAP 2 coefficient map:
Maximum .......... 3.0
Minimum .......... -4.0
RMS .............. 1.0
"""


class ListingTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'stdout'

    def test_last_fit_and_last_ranking_not_iam_or_diagnostics(self):
        start = ITEM.replace("Rigid-atom fit results","IAM refinement").replace("0.010172","0.777")
        other = ITEM.replace("0.010172","0.888")
        har = ITEM.replace("Rigid-atom fit results","Structure refinement results")
        self.path.write_text(start+OUTLIERS+other+har+OUTLIERS.replace('8.210566','9.99999')+
                             BONDS+OUTLIERS+MAP+NOMINAL+END)
        report = fit_report(self.path,JOB,cycle=11)+map_report(self.path,JOB)
        titles = ["IAM refinement\n==============\n\nStructure fit", "0.777",
                  "Final refinement statistics", "0.010172", "Worst reflections", "0.046299",
                  "Final Geometry", "1.2(3)", "1.001(3)", "Residual density data", "0.979375", "3.0"]
        offsets = [report.index(t) for t in titles]
        self.assertEqual(offsets,sorted(offsets))
        for forbidden in ("Do not copy", "0.888", "keyword found", "Wall-clock", "9.99999"):
            self.assertNotIn(forbidden,report)
        for row in OUTLIERS.splitlines():
            if row.lstrip().startswith(("1 ", "2 ", "#")):
                self.assertEqual(report.count(row),1)
        self.assertIn("Rw(F2) = undefined",report)
        self.assertNotIn("F_calc-F_pred",report)
        self.assertIn("F_z = (F_corr - F_pred) / F_sigma",report)
        self.assertEqual(report.count('Number of reflections .... 2'),1)

    def test_missing_sections_never_dump_output_or_old_ranking(self):
        self.path.write_text("Do not copy\n"+END)
        text = fit_report(self.path,JOB)
        self.assertIn("No final fit statistics",text)
        self.assertNotIn("Do not copy",text)
        self.assertEqual(map_report(self.path,JOB,optional=True),"")
        self.path.write_text(ITEM+OUTLIERS+ITEM+END)
        self.assertNotIn("Worst reflections",fit_report(self.path,JOB))
        for log in (ITEM+MAP, ITEM+END+END, ITEM+END.replace(JOB,'other')):
            self.path.write_text(log)
            with self.assertRaises(ValueError):
                fit_report(self.path,JOB)
        self.path.write_text(ITEM+MAP.split("RMS")[0]+END)
        with self.assertRaises(ValueError):
            map_report(self.path,JOB)

    @unittest.skipUnless(os.name=='posix','bash runners')
    def test_both_runner_dispatches_with_reused_cycle(self):
        directory = self.root/'11.tonto_cycle.sample'
        directory.mkdir()
        (directory/'11.stdout').write_text(ITEM+BONDS+OUTLIERS+END)
        self.path.write_text(MAP+END)
        for program in ('Gaussian','Orca','OCC','Crystal14','CP2K','elmodb'):
            with self.subTest(program=program):
                path = self.root/'sample.lst'
                path.write_text("Cycle   Fit\n 11     2\n")
                subprocess.run(['bash','-ec', """
                    source "$LAMAGOET_DIR/lamagoet_shell_env.sh"
                    J=11
                    APPEND_FINAL_FIT_SUMMARY
                    J=12
                    APPEND_FINAL_RESIDUAL_SUMMARY
                """], cwd=self.root,env=dict(os.environ,LAMAGOET_DIR=str(ROOT),
                                            JOBNAME=JOB,SCFCALCPROG=program),check=True)
                report=path.read_text()
                self.assertEqual(report.count("Tonto cycle 11"),1)
                self.assertLess(report.index("0.010172"),report.index("Final Geometry"))
                self.assertLess(report.index("Final Geometry"),report.index("0.979375"))
                self.assertNotIn("Do not copy",report)
        for filename in ("lamaGOET.sh","RUN_lamaGOET_release.sh"):
            shell = (ROOT/filename).read_text()
            lines = [s.strip() for s in shell.splitlines() if s.strip()]
            for i,line in enumerate(lines):
                if line=="GET_RESIDUALS || exit 1":
                    self.assertEqual(lines[i-1],"APPEND_FINAL_FIT_SUMMARY || exit 1")
                    self.assertEqual(lines[i+1],"APPEND_FINAL_RESIDUAL_SUMMARY || exit 1")


if __name__ == "__main__":
    unittest.main()
