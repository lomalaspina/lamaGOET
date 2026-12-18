#!/bin/bash
# Make the lamaGOET shell scripts behave identically on Linux and macOS.
#
# The runners are written for GNU sed, GNU awk and GNU coreutils.  macOS ships
# the BSD versions, which differ in ways that matter here:
#
#   * BSD `sed -i` requires a backup suffix, so `sed -i 's/a/b/' file` eats the
#     next argument instead of editing in place.
#   * BSD sed has no `first~step` line addressing and no one-line `i\` / `a\`.
#   * BSD awk lacks the gawk extensions the scripts rely on.
#
# None of these fail loudly.  They corrupt the Tonto input files the scripts
# generate, and the refinement then produces a wrong answer without complaint.
#
# Rather than rewrite the several hundred call sites, this file points `sed`,
# `awk` and `realpath` at their GNU equivalents on macOS.  On Linux it defines
# nothing at all, so behaviour there cannot change.
#
# Source it as the first thing any entry point does:
#
#     source "$LAMAGOET_DIR/lamagoet_shell_env.sh"

# Sourcing twice in this shell is free. Child shells can inherit the flag
# without inheriting all functions, so the flag alone is not sufficient.
if [ -n "${LAMAGOET_SHELL_ENV_LOADED:-}" ] &&
   declare -F _lamagoet_crystal_cycle_zero >/dev/null 2>&1 &&
   declare -F _lamagoet_can_reuse_crystal_restart >/dev/null 2>&1; then
    return 0 2>/dev/null || true
fi

