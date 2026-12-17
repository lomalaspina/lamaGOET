"""Canonical lamaGOET job-option names and safe legacy defaults.

The shell runners contain many conditionals whose variables used to be
printed by gtkdialog even when their widgets were hidden.  Qt therefore must
write the complete schema as well: an omitted false value is not equivalent
to the literal string ``false`` in expressions such as ``[[ "$VALUE" ==
"false" ]]``.
"""

from __future__ import annotations

from collections import OrderedDict
from typing import Mapping


# Keep this list explicit.  It is the union of the 119 variables emitted by
# the original GUI supplied on 2026-07-31, the current Crystal guess control,
# the dispatch variables, cluster fields, and the monolithic CP2K controls.
OPTION_DEFAULTS: dict[str, str] = {
    "ACCURACY": "extreme",
    "ADDNUCINTER": "false",
    "ADPSONLY": "false",
    "FACTOR_MODE": "off",
    "FACTOR_FILE": "",
    "ANHARMATOMS": "",
    "ANHARMONIC_GROUPS_JSON": "",
    "ANHARMONIC_PDF_CUBE_ATOMS": "",
    "ANHARMONIC_PDF_CUBE_AUTOSIZE": "true",
    "ANHARMONIC_PDF_CUBE_BOUNDARY_CUTOFF": "0.001",
    "ANHARMONIC_PDF_CUBE_INCLUDE_NEIGHBOURS": "true",
    "ANHARMONIC_PDF_CUBE_SECOND_ORDER": "true",
    "ANHARMONIC_PDF_CUBE_THIRD_ORDER": "true",
    "ANHARMONIC_PDF_CUBE_FOURTH_ORDER": "true",
    "ANHARMONIC_PDF_CUBE_CONTOUR_PROBABILITY": "50",
    "ANHARMONIC_PDF_CUBE_SEPARATION": "0.1",
    "ANHARMONIC_PDF_CUBE_WIDTH_X": "4.0",
    "ANHARMONIC_PDF_CUBE_WIDTH_Y": "4.0",
    "ANHARMONIC_PDF_CUBE_WIDTH_Z": "4.0",
    "ATAIL": "100",
    "ATOMLIST": "",
    "ATOMUISOLIST": "",
    "BASISSETDIR": "/usr/local/bin/basis_sets",
    "BASISSETDIRXCW": "/usr/local/bin/basis_sets",
    "BASISSETG": "STO-3G",
    "BASISSETT": "STO-3G",
    "BASISSETTXCW": "STO-3G",
    "BECKEPRUNINGSCHEME": "none",
    "BHBOND": "1.190",
    "BIPOSIZE": "",
    "CENTERATOM": "1",
    "CHARGE": "0",
    "CHBOND": "1.083",
    "CIF": "",
    "QC_REUSE_DIRECTORY": "",
    "QC_ARCHIVE_DISCOVERY": "true",
    "CURVED_MODEL": "off",
    "CURVED_ELECTRONIC_SOURCE": "iam",
    "CURVED_TARGET": "",
    "CURVED_ADDITIONAL_TARGETS": "[]",
    "CURVED_AUTO_GEOMETRY": "true",
    "CURVED_DEFAULT_STARTS": "true",
    "CURVED_PIVOT": "",
    "CURVED_TRANSVERSE_1": "0.05 0 0",
    "CURVED_TRANSVERSE_2": "0.03 0 0",
    "CURVED_PLANE_ANGLE": "0",
    "CURVED_ORIENTATION": "0 0 0",
    "CURVED_MEAN_LENGTH": "1",
    "CURVED_REFERENCE": "0 0 1",
    "CURVED_PIVOT_SHIFT": "0 0 0",
    "CURVED_LOCAL_U_CONFIRMED": "false",
    "CURVED_MOLECULE_CONFIRMED": "false",
    "CURVED_MAX_CYCLES": "100",
    "CURVED_TIME_LIMIT": "3600",
    "CURVED_JOB_TIMEOUT": "86400",
    "CURVED_OUTPUT": "",
    "COMPLETESTRUCT": "false",
    "CONVTOL": "0.01",
    "CONVTOLE": "0.00001",
    "CP2K_ADDED_MOS": "20",
    "CP2K_BASIS_MAP": "",
    "CP2K_BASIS_SET": "aug-SZV-MOLOPT-ae-SR",
    "CP2K_BASIS_SET_FILE": "",
    "CP2K_BIN": "cp2k.ssmp",
    "CP2K_CELL_CHARGE": "0",
    "CP2K_CELL_MULTIPLICITY": "1",
    "CP2K_CUTOFF": "1200",
    "CP2K_DENSITY_INTERFACE": "native",
    "CP2K_EPS_DEFAULT": "1.0E-12",
    "CP2K_EPS_SCF": "1.0E-8",
    "CP2K_KPOINT_GRID": "2 2 2",
    "CP2K_MAX_SCF": "100",
    "CP2K_MPI_RANKS": "",
    "CP2K_NUM_THREADS": "",
    "CP2K_REL_CUTOFF": "80",
    "CP2K_RUN_COMMAND": "",
    "CP2K_TERMINAL_VERBOSE": "true",
    "CP2K_TONTO_SLATER_BASIS_FILE": "",
    "CP2K_XC_FUNCTIONAL": "BLYP",
    "CALCULATE_FLACK_PARAMETER": "false",
    "CRYSTAL_BIN": "runcry23",
    "CRYSTAL_LDREMO": "",
    "CRYSTAL_PARALLEL_BIN": "",
    "CRYSTAL_SETTING": "auto",
    "CRYSTAL_SPINLOCK_CYCLES": "30",
    "CRYSTAL_TOLDEE": "7",
    "CRYSTAL_TOLINTEG": "auto",
    "CRYSTAL_TONTO_BASIS_NAME": "",
    "DEFDEN": "false",
    "DEFRAG": "false",
    "DEFRAGEXPL": "false",
    "DEFRAGNETW": "false",
    "DEFRAGXCW": "false",
    "DENS": "false",
    "DFTXCPOT": "false",
    "DISP": "no",
    "DISPERSION_COEFFICIENTS": "",
    "DISPERSION_MANUAL_OVERRIDES": "{}",
    "DISPERSION_SOURCE": "fprime",
    "ELMODB_BIN": "elmodb",
    "ELMOLIB": "/usr/local/bin/LIBRARIES",
    "EMAIL": "",
    "EXIT": "OK",
    "EXTI": "no",
    "EXTINCTION_ANISOTROPIC": "false",
    "EXTINCTION_DISTRIBUTION": "gaussian",
    "EXTINCTION_MEAN_PATH_MM": "0.3",
    "EXTINCTION_MODEL": "zachariasen",
    "EXTINCTION_TYPE": "type-1",
    "EXPLICITMOL": "false",
    "EXPLRADIUS": "3",
    "EXTRAKEY": "",
    "FCUT": "3",
    "FINITE_WAVEFUNCTION_ACTIVE_RADIUS": "2.0",
    "FINITE_WAVEFUNCTION_BASIS_DIR": "/usr/local/bin/basis_sets",
    "FINITE_WAVEFUNCTION_BASIS_NAME": "pob-TZVP-rev2",
    "FINITE_WAVEFUNCTION_BUFFER_RADII": "4.0,6.0",
    "FINITE_WAVEFUNCTION_CAP_BOUNDARIES": "true",
    "FINITE_WAVEFUNCTION_CENTER_ATOM": "1",
    "FINITE_WAVEFUNCTION_EXPORT": "false",
    "FINITE_WAVEFUNCTION_PREPARE_ONLY": "false",
    "FOURTHORD": "false",
    "FRTAIL": "200",
    "GAMESS": "gamess_int",
    "GAUSGEN": "false",
    "GAUSSEMPDISP": "false",
    "GAUSSIAN_BIN": "g09",
    "GAUSSREL": "false",
    "DKH_BASIS_CONFIRMED": "false",
    "HADP": "no",
    "H_POSITION_MODEL": "refine",
    "HAR_ENERGY_REPEAT_TOL": "1.0E-10",
    "HAR_SCF_RMSD_TOL": "1.0E-8",
    "HKL": "",
    "HIRSHFELD_I_CHARGE_TOLERANCE": "5.0E-4",
    "HIRSHFELD_I_MAX_ITERATIONS": "50",
    "HIRSHFELD_I_MIXING": "0.5",
    "IAMTONTO": "false",
    "ILASIZE": "",
    "INITADP": "false",
    "INITADPFILE": "",
    "JANAEXE": "jana2006",
    "JOBNAME": "my_job",
    "LAMAGOET_CRYSTAL_DENSITY_INTERFACE": "gred",
    "CRYSTAL_CHECK_KRED": "false",
    "LAMBDAINITIAL": "0",
    "LAMBDAMAX": "1",
    "LAMBDASTEP": "0.1",
    "LAMBDA_HALF": "false",
    "LAMBDA_HALF_DISPERSION_COEFFICIENTS": "",
    "LAMBDA_HALF_START": "0.0",
    "LAPL": "false",
    "LINEDEP": "",
    "MANUALRESIDUE": "",
    "MAXCYCLE": "50",
    "MAXLSCYCLE": "30",
    "MAXPHARCYCLE": "10",
    "MAXXTALCYCLE": "",
    "MERGCODE": "2",
    "MEM": "1gb",
    "MEMPBS": "1gb",
    "METHOD": "rhf",
    "METHODXCW": "rhf",
    "MINCORCOEF": "",
    "MULTIPLICITY": "1",
    "NEGLAPL": "false",
    "NHBOND": "1.009",
    "NSA2ACC": "2",
    "NSSBOND": "0",
    "OMIT_REFLECTIONS": "",
    "NTAIL": "0",
    "NUMPROC": "1",
    "NUMPROCTONTO": "1",
    "OBSERVED_DENSITY_MIN_TF": "0.1",
    "OBSERVED_DENSITY_MOTION_MODEL": "static",
    "OBSERVED_DENSITY_RECONSTRUCTION": "constrained",
    "OBSERVED_DENSITY_R_FREE_PERCENTAGE": "10",
    "OBSERVED_DENSITY_PRIOR_STRENGTH": "0.0",
    "OBSERVED_DENSITY_SMOOTHNESS": "0.01",
    "OBSERVED_DENSITY_STEP_SIZE": "0.25",
    "OBSERVED_DENSITY_MAX_ITERATIONS": "12",
    "OBSERVED_DENSITY_SHRINKAGE": "0.5",
    "OBSERVED_ZERO_PHASE_SIGN": "0",
    "OCC_BIN": "occ",
    "OHBOND": "0.983",
    "ONF": "false",
    "ONF2": "false",
    "ONLYIAMTONTO": "false",
    "ORCA_BIN": "orca",
    "PARTITION_MODEL": "oc-hirshfeld",
    "PERIODIC_XCW_CONVERGENCE": "1.0E-6",
    "PERIODIC_XCW_CRYSTAL_BASIS_FILE": "",
    "PERIODIC_XCW_DAMPING": "0.5",
    "PERIODIC_XCW_DENSITY_RADIUS": "1",
    "PERIODIC_XCW_EXCHANGE_RADIUS": "4",
    "PERIODIC_XCW_GRID": "24 24 24",
    "PERIODIC_XCW_MAX_ITERATIONS": "20",
    "PERIODIC_XCW_REFERENCE_BASIS": "POB-TZVP-REV2",
    "PERIODIC_XCW_REFERENCE_DFT": "BLYP",
    "PERIODIC_XCW_RESTART": "false",
    "PERIODIC_XCW_R_FREE_PERCENTAGE": "10",
    "PERIODIC_XCW_TONTO_BASIS_FILE": "",
    "PERIODIC_XCW_TONTO_BASIS_NAME": "",
    "PERIODIC_XCW_WRITE_CHECKPOINT": "true",
    "PERIODIC_WAVEFUNCTION_EXPORT": "false",
    "PLOT_ANGS": "false",
    "PLOT_TONTO": "false",
    "POSADP": "true",
    "POSONLY": "false",
    "POWDER_HAR": "false",
    "PROMOL": "false",
    "PTSX": "10",
    "PTSY": "10",
    "PTSZ": "10",
    "REFANHARM": "false",
    "REFHADP": "true",
    "REFHPOS": "true",
    "REFNOTHING": "false",
    "REFUISO": "false",
    "RESDENS": "false",
    "SCCHARGES": "false",
    "SCCHARGESXCW": "false",
    "SCCRADIUS": "8",
    "SCCRADIUSXCW": "8",
    "SCDIPOLES": "false",
    "SCFCALC_BIN": "g09",
    "SCFCALCPROG": "Gaussian",
    "SHELXL_RESIDUAL_MAP": "false",
    "SHELXL_DAMP": "0.7",
    "SHELXL_LIMSE": "15",
    "SHELXL_WEIGHT_A": "0.1",
    "SHELXL_WEIGHT_B": "0.0",
    "SHELXL_WEIGHT_C": "0.0",
    "SHELXL_WEIGHT_D": "0.0",
    "SHELXL_WEIGHT_E": "0.0",
    "SHELXL_WEIGHT_F": "0.3333333333333333",
    "SEPARATION": "",
    "SHRINKA": "2",
    "SHRINKB": "2",
    "SSBONDATOMS": "",
    "STOCKHOLDER_MODEL": "cluster",
    "OUTPUT_HIRSHFELD_ATOM_CUBES": "false",
    "OUTPUT_ANHARMONIC_PDF_CUBES": "false",
    "HIRSHFELD_ATOM_CUBE_LABEL": "",
    "SUPERCON": "false",
    "THIRDORD": "false",
    "TONTO": "tonto",
    "TONTO_BASIS_DIR": "",
    "TONTO_LEAST_SQUARES_SOLVER": "gauss-newton",
    "LM_INITIAL_LAMBDA": "1.0E-3",
    "LM_LAMBDA_UP": "10",
    "LM_LAMBDA_DOWN": "0.1",
    "LM_MAX_TRIALS": "8",
    "TONTO_REFINEMENT_TARGET": "f",
    "TONTO_WEIGHTING_SCHEME": "sigma",
    "USEALLPOINTS": "false",
    "USEBECKE": "false",
    "USECENTER": "false",
    "USEEQUIV": "false",
    "USEGAMESS": "false",
    "USEGUESS": "false",
    "USEHMSYM": "false",
    "USENOSPHERA2": "false",
    "USESEPARATION": "false",
    "WAVE": "0.71073",
    "WIDTHX": "10",
    "WIDTHY": "10",
    "WIDTHZ": "10",
    "WRITEHEADER": "false",
    "XAXIS": "1 2",
    "XCWONLY": "false",
    "XCW_MODE": "molecular",
    "XHALONG": "false",
    "XWR": "false",
    "YAXIS": "1 3",
}


