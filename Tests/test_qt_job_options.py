#!/usr/bin/env python3
from pathlib import Path
import re
import tempfile
import unittest

from lamagoet_qt.job_options import (
    cp2k_basis_names,
    load_job_options,
    save_job_options,
)
from lamagoet_qt.options_schema import OPTION_DEFAULTS


ORIGINAL_GUI_VARIABLES = set(
    """ACCURACY ADDNUCINTER ADPSONLY ANHARMATOMS ATAIL ATOMLIST
    ATOMUISOLIST BASISSETDIR BASISSETDIRXCW BASISSETG BASISSETT
    BASISSETTXCW BECKEPRUNINGSCHEME BHBOND CENTERATOM CHARGE CHBOND CIF
    COMPLETESTRUCT CONVTOL CONVTOLE DEFDEN DEFRAG DEFRAGEXPL DEFRAGNETW
    DEFRAGXCW DENS DFTXCPOT DISP ELMOLIB EXPLICITMOL EXPLRADIUS EXTI EXTRAKEY
    FCUT FOURTHORD FRTAIL GAMESS GAUSGEN GAUSSEMPDISP GAUSSREL HADP HKL
    IAMTONTO INITADP INITADPFILE JANAEXE JOBNAME LAMBDAINITIAL LAMBDAMAX
    LAMBDASTEP LAPL LINEDEP MANUALRESIDUE MAXCYCLE MAXLSCYCLE MAXPHARCYCLE
    MAXXTALCYCLE MEM METHOD METHODXCW MINCORCOEF MULTIPLICITY NEGLAPL
    NHBOND NSA2ACC NSSBOND NTAIL NUMPROC NUMPROCTONTO OHBOND ONF ONF2
    ONLYIAMTONTO PLOT_ANGS PLOT_TONTO POSADP POSONLY POWDER_HAR PROMOL PTSX
    PTSY PTSZ REFANHARM REFHADP REFHPOS REFNOTHING REFUISO RESDENS
    SCCHARGES SCCHARGESXCW SCCRADIUS SCCRADIUSXCW SCDIPOLES SCFCALC_BIN
    SEPARATION SHRINKA SHRINKB SSBONDATOMS SUPERCON THIRDORD TONTO
    USEALLPOINTS USEBECKE USECENTER USEEQUIV USEGAMESS USEHMSYM
    USEGUESS USENOSPHERA2 USESEPARATION WAVE WIDTHX WIDTHY WIDTHZ WRITEHEADER XAXIS
    XCWONLY XHALONG XWR YAXIS""".split()
)