# ---------------------------------------------------------------------------
# Where does lamaGOET live?
#
# install.sh symlinks the runners into /usr/local/bin, so ${BASH_SOURCE[0]} is
# often a symlink and dirname alone would point at /usr/local/bin rather than
# at the checkout.  Follow the links by hand: this runs before the GNU tools
# have been located, so it cannot use readlink -f, which BSD lacks anyway.
_lamagoet_resolve_dir() {
    local source=$1
    local dir
    while [ -L "$source" ]; do
        dir=$(cd -P "$(dirname "$source")" && pwd)
        source=$(ls -l "$source" | sed -e 's/^.*[[:space:]]->[[:space:]]//')
        case $source in
            /*) ;;
            *) source=$dir/$source ;;
        esac
    done
    (cd -P "$(dirname "$source")" && pwd)
}

if [ -z "${LAMAGOET_DIR:-}" ]; then
    LAMAGOET_DIR=$(_lamagoet_resolve_dir "${BASH_SOURCE[0]}")
fi
export LAMAGOET_DIR
source "$LAMAGOET_DIR/lamagoet_qc_archive.sh"

_lamagoet_update_residual_cifs() {
    python3 "$LAMAGOET_DIR/lamagoet_qt/residual_cif.py" "$JOBNAME"
}

# Use the last *fit* before any map-only invocation replaces stdout or
# increments J. Never rediscover a fit by scanning old cycle directories.
_lamagoet_list_result() {
    local python=python3
    if [[ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]]; then
        python="$LAMAGOET_DIR/.venv-qt/bin/python"
    fi
    "$python" "$LAMAGOET_DIR/lamagoet_qt/fit_listing.py" "$@" >> "$JOBNAME.lst"
}

APPEND_FINAL_FIT_SUMMARY() {
    local file="$J.tonto_cycle.$JOBNAME/$J.stdout"
    _lamagoet_list_result "$JOBNAME" "$file" --fit --cycle "$J" "$@" || return 1
    if [[ -n "${ENERGIA2:-}" && "$SCFCALCPROG" != Tonto && "$SCFCALCPROG" != elmodb ]]; then
        local metric=RMSD
        [[ "$SCFCALCPROG" == Crystal14 ]] && metric="SCF delta E"
        printf '\nFinal geometry: Energy= %s, %s= %s\n' "$ENERGIA2" "$metric" "${RMSD2:-unknown}" >> "$JOBNAME.lst"
    fi
}

APPEND_FINAL_RESIDUAL_SUMMARY() {
    _lamagoet_list_result "$JOBNAME" stdout --map required
}

# refine_hirshfeld_atoms already computes the final standard map. Keep the
# optional comparison in that process: a fresh process has no molecular
# orbitals and must not rebuild the density from just a coordinate CIF.
_lamagoet_native_map_request() {
    [[ "${SHELXL_RESIDUAL_MAP:-false}" == true ]] || return 0
    APPEND_SHELXL_RESIDUAL_MAP >> stdin || return 1
    WRITE_ANHARMONIC_PDF_OPTIONS || return 1
    if TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE; then
        rm -f -- "$JOBNAME.47" "$JOBNAME.wfn" "$JOBNAME.wfx" || return 1
        APPEND_FINAL_WAVEFUNCTION_EXPORTS || return 1
    fi
}

_lamagoet_native_map_result() {
    local directory="$J.tonto_cycle.$JOBNAME" artifact
    local comparison="$JOBNAME.shelxl_residual_density,cell.cube"
    if [[ "${SHELXL_RESIDUAL_MAP:-false}" == true ]]; then
        if [[ ! -s "$comparison" ]]; then
            echo "Missing requested nominal SHELXL FMAP 2 cube; inspect stdout" >&2
            return 1
        fi
        ARCHIVE_SHELXL_RESIDUAL_MAP "$comparison" "$directory/$J.$comparison" || return 1
        _lamagoet_archive_anharmonic_pdf_cubes || return 1
        if TONTO_FINAL_WAVEFUNCTION_EXPORTS_AVAILABLE; then
            for artifact in "$JOBNAME.47" "$JOBNAME.wfn" "$JOBNAME.wfx"; do
                [[ -s "$artifact" ]] || { echo "Missing final $artifact" >&2; return 1; }
                cp -- "$artifact" "$directory/$J.$artifact" || return 1
            done
        fi
    fi
    _lamagoet_update_residual_cifs
}

# ---------------------------------------------------------------------------
# Locate GNU tools.
#
# Test for GNU-ness rather than for presence.  On a Mac with Homebrew's
# coreutils on PATH, plain `realpath` is already GNU while plain `sed` is not,
# so "does the command exist" is the wrong question.
_lamagoet_is_gnu() {
    "$1" --version 2>/dev/null | head -1 | grep -q GNU
}

# _lamagoet_find_gnu <variable> <friendly name> <candidate>...
_lamagoet_find_gnu() {
    local variable=$1 friendly=$2
    shift 2
    local candidate found=""
    for candidate in "$@"; do
        if command -v "$candidate" >/dev/null 2>&1 && _lamagoet_is_gnu "$candidate"; then
            found=$candidate
            break
        fi
    done
    if [ -z "$found" ]; then
        _lamagoet_missing_tool "$friendly" "$@"
        return 1
    fi
    eval "$variable=\$found"
    return 0
}

_lamagoet_missing_tool() {
    local friendly=$1
    shift
    {
        echo
        echo "lamaGOET: could not find GNU $friendly."
        echo
        echo "lamaGOET's shell scripts rely on GNU sed, GNU awk and GNU"
        echo "coreutils.  The versions macOS ships behave differently in ways"
        echo "that silently corrupt the input files Tonto reads, so lamaGOET"
        echo "refuses to run rather than produce a wrong answer."
        echo
        case $(uname -s) in
            Darwin)
                echo "    brew install gnu-sed gawk coreutils"
                ;;
            *)
                echo "    sudo apt-get install gawk coreutils sed"
                echo "    # or: sudo dnf install gawk coreutils sed"
                ;;
        esac
        echo
        echo "You do not need to change your PATH; lamaGOET calls gsed, gawk"
        echo "and grealpath directly once they are installed."
        echo
        echo "Looked for: $*"
        echo
    } >&2
}

_lamagoet_find_gnu SED      sed      gsed      sed      || exit 2
_lamagoet_find_gnu AWK      awk      gawk      awk      || exit 2
_lamagoet_find_gnu REALPATH realpath grealpath realpath || exit 2
export SED AWK REALPATH

# On macOS the bare names are the BSD tools, so shadow them.  On Linux they are
# already GNU and nothing is defined, which keeps Linux behaviour identical.
if [ "$SED" != "sed" ];           then sed()      { command "$SED" "$@"; };      export -f sed;      fi
if [ "$AWK" != "awk" ];           then awk()      { command "$AWK" "$@"; };      export -f awk;      fi
if [ "$AWK" != "gawk" ];          then gawk()     { command "$AWK" "$@"; };      export -f gawk;     fi
if [ "$REALPATH" != "realpath" ]; then realpath() { command "$REALPATH" "$@"; }; export -f realpath; fi

# ---------------------------------------------------------------------------
# Case conversion.
#

# Keep working densities until the final fit, maps and exports are done.
# A failed/partial gzip must not masquerade as a saved scientific checkpoint.
_lamagoet_gzip_verified() {
    local python_command
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        python_command=$LAMAGOET_DIR/.venv-qt/bin/python
    else
        python_command=$(command -v python3) || return 2
    fi
    PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" \
        "$python_command" -m lamagoet_tools.crystal_archive --quiet "$@"
}

# Scope these variables to the current runner; archive reuse is not a new
# properties calculation. In particular never pick up a previous .outp.
_lamagoet_density_prefix=
_lamagoet_current_outp=
# Only this invocation's successful outputs. The root SCF log remains
# available to energy parsing, GUESSYMP and positive HAR throughout the run.
_lamagoet_scf_log=
_lamagoet_elmo_log=
_lamagoet_gamess_log=
_lamagoet_cp2k_logs=()
_lamagoet_archive_cycle_out() {
    local suffix=${1:-out} path
    case "$suffix" in out|elmodb.out|gamess.out) ;; *) return 2 ;; esac
    [[ "$I" =~ ^[0-9]+$ && "$JOBNAME" != */* && -n "$JOBNAME" && "$SCFCALCPROG" != */* ]] || return 2
    path="$I.$SCFCALCPROG.cycle.$JOBNAME/$I.$JOBNAME.$suffix"
    [[ -s "$path" && ! -L "$path" ]] || return 2
    _lamagoet_gzip_verified "$path" "$path.gz" --remove-source || return 2
    case "$suffix" in
        out) _lamagoet_scf_log="$path.gz" ;;
        elmodb.out) _lamagoet_elmo_log="$path.gz" ;;
        gamess.out) _lamagoet_gamess_log="$path.gz" ;;
    esac
}

_lamagoet_finish_cycle_logs() {
    local suffix archive output
    # CP2K's numbered output itself is a density input until Tonto and
    # all final maps have returned. Never touch reused evidence or failures.
    for output in "${_lamagoet_cp2k_logs[@]}"; do
        [[ -s "$output" && "$output" == *.cp2k.out ]] || return 2
        _lamagoet_gzip_verified "$output" "$output.gz" --remove-source || return 2
    done
    _lamagoet_cp2k_logs=()
    for suffix in out elmodb.out gamess.out; do
        case "$suffix" in
            out) archive=$_lamagoet_scf_log ;;
            elmodb.out) archive=$_lamagoet_elmo_log ;;
            gamess.out) archive=$_lamagoet_gamess_log ;;
        esac
        [[ -n "$archive" ]] || continue
        # No unverified second copy. A changed working log is never deleted.
        [[ -s "$archive" && ! -L "$archive" && -s "$JOBNAME.$suffix" ]] || return 2
        _lamagoet_gzip_verified "$JOBNAME.$suffix" "$archive" --remove-source || return 2
    done
    _lamagoet_scf_log=; _lamagoet_elmo_log=; _lamagoet_gamess_log=
}
_lamagoet_archive_properties_log() {
    local job=$1 prefix=$2
    if [[ -n "${_lamagoet_current_outp:-}" ]]; then
        [[ "$_lamagoet_current_outp" == "$job.outp" && -s "$job.outp" ]] || return 2
        _lamagoet_gzip_verified "$job.outp" "$job.outp.gz" --latest-outp || return 2
        _lamagoet_current_outp=
    fi
    _lamagoet_density_prefix=$prefix
}

_lamagoet_finish_crystal_density() {
    [[ -n "${_lamagoet_density_prefix:-}" ]] || return 0
    local cycle=${_lamagoet_density_prefix%%.*}
    [[ "$cycle" =~ ^[0-9]+$ && "$_lamagoet_density_prefix" == "$cycle.Crystal14.cycle.$JOBNAME/$cycle.$JOBNAME" ]] || return 2
    _lamagoet_gzip_verified "$JOBNAME" "$_lamagoet_density_prefix" --finish-cycle || return 2
    _lamagoet_density_prefix=
}

# macOS ships bash 3.2, which has no ${var^^} or ${var,,}.  Using them there
# raises "bad substitution" and, because the scripts do not stop on error, the
# caller can be left with empty output and a zero exit status.
#
# Explicit a-z / A-Z ranges rather than [:lower:] / [:upper:]: these convert
# chemistry identifiers such as PBE, uB3LYP and Crystal14, and a Turkish locale
# would otherwise turn "i" into a dotless capital.
_upper() { printf '%s' "${1:-}" | tr 'a-z' 'A-Z'; }
_lower() { printf '%s' "${1:-}" | tr 'A-Z' 'a-z'; }

_lamagoet_gaussian_method_keyword() {
    local method=${1:-}
    case "$(_lower "$method")" in
        pbe|pbepbe)       printf '%s' PBEPBE ;;
        upbe|upbepbe)     printf '%s' uPBEPBE ;;
        pbe0|pbe1pbe)     printf '%s' PBE1PBE ;;
        upbe0|upbe1pbe)   printf '%s' uPBE1PBE ;;
        *)                printf '%s' "$method" ;;
    esac
}

# Validate an external ORCA basis once before any SCF input is assembled.
# Modern lamaGOET writes a native %basis/NewGTO block. Older releases wrote
# the BSE GAMESS-US $DATA format under the same filename; ORCA rejects that
# syntax. Preserve the source file and use a normalized runtime include.
_lamagoet_prepare_orca_external_basis() {
    local source_file=${1:-basis_gen.txt}
    local output_file=${2:-basis_gen.orca.inc}
    local tool=$LAMAGOET_DIR/lamagoet_tools_cli.py
    local python_command
    local first_line

    if [ ! -r "$source_file" ]; then
        printf 'lamaGOET: external ORCA basis file is not readable: %s\n' \
            "$source_file" >&2
        return 2
    fi
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        python_command=$LAMAGOET_DIR/.venv-qt/bin/python
    elif command -v python3 >/dev/null 2>&1; then
        python_command=$(command -v python3)
    fi
    if [ -n "$python_command" ] && [ -f "$tool" ]; then
        "$python_command" "$tool" orca-basis "$source_file" "$output_file" ||
            return 2
        ORCA_EXTERNAL_BASIS_FILE=$output_file
        export ORCA_EXTERNAL_BASIS_FILE
        return 0
    fi

    # A cluster-side runner may be installed without the optional conversion
    # utility. A native file remains safe to use; a legacy $DATA file does not.
    first_line=$(awk '
        /^[[:space:]]*$/ || /^[[:space:]]*[#!]/ { next }
        { print $1; exit }
    ' "$source_file")
    if [ "$(_lower "$first_line")" = "%basis" ] &&
       ! grep -qi '^[[:space:]]*[$]data\>' "$source_file"; then
        ORCA_EXTERNAL_BASIS_FILE=$source_file
        export ORCA_EXTERNAL_BASIS_FILE
        return 0
    fi
    printf '%s\n' \
        'lamaGOET: legacy ORCA $DATA basis needs lamagoet-tools; install the full lamaGOET support files or regenerate the basis in the Qt GUI.' >&2
    return 2
}

# Resolve CRYSTAL23's five TOLINTEG values.  Molecular bases exported by BSE
# can contain diffuse functions whose periodic overlap matrix is sensitive to
# CRYSTAL's integral-screening accuracy.  ``auto`` keeps the program default
# for built-in/periodic bases, but uses 8 8 8 8 16 as a conservative screening
# baseline for an explicitly supplied basis.  This changes only numerical
# screening: it does not delete, reorder, recontract, or guarantee linear
# independence of the basis functions.
_lamagoet_crystal_tolinteg() {
    local requested=${1:-auto}
    local external_basis=${2:-false}
    local resolved field

    case "$(_lower "$requested")" in
        auto)
            case "$(_lower "$external_basis")" in
                true|yes|1) resolved="8 8 8 8 16" ;;
                *) return 0 ;;
            esac
            ;;
        default|none|off) return 0 ;;
        *) resolved=$requested ;;
    esac

    # Deliberately use shell word splitting after rejecting every character
    # except digits and whitespace.  This remains compatible with macOS bash
    # 3.2 and prevents an option file from injecting CRYSTAL records.
    case "$resolved" in
        *[!0-9[:space:]]*)
            printf 'lamaGOET: invalid CRYSTAL_TOLINTEG: %s (expected five positive integers, auto, or default)\n' "$requested" >&2
            return 2
            ;;
    esac
    # shellcheck disable=SC2086
    set -- $resolved
    if [ "$#" -ne 5 ]; then
        printf 'lamaGOET: invalid CRYSTAL_TOLINTEG: %s (expected five positive integers, auto, or default)\n' "$requested" >&2
        return 2
    fi
    for field in "$@"; do
        if [ "$field" -lt 1 ] || [ "$field" -gt 99 ]; then
            printf 'lamaGOET: invalid CRYSTAL_TOLINTEG component: %s (allowed range 1-99)\n' "$field" >&2
            return 2
        fi
    done
    printf '%s %s %s %s %s\n' "$1" "$2" "$3" "$4" "$5"
}

# Append the requested SCF energy exponent; blank legacy options retain 7.
# Match the GUI's 1-99 input range, rejecting malformed values before writing.
_lamagoet_write_crystal_toldee() {
    local output_file=${1:-}
    local requested=${2:-7}
    case "$requested" in
        [1-9]|[1-9][0-9]) ;;
        *)
            printf 'lamaGOET: invalid CRYSTAL_TOLDEE: %s (expected an integer from 1 to 99)\n' "$requested" >&2
            return 2
            ;;
    esac
    printf 'TOLDEE\n%s\n' "$requested" >> "$output_file"
}

# Validate and append CRYSTAL23's optional LDREMO overlap-eigenvector removal
# threshold.  CRYSTAL interprets integer n as n x 10^-5.  This is deliberately
# opt-in: unlike TOLINTEG, LDREMO changes the effective variational space by
# removing low-overlap directions.  A blank (or explicit default/none/off)
# value leaves CRYSTAL's normal behaviour untouched.
_lamagoet_write_crystal_ldremo() {
    local output_file=${1:-}
    local requested=${2:-}

    case "$(_lower "$requested")" in
        ""|default|none|off) return 0 ;;
    esac
    case "$requested" in
        *[!0-9]*)
            printf 'lamaGOET: invalid CRYSTAL_LDREMO: %s (expected an integer from 1 to 99, or blank)\n' \
                "$requested" >&2
            return 2
            ;;
    esac
    if [ "$requested" -lt 1 ] || [ "$requested" -gt 99 ]; then
        printf 'lamaGOET: invalid CRYSTAL_LDREMO: %s (allowed range 1-99, or blank)\n' \
            "$requested" >&2
        return 2
    fi
    printf 'LDREMO\n%s\n' "$requested" >> "$output_file"
}

# Validate and append an optional positive-integer CRYSTAL23 size control.
# Empty values deliberately produce no input record, leaving CRYSTAL's own
# compiled default in force.  Restrict the keyword name as well as the value
# because job_options.txt is user-editable and this helper writes input text.
_lamagoet_write_crystal_size() {
    local output_file=${1:-}
    local keyword=${2:-}
    local requested=${3:-}

    [ -n "$requested" ] || return 0
    case "$keyword" in
        BIPOSIZE|ILASIZE) ;;
        *)
            printf 'lamaGOET: invalid CRYSTAL23 size keyword: %s\n' "$keyword" >&2
            return 2
            ;;
    esac
    case "$requested" in
        *[!0-9]*|"")
            printf 'lamaGOET: invalid %s: %s (expected a positive integer or blank)\n' \
                "$keyword" "$requested" >&2
            return 2
            ;;
        *[1-9]*) ;;
        *)
            printf 'lamaGOET: invalid %s: %s (expected a positive integer or blank)\n' \
                "$keyword" "$requested" >&2
            return 2
            ;;
    esac
    printf '%s\n%s\n' "$keyword" "$requested" >> "$output_file"
}

# Write the Hamiltonian and optional SCF spin lock in one place for both
# runners. CRYSTAL23 manual pp128-129/140: SPIN belongs INSIDE DFT, SPINLOCK
# outside it. M-1 is alpha-beta electrons in the calculation cell, not per atom.
# Validate before appending anything. Legacy singlet jobs keep their old input.
_lamagoet_write_crystal_hamiltonian() {
    local output_file=$1 method=$2 multiplicity=${3:-1} cycles=${4:-30}
    local keyword
    if [[ ! "$multiplicity" =~ ^[1-9][0-9]{0,9}$ ]] || \
        (( multiplicity > 2147483647 )); then
        printf 'lamaGOET: Crystal23 MULTIPLICITY must be a positive integer (at most 2147483647)\n' >&2
        return 2
    fi
    keyword=$(_upper "$method")
    if [[ -z "$method" || "$method" == *$'\n'* || "$method" == *$'\r'* ]]; then
        printf 'lamaGOET: Crystal23 METHOD must be a single functional or HF keyword\n' >&2
        return 2
    fi
    if (( multiplicity > 1 )); then
        if [[ ! "$cycles" =~ ^[1-9][0-9]{0,9}$ ]] || (( cycles > 2147483647 )); then
            printf 'lamaGOET: CRYSTAL_SPINLOCK_CYCLES must be a positive integer (at most 2147483647)\n' >&2
            return 2
        fi
        case "$keyword" in
            HF|RHF)
                printf 'lamaGOET: restricted HF conflicts with MULTIPLICITY>1; choose UHF or a DFT functional\n' >&2
                return 2 ;;
        esac
    fi
    case "$keyword" in
        HF|RHF) : ;; # CRYSTAL defaults to RHF.
        UHF) printf '%s\n' "$method" >> "$output_file" ;;
        *)
            printf 'DFT\n' >> "$output_file"
            if (( multiplicity > 1 )); then printf 'SPIN\n' >> "$output_file"; fi
            printf '%s\nEND\n' "$method" >> "$output_file"
            ;;
    esac
    if (( multiplicity > 1 )); then
        printf 'SPINLOCK\n%d %d\n' "$((multiplicity - 1))" "$cycles" >> "$output_file"
    fi
}

# Resolve an executable supplied either as a command name or as a path.  This
# is kept separate from the Crystal launcher so it can be exercised with
# harmless stub runners in the regression tests.
_lamagoet_command_path() {
    local requested=${1:-}
    local resolved=""

    [ -n "$requested" ] || return 1
    case "$requested" in
        */*)
            [ -x "$requested" ] || return 1
            resolved=$requested
            ;;
        *)
            resolved=$(command -v "$requested" 2>/dev/null) || return 1
            ;;
    esac
    printf '%s\n' "$resolved"
}

