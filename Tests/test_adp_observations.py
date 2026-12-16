"""ADP target/weight selection, scalar extinction and executable guards."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lamagoet_qt.curved_job import make_stdin, prepare, run, validate_options
from lamagoet_qt.job_options import save_job_options
from lamagoet_qt.options_schema import complete_job_options


def settings(model, **kwargs):
    return complete_job_options(dict(
        # These tests exercise the standalone IAM driver, not the default HAR loop.
        IAMTONTO="true", ONLYIAMTONTO="true",
        CURVED_MODEL=model, CURVED_TARGET="C1", LISSAJOUS_TARGET="C1", POSITIVE_TARGET="C1",
        CURVED_LOCAL_U_CONFIRMED="true", TONTO="/bin/true",
        CIF=str(Path(__file__).parent / "inputs/calc.cif"), HKL="test.hkl",
        DISP="yes", DISPERSION_COEFFICIENTS="C 0.0123 0.0234",
        TONTO_REFINEMENT_TARGET="f2", TONTO_WEIGHTING_SCHEME="sigma",
        EXTI="yes", EXTINCTION_MODEL="zachariasen") | kwargs)


class ObservationControls(unittest.TestCase):
    models = ("free_surface", "lissajous", "shared_u_mixture", "independent_overtone")

    def test_default_har_cannot_be_sent_to_standalone_iam_driver(self):
        for model in self.models:
            with self.subTest(model=model):
                options = settings(model, IAMTONTO="false", ONLYIAMTONTO="false")
                self.assertEqual(options["CURVED_ELECTRONIC_SOURCE"], "current_har")
                with self.assertRaisesRegex(ValueError, "ordinary QC loop"):
                    make_stdin(options)

    def test_target_matrix(self):
        for model in self.models:
            self.assertEqual(settings(model)["CURVED_ELECTRONIC_SOURCE"], "iam")
            for target, weights in (("f", "sigma"), ("f2", "sigma"), ("f2", "shelxl")):
                for exti in ("yes", "no"):
                    o = settings(model, TONTO_REFINEMENT_TARGET=target,
                                 TONTO_WEIGHTING_SCHEME=weights, EXTI=exti)
                    validate_options(o)
                    text = make_stdin(o).replace("= ", "=")
                    self.assertIn("least_squares_target=" + target, text.split())
                    self.assertIn("weighting_scheme=" + weights, text)
                    self.assertIn("refine_extinction=" + ("true" if exti == "yes" else "false"), text)
                    self.assertEqual("extinction_model=zachariasen" in text, exti == "yes")
                    self.assertIn("0.0123", text)
                    self.assertIn("0.0234", text)
            for bad in (dict(TONTO_REFINEMENT_TARGET="f", TONTO_WEIGHTING_SCHEME="shelxl"),
                        dict(EXTINCTION_MODEL="becker-coppens")):
                with self.assertRaises(ValueError):
                    validate_options(settings(model, **bad))

    def test_missing_capability_or_result_cannot_silently_drop_extinction(self):
        for model in self.models:
            with self.subTest(model=model), tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp)
                (path / "test.hkl").write_text("1 2 3 45 2\n")
                options = path / "options"
                save_job_options(options, settings(model))
                old = "--curved-adp --positive-adp --lissajous-adp"
                with patch("lamagoet_qt.curved_job.subprocess.run") as proc:
                    proc.return_value = subprocess.CompletedProcess([], 0, old, "")
                    with self.assertRaisesRegex(ValueError, "Update Tonto"):
                        prepare(options)
                    proc.return_value = subprocess.CompletedProcess([], 0, old + " adp_observations_v1", "")
                    out, record = prepare(options)
                    (out / (record["result_prefix"] + ".summary")).write_text("status converged\n")
                    self.assertEqual(run(out, record), 2)
                    self.assertIn("extinction", record["error"])


if __name__ == "__main__":
    unittest.main()
