#!/bin/bash
# First-cycle completed-density discovery. Not a USEGUESS implementation.
_lamagoet_qc_python() {
    if [ -x "$LAMAGOET_DIR/.venv-qt/bin/python" ]; then
        printf '%s\n' "$LAMAGOET_DIR/.venv-qt/bin/python"
    else command -v python3; fi
}

_lamagoet_read_reuse_result() {
    # Receipts belong to attempts, not cycle numbers: use this invocation's
    # exact returned path, never a stale hidden N.tonto_cycle.JOBNAME record.
    local python_command=$1 result=$2
    LAMAGOET_REUSED_CYCLE=$(printf '%s' "$result" | "$python_command" -c 'import json,sys; print(json.load(sys.stdin)["cycle"])') || return 2
    case "$LAMAGOET_REUSED_CYCLE" in ''|*[!0-9]*) echo 'Invalid completed-QC cycle number' >&2; return 2 ;; esac
    [ "$LAMAGOET_REUSED_CYCLE" -gt 0 ] || return 2
    LAMAGOET_REUSE_RECEIPT=$(printf '%s' "$result" | "$python_command" -c 'import json,sys; print(json.load(sys.stdin)["receipt"])') || return 2
    [ -f "$LAMAGOET_REUSE_RECEIPT" ] || return 2
}

_lamagoet_initial_archive_directory() {
    # Preserve cycle-zero evidence before the newly generated input is compared.
    LAMAGOET_ZERO_DIRECTORY="0.tonto_cycle.$JOBNAME"
    # Other backends retain their existing cycle-zero readers until their
    # generated-input/artifact adapters are implemented and validated.
    case "${SCFCALCPROG:-Crystal14}" in
        Crystal14|Gaussian|Orca|OCC|CP2K) ;;
        Tonto) [[ "${_joint_positive_har:-false}" == true ]] || return 0 ;;
        *) return 0 ;;
    esac
    if [ -e "$LAMAGOET_ZERO_DIRECTORY" ]; then
        mkdir -p .lamagoet_initial_inputs || return 2
        LAMAGOET_ZERO_DIRECTORY=$(mktemp -d ".lamagoet_initial_inputs/$JOBNAME.XXXXXX") || return 2
    fi
}

_lamagoet_try_completed_gaussian() {
    [ "$SCFCALCPROG" = Gaussian ] || return 1
    _lamagoet_try_completed_molecular Gaussian com fchk qc_gaussian_archive
}

_lamagoet_try_completed_orca() {
    [ "$SCFCALCPROG" = Orca ] || return 1
    _lamagoet_try_completed_molecular Orca inp molden.input qc_orca_archive
}

_lamagoet_capture_occ_input() {
    local python_command snapshot with_charges=${1:-false}
    LAMAGOET_OCC_INPUT_RECORD=
    python_command=$(_lamagoet_qc_python) || return 0
    if [ -L .lamagoet_occ_inputs ]; then
        echo 'WARNING: OCC archive evidence unavailable: symlinked evidence directory.' >&2
        return 0
    fi
    mkdir -p .lamagoet_occ_inputs || return 0
    snapshot=$(mktemp ".lamagoet_occ_inputs/$JOBNAME.XXXXXX") || return 0
    local args=(--executable "$SCFCALC_BIN" --xyz "$JOBNAME.xyz" --method "$METHOD"
        --basis "$BASISSETG" --charge "$CHARGE" --multiplicity "$MULTIPLICITY"
        --data-directory "${OCC_DATA_PATH:-}" --output "$snapshot")
    if [ "$with_charges" = true ]; then args+=(--point-charges "$JOBNAME.qxyz"); fi
    if PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_tools.occ_archive_contract write "${args[@]}" 2> "$snapshot.capture.log"; then
        LAMAGOET_OCC_INPUT_RECORD=$snapshot
    else
        echo "WARNING: OCC calculation will not be certified for future archive reuse: $(tail -n 1 "$snapshot.capture.log")" >&2
    fi
}