# Locate OCC's installed data tree when a non-interactive shell did not source
# the user's profile.  OCC can read an explicit orbital JSON file without it,
# but DFT still needs auxiliary fitting bases below OCC_DATA_PATH/basis.  A
# missing path otherwise looks like an external-basis failure after the
# orbital basis has already loaded successfully.
_lamagoet_prepare_occ_data_path() {
    local requested=${1:-occ}
    local executable resolved candidate

    if [ -n "${OCC_DATA_PATH:-}" ] && [ -d "$OCC_DATA_PATH/basis" ]; then
        return 0
    fi
    executable=$(_lamagoet_command_path "$requested") || return 0
    resolved=$("$REALPATH" "$executable" 2>/dev/null) || resolved=$executable
    for candidate in \
        "$(dirname "$resolved")/../../share" \
        "$(dirname "$resolved")/../share/occ" \
        /usr/local/share/occ \
        /usr/local/share
    do
        if [ -d "$candidate/basis" ]; then
            OCC_DATA_PATH=$(cd -P "$candidate" && pwd)
            export OCC_DATA_PATH
            return 0
        fi
    done
    return 0
}

# Find the CRYSTAL23 parallel driver corresponding to the configured serial
# driver.  CRYSTAL_BIN remains runcry23 because that is the correct one-CPU
# interface; a multi-CPU calculation must invoke runPcry23 *once* and pass the
# processor count as its first argument.  Launching N copies of runcry23 under
# mpirun starts N independent serial wrappers and is never correct.
_lamagoet_crystal_parallel_runner() {
    local configured=${1:-}
    local configured_path configured_dir configured_name parallel_name candidate

    if [ -n "${CRYSTAL_PARALLEL_BIN:-}" ]; then
        if candidate=$(_lamagoet_command_path "$CRYSTAL_PARALLEL_BIN"); then
            printf '%s\n' "$candidate"
            return 0
        fi
        printf 'lamaGOET: Crystal23 parallel runner was not found: %s\n' \
            "$CRYSTAL_PARALLEL_BIN" >&2
        return 2
    fi

    if ! configured_path=$(_lamagoet_command_path "$configured"); then
        printf 'lamaGOET: Crystal23 runner was not found: %s\n' "$configured" >&2
        return 2
    fi
    configured_dir=$(dirname "$configured_path")
    configured_name=$(basename "$configured_path")

    case "$configured_name" in
        runcry23)       parallel_name=runPcry23 ;;
        runcry23OMP)    parallel_name=runPcry23OMP ;;
        runPcry23|runPcry23OMP|runMPPcry23|runMPPcry23OMP)
            printf '%s\n' "$configured_path"
            return 0
            ;;
        *)
            printf '%s\n' \
                "lamaGOET: cannot infer a parallel Crystal23 driver from '$configured'." \
                "Set CRYSTAL_PARALLEL_BIN to runPcry23 (or the site's equivalent)." >&2
            return 2
            ;;
    esac

    candidate=$configured_dir/$parallel_name
    if [ -x "$candidate" ]; then
        printf '%s\n' "$candidate"
        return 0
    fi
    if candidate=$(_lamagoet_command_path "$parallel_name"); then
        printf '%s\n' "$candidate"
        return 0
    fi
    printf 'lamaGOET: %s was not found beside %s or on PATH.\n' \
        "$parallel_name" "$configured_path" >&2
    return 2
}