class JobOptionsTest(unittest.TestCase):
    def test_cp2k_basis_aliases_come_from_selected_file(self):
        fixture = Path(__file__).resolve().parent / "cp2k_basis_sample"
        self.assertEqual(
            cp2k_basis_names(fixture),
            [
                "aug-SZV-MOLOPT-ae-SR",
                "aug-SZV-MOLOPT-ae-SR-q1",
                "DZVP-MOLOPT-GTH",
                "DZVP-MOLOPT-GTH-q4",
            ],
        )

    def test_missing_file_defaults_to_gaussian(self):
        with tempfile.TemporaryDirectory() as directory:
            values = load_job_options(Path(directory) / "missing.txt")
        self.assertEqual(values["SCFCALCPROG"], "Gaussian")
        self.assertEqual(values["SCFCALC_BIN"], "g09")
        self.assertEqual(values["TONTO"], "tonto")
        self.assertEqual(values["CP2K_DENSITY_INTERFACE"], "native")
        self.assertEqual(values["LAMAGOET_CRYSTAL_DENSITY_INTERFACE"], "gred")
        self.assertEqual(values["CRYSTAL_LDREMO"], "")
        self.assertEqual(values["CRYSTAL_TOLINTEG"], "auto")
        self.assertEqual(values["CRYSTAL_TOLDEE"], "7")
        self.assertEqual(values["CRYSTAL_PARALLEL_BIN"], "")
        self.assertEqual(values["BIPOSIZE"], "")
        self.assertEqual(values["ILASIZE"], "")
        self.assertEqual(values["ACCURACY"], "extreme")
        self.assertEqual(values["PLOT_TONTO"], "false")
        self.assertEqual(values["SHELXL_RESIDUAL_MAP"], "false")
        self.assertEqual(values["EXTI"], "no")
        self.assertEqual(values["EXTINCTION_MODEL"], "zachariasen")
        self.assertEqual(values["EXTINCTION_TYPE"], "type-1")
        self.assertEqual(values["EXTINCTION_DISTRIBUTION"], "gaussian")
        self.assertEqual(values["EXTINCTION_ANISOTROPIC"], "false")
        self.assertEqual(values["EXTINCTION_MEAN_PATH_MM"], "0.3")
        self.assertEqual(values["LAMBDA_HALF"], "false")
        self.assertEqual(values["LAMBDA_HALF_START"], "0.0")
        self.assertEqual(values["LAMBDA_HALF_DISPERSION_COEFFICIENTS"], "")
        self.assertEqual(values["OMIT_REFLECTIONS"], "")
        self.assertEqual(values["CALCULATE_FLACK_PARAMETER"], "false")
        self.assertEqual(values["H_POSITION_MODEL"], "refine")
        self.assertEqual(values["REFHPOS"], "true")
        self.assertEqual(values["TONTO_REFINEMENT_TARGET"], "f")
        self.assertEqual(values["TONTO_WEIGHTING_SCHEME"], "sigma")
        self.assertEqual(values["TONTO_LEAST_SQUARES_SOLVER"], "gauss-newton")
        self.assertEqual(values["SHELXL_DAMP"], "0.7")
        self.assertEqual(values["SHELXL_LIMSE"], "15")
        self.assertEqual(values["LM_INITIAL_LAMBDA"], "1.0E-3")
        self.assertEqual(values["LM_LAMBDA_UP"], "10")
        self.assertEqual(values["LM_LAMBDA_DOWN"], "0.1")
        self.assertEqual(values["LM_MAX_TRIALS"], "8")
        self.assertEqual(values["SHELXL_WEIGHT_A"], "0.1")
        for letter in "BCDE":
            self.assertEqual(values[f"SHELXL_WEIGHT_{letter}"], "0.0")
        self.assertEqual(values["SHELXL_WEIGHT_F"], "0.3333333333333333")
        self.assertEqual(values["PARTITION_MODEL"], "oc-hirshfeld")
        self.assertEqual(values["STOCKHOLDER_MODEL"], "cluster")
        self.assertEqual(values["HIRSHFELD_I_MAX_ITERATIONS"], "50")
        self.assertEqual(values["HIRSHFELD_I_CHARGE_TOLERANCE"], "5.0E-4")
        self.assertEqual(values["HIRSHFELD_I_MIXING"], "0.5")
        self.assertEqual(values["OUTPUT_HIRSHFELD_ATOM_CUBES"], "false")
        self.assertEqual(values["HIRSHFELD_ATOM_CUBE_LABEL"], "")
        self.assertEqual(values["OBSERVED_DENSITY_SHRINKAGE"], "0.5")
        self.assertEqual(values["OBSERVED_DENSITY_MIN_TF"], "0.1")
        self.assertEqual(
            values["OBSERVED_DENSITY_RECONSTRUCTION"], "constrained"
        )
        self.assertEqual(values["OBSERVED_DENSITY_MOTION_MODEL"], "static")
        self.assertEqual(values["OBSERVED_DENSITY_R_FREE_PERCENTAGE"], "10")
        self.assertEqual(values["OBSERVED_DENSITY_PRIOR_STRENGTH"], "0.0")
        self.assertEqual(values["OBSERVED_DENSITY_SMOOTHNESS"], "0.01")
        self.assertEqual(values["OBSERVED_DENSITY_STEP_SIZE"], "0.25")
        self.assertEqual(values["OBSERVED_DENSITY_MAX_ITERATIONS"], "12")
        self.assertEqual(values["OBSERVED_ZERO_PHASE_SIGN"], "0")
        self.assertEqual(values["MERGCODE"], "2")
        self.assertEqual(values["XCW_MODE"], "molecular")
        self.assertEqual(values["PERIODIC_XCW_REFERENCE_DFT"], "BLYP")
        self.assertEqual(
            values["PERIODIC_XCW_REFERENCE_BASIS"], "POB-TZVP-REV2"
        )
        self.assertEqual(values["PERIODIC_XCW_CRYSTAL_BASIS_FILE"], "")
        self.assertEqual(values["PERIODIC_XCW_TONTO_BASIS_FILE"], "")
        self.assertEqual(values["PERIODIC_XCW_TONTO_BASIS_NAME"], "")
        self.assertEqual(values["PERIODIC_XCW_GRID"], "24 24 24")
        self.assertEqual(values["PERIODIC_XCW_EXCHANGE_RADIUS"], "4")
        self.assertEqual(values["PERIODIC_XCW_R_FREE_PERCENTAGE"], "10")
        self.assertEqual(values["PERIODIC_XCW_RESTART"], "false")
        self.assertEqual(values["PERIODIC_XCW_WRITE_CHECKPOINT"], "true")

    def test_schema_contains_every_original_gtkdialog_variable(self):
        self.assertFalse(ORIGINAL_GUI_VARIABLES - set(OPTION_DEFAULTS))

    def test_schema_tracks_current_embedded_gui_values(self):
        text = (Path(__file__).resolve().parents[1] / "lamaGOET.sh").read_text(
            encoding="utf-8"
        )
        variables = set(
            re.findall(r"<variable>\s*([A-Z][A-Z0-9_]*)\s*</variable>", text)
        )
        ui_only = {
            "BASIS_DIRECTORY_OPTIONS",
            "CP2K_SETTINGS_FRAME",
            "ELMODB_OPTIONS",
            "EXTERNAL_BASIS_OPTIONS",
            "INITADP_OPTIONS",
            "LEGACY_SCF_OPTIONS",
            "METHOD_OPTIONS",
            "TONTO_BASIS_OPTIONS",
        }
        self.assertFalse(variables - set(OPTION_DEFAULTS) - ui_only)

    def test_saved_options_are_complete_and_alphabetical(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(path, {"SCFCALCPROG": "Tonto", "TONTO": "/opt/tonto"})
            names = [line.split("=", 1)[0] for line in path.read_text().splitlines()]
        self.assertEqual(names, sorted(names))
        self.assertTrue(ORIGINAL_GUI_VARIABLES <= set(names))

    def test_selected_program_gets_its_own_executable(self):
        cases = {
            "Gaussian": ("GAUSSIAN_BIN", "/apps/g16"),
            "Orca": ("ORCA_BIN", "/apps/orca"),
            "OCC": ("OCC_BIN", "/apps/occ"),
            "Crystal14": ("CRYSTAL_BIN", "/apps/runcry23"),
            "elmodb": ("ELMODB_BIN", "/apps/elmodb"),
        }
        for program, (field, executable) in cases.items():
            with self.subTest(program=program):
                with tempfile.TemporaryDirectory() as directory:
                    path = Path(directory) / "job_options.txt"
                    save_job_options(
                        path,
                        {"SCFCALCPROG": program, field: executable},
                    )
                    values = load_job_options(path)
                self.assertEqual(values["SCFCALC_BIN"], executable)

    def test_unknown_settings_are_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            path.write_text(
                'SCFCALCPROG="CP2K"\n'
                'METHOD="BLYP"\n'
                'CUSTOM_CLUSTER_OPTION="keep me"\n',
                encoding="utf-8",
            )
            original = load_job_options(path)
            save_job_options(
                path,
                {"SCFCALCPROG": "Gaussian", "METHOD": "pbe0"},
                preserved=original,
            )
            result = load_job_options(path)
        self.assertEqual(result["SCFCALCPROG"], "Gaussian")
        self.assertEqual(result["METHOD"], "pbe0")
        self.assertEqual(result["CUSTOM_CLUSTER_OPTION"], "keep me")

    def test_shell_metacharacters_round_trip_as_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            value = 'folder with spaces/$basis/"custom"`name`'
            save_job_options(path, {"CIF": value})
            result = load_job_options(path)
        self.assertEqual(result["CIF"], value)

    def test_shelxl_residual_map_option_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(path, {"SHELXL_RESIDUAL_MAP": "true"})
            result = load_job_options(path)
        self.assertEqual(result["SHELXL_RESIDUAL_MAP"], "true")

    def test_flack_analysis_option_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(path, {"CALCULATE_FLACK_PARAMETER": "true"})
            result = load_job_options(path)
        self.assertEqual(result["CALCULATE_FLACK_PARAMETER"], "true")

    def test_tonto_weighting_options_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(
                path,
                {
                    "TONTO_REFINEMENT_TARGET": "f2",
                    "TONTO_WEIGHTING_SCHEME": "shelxl",
                    "SHELXL_WEIGHT_A": "0.0388",
                    "SHELXL_WEIGHT_B": "0.1881",
                    "SHELXL_WEIGHT_C": "0.25",
                    "SHELXL_WEIGHT_D": "-0.5",
                    "SHELXL_WEIGHT_E": "1.25",
                    "SHELXL_WEIGHT_F": "0.75",
                },
            )
            result = load_job_options(path)
        self.assertEqual(result["TONTO_REFINEMENT_TARGET"], "f2")
        self.assertEqual(result["TONTO_WEIGHTING_SCHEME"], "shelxl")
        self.assertEqual(result["SHELXL_WEIGHT_A"], "0.0388")
        self.assertEqual(result["SHELXL_WEIGHT_B"], "0.1881")
        self.assertEqual(result["SHELXL_WEIGHT_C"], "0.25")
        self.assertEqual(result["SHELXL_WEIGHT_D"], "-0.5")
        self.assertEqual(result["SHELXL_WEIGHT_E"], "1.25")
        self.assertEqual(result["SHELXL_WEIGHT_F"], "0.75")

    def test_tonto_solver_options_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(
                path,
                {
                    "TONTO_LEAST_SQUARES_SOLVER": "levenberg-marquardt",
                    "SHELXL_DAMP": "1.25",
                    "SHELXL_LIMSE": "8",
                    "LM_INITIAL_LAMBDA": "2.5E-4",
                    "LM_LAMBDA_UP": "12",
                    "LM_LAMBDA_DOWN": "0.2",
                    "LM_MAX_TRIALS": "17",
                },
            )
            result = load_job_options(path)
        self.assertEqual(
            result["TONTO_LEAST_SQUARES_SOLVER"], "levenberg-marquardt"
        )
        self.assertEqual(result["SHELXL_DAMP"], "1.25")
        self.assertEqual(result["SHELXL_LIMSE"], "8")
        self.assertEqual(result["LM_INITIAL_LAMBDA"], "2.5E-4")
        self.assertEqual(result["LM_LAMBDA_UP"], "12")
        self.assertEqual(result["LM_LAMBDA_DOWN"], "0.2")
        self.assertEqual(result["LM_MAX_TRIALS"], "17")

    def test_hydrogen_position_model_migrates_and_mirrors_legacy_boolean(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            path.write_text('REFHPOS="false"\n', encoding="utf-8")
            migrated = load_job_options(path)
            self.assertEqual(migrated["H_POSITION_MODEL"], "fixed")
            self.assertEqual(migrated["REFHPOS"], "false")

            save_job_options(
                path,
                {"H_POSITION_MODEL": "riding", "REFHPOS": "true"},
            )
            riding = load_job_options(path)
        self.assertEqual(riding["H_POSITION_MODEL"], "riding")
        self.assertEqual(riding["REFHPOS"], "false")

    def test_observed_density_options_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(
                path,
                {
                    "PARTITION_MODEL": "oc-observed",
                    "STOCKHOLDER_MODEL": "periodic",
                    "OUTPUT_HIRSHFELD_ATOM_CUBES": "true",
                    "HIRSHFELD_ATOM_CUBE_LABEL": "N1",
                    "OBSERVED_DENSITY_SHRINKAGE": "0.35",
                    "OBSERVED_DENSITY_MIN_TF": "0.025",
                    "OBSERVED_DENSITY_RECONSTRUCTION": "constrained",
                    "OBSERVED_DENSITY_MOTION_MODEL": "dynamic",
                    "OBSERVED_DENSITY_R_FREE_PERCENTAGE": "15",
                    "OBSERVED_DENSITY_PRIOR_STRENGTH": "0.2",
                    "OBSERVED_DENSITY_SMOOTHNESS": "0.3",
                    "OBSERVED_DENSITY_STEP_SIZE": "0.4",
                    "OBSERVED_DENSITY_MAX_ITERATIONS": "20",
                    "OBSERVED_ZERO_PHASE_SIGN": "-1",
                },
            )
            result = load_job_options(path)
        self.assertEqual(result["PARTITION_MODEL"], "oc-observed")
        self.assertEqual(result["STOCKHOLDER_MODEL"], "periodic")
        self.assertEqual(result["OUTPUT_HIRSHFELD_ATOM_CUBES"], "true")
        self.assertEqual(result["HIRSHFELD_ATOM_CUBE_LABEL"], "N1")
        self.assertEqual(result["OBSERVED_DENSITY_SHRINKAGE"], "0.35")
        self.assertEqual(result["OBSERVED_DENSITY_MIN_TF"], "0.025")
        self.assertEqual(result["OBSERVED_DENSITY_RECONSTRUCTION"], "constrained")
        self.assertEqual(result["OBSERVED_DENSITY_MOTION_MODEL"], "dynamic")
        self.assertEqual(result["OBSERVED_DENSITY_R_FREE_PERCENTAGE"], "15")
        self.assertEqual(result["OBSERVED_DENSITY_PRIOR_STRENGTH"], "0.2")
        self.assertEqual(result["OBSERVED_DENSITY_SMOOTHNESS"], "0.3")
        self.assertEqual(result["OBSERVED_DENSITY_STEP_SIZE"], "0.4")
        self.assertEqual(result["OBSERVED_DENSITY_MAX_ITERATIONS"], "20")
        self.assertEqual(result["OBSERVED_ZERO_PHASE_SIGN"], "-1")

    def test_periodic_xcw_options_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(
                path,
                {
                    "XCW_MODE": "periodic",
                    "PERIODIC_XCW_REFERENCE_DFT": "PBE0",
                    "PERIODIC_XCW_REFERENCE_BASIS": "pob-TZVP-rev2",
                    "PERIODIC_XCW_CRYSTAL_BASIS_FILE": "./crystal-basis.txt",
                    "PERIODIC_XCW_TONTO_BASIS_FILE": "./tonto-basis.sidecar",
                    "PERIODIC_XCW_TONTO_BASIS_NAME": "core-decontracted-carbon",
                    "PERIODIC_XCW_GRID": "20 22 24",
                    "PERIODIC_XCW_DENSITY_RADIUS": "2",
                    "PERIODIC_XCW_EXCHANGE_RADIUS": "6",
                    "PERIODIC_XCW_CONVERGENCE": "2.5E-7",
                    "PERIODIC_XCW_DAMPING": "0.35",
                    "PERIODIC_XCW_MAX_ITERATIONS": "44",
                    "PERIODIC_XCW_R_FREE_PERCENTAGE": "15",
                    "PERIODIC_XCW_RESTART": "true",
                    "PERIODIC_XCW_WRITE_CHECKPOINT": "false",
                },
            )
            result = load_job_options(path)
        self.assertEqual(result["XCW_MODE"], "periodic")
        self.assertEqual(result["PERIODIC_XCW_REFERENCE_DFT"], "PBE0")
        self.assertEqual(result["PERIODIC_XCW_REFERENCE_BASIS"], "pob-TZVP-rev2")
        self.assertEqual(
            result["PERIODIC_XCW_CRYSTAL_BASIS_FILE"],
            "./crystal-basis.txt",
        )
        self.assertEqual(
            result["PERIODIC_XCW_TONTO_BASIS_FILE"],
            "./tonto-basis.sidecar",
        )
        self.assertEqual(
            result["PERIODIC_XCW_TONTO_BASIS_NAME"],
            "core-decontracted-carbon",
        )
        self.assertEqual(result["PERIODIC_XCW_GRID"], "20 22 24")
        self.assertEqual(result["PERIODIC_XCW_DENSITY_RADIUS"], "2")
        self.assertEqual(result["PERIODIC_XCW_EXCHANGE_RADIUS"], "6")
        self.assertEqual(result["PERIODIC_XCW_CONVERGENCE"], "2.5E-7")
        self.assertEqual(result["PERIODIC_XCW_DAMPING"], "0.35")
        self.assertEqual(result["PERIODIC_XCW_MAX_ITERATIONS"], "44")
        self.assertEqual(result["PERIODIC_XCW_R_FREE_PERCENTAGE"], "15")
        self.assertEqual(result["PERIODIC_XCW_RESTART"], "true")
        self.assertEqual(result["PERIODIC_XCW_WRITE_CHECKPOINT"], "false")

    def test_periodic_hirshfeld_i_options_round_trip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "job_options.txt"
            save_job_options(
                path,
                {
                    "SCFCALCPROG": "Crystal14",
                    "STOCKHOLDER_MODEL": "periodic-hi",
                    "HIRSHFELD_I_MAX_ITERATIONS": "80",
                    "HIRSHFELD_I_CHARGE_TOLERANCE": "2.5E-7",
                    "HIRSHFELD_I_MIXING": "0.35",
                },
            )
            result = load_job_options(path)
        self.assertEqual(result["STOCKHOLDER_MODEL"], "periodic-hi")
        self.assertEqual(result["HIRSHFELD_I_MAX_ITERATIONS"], "80")
        self.assertEqual(result["HIRSHFELD_I_CHARGE_TOLERANCE"], "2.5E-7")
        self.assertEqual(result["HIRSHFELD_I_MIXING"], "0.35")


if __name__ == "__main__":
    unittest.main()