_lamagoet_archive_occ_input() {
    local status=$1 python_command stem="$I.$SCFCALCPROG.cycle.$JOBNAME/$I.$JOBNAME"
    [ -n "${LAMAGOET_OCC_INPUT_RECORD:-}" ] || return 0
    python_command=$(_lamagoet_qc_python) || return 0
    if ! PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_tools.occ_archive_contract archive \
        --input-record "$LAMAGOET_OCC_INPUT_RECORD" --archived-xyz "$stem.xyz" \
        --archived-output "$stem.out" --archived-fchk "$stem.fchk" \
        --exit-code "$status" --destination "$stem.occ-archive.json" 2> "$LAMAGOET_OCC_INPUT_RECORD.archive.log"; then
        echo "WARNING: OCC archive not certified for reuse: $(tail -n 1 "$LAMAGOET_OCC_INPUT_RECORD.archive.log")" >&2
    fi
    return 0
}

_lamagoet_try_completed_occ() {
    [ "$SCFCALCPROG" = OCC ] || return 1
    if [ -z "${LAMAGOET_OCC_INPUT_RECORD:-}" ]; then
        local QC_ARCHIVE_DISCOVERY=false
    fi
    _lamagoet_try_completed_molecular OCC xyz fchk qc_occ_archive "${LAMAGOET_OCC_INPUT_RECORD:-}"
}

_lamagoet_capture_elmo_input() {
    local python_command folder
    LAMAGOET_ELMO_INPUT_RECORD=
    python_command=$(_lamagoet_qc_python) || return 0
    [ ! -L .lamagoet_elmo_inputs ] || return 0
    mkdir -p .lamagoet_elmo_inputs || return 0
    folder=$(mktemp -d ".lamagoet_elmo_inputs/$JOBNAME.XXXXXX") || return 0
    if PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_tools.elmo_archive_contract capture \
        --input-file "$JOBNAME.elmodb.inp" --executable "$SCFCALC_BIN" \
        --charge "$CHARGE" --multiplicity "$MULTIPLICITY" --destination "$folder/input.json" 2> "$folder/capture.log"; then
        LAMAGOET_ELMO_INPUT_RECORD="$folder/input.json"
    else
        echo "WARNING: ELMO transfer will not be certified for future archive reuse: $(tail -n 1 "$folder/capture.log")" >&2
    fi
}

_lamagoet_archive_elmo_input() {
    local status=$1 python_command stem="$I.$SCFCALCPROG.cycle.$JOBNAME/$I.$JOBNAME"
    [ -n "${LAMAGOET_ELMO_INPUT_RECORD:-}" ] || return 0
    python_command=$(_lamagoet_qc_python) || return 0
    cp "$PDB" "$stem.elmodb.pdb" || return 2
    if ! PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_tools.elmo_archive_contract archive \
        --snapshot "$LAMAGOET_ELMO_INPUT_RECORD" --input-file "$stem.elmodb.inp" \
        --pdb-file "$stem.elmodb.pdb" --output-file "$stem.elmodb.out" --fchk-file "$stem.elmodb.fchk" \
        --destination "$stem.elmo-archive.json" --exit-code "$status" 2> "$LAMAGOET_ELMO_INPUT_RECORD.archive.log"; then
        echo "WARNING: ELMO archive not certified for reuse: $(tail -n 1 "$LAMAGOET_ELMO_INPUT_RECORD.archive.log")" >&2
    fi
}