# Some CRYSTAL23 runPcry23 distributions force a machines.LINUX file even for
# a single-host MPI run.  Respect a site-provided file; otherwise make a small
# job-local file.  PBS allocations retain their actual host/slot counts, while
# an interactive Linux/WSL run uses the requested number of localhost slots.
_lamagoet_prepare_crystal_machinefile() {
    local parallel_runner=${1:-}
    local nproc=${2:-}
    local machine_dir machine_file

    case "$nproc" in
        *[!0-9]*|""|0|1) return 0 ;;
    esac
    [ -r "$parallel_runner" ] || return 0
    grep -q 'CRY23P_MACH/machines.LINUX' "$parallel_runner" 2>/dev/null || return 0
    if [ -n "${CRY23P_MACH:-}" ] && [ -s "$CRY23P_MACH/machines.LINUX" ]; then
        return 0
    fi

    machine_dir=$PWD/.lamagoet_crystal_mpi
    machine_file=$machine_dir/machines.LINUX
    mkdir -p "$machine_dir" || {
        printf 'lamaGOET: cannot create Crystal23 MPI host-file directory: %s\n' \
            "$machine_dir" >&2
        return 2
    }
    if [ -n "${PBS_NODEFILE:-}" ] && [ -s "$PBS_NODEFILE" ]; then
        # One PBS_NODEFILE row represents one allocated slot.  Collapse rows
        # into Open MPI's unambiguous "host slots=N" form without reordering
        # the hosts selected by the scheduler.
        awk '
            !seen[$1]++ { order[++n] = $1 }
            { slots[$1]++ }
            END { for (i = 1; i <= n; i++) print order[i], "slots=" slots[order[i]] }
        ' "$PBS_NODEFILE" > "$machine_file"
    else
        printf 'localhost slots=%s\n' "$nproc" > "$machine_file"
    fi
    if [ ! -s "$machine_file" ]; then
        printf 'lamaGOET: Crystal23 MPI host file is empty: %s\n' "$machine_file" >&2
        return 2
    fi
    CRY23P_MACH=$machine_dir
    export CRY23P_MACH
}

