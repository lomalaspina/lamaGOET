#!/usr/bin/env python3
"""Static contracts for the two shell runners.

These tests intentionally inspect the generated-input commands rather than
executing chemistry programs.  The full NH3 calculations are a separate
integration suite, but these checks catch the dispatch and omitted-keyword
failures before expensive external programs are started.
"""

from pathlib import Path
import os
import re
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
RUNNER_ROOT = Path(os.environ.get("LAMAGOET_TEST_RUNNER_ROOT", ROOT))
RUNNERS = (RUNNER_ROOT / "lamaGOET.sh", RUNNER_ROOT / "RUN_lamaGOET_release.sh")


def function_body(text: str, name: str) -> str:
    match = re.search(
        rf"(?ms)^{re.escape(name)}\(\)\s*\{{\n(.*?)(?=^[A-Za-z_][A-Za-z0-9_]*\(\)\s*\{{|\Z)",
        text,
    )
    if not match:
        raise AssertionError(f"runner function {name} was not found")
    return match.group(1)


class RunnerRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runner_text = {
            path.name: path.read_text(encoding="utf-8") for path in RUNNERS
        }

    def test_direct_local_job_options_default_to_run(self):
        text = self.runner_text["lamaGOET.sh"]
        self.assertIn(
            'source "${LAMAGOET_BATCH_OPTIONS:-./job_options.txt}"\n'
            ': "${EXIT:=OK}"',
            text,
        )

    def test_dispersion_coefficients_are_noninteractive_and_reproducible(self):
        for runner, text in self.runner_text.items():
            with self.subTest(runner=runner):
                self.assertIn("PREPARE_DISPERSION_COEFFICIENTS(){", text)
                self.assertIn("${DISPERSION_COEFFICIENTS}", text)
                self.assertIn("dispersion_coefficients= {", text)
                self.assertNotIn(
                    "Enter experimental dispersion correction coefficients",
                    text,
                )
                self.assertNotIn("--entry --title=\"Experimental dispersion", text)

                if os.name == "posix" and shutil.which("bash"):
                    definition = (
                        "PREPARE_DISPERSION_COEFFICIENTS(){\n"
                        + function_body(text, "PREPARE_DISPERSION_COEFFICIENTS")
                        + "DISPERSION_COEF(){\n"
                        + function_body(text, "DISPERSION_COEF")
                    )
                    with tempfile.TemporaryDirectory() as directory:
                        result = subprocess.run(
                            [
                                "bash",
                                "-c",
                                definition
                                + '\nDISP="yes"\n'
                                + 'DISPERSION_COEFFICIENTS="C 0.003 0.002 I -0.157 1.817"\n'
                                + ": > stdin\n"
                                + "DISPERSION_COEF\n"
                                + "cat stdin\n",
                            ],
                            cwd=directory,
                            text=True,
                            capture_output=True,
                            check=True,
                        )
                    self.assertIn(
                        "C 0.003 0.002 I -0.157 1.817", result.stdout
                    )

    def test_anharmonic_pdf_cube_keywords_and_archiving_are_wired(self):
        keywords = (
            "anharmonic_pdf_cube_atoms=",
            "anharmonic_pdf_cube_spacing=",
            "anharmonic_pdf_cube_cutoff=",
            "anharmonic_pdf_cube_auto_size=",
            "anharmonic_pdf_cube_widths=",
            "anharmonic_pdf_cube_neighbors=",
            "anharmonic_pdf_cube_second=",
            "anharmonic_pdf_cube_third=",
            "anharmonic_pdf_cube_fourth=",
            "anharmonic_pdf_probability=",
            "put_anharmonic_pdf_cubes",
        )
        for runner, text in self.runner_text.items():
            with self.subTest(runner=runner):
                body = function_body(text, "WRITE_ANHARMONIC_PDF_OPTIONS")
                for keyword in keywords:
                    self.assertIn(keyword, body)
                self.assertNotIn("anharmonic_pdf_cube_widths= {", body)
                archive = function_body(
                    text, "_lamagoet_archive_anharmonic_pdf_cubes"
                )
                self.assertIn("anharmonic_pdf_", archive)
                self.assertIn("gaussian.cube", archive)
                self.assertIn('rm -f -- "$target/${J:-0}.anharmonic_pdf_"*', archive)
                residual = function_body(text, "GET_RESIDUALS")
                self.assertIn(
                    'rm -f -- "${JOBNAME}.anharmonic_pdf_"*,gaussian.cube',
                    residual,
                )

                if os.name == "posix" and shutil.which("bash"):
                    with tempfile.TemporaryDirectory() as directory:
                        directory_path = Path(directory)
                        target = directory_path / "3.tonto_cycle.case"
                        target.mkdir()
                        stale = target / "3.anharmonic_pdf_old,gaussian.cube"
                        stale.write_text("stale", encoding="utf-8")
                        current = (
                            directory_path
                            / "case.anharmonic_pdf_O1,gaussian.cube"
                        )
                        current.write_text("current", encoding="utf-8")
                        subprocess.run(
                            [
                                "bash",
                                "-c",
                                "archive_fn(){\n"
                                + archive
                                + '\nOUTPUT_ANHARMONIC_PDF_CUBES="true"\n'
                                + 'JOBNAME="case"\nJ=3\narchive_fn\n',
                            ],
                            cwd=directory,
                            text=True,
                            capture_output=True,
                            check=True,
                        )
                        self.assertFalse(stale.exists())
                        copied = target / "3.anharmonic_pdf_O1,gaussian.cube"
                        self.assertEqual(copied.read_text(encoding="utf-8"), "current")

                if os.name == "posix" and shutil.which("bash"):
                    with tempfile.TemporaryDirectory() as directory:
                        result = subprocess.run(
                            [
                                "bash",
                                "-c",
                                "WRITE_ANHARMONIC_PDF_OPTIONS(){\n"
                                + body
                                + '\nOUTPUT_ANHARMONIC_PDF_CUBES="true"\n'
                                + 'ANHARMONIC_PDF_CUBE_ATOMS="O1 O2"\n'
                                + 'ANHARMONIC_PDF_CUBE_WIDTH_X="3"\n'
                                + 'ANHARMONIC_PDF_CUBE_WIDTH_Y="4"\n'
                                + 'ANHARMONIC_PDF_CUBE_WIDTH_Z="5"\n'
                                + 'ANHARMONIC_PDF_CUBE_SECOND_ORDER="false"\n'
                                + 'ANHARMONIC_PDF_CUBE_THIRD_ORDER="true"\n'
                                + 'ANHARMONIC_PDF_CUBE_FOURTH_ORDER="false"\n'
                                + 'ANHARMONIC_PDF_CUBE_CONTOUR_PROBABILITY="99"\n'
                                + ": > stdin\n"
                                + "WRITE_ANHARMONIC_PDF_OPTIONS\n"
                                + "cat stdin\n",
                            ],
                            cwd=directory,
                            text=True,
                            capture_output=True,
                            check=True,
                        )
                    self.assertIn(
                        "anharmonic_pdf_cube_atoms= { O1 O2 }", result.stdout
                    )
                    self.assertIn(
                        "anharmonic_pdf_cube_widths= 3 4 5 angstrom",
                        result.stdout,
                    )
                    self.assertIn(
                        "anharmonic_pdf_cube_second= false", result.stdout
                    )
                    self.assertIn(
                        "anharmonic_pdf_cube_third= true", result.stdout
                    )
                    self.assertIn(
                        "anharmonic_pdf_cube_fourth= false", result.stdout
                    )
                    self.assertIn(
                        "anharmonic_pdf_probability= 99", result.stdout
                    )

    def test_orca_archives_point_charges_only_when_they_exist(self):
        guard = 'if [[ "$SCCHARGES" == "true" && -f "$JOBNAME.qxyz" ]]'
        for runner, text in self.runner_text.items():
            for function in ("TONTO_TO_ORCA", "GET_FREQ_ORCA"):
                with self.subTest(runner=runner, function=function):
                    self.assertIn(guard, function_body(text, function))

    def test_tonto_mode_requests_hirshfeld_refinement(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "SCF_BLOCK_REST_TONTO")
                self.assertIn('echo "   refine_hirshfeld_atoms" >> stdin', body)
                self.assertIn('dft_exchange_functional= becke88', body)
                self.assertIn('dft_correlation_functional= lyp', body)
                self.assertIn('dft_exchange_functional= pbex', body)
                self.assertIn('dft_correlation_functional= pbec', body)
                self.assertIn('METHOD" == "upbe', body)

    def test_both_refinement_paths_emit_authoritative_hydrogen_model(self):
        keyword = (
            'hydrogen_position_model= '
            '${TONTO_H_POSITION_MODEL:-free}'
        )
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                self.assertEqual(text.count(keyword), 2)
                self.assertNotIn('echo "         refine_H_positions=', text)
                self.assertNotIn('echo "\t refine_H_positions=', text)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated anharmonic-input test requires bash",
    )
    def test_gram_charlier_order_mapping(self):
        cases = (
            ("true", "false", "refine_3rd_order_for_atoms", False),
            ("true", "true", "refine_4th_order_for_atoms", False),
            ("false", "true", "refine_4th_order_for_atoms", True),
        )
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_EXTINCTION_OPTIONS(){ :; }\n"
                + "WRITE_LAMBDA_HALF_OPTIONS(){ :; }\n"
                + "WRITE_TONTO_WEIGHTING_OPTIONS(){ :; }\n"
                + "WRITE_TONTO_SOLVER_OPTIONS(){ :; }\n"
                + "TONTO_IAM_BLOCK(){\n"
                + function_body(text, "TONTO_IAM_BLOCK")
            )
            for third, fourth, keyword, fourth_only in cases:
                with self.subTest(
                    runner=runner,
                    third=third,
                    fourth=fourth,
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definition
                        + '\nSCFCALCPROG="Tonto"\n'
                        + 'REFANHARM="true"\n'
                        + f'THIRDORD="{third}"\n'
                        + f'FOURTHORD="{fourth}"\n'
                        + 'ANHARMATOMS="S1 Cl1"\n'
                        + 'DISP="false"\n'
                        + 'WAVE="0.71073"\n'
                        + 'ISFCF="false"\n'
                        + 'HKL="test.hkl"\n'
                        + 'MERGCODE="2"\n'
                        + 'FCUT="0"\n'
                        + 'SINTL="0"\n'
                        + 'POSADP="true"\n'
                        + 'POSONLY="false"\n'
                        + 'ADPSONLY="false"\n'
                        + 'REFHPOS="true"\n'
                        + 'REFHADP="true"\n'
                        + 'HADP="yes"\n'
                        + 'REFUISO="false"\n'
                        + 'REFNOTHING="false"\n'
                        + 'EXTCOR="false"\n'
                        + 'WRITEHEAD="false"\n'
                        + 'USEEQUIV="false"\n'
                        + 'PLOT_TONTO="false"\n'
                        + 'JOBNAME="anharmonic-test"\n'
                        + 'TONTO_IAM_BLOCK\n'
                        + 'cat stdin\n'
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertIn(
                    f"{keyword}= {{ S1 Cl1 }}",
                    result.stdout,
                )
                self.assertEqual(
                    "refine_4th_order_only= true" in result.stdout,
                    fourth_only,
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated IAM refinement-control test requires bash",
    )
    def test_iam_input_honours_hydrogen_freeze_controls(self):
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_EXTINCTION_OPTIONS(){ :; }\n"
                + "WRITE_LAMBDA_HALF_OPTIONS(){ :; }\n"
                + "WRITE_TONTO_WEIGHTING_OPTIONS(){ :; }\n"
                + "WRITE_TONTO_SOLVER_OPTIONS(){ :; }\n"
                + "TONTO_IAM_BLOCK(){\n"
                + function_body(text, "TONTO_IAM_BLOCK")
            )
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                script = (
                    definition
                    + '\nSCFCALCPROG="Tonto"\n'
                    + 'INITADP="true"\n'
                    + 'REFANHARM="false"\n'
                    + 'DISP="true"\n'
                    + 'WAVE="0.71073"\n'
                    + 'ISFCF="false"\n'
                    + 'HKL="test.hkl"\n'
                    + 'MERGCODE="2"\n'
                    + 'FCUT="4"\n'
                    + 'MINCORCOEF=""\n'
                    + 'USENOSPHERA2="false"\n'
                    + 'CONVTOL="0.01"\n'
                    + 'HADP="no"\n'
                    + 'POSONLY="false"\n'
                    + 'ADPSONLY="false"\n'
                    + 'REFHADP="false"\n'
                    + 'TONTO_H_POSITION_MODEL="fixed"\n'
                    + 'REFNOTHING="false"\n'
                    + 'REFUISO="false"\n'
                    + 'MAXLSCYCLE="12"\n'
                    + 'DEFRAGNETW="false"\n'
                    + 'ONLYIAMTONTO="false"\n'
                    + 'JOBNAME="iam-freeze-test"\n'
                    + 'TONTO_IAM_BLOCK\n'
                    + 'cat stdin\n'
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
            self.assertIn("refine_H_U_iso= no", result.stdout)
            self.assertIn("refine_H_ADPs= false", result.stdout)
            self.assertIn("hydrogen_position_model= fixed", result.stdout)
            self.assertNotIn("refine_H_positions=", result.stdout)
            self.assertIn("max_iterations= 12", result.stdout)
            self.assertIn("put_atom_coordinates", result.stdout)
            self.assertNotRegex(result.stdout, r"(?m)^\s*put\s*$")

    def test_geometry_listing_does_not_emit_tonto_group_files(self):
        for runner, text in self.runner_text.items():
            with self.subTest(runner=runner):
                geometry = function_body(text, "PUT_GEOM")
                self.assertIn('echo "   put_atom_coordinates"', geometry)
                self.assertNotRegex(geometry, r'echo\s+"\s*put\s*"')

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated H-position-model validation requires bash",
    )
    def test_hydrogen_position_model_resolution(self):
        cases = (
            ({}, "refine", "free", "true"),
            ({"REFHPOS": "false"}, "fixed", "fixed", "false"),
            ({"H_POSITION_MODEL": "refine", "REFHPOS": "false"}, "refine", "free", "true"),
            ({"H_POSITION_MODEL": "fixed", "REFHPOS": "true"}, "fixed", "fixed", "false"),
            ({"H_POSITION_MODEL": "riding", "REFHPOS": "true"}, "riding", "riding", "false"),
        )
        for runner, text in self.runner_text.items():
            definition = (
                "RESOLVE_H_POSITION_MODEL(){\n"
                + function_body(text, "RESOLVE_H_POSITION_MODEL")
            )
            for supplied, model, tonto_model, legacy in cases:
                assignments = "\n".join(
                    f'{name}="{value}"' for name, value in supplied.items()
                )
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + "\n"
                        + assignments
                        + "\nRESOLVE_H_POSITION_MODEL || exit $?\n"
                        + 'printf "%s|%s|%s" "$H_POSITION_MODEL" '
                        + '"$TONTO_H_POSITION_MODEL" "$REFHPOS"\n',
                    ],
                    text=True,
                    capture_output=True,
                    check=True,
                )
                with self.subTest(runner=runner, supplied=supplied):
                    self.assertEqual(
                        result.stdout, f"{model}|{tonto_model}|{legacy}"
                    )

            invalid = subprocess.run(
                [
                    "bash",
                    "-c",
                    definition
                    + '\nH_POSITION_MODEL="unknown"\n'
                    + "RESOLVE_H_POSITION_MODEL\n",
                ],
                text=True,
                capture_output=True,
            )
            with self.subTest(runner=runner, supplied="invalid"):
                self.assertNotEqual(invalid.returncode, 0)
                self.assertIn("H_POSITION_MODEL must be", invalid.stderr)

    def test_tonto_version_uses_supported_long_option(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                self.assertIn(
                    '"$TONTO" --version >> "$JOBNAME.lst"',
                    text,
                )
                self.assertNotRegex(text, r"\$TONTO\s+-v(?:\s|\))")

    def test_final_residual_grid_spacing_uses_existing_tonto_plot_grid(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                helper = function_body(text, "RESIDUAL_DENSITY_GRID")
                self.assertIn('${USESEPARATION:-false}', helper)
                self.assertIn('${SEPARATION:-}', helper)
                self.assertIn('${USEALLPOINTS:-false}', helper)
                self.assertIn('n_all_points= ${PTSX:-10}', helper)
                self.assertIn("plot_grid= {", helper)
                self.assertIn("desired_separation= 0.1 angstrom", helper)
                self.assertIn("plot_format= cell.cube", helper)
                self.assertIn(
                    "RESIDUAL_DENSITY_GRID",
                    function_body(text, "GET_RESIDUALS"),
                )
        self.assertIn(
            "RESIDUAL_DENSITY_GRID",
            function_body(
                self.runner_text["lamaGOET.sh"], "CP2K_FINAL_RESIDUALS"
            ),
        )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated residual-grid test requires bash",
    )
    def test_final_residual_grid_honours_existing_plot_controls(self):
        cases = (
            ({}, "desired_separation= 0.1 angstrom"),
            (
                {"USESEPARATION": "true", "SEPARATION": "0.05"},
                "desired_separation= 0.05 angstrom",
            ),
            (
                {
                    "USEALLPOINTS": "true",
                    "PTSX": "31",
                    "PTSY": "33",
                    "PTSZ": "35",
                },
                "n_all_points= 31 33 35",
            ),
        )
        for runner, text in self.runner_text.items():
            definition = (
                "RESIDUAL_DENSITY_GRID(){\n"
                + function_body(text, "RESIDUAL_DENSITY_GRID")
            )
            for values, expected in cases:
                with self.subTest(
                    runner=runner, values=values
                ), tempfile.TemporaryDirectory() as directory:
                    assignments = "\n".join(
                        f'{key}="{value}"' for key, value in values.items()
                    )
                    script = (
                        definition
                        + "\n"
                        + assignments
                        + "\nRESIDUAL_DENSITY_GRID\ncat stdin\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertIn(expected, result.stdout)

    def test_shelxl_residual_map_is_opt_in_and_archived(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                helper = function_body(text, "APPEND_SHELXL_RESIDUAL_MAP")
                self.assertIn('${SHELXL_RESIDUAL_MAP:-false}', helper)
                self.assertIn("put_shelxl_residual_density", helper)
                residuals = function_body(text, "GET_RESIDUALS")
                self.assertIn("APPEND_SHELXL_RESIDUAL_MAP", residuals)
                self.assertIn("shelxl_residual_density,cell.cube", residuals)
                self.assertRegex(
                    residuals,
                    r'rm -f -- "\$\{JOBNAME\}\.shelxl_residual_density,cell\.cube"\s*'
                    r'rm -f -- "\$\{JOBNAME\}\.anharmonic_pdf_"\*,gaussian\.cube\s*'
                    r'rm -f stdout stde',
                )
                self.assertIn("ARCHIVE_SHELXL_RESIDUAL_MAP", residuals)
                run_script = function_body(text, "run_script")
                self.assertLess(
                    run_script.index("CLEAR_SHELXL_RESIDUAL_ARTIFACTS"),
                    run_script.index('if [ "$POWDER_HAR" = "true" ]'),
                )
                residual_calls = re.findall(
                    r"(?m)^\s*GET_RESIDUALS(?P<tail>[^\n]*)$", run_script
                )
                self.assertTrue(residual_calls)
                self.assertTrue(
                    all("|| exit 1" in tail for tail in residual_calls)
                )
                # Native molecular HAR computes the standard map itself.
                # Its orbitals are only available in the fit process.
                native = function_body(text, "SCF_TO_TONTO")
                self.assertLess(native.index("_lamagoet_native_map_request"),
                                native.index("local _tsf_tonto_rc="))
                self.assertLess(native.index("_lamagoet_native_map_result"),
                                native.index("archive_cov.cif"))
                dispatch = run_script.rsplit('elif [[ "$SCFCALCPROG" == "Tonto" ]]; then', 1)
                self.assertEqual(len(dispatch), 2)
                self.assertNotIn("GET_RESIDUALS", dispatch[1].split('DURATION=$SECONDS', 1)[0])
                for routine in ("SCF_BLOCK_OBSERVED_TONTO", "SCF_BLOCK_REST_TONTO"):
                    block = function_body(text, routine)
                    self.assertLess(block.index("RESIDUAL_DENSITY_GRID"),
                                    block.index("refine_hirshfeld_atoms"))
                crystal_residual = re.search(
                    r'(?s)TONTO_TO_CRYSTAL.*?GET_RESIDUALS \|\| exit 1\s*\n\s*'
                    r'APPEND_FINAL_RESIDUAL_SUMMARY',
                    run_script,
                )
                self.assertIsNotNone(crystal_residual)
        cp2k = function_body(
            self.runner_text["lamaGOET.sh"], "CP2K_FINAL_RESIDUALS"
        )
        self.assertIn("APPEND_SHELXL_RESIDUAL_MAP", cp2k)
        self.assertIn("shelxl_residual_density,cell.cube", cp2k)
        self.assertRegex(
            cp2k,
            r'rm -f -- "\$\{JOBNAME\}\.shelxl_residual_density,cell\.cube"\s*'
            r'rm -f stdout stde',
        )
        self.assertIn("ARCHIVE_SHELXL_RESIDUAL_MAP", cp2k)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated residual-map test requires bash",
    )
    def test_shelxl_residual_map_helper_emits_only_when_enabled(self):
        for runner, text in self.runner_text.items():
            definition = (
                "APPEND_SHELXL_RESIDUAL_MAP(){\n"
                + function_body(text, "APPEND_SHELXL_RESIDUAL_MAP")
            )
            for enabled in ("false", "true"):
                with (
                    self.subTest(runner=runner, enabled=enabled),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    script = (
                        definition
                        + f'\nSHELXL_RESIDUAL_MAP="{enabled}"\n'
                        + "APPEND_SHELXL_RESIDUAL_MAP >> stdin\n"
                        + "cat stdin 2>/dev/null || true\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertEqual(
                    "put_shelxl_residual_density" in result.stdout,
                    enabled == "true",
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated residual-map archive test requires bash",
    )
    def test_shelxl_residual_archive_is_removed_on_disabled_rerun(self):
        for runner, text in self.runner_text.items():
            definition = (
                "ARCHIVE_SHELXL_RESIDUAL_MAP(){\n"
                + function_body(text, "ARCHIVE_SHELXL_RESIDUAL_MAP")
            )
            with (
                self.subTest(runner=runner),
                tempfile.TemporaryDirectory() as directory,
            ):
                script = (
                    definition
                    + '\nprintf current > source.cube\n'
                    + 'printf stale > archive.cube\n'
                    + 'SHELXL_RESIDUAL_MAP="true"\n'
                    + 'ARCHIVE_SHELXL_RESIDUAL_MAP source.cube archive.cube\n'
                    + 'grep -qx current archive.cube\n'
                    + 'SHELXL_RESIDUAL_MAP="false"\n'
                    + 'ARCHIVE_SHELXL_RESIDUAL_MAP source.cube archive.cube\n'
                    + 'test ! -e archive.cube\n'
                )
                subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated residual-map cleanup test requires bash",
    )
    def test_shelxl_residual_artifacts_are_precleaned_before_failed_run(self):
        for runner, text in self.runner_text.items():
            definition = (
                "CLEAR_SHELXL_RESIDUAL_ARTIFACTS(){\n"
                + function_body(text, "CLEAR_SHELXL_RESIDUAL_ARTIFACTS")
            )
            with (
                self.subTest(runner=runner),
                tempfile.TemporaryDirectory() as directory,
            ):
                script = (
                    definition
                    + '\nJOBNAME="same-name"\n'
                    + 'mkdir -p 3.tonto_cycle.same-name '
                    + 'final.CP2K.residuals.same-name\n'
                    + 'printf stale > "same-name.shelxl_residual_density,cell.cube"\n'
                    + 'printf stale > "3.tonto_cycle.same-name/'
                    + '3.same-name.shelxl_residual_density,cell.cube"\n'
                    + 'printf stale > "final.CP2K.residuals.same-name/'
                    + 'same-name.shelxl_residual_density,cell.cube"\n'
                    + 'SHELXL_RESIDUAL_MAP="false"\n'
                    + 'CLEAR_SHELXL_RESIDUAL_ARTIFACTS\n'
                    + 'false || true\n'
                    + 'test ! -e "same-name.shelxl_residual_density,cell.cube"\n'
                    + 'test ! -e "3.tonto_cycle.same-name/'
                    + '3.same-name.shelxl_residual_density,cell.cube"\n'
                    + 'test ! -e "final.CP2K.residuals.same-name/'
                    + 'same-name.shelxl_residual_density,cell.cube"\n'
                )
                subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )

    def test_occ_commands_keep_charge_spin_spherical_and_external_json(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "TONTO_TO_OCC")
                self.assertIn('--basis "$BASISSETG"', body)
                self.assertIn('--charge "$CHARGE"', body)
                self.assertIn('--multiplicity "$MULTIPLICITY"', body)
                self.assertIn("--spherical", body)
                self.assertIn('_lamagoet_prepare_occ_data_path "$SCFCALC_BIN"', body)
                self.assertIn('BASISSETG="./basis_gen.json"', text)
                self.assertIn("external OCC basis file basis_gen.json", text)

    def test_gaussian_and_elmodb_fchk_representation_contracts(self):
        for text in self.runner_text.values():
            # Gaussian FCHK Route is an array whose first line starts with '#'.
            # Stripping it makes Charge the next array line and corrupts the file.
            self.assertNotRegex(text, r"(?m)^\s*sed -i '/\^#/d'.*\.fchk")
            reader = function_body(text, 'READ_GAUSSIAN_FCHK')
            self.assertIn('local reader=read_g09_fchk_file', reader)
            self.assertIn('== OCC ]]; then reader=read_occ_fchk_file', reader)
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                gaussian = function_body(text, "TONTO_TO_GAUSSIAN")
                self.assertIn("6D 10F Fchk", gaussian)
                self.assertIn("cat basis_gen.txt", gaussian)
                elmodb = function_body(text, "READ_ELMO_FCHK")
                self.assertIn("read_elmo_fchk_file", elmodb)

    def test_orca_external_basis_contract_is_native_and_file_checked(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                self.assertIn("%basis", text)
                self.assertIn("external ORCA basis file basis_gen.txt", text)
                self.assertIn("_lamagoet_prepare_orca_external_basis", text)
                self.assertNotRegex(
                    text,
                    r"_lamagoet_prepare_orca_external_basis\s+\+",
                )
                self.assertIn(
                    '${ORCA_EXTERNAL_BASIS_FILE:-basis_gen.txt}',
                    text,
                )
                self.assertNotIn("external $DATA block", text)

    def test_external_crystal_basis_never_becomes_tonto_gen_basis(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "NOT_TONTO_BASIS_SET")
                self.assertIn("CRYSTAL_TONTO_BASIS_NAME", body)
                self.assertIn("${BASISSETT:-STO-3G}", body)
                self.assertRegex(body, r'""\|gen\|external\)')

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated Crystal23/Tonto basis test requires bash",
    )
    def test_external_crystal_basis_writes_named_tonto_reference(self):
        for runner, text in self.runner_text.items():
            definition = (
                '_lower(){ tr "[:upper:]" "[:lower:]" <<< "$1"; }\n'
                "NOT_TONTO_BASIS_SET(){\n"
                + function_body(text, "NOT_TONTO_BASIS_SET")
            )
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                library = Path(directory) / "basis_sets"
                library.mkdir()
                (library / "def2-TZVP").write_text("basis\n", encoding="utf-8")
                script = (
                    definition
                    + '\nSCFCALCPROG="Crystal14"\n'
                    + 'GAUSGEN="true"\n'
                    + 'BASISSETG="gen"\n'
                    + 'BASISSETT="STO-3G"\n'
                    + 'CRYSTAL_TONTO_BASIS_NAME="def2-TZVP"\n'
                    + f'BASISSETDIR="{library}"\n'
                    + "NOT_TONTO_BASIS_SET\n"
                    + "cat stdin\n"
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
            self.assertIn("basis_name= def2-TZVP", result.stdout)
            self.assertNotIn("basis_name= gen", result.stdout)

    def test_periodic_crystal_export_reads_exact_gred_basis_not_gen_sentinel(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "EXPORT_FINAL_PERIODIC_WAVEFUNCTION")
                self.assertIn("lamagoet_tools_cli.py", body)
                self.assertIn("periodic-wavefunction", body)
                self.assertIn("PERIODIC_WAVEFUNCTION_EXPORTER", body)
                self.assertIn("--gred ${JOBNAME}.GRED", body)
                self.assertIn('--overlap-cutoff "${CRYSTAL_LDREMO}e-5"', body)
                self.assertNotIn("--basis-file", body)
                self.assertNotIn('${BASISSETDIR%/}/${BASISSETG}', body)

                finite = function_body(text, "EXPORT_FINAL_FINITE_WAVEFUNCTION")
                self.assertIn("lamagoet_tools_cli.py", finite)
                self.assertIn("finite-wavefunction", finite)
                self.assertIn("FINITE_WAVEFUNCTION_GENERATOR", finite)
                self.assertIn("periodic_file=${JOBNAME}.GRED", finite)
                self.assertIn("CRYSTAL_TONTO_BASIS_NAME", finite)
                self.assertIn('""|gen|external)', finite)
                self.assertIn("GEN/External are input sentinels", finite)

    def test_cp2k_support_tools_default_to_unified_cli_but_keep_overrides(self):
        body = function_body(self.runner_text["lamaGOET.sh"], "TONTO_TO_CP2K")
        self.assertIn("CP2K_CIF_TO_SUBSYS", body)
        self.assertIn("CP2K_TONTO_BRIDGE", body)
        self.assertIn("lamagoet_tools_cli.py", body)
        self.assertIn("converter_command+=(cif-to-cp2k)", body)
        self.assertIn("bridge_command+=(cp2k-xml-bridge)", body)
        self.assertIn('"${converter_command[@]}"', body)
        self.assertIn('"${bridge_command[@]}"', body)

    def test_retained_diamond_46_ao_pair_has_one_crystal_terminator(self):
        example = (
            ROOT
            / "examples"
            / "periodic_xcw"
            / "diamond_core_decontracted_46"
        )
        crystal_records = [
            line.split()
            for line in (example / "crystal23_basis.txt").read_text(
                encoding="utf-8"
            ).splitlines()
            if line.strip() and not line.lstrip().startswith(("#", "!"))
        ]
        self.assertEqual(
            sum(record[:2] == ["99", "0"] for record in crystal_records),
            1,
        )
        self.assertEqual(crystal_records[-1][:2], ["99", "0"])
        sidecar = (example / "core-decontracted-carbon").read_text(
            encoding="utf-8"
        )
        self.assertIn("C:core-decontracted-carbon", sidecar)
        self.assertEqual(sidecar.count("1   s"), 8)

    def test_molecular_xcw_archives_each_lambda_without_optional_endpoint_files(self):
        for runner, text in self.runner_text.items():
            body = function_body(text, "_lamagoet_archive_molecular_xcw")
            self.assertIn(
                "_lamagoet_archive_molecular_xcw || return 1",
                function_body(text, "XCW"),
            )
            if os.name != "posix" or not shutil.which("bash"):
                continue
            for xwr in (False, True):
                for endpoints in (False, True):
                    with self.subTest(runner=runner, xwr=xwr, endpoints=endpoints):
                        with tempfile.TemporaryDirectory() as directory:
                            root = Path(directory)
                            prefix = "case.XCW" if xwr else "case"
                            payloads = {}
                            for lam in ("0.000000", "0.000100"):
                                for suffix in (
                                    "archive.cif", "cartesian.cif2", "fractional.cif1",
                                    "archive.fcf", "olex.fcf", "archive.fco",
                                    "residual_density,cell.cube", "ffn",
                                ):
                                    filename = f"{prefix},lambda={lam}.{suffix}"
                                    payloads[filename] = f"{lam} {suffix}\n"
                                for archive_kind in ("MOs", "MO_energies", "density_mx"):
                                    filename = f"{prefix}.{archive_kind},lambda={lam},r"
                                    payloads[filename] = f"{lam} {archive_kind}\n"
                            for filename, content in payloads.items():
                                (root / filename).write_text(content, encoding="utf-8")
                            (root / "stdin").write_text("input\n", encoding="utf-8")
                            (root / "stdout").write_text("output\n", encoding="utf-8")
                            covariance = (
                                "before\n"
                                "# NOTE: Cartesian 9Nx9N covariance matrix in BOHR units\n"
                                "covariance\n# ===========\nafter\n"
                            )
                            if endpoints:
                                for suffix in ("cartesian.cif2", "fractional.cif1"):
                                    (root / f"{prefix}.{suffix}").write_text(
                                        covariance, encoding="utf-8"
                                    )
                                for suffix in ("archive.cif", "archive.fcf", "olex.fcf", "archive.fco"):
                                    (root / f"{prefix}.{suffix}").write_text(
                                        suffix, encoding="utf-8"
                                    )
                            if xwr:
                                # Do not accidentally archive the preceding HAR endpoint.
                                (root / "case.archive.cif").write_text("stale HAR", encoding="utf-8")
                                (root / "case,lambda=9.000000.archive.cif").write_text(
                                    "unrelated", encoding="utf-8"
                                )
                            other_prefix = "case" if xwr else "case.XCW"
                            other_wavefunction = f"{other_prefix}.MOs,lambda=0.000100,r"
                            (root / other_wavefunction).write_text("unrelated", encoding="utf-8")
                            result = subprocess.run(
                                ["bash", "-c", "archive_fn(){\n" + body
                                 + f'\nJOBNAME="case"\nJ=3\nXWR={str(xwr).lower()}\narchive_fn\n'],
                                cwd=directory, text=True, capture_output=True, check=True,
                            )
                            self.assertEqual(result.stderr, "")
                            archive = root / "3.XCW_cycle.case"
                            for filename, content in payloads.items():
                                self.assertEqual((archive / filename).read_text(encoding="utf-8"), content)
                            self.assertEqual((archive / "3.stdin").read_text(encoding="utf-8"), "input\n")
                            self.assertEqual((archive / "3.stdout").read_text(encoding="utf-8"), "output\n")
                            self.assertFalse((archive / "3.residual_density,cell.cube").exists())
                            self.assertFalse((archive / other_wavefunction).exists())
                            if endpoints:
                                for suffix in ("cartesian.cif2", "fractional.cif1"):
                                    self.assertEqual((root / f"{prefix}.{suffix}").read_text(encoding="utf-8"), covariance)
                                    self.assertEqual((archive / f"3.{prefix}.{suffix}").read_text(encoding="utf-8"), "before\nafter\n")
                                    stem, extension = suffix.rsplit(".", 1)
                                    self.assertEqual((archive / f"3.{prefix}.{stem}_cov.{extension}").read_text(encoding="utf-8"), covariance)
                                for suffix in ("archive.cif", "archive.fcf", "olex.fcf", "archive.fco"):
                                    self.assertEqual((archive / f"3.{prefix}.{suffix}").read_text(encoding="utf-8"), suffix)
                            if xwr:
                                self.assertFalse((archive / "3.case.archive.cif").exists())
                                self.assertFalse((archive / "case,lambda=9.000000.archive.cif").exists())

    def test_molecular_xcw_archive_handles_legacy_endpoint_only(self):
        if os.name != "posix" or not shutil.which("bash"):
            self.skipTest("requires bash")
        for runner, text in self.runner_text.items():
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                for filename in ("stdin", "stdout", "case.archive.cif", "case.residual_density,cell.cube"):
                    (root / filename).write_text(filename, encoding="utf-8")
                result = subprocess.run(
                    ["bash", "-c", "archive_fn(){\n"
                     + function_body(text, "_lamagoet_archive_molecular_xcw")
                     + '\nJOBNAME="case"\nJ=2\nXWR=false\narchive_fn\n'],
                    cwd=directory, text=True, capture_output=True, check=True,
                )
                self.assertEqual(result.stderr, "")
                archive = root / "2.XCW_cycle.case"
                self.assertEqual((archive / "2.case.archive_cov.cif").read_text(encoding="utf-8"), "case.archive.cif")
                self.assertEqual((archive / "2.residual_density,cell.cube").read_text(encoding="utf-8"), "case.residual_density,cell.cube")

    def test_periodic_xcw_input_and_dispatch_are_explicit(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                geometry = function_body(text, "PERIODIC_XCW_PREPARE_INPUT_GEOMETRY")
                self.assertIn('echo "   process_CIF"', geometry)
                self.assertIn('echo "   put_crystal"', geometry)
                self.assertNotIn('echo "   put"', geometry)
                self.assertIn('echo "   write_xtal23_xyz_file"', geometry)
                reference = function_body(
                    text, "PERIODIC_XCW_PREPARE_CRYSTAL_REFERENCE"
                )
                self.assertIn("spacegroup.txt", reference)
                self.assertIn("cry23.bashrc", reference)
                self.assertIn("crystal_utils_dir", reference)
                self.assertIn("command -v runprop23", reference)
                self.assertIn('echo "NEWK"', reference)
                self.assertIn('echo "1 0"', reference)
                self.assertIn('echo "CRYAPI_OUT"', reference)
                self.assertIn("${JOBNAME}.GRED", reference)
                self.assertIn("${JOBNAME}.KRED", reference)
                body = function_body(text, "PERIODIC_XCW")
                self.assertRegex(
                    body,
                    r'CIF="\$xcw_cif"\s+PERIODIC_XCW_PREPARE_INPUT_GEOMETRY',
                )
                self.assertIn("c23_GRED_file_name= ${JOBNAME}.GRED", body)
                self.assertIn("process_cif_and_c23_gred", body)
                self.assertIn("periodic_xcw_KRED_file_name= ${JOBNAME}.KRED", body)
                self.assertIn("prepare_periodic_xcw_reference", body)
                self.assertIn("set_periodic_xcw_density", body)
                self.assertLess(
                    body.index("periodic_xcw_density_radius="),
                    body.index("set_periodic_xcw_density"),
                )
                self.assertIn("prepare_periodic_xcw_ks_grid", body)
                self.assertIn("periodic_xcw_restart=", body)
                self.assertIn("periodic_xcw_write_checkpoint=", body)
                self.assertIn("neutral, closed-shell Crystal23 reference", body)
                self.assertIn("${JOBNAME}.GRED.gz", body)
                self.assertIn("${JOBNAME}.KRED.gz", body)
                self.assertIn('for artifact in "$xcw_job",lambda=*', body)
                self.assertIn('"$xcw_job.periodic_xcw_objective_controls"', body)
                dispatch = function_body(text, "RUN_XWR")
                self.assertIn('${XCW_MODE:-molecular}', dispatch)
                self.assertIn("PERIODIC_XCW", dispatch)
                self.assertIn("XCW", dispatch)

    def test_periodic_xcw_hf_and_pbe0_reference_controls(self):
        expected_scf = {
            "BLYP": (
                "kind= rks",
                "dft_exchange_functional= becke88",
                "dft_correlation_functional= lyp",
            ),
            "PBE": (
                "kind= rks",
                "dft_exchange_functional= pbex",
                "dft_correlation_functional= pbec",
            ),
            "HF": ("kind= rhf",),
            "PBE0": (
                "kind= rks",
                "dft_exchange_functional= pbex",
                "dft_correlation_functional= pbec",
            ),
        }
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                reference = function_body(
                    text, "PERIODIC_XCW_PREPARE_CRYSTAL_REFERENCE"
                )
                self.assertIn("BLYP|PBE|PBE0", reference)
                self.assertIn("HF)", reference)
                self.assertIn("METHOD=rhf", reference)
                periodic = function_body(text, "PERIODIC_XCW")
                self.assertIn("periodic_xcw_exchange_radius=", periodic)
                self.assertIn("PERIODIC_XCW_EXCHANGE_RADIUS:-4", periodic)
                self.assertIn(': "${PERIODIC_XCW_EXCHANGE_RADIUS:=4}"', text)

                if os.name != "posix" or not shutil.which("bash"):
                    continue
                definition = (
                    "_upper(){ printf '%s' \"${1:-}\" | tr 'a-z' 'A-Z'; }\n"
                    "PERIODIC_XCW_SCFDATA(){\n"
                    + function_body(text, "PERIODIC_XCW_SCFDATA")
                )
                for method, expected in expected_scf.items():
                    with self.subTest(runner=name, method=method):
                        with tempfile.TemporaryDirectory() as directory:
                            result = subprocess.run(
                                [
                                    "bash",
                                    "-c",
                                    definition
                                    + f'\nPERIODIC_XCW_REFERENCE_DFT="{method}"\n'
                                    + ": > stdin\n"
                                    + "PERIODIC_XCW_SCFDATA\n"
                                    + "cat stdin\n",
                                ],
                                cwd=directory,
                                text=True,
                                capture_output=True,
                                check=True,
                            )
                        for line in expected:
                            self.assertIn(line, result.stdout)
                        if method == "HF":
                            self.assertNotIn("dft_exchange_functional", result.stdout)
                            self.assertNotIn("dft_correlation_functional", result.stdout)

    def test_crystal_har_uses_compact_gred_and_cp2k_keeps_legacy_xml(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                support = function_body(text, "CRYSTAL_GRED_IMPORT_SUPPORTED")
                self.assertIn("LAMAGOET_CRYSTAL_DENSITY_INTERFACE", support)
                self.assertNotIn('MULTIPLICITY', support)
                self.assertNotIn('METHOD', support)
                self.assertIn('no automatic fallback', support)
                proatom = function_body(
                    text, "CRYSTAL_GRED_TONTO_PROATOM_BASIS"
                )
                self.assertIn("basis_directory= $BASISSETDIR", proatom)
                self.assertIn("slaterbasis_name= $slater_name", proatom)
                self.assertNotIn('echo "   basis_name=', proatom)
                crystal = function_body(text, "READ_CRYSTAL_WFN")
                self.assertIn("if CRYSTAL_GRED_IMPORT_SUPPORTED", crystal)
                self.assertIn("CRYSTAL_GRED_TONTO_PROATOM_BASIS", crystal)
                self.assertIn("c23_GRED_file_name= ${JOBNAME}.GRED", crystal)
                self.assertIn("process_cif_and_c23_gred", crystal)
                self.assertIn("c23_XML_file_name= ${JOBNAME}.XML", crystal)
                self.assertIn("process_cif_and_c23_xml", crystal)
                if "CP2K_TONTO_PERIODIC_SETUP()" in text:
                    cp2k = function_body(text, "CP2K_TONTO_PERIODIC_SETUP")
                    self.assertIn("CP2K_DENSITY_INTERFACE", cp2k)
                    self.assertIn("process_cif_and_cp2k_native", cp2k)
                    self.assertIn("c23_xml_file_name= $CP2K_PERIODIC_XML", cp2k)
                    self.assertIn("process_cif_and_c23_xml", cp2k)
                retention = function_body(text, "CRYSTAL_XML_RETENTION_ENABLED")
                self.assertIn("LAMAGOET_KEEP_CRYSTAL_XML", retention)
                self.assertIn("! CRYSTAL_GRED_IMPORT_SUPPORTED", retention)
                artifact = function_body(text, "CRYSTAL_DENSITY_ARTIFACT_READY")
                self.assertIn("if CRYSTAL_GRED_IMPORT_SUPPORTED", artifact)
                self.assertIn("${JOBNAME}.GRED", artifact)
                self.assertIn("${JOBNAME}.XML", artifact)
                crystal_cycle = function_body(text, "TONTO_TO_CRYSTAL")
                self.assertIn("CRYSTAL_DENSITY_ARTIFACT_READY", crystal_cycle)
                self.assertIn(
                    "did not produce ${JOBNAME}.XML for the legacy XML density interface",
                    crystal_cycle,
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "Crystal23 artifact-selection test requires bash",
    )
    def test_crystal_har_requires_the_selected_density_artifact(self):
        cases = (
            ("gred", "density.GRED", "ready"),
            ("gred", "density.XML", "missing"),
            ("xml", "density.XML", "ready"),
            ("xml", "density.GRED", "missing"),
        )
        for runner, text in self.runner_text.items():
            definitions = (
                '_lower(){ tr "[:upper:]" "[:lower:]" <<< "$1"; }\n'
                "CRYSTAL_GRED_IMPORT_SUPPORTED(){\n"
                + function_body(text, "CRYSTAL_GRED_IMPORT_SUPPORTED")
                + "CRYSTAL_DENSITY_ARTIFACT_READY(){\n"
                + function_body(text, "CRYSTAL_DENSITY_ARTIFACT_READY")
            )
            for interface, artifact, expected in cases:
                with self.subTest(
                    runner=runner, interface=interface, artifact=artifact
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definitions
                        + "METHOD=BLYP\n"
                        + "JOBNAME=density\n"
                        + "MULTIPLICITY=1\n"
                        + f"LAMAGOET_CRYSTAL_DENSITY_INTERFACE={interface!r}\n"
                        + f"mkdir -p {str(Path(artifact).parent)!r}\n"
                        + f"printf artifact > {artifact!r}\n"
                        + "if CRYSTAL_DENSITY_ARTIFACT_READY; then "
                        + "echo ready; else echo missing; fi\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertEqual(result.stdout.strip(), expected)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated Crystal23 interface-selection test requires bash",
    )
    def test_crystal_har_interface_honors_explicit_selection_for_all_spins(self):
        cases = (
            ({"METHOD": "BLYP", "MULTIPLICITY": "1"}, "GRED"),
            ({"METHOD": "UHF", "MULTIPLICITY": "1"}, "GRED"),
            ({"METHOD": "BLYP", "MULTIPLICITY": "3"}, "GRED"),
            (
                {
                    "METHOD": "BLYP",
                    "MULTIPLICITY": "1",
                    "LAMAGOET_CRYSTAL_DENSITY_INTERFACE": "xml",
                },
                "XML",
            ),
        )
        for runner, text in self.runner_text.items():
            definitions = (
                '_lower(){ tr "[:upper:]" "[:lower:]" <<< "$1"; }\n'
                "CRYSTAL_GRED_IMPORT_SUPPORTED(){\n"
                + function_body(text, "CRYSTAL_GRED_IMPORT_SUPPORTED")
                + "CRYSTAL_GRED_TONTO_PROATOM_BASIS(){\n"
                + function_body(text, "CRYSTAL_GRED_TONTO_PROATOM_BASIS")
                + "READ_CRYSTAL_WFN(){\n"
                + function_body(text, "READ_CRYSTAL_WFN")
            )
            for environment, expected in cases:
                with self.subTest(runner=runner, environment=environment):
                    with tempfile.TemporaryDirectory() as directory:
                        assignments = "".join(
                            f"{key}={value!r}\n" for key, value in environment.items()
                        )
                        script = (
                            definitions
                            + assignments
                            + "JOBNAME=test_job\n"
                            + "READ_CRYSTAL_WFN\n"
                            + "cat stdin\n"
                        )
                        result = subprocess.run(
                            ["bash", "-c", script],
                            cwd=directory,
                            text=True,
                            capture_output=True,
                            check=True,
                        )
                    self.assertIn(f"process_cif_and_c23_{expected.lower()}", result.stdout)
                    other = "XML" if expected == "GRED" else "GRED"
                    self.assertNotIn(
                        f"process_cif_and_c23_{other.lower()}", result.stdout
                    )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated periodic-XCW input test requires bash",
    )
    def test_periodic_xcw_grid_has_validated_extreme_minimum(self):
        for runner, text in self.runner_text.items():
            definition = (
                "_lower(){ tr '[:upper:]' '[:lower:]' <<< \"$1\"; }\n"
                "PERIODIC_XCW_BECKE_GRID(){\n"
                + function_body(text, "PERIODIC_XCW_BECKE_GRID")
            )
            for requested, expected in (
                ("low", "extreme"),
                ("extreme", "extreme"),
                ("best", "best"),
            ):
                with self.subTest(
                    runner=runner, requested=requested
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definition
                        + f'\nACCURACY="{requested}"\n'
                        + 'JOBNAME="grid-test"\n'
                        + "PERIODIC_XCW_BECKE_GRID\n"
                        + "cat stdin\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertIn(f"accuracy= {expected}", result.stdout)
                self.assertIn("basis_function_cutoff= 1.0e-16", result.stdout)
                if requested == "low":
                    self.assertIn("promotes Becke accuracy", result.stderr)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated periodic-XCW custom-basis test requires bash",
    )
    def test_periodic_xcw_custom_basis_pair_is_exact_and_additive(self):
        for runner, text in self.runner_text.items():
            definition = (
                "PERIODIC_XCW_PREPARE_CUSTOM_BASIS(){\n"
                + function_body(text, "PERIODIC_XCW_PREPARE_CUSTOM_BASIS")
                + "\nPERIODIC_XCW_WRITE_TONTO_BASIS(){\n"
                + function_body(text, "PERIODIC_XCW_WRITE_TONTO_BASIS")
            )
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                work = Path(directory)
                library = work / "library"
                library.mkdir()
                (library / "Thakkar").write_text("atomic references\n")
                crystal = work / "crystal-basis.txt"
                crystal.write_text(
                    "6 2\n0 0 1 2.0 1.0\n1.0 1.0\n99 0\n",
                    encoding="utf-8",
                )
                sidecar = work / "core-decontracted-carbon"
                sidecar.write_text("exact Tonto sidecar\n", encoding="utf-8")
                script = (
                    definition
                    + f'\nBASISSETDIR="{library}"\n'
                    + f'PERIODIC_XCW_CRYSTAL_BASIS_FILE="{crystal}"\n'
                    + f'PERIODIC_XCW_TONTO_BASIS_FILE="{sidecar}"\n'
                    + 'PERIODIC_XCW_TONTO_BASIS_NAME="core-decontracted-carbon"\n'
                    + 'JOBNAME="paired"\n'
                    + "PERIODIC_XCW_PREPARE_CUSTOM_BASIS\n"
                    + "PERIODIC_XCW_WRITE_TONTO_BASIS\n"
                    + "cat stdin\n"
                    + 'test -s "periodic_xcw_basis_sets.paired/Thakkar"\n'
                    + 'test -s "periodic_xcw_basis_sets.paired/core-decontracted-carbon"\n'
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                generated = (work / "stdin").read_text(encoding="utf-8")
                self.assertIn("basis_name= core-decontracted-carbon", generated)
                self.assertIn("periodic_xcw_basis_sets.paired", generated)
                self.assertIn("custom basis pair", result.stdout)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated periodic-XCW custom-basis test requires bash",
    )
    def test_periodic_xcw_rejects_nonfinal_or_repeated_crystal_terminator(self):
        for runner, text in self.runner_text.items():
            definition = (
                "PERIODIC_XCW_PREPARE_CUSTOM_BASIS(){\n"
                + function_body(text, "PERIODIC_XCW_PREPARE_CUSTOM_BASIS")
            )
            for contents in (
                "6 1\n99 0\nEND\n",
                "6 1\n99 0\n7 1\n99 0\n",
            ):
                with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                    work = Path(directory)
                    library = work / "library"
                    library.mkdir()
                    crystal = work / "bad-crystal-basis.txt"
                    crystal.write_text(contents, encoding="utf-8")
                    sidecar = work / "basis-sidecar"
                    sidecar.write_text("sidecar\n", encoding="utf-8")
                    script = (
                        definition
                        + f'\nBASISSETDIR="{library}"\n'
                        + f'PERIODIC_XCW_CRYSTAL_BASIS_FILE="{crystal}"\n'
                        + f'PERIODIC_XCW_TONTO_BASIS_FILE="{sidecar}"\n'
                        + 'PERIODIC_XCW_TONTO_BASIS_NAME="basis-sidecar"\n'
                        + 'JOBNAME="bad"\n'
                        + "PERIODIC_XCW_PREPARE_CUSTOM_BASIS\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("exactly one final '99 0'", result.stderr)

    def test_cp2k_xwr_enters_periodic_xcw_only(self):
        text = self.runner_text["lamaGOET.sh"]
        validation = function_body(text, "CP2K_VALIDATE_LAMAGOET_MODE")
        self.assertNotIn("PLOT_TONTO XWR", validation)
        self.assertIn("CP2K XWR requires XCW_MODE=periodic", validation)
        cp2k_har = function_body(text, "CP2K_RUN_HAR")
        self.assertIn("Periodic CP2K HAR finished", cp2k_har)
        self.assertIn("RUN_XWR || return 1", cp2k_har)

    def test_extinction_selection_reaches_iam_and_har_inputs(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name, block="IAM"):
                iam = function_body(text, "TONTO_IAM_BLOCK")
                self.assertIn("WRITE_EXTINCTION_OPTIONS", iam)
                self.assertNotIn("optimise_extinction= false", iam)
            with self.subTest(runner=name, block="HAR"):
                har = function_body(text, "CRYSTAL_BLOCK")
                self.assertIn("WRITE_EXTINCTION_OPTIONS", har)
                self.assertNotIn("optimise_extinction= false", har)
            with self.subTest(runner=name, block="model options"):
                options = function_body(text, "WRITE_EXTINCTION_OPTIONS")
                self.assertIn('refine_extinction= ${EXTI:-no}', options)
                self.assertIn(
                    'extinction_model= ${EXTINCTION_MODEL:-zachariasen}',
                    options,
                )
                self.assertIn(
                    'extinction_type= ${EXTINCTION_TYPE:-type-1}', options
                )
                self.assertIn(
                    "extinction_distribution= "
                    "${EXTINCTION_DISTRIBUTION:-gaussian}",
                    options,
                )
                self.assertIn(
                    "extinction_anisotropic= "
                    "${EXTINCTION_ANISOTROPIC:-false}",
                    options,
                )
                self.assertIn(
                    "extinction_mean_path_mm= "
                    "${EXTINCTION_MEAN_PATH_MM:-0.3}",
                    options,
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated extinction input test requires bash",
    )
    def test_generated_extinction_model_options(self):
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_EXTINCTION_OPTIONS(){\n"
                + function_body(text, "WRITE_EXTINCTION_OPTIONS")
            )
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                script = (
                    definition
                    + '\nEXTI="yes"\n'
                    + 'EXTINCTION_MODEL="becker-coppens"\n'
                    + 'EXTINCTION_TYPE="mixed"\n'
                    + 'EXTINCTION_DISTRIBUTION="lorentzian"\n'
                    + 'EXTINCTION_ANISOTROPIC="true"\n'
                    + 'EXTINCTION_MEAN_PATH_MM="0.425"\n'
                    + "WRITE_EXTINCTION_OPTIONS\ncat stdin\n"
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
            generated = result.stdout
            self.assertIn("refine_extinction= yes", generated)
            self.assertIn("extinction_model= becker-coppens", generated)
            self.assertIn("extinction_type= mixed", generated)
            self.assertIn("extinction_distribution= lorentzian", generated)
            self.assertIn("extinction_anisotropic= true", generated)
            self.assertIn("extinction_mean_path_mm= 0.425", generated)

    def test_lambda_half_reaches_iam_and_har_inputs_only(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                self.assertIn(
                    "WRITE_LAMBDA_HALF_OPTIONS",
                    function_body(text, "TONTO_IAM_BLOCK"),
                )
                self.assertIn(
                    "WRITE_LAMBDA_HALF_OPTIONS",
                    function_body(text, "CRYSTAL_BLOCK"),
                )
                # Tonto refuses the correction for X-ray constrained
                # wavefunctions, so the periodic XCW input must not get it.
                self.assertNotIn(
                    "WRITE_LAMBDA_HALF_OPTIONS",
                    function_body(text, "PERIODIC_XCW_CRYSTAL_BLOCK"),
                )
                self.assertIn(
                    "LAMBDA_HALF_DISPERSION_COEF || return",
                    function_body(text, "DISPERSION_COEF"),
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated lambda/2 input test requires bash",
    )
    def test_generated_lambda_half_options(self):
        cases = (
            ("false", "yes", "", False, False, 0),
            ("true", "no", "", True, False, 0),
            ("true", "yes", "Na 0.01 0.006 O 0.003 0.001", True, True, 0),
            ("true", "yes", "", True, False, 2),
        )
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_LAMBDA_HALF_OPTIONS(){\n"
                + function_body(text, "WRITE_LAMBDA_HALF_OPTIONS")
                + "LAMBDA_HALF_DISPERSION_COEF(){\n"
                + function_body(text, "LAMBDA_HALF_DISPERSION_COEF")
            )
            for enabled, disp, coefficients, options, table, code in cases:
                with self.subTest(
                    runner=runner, enabled=enabled, disp=disp, table=table
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definition
                        + f'\nLAMBDA_HALF="{enabled}"\n'
                        + 'LAMBDA_HALF_START="0.005"\n'
                        + f'DISP="{disp}"\n'
                        + f'LAMBDA_HALF_DISPERSION_COEFFICIENTS="{coefficients}"\n'
                        + "touch stdin\n"
                        + "WRITE_LAMBDA_HALF_OPTIONS\n"
                        + "LAMBDA_HALF_DISPERSION_COEF; status=$?\n"
                        + "cat stdin\n"
                        + "exit $status\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                    )
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(
                    "refine_lambda_half= true" in result.stdout, options
                )
                self.assertEqual(
                    "lambda_half_fraction= 0.005" in result.stdout, options
                )
                self.assertEqual(
                    "lambda_half_dispersion= {" in result.stdout,
                    table,
                )
                if table:
                    self.assertIn(coefficients, result.stdout)

    def test_weighting_selection_reaches_every_xray_data_block(self):
        for name, text in self.runner_text.items():
            for function in (
                "TONTO_IAM_BLOCK",
                "CRYSTAL_BLOCK",
                "PERIODIC_XCW_CRYSTAL_BLOCK",
            ):
                with self.subTest(runner=name, function=function):
                    body = function_body(text, function)
                    self.assertIn("WRITE_TONTO_WEIGHTING_OPTIONS", body)
                    self.assertIn("WRITE_TONTO_CUTOFF_OPTION", body)
                    self.assertEqual(
                        body.count("WRITE_OMIT_REFLECTIONS_OPTION"),
                        body.count("WRITE_TONTO_CUTOFF_OPTION"),
                    )
            with self.subTest(runner=name, function="weighting options"):
                options = function_body(text, "WRITE_TONTO_WEIGHTING_OPTIONS")
                self.assertIn('${TONTO_REFINEMENT_TARGET:-f}', options)
                self.assertIn("least_squares_target= f2", options)
                self.assertIn('${TONTO_WEIGHTING_SCHEME:-sigma}', options)
                self.assertIn("weighting_scheme= shelxl", options)
                for letter in "abcdef":
                    self.assertIn(f"shelxl_weight_{letter}=", options)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated omit-reflections test requires bash",
    )
    def test_omit_reflections_keyword(self):
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_OMIT_REFLECTIONS_OPTION(){\n"
                + function_body(text, "WRITE_OMIT_REFLECTIONS_OPTION")
            )
            cases = (
                ("", ""),
                ("   ", ""),
                ("5 5 1", "omit_reflections= { 5 5 1 }"),
                ("5 5 1\n0 16 -4\n", "omit_reflections= { 5 5 1 0 16 -4 }"),
                ("5,5,1; 0 16 -4", "omit_reflections= { 5 5 1 0 16 -4 }"),
            )
            for value, expected in cases:
                with (
                    self.subTest(runner=runner, value=value),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    result = subprocess.run(
                        [
                            "bash",
                            "-c",
                            definition
                            + "\nOMIT_REFLECTIONS=$'"
                            + value.replace("\n", "\\n")
                            + "'\n"
                            + "WRITE_OMIT_REFLECTIONS_OPTION\n"
                            + "cat stdin 2>/dev/null || true\n",
                        ],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                if expected:
                    self.assertEqual(result.stdout.strip(), expected)
                else:
                    self.assertNotIn("omit_reflections", result.stdout)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated cutoff-input test requires bash",
    )
    def test_cutoff_keyword_tracks_target_and_shelxl_keeps_all_data(self):
        for runner, text in self.runner_text.items():
            definition = (
                '_lower(){ printf "%s" "$1" | tr "[:upper:]" "[:lower:]"; }\n'
                + "WRITE_TONTO_CUTOFF_OPTION(){\n"
                + function_body(text, "WRITE_TONTO_CUTOFF_OPTION")
            )
            cases = (
                ("f", "sigma", "4", "f_sigma_cutoff= 4"),
                ("f2", "sigma", "3", "i_sigma_cutoff= 3"),
                ("f2", "shelxl", "4", ""),
                ("f", "sigma", "0", ""),
            )
            for target, scheme, cutoff, expected in cases:
                with (
                    self.subTest(
                        runner=runner,
                        target=target,
                        scheme=scheme,
                        cutoff=cutoff,
                    ),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    result = subprocess.run(
                        [
                            "bash",
                            "-c",
                            definition
                            + f'\nTONTO_REFINEMENT_TARGET="{target}"\n'
                            + f'TONTO_WEIGHTING_SCHEME="{scheme}"\n'
                            + f'FCUT="{cutoff}"\n'
                            + "WRITE_TONTO_CUTOFF_OPTION\n"
                            + "cat stdin 2>/dev/null || true\n",
                        ],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                if expected:
                    self.assertIn(expected, result.stdout)
                else:
                    self.assertNotIn("_sigma_cutoff=", result.stdout)

    def test_flack_selection_reaches_every_xray_data_block(self):
        for name, text in self.runner_text.items():
            for function in (
                "TONTO_IAM_BLOCK",
                "CRYSTAL_BLOCK",
                "PERIODIC_XCW_CRYSTAL_BLOCK",
            ):
                with self.subTest(runner=name, function=function):
                    body = function_body(text, function)
                    self.assertIn("WRITE_FLACK_OPTIONS", body)
            with self.subTest(runner=name, function="flack options"):
                options = function_body(text, "WRITE_FLACK_OPTIONS")
                self.assertIn("${CALCULATE_FLACK_PARAMETER:-false}", options)
                self.assertIn("calculate_flack_parameter= true", options)

    def test_solver_selection_reaches_every_xray_data_block(self):
        for name, text in self.runner_text.items():
            for function in (
                "TONTO_IAM_BLOCK",
                "CRYSTAL_BLOCK",
                "PERIODIC_XCW_CRYSTAL_BLOCK",
            ):
                with self.subTest(runner=name, function=function):
                    body = function_body(text, function)
                    self.assertIn("WRITE_TONTO_SOLVER_OPTIONS", body)
            with self.subTest(runner=name, function="solver options"):
                options = function_body(text, "WRITE_TONTO_SOLVER_OPTIONS")
                self.assertIn(
                    '${TONTO_LEAST_SQUARES_SOLVER:-gauss-newton}', options
                )
                self.assertIn("least_squares_solver= shelxl-damped", options)
                self.assertIn("shelxl_damp= ${SHELXL_DAMP:-0.7}", options)
                self.assertIn("shelxl_limse= ${SHELXL_LIMSE:-15}", options)
                self.assertIn(
                    "least_squares_solver= levenberg-marquardt", options
                )
                self.assertIn(
                    "lm_initial_lambda= ${LM_INITIAL_LAMBDA:-1.0E-3}",
                    options,
                )
                self.assertIn("lm_lambda_up= ${LM_LAMBDA_UP:-10}", options)
                self.assertIn(
                    "lm_lambda_down= ${LM_LAMBDA_DOWN:-0.1}", options
                )
                self.assertIn("lm_max_trials= ${LM_MAX_TRIALS:-8}", options)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated solver-input test requires bash",
    )
    def test_generated_solver_options_preserve_gauss_newton_default(self):
        for runner, text in self.runner_text.items():
            definition = (
                '_lower(){ printf "%s" "$1" | tr "[:upper:]" "[:lower:]"; }\n'
                + "WRITE_TONTO_SOLVER_OPTIONS(){\n"
                + function_body(text, "WRITE_TONTO_SOLVER_OPTIONS")
            )
            cases = (
                ("gauss-newton", (), False),
                ("gauss-newton-direct", ("least_squares_solver= gauss-newton-direct",), True),
                (
                    "shelxl-damped",
                    (
                        "least_squares_solver= shelxl-damped",
                        "shelxl_damp= 1.25",
                        "shelxl_limse= 8",
                    ),
                    True,
                ),
                (
                    "levenberg-marquardt",
                    (
                        "least_squares_solver= levenberg-marquardt",
                        "lm_initial_lambda= 2.5E-4",
                        "lm_lambda_up= 12",
                        "lm_lambda_down= 0.2",
                        "lm_max_trials= 17",
                    ),
                    True,
                ),
            )
            for solver, expected, emits_solver in cases:
                with (
                    self.subTest(runner=runner, solver=solver),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    script = (
                        definition
                        + f'\nTONTO_LEAST_SQUARES_SOLVER="{solver}"\n'
                        + 'SHELXL_DAMP="1.25"\n'
                        + 'SHELXL_LIMSE="8"\n'
                        + 'LM_INITIAL_LAMBDA="2.5E-4"\n'
                        + 'LM_LAMBDA_UP="12"\n'
                        + 'LM_LAMBDA_DOWN="0.2"\n'
                        + 'LM_MAX_TRIALS="17"\n'
                        + "WRITE_TONTO_SOLVER_OPTIONS\n"
                        + "cat stdin 2>/dev/null || true\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertEqual(
                    "least_squares_solver=" in result.stdout, emits_solver
                )
                for line in expected:
                    self.assertIn(line, result.stdout)

            with tempfile.TemporaryDirectory() as directory:
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + '\nTONTO_LEAST_SQUARES_SOLVER="not-a-solver"\n'
                        + "WRITE_TONTO_SOLVER_OPTIONS\n",
                    ],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=False,
                )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unsupported TONTO_LEAST_SQUARES_SOLVER", result.stderr)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "anharmonic solver-normalization test requires bash",
    )
    def test_anharmonic_default_uses_guarded_solver_in_both_runners(self):
        for runner, text in self.runner_text.items():
            definition = (
                '_lower(){ printf "%s" "$1" | tr "[:upper:]" "[:lower:]"; }\n'
                + "NORMALISE_ANHARMONIC_SOLVER_OPTIONS(){\n"
                + function_body(text, "NORMALISE_ANHARMONIC_SOLVER_OPTIONS")
                + "WRITE_TONTO_SOLVER_OPTIONS(){\n"
                + function_body(text, "WRITE_TONTO_SOLVER_OPTIONS")
            )
            with (
                self.subTest(runner=runner, solver="legacy default"),
                tempfile.TemporaryDirectory() as directory,
            ):
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + '\nREFANHARM="true"\n'
                        + 'IAMTONTO="true"\n'
                        + 'REFHADP="true"\n'
                        + 'HADP="no"\n'
                        + 'TONTO_LEAST_SQUARES_SOLVER="gauss-newton"\n'
                        + 'LM_MAX_TRIALS="8"\n'
                        + 'MAXLSCYCLE="30"\n'
                        + "NORMALISE_ANHARMONIC_SOLVER_OPTIONS\n"
                        + 'printf "effective=%s,%s,%s\\n" '
                        + '"$TONTO_LEAST_SQUARES_SOLVER" '
                        + '"$LM_MAX_TRIALS" "$MAXLSCYCLE"\n'
                        + "WRITE_TONTO_SOLVER_OPTIONS\n"
                        + "cat stdin\n",
                    ],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
            self.assertIn(
                "effective=levenberg-marquardt,20,200", result.stdout
            )
            self.assertIn(
                "anisotropic H ADPs are normally poorly determined in the requested Tonto IAM stage",
                result.stderr,
            )
            self.assertIn(
                "least_squares_solver= levenberg-marquardt", result.stdout
            )
            self.assertIn("lm_max_trials= 20", result.stdout)

            with (
                self.subTest(runner=runner, solver="explicit fixed damping"),
                tempfile.TemporaryDirectory() as directory,
            ):
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + '\nREFANHARM="true"\n'
                        + 'TONTO_LEAST_SQUARES_SOLVER="shelxl-damped"\n'
                        + 'LM_MAX_TRIALS="8"\n'
                        + 'MAXLSCYCLE="30"\n'
                        + "NORMALISE_ANHARMONIC_SOLVER_OPTIONS\n"
                        + 'printf "effective=%s,%s,%s\\n" '
                        + '"$TONTO_LEAST_SQUARES_SOLVER" '
                        + '"$LM_MAX_TRIALS" "$MAXLSCYCLE"\n',
                    ],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
            self.assertIn("effective=shelxl-damped,8,30", result.stdout)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated weighting-input test requires bash",
    )
    def test_generated_weighting_options_preserve_sigma_default(self):
        for runner, text in self.runner_text.items():
            definition = (
                '_lower(){ printf "%s" "$1" | tr "[:upper:]" "[:lower:]"; }\n'
                + "WRITE_TONTO_WEIGHTING_OPTIONS(){\n"
                + function_body(text, "WRITE_TONTO_WEIGHTING_OPTIONS")
            )
            cases = (
                ("f", "sigma", (), False, False),
                (
                    "f2",
                    "sigma",
                    ("least_squares_target= f2",),
                    False,
                    True,
                ),
                (
                    "f2",
                    "shelxl",
                    (
                        "least_squares_target= f2",
                        "weighting_scheme= shelxl",
                        "shelxl_weight_a= 0.0388",
                        "shelxl_weight_b= 0.1881",
                        "shelxl_weight_c= 0.25",
                        "shelxl_weight_d= -0.5",
                        "shelxl_weight_e= 1.25",
                        "shelxl_weight_f= 0.75",
                    ),
                    True,
                    True,
                ),
            )
            for target, scheme, expected, emits_weighting, emits_target in cases:
                with (
                    self.subTest(runner=runner, target=target, scheme=scheme),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    script = (
                        definition
                        + f'\nTONTO_REFINEMENT_TARGET="{target}"\n'
                        + f'\nTONTO_WEIGHTING_SCHEME="{scheme}"\n'
                        + 'SHELXL_WEIGHT_A="0.0388"\n'
                        + 'SHELXL_WEIGHT_B="0.1881"\n'
                        + 'SHELXL_WEIGHT_C="0.25"\n'
                        + 'SHELXL_WEIGHT_D="-0.5"\n'
                        + 'SHELXL_WEIGHT_E="1.25"\n'
                        + 'SHELXL_WEIGHT_F="0.75"\n'
                        + "WRITE_TONTO_WEIGHTING_OPTIONS\n"
                        + "cat stdin 2>/dev/null || true\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertEqual(
                    "weighting_scheme=" in result.stdout, emits_weighting
                )
                self.assertEqual(
                    "least_squares_target=" in result.stdout, emits_target
                )
                for line in expected:
                    self.assertIn(line, result.stdout)

            with tempfile.TemporaryDirectory() as directory:
                result = subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + '\nTONTO_REFINEMENT_TARGET="f"\n'
                        + 'TONTO_WEIGHTING_SCHEME="shelxl"\n'
                        + "WRITE_TONTO_WEIGHTING_OPTIONS\n",
                    ],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=False,
                )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("requires TONTO_REFINEMENT_TARGET=f2", result.stderr)

    def test_crystal_partition_selection_was_not_replaced_by_scf_input(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "CRYSTAL_BLOCK")
                self.assertIn("WRITE_DENSITY_PARTITION_MODEL", body)
                self.assertIn("partition_model= oc-hirshfeld", body)
                partition = function_body(
                    text, "WRITE_DENSITY_PARTITION_MODEL"
                )
                self.assertNotIn("dft_exchange_functional", partition)
                self.assertIn(
                    'stockholder_model= ${STOCKHOLDER_MODEL:-cluster}',
                    partition,
                )

    def test_observed_density_controls_are_tonto_only(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "WRITE_DENSITY_PARTITION_MODEL")
                periodic_guard = body.index(
                    'if [[ "$SCFCALCPROG" != "Tonto" ]]'
                )
                periodic_return = body.index("return 0", periodic_guard)
                observed = body.index("partition_model= oc-observed")
                self.assertLess(periodic_return, observed)
                self.assertIn("partition_model= oc-crystal23", body)
                self.assertIn("partition_model= oc-hirshfeld", body)
                self.assertIn("partition_model= oc-observed", body)
                self.assertIn(
                    "observed_density_shrinkage= "
                    "${OBSERVED_DENSITY_SHRINKAGE:-0.5}",
                    body,
                )
                self.assertIn(
                    "observed_density_min_TF= ${OBSERVED_DENSITY_MIN_TF:-0.1}",
                    body,
                )
                self.assertIn(
                    "observed_zero_phase_sign= ${OBSERVED_ZERO_PHASE_SIGN:-0}",
                    body,
                )
                self.assertIn(
                    "observed_density_reconstruct= "
                    "${OBSERVED_DENSITY_RECONSTRUCTION:-constrained}",
                    body,
                )
                self.assertIn(
                    "observed_density_motion_model= "
                    "${OBSERVED_DENSITY_MOTION_MODEL:-static}",
                    body,
                )
                self.assertIn(
                    "observed_density_prior= "
                    "${OBSERVED_DENSITY_PRIOR_STRENGTH:-0.0}",
                    body,
                )
                self.assertIn(
                    "observed_density_smoothness= "
                    "${OBSERVED_DENSITY_SMOOTHNESS:-0.01}",
                    body,
                )
                self.assertIn(
                    "observed_density_step= "
                    "${OBSERVED_DENSITY_STEP_SIZE:-0.25}",
                    body,
                )
                self.assertIn(
                    "observed_density_max_iter= "
                    "${OBSERVED_DENSITY_MAX_ITERATIONS:-12}",
                    body,
                )
                crystal = function_body(text, "CRYSTAL_BLOCK")
                self.assertIn(
                    "r_free_percentage= "
                    "${OBSERVED_DENSITY_R_FREE_PERCENTAGE:-10}",
                    crystal,
                )
                self.assertRegex(
                    crystal,
                    r'if \[\[[^\n]*SCFCALCPROG[^\n]*"Tonto"[^\n]*\]\]; then\s+'
                    r'WRITE_DENSITY_PARTITION_MODEL',
                )

    def test_observed_density_uses_atomic_references_without_molecular_scf(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                observed = function_body(text, "SCF_BLOCK_OBSERVED_TONTO")
                self.assertIn("BECKE_GRID", observed)
                self.assertIn('echo "   scfdata= {" >> stdin', observed)
                self.assertIn(
                    'echo "   refine_hirshfeld_atoms" >> stdin',
                    observed,
                )
                self.assertNotIn('echo "   scf" >> stdin', observed)

                dispatcher = function_body(text, "SCF_TO_TONTO")
                self.assertIn(
                    "if TONTO_OBSERVED_DENSITY_INPUT; then",
                    dispatcher,
                )
                self.assertGreaterEqual(
                    dispatcher.count("if ! TONTO_IAM_ONLY_INPUT; then"),
                    2,
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated observed-density input test requires bash",
    )
    def test_generated_observed_density_reference_block_has_no_scf_command(self):
        for runner, text in self.runner_text.items():
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                definition = (
                    "BECKE_GRID(){\n"
                    + function_body(text, "BECKE_GRID")
                    + "\nSCF_BLOCK_OBSERVED_TONTO(){\n"
                    + function_body(text, "SCF_BLOCK_OBSERVED_TONTO")
                )
                script = (
                    definition
                    + '\nACCURACY="extreme"\n'
                    + 'BECKEPRUNINGSCHEME="none"\n'
                    + 'LINEDEP=""\n'
                    + 'XCWONLY="false"\n'
                    + 'PLOT_TONTO="false"\n'
                    + 'POWDER_HAR="false"\n'
                    + "SCF_BLOCK_OBSERVED_TONTO\n"
                    + "cat stdin\n"
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )
                generated = result.stdout
                self.assertIn("accuracy= extreme", generated)
                self.assertEqual(generated.count("scfdata="), 1)
                self.assertIn("refine_hirshfeld_atoms", generated)
                self.assertNotIn(
                    "scf",
                    [line.strip() for line in generated.splitlines()],
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated partition input test requires bash",
    )
    def test_generated_partition_input_respects_scf_program(self):
        cases = (
            ("Tonto", "oc-observed", "partition_model= oc-observed"),
            ("Tonto", "oc-crystal23", "partition_model= oc-hirshfeld"),
            ("Crystal14", "oc-observed", "partition_model= oc-crystal23"),
            ("CP2K", "oc-observed", "partition_model= oc-crystal23"),
        )
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_DENSITY_PARTITION_MODEL(){\n"
                + function_body(text, "WRITE_DENSITY_PARTITION_MODEL")
            )
            for program, selected, expected in cases:
                with self.subTest(
                    runner=runner, program=program, partition_model=selected
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definition
                        + f'\nSCFCALCPROG="{program}"\n'
                        + f'PARTITION_MODEL="{selected}"\n'
                        + 'STOCKHOLDER_MODEL="periodic"\n'
                        + 'OBSERVED_DENSITY_RECONSTRUCTION="legacy"\n'
                        + 'OUTPUT_HIRSHFELD_ATOM_CUBES="true"\n'
                        + 'HIRSHFELD_ATOM_CUBE_LABEL="N1"\n'
                        + 'OBSERVED_DENSITY_SHRINKAGE="0.35"\n'
                        + 'OBSERVED_DENSITY_MIN_TF="0.025"\n'
                        + 'OBSERVED_ZERO_PHASE_SIGN="-1"\n'
                        + "WRITE_DENSITY_PARTITION_MODEL\n"
                        + "cat stdin\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertIn(expected, result.stdout)
                self.assertIn(
                    "output_Hirshfeld_atom_cubes= true", result.stdout
                )
                self.assertIn(
                    "Hirshfeld_atom_cube_label= N1", result.stdout
                )
                if program == "Tonto" and selected == "oc-observed":
                    self.assertIn("observed_density_shrinkage= 0.35", result.stdout)
                    self.assertIn(
                        "observed_density_motion_model= static", result.stdout
                    )
                    self.assertIn("stockholder_model= periodic", result.stdout)
                    self.assertNotIn("partition_model= oc-crystal23", result.stdout)
                elif program != "Tonto":
                    self.assertIn("stockholder_model= periodic", result.stdout)
                    self.assertNotIn("partition_model= oc-observed", result.stdout)
                    self.assertNotIn("observed_density_shrinkage", result.stdout)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated periodic Hirshfeld-I input test requires bash",
    )
    def test_generated_periodic_hirshfeld_i_controls_and_scope(self):
        for runner, text in self.runner_text.items():
            definition = (
                "WRITE_HIRSHFELD_I_OPTIONS(){\n"
                + function_body(text, "WRITE_HIRSHFELD_I_OPTIONS")
                + "\nWRITE_DENSITY_PARTITION_MODEL(){\n"
                + function_body(text, "WRITE_DENSITY_PARTITION_MODEL")
            )
            for program in ("Crystal14", "CP2K"):
                with self.subTest(
                    runner=runner, program=program
                ), tempfile.TemporaryDirectory() as directory:
                    script = (
                        definition
                        + f'\nSCFCALCPROG="{program}"\n'
                        + 'JOBNAME="hi-test"\n'
                        + 'STOCKHOLDER_MODEL="periodic-hi"\n'
                        + 'HIRSHFELD_I_MAX_ITERATIONS="80"\n'
                        + 'HIRSHFELD_I_CHARGE_TOLERANCE="2.5E-7"\n'
                        + 'HIRSHFELD_I_MIXING="0.35"\n'
                        + "WRITE_DENSITY_PARTITION_MODEL\n"
                        + "cat stdin\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                self.assertIn("stockholder_model= periodic-hi", result.stdout)
                self.assertIn("hirshfeld_i_max_iterations= 80", result.stdout)
                self.assertIn(
                    "hirshfeld_i_charge_tolerance= 2.5E-7", result.stdout
                )
                self.assertIn("hirshfeld_i_mixing= 0.35", result.stdout)

            with self.subTest(
                runner=runner, program="Tonto-observed"
            ), tempfile.TemporaryDirectory() as directory:
                script = (
                    definition
                    + '\nSCFCALCPROG="Tonto"\n'
                    + 'JOBNAME="hi-test"\n'
                    + 'PARTITION_MODEL="oc-observed"\n'
                    + 'STOCKHOLDER_MODEL="periodic-hi"\n'
                    + "WRITE_DENSITY_PARTITION_MODEL\n"
                )
                result = subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=False,
                )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(
                "supported only for imported Crystal23 or CP2K periodic densities",
                result.stderr,
            )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "generated observed-density validation test requires bash",
    )
    def test_dynamic_observed_density_runner_validation(self):
        valid = {
            "SCFCALCPROG": "Tonto",
            "PARTITION_MODEL": "oc-observed",
            "OBSERVED_DENSITY_RECONSTRUCTION": "constrained",
            "OBSERVED_DENSITY_MOTION_MODEL": "dynamic",
            "POSADP": "false",
            "POSONLY": "true",
            "ADPSONLY": "false",
            "H_POSITION_MODEL": "fixed",
            "REFHPOS": "false",
            "REFUISO": "false",
            "REFHADP": "false",
            "HADP": "no",
            "REFANHARM": "false",
            "THIRDORD": "false",
            "FOURTHORD": "false",
        }
        invalid_overrides = (
            {"OBSERVED_DENSITY_MOTION_MODEL": "unknown"},
            {"SCFCALCPROG": "Gaussian"},
            {"PARTITION_MODEL": "oc-hirshfeld"},
            {"OBSERVED_DENSITY_RECONSTRUCTION": "legacy"},
            {"POSONLY": "false"},
            {"POSADP": "true"},
            {"ADPSONLY": "true"},
            {"H_POSITION_MODEL": "refine"},
            {"REFUISO": "true"},
            {"REFHADP": "true"},
            {"HADP": "yes"},
            {"REFANHARM": "true"},
            {"THIRDORD": "true"},
            {"FOURTHORD": "true"},
        )
        for runner, text in self.runner_text.items():
            definition = (
                "TONTO_OBSERVED_DENSITY_INPUT(){\n"
                + function_body(text, "TONTO_OBSERVED_DENSITY_INPUT")
                + "\nRESOLVE_H_POSITION_MODEL(){\n"
                + function_body(text, "RESOLVE_H_POSITION_MODEL")
                + "\nVALIDATE_OBSERVED_DENSITY_MOTION_MODEL(){\n"
                + function_body(text, "VALIDATE_OBSERVED_DENSITY_MOTION_MODEL")
            )

            def run_validation(values):
                assignments = "\n".join(
                    f'{name}="{value}"' for name, value in values.items()
                )
                return subprocess.run(
                    [
                        "bash",
                        "-c",
                        definition
                        + "\n"
                        + assignments
                        + "\nRESOLVE_H_POSITION_MODEL || exit $?\n"
                        + "VALIDATE_OBSERVED_DENSITY_MOTION_MODEL\n",
                    ],
                    text=True,
                    capture_output=True,
                )

            with self.subTest(runner=runner, case="valid dynamic"):
                self.assertEqual(run_validation(valid).returncode, 0)
            with self.subTest(runner=runner, case="default static"):
                static = dict(valid)
                static.pop("OBSERVED_DENSITY_MOTION_MODEL")
                static["H_POSITION_MODEL"] = "refine"
                static["POSONLY"] = "false"
                static["POSADP"] = "true"
                static["REFHPOS"] = "true"
                static["REFHADP"] = "true"
                static["HADP"] = "yes"
                self.assertEqual(run_validation(static).returncode, 0)
            for override in invalid_overrides:
                case = dict(valid)
                case.update(override)
                with self.subTest(runner=runner, invalid=override):
                    self.assertNotEqual(run_validation(case).returncode, 0)

    def test_orca_inputs_request_the_selected_processor_count(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                self.assertGreaterEqual(text.count("%pal nprocs $NUMPROC end"), 2)

    def test_final_residual_function_does_not_write_unrefined_cif_statistics(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                body = function_body(text, "GET_RESIDUALS")
                self.assertNotIn('echo "   put_cif"', body)
                self.assertIn("put_minmax_residual_density", body)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "final Cartesian CIF selection test requires bash",
    )
    def test_final_wavefunction_exports_use_the_exact_external_scf_geometry(self):
        """Do not round final coordinates through the fractional CIF.

        The wavefunction from external cycle I was evaluated at the Cartesian
        coordinates emitted by Tonto cycle J.  The final residual/export input
        must therefore reload J's Cartesian CIF; its fractional counterpart is
        deliberately formatted to crystallographic precision and can change S
        while retaining C and the MO energies from the external calculation.
        """
        for runner, text in self.runner_text.items():
            helper = function_body(text, "PROCESS_FINAL_REFINED_CIF")
            residuals = function_body(text, "GET_RESIDUALS")
            with self.subTest(runner=runner):
                self.assertIn("PROCESS_FINAL_REFINED_CIF", residuals)
                self.assertNotIn("\n\t\tPROCESS_CIF\n", residuals)
                self.assertIn(".cartesian.cif2", helper)
                self.assertNotIn(".fractional.cif1", helper)

                definition = (
                    "PROCESS_CIF(){ printf 'fallback\\n' >> stdin; }\n"
                    "PROCESS_FINAL_REFINED_CIF(){\n" + helper
                )
                with tempfile.TemporaryDirectory() as directory:
                    cycle = Path(directory) / "9.tonto_cycle.job"
                    cycle.mkdir()
                    (cycle / "9.job.cartesian.cif2").write_text(
                        "data_job\n", encoding="utf-8"
                    )
                    script = (
                        definition
                        + '\ncd "$1"\n'
                        + 'SCFCALCPROG="Gaussian"\n'
                        + 'POWDER_HAR="false"\nJ=9\nJOBNAME="job"\n'
                        + ': > stdin\nPROCESS_FINAL_REFINED_CIF\ncat stdin\n'
                    )
                    result = subprocess.run(
                        ["bash", "-c", script, "bash", directory],
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    self.assertIn(
                        "file_name= 9.tonto_cycle.job/9.job.cartesian.cif2",
                        result.stdout,
                    )
                    self.assertNotIn("fallback", result.stdout)

    def test_known_option_name_mismatches_are_absent(self):
        for name, text in self.runner_text.items():
            with self.subTest(runner=name):
                active = "\n".join(
                    line for line in text.splitlines() if not line.lstrip().startswith("#")
                )
                self.assertNotRegex(active, r"\$USE_NOSPHERA2\b")
                self.assertNotRegex(active, r"\$POWDERHAR\b")
                self.assertNotIn('[[ "POWDER_HAR"', active)
                self.assertNotIn('$SCFCALCPROG" == "ORCA"', active)

    def test_cp2k_rebuilds_atom_mapping_before_every_fit(self):
        text = self.runner_text["lamaGOET.sh"]
        body = function_body(text, "SCF_TO_TONTO")
        start = body.index("periodic Hirshfeld fit")
        cp2k = body[start : start + 1200]
        self.assertLess(cp2k.index("phar_defragment"), cp2k.index("ha_fit"))
        self.assertIn("CP2K_ASSERT_TONTO_FIT", text)

    def test_cluster_cp2k_dispatches_to_monolithic_runner(self):
        text = self.runner_text["RUN_lamaGOET_release.sh"]
        self.assertIn('if [[ "${SCFCALCPROG:-}" == "CP2K" ]]', text)
        self.assertIn('exec bash "$LAMAGOET_MONOLITHIC" --run-job-options', text)



    def test_cycle_report_is_enabled_for_each_external_backend(self):
        programs = ("Gaussian", "Orca", "OCC", "Crystal14", "elmodb")
        for runner, text in self.runner_text.items():
            report = function_body(text, "REPORT_TONTO_HAR_CYCLE")
            cycle = function_body(text, "SCF_TO_TONTO")
            self.assertIn("REPORT_TONTO_HAR_CYCLE", cycle)
            definition = "REPORT_TONTO_HAR_CYCLE(){\n" + report
            for program in programs:
                with self.subTest(runner=runner, program=program):
                    script = (
                        definition
                        + f'\nSCFCALCPROG="{program}"\n'
                        + 'J=3\nMAXSHIFT=0.027620\n'
                        + "REPORT_TONTO_HAR_CYCLE\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    self.assertEqual(
                        result.stdout,
                        "Tonto HAR cycle 3 complete: "
                        "maximum shift/esd = 0.027620\n",
                    )
            for program in ("CP2K", "Tonto"):
                with self.subTest(runner=runner, program=program):
                    script = (
                        definition
                        + f'\nSCFCALCPROG="{program}"\n'
                        + 'J=3\nMAXSHIFT=0.027620\n'
                        + "REPORT_TONTO_HAR_CYCLE\n"
                    )
                    result = subprocess.run(
                        ["bash", "-c", script],
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    self.assertEqual(result.stdout, "")

    def test_fit_table_summary_handles_signed_legacy_and_current_tables(self):
        cases = (
            (
                "legacy",
                "     1     1.800000  0.010000  0.020000   -3.200000   -0.040000   H1 pz      13       6\n"
                "     2     1.100000  0.009000  0.018000    0.100000    0.002000    N Uxx     13       6\n"
                "Rigid-atom fit results\n",
                ("2", "1.100000", "1.100000", "0.009000", "0.018000", "3.2", "H1", "pz", "13", "6"),
            ),
            (
                "current",
                "  4  2  1.500000  1.100000  0.009000  0.018000  -4.200000  -0.050000  H1 Uzz  13  6\n"
                "Structure refinement results\n",
                ("2", "1.500000", "1.100000", "0.009000", "0.018000", "4.2", "H1", "Uzz", "13", "6"),
            ),
        )
        for runner, text in self.runner_text.items():
            definition = "FIT_TABLE_SUMMARY(){\n" + function_body(
                text, "FIT_TABLE_SUMMARY"
            )
            for layout, sample, expected in cases:
                with self.subTest(runner=runner, layout=layout), tempfile.TemporaryDirectory() as directory:
                    Path(directory, "stdout").write_text(sample, encoding="utf-8")
                    result = subprocess.run(
                        ["bash", "-c", definition + "\nFIT_TABLE_SUMMARY\n"],
                        cwd=directory,
                        text=True,
                        capture_output=True,
                        check=True,
                    )
                    self.assertEqual(tuple(result.stdout.rstrip("\n").split("\t")), expected)

    def test_cp2k_output_is_routed_to_terminal_and_lst_as_requested(self):
        text = self.runner_text["lamaGOET.sh"]
        prepare = function_body(text, "TONTO_TO_CP2K")
        capture_row = function_body(text, "CP2K_CAPTURE_FIT_ROW")
        fit_row = function_body(text, "CP2K_WRITE_FIT_ROW")
        residuals = function_body(text, "CP2K_FINAL_RESIDUALS")
        run = function_body(text, "CP2K_RUN_HAR")

        self.assertIn(
            '_cp2k_log_detail "Preparing periodic geometry for CP2K cycle number',
            prepare,
        )
        self.assertIn(
            '_cp2k_log_detail "Captured Tonto fit cycle',
            capture_row,
        )
        self.assertIn(
            '_cp2k_log_detail "Recorded Tonto fit cycle',
            fit_row,
        )
        self.assertNotIn("# CP2K rows:", fit_row)
        self.assertNotIn("tee -a", residuals)
        self.assertIn("APPEND_FINAL_RESIDUAL_SUMMARY || return 1", residuals)

        starting = function_body(text, "CP2K_APPEND_STARTING_GEOMETRY")
        self.assertIn("Starting Geometry", starting)
        self.assertNotIn("Wall-clock time taken for job/", residuals)
        self.assertLess(
            run.index("CP2K_APPEND_STARTING_GEOMETRY"),
            run.index("SCF_TO_TONTO"),
        )
        self.assertLess(
            run.index("APPEND_FINAL_FIT_SUMMARY"),
            run.index("CP2K_FINAL_RESIDUALS"),
        )
        self.assertLess(
            run.index("CP2K_CAPTURE_FIT_ROW"),
            run.index("CP2K_WRITE_FIT_ROW"),
        )
        self.assertGreaterEqual(run.count('CP2K_WRITE_FIT_ROW "$I"'), 2)

    def test_cp2k_fit_row_uses_the_following_final_geometry_energy(self):
        text = self.runner_text["lamaGOET.sh"]
        definitions = (
            "CP2K_CAPTURE_FIT_ROW(){\n"
            + function_body(text, "CP2K_CAPTURE_FIT_ROW")
            + "CP2K_WRITE_FIT_ROW(){\n"
            + function_body(text, "CP2K_WRITE_FIT_ROW")
        )
        sample = (
            "Begin rigid-atom fit\n"
            "     1     1.800000  0.010000  0.020000   -3.200000   -0.040000   H1 pz      13       6\n"
            "     2     1.100000  0.009000  0.018000    0.100000    0.002000    N Uxx     13       6\n"
            "Rigid-atom fit results\n"
        )
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "stdout").write_text(sample, encoding="utf-8")
            script = definitions + r'''
_cp2k_log_detail() { :; }
_cp2k_error() { printf '%s\n' "$*" >&2; }
JOBNAME=job
J=4
I=8
CP2K_CAPTURE_FIT_ROW "$I"
[[ ! -e job.lst ]]
I=9
CP2K_LAST_ENERGY=-10.250000000000
CP2K_LAST_RMSD=0.0000001
DE=-0.125000000000
CP2K_WRITE_FIT_ROW "$I"
[[ "$CP2K_FIT_ROW_PENDING" == false ]]
cat job.lst
'''
            result = subprocess.run(
                ["bash", "-c", script],
                cwd=directory,
                text=True,
                capture_output=True,
                check=True,
            )
        fields = result.stdout.split()
        self.assertEqual(fields[0], "4")
        self.assertEqual(fields[11], "-10.250000000000")
        self.assertEqual(fields[13], "-0.125000000000")


class IamResultsInSummaryTest(unittest.TestCase):
    """The IAM refinement must reach <job>.lst, not just stdout.

    Tonto heads the starting refinement "IAM refinement" and the Hirshfeld
    atom refinement "Structure refinement results".  Only the latter used to
    be copied into the summary, so a job started from a Tonto IAM lost the
    very numbers it was started for.
    """

    def test_both_runners_append_the_iam_block(self):
        for runner in RUNNERS:
            text = Path(runner).read_text(encoding="utf-8")
            with self.subTest(runner=runner):
                self.assertIn('stdout --fit --iam --map optional', text)
                self.assertIn('APPEND_FINAL_FIT_SUMMARY --map optional', text)
                self.assertNotIn('/^Structure refinement results/ && !b', text)
                self.assertNotIn('/^Residual density data/{b=NR}', text)

    def test_molecular_joint_fit_requests_native_ranking(self):
        # With no explicit output flags the ha_fit path can leave only a
        # fitted CIF, which contains no final worst-reflection table.
        block = function_body((Path(__file__).resolve().parents[1] / "lamaGOET.sh").read_text(), "CRYSTAL_BLOCK")
        branch = block.split('|| "${_joint_positive_har:-false}" == true ]]; then', 1)[1].split("fi\n", 1)[0]
        self.assertIn("show_fit_output= TRUE", branch)
        self.assertIn("show_fit_results= TRUE", branch)

    def test_summary_blocks_do_not_use_unguarded_heading_extraction(self):
        """Result-block extraction must not fall back to the whole stdout.

        Supported Tonto versions use either "Rigid-atom fit results" or
        "Structure refinement results". An unguarded extraction keyed to the
        other layout can copy the whole stdout into the summary instead of one
        result block.
        """
        for runner in RUNNERS:
            text = Path(runner).read_text(encoding="utf-8")
            live = [
                line
                for line in text.splitlines()
                if "/^Rigid-atom fit results/{b=NR}/^Wall-clock" in line
                and not line.lstrip().startswith("#")
            ]
            with self.subTest(runner=runner):
                self.assertEqual(
                    live,
                    [],
                    f"{runner} extracts a result block on a heading Tonto no "
                    f"longer writes: {live[:1]}",
                )


class FinalWavefunctionExportTest(unittest.TestCase):
    """Final orbital files must be requested only from canonical MO models."""

    def test_both_runners_request_and_validate_all_three_exports(self):
        for runner in RUNNERS:
            text = runner.read_text(encoding="utf-8")
            with self.subTest(runner=runner.name):
                append = function_body(text, "APPEND_FINAL_WAVEFUNCTION_EXPORTS")
                self.assertIn("put_nbo_file_47", append)
                self.assertIn("write_aim2000_wfn_file", append)
                self.assertIn("write_full_wfx_file", append)

                residuals = function_body(text, "GET_RESIDUALS")
                self.assertIn("TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE", residuals)
                self.assertIn("APPEND_FINAL_WAVEFUNCTION_EXPORTS", residuals)
                self.assertIn('"$JOBNAME.47"', residuals)
                self.assertIn('"$JOBNAME.wfn"', residuals)
                self.assertIn('"$JOBNAME.wfx"', residuals)
                self.assertIn('[[ ! -s "$wavefunction_artifact" ]]', residuals)

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "wavefunction export classification test requires bash",
    )
    def test_export_classification_distinguishes_molecular_and_periodic_models(self):
        for runner, text in self.runner_text().items():
            definitions = (
                "TONTO_OBSERVED_DENSITY_INPUT(){\n"
                + function_body(text, "TONTO_OBSERVED_DENSITY_INPUT")
                + "TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE(){\n"
                + function_body(text, "TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE")
            )
            script = definitions + r'''
check() {
    SCFCALCPROG=$1
    PARTITION_MODEL=$2
    if TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE; then
        printf '%s:%s=yes\n' "$SCFCALCPROG" "$PARTITION_MODEL"
    else
        printf '%s:%s=no\n' "$SCFCALCPROG" "$PARTITION_MODEL"
    fi
}
check Gaussian oc-hirshfeld
check Orca oc-hirshfeld
check OCC oc-hirshfeld
check elmodb oc-hirshfeld
check Tonto oc-hirshfeld
check Tonto oc-observed
check CP2K periodic
check Crystal14 periodic
'''
            result = subprocess.run(
                ["bash", "-c", script],
                text=True,
                capture_output=True,
                check=True,
            )
            with self.subTest(runner=runner):
                self.assertEqual(
                    result.stdout.splitlines(),
                    [
                        "Gaussian:oc-hirshfeld=yes",
                        "Orca:oc-hirshfeld=yes",
                        "OCC:oc-hirshfeld=yes",
                        "elmodb:oc-hirshfeld=no",
                        "Tonto:oc-hirshfeld=yes",
                        "Tonto:oc-observed=no",
                        "CP2K:periodic=no",
                        "Crystal14:periodic=no",
                    ],
                )

    @unittest.skipUnless(
        os.name == "posix" and shutil.which("bash"),
        "Hirshfeld cube archive test requires bash",
    )
    def test_hirshfeld_atom_cubes_are_archived_per_tonto_cycle(self):
        for runner, text in self.runner_text().items():
            definition = (
                "_lamagoet_archive_hirshfeld_atom_cubes(){\n"
                + function_body(text, "_lamagoet_archive_hirshfeld_atom_cubes")
            )
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as directory:
                script = definition + r'''
OUTPUT_HIRSHFELD_ATOM_CUBES=true
JOBNAME=my_job
J=3
printf 'cube' > my_job.Hirshfeld_atom_density_cycle_0_N1,cell.cube
printf 'prior' > my_job.Hirshfeld_atom_IAM_prior_cycle_0_N1,cell.cube
printf 'residual' > my_job.Hirshfeld_atom_observed_residual_cycle_0_N1,cell.cube
printf 'table' > my_job.Hirshfeld_atom_observed_FF_correction_cycle_0_N1.dat
_lamagoet_archive_hirshfeld_atom_cubes
test -s 3.tonto_cycle.my_job/3.Hirshfeld_atom_density_cycle_0_N1,cell.cube
test -s 3.tonto_cycle.my_job/3.Hirshfeld_atom_IAM_prior_cycle_0_N1,cell.cube
test -s 3.tonto_cycle.my_job/3.Hirshfeld_atom_observed_residual_cycle_0_N1,cell.cube
test -s 3.tonto_cycle.my_job/3.Hirshfeld_atom_observed_FF_correction_cycle_0_N1.dat
'''
                subprocess.run(
                    ["bash", "-c", script],
                    cwd=directory,
                    text=True,
                    capture_output=True,
                    check=True,
                )

    @staticmethod
    def runner_text():
        return {
            path.name: path.read_text(encoding="utf-8") for path in RUNNERS
        }



if __name__ == "__main__":
    unittest.main()