_lamagoet_try_completed_elmo() {
    local python_command number status=1 result
    python_command=$(_lamagoet_qc_python) || return 2
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -c \
        'import sys; from lamagoet_qt.qc_archive_restart import next_cycle; print(next_cycle(".",sys.argv[1],"elmodb"))' "$JOBNAME") || return 2
    if [ -n "${LAMAGOET_ELMO_INPUT_RECORD:-}" ] && [ "${QC_ARCHIVE_DISCOVERY:-true}" = true ] &&
       [ "${USEGAMESS:-false}" != true ] && [ "${INITADP:-false}" != true ] &&
       [ "${IAMTONTO:-false}" != true ] && [ "${SCCHARGES:-false}" != true ] &&
       [ "${POWDER_HAR:-false}" != true ] && [ "${USENOSPHERA2:-false}" != true ] &&
       [ "${XWR:-false}" != true ] && [ "${XCWONLY:-false}" != true ] && [ "${XHALONG:-false}" != true ]; then
        result=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_qt.qc_elmo_archive \
            --job "$JOBNAME" --input "$LAMAGOET_ELMO_INPUT_RECORD" --cif "$PDB" --result-json)
        status=$?
        if [ "$status" -eq 0 ]; then
            _lamagoet_read_reuse_result "$python_command" "$result" || return 2
            number=$LAMAGOET_REUSED_CYCLE
            LAMAGOET_FIRST_FIT_FCHK=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["wavefunction"])' "$LAMAGOET_REUSE_RECEIPT") || return 2
            LAMAGOET_ELMO_INITIAL_FIT=true
            I=$((number-1)); J=$((number-1))
            echo "Reusing completed ELMO transfer; first Tonto result and following new transfer will be cycle $number. No SCF energy is asserted. Existing cycles preserved." | tee -a "$JOBNAME.lst" >&2
        fi
    fi
    if [ "$status" -eq 1 ] && [ "$number" -gt 1 ]; then
        echo 'ERROR: no ELMO transfer was reused; counters unchanged. Existing results are preserved. Use a new working directory or accept a validated archive. No transfer started.' >&2
        return 2
    fi
    return "$status"
}

_lamagoet_try_completed_cp2k() {
    local snapshot=$1 geometry=$2 python_command number status=1 result record
    python_command=$(_lamagoet_qc_python) || return 2
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -c \
        'import sys; from lamagoet_qt.qc_archive_restart import next_cycle; print(next_cycle(".",sys.argv[1],"CP2K"))' "$JOBNAME") || return 2
    if [ -s "$snapshot" ] && [ "${QC_ARCHIVE_DISCOVERY:-true}" = true ] &&
       [ "${CP2K_DENSITY_INTERFACE:-native}" = native ] &&
       [ "${USENOSPHERA2:-false}" != true ] && [ "${XWR:-false}" != true ]; then
        result=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_qt.qc_cp2k_archive \
            --job "$JOBNAME" --input "$snapshot" --cif "$geometry" --result-json)
        status=$?
        if [ "$status" -eq 0 ]; then
            _lamagoet_read_reuse_result "$python_command" "$result" || return 2
            number=$LAMAGOET_REUSED_CYCLE; record=$LAMAGOET_REUSE_RECEIPT
            CP2K_LAST_CYCLE_DIR=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["evidence_directory"])' "$record") || return 2
            CP2K_LAST_OUTPUT=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["output"])' "$record") || return 2
            CP2K_LAST_ENERGY=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["energy"])' "$record") || return 2
            CP2K_DENSITY_SOURCE_CYCLE=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["cycle"])' "$record") || return 2
            CP2K_MOKP_FILE="$CP2K_LAST_CYCLE_DIR/$JOBNAME.mokp"
            CP2K_CSR_PREFIX="$CP2K_LAST_CYCLE_DIR/native-"
            CP2K_TONTO_BASIS_DIR=$CP2K_LAST_CYCLE_DIR
            CP2K_TONTO_BASIS_NAME=cp2k-native
            CP2K_TONTO_BASIS_FILE="$CP2K_LAST_CYCLE_DIR/cp2k-native"
            CP2K_PERIODIC_XML=; CP2K_PERIODIC_MANIFEST=
            CP2K_LAST_RMSD=not_recalculated
            CP2K_RESTART_SOURCE_DIR=$CP2K_LAST_CYCLE_DIR
            LAMAGOET_FIRST_FIT_CIF=$geometry
            I=$((number-1)); J=$((number-1))
            echo "Reusing completed CP2K density from SCF $CP2K_DENSITY_SOURCE_CYCLE; first Tonto result and following new SCF will be cycle $number. Existing cycles preserved." | tee -a "$JOBNAME.lst" >&2
        fi
    fi
    if [ "$status" -eq 1 ] && [ "$number" -gt 1 ]; then
        echo 'ERROR: no completed CP2K density was reused; cycle counters unchanged. Existing numbered results are preserved. Use a new working directory or accept a validated archive. No SCF started.' >&2
        return 2
    fi
    return "$status"
}