# CRYSTAL's vendor drivers duplicate short launcher-status messages to standard
# output and to their own output files.  Keep a successful HAR cycle quiet so
# lamaGOET's "Running ..." / "... ended" markers remain easy to follow.  Leave
# standard error live for MPI/shell failures; if a driver returns an error,
# replay its captured standard output before returning the same status.
_lamagoet_run_crystal_driver_quietly() {
    local capture_file=${1:-}
    local command_status

    shift || true
    [ -n "$capture_file" ] && [ "$#" -gt 0 ] || {
        printf 'lamaGOET: Crystal23 quiet launcher received incomplete arguments.\n' >&2
        return 2
    }
    if ! mkdir -p "$(dirname "$capture_file")"; then
        printf 'lamaGOET: could not create the Crystal23 launcher-log directory.\n' >&2
        return 2
    fi
    if "$@" >"$capture_file"; then
        command_status=0
    else
        command_status=$?
        if [ -s "$capture_file" ]; then
            cat "$capture_file" >&2
        fi
    fi
    return "$command_status"
}

# GUESSP does not validate the old/new atom or shell correspondence. Even a
# geometry-only change can alter CRYSTAL's integral-distribution ordering.
# Until a complete FIXINDEX/reference-geometry workflow is validated, reuse is
# deliberately limited to an unchanged ordered input and a provenance-bound
# restart. A fresh SCF costs iterations, but does not change the physical model.
# No XML/GRED reader or binary density-matrix permutation is involved here.
_lamagoet_crystal_sha256() {
    local value
    if command -v sha256sum >/dev/null 2>&1; then
        value=$(sha256sum "$1") || return 1
    elif command -v shasum >/dev/null 2>&1; then
        value=$(shasum -a 256 "$1") || return 1
    else
        return 1
    fi
    value=${value%% *}
    [ "${#value}" -eq 64 ] || return 1
    case "$value" in *[!0-9a-f]*) return 1 ;; esac
    printf '%s\n' "$value"
}

_lamagoet_crystal_input_signature() (
    # Subshell confines pipefail and local scratch cleanup to this helper.
    set -o pipefail
    [ -s "$1" ] || exit 1
    awk '
        NR == 1 { next } # job title only
        { sub(/\r$/, ""); $1=$1 }
        NR == 2 && $0 != "CRYSTAL" { bad=1 }
        NF && $0 != "GUESSP" { print; last=$0; n++ }
        END { if (bad || n < 6 || last != "END") exit 1 }
    ' "$1" | _lamagoet_crystal_sha256 -
)

_lamagoet_crystal_restart_record_path() {
    printf '.lamagoet_crystal_mpi/%s.restart-provenance\n' "$1"
}

_lamagoet_invalidate_crystal_restart() {
    local record
    record=$(_lamagoet_crystal_restart_record_path "$1")
    mkdir -p "$(dirname "$record")" || return 1
    printf '%s\n' 'INVALID: no completed SCF recorded' > "$record"
    printf '%s\n' '{"status":"invalid_no_completed_source_pair"}' > \
        ".lamagoet_crystal_mpi/$1.guessymp-provenance.json"
}

_lamagoet_record_crystal_restart() {
    local job=$1 context=$2 record temporary input_hash restart_hash context_hash
    _lamagoet_invalidate_crystal_restart "$job" || return 1
    [ -s "$job.f9" ] && [ -s "$job.out" ] || return 1
    grep -q 'SCF ENDED - CONVERGENCE ON ENERGY' "$job.out" || return 1
    if grep -Ei 'ERROR[[:space:]]+\*|(^|[^[:alnum:]_])NaN([^[:alnum:]_]|$)' "$job.out" >/dev/null; then
        return 1
    fi
    input_hash=$(_lamagoet_crystal_input_signature "$job.d12") || return 1
    restart_hash=$(_lamagoet_crystal_sha256 "$job.f9") || return 1
    context_hash=$(printf '%s\n' "$context" | _lamagoet_crystal_sha256 -) || return 1
    record=$(_lamagoet_crystal_restart_record_path "$job")
    temporary=$(mktemp "$record.XXXXXX") || return 1
    if ! printf '%s\n' 'LAMAGOET_CRYSTAL_RESTART_V1' "$input_hash" \
            "$restart_hash" "$context_hash" > "$temporary"; then
        rm -f -- "$temporary"
        return 1
    fi
    mv -f -- "$temporary" "$record" || return 1
    # Retain the unchanged-input record when the narrower route is unsupported.
    # Pair preparation never performs an SCF.
    _lamagoet_guessymp_tool record "$job" "$context" \
        > /dev/null 2> ".lamagoet_crystal_mpi/$job.guessymp-record.log" || true
    return 0
}

_lamagoet_can_reuse_unchanged_crystal_restart() {
    local job=$1 context=$2 record input_hash restart_hash context_hash
    LAMAGOET_CRYSTAL_RESTART_REASON='no valid record of a previous successful SCF'
    record=$(_lamagoet_crystal_restart_record_path "$job")
    [ -r "$record" ] || return 1
    [ "$(sed -n '1p' "$record")" = 'LAMAGOET_CRYSTAL_RESTART_V1' ] || return 1
    [ "$(wc -l < "$record" | tr -d '[:space:]')" = 4 ] || return 1
    # Reject a changed input before hashing a potentially large wavefunction.
    LAMAGOET_CRYSTAL_RESTART_REASON='ordered geometry, basis or calculation settings changed (FIXINDEX reuse is not yet validated)'
    input_hash=$(_lamagoet_crystal_input_signature "$job.d12") || return 1
    [ "$input_hash" = "$(sed -n '2p' "$record")" ] || return 1
    LAMAGOET_CRYSTAL_RESTART_REASON='launcher or processor configuration changed'
    context_hash=$(printf '%s\n' "$context" | _lamagoet_crystal_sha256 -) || return 1
    [ "$context_hash" = "$(sed -n '4p' "$record")" ] || return 1
    LAMAGOET_CRYSTAL_RESTART_REASON='restart file is missing or its checksum changed'
    [ -s "$job.f9" ] || return 1
    restart_hash=$(_lamagoet_crystal_sha256 "$job.f9") || return 1
    [ "$restart_hash" = "$(sed -n '3p' "$record")" ] || return 1
    LAMAGOET_CRYSTAL_RESTART_REASON='unchanged ordered input and verified restart'
    return 0
}