PROGRAM_EXECUTABLE_OPTION = {
    "Gaussian": "GAUSSIAN_BIN",
    "Orca": "ORCA_BIN",
    "OCC": "OCC_BIN",
    "Crystal14": "CRYSTAL_BIN",
    "elmodb": "ELMODB_BIN",
    "optgaussian": "GAUSSIAN_BIN",
    "optorca": "ORCA_BIN",
}


def complete_job_options(values: Mapping[str, object]) -> "OrderedDict[str, object]":
    """Return a complete, alphabetically ordered runner configuration."""

    supplied = dict(values)
    # Accept the spelling used in one early Qt test file, but always write the
    # established runner name with its underscore.
    if "SCFCALC_BIN" not in supplied and supplied.get("SCFCALCBIN"):
        supplied["SCFCALC_BIN"] = supplied["SCFCALCBIN"]
    supplied.pop("SCFCALCBIN", None)

    merged: dict[str, object] = dict(OPTION_DEFAULTS)
    merged.update(supplied)
    # Match the GUI for minimal batch inputs. An explicit IAM job never starts an SCF.
    if merged["CURVED_MODEL"] != "off" and not supplied.get("CURVED_ELECTRONIC_SOURCE"):
        iam_only = all(str(merged[k]).lower() == "true" for k in ("IAMTONTO", "ONLYIAMTONTO"))
        merged["CURVED_ELECTRONIC_SOURCE"] = (
            "iam" if iam_only and merged["FACTOR_MODE"] != "replay" else "current_har")
    # Never discard explicit frame choices or coefficients in a minimal input.
    if merged["CURVED_MODEL"] in {"surface", "planar", "harmonic_surface"}:
        if "CURVED_AUTO_GEOMETRY" not in supplied and any(
                supplied.get(k) for k in ("CURVED_PIVOT", "CURVED_REFERENCE", "CURVED_PIVOT_SHIFT")):
            merged["CURVED_AUTO_GEOMETRY"] = "false"
        if "CURVED_DEFAULT_STARTS" not in supplied and (
                str(merged["CURVED_AUTO_GEOMETRY"]).lower() == "false" or
                any(k in supplied for k in ("CURVED_TRANSVERSE_1", "CURVED_TRANSVERSE_2", "CURVED_PLANE_ANGLE"))):
            merged["CURVED_DEFAULT_STARTS"] = "false"

    # H_POSITION_MODEL is the authoritative three-state control.  Older
    # job_options files only contain REFHPOS, so migrate that boolean while
    # continuing to mirror it for old runners and downstream tooling.
    supplied_h_model = str(supplied.get("H_POSITION_MODEL", "")).strip().lower()
    if not supplied_h_model:
        legacy_refine_h = str(supplied.get("REFHPOS", "true")).strip().lower()
        h_model = (
            "fixed"
            if legacy_refine_h in {"false", "no", "0", "off"}
            else "refine"
        )
    else:
        h_model = "refine" if supplied_h_model == "free" else supplied_h_model
    merged["H_POSITION_MODEL"] = h_model
    if h_model in {"refine", "fixed", "riding"}:
        merged["REFHPOS"] = "true" if h_model == "refine" else "false"

    program = str(merged.get("SCFCALCPROG") or "Gaussian")
    merged["SCFCALCPROG"] = program

    executable_option = PROGRAM_EXECUTABLE_OPTION.get(program)
    if executable_option:
        # Migrate an old selected executable into its persistent per-program
        # field.  Otherwise always derive SCFCALC_BIN from that field so a
        # program switch cannot retain the previous program's executable.
        if executable_option not in supplied and supplied.get("SCFCALC_BIN"):
            merged[executable_option] = supplied["SCFCALC_BIN"]
        merged["SCFCALC_BIN"] = merged.get(executable_option, "")
    elif program == "CP2K":
        merged["SCFCALC_BIN"] = merged.get("CP2K_BIN", "")
    elif program == "Tonto":
        # Tonto has no external SCF executable, but keeping this empty avoids
        # reporting a stale Gaussian/ORCA path in the job summary.
        merged["SCFCALC_BIN"] = ""

    return OrderedDict((name, merged[name]) for name in sorted(merged))