_lamagoet_try_completed_molecular() {
    local program=$1 input_extension=$2 wave_extension=$3 module=$4
    local input_path=${5:-$JOBNAME.$input_extension}
    local python_command number status accepted_result record
    python_command=$(_lamagoet_qc_python) || return 2
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -c \
        'import sys; from lamagoet_qt.qc_archive_restart import next_cycle; print(next_cycle(".",sys.argv[1],sys.argv[2]))' "$JOBNAME" "$program") || return 2
    status=1
    # Embedding double-SCF, powder, optimisation and alternate fit engines have
    # distinct handoffs; never pretend they follow the ordinary molecular fit.
    if [ "${QC_ARCHIVE_DISCOVERY:-true}" = true ] &&
       [ "${SCCHARGES:-false}" != true ] && [ "${POWDER_HAR:-false}" != true ] &&
       [ "${USENOSPHERA2:-false}" != true ] && [ "${XWR:-false}" != true ] &&
       [ "${XCWONLY:-false}" != true ] && [ "${XHALONG:-false}" != true ]; then
        accepted_result=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m "lamagoet_qt.$module" \
            --job "$JOBNAME" --input "$input_path" \
            --cif "$LAMAGOET_ZERO_DIRECTORY/0.$JOBNAME.fractional.cif1" --result-json)
        status=$?
        if [ "$status" -eq 0 ]; then
            _lamagoet_read_reuse_result "$python_command" "$accepted_result" || return 2
            number=$LAMAGOET_REUSED_CYCLE
        fi
    fi
    if [ "$status" -eq 0 ]; then
        case "$number" in ''|*[!0-9]*) echo 'Invalid completed-QC cycle number' >&2; return 2 ;; esac
        record=$LAMAGOET_REUSE_RECEIPT
        ENERGIA=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["energy"])' "$record") || return 2
        RMSD='not_recalculated'
        I=$((number-1)); J=$((number-1))
        LAMAGOET_MOLECULAR_SOURCE_CYCLE=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["cycle"])' "$record") || return 2
        if [ "$program" != Orca ]; then
            LAMAGOET_FIRST_FIT_FCHK=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["wavefunction"])' "$record") || return 2
        else
            LAMAGOET_FIRST_FIT_MOLDEN=$("$python_command" -c 'import json,sys; print(json.load(open(sys.argv[1]))["wavefunction"])' "$record") || return 2
        fi
        LAMAGOET_FIRST_FIT_CIF="$LAMAGOET_ZERO_DIRECTORY/0.$JOBNAME.fractional.cif1"
        echo "Reusing completed $program density; first Tonto result and following new SCF will be cycle $number. Existing cycles preserved." | tee -a "$JOBNAME.lst" >&2
    elif [ "$status" -eq 1 ] && [ "$number" -gt 1 ]; then
        echo "ERROR: no completed density was reused; cycle counters unchanged. Existing numbered results are preserved. Start in a new working directory, or accept a validated archive. No SCF was started." | tee -a "$JOBNAME.lst" >&2
        return 2
    fi
    return "$status"
}