# GUESSYMP support is restricted by source-pair provenance and the exact tested
# runtime. Unknown cases retain the fresh-SCF-from-scratch path.
_lamagoet_guessymp_tool() {
    local python_command
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        python_command=$LAMAGOET_DIR/.venv-qt/bin/python
    else
        python_command=$(command -v python3) || return 2
    fi
    PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" \
        "$python_command" -m lamagoet_tools.crystal_restart "$@"
}

_lamagoet_can_reuse_crystal_restart() {
    local job=$1 context=$2 previous_reason
    LAMAGOET_CRYSTAL_RESTART_KIND=GUESSP
    if _lamagoet_can_reuse_unchanged_crystal_restart "$job" "$context"; then
        return 0
    fi
    previous_reason=$LAMAGOET_CRYSTAL_RESTART_REASON
    mkdir -p .lamagoet_crystal_mpi || return 1
    if _lamagoet_guessymp_tool prepare "$job" "$context" \
        > /dev/null 2> ".lamagoet_crystal_mpi/$job.guessymp-prepare.log"; then
        LAMAGOET_CRYSTAL_RESTART_KIND=GUESSYMP
        LAMAGOET_CRYSTAL_RESTART_REASON='verified source pair and identities/basis/cell; destination integral mapping will be checked'
        return 0
    fi
    LAMAGOET_CRYSTAL_RESTART_REASON="$previous_reason; $(tail -n 1 ".lamagoet_crystal_mpi/$job.guessymp-prepare.log")"
    return 1
}

_lamagoet_promote_crystal_restart() {
    local job=$1 context=$2 folder
    if [ "${LAMAGOET_CRYSTAL_RESTART_KIND:-GUESSP}" = GUESSYMP ]; then
        _lamagoet_guessymp_tool promote "$job" "$context"
        return $?
    fi
    # Keep an unrelated .f13 out of the legacy GUESSP staging path.
    folder=$(mktemp -d ".lamagoet_crystal_mpi/$job.guessp-source.XXXXXX") || return 2
    cp -- "$job.f9" "$folder/restart.f9" || return 2
    sed -i '$iGUESSP' "$job.d12" || return 2
    printf '%s/restart\n' "$folder"
}

_lamagoet_run_crystal23_verified() {
    local configured=$1 nproc=$2 job=$3 restart=$4 adapter launched_ok
    if [ -z "$restart" ] || [ "${LAMAGOET_CRYSTAL_RESTART_KIND:-GUESSP}" != GUESSYMP ]; then
        _lamagoet_run_crystal23 "$configured" "$nproc" "$job" "$restart"
        return $?
    fi
    adapter=$(_lamagoet_guessymp_tool driver "$job" "$configured|$nproc") || return 2
    launched_ok=true
    (export CRYSTAL_PARALLEL_BIN="$adapter"
     _lamagoet_run_crystal23 "$configured" "$nproc" "$job" "$restart") || launched_ok=false
    if [ "$launched_ok" = true ] &&
       _lamagoet_guessymp_tool verify "$job" "$configured|$nproc"; then
        return 0
    fi
    if _lamagoet_guessymp_tool rollback "$job" "$configured|$nproc"; then
        printf '%s\n' 'WARNING: CRYSTAL23 could not map the previous density before SCF. Failed-attempt logs were preserved; retrying the identical geometry with a fresh SCF from scratch (without the previous wavefunction).' >&2
        _lamagoet_run_crystal23 "$configured" "$nproc" "$job" ""
        return $?
    fi
    printf '%s\n' 'ERROR: GUESSYMP failed outside the validated condition for retrying a fresh SCF from scratch; inspect the retained output.' >&2
    return 2
}

# Capture CRYSTAL's own primitive geometry before the first SCF, then keep the
# labelled asymmetric input order stable. This does not authorize GUESSP reuse.
_lamagoet_crystal_cycle_zero() {
    local job_name=$1 cycle=$2 configured=$3 nproc=$4
    local tool=$LAMAGOET_DIR/lamagoet_tools_cli.py
    local python_command folder record identity_cif
    case "$job_name" in
        ""|*/*|*\\*) printf '%s\n' 'lamaGOET: invalid cycle-zero job name' >&2; return 2 ;;
    esac
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        python_command=$LAMAGOET_DIR/.venv-qt/bin/python
    else
        python_command=$(command -v python3) || return 2
    fi
    record=".lamagoet_crystal_cycle0/$job_name.order.json"
    if [ "$cycle" -eq 1 ]; then
        mkdir -p .lamagoet_crystal_cycle0 || return 2
        folder=$(mktemp -d ".lamagoet_crystal_cycle0/$job_name.XXXXXX") || return 2
        "$python_command" "$tool" crystal-geometry prepare \
            "$job_name.d12" "$job_name.fractional.cif1" "$folder" || return 2
        printf '%s\n' 'Running CRYSTAL cycle zero: EXTPRT/TESTGEOM (no basis or SCF)'
        # Resolve a relative launcher before entering the isolated evidence folder.
        configured=$(_lamagoet_command_path "$configured") || return 2
        configured=$(cd "$(dirname "$configured")" && printf '%s/%s\n' "$PWD" "$(basename "$configured")") || return 2
        # Vendor SCF wrappers can complain about absent fort.9 after TESTGEOM;
        # retain that diagnostic without presenting it as an SCF failure.
        if ! (cd "$folder" && export CRY23_INP="$PWD" OUTFILE=out &&
            _lamagoet_run_crystal23 "$configured" "$nproc" geometry "") 2>"$folder/launcher.stderr"; then
            cat "$folder/launcher.stderr" >&2
            return 2
        fi
        "$python_command" "$tool" crystal-geometry accept "$folder" "$record" || return 2
        printf 'CRYSTAL cycle-zero geometry and atom-order record: %s\n' "$folder"
    fi
    identity_cif="$job_name.fractional.cif1"
    # The periodic d12 writer uses the crystallographic asymmetric unit. A grown
    # fragment CIF can use symmetry-related (not just lattice-translated) images.
    # Use this cycle's asymmetric-unit evidence after a fit; this does not change
    # any CIF, atom label, grown molecule or the molecular QC routes.
    if [ "$cycle" -gt 1 ] && [ "${_joint_positive_har:-false}" = true ]; then
        # The joint runner does not overwrite the cycle-zero scratch CIF.
        # Use the ASU that generated this d12. After density reuse the last
        # Tonto counter J is not necessarily the previous SCF counter I-1.
        case "${J:-}" in ''|0|*[!0-9]*) return 2 ;; esac
        identity_cif="$J.tonto_cycle.$job_name/$J.$job_name.fractional.cif1"
        if [ ! -s "$identity_cif" ]; then
            printf 'Missing joint HAR asymmetric unit: %s\n' "$identity_cif" >&2
            return 2
        fi
    elif [ "$cycle" -gt 1 ] && [ -s "$job_name.archive.cif" ]; then
        identity_cif="$job_name.archive.cif"
    fi
    if ! "$python_command" "$tool" crystal-geometry order \
        "$job_name.d12" "$identity_cif" "$record"; then
        # Legacy Tonto can rename a whole fragment. Do not infer correspondence
        # by nearest neighbours or reuse the previous AO density in that case.
        # The current generated input remains valid for a fresh SCF; leave its
        # atom rows alone and invalidate all old restart provenance.
        _lamagoet_invalidate_crystal_restart "$job_name" || return 2
        printf '%s\n' 'WARNING: Crystal23 atom ordering could not be certified; using the current geometry with a fresh SCF guess. See the atom-order JSON diagnostic.' >&2
    fi
    return 0
}

# A serial runcry23 can implicitly run properties when a .d3 survives
# the previous cycle. Expose only SCF inputs; leave both original decks alone.
_lamagoet_crystal_scf_inputs() {
    local job=$1 restart=$2 dir file prefix
    mkdir -p .lamagoet_crystal_mpi || return 2
    dir=$(mktemp -d "$PWD/.lamagoet_crystal_mpi/scf-input.XXXXXX") || return 2
    for prefix in "$job" "$restart"; do
        [ -n "$prefix" ] || continue
        case "/$prefix/" in //*|*/../*) echo 'Invalid CRYSTAL input prefix' >&2; return 2 ;; esac
        if [[ "$prefix" == */* ]]; then mkdir -p -- "$dir/${prefix%/*}" || return 2; fi
        for file in "$prefix".*; do
            [[ -f "$file" && "$file" != *.d3 ]] || continue
            [ ! -L "$dir/$file" ] || continue
            ln -s -- "$PWD/$file" "$dir/$file" || return 2
        done
    done
    [ -s "$dir/$job.d12" ] || return 2
    printf '%s\n' "$dir"
}

