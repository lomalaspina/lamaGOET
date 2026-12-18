"""Compact final lamaGOET listing from a known fit and, separately, a map.

Do not infer a cycle from the highest folder number. A final map can be
another Tonto invocation altogether, with no least-squares results.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

if __package__:
    from .residual_cif import read_residuals
else:
    from residual_cif import read_residuals

_FIT = {"Rigid-atom fit results", "Structure refinement results"}
_IAM = "IAM refinement"
_ASU = "Final asymmetric unit parameter values:"
_GEOMETRY = {"Bond lengths & Hirshfeld test", "Bond lengths", "Bond Angles",
             "Bond angles", "Torsion angles"}
_RULE = re.compile(r"={3,}")
_STATUS = re.compile(r"Structure (?:fit|refinement)\b")
_END = re.compile(r'Wall-clock time taken for job\s+"([^"]+)"\s+is\b')
_GRID = re.compile(r"(?:No\. of [XYZ] grid points|Total no\. of points|[XYZ] point separation)\s+\.{2,}\s+\S+")
_NORMAL = "Unit cell residual density:"
_NOMINAL = "Unit cell nominal FMAP 2 coefficient map:"
_HKL_ROW = re.compile(r"^\d+\s+[+-]?\d+\s+[+-]?\d+\s+[+-]?\d+\s+")


def _title(label):
    return "\n" + label + "\n" + "=" * len(label) + "\n"


def _lines(path):
    with path.open(encoding="utf-8", errors="replace") as stream:
        for raw in stream:
            yield raw.rstrip()


def _fit_blocks(path, job):
    """Keep only the last result and optional initial IAM. Never copy a tail."""
    iam, worst = [], []
    stats, geometry, iterations = [], [], []
    state = heading = ""
    footers = 0
    for line in _lines(path):
        key = line.strip()
        end = _END.match(key)
        if end:
            if end[1] != job or footers:
                raise ValueError(f"unexpected or multiple jobs in {path}")
            footers += 1
            state = ""
            continue
        if footers:
            continue
        if key in _FIT or key == _IAM:
            if heading == _IAM and stats:
                iam = stats
            heading, stats, geometry, state = key, [], [], "stats"
            worst = []
        elif key == "Begin refinement":
            iterations, state = [], "iterations"
        elif key == _ASU and heading:
            state = "geometry"
            geometry = [line]
        elif key in _GEOMETRY and heading:
            state = "geometry_header"
            geometry.extend(["", line, "-" * len(key)])
        elif key == "Worst reflections" and heading:
            # The final model can be analysed twice. Never combine two
            # rankings or transfer the initial IAM outliers to the HAR.
            worst, state = [], "worst"
        elif state == "worst" and key == "Structure factors:":
            continue
        elif key.startswith(("keyword found", "Analysis of ", "Residual density data",
                             "Fit statistics vs.", "Structure factors:",
                             "Reflections pruned", "Form factor asymmetry", "Large parameter correlations")):
            state = ""
        elif _RULE.fullmatch(key):
            if state == "geometry_header":
                state = "geometry"
            elif state == "geometry":
                state = ""
            elif state == "worst" and worst:
                state = ""
        elif state == "worst":
            if key == ". The criteria is F_z = (F_calc-F_pred)/sigma, in sigma units":
                # Tonto's legacy caption names F_calc, but REFLECTION:F_z
                # takes the corrected observed amplitude, not complex F_calc.
                worst.append("F_z = (F_corr - F_pred) / F_sigma; both tails, in Tonto order.")
            elif key.startswith((". Below are", ". The criteria", "Number of reflections",
                               "R_sigma(", "R(", "Rw(", "GoF", "R1(", "wR2(")):
                worst.append(line)
            elif key.startswith("_"):
                worst.append(line)
                state = "worst_header"
        elif state == "worst_header":
            if key.startswith(("#", "/")):
                worst.append(line)
            elif key.startswith("_"):
                worst.append(line)
                state = "worst_rows"
            elif key:
                state = ""
        elif state == "worst_rows":
            if _HKL_ROW.match(key):
                worst.append(line)
            elif key:
                if key.startswith("_"):
                    worst.append(line)
                state = ""
        elif state == "stats":
            if key and (_STATUS.match(key) or "..." in key or " = undefined" in key
                        or key.startswith("Model statistics based on ")):
                stats.append(line)
        elif state in ("geometry", "geometry_header"):
            state = "geometry"
            geometry.append(line)
        elif state == "iterations":
            if not key or key.startswith(("_", "Ref.", "Iter", "iters")) or key[0].isdigit():
                iterations.append(line)
    if footers != 1:
        raise ValueError(f"no completed Tonto job in {path}")
    return heading, stats, geometry, iterations, iam, worst


def _joint_tables(path, job):
    """Some joint solvers emit their results only in the fitted archive CIF."""
    import gemmi
    block = gemmi.cif.read_file(str(path)).sole_block()
    if block.name.lower() != job.lower():
        raise ValueError("archive name does not match last fit")
    fields = (
        ("Structure factor target", "structure_factor_coef"),
        ("R (all)", "R_factor_all"),
        ("wR (all)", "wR_factor_all"),
        ("Reflections", "number_reflns"),
        ("Parameters", "number_parameters"),
        ("Restraints", "number_restraints"),
        ("GoF (all)", "goodness_of_fit_all"),
        ("Weighting", "weighting_scheme"),
        ("Extinction model", "extinction_method"),
        ("Extinction coefficient", "extinction_coef"),
    )
    stats = []
    for label, tag in fields:
        value = block.find_value("_refine_ls_" + tag)
        if value and value not in ("?", "."):
            stats.append(f"{label:.<34} {value}")
    geometry = []
    for names in (["label", "fract_x", "fract_y", "fract_z", "U_iso_or_equiv"],
                  ["aniso_label", "aniso_U_11", "aniso_U_22", "aniso_U_33",
                   "aniso_U_12", "aniso_U_13", "aniso_U_23"]):
        rows = block.find("_atom_site_", names)
        if rows:
            geometry.append("  ".join(names))
            geometry.extend("  ".join(row) for row in rows)
            geometry.append("")
    for kind, count, label, value in (("bond", 2, "Bond lengths (A)", "bond_distance"),
                                      ("angle", 3, "Bond angles (degrees)", "angle"),
                                      ("torsion", 4, "Torsions (degrees)", "torsion")):
        tags = [f"{kind}_{field}_{i}" for i in range(1, count + 1)
                for field in ("atom_site_label", "site_symmetry")]
        rows = block.find("_geom_", [*tags, value])
        if rows:
            geometry.append(label + " | atom, symmetry code")
            geometry.extend("  ".join(row) for row in rows)
            geometry.append("")
    return stats, geometry


def fit_report(path, job, *, cycle=None, joint=False, iam_only=False, replay=False):
    heading, stats, geometry, iterations, iam, worst = _fit_blocks(path, job)
    if heading == _IAM and not iam_only:
        iam, stats, geometry, worst = stats, [], [], []
    if joint and (not stats or not geometry):
        other_stats, other_geometry = _joint_tables(path.parent / (job + ".archive.cif"), job)
        if not stats:
            heading, stats = "Fitted archive CIF", other_stats
        if not geometry:
            geometry = ["Final fractional coordinates and ADPs (A^2), archive CIF", *other_geometry]
    out = ["_" * 100]
    if iam and not iam_only:
        out.extend([_title("Independent Atom Model (IAM) refinement"), _title(_IAM), *iam])
    if iterations:
        out.extend([_title("Tonto refinement cycles"), *iterations])
    caption = "Saved factors (one fit)" if replay else "IAM" if iam_only else "HAR"
    if cycle:
        caption += f" - Tonto cycle {cycle}"
    out.append(_title("Final refinement statistics | " + caption))
    if stats:
        out.extend([_title(heading), *stats])
    else:
        out.append(f"No final fit statistics found; inspect {path}.")
    if worst:
        out.extend([_title("Worst reflections | subset statistics and individual reflections"), *worst])
    out.append(_title("Final Geometry"))
    out.extend(geometry or [f"No final geometry table found; inspect {path}."])
    return "\n".join(out).rstrip() + "\n"


def map_report(path, job, *, optional=False):
    # Keep the grid of each named map separate. Never copy the trailer,
    # plotting commands, export diagnostics or an intervening atom map.
    grids = {}
    current = []
    for line in _lines(path):
        key = line.strip()
        if key in ("Residual density data", "Nominal SHELXL FMAP 2 coefficient map"):
            current = []
        elif _GRID.fullmatch(key):
            current.append(line)
        elif key in (_NORMAL, _NOMINAL):
            grids[key], current = current, []
    if _NORMAL not in grids and optional:
        return ""
    out = []
    for name in (_NORMAL, _NOMINAL):
        if name == _NOMINAL and name not in grids:
            continue
        values = read_residuals(_lines(path), job, section=name)
        title = "Residual density data" if name == _NORMAL else "Nominal SHELXL FMAP 2 coefficient map"
        out.extend([_title(title), *grids.get(name, []), "", name, "Density in e/Angstrom^3"])
        for label, field in (("Maximum", "max"), ("Minimum", "min"), ("RMS", "rms")):
            out.append(f"{label:.<28} {values[field]}")
    return "\n".join(out) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("job")
    parser.add_argument("output", type=Path)
    parser.add_argument("--fit", action="store_true")
    parser.add_argument("--cycle", type=int)
    parser.add_argument("--iam", action="store_true")
    parser.add_argument("--joint", action="store_true")
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--map", choices=("required", "optional"))
    args = parser.parse_args()
    if args.fit:
        print(fit_report(args.output, args.job, cycle=args.cycle,
                         joint=args.joint, iam_only=args.iam, replay=args.replay), end="")
    if args.map:
        print(map_report(args.output, args.job, optional=args.map == "optional"), end="")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        sys.exit(f"Cannot summarize final Tonto output: {exc}")
