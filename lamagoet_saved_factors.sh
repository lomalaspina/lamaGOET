# Shared by the local and batch runners. Never execute anything from a table.
_lamagoet_factor_path() {
    local directory="$PWD/$J.tonto_cycle.$JOBNAME"
    [[ "$J" =~ ^[1-9][0-9]*$ && "$JOBNAME" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]] || return 1
    mkdir -- "$directory" || { echo "Preserving existing Tonto cycle: $directory" >&2; return 1; }
    export TONTO_SAVE_FACTORS="$directory/$J.$JOBNAME.tsf"
    echo "Saving static atomic factors at $TONTO_SAVE_FACTORS"
}

_lamagoet_factor_archive() {
    local python=python3
    if [[ -x "$_lamagoet_env_dir/.venv-qt/bin/python" ]]; then python="$_lamagoet_env_dir/.venv-qt/bin/python"; fi
    PYTHONPATH="$_lamagoet_env_dir${PYTHONPATH:+:$PYTHONPATH}" "$python" -m lamagoet_qt.factor_archive "$@"
}

_lamagoet_factor_replay() (
    local options source exe result python=python3
    local -a flags=()
    options=$(realpath -e -- "${LAMAGOET_BATCH_OPTIONS:-./job_options.txt}") || exit 2
    source=$(realpath -e -- "$FACTOR_FILE") || exit 2
    exe=$(command -v "$TONTO") || exit 2
    exe=$(realpath -e -- "$exe") || exit 2
    HKL=$(realpath -e -- "$HKL") || exit 2
    [[ -f "$source" && -f "$HKL" && "$JOBNAME" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*$ ]] || {
        echo 'Choose a valid factor file, reflection file and simple job name.' >&2
        exit 2
    }
    if [[ -x "$_lamagoet_env_dir/.venv-qt/bin/python" ]]; then python="$_lamagoet_env_dir/.venv-qt/bin/python"; fi
    result=$(mktemp -d "$PWD/${JOBNAME}.fixed.XXXXXXXX") || exit 2
    echo "One fixed-partition refinement (no new SCF). Results: $result"
    cd "$result" || exit 2
    cp -- "$options" job_options.snapshot.txt || exit 2
    if [[ "$DISP" == yes && -z "${DISPERSION_COEFFICIENTS:-}" && -s ../DISP_inst.txt ]]; then
        cp ../DISP_inst.txt DISP_inst.txt || exit 2
    fi
    sha256sum -- "$source" "$HKL" "$exe" > inputs.sha256 || exit 2
    if [[ "$source" == *.gz ]]; then
        # The private result directory was just created with mktemp. Only
        # remove the file exclusively created here, never the input archive.
        _lamagoet_factor_archive restore "$source" "$result/.replay.tsf" || exit 2
        local cleanup
        printf -v cleanup 'rm -f -- %q' "$result/.replay.tsf"
        trap "$cleanup" EXIT
        source="$result/.replay.tsf"
        sha256sum -- "$source" > unpacked.sha256 || exit 2
    fi
    PYTHONPATH="$_lamagoet_env_dir${PYTHONPATH:+:$PYTHONPATH}" "$python" -m lamagoet_qt.saved_factors job_options.snapshot.txt "$source" || exit 2
    RESOLVE_H_POSITION_MODEL || exit 2
    NORMALISE_ANHARMONIC_SOLVER_OPTIONS || exit 2
    if [[ "$ISFCF" != true ]]; then _lamagoet_prepare_tonto_hkl || exit 2; fi
    cp -- "$HKL" reflections || exit 2
    HKL=reflections
    # No QC-specific keywords, pre-IAM fit or external wavefunction.
    J=1; SCFCALCPROG=SavedFactors; CIF=reference.cif
    printf '{\n name= %s\n CIF= { file_name= reference.cif }\n process_cif\n' "$JOBNAME" > stdin
    if [[ "$DISP" == yes ]]; then DISPERSION_COEF || exit 2; fi
    CRYSTAL_BLOCK || exit 2
    local mode="${CURVED_MODEL:-off}"
    if [[ "$mode" != off ]]; then
        mode=normal
        flags=(--ha-adp model.nml)
    fi
    echo ' fit_saved_factors' >> stdin
    if [[ "${RESDENS:-false}" == true || "${SHELXL_RESIDUAL_MAP:-false}" == true ]]; then
        RESIDUAL_DENSITY_GRID
        echo ' put_minmax_residual_density' >> stdin
        APPEND_SHELXL_RESIDUAL_MAP >> stdin
    fi
    WRITE_ANHARMONIC_PDF_OPTIONS || exit 2
    echo '}' >> stdin
    export TONTO_READ_FACTORS="$source" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
    if [[ "${LAMBDA_HALF:-false}" =~ ^(true|yes|on|1)$ ]]; then
        echo 'λ/2 replay uses calculated h and 2h factors from the TSF and one measured reflection file.'
    fi
    "$exe" "${flags[@]}" || exit 1
    if [[ "$mode" != normal ]]; then
        grep -q 'Saved-factor structural fit converged' stdout && [[ -s "$JOBNAME.archive.fcf" ]] || exit 1
    fi
    if [[ "${RESDENS:-false}" == true || "${SHELXL_RESIDUAL_MAP:-false}" == true ]]; then
        _lamagoet_update_residual_cifs || exit 1
    fi
    if [[ "$mode" == normal ]]; then
        PYTHONPATH="$_lamagoet_env_dir${PYTHONPATH:+:$PYTHONPATH}" "$python" -m lamagoet_qt.normal_cycle || exit 1
        _lamagoet_list_result "$JOBNAME" stdout --fit --joint --replay --map optional || exit 1
    else
        _lamagoet_list_result "$JOBNAME" stdout --fit --replay --map optional || exit 1
    fi
    echo "Completed one fixed-partition refinement: $result"
)

unset TONTO_READ_FACTORS TONTO_SAVE_FACTORS
case "${FACTOR_MODE:-off}" in
    off) ;;
    save|replay)
        if [[ "${CURVED_MODEL:-off}" != off ]] &&
                ! "$TONTO" --help 2>&1 | grep 'capability: ha_adp_v2 ' >/dev/null; then
            echo 'Selected normal ha_fit needs a build with ha_adp_v2; no fallback.' >&2
            exit 2
        fi
        if ! "$TONTO" --help 2>&1 | grep 'atomic_factors_v1' >/dev/null; then
            echo 'This Tonto executable lacks saved atomic factors support.' >&2
            exit 2
        fi
        if [[ "${CURVED_MODEL:-off}" != off && "${LAMBDA_HALF:-false}" =~ ^(true|yes|on|1)$ ]] &&
                ! "$TONTO" --help 2>&1 | grep 'adp_lambda_half_v1' >/dev/null; then
            echo 'Update Tonto for λ/2 with non-Gaussian ADPs.' >&2
            exit 2
        fi
        if [[ "$FACTOR_MODE" == replay ]]; then
            _lamagoet_factor_replay
            exit $?
        fi
        if [[ "${CURVED_MODEL:-off}" != off && "${CURVED_ELECTRONIC_SOURCE:-}" != current_har ]]; then
            echo 'Save factors during a normal HAR or a current-density joint HAR, not a standalone ADP job.' >&2
            exit 2
        fi
        [[ "${NUMPROCTONTO:-1}" == 1 ]] || { echo 'Saving requires one Tonto process.' >&2; exit 2; } ;;
    *) echo 'Unknown factor mode' >&2; exit 2 ;;
esac