# Use only the new .f9, never a previous cycle's formatted wavefunction.
_lamagoet_kred_deck() {
    local job=$1 a=$2 b=$3 dir
    case "$job" in ""|.|..|*[!A-Za-z0-9_.+-]*) return 2 ;; esac
    [[ "$a" =~ ^[1-9][0-9]*$ && "$b" =~ ^[1-9][0-9]*$ ]] || return 2
    [[ -s "$job.f9" && -f "$job.f9" && ! -L "$job.f9" ]] || {
        echo 'KRED verification requires the current CRYSTAL .f9' >&2; return 2;
    }
    mkdir -p .lamagoet_crystal_mpi || return 2
    dir=$(mktemp -d "$PWD/.lamagoet_crystal_mpi/kred-input.XXXXXX") || return 2
    ln -s -- "$PWD/$job.f9" "$dir/$job.f9" || return 2
    printf 'NEWK\n%s %s\n1 0\nCRYAPI_OUT\nEND\n' "$a" "$b" > "$dir/$job.d3" || return 2
    printf '%s\n' "$dir"
}

# Run one CRYSTAL23 SCF calculation using the driver's actual command-line
# contract. The optional fourth argument is the restart prefix used by GUESSP.
_lamagoet_run_crystal23() {
    local configured=${1:-}
    local nproc=${2:-1}
    local job_name=${3:-}
    local restart_name=${4:-}
    local runner

    case "$nproc" in
        *[!0-9]*|""|0)
            printf 'lamaGOET: invalid Crystal23 processor count: %s\n' "$nproc" >&2
            return 2
            ;;
    esac
    [ -n "$job_name" ] || {
        printf 'lamaGOET: Crystal23 job name is empty.\n' >&2
        return 2
    }
    if [ -s "$job_name.d3" ] || [ -s properties.d3 ]; then
        local CRY23_INP
        CRY23_INP=$(_lamagoet_crystal_scf_inputs "$job_name" "$restart_name") || return 2
        export CRY23_INP
    fi

    if [ "$nproc" -eq 1 ]; then
        if ! runner=$(_lamagoet_command_path "$configured"); then
            printf 'lamaGOET: Crystal23 runner was not found: %s\n' "$configured" >&2
            return 2
        fi
        if [ -n "$restart_name" ]; then
            _lamagoet_run_crystal_driver_quietly \
                ".lamagoet_crystal_mpi/$job_name.scf-wrapper.log" \
                "$runner" "$job_name" "$restart_name"
        else
            _lamagoet_run_crystal_driver_quietly \
                ".lamagoet_crystal_mpi/$job_name.scf-wrapper.log" \
                "$runner" "$job_name"
        fi
        return $?
    fi

    runner=$(_lamagoet_crystal_parallel_runner "$configured") || return $?
    _lamagoet_prepare_crystal_machinefile "$runner" "$nproc" || return $?
    if grep -Eq 'set[[:space:]]+MPIDIR[[:space:]]*=[[:space:]]*/usr/bin' \
        "$runner" 2>/dev/null && [ ! -x /usr/bin/mpirun ]; then
        printf '%s\n' \
            "lamaGOET: $runner requires /usr/bin/mpirun, but it is not installed." \
            "Run lamaGOET's install.sh (or install Ubuntu's openmpi-bin package)," \
            "then retry the Crystal23 calculation." >&2
        return 2
    fi
    if [ -n "$restart_name" ]; then
        _lamagoet_run_crystal_driver_quietly \
            ".lamagoet_crystal_mpi/$job_name.scf-wrapper.log" \
            "$runner" "$nproc" "$job_name" "$restart_name"
    else
        _lamagoet_run_crystal_driver_quietly \
            ".lamagoet_crystal_mpi/$job_name.scf-wrapper.log" \
            "$runner" "$nproc" "$job_name"
    fi
}

_lamagoet_crystal_properties_runner() {
    local configured=${1:-}
    local parallel=${2:-false}
    local configured_path configured_dir candidate runner_name

    if ! configured_path=$(_lamagoet_command_path "$configured"); then
        printf 'lamaGOET: Crystal23 runner was not found: %s\n' "$configured" >&2
        return 2
    fi
    configured_dir=$(dirname "$configured_path")
    if [ "$parallel" = true ]; then
        runner_name=runPprop23
    else
        runner_name=runprop23
    fi
    candidate=$configured_dir/$runner_name
    if [ -x "$candidate" ]; then
        printf '%s\n' "$candidate"
        return 0
    fi
    if candidate=$(_lamagoet_command_path "$runner_name"); then
        printf '%s\n' "$candidate"
        return 0
    fi
    printf 'lamaGOET: Crystal23 properties runner was not found: %s\n' \
        "$runner_name" >&2
    return 2
}