_lamagoet_try_completed_crystal() {
    local python_command number status
    local crystal_archive_interface=${LAMAGOET_CRYSTAL_DENSITY_INTERFACE:-gred}
    if [ "${CRYSTAL_CHECK_KRED:-false}" = true ]; then
        [ "$crystal_archive_interface" = gred ] || return 2
        crystal_archive_interface=gred+kred
    fi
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
    # Compute a possible destination without changing the live counters.
    # Only a validated archive AND explicit Yes may advance I/J.
    number=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -c \
        'import sys; from lamagoet_qt.qc_archive_restart import next_cycle; print(next_cycle(".",sys.argv[1]))' "$JOBNAME") || return 2
    LAMAGOET_FIRST_FIT_CIF="$LAMAGOET_ZERO_DIRECTORY/0.$JOBNAME.fractional.cif1"
    status=1
    if [ "${QC_ARCHIVE_DISCOVERY:-true}" = true ]; then
        # Keep the proposed number when discovery returns no printed cycle.
        local accepted_result
        accepted_result=$(PYTHONPATH="$LAMAGOET_DIR${PYTHONPATH:+:$PYTHONPATH}" "$python_command" -m lamagoet_qt.qc_archive_restart \
            --job "$JOBNAME" --input "$JOBNAME.d12" --cif "$LAMAGOET_FIRST_FIT_CIF" \
            --interface "$crystal_archive_interface" --result-json)
        status=$?
        if [ "$status" -eq 0 ]; then
            _lamagoet_read_reuse_result "$python_command" "$accepted_result" || return 2
            number=$LAMAGOET_REUSED_CYCLE
        fi
    fi
    if [ "$status" -eq 0 ]; then
        case "$number" in ''|*[!0-9]*) echo 'Invalid completed-QC cycle number' >&2; return 2 ;; esac
        # Tonto increments J on entry; the NEXT new SCF increments I on entry.
        # Reusing source SCF1 therefore gives Tonto2, then new SCF2, not SCF3.
        I=$((number-1)); J=$((number-1))
        ENERGIA=$(grep 'TOTAL ENERGY' "$JOBNAME.out" | tail -n1 | awk '{print $4}')
        RMSD=$(grep 'TOTAL ENERGY' "$JOBNAME.out" | tail -n1 | awk '{print $5}' | sed 's/DE//g')
        if [ "${USEGUESS:-false}" = true ]; then
            # Completed-density reuse and a future SCF guess are separate
            # decisions. Certify the restored source only through a fresh,
            # cheap binary/format/geometry/spin check, never by fabricating the
            # producer's runtime or bypassing the normal eligibility checks.
            mkdir -p .lamagoet_crystal_mpi || return 2
            if _lamagoet_guessymp_tool adopt "$JOBNAME" "${SCFCALC_BIN}|${NUMPROC}" \
                "$LAMAGOET_REUSE_RECEIPT" \
                > /dev/null 2> ".lamagoet_crystal_mpi/$JOBNAME.archive-restart.log"; then
                echo 'Restored wavefunction certified as a candidate for the next SCF guess; destination mapping is still required.' >&2
            else
                echo "WARNING: completed density was reused, but a future SCF guess was not certified: $(tail -n 1 ".lamagoet_crystal_mpi/$JOBNAME.archive-restart.log")" >&2
            fi
        fi
        echo "Reusing completed CRYSTAL density; first Tonto result and following new SCF will be cycle $number. Existing cycles preserved." | tee -a "$JOBNAME.lst" >&2
    elif [ "$status" -eq 1 ] && [ "$number" -gt 1 ]; then
        echo "ERROR: no completed density was reused; cycle counters remain I=${I:-1}, J=${J:-0}. Existing numbered results are preserved. Start a fresh calculation in a new working directory, or accept a validated archive. No SCF was started." | tee -a "$JOBNAME.lst" >&2
        return 2
    fi
    return "$status"
}
