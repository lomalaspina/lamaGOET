#!/bin/bash
# First-cycle completed-density discovery. Not a USEGUESS implementation.
_lamagoet_qc_python() {
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        printf '%s\n' "$LAMAGOET_DIR/.venv-qt/bin/python"
    else command -v python3; fi
}

_lamagoet_initial_archive_directory() {
    # Preserve cycle-zero evidence before the newly generated input is compared.
    LAMAGOET_ZERO_DIRECTORY="0.tonto_cycle.$JOBNAME"
    # Other backends retain their existing cycle-zero readers until their
    # generated-input/artifact adapters are implemented and validated.
    [ "${SCFCALCPROG:-Crystal14}" = Crystal14 ] || return 0
    if [ -e "$LAMAGOET_ZERO_DIRECTORY" ]; then
        mkdir -p .lamagoet_initial_inputs || return 2
        LAMAGOET_ZERO_DIRECTORY=$(mktemp -d ".lamagoet_initial_inputs/$JOBNAME.XXXXXX") || return 2
    fi
}

_lamagoet_try_completed_crystal() {
    local python_command number status
    # These workflows have different first-input/density contracts. Do not
    # alter their counters or suppress a NEWK/properties calculation.
    [ -n "${LAMAGOET_ZERO_DIRECTORY:-}" ] || return 1
    [ "${POWDER_HAR:-false}" != true ] || return 1
    if [ "${XCW_MODE:-molecular}" = periodic ] &&
       { [ "${XCWONLY:-false}" = true ] || [ "${XWR:-false}" = true ]; }; then
        return 1
    fi
    python_command=$(_lamagoet_qc_python) || return 2
    LAMAGOET_INITIAL_CRYSTAL=true
    # Tonto increments J immediately before running. Its first restart result
    # is numbered I; J therefore holds I-1 while its input is being generated.
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -c \
        'import sys; from lamagoet_qt.qc_archive_restart import next_cycle; print(next_cycle(".",sys.argv[1]))' "$JOBNAME") || return 2
    I=$number
    J=$((number-1))
    LAMAGOET_FIRST_FIT_CIF="$LAMAGOET_ZERO_DIRECTORY/0.$JOBNAME.fractional.cif1"
    if [ "${QC_ARCHIVE_DISCOVERY:-true}" != true ]; then return 1; fi
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_qt.qc_archive_restart \
        --job "$JOBNAME" --input "$JOBNAME.d12" --cif "$LAMAGOET_FIRST_FIT_CIF" \
        --interface "${LAMAGOET_CRYSTAL_DENSITY_INTERFACE:-gred}")
    status=$?
    if [ "$status" -eq 0 ]; then
        case "$number" in ''|*[!0-9]*) echo 'Invalid completed-QC cycle number' >&2; return 2 ;; esac
        I=$number; J=$((number-1))
        ENERGIA=$(grep 'TOTAL ENERGY' "$JOBNAME.out" | tail -n1 | awk '{print $4}')
        RMSD=$(grep 'TOTAL ENERGY' "$JOBNAME.out" | tail -n1 | awk '{print $5}' | sed 's/DE//g')
        echo "Reusing completed CRYSTAL density; first Tonto result will be cycle $I. Existing cycles preserved." | tee -a "$JOBNAME.lst" >&2
    fi
    return "$status"
}