# Run CRYSTAL23 properties.  The parallel driver has the same leading NPROC
# convention as runPcry23; the serial driver has no processor-count argument.
# Publish only the current attempt's density; the source prefix can include
# the isolated properties directory, the destination is the SCF job name.
_lamagoet_publish_crystal_density() {
    local prefix=$1 job=$2 ext source destination
    case "$job" in ""|*[!A-Za-z0-9_.+-]*) echo "Invalid CRYSTAL job name" >&2; return 2 ;; esac
    for ext in GRED KRED XML; do
        source=${prefix}_dat.$ext
        [ "$ext" != XML ] || source=$prefix.XML
        destination=$job.$ext
        if [ -L "$source" ] || [ -L "$destination" ] || [ -e "$destination" ]; then
            echo "Refusing conflicting CRYSTAL density publication: $destination" >&2
            return 2
        fi
        if [ -e "$source" ] && { [ ! -f "$source" ] || [ ! -s "$source" ]; }; then
            echo "Invalid CRYSTAL properties output: $source" >&2; return 2
        fi
    done
    for ext in GRED KRED XML; do
        source=${prefix}_dat.$ext
        [ "$ext" != XML ] || source=$prefix.XML
        if [ -f "$source" ]; then mv -- "$source" "$job.$ext" || return 2; fi
    done
}

_lamagoet_run_crystal23_properties() {
    _lamagoet_current_outp=
    local configured=${1:-}
    local nproc=${2:-1}
    local input_name=${3:-}
    local wavefunction_name=${4:-}
    local density_job=${5:-}
    local runner parallel_runner

    case "$nproc" in
        *[!0-9]*|""|0)
            printf 'lamaGOET: invalid Crystal23 properties processor count: %s\n' \
                "$nproc" >&2
            return 2
            ;;
    esac
    if [ "$nproc" -eq 1 ]; then
        runner=$(_lamagoet_crystal_properties_runner "$configured" false) || return $?
        set -- "$input_name" "$wavefunction_name"
    else
        parallel_runner=$(_lamagoet_crystal_parallel_runner "$configured") || return $?
        _lamagoet_prepare_crystal_machinefile "$parallel_runner" "$nproc" || return $?
        runner=$(_lamagoet_crystal_properties_runner "$parallel_runner" true) || return $?
        set -- "$nproc" "$input_name" "$wavefunction_name"
    fi

    local log=".lamagoet_crystal_mpi/$input_name.properties-wrapper.log"
    if [ -z "$density_job" ]; then
        _lamagoet_run_crystal_driver_quietly "$log" "$runner" "$@"
        return $?
    fi
    # Both vendor drivers may also write <input>.f98. Keep the *outputs*
    # away from the SCF restart and read its inputs via CRY23_INP. A new
    # directory on retry also prevents a partial MPI result being reused.
    local work status=0 file dest ext
    case "$input_name" in ""|.|..|*[!A-Za-z0-9_.+-]*) return 2 ;; esac
    case "$runner" in /*) ;; *) runner=$PWD/$runner ;; esac
    mkdir -p .lamagoet_crystal_mpi || return 2
    work=$(mktemp -d "$PWD/.lamagoet_crystal_mpi/$input_name.properties.XXXXXX") || return 2
    log=$PWD/$log
    (
        export CRY23_INP="${kred_inputs:-$PWD}"
        unset OUTFILE
        cd "$work" || exit 2
        _lamagoet_run_crystal_driver_quietly "$log" "$runner" "$@"
    ) || status=$?
    if [ "$status" -ne 0 ]; then
        printf 'Crystal23 properties attempt retained in %s\n' "$work" >&2
        return "$status"
    fi
    if [ -n "${kred_inputs:-}" ] && [ ! -s "$work/$input_name.outp" ]; then
        printf 'Missing current NEWK properties log; attempt retained in %s\n' "$work" >&2
        return 2
    fi
    for ext in outp f13 f98; do
        file=$work/$input_name.$ext
        dest=.lamagoet_crystal_mpi/$input_name.properties.$ext
        [ "$ext" != outp ] || dest=$input_name.outp
        if [ -e "$file" ] || [ -L "$file" ]; then
            if [ -L "$file" ] || [ ! -f "$file" ] || [ -L "$dest" ] || [ -d "$dest" ]; then
                printf 'Invalid properties output or destination: %s\n' "$dest" >&2
                return 2
            fi
            mv -- "$file" "$dest" || return 2
            if [ "$ext" = outp ]; then _lamagoet_current_outp=$dest; fi
        fi
    done
    _lamagoet_publish_crystal_density "$work/$input_name" "$density_job" || return $?
    # Keep any additional vendor artifacts; never recursively clean a job.
    rmdir "$work" 2>/dev/null || printf 'Additional Crystal23 files retained in %s\n' "$work" >&2
    return 0
}

# Report this SCF output, not ENERGIA/RMSD retained from the preceding HAR
# cycle. CRYSTAL's DE is an energy increment, not a density RMSD. This helper
# deliberately does not update the variables used by CHECK_ENERGY.
_lamagoet_report_crystal_energy() {
    awk -v cycle="$2" '
        /SCF ENDED - CONVERGENCE ON ENERGY/ {
            energy = ""
            delta = ""
            for (i = 1; i < NF; i++)
                if ($i == "E(AU)") energy = $(i + 1)
        }
        /^[[:space:]]*TOTAL ENERGY/ {
            for (i = 1; i < NF; i++)
                if ($i == "DE") delta = $(i + 1)
        }
        END {
            if (energy == "") {
                print "WARNING: no converged Crystal23 energy available for cycle " cycle
                exit
            }
            printf "Crystal cycle number %s, final energy is: %s hartree", cycle, energy
            if (delta != "") printf ", final SCF delta E is: %s hartree", delta
            printf "\n"
        }
    ' "$1"
}

# Keep minimal batch jobs consistent with complete_job_options and the Qt controls.
_lamagoet_default_adp_source() {
    if [[ "${CURVED_MODEL:-off}" != off && -z "${CURVED_ELECTRONIC_SOURCE:-}" ]]; then
        CURVED_ELECTRONIC_SOURCE=current_har
        if [[ "${FACTOR_MODE:-off}" != replay && "$(_lower "${IAMTONTO:-false}")" == true &&
              "$(_lower "${ONLYIAMTONTO:-false}")" == true ]]; then
            CURVED_ELECTRONIC_SOURCE=iam
        fi
    fi
}

export -f _upper _lower _lamagoet_gaussian_method_keyword \
    _lamagoet_crystal_tolinteg _lamagoet_write_crystal_toldee _lamagoet_write_crystal_ldremo \
    _lamagoet_write_crystal_size _lamagoet_write_crystal_hamiltonian \
    _lamagoet_command_path _lamagoet_crystal_parallel_runner \
    _lamagoet_prepare_crystal_machinefile \
    _lamagoet_run_crystal_driver_quietly _lamagoet_run_crystal23 \
    _lamagoet_crystal_scf_inputs _lamagoet_kred_deck \
    _lamagoet_crystal_properties_runner _lamagoet_publish_crystal_density _lamagoet_run_crystal23_properties \
    _lamagoet_report_crystal_energy

LAMAGOET_SHELL_ENV_LOADED=1
export LAMAGOET_SHELL_ENV_LOADED
