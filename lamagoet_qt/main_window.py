"""Main Qt window for lamaGOET."""

from __future__ import annotations

from collections import OrderedDict
import hashlib
import math
import os
import platform
from pathlib import Path
import re
import signal
import shutil
import subprocess

from PySide6.QtCore import QTimer, Qt
from PySide6.QtGui import QAction, QGuiApplication, QIcon, QIntValidator, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QAbstractSpinBox,
    QComboBox,
    QSplashScreen,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QStatusBar,
    QTabWidget,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from .basis_exchange import (
    BasisExchangeError,
    basis_exchange_output_filename,
    common_preferred_basis,
    compatible_basis_names,
    render_mixed_basis,
)
from .cluster import SubmissionError, write_pbs_script
from . import discovery
from .diffraction_geometry import scan_cif_geometry
from .crystal import (
    CifError,
    CrystalStructure,
    DisplayAtom,
    crystal23_spacegroup_record,
    write_grown_cif,
)
from .dispersion import (
    DispersionCoefficient,
    DispersionError,
    calculate_dispersion,
    parse_overrides,
    resolve_dispersion,
    serialize_coefficients,
    serialize_overrides,
)
from .job_options import cp2k_basis_names, load_job_options, save_job_options
from .viewer import StructureView
from .curved_controls import CurvedControls
from .gc_controls import GCGroupControls
from .gc_groups import groups_from_options, validate_targets as validate_gc_targets
from .curved_job import harmonic_start_block, validate_options as validate_curved_options


PROGRAMS = (
    ("Gaussian", "Gaussian"),
    ("Orca", "Orca"),
    ("OCC", "OCC"),
    ("Tonto", "Tonto"),
    ("ELMO database", "elmodb"),
    ("CP2K periodic (all-electron GAPW)", "CP2K"),
    ("Crystal23", "Crystal14"),
    ("SC cluster optimization: Gaussian + Tonto", "optgaussian"),
    ("SC cluster optimization: Orca + Tonto", "optorca"),
)

MERG_DESCRIPTIONS = {
    0: "Keep every observation with its original Miller indices; do not merge.",
    1: "Put indices in the standard setting, but keep observations unmerged.",
    2: "Merge space-group equivalents; keep Friedel pairs separate in non-centrosymmetric space groups (default).",
    3: "Merge space-group equivalents and Friedel opposites.",
    4: "As MERG 3, and disable anomalous-scattering corrections (f'' = 0).",
}

METHODS = {
    # HAR always asks Tonto to reconstruct atom-centred form factors.  Keep
    # each external-program menu to methods for which Tonto has the matching
    # all-electron exchange/correlation implementation; the boxes remain
    # editable for expert use, but unsupported methods are no longer suggested.
    "Gaussian": (
        "rhf", "uhf", "blyp", "ublyp", "b3lyp", "ub3lyp",
        "PBEPBE", "uPBEPBE",
    ),
    "Orca": ("RHF", "UHF", "BLYP", "B3LYP", "PBE"),
    "OCC": ("rhf", "uhf", "blyp", "b3lyp", "pbe"),
    "Tonto": (
        "rhf", "uhf", "blyp", "ublyp", "b3lyp", "ub3lyp", "pbe", "upbe",
    ),
    "Crystal14": ("rhf", "uhf", "PBE", "BLYP", "B3LYP"),
}
METHODS["optgaussian"] = METHODS["Gaussian"]
METHODS["optorca"] = METHODS["Orca"]
METHODS["elmodb"] = METHODS["Tonto"]

GAUSSIAN_METHOD_ALIASES = {
    "pbe": "PBEPBE",
    "pbepbe": "PBEPBE",
    "upbe": "uPBEPBE",
    "upbepbe": "uPBEPBE",
    "pbe0": "PBE1PBE",
    "pbe1pbe": "PBE1PBE",
    "upbe0": "uPBE1PBE",
    "upbe1pbe": "uPBE1PBE",
}


def gaussian_method_keyword(method: str) -> str:
    """Return Gaussian's canonical route keyword, accepting legacy aliases."""

    stripped = method.strip()
    return GAUSSIAN_METHOD_ALIASES.get(stripped.casefold(), stripped)

GAUSSIAN_BASIS = (
    "STO-3G", "STO-6G", "3-21G", "3-21G(d)", "3-21++G(d)", "4-31G",
    "6-21G", "6-31G", "6-31G(d)", "6-31G(d,p)", "6-31G(2d)",
    "6-31G(2d,p)", "6-31G(2df,p)", "6-31G(2df,2p)", "6-31+G",
    "6-31+G(d)", "6-31+G(d,p)", "6-31++G", "6-31++G(d)",
    "6-31++G(d,p)", "6-311G", "6-311G(d)", "6-311G(d,p)",
    "6-311G(2d,p)", "6-311G(2d,2p)", "6-311G(2df,2p)",
    "6-311G(2df,2pd)", "6-311+G(d)", "6-311+G(d,p)",
    "6-311++G(d,p)", "6-311++G(2d,2p)", "D95", "D95V", "D95V+",
    "D95++", "SHC", "CEP-4G", "CEP-31G", "CEP-121G", "LANL2MB",
    "LANL2DZ", "SDD", "DGDZVP", "DGDZVP2", "DGTZVP", "MIDI", "UGBS",
    "EPR-II", "EPR-III", "cc-pVDZ", "cc-pVTZ", "cc-pVQZ", "cc-pV5Z",
    "cc-pV6Z", "aug-cc-pVDZ", "aug-cc-pVTZ", "aug-cc-pVQZ",
    "aug-cc-pV5Z", "aug-cc-pV6Z", "cc-pCVDZ", "cc-pCVTZ", "cc-pCVQZ",
    "aug-cc-pCVDZ", "aug-cc-pCVTZ", "aug-cc-pCVQZ", "Def2SVP",
    "Def2TZVP", "Def2TZVPP", "Def2QZVP", "Def2QZVPP", "Gen", "GenECP",
)

ORCA_BASIS = (
    "STO-3G", "MINI", "MINIS", "MINIX", "MIDI", "3-21G", "3-21GSP",
    "4-22GSP", "6-31G", "6-31G(d)", "6-31G(d,p)", "6-31G(2d)",
    "6-31G(2d,p)", "6-31G(2d,2p)", "6-31G(2df)", "6-31G(2df,2p)",
    "6-31+G(d)", "6-31++G(d,p)", "6-311G", "6-311G(d)",
    "6-311G(d,p)", "6-311++G(d,p)", "SV", "SV(P)", "SVP", "TZV",
    "TZV(P)", "TZVP", "TZVPP", "QZVP", "def2-SV(P)", "def2-SVP",
    "def2-SVPD", "def2-TZVP", "def2-TZVPP", "def2-TZVPD",
    "def2-TZVPPD", "def2-QZVP", "def2-QZVPP", "def2-QZVPD",
    "def2-QZVPPD", "ma-def2-SVP", "ma-def2-TZVP", "ma-def2-TZVPP",
    "cc-pVDZ", "cc-pVTZ", "cc-pVQZ", "cc-pV5Z", "cc-pV6Z",
    "aug-cc-pVDZ", "aug-cc-pVTZ", "aug-cc-pVQZ", "aug-cc-pV5Z",
    "cc-pCVDZ", "cc-pCVTZ", "cc-pCVQZ", "cc-pwCVDZ", "cc-pwCVTZ",
    "cc-pwCVQZ", "pc-0", "pc-1", "pc-2", "pc-3", "pc-4", "aug-pc-0",
    "aug-pc-1", "aug-pc-2", "aug-pc-3", "Sapporo-DZP-2012",
    "Sapporo-TZP-2012", "Sapporo-QZP-2012", "Partridge-1", "Partridge-2",
    "Partridge-3", "Partridge-4", "x2c-SVPall", "x2c-TZVPall",
    "x2c-TZVPPall", "x2c-QZVPall", "ZORA-def2-SVP", "ZORA-def2-TZVP",
    "ZORA-def2-TZVPP", "DKH-def2-SVP", "DKH-def2-TZVP",
    "DKH-def2-TZVPP",
)

TONTO_BASIS = (
    "STO-3G", "3-21G", "6-31G(d)", "6-31G(d,p)", "6-311++G(2d,2p)",
    "6-311G(d,p)", "ahlrichs-polarization", "aug-cc-pVDZ",
    "aug-cc-pVQZ", "aug-cc-pVTZ", "cc-pVDZ", "cc-pVQZ", "cc-pVTZ",
    "Clementi-Roetti", "Coppens", "def2-SVP", "def2-SV(P)", "def2-TZVP",
    "def2-TZVPP", "DZP", "DZP-DKH", "pVDZ-Ahlrichs", "pob-TZVP-rev2",
    "Sadlej+", "Sadlej-PVTZ", "Spackman-DZP+", "Thakkar", "TZP-DKH",
    "vanLenthe-Baerends", "VTZ-Ahlrichs",
)

BASIS = {
    "Gaussian": GAUSSIAN_BASIS,
    "Orca": ORCA_BASIS,
    "OCC": ("STO-3G", "3-21G", "6-31G", "6-31G(d)", "cc-pVDZ", "cc-pVTZ"),
    "Tonto": TONTO_BASIS,
    "elmodb": TONTO_BASIS,
    "Crystal14": (
        "STO-3G", "STO-6G", "POB-DZVP", "POB-DZVPP", "POB-TZVP",
        "POB-DZVP-REV2", "POB-TZVP-REV2",
    ),
}

CP2K_FUNCTIONALS = ("BLYP", "PBE")
PERIODIC_XCW_REFERENCE_METHODS = (
    ("BLYP", "BLYP"),
    ("PBE", "PBE"),
    ("HF (experimental finite-lattice exchange)", "HF"),
    ("PBE0 (experimental finite-lattice exchange)", "PBE0"),
)


def _editable_combo() -> QComboBox:
    widget = QComboBox()
    widget.setEditable(True)
    widget.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
    return widget


def re_is_cif_path(path: Path) -> bool:
    return path.name.lower().endswith((".cif", ".cif1", ".cif2"))


def _bool_text(value: bool) -> str:
    return "true" if value else "false"


from .reflection_options import (
    parse_omit_reflections as _parse_omit_reflections,
    format_omit_reflections as _format_omit_reflections,
)


def _is_dkh_named_basis(name: str) -> bool:
    """Return whether *name* explicitly identifies a DKH basis family.

    Gaussian's ``int=dkh`` changes the Hamiltonian, but it does not make an
    ordinary non-relativistic contraction suitable for DKH.  Keep this check
    deliberately conservative: an unmarked custom basis needs the explicit
    user confirmation exposed beside the external-basis controls.
    """

    return bool(
        re.search(
            r"(?:dkh|(?:^|[-_ ])dk(?:$|[-_ 0-9]))",
            name.strip(),
            flags=re.IGNORECASE,
        )
    )


def _dialog_options() -> QFileDialog.Option:
    """File-dialog options appropriate to this platform.

    macOS draws the native panel through Finder, which hides /usr/local/bin,
    /opt and every dotted directory.  Quantum-chemistry executables and basis
    directories usually live in exactly those places, so the native panel
    makes them unreachable: the user can see no way to select their Tonto
    binary.  Qt's own dialog shows them, so ask for it on macOS only.

    Linux and Windows keep the native dialog, which behaves correctly there.
    """

    if platform.system() == "Darwin":
        return QFileDialog.Option.DontUseNativeDialog
    return QFileDialog.Option(0)


class MainWindow(QMainWindow):
    def __init__(
        self,
        option_path: str | Path = "job_options.txt",
        *,
        submission_mode: str = "local",
    ):
        super().__init__()
        if submission_mode not in {"local", "cluster"}:
            raise ValueError(f"unknown submission mode: {submission_mode}")
        self.submission_mode = submission_mode
        self.setWindowTitle("lamaGOET Qt — HAR setup and structure grow")
        self.setWindowIcon(_application_icon())
        self._resize_to_screen()
        self.option_path = Path(option_path).resolve()
        self.saved_options: "OrderedDict[str, str]" = OrderedDict()
        self.structure: CrystalStructure | None = None
        self._last_structure_with_adps: CrystalStructure | None = None
        self.visible_atoms: list[DisplayAtom] = []
        self.current_grow_description = "asymmetric unit"
        self._displayed_cif: Path | None = None
        self._latest_cif_stamp: tuple[Path, tuple[int, int, str | None]] | None = None
        self._initial_cif: Path | None = None
        self._cif_watch_baseline: dict[Path, tuple[int, int, str | None]] = {}
        self._live_cif_update_count = 0
        self.local_process: subprocess.Popen | None = None
        self.cluster_job_id: str | None = None
        self._dispersion_manual_overrides: dict[str, tuple[float, float]] = {}
        self._anharmonic_pdf_selected_atoms: list[str] = []
        self._build_ui()
        self.load_options(self.option_path)
        self.cif_timer = QTimer(self)
        self.cif_timer.setInterval(2500)
        self.cif_timer.timeout.connect(self._refresh_latest_cif)
        self.cif_timer.start()

    def _resize_to_screen(self) -> None:
        """Open as large as the screen comfortably allows.

        The setup form carries long filesystem paths, so a window sized for a
        small laptop truncates them everywhere.  Prefer a generous size but
        never exceed the available desktop area.
        """

        screen = QGuiApplication.primaryScreen()
        if screen is None:
            self.resize(1420, 860)
            return
        available = screen.availableGeometry()
        width = min(1700, int(available.width() * 0.94))
        height = min(1040, int(available.height() * 0.92))
        self.resize(max(width, 1000), max(height, 700))

    def _show_full_text_in_tooltips(self) -> None:
        """Mirror each text box's contents into its tooltip.

        Paths are routinely longer than the box that holds them.  Rather than
        shrink the font, let the user hover to read the whole value.  Widgets
        that already carry an explanatory tooltip keep it, and the editable
        part of a combo box is left alone so its own help survives.
        """

        for line_edit in self.findChildren(QLineEdit):
            # Combo boxes and spin boxes own an internal QLineEdit.  Leave both
            # alone: the combo keeps its own help text, and the spin box's
            # internal editor rejects the connection outright.
            if isinstance(line_edit.parent(), (QComboBox, QAbstractSpinBox)):
                continue
            if line_edit.toolTip():
                continue
            line_edit.setToolTip(line_edit.text())
            line_edit.textChanged.connect(line_edit.setToolTip)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_settings_width_initialized", False):
            self._settings_width_initialized = True
            QTimer.singleShot(0, self._fit_settings_panel_width)

    def _fit_settings_panel_width(self) -> None:
        """Fit the visible setup forms once on opening/program selection.

        Do not impose a fixed minimum or resize on every repaint: users can
        still drag the divider freely. Small screens retain horizontal scroll.
        Measure after Qt has applied the selected program's visibility/font.
        """
        if not self.isVisible():
            return
        tabs = self.main_splitter.widget(0)
        required = 0
        for index in range(tabs.count()):
            page = tabs.widget(index)
            if not isinstance(page, QScrollArea):
                continue
            content = page.widget()
            content.layout().activate()
            # Include the scrollbar, scroll frame, and tab frame, even on a
            # currently hidden tab; its controls should not be cut on opening.
            chrome = page.verticalScrollBar().sizeHint().width() + 2 * page.frameWidth() + 8
            required = max(required, content.minimumSizeHint().width() + chrome)
        total = sum(self.main_splitter.sizes())
        if total <= 0:
            return
        left = min(max(required, round(total * 0.46)), max(0, total - 300))
        self.main_splitter.setSizes([left, total - left])

    #: The schema defaults, which mean "nobody has set this".
    _PLACEHOLDER_TONTO = {"", "tonto"}
    _PLACEHOLDER_BASIS = {"", "/usr/local/bin/basis_sets"}

    def _fill_in_tonto_paths(self) -> None:
        """Point at the local Tonto, if the user has not chosen one.

        job_options.txt always contains every key, so an untouched file still
        carries TONTO="tonto" and BASISSETDIR="/usr/local/bin/basis_sets".
        Neither is useful: Tonto is normally run from its build tree and is not
        on PATH, and no Tonto has ever created /usr/local/bin/basis_sets -
        built in place it keeps the basis sets beside the source, installed it
        puts them under share/tonto. So both fields had to be filled in by hand
        before anything would run.

        Only placeholder values are replaced. Anything the user typed, or that
        came from a saved job, is left alone.
        """

        if self.tonto_bin.text().strip() in self._PLACEHOLDER_TONTO:
            if not shutil.which(self.tonto_bin.text().strip() or "tonto"):
                found = discovery.find_tonto_executable()
                if found:
                    self.tonto_bin.setText(str(found))

        basis = discovery.find_basis_sets(self.tonto_bin.text().strip())
        if basis:
            for widget in (self.basis_directory, self.xcw_basis_directory):
                # Only replace a placeholder. A path the user typed is left
                # alone even if it does not exist yet: they may be preparing a
                # job for a cluster, where it will.
                if widget.text().strip() in self._PLACEHOLDER_BASIS:
                    widget.setText(str(basis))

    def _build_ui(self) -> None:
        toolbar = QToolBar("Job")
        toolbar.setMovable(False)
        self.addToolBar(toolbar)
        open_options = QAction("Open options", self)
        open_options.triggered.connect(self.choose_options)
        toolbar.addAction(open_options)
        save_options_action = QAction("Save options", self)
        save_options_action.triggered.connect(self.save_options)
        toolbar.addAction(save_options_action)
        save_as = QAction("Save options as…", self)
        save_as.triggered.connect(self.save_options_as)
        toolbar.addAction(save_as)
        toolbar.addSeparator()
        open_cif_action = QAction("Open CIF", self)
        open_cif_action.triggered.connect(self.choose_cif)
        toolbar.addAction(open_cif_action)
        export_action = QAction("Export grown CIF", self)
        export_action.triggered.connect(self.export_grown_cif)
        toolbar.addAction(export_action)
        experimental_menu = self.menuBar().addMenu("Experimental")
        disorder_action = QAction("Molecular disorder HAR…", self)
        disorder_action.triggered.connect(self._open_disorder_har)
        experimental_menu.addAction(disorder_action)

        central = QWidget()
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 8, 0, 0)
        central_layout.setSpacing(8)

        self.logo_label = QLabel()
        self.logo_label.setObjectName("lamaGOETHeaderLogo")
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge = QPixmap(str(Path(__file__).resolve().parents[1] / LOGO_IMAGE))
        if not badge.isNull():
            height = 3 * QLineEdit().sizeHint().height()
            self.logo_label.setPixmap(
                badge.scaledToHeight(
                    height, Qt.TransformationMode.SmoothTransformation
                )
            )
            self.logo_label.setToolTip("lamaGOET")
        self.header_row = QWidget()
        self.header_layout = QHBoxLayout(self.header_row)
        self.header_layout.setContentsMargins(12, 0, 12, 0)
        self.header_layout.addWidget(self.logo_label)
        self.header_layout.addStretch(1)
        central_layout.addWidget(self.header_row)

        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.addWidget(self._job_panel())
        self.main_splitter.addWidget(self._structure_panel())
        # The setup form holds long filesystem paths and needs the width more
        # than the structure view does, so give it close to half the window.
        total = max(self.width(), 1200)
        self.main_splitter.setSizes([int(total * 0.46), int(total * 0.54)])
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setOpaqueResize(True)
        self.main_splitter.setHandleWidth(14)
        self.main_splitter.setStretchFactor(0, 2)
        self.main_splitter.setStretchFactor(1, 3)
        self.main_splitter.setStyleSheet(
            "QSplitter::handle:horizontal {"
            " background: #8c98a3; border-left: 4px solid #d9dfe4;"
            " border-right: 4px solid #d9dfe4; }"
            "QSplitter::handle:horizontal:hover,"
            " QSplitter::handle:horizontal:pressed { background: #287fb8; }"
        )
        handle = self.main_splitter.handle(1)
        handle.setCursor(Qt.CursorShape.SplitHCursor)
        handle.setToolTip("Drag to resize the setup and structure panels")
        central_layout.addWidget(self.main_splitter, 1)
        self.setCentralWidget(central)
        self.setStatusBar(QStatusBar())
        self._show_full_text_in_tooltips()

    def _job_panel(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        content = QWidget()
        layout = QVBoxLayout(content)

        job_group = QGroupBox("Job and input")
        job_form = QFormLayout(job_group)
        self.job_name = QLineEdit("my_job")
        self.job_name.editingFinished.connect(self._reset_cif_watch_baseline)
        job_form.addRow("Job name", self.job_name)
        self.program = QComboBox()
        for label, value in PROGRAMS:
            self.program.addItem(label, value)
        self.program.currentIndexChanged.connect(self._program_changed)
        self.program.activated.connect(self._program_activated)
        job_form.addRow("SCF program", self.program)
        # Discovery now happens after the first actual input has been written,
        # not when a CIF is selected. Retain no hidden legacy source selection.
        self.qc_reuse_directory = QLineEdit(self)
        self.qc_reuse_directory.hide()
        self.qc_archive_note = QLabel('Completed CRYSTAL cycles in this working directory are checked after writing the first input. Exact successful matches prompt before reuse.')
        self.qc_archive_note.setWordWrap(True)
        job_form.addRow(self.qc_archive_note)

        cif_row = QWidget()
        cif_layout = QHBoxLayout(cif_row)
        cif_layout.setContentsMargins(0, 0, 0, 0)
        self.cif_path = QLineEdit()
        self.cif_path.editingFinished.connect(self._load_cif_from_field)
        cif_layout.addWidget(self.cif_path)
        cif_button = QPushButton("Browse…")
        cif_button.clicked.connect(self.choose_cif)
        cif_layout.addWidget(cif_button)
        job_form.addRow("CIF or PDB", cif_row)
        self.complete_structure = QCheckBox("Complete molecule(s) in CIF with Tonto")
        self.complete_structure.setToolTip(
            "Uses the established COMPLETESTRUCT/defragment path in the runners."
        )
        job_form.addRow("", self.complete_structure)

        self.initial_adp_group = QGroupBox(
            "ELMO initial coordinates and displacement parameters"
        )
        initial_adp_layout = QGridLayout(self.initial_adp_group)
        self.initial_adp = QCheckBox(
            "Load precise ADPs and coordinates from a CIF"
        )
        self.initial_adp.toggled.connect(self._initial_adp_changed)
        initial_adp_layout.addWidget(self.initial_adp, 0, 0, 1, 3)
        self.initial_adp_path = QLineEdit()
        initial_adp_layout.addWidget(self.initial_adp_path, 1, 0, 1, 2)
        self.initial_adp_button = QPushButton("Browse…")
        self.initial_adp_button.clicked.connect(self.choose_initial_adp)
        initial_adp_layout.addWidget(self.initial_adp_button, 1, 2)
        job_form.addRow(self.initial_adp_group)

        self.hkl_row = QWidget()
        hkl_layout = QHBoxLayout(self.hkl_row)
        hkl_layout.setContentsMargins(0, 0, 0, 0)
        self.hkl_path = QLineEdit()
        hkl_layout.addWidget(self.hkl_path)
        hkl_button = QPushButton("Browse…")
        hkl_button.clicked.connect(self.choose_hkl)
        hkl_layout.addWidget(hkl_button)
        self.hkl_label = QLabel("Reflection file")
        job_form.addRow(self.hkl_label, self.hkl_row)

        self.header_group = QGroupBox("Tonto reflection-file header")
        header_layout = QGridLayout(self.header_group)
        self.write_header = QCheckBox("Write header")
        self.write_header.toggled.connect(self._header_changed)
        header_layout.addWidget(self.write_header, 0, 0)
        self.header_on_f = QRadioButton("on F")
        self.header_on_f2 = QRadioButton("on F²")
        self.header_on_f.setChecked(True)
        header_layout.addWidget(self.header_on_f, 0, 1)
        header_layout.addWidget(self.header_on_f2, 0, 2)
        header_layout.addWidget(QLabel("MERG code"), 1, 0)
        self.merg_code = QComboBox()
        for code in range(5):
            self.merg_code.addItem(str(code), code)
        self.merg_code.setToolTip("SHELXL-compatible reflection merging mode")
        self.merg_code.currentIndexChanged.connect(self._update_merg_description)
        header_layout.addWidget(self.merg_code, 1, 1, 1, 2)
        self.merg_description = QPlainTextEdit()
        self.merg_description.setReadOnly(True)
        self.merg_description.setMaximumHeight(68)
        self.merg_description.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.merg_description.setToolTip(
            "Tonto applies this rule to the unmerged reflection observations "
            "before refinement."
        )
        header_layout.addWidget(self.merg_description, 2, 0, 1, 3)
        job_form.addRow(self.header_group)

        self.method_label = QLabel("Method")
        self.method = _editable_combo()
        job_form.addRow(self.method_label, self.method)
        self.basis_label = QLabel("Basis set")
        self.basis = _editable_combo()
        job_form.addRow(self.basis_label, self.basis)
        self.periodic_basis_warning = QLabel(
            "Periodic-basis warning: all-electron is required, but it is not "
            "sufficient. A molecular, Tonto-library, or Basis Set Exchange "
            "basis can contain diffuse functions that become linearly "
            "dependent in a solid. Prefer a periodic-optimized basis and "
            "validate the overlap/SCF diagnostics in Crystal23 or CP2K; "
            "manual import does not make a basis periodic-safe."
        )
        self.periodic_basis_warning.setObjectName("periodicBasisWarning")
        self.periodic_basis_warning.setWordWrap(True)
        self.periodic_basis_warning.setStyleSheet(
            "QLabel#periodicBasisWarning { color: #8a4b00; }"
        )
        job_form.addRow(self.periodic_basis_warning)
        self.extra_keywords_label = QLabel("Extra Gaussian keywords")
        self.extra_keywords = QLineEdit()
        job_form.addRow(self.extra_keywords_label, self.extra_keywords)
        layout.addWidget(job_group)

        self.external_basis_group = QGroupBox("External/custom basis definition")
        external_layout = QGridLayout(self.external_basis_group)
        self.external_basis = QCheckBox("Input external basis set manually")
        self.external_basis.toggled.connect(self._external_basis_changed)
        external_layout.addWidget(self.external_basis, 0, 0, 1, 3)
        self.basis_definition_path = QLineEdit()
        self.basis_definition_path.setPlaceholderText(
            "basis_gen.txt in the calculation directory"
        )
        self.basis_definition_path.textEdited.connect(
            lambda _text: self.dkh_basis_confirmed.setChecked(False)
        )
        external_layout.addWidget(self.basis_definition_path, 1, 0, 1, 3)
        basis_browse = QPushButton("Load file…")
        basis_browse.clicked.connect(self.choose_external_basis)
        external_layout.addWidget(basis_browse, 2, 0)
        self.edit_basis_button = QPushButton("Edit definition…")
        self.edit_basis_button.clicked.connect(self.edit_external_basis)
        external_layout.addWidget(self.edit_basis_button, 2, 1)
        self.bse_button = QPushButton("Basis Set Exchange...")
        self.bse_button.setToolTip(
            "Select a separate all-electron basis for each element in the loaded CIF."
        )
        self.bse_button.clicked.connect(self.choose_basis_exchange)
        external_layout.addWidget(self.bse_button, 2, 2)
        self.crystal_tonto_basis_label = QLabel(
            "Tonto reference basis for Crystal23 HAR"
        )
        self.crystal_tonto_basis = _editable_combo()
        self.crystal_tonto_basis.addItems(TONTO_BASIS)
        self.crystal_tonto_basis.setToolTip(
            "An external Crystal23 basis is written as GEN in the .d12 file, "
            "but GEN is not a Tonto library basis name. Select the matching "
            "named Tonto library basis with the same contractions when using "
            "the legacy XML interface. Native GRED imports the atom-resolved "
            "Crystal23 basis directly and does not use this field."
        )
        external_layout.addWidget(self.crystal_tonto_basis_label, 3, 0)
        external_layout.addWidget(self.crystal_tonto_basis, 3, 1, 1, 2)
        self.dkh_basis_confirmed = QCheckBox(
            "I confirm this manual external basis is all-electron and DKH-optimized"
        )
        self.dkh_basis_confirmed.setToolTip(
            "Required for a Gaussian int=dkh calculation when the selected "
            "basis name does not explicitly identify a DKH/DK contraction. "
            "Basis Set Exchange selections are checked before this is set."
        )
        external_layout.addWidget(self.dkh_basis_confirmed, 4, 0, 1, 3)
        layout.addWidget(self.external_basis_group)

        self.gaussian_features = QGroupBox("Gaussian options")
        gaussian_layout = QHBoxLayout(self.gaussian_features)
        self.grimme = QCheckBox("Use Grimme dispersion (GD3BJ)")
        self.relativistic = QCheckBox("Use relativistic method")
        self.relativistic.toggled.connect(self._gaussian_relativistic_changed)
        gaussian_layout.addWidget(self.grimme)
        gaussian_layout.addWidget(self.relativistic)
        layout.addWidget(self.gaussian_features)

        physical = QGroupBox("Charge, spin and refinement")
        form = QFormLayout(physical)
        self.charge = QSpinBox()
        self.charge.setRange(-30, 30)
        form.addRow("Charge", self.charge)
        self.multiplicity = QSpinBox()
        self.multiplicity.setRange(1, 50)
        self.multiplicity.setValue(1)
        form.addRow("Multiplicity", self.multiplicity)
        self.crystal_spinlock_label = QLabel("Crystal23 spin-lock cycles")
        self.crystal_spinlock_cycles = QSpinBox()
        self.crystal_spinlock_cycles.setRange(1, 2147483647)
        self.crystal_spinlock_cycles.setValue(30)
        self.crystal_spinlock_cycles.setToolTip(
            "For Crystal23 with multiplicity M > 1, use unrestricted DFT/SPIN "
            "and lock alpha-minus-beta electrons to M-1 for this many SCF cycles "
            "(SPINLOCK). M refers to the CRYSTAL calculation cell, not one atom "
            "or molecule. The lock is not a guarantee of the final spin state; "
            "check convergence and stability after release. RHF requires M=1; "
            "choose UHF for open-shell Hartree-Fock."
        )
        form.addRow(self.crystal_spinlock_label, self.crystal_spinlock_cycles)
        self.multiplicity.valueChanged.connect(self._crystal_spin_controls_changed)
        self._crystal_spin_controls_changed()
        wave_row = QWidget()
        wave_layout = QHBoxLayout(wave_row)
        wave_layout.setContentsMargins(0, 0, 0, 0)
        wave_layout.addWidget(QLabel("Wavelength (Å)"))
        self.wave = QLineEdit("0.71073")
        self.wave.editingFinished.connect(self._update_dispersion_summary)
        wave_layout.addWidget(self.wave)
        self.fcut_label = QLabel("F/sigma(F) cutoff")
        wave_layout.addWidget(self.fcut_label)
        self.fcut = QLineEdit("3")
        self.fcut.setToolTip(
            "For an F target this is F/sigma(F); for an F-squared target "
            "with inverse-sigma weighting it is I/sigma(I). SHELXL WGHT "
            "fits all merged observations and reports its conventional "
            "greater-than subset at I>2 sigma(I)."
        )
        wave_layout.addWidget(self.fcut)
        form.addRow(wave_row)
        dispersion_row = QWidget()
        dispersion_layout = QHBoxLayout(dispersion_row)
        dispersion_layout.setContentsMargins(0, 0, 0, 0)
        self.dispersion_correction = QCheckBox(
            "Apply anomalous dispersion correction"
        )
        self.dispersion_correction.setToolTip(
            "Resolve wavelength-specific f-prime and f-double-prime values "
            "for every element in the loaded CIF and pass the exact values "
            "to Tonto."
        )
        self.dispersion_correction.toggled.connect(
            self._dispersion_controls_changed
        )
        dispersion_layout.addWidget(self.dispersion_correction)
        dispersion_layout.addWidget(QLabel("source"))
        self.dispersion_source = QComboBox()
        self.dispersion_source.addItem(
            "FPRIME — Cromer–Liberman / Kissel–Pratt", "fprime"
        )
        self.dispersion_source.addItem(
            "Brennan–Cowan — Gemmi", "brennan"
        )
        self.dispersion_source.setToolTip(
            "FPRIME follows the WinGX/GSAS-II Cromer–Liberman calculation "
            "with the Kissel–Pratt correction and no Jensen term. "
            "Brennan–Cowan uses Gemmi's independent Cromer–Liberman "
            "implementation."
        )
        self.dispersion_source.currentIndexChanged.connect(
            self._dispersion_source_changed
        )
        dispersion_layout.addWidget(self.dispersion_source, 1)
        self.dispersion_override_button = QPushButton(
            "Review / override by element…"
        )
        self.dispersion_override_button.clicked.connect(
            self.edit_dispersion_coefficients
        )
        dispersion_layout.addWidget(self.dispersion_override_button)
        form.addRow(dispersion_row)
        self.dispersion_summary = QLabel(
            "Enable dispersion correction and open a CIF to resolve f′ and f″."
        )
        self.dispersion_summary.setWordWrap(True)
        self.dispersion_summary.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        form.addRow("Resolved coefficients", self.dispersion_summary)
        processor_row = QWidget()
        processor_layout = QHBoxLayout(processor_row)
        processor_layout.setContentsMargins(0, 0, 0, 0)
        processor_layout.addWidget(QLabel("SCF processors"))
        self.processors = QSpinBox()
        self.processors.setRange(1, 4096)
        self.processors.setValue(1)
        processor_layout.addWidget(self.processors)
        processor_layout.addWidget(QLabel("Tonto processors"))
        self.tonto_processors = QSpinBox()
        self.tonto_processors.setRange(1, 4096)
        self.tonto_processors.setValue(1)
        processor_layout.addWidget(self.tonto_processors)
        form.addRow(processor_row)
        self.convergence = QLineEdit("0.01")
        self.convergence_label = QLabel("Maximum shift/s.u.")
        form.addRow(self.convergence_label, self.convergence)
        self.max_cycles = QSpinBox()
        self.max_cycles.setRange(1, 999)
        self.max_cycles.setValue(50)
        form.addRow("Maximum HAR cycles", self.max_cycles)
        memory_row = QWidget()
        memory_layout = QHBoxLayout(memory_row)
        memory_layout.setContentsMargins(0, 0, 0, 0)
        memory_layout.addWidget(QLabel("SCF memory"))
        self.memory = QLineEdit("1gb")
        memory_layout.addWidget(self.memory)
        memory_layout.addWidget(QLabel("PBS memory per processor"))
        self.pbs_memory = QLineEdit("1gb")
        memory_layout.addWidget(self.pbs_memory)
        form.addRow(memory_row)
        self.email = QLineEdit()
        self.email_label = QLabel("Notification email")
        form.addRow(self.email_label, self.email)
        cluster_mode = self.submission_mode == "cluster"
        self.email_label.setVisible(cluster_mode)
        self.email.setVisible(cluster_mode)
        layout.addWidget(physical)

        self.crystal_group = QGroupBox("Crystal23 structure options")
        crystal_layout = QVBoxLayout(self.crystal_group)

        self.crystal_flags_row = QWidget()
        crystal_flags_layout = QHBoxLayout(self.crystal_flags_row)
        crystal_flags_layout.setContentsMargins(0, 0, 0, 0)
        self.use_hm_symbol = QCheckBox("Use Hermann–Mauguin symbol")
        self.network_compound = QCheckBox("Network compound outputs")
        self.use_previous_crystal_guess = QCheckBox("Reuse previous-cycle guess")
        self.use_previous_crystal_guess.setToolTip(
            "Enable reuse of a verified previous-cycle CRYSTAL wavefunction. "
            "Exact-input restart and validated Natrolite GUESSYMP geometry changes "
            "are supported. Changed-geometry reuse for other systems, spin states "
            "or runtimes is not yet validated and falls back explicitly to a fresh SCF from scratch. "
            "When unchecked, no previous-cycle guess is requested."
        )
        crystal_flags_layout.addWidget(self.use_hm_symbol)
        crystal_flags_layout.addWidget(self.network_compound)
        crystal_flags_layout.addWidget(self.use_previous_crystal_guess)
        crystal_flags_layout.addStretch(1)
        crystal_layout.addWidget(self.crystal_flags_row)

        self.crystal_parameters_row = QWidget()
        crystal_parameters_layout = QHBoxLayout(self.crystal_parameters_row)
        crystal_parameters_layout.setContentsMargins(0, 0, 0, 0)
        crystal_parameters_layout.addWidget(QLabel("Rhombohedral setting"))
        self.crystal_setting = QComboBox()
        self.crystal_setting.addItem("Automatic from CIF cell", "auto")
        self.crystal_setting.addItem("Hexagonal axes", "h")
        self.crystal_setting.addItem("Rhombohedral axes", "r")
        crystal_parameters_layout.addWidget(self.crystal_setting)
        crystal_parameters_layout.addStretch(1)
        crystal_layout.addWidget(self.crystal_parameters_row)

        self.crystal_tolerances_row = QWidget()
        crystal_tolerances_layout = QHBoxLayout(self.crystal_tolerances_row)
        crystal_tolerances_layout.setContentsMargins(0, 0, 0, 0)
        crystal_tolerances_layout.addWidget(
            QLabel("Integral screening (TOLINTEG)")
        )
        self.crystal_tolinteg = QComboBox()
        self.crystal_tolinteg.setEditable(True)
        self.crystal_tolinteg.addItems(
            ["auto", "default", "8 8 8 8 16", "10 10 10 10 20"]
        )
        self.crystal_tolinteg.setToolTip(
            "CRYSTAL23 TOLINTEG values. 'auto' keeps CRYSTAL defaults for "
            "built-in bases and uses 8 8 8 8 16 for an external/Basis Set "
            "Exchange basis. This retains every basis function while using "
            "more accurate periodic overlap and integral screening, but it "
            "cannot guarantee that a molecular basis is well conditioned in "
            "every periodic lattice."
        )
        crystal_tolerances_layout.addWidget(self.crystal_tolinteg)
        crystal_tolerances_layout.addWidget(QLabel("SCF energy (TOLDEE)"))
        self.crystal_toldee = QSpinBox()
        self.crystal_toldee.setRange(1, 99)
        self.crystal_toldee.setValue(7)
        self.crystal_toldee.setToolTip(
            "SCF total-energy convergence threshold: 10^-n hartree. "
            "For example 7 means 1e-7 hartree; larger n is tighter. "
            "lamaGOET keeps its existing default of 7. Very tight values "
            "may be unattainable; this does not change HAR convergence criteria."
        )
        crystal_tolerances_layout.addWidget(self.crystal_toldee)
        crystal_tolerances_layout.addStretch(1)
        crystal_layout.addWidget(self.crystal_tolerances_row)

        self.crystal_density_interface_row = QWidget()
        crystal_density_interface_layout = QHBoxLayout(
            self.crystal_density_interface_row
        )
        crystal_density_interface_layout.setContentsMargins(0, 0, 0, 0)
        crystal_density_interface_layout.addWidget(
            QLabel("Crystal23 density interface")
        )
        self.crystal_density_interface = QComboBox()
        self.crystal_density_interface.addItem(
            "Native GRED (recommended)", "gred"
        )
        self.crystal_density_interface.addItem("Legacy XML", "xml")
        self.crystal_density_interface.setToolTip(
            "Native GRED imports Crystal23's atom-resolved periodic basis and "
            "total density directly, for one or two collinear spin channels "
            "with an updated Tonto. Your selection is never changed to XML "
            "because of multiplicity; unsupported input fails explicitly. "
            "Legacy XML retains the former compatibility "
            "path and requires a matching Tonto library basis for external "
            "Crystal23 basis definitions."
        )
        self.crystal_density_interface.currentIndexChanged.connect(
            self._external_basis_changed
        )
        crystal_density_interface_layout.addWidget(
            self.crystal_density_interface
        )
        crystal_density_interface_layout.addStretch(1)
        crystal_layout.addWidget(self.crystal_density_interface_row)
        self.crystal_check_kred = QCheckBox("Verify Bloch orbitals with KRED before each HAR fit")
        self.crystal_check_kred.setToolTip(
            "Optional CRYSTAL23 GRED check. Runs NEWK on the SCF mesh and "
            "checks each spin channel in Tonto. Costs extra time, memory and disk. "
            "Reusing a completed density requires its matching KRED. "
            "Leave off for GRED-only archives."
        )
        crystal_layout.addWidget(self.crystal_check_kred)
        self.crystal_density_interface.currentIndexChanged.connect(
            lambda: self.crystal_check_kred.setEnabled(self.crystal_density_interface.currentData() == "gred")
        )

        self.crystal_ldremo_row = QWidget()
        crystal_ldremo_layout = QHBoxLayout(self.crystal_ldremo_row)
        crystal_ldremo_layout.setContentsMargins(0, 0, 0, 0)
        crystal_ldremo_layout.addWidget(
            QLabel("Overlap-eigenvector removal (LDREMO)")
        )
        self.crystal_ldremo = QLineEdit()
        self.crystal_ldremo.setValidator(QIntValidator(1, 99, self))
        self.crystal_ldremo.setPlaceholderText("blank (disabled)")
        self.crystal_ldremo.setMaximumWidth(180)
        self.crystal_ldremo.setToolTip(
            "Expert-only CRYSTAL23 linear-dependence control. A positive "
            "integer n removes overlap eigenvectors below n x 10^-5 and "
            "therefore changes the effective variational space. CRYSTAL's "
            "developer guidance suggests starting at 4. Leave blank unless "
            "the chosen basis has been diagnosed and the resulting model will "
            "be validated; lamaGOET never enables it silently."
        )
        crystal_ldremo_layout.addWidget(self.crystal_ldremo)
        crystal_ldremo_layout.addStretch(1)
        crystal_layout.addWidget(self.crystal_ldremo_row)

        self.stockholder_group = QGroupBox("Density partition")
        stockholder_form = QFormLayout(self.stockholder_group)
        self.partition_model = QComboBox()
        self.partition_model.addItem(
            "Tonto SCF density (standard)", "oc-hirshfeld"
        )
        self.partition_model.addItem(
            "Regularized observed density (experimental)", "oc-observed"
        )
        self.partition_model.setToolTip(
            "Available for Tonto SCF jobs only. oc-hirshfeld uses the Tonto SCF "
            "density; oc-observed constructs atomic form factors from an IAM "
            "prior plus regularized, phased experimental residual density."
        )
        self.partition_model.currentIndexChanged.connect(
            self._partition_model_changed
        )
        self.partition_model_label = QLabel("Density model")
        stockholder_form.addRow(self.partition_model_label, self.partition_model)

        self.stockholder_model = QComboBox()
        self.stockholder_model.addItem(
            "Finite HS atom cluster (existing model)", "cluster"
        )
        self.stockholder_model.addItem(
            "Periodic unit-cell procrystal", "periodic"
        )
        self.stockholder_model.addItem(
            "Periodic Hirshfeld-I (experimental)", "periodic-hi"
        )
        self.stockholder_model.setToolTip(
            "Selects only the Hirshfeld stockholder denominator. The density "
            "remains the selected observed, Crystal23, or CP2K density. "
            "Periodic Hirshfeld-I is an experimental, charge-iterated model "
            "available only for imported Crystal23 and CP2K periodic densities."
        )
        self.stockholder_model.currentIndexChanged.connect(
            self._partition_model_changed
        )
        self.stockholder_model_label = QLabel("Stockholder model")
        stockholder_form.addRow(
            self.stockholder_model_label, self.stockholder_model
        )

        self.observed_reconstruction = QComboBox()
        self.observed_reconstruction.addItem(
            "Constrained positive density prior (recommended)", "constrained"
        )
        self.observed_reconstruction.addItem(
            "Legacy residual / thermal-factor deconvolution (reproduction only)",
            "legacy",
        )
        self.observed_reconstruction.setToolTip(
            "The constrained model keeps atom-specific ADPs in the diffraction "
            "forward operator, enforces a positive density and exact electron "
            "count, and selects the reconstruction using reflections excluded "
            "from both density reconstruction and geometry refinement. Legacy "
            "is retained only for reproduction of earlier calculations."
        )
        self.observed_reconstruction.currentIndexChanged.connect(
            self._partition_model_changed
        )
        self.observed_reconstruction_label = QLabel("Reconstruction")
        stockholder_form.addRow(
            self.observed_reconstruction_label,
            self.observed_reconstruction,
        )

        self.observed_motion_model = QComboBox()
        self.observed_motion_model.addItem(
            "Static density + independently refined ADPs (recommended)",
            "static",
        )
        self.observed_motion_model.addItem(
            "Dynamic thermally averaged atom shapes (experimental)",
            "dynamic",
        )
        self.observed_motion_model.setToolTip(
            "Static reconstructs an intrinsic electron density and applies "
            "trial ADPs in the diffraction model. Dynamic reconstructs the "
            "thermally averaged atomic electron-density shapes and uses their "
            "form factors directly, so a second ADP factor is neither applied "
            "nor independently refinable."
        )
        self.observed_motion_model.currentIndexChanged.connect(
            self._partition_model_changed
        )
        self.observed_motion_model_label = QLabel("Motion treatment")
        stockholder_form.addRow(
            self.observed_motion_model_label,
            self.observed_motion_model,
        )
        self.observed_dynamic_warning = QLabel(
            "Experimental: the fitted atom is a time-averaged electron-density "
            "shape containing bonding, thermal motion and static disorder. "
            "Atom coordinates and conventional ADPs are fixed to remove an "
            "exact position-shape ambiguity; Tonto reconstructs the shapes "
            "and may refine scale and extinction."
        )
        self.observed_dynamic_warning.setWordWrap(True)
        stockholder_form.addRow(self.observed_dynamic_warning)

        self.observed_r_free = QSpinBox()
        self.observed_r_free.setRange(1, 50)
        self.observed_r_free.setValue(10)
        self.observed_r_free.setSuffix(" %")
        self.observed_r_free.setToolTip(
            "Deterministic fraction of merged reflections held out from both "
            "density reconstruction and structural least squares. For very "
            "small data sets, 15–20% gives a more stable validation estimate."
        )
        self.observed_r_free_label = QLabel("Held-out reflections")
        stockholder_form.addRow(
            self.observed_r_free_label, self.observed_r_free
        )

        self.observed_prior = QDoubleSpinBox()
        self.observed_prior.setRange(0.0, 1.0)
        self.observed_prior.setDecimals(4)
        self.observed_prior.setSingleStep(0.01)
        self.observed_prior.setValue(0.0)
        self.observed_prior.setToolTip(
            "Optional Tikhonov pull towards the neutral-IAM density. Zero is "
            "recommended: positivity, electron count, reciprocal smoothing, "
            "finite iteration and held-out validation remain active."
        )
        self.observed_prior_label = QLabel("IAM-prior strength")
        stockholder_form.addRow(
            self.observed_prior_label, self.observed_prior
        )

        self.observed_smoothness = QDoubleSpinBox()
        self.observed_smoothness.setRange(0.0, 100.0)
        self.observed_smoothness.setDecimals(4)
        self.observed_smoothness.setSingleStep(0.01)
        self.observed_smoothness.setValue(0.01)
        self.observed_smoothness.setSuffix(" bohr²")
        self.observed_smoothness.setToolTip(
            "Reciprocal-space high-resolution damping: 1/(1 + beta |k|²). "
            "The default 0.01 bohr² retains low-order chemical density while "
            "damping high-frequency noise."
        )
        self.observed_smoothness_label = QLabel("Smoothness β")
        stockholder_form.addRow(
            self.observed_smoothness_label, self.observed_smoothness
        )

        self.observed_step = QDoubleSpinBox()
        self.observed_step.setRange(0.001, 1.0)
        self.observed_step.setDecimals(4)
        self.observed_step.setSingleStep(0.05)
        self.observed_step.setValue(0.25)
        self.observed_step.setToolTip(
            "Initial projected density-gradient step. Tonto grows successful "
            "steps and backtracks trials against the complex phased target."
        )
        self.observed_step_label = QLabel("Reconstruction step")
        stockholder_form.addRow(self.observed_step_label, self.observed_step)

        self.observed_max_iterations = QSpinBox()
        self.observed_max_iterations.setRange(1, 100)
        self.observed_max_iterations.setValue(12)
        self.observed_max_iterations.setToolTip(
            "Maximum projected reconstruction iterations in each HAR outer cycle."
        )
        self.observed_max_iterations_label = QLabel("Reconstruction iterations")
        stockholder_form.addRow(
            self.observed_max_iterations_label,
            self.observed_max_iterations,
        )

        self.observed_shrinkage = QDoubleSpinBox()
        self.observed_shrinkage.setRange(0.0, 0.999999)
        self.observed_shrinkage.setDecimals(6)
        self.observed_shrinkage.setSingleStep(0.05)
        self.observed_shrinkage.setValue(0.5)
        self.observed_shrinkage.setToolTip(
            "Fraction of the reliability-weighted observed residual density "
            "added to the IAM prior. It must be smaller than one."
        )
        self.observed_shrinkage_label = QLabel("Residual-density shrinkage")
        stockholder_form.addRow(
            self.observed_shrinkage_label, self.observed_shrinkage
        )

        self.observed_min_tf = QDoubleSpinBox()
        self.observed_min_tf.setRange(0.000000000001, 1.0)
        self.observed_min_tf.setDecimals(12)
        self.observed_min_tf.setSingleStep(0.01)
        self.observed_min_tf.setValue(0.1)
        self.observed_min_tf.setToolTip(
            "Smallest harmonic temperature factor used while converting the "
            "dynamic residual density to static atomic form factors."
        )
        self.observed_min_tf_label = QLabel("Minimum thermal factor")
        stockholder_form.addRow(
            self.observed_min_tf_label, self.observed_min_tf
        )

        self.observed_zero_phase_sign = QComboBox()
        self.observed_zero_phase_sign.addItem(
            "Omit zero-model coefficient (recommended)", 0
        )
        self.observed_zero_phase_sign.addItem("Use positive phase sign", 1)
        self.observed_zero_phase_sign.addItem("Use negative phase sign", -1)
        self.observed_zero_phase_sign.setToolTip(
            "Sign hypothesis used only for a symmetry-allowed phase when the "
            "model structure factor is exactly zero."
        )
        self.observed_zero_phase_sign_label = QLabel("Zero-model phase")
        stockholder_form.addRow(
            self.observed_zero_phase_sign_label,
            self.observed_zero_phase_sign,
        )

        cube_row = QWidget()
        cube_layout = QHBoxLayout(cube_row)
        cube_layout.setContentsMargins(0, 0, 0, 0)
        self.output_hirshfeld_atom_cubes = QCheckBox(
            "Output Hirshfeld atoms after partition"
        )
        self.output_hirshfeld_atom_cubes.setToolTip(
            "Write unit-cell Gaussian cube files from the current live "
            "stockholder partition after every Tonto partition step."
        )
        self.output_hirshfeld_atom_cubes.toggled.connect(
            self._partition_model_changed
        )
        cube_layout.addWidget(self.output_hirshfeld_atom_cubes)
        cube_layout.addWidget(QLabel("Atom label (optional)"))
        self.hirshfeld_atom_cube_label = QLineEdit()
        self.hirshfeld_atom_cube_label.setPlaceholderText(
            "blank = all independent atoms"
        )
        self.hirshfeld_atom_cube_label.setToolTip(
            "Enter an exact CIF atom label, for example N1, to write only "
            "that independent atom. Leave blank to write all independent atoms."
        )
        cube_layout.addWidget(self.hirshfeld_atom_cube_label)
        stockholder_form.addRow(cube_row)
        layout.addWidget(self.stockholder_group)

        self.cluster_group = QGroupBox("Molecular cluster environment")
        cluster_form = QFormLayout(self.cluster_group)
        sc_charge_row = QWidget()
        sc_charge_layout = QHBoxLayout(sc_charge_row)
        sc_charge_layout.setContentsMargins(0, 0, 0, 0)
        self.sc_charges = QCheckBox("Use SC cluster charges")
        self.sc_charges.toggled.connect(self._cluster_controls_changed)
        sc_charge_layout.addWidget(self.sc_charges)
        self.sc_radius = QLineEdit("8")
        self.sc_radius.setMaximumWidth(90)
        sc_charge_layout.addWidget(QLabel("radius (Å)"))
        sc_charge_layout.addWidget(self.sc_radius)
        self.complete_charge_molecules = QCheckBox("Complete molecules")
        sc_charge_layout.addWidget(self.complete_charge_molecules)
        self.use_dipoles = QCheckBox("Use dipoles")
        sc_charge_layout.addWidget(self.use_dipoles)
        self.nuclear_interaction = QCheckBox("Nuclear interaction (Orca)")
        sc_charge_layout.addWidget(self.nuclear_interaction)
        cluster_form.addRow(sc_charge_row)

        explicit_row = QWidget()
        explicit_layout = QHBoxLayout(explicit_row)
        explicit_layout.setContentsMargins(0, 0, 0, 0)
        self.explicit_molecules = QCheckBox("Use explicit cluster of molecules")
        self.explicit_molecules.toggled.connect(self._cluster_controls_changed)
        explicit_layout.addWidget(self.explicit_molecules)
        self.explicit_radius = QLineEdit("3")
        self.explicit_radius.setMaximumWidth(90)
        explicit_layout.addWidget(QLabel("within radius (Å)"))
        explicit_layout.addWidget(self.explicit_radius)
        self.complete_explicit_molecules = QCheckBox("Complete molecules")
        explicit_layout.addWidget(self.complete_explicit_molecules)
        cluster_form.addRow(explicit_row)
        layout.addWidget(self.cluster_group)

        refinement = QGroupBox("Tonto refinement options")
        refinement_form = QFormLayout(refinement)
        mode_row = QWidget()
        mode_layout = QHBoxLayout(mode_row)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        self.refine_mode = QButtonGroup(self)
        self.refine_pos_adp = QRadioButton("positions and ADPs")
        self.refine_pos_only = QRadioButton("positions only")
        self.refine_adps_only = QRadioButton("ADPs only")
        self.refine_dynamic_shapes = QRadioButton(
            "dynamic shapes only (coordinates and ADPs fixed)"
        )
        self.refine_dynamic_shapes.setVisible(False)
        self.refine_pos_adp.setChecked(True)
        for identifier, button in enumerate(
            (
                self.refine_pos_adp,
                self.refine_pos_only,
                self.refine_adps_only,
                self.refine_dynamic_shapes,
            )
        ):
            self.refine_mode.addButton(button, identifier)
            mode_layout.addWidget(button)
        refinement_form.addRow("All atom types", mode_row)

        iam_row = QWidget()
        iam_layout = QHBoxLayout(iam_row)
        iam_layout.setContentsMargins(0, 0, 0, 0)
        self.iam_tonto = QCheckBox("Start with Tonto IAM")
        self.iam_tonto.toggled.connect(self._refinement_controls_changed)
        self.only_iam_tonto = QCheckBox("Only perform Tonto IAM")
        self.only_iam_tonto.toggled.connect(self._refinement_controls_changed)
        iam_layout.addWidget(self.iam_tonto)
        iam_layout.addWidget(self.only_iam_tonto)
        refinement_form.addRow(iam_row)

        self.refine_nothing = QCheckBox("Refine nothing for atom labels")
        self.refine_nothing.toggled.connect(self._refinement_controls_changed)
        self.atom_list = QLineEdit()
        refinement_form.addRow(self.refine_nothing, self.atom_list)
        self.refine_uiso = QCheckBox("Refine these atoms isotropically")
        self.refine_uiso.toggled.connect(self._refinement_controls_changed)
        self.atom_uiso_list = QLineEdit()
        refinement_form.addRow(self.refine_uiso, self.atom_uiso_list)

        hydrogen_row = QWidget()
        hydrogen_layout = QHBoxLayout(hydrogen_row)
        hydrogen_layout.setContentsMargins(0, 0, 0, 0)
        self.h_position_model = QComboBox()
        self.h_position_model.addItem("Refine freely", "refine")
        self.h_position_model.addItem("Keep fixed", "fixed")
        self.h_position_model.addItem("Ride on bonded parent", "riding")
        self.h_position_model.setToolTip(
            "Choose whether hydrogen coordinates are independent refinement "
            "parameters, remain fixed, or follow the coordinate shift of "
            "their single bonded non-hydrogen parent."
        )
        self.refine_h_adps = QCheckBox("Refine H ADPs")
        self.refine_h_adps.setChecked(True)
        self.h_adp = QCheckBox("H atoms isotropic")
        self.refine_h_adps.setToolTip(
            "Anisotropic H displacement parameters are supported in HAR. "
            "They are usually poorly determined in an IAM-only refinement, "
            "so inspect the model and conditioning for that case."
        )
        self.h_adp.setToolTip(
            "Use one isotropic displacement parameter for each refined H atom. "
            "This is useful for an IAM control; anisotropic H displacement "
            "parameters remain supported in an aspherical HAR."
        )
        hydrogen_layout.addWidget(QLabel("H positions"))
        hydrogen_layout.addWidget(self.h_position_model)
        hydrogen_layout.addWidget(self.refine_h_adps)
        hydrogen_layout.addWidget(self.h_adp)
        refinement_form.addRow(hydrogen_row)

        self.save_factors = QCheckBox("Save atomic scattering factors (.tsf) in every Tonto cycle folder")
        self.save_factors.setToolTip("Normal HAR with one Tonto process. For example, cycle 3 of job "
            "example archives 3.tonto_cycle.example/3.example.tsf.gz. Turn off replay to save.")
        self.replay_factors = QCheckBox("One refinement from saved atomic factors — no new SCF")
        refinement_form.addRow(self.save_factors)
        refinement_form.addRow(self.replay_factors)
        self.factor_file = QLineEdit()
        self.factor_file.setPlaceholderText("Tonto atomic factors (*.tsf *.tsf.gz)")
        self.factor_browse = QPushButton("Browse…")
        self.factor_browse.clicked.connect(self._choose_factors)
        factor_row = QHBoxLayout()
        factor_row.addWidget(self.factor_file)
        factor_row.addWidget(self.factor_browse)
        refinement_form.addRow(factor_row)
        self.factor_note = QLabel()
        self.factor_note.setWordWrap(True)
        refinement_form.addRow(self.factor_note)

        anharmonic_row = QWidget()
        anharmonic_layout = QHBoxLayout(anharmonic_row)
        anharmonic_layout.setContentsMargins(0, 0, 0, 0)
        self.refine_anharmonic = QCheckBox("Refine anharmonic ADPs")
        self.refine_anharmonic.setToolTip(
            "Third- and fourth-order Gram-Charlier fits are strongly "
            "nonlinear. lamaGOET therefore selects adaptive "
            "Levenberg-Marquardt with at least 20 trial steps and 200 fit "
            "iterations when this option is enabled."
        )
        self.refine_anharmonic.toggled.connect(self._refinement_controls_changed)
        self.anharmonic_atoms = QLineEdit()
        self.anharmonic_atoms.setToolTip(
            "Use exact asymmetric-unit labels from the input CIF, or the saved "
            "TSF when replaying. Separate multiple labels with spaces."
        )
        self.third_order = QCheckBox("3rd order")
        self.fourth_order = QCheckBox("4th order")
        anharmonic_layout.addWidget(self.refine_anharmonic)
        anharmonic_layout.addWidget(QLabel("atoms"))
        anharmonic_layout.addWidget(self.anharmonic_atoms)
        anharmonic_layout.addWidget(self.third_order)
        anharmonic_layout.addWidget(self.fourth_order)
        refinement_form.addRow(anharmonic_row)
        self.gc_groups = GCGroupControls()
        self.gc_groups.setToolTip(self.anharmonic_atoms.toolTip())
        refinement_form.addRow(self.gc_groups)
        self.curved_controls = CurvedControls()
        self.curved_controls.structure_loader = self._angular_input_structure
        refinement_form.addRow(self.curved_controls)
        self.save_factors.toggled.connect(self._factor_mode_changed)
        self.replay_factors.toggled.connect(self._factor_mode_changed)
        self.replay_factors.toggled.connect(self._update_dispersion_summary)
        self.factor_file.textChanged.connect(self._update_dispersion_summary)
        self._factor_mode_changed()
        self.anharmonic_h_warning = QLabel(
            "IAM warning: anisotropic H ADPs are normally poorly determined "
            "by a spherical independent-atom model. This does not prohibit "
            "anisotropic H refinement in HAR. For this IAM stage, consider "
            "isotropic/fixed H ADPs or inspect the eigenvalues and ellipsoids "
            "before using the geometry."
        )
        self.anharmonic_h_warning.setObjectName("anharmonicHWarning")
        self.anharmonic_h_warning.setWordWrap(True)
        self.anharmonic_h_warning.setStyleSheet(
            "QLabel#anharmonicHWarning { color: #8a4b00; }"
        )
        refinement_form.addRow(self.anharmonic_h_warning)
        anharmonic_pdf_row = QWidget()
        anharmonic_pdf_layout = QHBoxLayout(anharmonic_pdf_row)
        anharmonic_pdf_layout.setContentsMargins(0, 0, 0, 0)
        self.output_anharmonic_pdf_cubes = QCheckBox(
            "Export anharmonic atomic probability-density cubes"
        )
        self.output_anharmonic_pdf_cubes.setToolTip(
            "Write one signed Gram-Charlier probability-density cube for each "
            "selected independent atom after the final Tonto calculation. "
            "The atom-selection dialog uses one checkbox per asymmetric-unit "
            "atom; automatic mode exports every atom carrying coefficients "
            "for the selected anharmonic orders."
        )
        self.output_anharmonic_pdf_cubes.toggled.connect(
            self._anharmonic_pdf_controls_changed
        )
        self.anharmonic_pdf_cube_atoms = QLineEdit()
        self.anharmonic_pdf_cube_atoms.setReadOnly(True)
        self.anharmonic_pdf_cube_atoms.setPlaceholderText(
            "automatic: all atoms with selected anharmonic coefficients"
        )
        self.select_anharmonic_pdf_atoms = QPushButton("Select atoms…")
        self.select_anharmonic_pdf_atoms.clicked.connect(
            self._choose_anharmonic_pdf_atoms
        )
        anharmonic_pdf_layout.addWidget(self.output_anharmonic_pdf_cubes)
        anharmonic_pdf_layout.addWidget(QLabel("atoms"))
        anharmonic_pdf_layout.addWidget(self.anharmonic_pdf_cube_atoms, 1)
        anharmonic_pdf_layout.addWidget(self.select_anharmonic_pdf_atoms)
        refinement_form.addRow(anharmonic_pdf_row)
        self.refine_h_adps.toggled.connect(self._refinement_controls_changed)
        self.h_adp.toggled.connect(self._refinement_controls_changed)

        xh_row = QWidget()
        xh_layout = QGridLayout(xh_row)
        xh_layout.setContentsMargins(0, 0, 0, 0)
        self.elongate_xh = QCheckBox("Elongate X–H bond lengths")
        self.elongate_xh.toggled.connect(self._refinement_controls_changed)
        xh_layout.addWidget(self.elongate_xh, 0, 0, 1, 2)
        self.bh_bond = QLineEdit("1.190")
        self.ch_bond = QLineEdit("1.083")
        self.nh_bond = QLineEdit("1.009")
        self.oh_bond = QLineEdit("0.983")
        for column, (label, widget) in enumerate(
            (
                ("B–H", self.bh_bond),
                ("C–H", self.ch_bond),
                ("N–H", self.nh_bond),
                ("O–H", self.oh_bond),
            )
        ):
            xh_layout.addWidget(QLabel(label), 1, column * 2)
            xh_layout.addWidget(widget, 1, column * 2 + 1)
        refinement_form.addRow(xh_row)

        self.extinction_correction = QCheckBox("Refine extinction correction")
        self.extinction_correction.toggled.connect(
            self._extinction_controls_changed
        )
        refinement_form.addRow(self.extinction_correction)

        self.extinction_options = QGroupBox("Extinction model")
        extinction_form = QFormLayout(self.extinction_options)
        self.extinction_model = QComboBox()
        self.extinction_model.addItem(
            "Zachariasen (SHELXL/Larson)", "zachariasen"
        )
        self.extinction_model.addItem("Becker–Coppens", "becker-coppens")
        self.extinction_model.currentIndexChanged.connect(
            self._extinction_controls_changed
        )
        extinction_form.addRow("Correction", self.extinction_model)

        self.extinction_explanation = QLabel()
        self.extinction_explanation.setWordWrap(True)
        self.extinction_explanation.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        extinction_form.addRow(self.extinction_explanation)

        self.extinction_type_label = QLabel("Becker–Coppens type")
        self.extinction_type = QComboBox()
        self.extinction_type.addItem(
            "Type 1 — mosaic-spread dominated", "type-1"
        )
        self.extinction_type.addItem(
            "Type 2 — particle-size dominated", "type-2"
        )
        self.extinction_type.addItem("Mixed — types 1 and 2", "mixed")
        self.extinction_type.currentIndexChanged.connect(
            self._extinction_controls_changed
        )
        extinction_form.addRow(self.extinction_type_label, self.extinction_type)

        self.extinction_distribution_label = QLabel("Mosaic distribution")
        self.extinction_distribution = QComboBox()
        self.extinction_distribution.addItem("Gaussian", "gaussian")
        self.extinction_distribution.addItem("Lorentzian", "lorentzian")
        extinction_form.addRow(
            self.extinction_distribution_label,
            self.extinction_distribution,
        )

        self.extinction_nature_label = QLabel("Nature")
        self.extinction_nature = QComboBox()
        self.extinction_nature.addItem("Isotropic", "isotropic")
        self.extinction_nature.addItem(
            "Anisotropic (Tonto approximation)", "anisotropic"
        )
        self.extinction_nature.currentIndexChanged.connect(
            self._extinction_controls_changed
        )
        extinction_form.addRow(
            self.extinction_nature_label,
            self.extinction_nature,
        )

        self.extinction_mean_path_label = QLabel(
            "Absorption-weighted mean path length (mm)"
        )
        self.extinction_mean_path = QDoubleSpinBox()
        self.extinction_mean_path.setRange(0.000001, 100.0)
        self.extinction_mean_path.setDecimals(6)
        self.extinction_mean_path.setSingleStep(0.05)
        self.extinction_mean_path.setValue(0.3)
        self.extinction_mean_path.setToolTip(
            "Fixed absorption-weighted path for all reflections. XD assumes "
            "0.5 mm for isotropic extinction when tbar is absent; enter 0.5 "
            "to match that path assumption. The existing Tonto default is "
            "0.3 mm. An assumed path sets the coefficient scale, but is not "
            "a measured crystal property."
        )
        extinction_form.addRow(
            self.extinction_mean_path_label,
            self.extinction_mean_path,
        )
        self.extinction_geometry_scan = QPushButton("Inspect input CIF geometry…")
        self.extinction_geometry_scan.clicked.connect(self._inspect_extinction_geometry)
        extinction_form.addRow(self.extinction_geometry_scan)
        refinement_form.addRow(self.extinction_options)

        self.lambda_half_correction = QCheckBox(
            "Refine λ/2 contamination fraction"
        )
        self.lambda_half_correction.setToolTip(
            "Model λ/2 radiation in the beam: F²pred(h) = k [F²calc(h) + "
            "α F²calc(2h)]. α is refined with the scale. F(2h) is computed "
            "for every reflection, including 2h beyond the data limit, with "
            "f′ and f″ at λ/2 when dispersion is on. Each term has its own "
            "extinction correction; the λ versus λ/2 Lorentz-polarisation "
            "ratio is absorbed into α. HAR and IAM only, not XCW, XWR or "
            "the Flack estimate. Use just the original measured reflection file."
        )
        self.lambda_half_correction.toggled.connect(
            self._lambda_half_controls_changed
        )
        self.curved_controls.model.currentIndexChanged.connect(self._lambda_half_controls_changed)
        self.curved_controls.lambda_half_info.setText(
            "λ/2 enabled: one measured reflection file. Tonto calculates both h and 2h. "
            "For saved-factor replay the TSF must cover both sets of calculated vectors."
        )
        refinement_form.addRow(self.lambda_half_correction)
        self.lambda_half_start_label = QLabel("Starting λ/2 fraction α")
        self.lambda_half_start = QDoubleSpinBox()
        self.lambda_half_start.setRange(0.0, 0.5)
        self.lambda_half_start.setDecimals(6)
        self.lambda_half_start.setSingleStep(0.001)
        self.lambda_half_start.setValue(0.0)
        self.lambda_half_start.setToolTip(
            "Starting value of α. Zero is fine: the refinement moves off it."
        )
        refinement_form.addRow(
            self.lambda_half_start_label, self.lambda_half_start
        )
        self.omit_reflections = QPlainTextEdit()
        self.omit_reflections.setPlaceholderText(
            "h k l, one reflection per line, e.g.\n5 5 1\n0 16 -4"
        )
        self.omit_reflections.setMaximumHeight(90)
        self.omit_reflections.setToolTip(
            "Reflections left out of the refinement. Enter the indices as "
            "Tonto prints them (or any symmetry-equivalent index): all "
            "surviving equivalents are removed from the merged working set "
            "used by both refinement and residual maps. "
            "For a non-centrosymmetric structure the Friedel mate is a "
            "separate reflection and must be listed too, unless MERG is 3 "
            "or 4. Tonto stops with an error if a listed reflection is not "
            "in the data."
        )
        refinement_form.addRow("Omit reflections (h k l)", self.omit_reflections)
        layout.addWidget(refinement)

        self.cp2k_group = QGroupBox("CP2K periodic all-electron settings")
        cp2k_form = QFormLayout(self.cp2k_group)
        self.cp2k_bin = QLineEdit()
        cp2k_basis_row = QWidget()
        cp2k_basis_layout = QHBoxLayout(cp2k_basis_row)
        cp2k_basis_layout.setContentsMargins(0, 0, 0, 0)
        self.cp2k_basis_file = QLineEdit()
        self.cp2k_basis_file.editingFinished.connect(self._reload_cp2k_bases)
        cp2k_basis_layout.addWidget(self.cp2k_basis_file)
        cp2k_file_button = QPushButton("Browse…")
        cp2k_file_button.clicked.connect(self.choose_cp2k_basis)
        cp2k_basis_layout.addWidget(cp2k_file_button)
        self.cp2k_basis_file_row = cp2k_basis_row
        # Executable and basis-file paths are placed together with every other
        # installation path on the Settings tab.  Keep this row object alive
        # for the basis parser, but do not duplicate it in two Qt parents.
        self.cp2k_basis = _editable_combo()
        cp2k_form.addRow("Basis name", self.cp2k_basis)
        self.cp2k_functional = QComboBox()
        self.cp2k_functional.addItems(CP2K_FUNCTIONALS)
        cp2k_form.addRow("XC functional", self.cp2k_functional)
        self.cp2k_density_interface = QComboBox()
        self.cp2k_density_interface.addItem("Native CP2K (density, overlap and Fock)", "native")
        self.cp2k_density_interface.addItem("Legacy XML bridge", "xml")
        self.cp2k_density_interface.setToolTip(
            "Native: Tonto reads CP2K MO_KP, output and real-space P/S/KS matrices "
            "directly, including the Kohn–Sham/Fock matrix. Requires a current "
            "native-reader Tonto and restricted all-electron CP2K calculation. "
            "Legacy XML retains the previous Python bridge for compatibility."
        )
        cp2k_form.addRow("Density interface", self.cp2k_density_interface)
        self.kpoints = QLineEdit("2 2 2")
        cp2k_form.addRow("k-point grid", self.kpoints)
        self.cp2k_cutoff = QLineEdit("1200")
        cp2k_form.addRow("Cutoff", self.cp2k_cutoff)
        self.cp2k_rel_cutoff = QLineEdit("80")
        cp2k_form.addRow("Relative cutoff", self.cp2k_rel_cutoff)
        self.cp2k_max_scf = QSpinBox()
        self.cp2k_max_scf.setRange(1, 10000)
        self.cp2k_max_scf.setValue(100)
        cp2k_form.addRow("Maximum SCF cycles", self.cp2k_max_scf)
        self.cp2k_eps_scf = QLineEdit("1.0E-8")
        cp2k_form.addRow("SCF tolerance", self.cp2k_eps_scf)
        self.cp2k_added_mos = QSpinBox()
        self.cp2k_added_mos.setRange(-1, 10000)
        self.cp2k_added_mos.setValue(20)
        self.cp2k_added_mos.setSpecialValueText("All available (-1)")
        self.cp2k_added_mos.setToolTip(
            "CP2K ADDED_MOS. Use -1 to retain the complete virtual space in "
            "the periodic TREXIO export; this can be substantially more expensive."
        )
        cp2k_form.addRow("Added MOs", self.cp2k_added_mos)
        layout.addWidget(self.cp2k_group)

        self.periodic_wavefunction_group = QGroupBox("Periodic wavefunction export")
        periodic_export_layout = QVBoxLayout(self.periodic_wavefunction_group)
        self.periodic_wavefunction_export = QCheckBox(
            "Export periodic HAR / accepted XCW wavefunction as TREXIO"
        )
        self.periodic_wavefunction_export.setToolTip(
            "TREXIO retains the unit cell, k points, weights, complex Bloch "
            "coefficients and occupations. HAR exports the external SCF state; "
            "XCW exports the accepted refined state plus its required real-space "
            "density sidecar. XCW orbital energies are not asserted."
        )
        periodic_export_layout.addWidget(self.periodic_wavefunction_export)
        periodic_export_note = QLabel(
            "Molecular WFN, WFX and NBO .47 files cannot exactly represent an "
            "infinite periodic wavefunction. lamaGOET therefore writes TREXIO. "
            "Crystal23 orbitals are reconstructed from its periodic overlap and "
            "Fock/Kohn–Sham matrices; CP2K orbitals come from MO_KP. "
            "Periodic XCW uses Tonto's accepted refined orbitals instead. Keep "
            "its TREXIO, density NPZ and JSON together: TREXIO alone does not "
            "include the native real-space reference-density correction."
        )
        periodic_export_note.setWordWrap(True)
        periodic_export_layout.addWidget(periodic_export_note)

        self.finite_wavefunction_export = QCheckBox(
            "Run a finite all-electron crystal-cluster calculation and write .47/.wfn/.wfx"
        )
        self.finite_wavefunction_export.setToolTip(
            "This starts a new finite Tonto SCF on an active region plus crystal "
            "buffer. It does not convert Bloch orbitals into a molecular file."
        )
        self.finite_wavefunction_export.toggled.connect(
            self._finite_wavefunction_changed
        )
        periodic_export_layout.addWidget(self.finite_wavefunction_export)
        self.finite_wavefunction_options = QWidget()
        finite_form = QFormLayout(self.finite_wavefunction_options)
        self.finite_basis_directory = QLineEdit()
        finite_form.addRow("Finite all-electron basis directory", self.finite_basis_directory)
        self.finite_basis_name = _editable_combo()
        self.finite_basis_name.addItems(TONTO_BASIS)
        finite_form.addRow("Finite all-electron basis name", self.finite_basis_name)
        self.finite_center_atom = QSpinBox()
        self.finite_center_atom.setRange(1, 100000)
        self.finite_center_atom.setValue(1)
        self.finite_center_atom.setToolTip(
            "One-based atom index in the crystallographic unit cell generated from the CIF."
        )
        finite_form.addRow("Active-region centre atom", self.finite_center_atom)
        self.finite_active_radius = QDoubleSpinBox()
        self.finite_active_radius.setRange(0.1, 100.0)
        self.finite_active_radius.setDecimals(2)
        self.finite_active_radius.setValue(2.0)
        self.finite_active_radius.setSuffix(" Å")
        finite_form.addRow("Active-region radius", self.finite_active_radius)
        self.finite_buffer_radii = QLineEdit("4.0,6.0")
        self.finite_buffer_radii.setToolTip(
            "Comma-separated quantum-buffer radii. Use at least two values to "
            "test sensitivity to the artificial boundary."
        )
        finite_form.addRow("Quantum-buffer radii", self.finite_buffer_radii)
        self.finite_cap_boundaries = QCheckBox(
            "Hydrogen-cap severed bonds in extended covalent networks"
        )
        self.finite_cap_boundaries.setChecked(True)
        finite_form.addRow("Boundary treatment", self.finite_cap_boundaries)
        self.finite_prepare_only = QCheckBox(
            "Prepare and validate cluster inputs only (do not run Tonto)"
        )
        finite_form.addRow("Testing mode", self.finite_prepare_only)
        finite_note = QLabel(
            "Keep the periodic export bundle, including both XCW sidecars. The finite "
            "files are a separate buffered-cluster calculation, not a conversion of "
            "the refined XCW density. Inspect every generated "
            "XYZ and compare active-region observables across buffer radii before use."
        )
        finite_note.setWordWrap(True)
        finite_form.addRow(finite_note)
        periodic_export_layout.addWidget(self.finite_wavefunction_options)
        # Construct these shared controls here before loading saved options;
        # their single Qt parent/layout is the XCW tab below, not the HAR form.

        if self.submission_mode == "cluster":
            note_text = (
                "Cluster mode: OK saves job_options.txt, writes lamaGOET.pbs, "
                "and submits it with qsub. It never starts a local HAR."
            )
            ok_text = "OK — submit to cluster"
            save_text = "Save without submitting"
        else:
            note_text = (
                "Local mode: OK saves job_options.txt and starts lamaGOET.sh on "
                "this computer. It never writes a PBS file or calls qsub."
            )
            ok_text = "OK — run locally"
            save_text = "Save without running"
        note = QLabel(
            note_text
            + " Saved XCW/plot settings which are not shown here are preserved "
            "unchanged."
        )
        note.setWordWrap(True)
        note.setFrameShape(QFrame.Shape.StyledPanel)
        layout.addWidget(note)
        action_row = QHBoxLayout()
        save_button = QPushButton(save_text)
        save_button.clicked.connect(self.save_options)
        action_row.addWidget(save_button)
        action_row.addStretch(1)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self.close)
        self.header_layout.addWidget(self.cancel_button)
        self.kill_button = QPushButton("Kill job")
        self.kill_button.setEnabled(False)
        self.kill_button.clicked.connect(self.kill_job)
        self.header_layout.addWidget(self.kill_button)
        self.run_button = QPushButton(ok_text)
        self.run_button.setDefault(True)
        self.run_button.clicked.connect(self.submit_job)
        self.header_layout.addWidget(self.run_button)
        layout.addLayout(action_row)
        layout.addStretch(1)
        scroll.setWidget(content)
        # The form itself scrolls, so a large fixed minimum only served to lock
        # the main splitter close to its startup position.
        scroll.setMinimumWidth(300)
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(scroll, "HAR")
        self.advanced_har_tab = self._advanced_har_panel()
        tabs.addTab(self.advanced_har_tab, "Advanced HAR")
        from .riding_tab import RidingTab
        self.riding_tab = RidingTab(lambda: self.cif_path.text().strip(), self)
        riding_scroll = QScrollArea()
        riding_scroll.setWidgetResizable(True)
        riding_scroll.setWidget(self.riding_tab)
        riding_scroll.setMinimumWidth(300)
        tabs.addTab(riding_scroll, "Riding / restraints")
        self.elmo_advanced_tab = self._elmo_advanced_panel()
        tabs.addTab(self.elmo_advanced_tab, "ELMO advanced")
        tabs.addTab(self._xcw_panel(), "XCW")
        tabs.addTab(self._plots_panel(), "Plots")
        tabs.addTab(self._settings_panel(), "Settings")
        return tabs

    @staticmethod
    def _form_scroll(form: QFormLayout) -> QScrollArea:
        page = QWidget()
        page.setLayout(form)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        return scroll

    def _advanced_har_panel(self) -> QScrollArea:
        form = QFormLayout()
        self.energy_convergence = QLineEdit("0.00001")
        form.addRow("Energy convergence", self.energy_convergence)
        self.linear_dependence = QLineEdit()
        form.addRow("Tonto linear-dependence tolerance", self.linear_dependence)

        self.tonto_weighting_group = QGroupBox("Least-squares weighting")
        weighting_form = QFormLayout(self.tonto_weighting_group)
        self.tonto_refinement_target = QComboBox()
        self.tonto_refinement_target.addItem(
            "F amplitudes (Tonto default)", "f"
        )
        self.tonto_refinement_target.addItem("F-squared intensities", "f2")
        self.tonto_refinement_target.setToolTip(
            "Select the observations minimized by least squares. This is "
            "independent of the weighting law, except that SHELXL WGHT is "
            "defined for F-squared and therefore requires that target."
        )
        self.tonto_refinement_target.currentIndexChanged.connect(
            self._weighting_controls_changed
        )
        weighting_form.addRow(
            "Least-squares target", self.tonto_refinement_target
        )
        self.tonto_weighting_scheme = QComboBox()
        self.tonto_weighting_scheme.addItem(
            "Tonto inverse-sigma (default)", "sigma"
        )
        self.tonto_weighting_scheme.addItem(
            "SHELXL WGHT on F-squared", "shelxl"
        )
        self.tonto_weighting_scheme.currentIndexChanged.connect(
            self._weighting_controls_changed
        )
        weighting_form.addRow("Weighting scheme", self.tonto_weighting_scheme)
        self.tonto_weighting_explanation = QLabel(
            "The default preserves Tonto's established inverse-sigma "
            "least-squares weights for the selected target. Select SHELXL "
            "only when reproducing a refinement whose WGHT coefficients "
            "are known. For the usual SHELXL instruction 'WGHT a b', use "
            "A=a, B=b, C=D=E=0, and F=1/3."
        )
        self.tonto_weighting_explanation.setWordWrap(True)
        weighting_form.addRow(self.tonto_weighting_explanation)

        self.tonto_weighting_parameters = QWidget()
        weighting_parameters_layout = QGridLayout(
            self.tonto_weighting_parameters
        )
        weighting_parameters_layout.setContentsMargins(0, 0, 0, 0)
        self.shelxl_weight_parameters: list[QDoubleSpinBox] = []
        for index, letter in enumerate("ABCDEF"):
            parameter = QDoubleSpinBox()
            if letter == "F":
                parameter.setRange(0.0, 1.0)
            else:
                parameter.setRange(-1.0e9, 1.0e9)
            parameter.setDecimals(10)
            parameter.setSingleStep(0.01)
            parameter.setValue(0.0)
            parameter.setMaximumWidth(150)
            standard_mapping = {
                "A": "For a standard 'WGHT a b' instruction, A=a.",
                "B": "For a standard 'WGHT a b' instruction, B=b.",
                "C": "For a standard 'WGHT a b' instruction, C=0.",
                "D": "For a standard 'WGHT a b' instruction, D=0.",
                "E": "For a standard 'WGHT a b' instruction, E=0.",
                "F": "For a standard 'WGHT a b' instruction, F=1/3.",
            }
            parameter.setToolTip(
                f"SHELXL WGHT parameter {letter}. "
                f"{standard_mapping[letter]} Only enter all six values when "
                "the refinement explicitly supplies the extended form."
            )
            row = index // 3
            column = (index % 3) * 2
            weighting_parameters_layout.addWidget(QLabel(letter), row, column)
            weighting_parameters_layout.addWidget(
                parameter, row, column + 1
            )
            self.shelxl_weight_parameters.append(parameter)
        weighting_form.addRow("WGHT parameters A-F", self.tonto_weighting_parameters)
        form.addRow(self.tonto_weighting_group)

        self.tonto_solver_group = QGroupBox("Nonlinear least-squares solver")
        solver_form = QFormLayout(self.tonto_solver_group)
        self.tonto_least_squares_solver = QComboBox()
        self.tonto_least_squares_solver.addItem(
            "Automatic (Gauss-Newton; LM for anharmonicity)", "gauss-newton"
        )
        self.tonto_least_squares_solver.addItem(
            "Gauss-Newton (explicit undamped)", "gauss-newton-direct"
        )
        self.tonto_least_squares_solver.addItem(
            "SHELXL-style fixed damping", "shelxl-damped"
        )
        self.tonto_least_squares_solver.addItem(
            "Adaptive Levenberg-Marquardt", "levenberg-marquardt"
        )
        self.tonto_least_squares_solver.currentIndexChanged.connect(
            self._solver_controls_changed
        )
        solver_form.addRow("Solver", self.tonto_least_squares_solver)
        self.tonto_solver_explanation = QLabel()
        self.tonto_solver_explanation.setWordWrap(True)
        solver_form.addRow(self.tonto_solver_explanation)

        self.tonto_shelxl_damping_parameters = QWidget()
        shelxl_damping_form = QFormLayout(
            self.tonto_shelxl_damping_parameters
        )
        shelxl_damping_form.setContentsMargins(0, 0, 0, 0)
        self.shelxl_damp = QDoubleSpinBox()
        self.shelxl_damp.setRange(0.0, 1.0e9)
        self.shelxl_damp.setDecimals(6)
        self.shelxl_damp.setValue(0.7)
        self.shelxl_damp.setToolTip(
            "Nonnegative fixed diagonal damping parameter."
        )
        shelxl_damping_form.addRow("DAMP", self.shelxl_damp)
        self.shelxl_limse = QDoubleSpinBox()
        self.shelxl_limse.setRange(0.0, 1.0e9)
        self.shelxl_limse.setDecimals(6)
        self.shelxl_limse.setValue(15.0)
        self.shelxl_limse.setToolTip(
            "Maximum shift/esd applied uniformly to non-scale parameters; "
            "zero computes uncertainties without applying a structural shift."
        )
        shelxl_damping_form.addRow("LIMSE (maximum shift/esd)", self.shelxl_limse)
        solver_form.addRow(
            "Fixed damping controls", self.tonto_shelxl_damping_parameters
        )

        self.tonto_lm_parameters = QWidget()
        lm_form = QFormLayout(self.tonto_lm_parameters)
        lm_form.setContentsMargins(0, 0, 0, 0)
        self.lm_initial_lambda = QDoubleSpinBox()
        self.lm_initial_lambda.setRange(1.0e-12, 1.0e12)
        self.lm_initial_lambda.setDecimals(12)
        self.lm_initial_lambda.setValue(1.0e-3)
        lm_form.addRow("Initial lambda", self.lm_initial_lambda)
        self.lm_lambda_up = QDoubleSpinBox()
        self.lm_lambda_up.setRange(1.000001, 1.0e9)
        self.lm_lambda_up.setDecimals(6)
        self.lm_lambda_up.setValue(10.0)
        lm_form.addRow("Rejected-step lambda multiplier", self.lm_lambda_up)
        self.lm_lambda_down = QDoubleSpinBox()
        self.lm_lambda_down.setRange(1.0e-9, 0.999999999)
        self.lm_lambda_down.setDecimals(9)
        self.lm_lambda_down.setValue(0.1)
        lm_form.addRow("Accepted-step lambda multiplier", self.lm_lambda_down)
        self.lm_max_trials = QSpinBox()
        self.lm_max_trials.setRange(1, 1000)
        self.lm_max_trials.setValue(8)
        lm_form.addRow("Maximum trial steps", self.lm_max_trials)
        solver_form.addRow("Adaptive LM controls", self.tonto_lm_parameters)
        form.addRow(self.tonto_solver_group)

        self.absolute_structure_group = QGroupBox(
            "Absolute-structure analysis"
        )
        absolute_structure_form = QFormLayout(
            self.absolute_structure_group
        )
        self.calculate_flack_parameter = QCheckBox(
            "Calculate post-refinement Flack x"
        )
        self.calculate_flack_parameter.setToolTip(
            "Calculate the Parsons quotient estimate after the structural "
            "least-squares fit. This does not add x to the coordinate/ADP "
            "normal matrix or alter the residual-density map. It requires a "
            "noncentrosymmetric structure, anomalous dispersion, and MERG 2."
        )
        absolute_structure_form.addRow(self.calculate_flack_parameter)
        absolute_structure_note = QLabel(
            "Parsons, Flack and Wagner, Acta Cryst. B69 (2013) 249-259; "
            "reported in CIF as _refine_ls_abs_structure_Flack with the "
            "method in _refine_ls_abs_structure_details."
        )
        absolute_structure_note.setWordWrap(True)
        absolute_structure_form.addRow(absolute_structure_note)
        form.addRow(self.absolute_structure_group)

        # Keep every HAR-level Crystal23 control together in Advanced HAR. The
        # executable path remains in Settings, while XCW-only/shared periodic
        # export controls remain in their own purpose-specific sections.
        self.crystal_advanced_fields = QWidget()
        crystal_advanced_form = QFormLayout(self.crystal_advanced_fields)
        crystal_advanced_form.setContentsMargins(0, 0, 0, 0)
        self.max_xtal_cycles = QLineEdit()
        crystal_advanced_form.addRow(
            "Maximum Crystal cycles (blank = automatic)", self.max_xtal_cycles
        )
        self.crystal_biposize = QLineEdit()
        self.crystal_biposize.setValidator(
            QIntValidator(1, 2_147_483_647, self.crystal_biposize)
        )
        self.crystal_biposize.setPlaceholderText("blank = CRYSTAL23 default")
        self.crystal_biposize.setToolTip(
            "Optional CRYSTAL23 BIPOSIZE buffer length in words. Use the value "
            "recommended by a GENBUD warning; blank omits the keyword."
        )
        crystal_advanced_form.addRow("Crystal BIPOSIZE", self.crystal_biposize)
        self.crystal_ilasize = QLineEdit()
        self.crystal_ilasize.setValidator(
            QIntValidator(1, 2_147_483_647, self.crystal_ilasize)
        )
        self.crystal_ilasize.setPlaceholderText(
            "blank = CRYSTAL23 default (6000)"
        )
        self.crystal_ilasize.setToolTip(
            "Optional CRYSTAL23 ILASIZE for the Coulomb-integral ILA array. "
            "Use a value above the reported limit; blank omits the keyword."
        )
        crystal_advanced_form.addRow("Crystal ILASIZE", self.crystal_ilasize)
        self.supercon = QCheckBox("Use Crystal SUPERCON")
        crystal_advanced_form.addRow(self.supercon)
        shrink_row = QWidget()
        shrink_layout = QHBoxLayout(shrink_row)
        shrink_layout.setContentsMargins(0, 0, 0, 0)
        self.shrink_a = QSpinBox()
        self.shrink_a.setRange(1, 999)
        self.shrink_a.setValue(2)
        self.shrink_b = QSpinBox()
        self.shrink_b.setRange(1, 999)
        self.shrink_b.setValue(2)
        shrink_layout.addWidget(QLabel("SHRINK A"))
        shrink_layout.addWidget(self.shrink_a)
        shrink_layout.addWidget(QLabel("SHRINK B"))
        shrink_layout.addWidget(self.shrink_b)
        crystal_advanced_form.addRow("Crystal k-point shrinking", shrink_row)
        self.crystal_group.layout().addWidget(self.crystal_advanced_fields)
        form.addRow(self.crystal_group)

        self.hirshfeld_i_group = QGroupBox(
            "Experimental periodic Hirshfeld-I"
        )
        hirshfeld_i_form = QFormLayout(self.hirshfeld_i_group)
        self.hirshfeld_i_max_iterations = QSpinBox()
        self.hirshfeld_i_max_iterations.setRange(1, 1000)
        self.hirshfeld_i_max_iterations.setValue(50)
        self.hirshfeld_i_max_iterations.setToolTip(
            "Maximum self-consistent charge/population iterations inside one "
            "periodic stockholder partition. This is distinct from the outer "
            "HAR geometry cycles."
        )
        hirshfeld_i_form.addRow(
            "Maximum charge iterations", self.hirshfeld_i_max_iterations
        )
        self.hirshfeld_i_charge_tolerance = QDoubleSpinBox()
        self.hirshfeld_i_charge_tolerance.setRange(1.0e-12, 1.0)
        self.hirshfeld_i_charge_tolerance.setDecimals(12)
        self.hirshfeld_i_charge_tolerance.setSingleStep(1.0e-4)
        self.hirshfeld_i_charge_tolerance.setValue(5.0e-4)
        self.hirshfeld_i_charge_tolerance.setSuffix(" e")
        self.hirshfeld_i_charge_tolerance.setToolTip(
            "Convergence threshold for the largest change in any independent "
            "atom charge between Hirshfeld-I iterations."
        )
        hirshfeld_i_form.addRow(
            "Charge tolerance", self.hirshfeld_i_charge_tolerance
        )
        self.hirshfeld_i_mixing = QDoubleSpinBox()
        self.hirshfeld_i_mixing.setRange(0.001, 1.0)
        self.hirshfeld_i_mixing.setDecimals(6)
        self.hirshfeld_i_mixing.setSingleStep(0.05)
        self.hirshfeld_i_mixing.setValue(0.5)
        self.hirshfeld_i_mixing.setToolTip(
            "Linear mixing applied to each new charge vector. Smaller values "
            "are more strongly damped; 1.0 applies the undamped update."
        )
        hirshfeld_i_form.addRow("Charge mixing", self.hirshfeld_i_mixing)
        form.addRow(self.hirshfeld_i_group)

        self.max_ls_cycles = QSpinBox()
        self.max_ls_cycles.setRange(1, 10000)
        self.max_ls_cycles.setValue(30)
        self.max_ls_cycles_label = QLabel("Maximum least-squares cycles")
        self.max_ls_cycles.setToolTip(
            "For dynamic observed density this limits the phase-updated "
            "density-shape outer cycles; no structural least-squares matrix "
            "is solved."
        )
        form.addRow(self.max_ls_cycles_label, self.max_ls_cycles)
        self.max_phar_cycles = QSpinBox()
        self.max_phar_cycles.setRange(1, 10000)
        self.max_phar_cycles.setValue(10)
        form.addRow("Maximum pHAR cycles", self.max_phar_cycles)
        self.nsa2_accuracy = QSpinBox()
        self.nsa2_accuracy.setRange(0, 99)
        self.nsa2_accuracy.setValue(2)
        form.addRow("NoSpherA2 accuracy", self.nsa2_accuracy)
        self.minimum_correlation = QLineEdit()
        form.addRow("Minimum correlation coefficient", self.minimum_correlation)
        self.powder_har = QCheckBox("Powder HAR")
        form.addRow(self.powder_har)
        self.use_nosphera2 = QCheckBox("Use NoSpherA2")
        form.addRow(self.use_nosphera2)
        self.use_becke = QCheckBox("Use a non-default Becke grid")
        form.addRow(self.use_becke)
        self.becke_accuracy = QComboBox()
        self.becke_accuracy.setEditable(True)
        self.becke_accuracy.addItems(
            ["very_low", "sg-1", "low", "medium", "high", "very_high", "extreme", "best"]
        )
        self.becke_accuracy.setCurrentText("extreme")
        form.addRow("Becke accuracy", self.becke_accuracy)
        self.becke_pruning = QComboBox()
        self.becke_pruning.setEditable(True)
        self.becke_pruning.addItems(["none", "sg1", "robust"])
        form.addRow("Becke pruning scheme", self.becke_pruning)
        self.har_energy_repeat_tol = QLineEdit("1.0E-10")
        form.addRow("Stationary-wavefunction energy tolerance", self.har_energy_repeat_tol)
        self.har_scf_rmsd_tol = QLineEdit("1.0E-8")
        form.addRow("Stationary-wavefunction RMSD tolerance", self.har_scf_rmsd_tol)
        self._weighting_controls_changed()
        return self._form_scroll(form)

    def _elmo_advanced_panel(self) -> QScrollArea:
        form = QFormLayout()
        self.use_gamess = QCheckBox("Use GAMESS-US through ELMOdb")
        form.addRow(self.use_gamess)
        self.n_disulfide = QSpinBox()
        self.n_disulfide.setRange(0, 100000)
        form.addRow("Number of disulfide bonds", self.n_disulfide)
        self.disulfide_atoms = QPlainTextEdit()
        self.disulfide_atoms.setPlaceholderText("Atom-number pairs, one pair per line")
        self.disulfide_atoms.setMaximumHeight(100)
        form.addRow("Disulfide-bond atoms", self.disulfide_atoms)
        self.n_tail = QSpinBox()
        self.n_tail.setRange(0, 100000)
        form.addRow("Number of tailored residues", self.n_tail)
        self.atom_tail = QSpinBox()
        self.atom_tail.setRange(0, 1000000)
        self.atom_tail.setValue(100)
        form.addRow("Tail atom limit", self.atom_tail)
        self.fragment_tail = QSpinBox()
        self.fragment_tail.setRange(0, 1000000)
        self.fragment_tail.setValue(200)
        form.addRow("Tail fragment limit", self.fragment_tail)
        self.manual_residue = QPlainTextEdit()
        self.manual_residue.setMaximumHeight(180)
        form.addRow("Tailor-made residue definition", self.manual_residue)
        return self._form_scroll(form)

    def _xcw_panel(self) -> QScrollArea:
        form = QFormLayout()
        self.xcw_only = QCheckBox("Perform XCW only (based on input geometry, no HAR)")
        form.addRow(self.xcw_only)
        self.xray_restrained = QCheckBox("Perform XWR (HAR+XCW) job")
        form.addRow(self.xray_restrained)

        self.xcw_mode = QComboBox()
        self.xcw_mode.addItem("Molecular XCW (legacy Tonto constrained SCF)", "molecular")
        self.xcw_mode.addItem(
            "Experimental periodic XCW (fixed geometry, native Crystal23 orbitals)",
            "periodic",
        )
        self.xcw_mode.currentIndexChanged.connect(self._xcw_mode_changed)
        form.addRow("XCW implementation", self.xcw_mode)

        self.xcw_mode_explanation = QLabel()
        self.xcw_mode_explanation.setWordWrap(True)
        form.addRow(self.xcw_mode_explanation)

        self.molecular_xcw_options = QGroupBox("Molecular XCW controls")
        molecular_form = QFormLayout(self.molecular_xcw_options)
        self.method_xcw = _editable_combo()
        self.method_xcw.addItems(METHODS["Tonto"])
        molecular_form.addRow("XCW method", self.method_xcw)
        self.basis_xcw = _editable_combo()
        self.basis_xcw.addItems(TONTO_BASIS)
        molecular_form.addRow("XCW basis", self.basis_xcw)
        self.xcw_sc_charges = QCheckBox("Use SC cluster charges in XCW")
        molecular_form.addRow(self.xcw_sc_charges)
        self.xcw_sc_radius = QLineEdit("8")
        molecular_form.addRow("XCW cluster radius (Å)", self.xcw_sc_radius)
        self.xcw_defragment = QCheckBox("Complete XCW cluster molecules")
        molecular_form.addRow(self.xcw_defragment)
        form.addRow(self.molecular_xcw_options)

        self.periodic_xcw_options = QGroupBox(
            "Experimental fixed-geometry periodic XCW controls"
        )
        periodic_form = QFormLayout(self.periodic_xcw_options)
        self.periodic_xcw_reference_dft = QComboBox()
        for label, value in PERIODIC_XCW_REFERENCE_METHODS:
            self.periodic_xcw_reference_dft.addItem(label, value)
        self.periodic_xcw_reference_dft.currentIndexChanged.connect(
            self._periodic_xcw_reference_method_changed
        )
        periodic_form.addRow("Native reference method", self.periodic_xcw_reference_dft)
        self.periodic_xcw_exchange_radius = QSpinBox()
        self.periodic_xcw_exchange_radius.setRange(2, 12)
        self.periodic_xcw_exchange_radius.setValue(4)
        self.periodic_xcw_exchange_radius.setToolTip(
            "Finite lattice-sum radius for experimental HF/PBE0 exact exchange. "
            "Converge this value for every system; it is not used by BLYP or PBE."
        )
        periodic_form.addRow(
            "Exact-exchange lattice radius",
            self.periodic_xcw_exchange_radius,
        )
        self.periodic_xcw_reference_basis = _editable_combo()
        self.periodic_xcw_reference_basis.addItems(BASIS["Crystal14"])
        periodic_form.addRow("Crystal23/Tonto all-electron basis", self.periodic_xcw_reference_basis)
        self.periodic_xcw_custom_basis = QCheckBox(
            "Use an exact paired custom Crystal23/Tonto basis"
        )
        self.periodic_xcw_custom_basis.toggled.connect(
            self._periodic_xcw_custom_basis_changed
        )
        periodic_form.addRow(self.periodic_xcw_custom_basis)

        self.periodic_xcw_crystal_basis_row = QWidget()
        crystal_basis_layout = QHBoxLayout(self.periodic_xcw_crystal_basis_row)
        crystal_basis_layout.setContentsMargins(0, 0, 0, 0)
        self.periodic_xcw_crystal_basis_file = QLineEdit()
        self.periodic_xcw_crystal_basis_file.setPlaceholderText(
            "CRYSTAL shell block ending with one 99 0"
        )
        crystal_basis_layout.addWidget(self.periodic_xcw_crystal_basis_file)
        crystal_basis_button = QPushButton("Browse…")
        crystal_basis_button.clicked.connect(
            self.choose_periodic_xcw_crystal_basis
        )
        crystal_basis_layout.addWidget(crystal_basis_button)
        periodic_form.addRow(
            "Custom Crystal23 basis block",
            self.periodic_xcw_crystal_basis_row,
        )

        self.periodic_xcw_tonto_basis_row = QWidget()
        tonto_basis_layout = QHBoxLayout(self.periodic_xcw_tonto_basis_row)
        tonto_basis_layout.setContentsMargins(0, 0, 0, 0)
        self.periodic_xcw_tonto_basis_file = QLineEdit()
        self.periodic_xcw_tonto_basis_file.setPlaceholderText(
            "Exact Tonto basis-library sidecar"
        )
        tonto_basis_layout.addWidget(self.periodic_xcw_tonto_basis_file)
        tonto_basis_button = QPushButton("Browse…")
        tonto_basis_button.clicked.connect(
            self.choose_periodic_xcw_tonto_basis
        )
        tonto_basis_layout.addWidget(tonto_basis_button)
        periodic_form.addRow(
            "Matching Tonto basis sidecar",
            self.periodic_xcw_tonto_basis_row,
        )
        self.periodic_xcw_tonto_basis_name = QLineEdit()
        self.periodic_xcw_tonto_basis_name.setPlaceholderText(
            "e.g. core-decontracted-carbon"
        )
        periodic_form.addRow(
            "Tonto basis name",
            self.periodic_xcw_tonto_basis_name,
        )
        custom_basis_note = QLabel(
            "Use this only for an explicitly matched pair, such as the retained "
            "46-AO Diamond core-decontracted test. Tonto rejects an AO-count or "
            "central-overlap mismatch. A larger AO count is not automatically a "
            "better density; the standard validated basis remains the default."
        )
        custom_basis_note.setWordWrap(True)
        periodic_form.addRow(custom_basis_note)
        self.periodic_xcw_grid = QLineEdit("24 24 24")
        self.periodic_xcw_grid.setPlaceholderText("Nx Ny Nz")
        periodic_form.addRow("Periodic KS grid", self.periodic_xcw_grid)
        self.periodic_xcw_density_radius = QSpinBox()
        self.periodic_xcw_density_radius.setRange(1, 100)
        self.periodic_xcw_density_radius.setValue(1)
        periodic_form.addRow("Direct-density lattice radius", self.periodic_xcw_density_radius)
        self.periodic_xcw_convergence = QLineEdit("1.0E-6")
        periodic_form.addRow("Objective/projector tolerance", self.periodic_xcw_convergence)
        self.periodic_xcw_damping = QDoubleSpinBox()
        self.periodic_xcw_damping.setRange(0.0, 0.99)
        self.periodic_xcw_damping.setDecimals(3)
        self.periodic_xcw_damping.setSingleStep(0.05)
        self.periodic_xcw_damping.setValue(0.5)
        periodic_form.addRow("Old-iterate damping", self.periodic_xcw_damping)
        self.periodic_xcw_max_iterations = QSpinBox()
        self.periodic_xcw_max_iterations.setRange(2, 10000)
        self.periodic_xcw_max_iterations.setValue(20)
        periodic_form.addRow("Maximum iterations per lambda", self.periodic_xcw_max_iterations)
        self.periodic_xcw_r_free = QSpinBox()
        self.periodic_xcw_r_free.setRange(0, 50)
        self.periodic_xcw_r_free.setSuffix(" %")
        self.periodic_xcw_r_free.setValue(10)
        periodic_form.addRow("Deterministic held-out reflections", self.periodic_xcw_r_free)
        self.periodic_xcw_restart = QCheckBox("Restart from this job's periodic-XCW checkpoint")
        periodic_form.addRow(self.periodic_xcw_restart)
        self.periodic_xcw_write_checkpoint = QCheckBox("Write restart checkpoint after each iteration")
        self.periodic_xcw_write_checkpoint.setChecked(True)
        periodic_form.addRow(self.periodic_xcw_write_checkpoint)
        periodic_note = QLabel(
            "Periodic XCW optimizes only Tonto's k-resolved orbitals; "
            "atomic coordinates and displacement parameters remain fixed. A "
            "fresh Crystal23 NEWK+CRYAPI_OUT reference is calculated at that "
            "geometry: compact GRED supplies the direct-lattice matrices, and "
            "KRED supplies the native full-zone Bloch orbitals. Tonto validates "
            "the mesh, occupations, metric, projector, time reversal and space-"
            "group covariance before XCW starts. KRED alone cannot replace GRED: "
            "a finite k mesh does not uniquely determine the off-cell density "
            "blocks needed for real-space partitioning. For CP2K XWR the fresh "
            "Crystal23 step is required because the CP2K bridge has no "
            "compatible orbital/overlap/Fock state. HF and PBE0 are experimental: "
            "Tonto evaluates exact exchange with an explicit finite lattice sum, "
            "so the exchange radius must be converged and the workload guard can "
            "reject systems that are too large."
        )
        periodic_note.setWordWrap(True)
        periodic_form.addRow(periodic_note)
        form.addRow(self.periodic_xcw_options)
        self._periodic_xcw_custom_basis_changed(False)
        self._periodic_xcw_reference_method_changed()

        self.lambda_initial = QLineEdit("0")
        self.lambda_step = QLineEdit("0.1")
        self.lambda_max = QLineEdit("1")
        form.addRow("Initial lambda", self.lambda_initial)
        form.addRow("Lambda step", self.lambda_step)
        form.addRow("Maximum lambda", self.lambda_max)
        form.addRow(self.periodic_wavefunction_group)
        self._xcw_mode_changed()
        return self._form_scroll(form)

    def _plots_panel(self) -> QScrollArea:
        form = QFormLayout()
        self.anharmonic_pdf_options = QGroupBox(
            "Anharmonic atomic probability-density cubes"
        )
        anharmonic_pdf_form = QFormLayout(self.anharmonic_pdf_options)
        self.anharmonic_pdf_auto_size = QCheckBox(
            "Automatically size each cube from its boundary density"
        )
        self.anharmonic_pdf_auto_size.setChecked(True)
        self.anharmonic_pdf_auto_size.toggled.connect(
            self._anharmonic_pdf_controls_changed
        )
        anharmonic_pdf_form.addRow(self.anharmonic_pdf_auto_size)
        self.anharmonic_pdf_boundary_cutoff = QDoubleSpinBox()
        self.anharmonic_pdf_boundary_cutoff.setDecimals(6)
        self.anharmonic_pdf_boundary_cutoff.setRange(0.000001, 1.0)
        self.anharmonic_pdf_boundary_cutoff.setSingleStep(0.001)
        self.anharmonic_pdf_boundary_cutoff.setValue(0.001)
        self.anharmonic_pdf_boundary_cutoff.setSuffix(" Å⁻³")
        self.anharmonic_pdf_boundary_cutoff.setToolTip(
            "Auto-sizing expands the box until the maximum absolute signed "
            "probability density on every face is no larger than this value."
        )
        anharmonic_pdf_form.addRow(
            "Boundary |P(u)| cutoff", self.anharmonic_pdf_boundary_cutoff
        )
        self.anharmonic_pdf_separation = QDoubleSpinBox()
        self.anharmonic_pdf_separation.setDecimals(3)
        self.anharmonic_pdf_separation.setRange(0.01, 1.0)
        self.anharmonic_pdf_separation.setSingleStep(0.01)
        self.anharmonic_pdf_separation.setValue(0.1)
        self.anharmonic_pdf_separation.setSuffix(" Å")
        anharmonic_pdf_form.addRow(
            "Grid separation", self.anharmonic_pdf_separation
        )
        anharmonic_pdf_widths = QWidget()
        anharmonic_pdf_widths_layout = QHBoxLayout(anharmonic_pdf_widths)
        anharmonic_pdf_widths_layout.setContentsMargins(0, 0, 0, 0)
        self.anharmonic_pdf_width_x = QDoubleSpinBox()
        self.anharmonic_pdf_width_y = QDoubleSpinBox()
        self.anharmonic_pdf_width_z = QDoubleSpinBox()
        for label, widget in (
            ("X", self.anharmonic_pdf_width_x),
            ("Y", self.anharmonic_pdf_width_y),
            ("Z", self.anharmonic_pdf_width_z),
        ):
            widget.setDecimals(2)
            widget.setRange(0.2, 100.0)
            widget.setSingleStep(0.5)
            widget.setValue(4.0)
            widget.setSuffix(" Å")
            anharmonic_pdf_widths_layout.addWidget(QLabel(label))
            anharmonic_pdf_widths_layout.addWidget(widget)
        anharmonic_pdf_form.addRow("Manual box widths", anharmonic_pdf_widths)
        self.anharmonic_pdf_include_neighbours = QCheckBox(
            "Include nearby periodic-image atoms in the cube atom list"
        )
        self.anharmonic_pdf_include_neighbours.setChecked(True)
        anharmonic_pdf_form.addRow(self.anharmonic_pdf_include_neighbours)
        anharmonic_pdf_orders = QWidget()
        anharmonic_pdf_orders_layout = QHBoxLayout(anharmonic_pdf_orders)
        anharmonic_pdf_orders_layout.setContentsMargins(0, 0, 0, 0)
        self.anharmonic_pdf_second_order = QCheckBox("2nd (harmonic)")
        self.anharmonic_pdf_third_order = QCheckBox("3rd")
        self.anharmonic_pdf_fourth_order = QCheckBox("4th")
        for order in (
            self.anharmonic_pdf_second_order,
            self.anharmonic_pdf_third_order,
            self.anharmonic_pdf_fourth_order,
        ):
            order.setChecked(True)
            order.toggled.connect(self._anharmonic_pdf_controls_changed)
            anharmonic_pdf_orders_layout.addWidget(order)
        anharmonic_pdf_orders_layout.addStretch(1)
        anharmonic_pdf_form.addRow("Included PDF contributions", anharmonic_pdf_orders)
        self.anharmonic_pdf_contour_probability = QSpinBox()
        self.anharmonic_pdf_contour_probability.setRange(1, 99)
        self.anharmonic_pdf_contour_probability.setValue(50)
        self.anharmonic_pdf_contour_probability.setSuffix(" %")
        self.anharmonic_pdf_contour_probability.setToolTip(
            "Harmonic-reference enclosed probability used to report equal-"
            "magnitude positive and negative contour levels. It does not "
            "clip or rescale the cube."
        )
        anharmonic_pdf_form.addRow(
            "Symmetric contour probability",
            self.anharmonic_pdf_contour_probability,
        )
        anharmonic_pdf_note = QLabel(
            "Second order is the normalized harmonic P₀ term; third and fourth "
            "order are signed Gram–Charlier corrections. Checked terms are "
            "summed without clipping. The percentage supplies the same absolute "
            "contour magnitude for positive and negative surfaces; it does not "
            "reproduce MoleCoolQt's special −99% negative contour."
        )
        anharmonic_pdf_note.setWordWrap(True)
        anharmonic_pdf_form.addRow(anharmonic_pdf_note)
        form.addRow(self.anharmonic_pdf_options)
        self.shelxl_residual_map = QCheckBox(
            "Also calculate the nominal SHELXL FMAP 2 coefficient comparison"
        )
        self.shelxl_residual_map.setToolTip(
            "Keeps the established Tonto residual map and writes a separate "
            "cube using the nominal published coefficient (Fo-Fc) "
            "phase(Fc). Both maps use the same merged reflection set and "
            "grid. No undocumented sigma-dependent attenuation is inferred, "
            "so this is not the complete internal SHELXL map procedure. It "
            "is also not an Olex2/CCTBX map implementation."
        )
        form.addRow(self.shelxl_residual_map)
        self.plot_tonto = QCheckBox("Run Tonto plot calculation")
        form.addRow(self.plot_tonto)
        self.plot_deformation = QCheckBox("Deformation density")
        self.plot_dft_xc = QCheckBox("DFT XC potential")
        self.plot_density = QCheckBox("Electron density")
        self.plot_laplacian = QCheckBox("Laplacian")
        self.plot_negative_laplacian = QCheckBox("Negative Laplacian")
        self.plot_promolecule = QCheckBox("Promolecule density")
        for widget in (
            self.plot_deformation,
            self.plot_dft_xc,
            self.plot_density,
            self.plot_laplacian,
            self.plot_negative_laplacian,
            self.plot_promolecule,
        ):
            form.addRow(widget)
        self.plot_angstrom = QCheckBox("Plot dimensions are in Å")
        form.addRow(self.plot_angstrom)
        self.use_separation = QCheckBox(
            "Use explicit plot/final-residual grid separation"
        )
        self.use_separation.setToolTip(
            "Also controls the automatic final residual-density map. If this "
            "is unchecked, final residuals retain Tonto's 0.1 Å default. A "
            "0.05 Å value gives better-converged extrema at higher cost."
        )
        form.addRow(self.use_separation)
        self.separation = QLineEdit()
        self.separation.setPlaceholderText("e.g. 0.05")
        form.addRow("Grid separation (Å)", self.separation)
        self.use_all_points = QCheckBox(
            "Use explicit plot/final-residual grid points"
        )
        form.addRow(self.use_all_points)
        points_row = QWidget()
        points_layout = QHBoxLayout(points_row)
        points_layout.setContentsMargins(0, 0, 0, 0)
        self.points_x = QSpinBox(); self.points_x.setRange(1, 100000); self.points_x.setValue(10)
        self.points_y = QSpinBox(); self.points_y.setRange(1, 100000); self.points_y.setValue(10)
        self.points_z = QSpinBox(); self.points_z.setRange(1, 100000); self.points_z.setValue(10)
        for label, widget in (("X", self.points_x), ("Y", self.points_y), ("Z", self.points_z)):
            points_layout.addWidget(QLabel(label)); points_layout.addWidget(widget)
        form.addRow("Grid points", points_row)
        self.use_center = QCheckBox("Use an atom as plot centre")
        form.addRow(self.use_center)
        self.center_atom = QSpinBox(); self.center_atom.setRange(1, 100000)
        form.addRow("Centre atom", self.center_atom)
        self.x_axis = QLineEdit("1 2")
        self.y_axis = QLineEdit("1 3")
        form.addRow("X-axis atom pair", self.x_axis)
        form.addRow("Y-axis atom pair", self.y_axis)
        widths = QWidget(); widths_layout = QHBoxLayout(widths); widths_layout.setContentsMargins(0, 0, 0, 0)
        self.width_x = QLineEdit("10"); self.width_y = QLineEdit("10"); self.width_z = QLineEdit("10")
        for label, widget in (("X", self.width_x), ("Y", self.width_y), ("Z", self.width_z)):
            widths_layout.addWidget(QLabel(label)); widths_layout.addWidget(widget)
        form.addRow("Plot widths", widths)
        return self._form_scroll(form)

    def _path_control(self, line_edit: QLineEdit, *, directory: bool = False) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        # A full executable path is easily 40 characters; without a floor the
        # form squeezes these boxes down to a couple of directory names.
        line_edit.setMinimumWidth(340)
        layout.addWidget(line_edit, 1)
        button = QPushButton("Browse…")
        if directory:
            button.clicked.connect(lambda: self._choose_directory(line_edit))
        else:
            button.clicked.connect(lambda: self._choose_executable(line_edit))
        layout.addWidget(button)
        return row

    def _settings_panel(self) -> QScrollArea:
        form = QFormLayout()
        self.tonto_bin = QLineEdit("tonto")
        self.gaussian_bin = QLineEdit("g09")
        self.orca_bin = QLineEdit("orca")
        self.occ_bin = QLineEdit("occ")
        self.crystal_bin = QLineEdit("runcry23")
        self.crystal_parallel_bin = QLineEdit()
        self.crystal_parallel_bin.setPlaceholderText(
            "blank = runPcry23 beside the serial driver"
        )
        self.crystal_parallel_bin.setToolTip(
            "Optional site-specific CRYSTAL23 parallel driver. Leave blank to "
            "derive runPcry23 automatically from the configured runcry23 path."
        )
        self.elmodb_bin = QLineEdit("elmodb")
        self.gamess_bin = QLineEdit("gamess_int")
        self.jana_bin = QLineEdit("jana2006")
        for label, widget in (
            ("Tonto executable", self.tonto_bin),
            ("Gaussian executable", self.gaussian_bin),
            ("ORCA executable", self.orca_bin),
            ("OCC executable", self.occ_bin),
            ("Crystal23 executable", self.crystal_bin),
            ("Crystal23 parallel driver", self.crystal_parallel_bin),
            ("ELMOdb executable", self.elmodb_bin),
            ("GAMESS-US interface", self.gamess_bin),
            ("Jana executable", self.jana_bin),
            ("CP2K executable", self.cp2k_bin),
        ):
            form.addRow(label, self._path_control(widget))
        self.basis_directory = QLineEdit("/usr/local/bin/basis_sets")
        self.xcw_basis_directory = QLineEdit("/usr/local/bin/basis_sets")
        self.elmo_library = QLineEdit("/usr/local/bin/LIBRARIES")
        self.tonto_basis_directory = QLineEdit()
        for label, widget in (
            ("Tonto basis-set directory", self.basis_directory),
            ("XCW basis-set directory", self.xcw_basis_directory),
            ("ELMO libraries directory", self.elmo_library),
            ("CP2K/Tonto Slater basis directory", self.tonto_basis_directory),
        ):
            form.addRow(label, self._path_control(widget, directory=True))
        form.addRow("CP2K all-electron basis file", self.cp2k_basis_file_row)
        return self._form_scroll(form)

    def _structure_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        controls = QGridLayout()
        self.grow_mode = QComboBox()
        self.grow_mode.addItem("Asymmetric unit", "asu")
        self.grow_mode.addItem("Complete unit cell", "cell")
        self.grow_mode.addItem("Complete fragment(s)/molecule(s)", "molecules")
        self.grow_mode.addItem("Short contacts", "short_contacts")
        self.grow_mode.addItem("van der Waals radii", "vdw")
        self.grow_mode.addItem("Within radius of selected atom", "radius")
        self.grow_mode.addItem("Neighbouring cells (3×3×3)", "supercell")
        self.grow_mode.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.grow_mode.setMinimumContentsLength(24)
        self.grow_mode.currentIndexChanged.connect(self._grow_mode_changed)
        controls.addWidget(QLabel("Manual grow mode"), 0, 0)
        controls.addWidget(self.grow_mode, 0, 1, 1, 4)
        controls.setColumnStretch(1, 1)
        self.radius_label = QLabel("Distance")
        self.radius = QDoubleSpinBox()
        self.radius.setRange(1.0, 25.0)
        self.radius.setValue(4.0)
        self.radius.setSuffix(" Å")
        controls.addWidget(self.radius_label, 1, 0)
        controls.addWidget(self.radius, 1, 1)
        self.vdw_tolerance_label = QLabel("Tolerance")
        self.vdw_tolerance = QDoubleSpinBox()
        self.vdw_tolerance.setRange(-0.5, 3.0)
        self.vdw_tolerance.setSingleStep(0.1)
        self.vdw_tolerance.setValue(0.2)
        self.vdw_tolerance.setSuffix(" Å")
        controls.addWidget(self.vdw_tolerance_label, 1, 2)
        controls.addWidget(self.vdw_tolerance, 1, 3)
        apply_button = QPushButton("Apply")
        apply_button.clicked.connect(self.apply_grow)
        controls.addWidget(apply_button, 0, 5)
        reset_button = QPushButton("Reset view")
        reset_button.clicked.connect(lambda: self.viewer.reset_view())
        controls.addWidget(reset_button, 0, 6)
        layout.addWidget(self._control_strip(controls))

        display_controls = QGridLayout()
        self.show_cell = QCheckBox("Unit-cell box")
        self.show_cell.setChecked(True)
        self.show_cell.toggled.connect(self._display_changed)
        display_controls.addWidget(self.show_cell, 0, 0)
        self.show_labels = QCheckBox("Atom labels")
        self.show_labels.toggled.connect(self._display_changed)
        display_controls.addWidget(self.show_labels, 0, 1)
        display_controls.addWidget(QLabel("Projection"), 0, 2)
        self.projection_mode = QComboBox()
        self.projection_mode.addItem("Perspective", "perspective")
        self.projection_mode.addItem("Orthographic", "orthographic")
        self.projection_mode.currentIndexChanged.connect(self._display_changed)
        display_controls.addWidget(self.projection_mode, 0, 3)
        self.depth_cueing = QCheckBox("Depth cueing")
        self.depth_cueing.setChecked(True)
        self.depth_cueing.toggled.connect(self._display_changed)
        display_controls.addWidget(self.depth_cueing, 0, 4)
        self.show_ellipsoids = QCheckBox("ADP ellipsoids")
        self.show_ellipsoids.setChecked(True)
        self.show_ellipsoids.setToolTip(
            "Transforms CIF Uij values to Cartesian displacement tensors and "
            "draws their probability ellipsoids."
        )
        self.show_ellipsoids.toggled.connect(self._display_changed)
        display_controls.addWidget(self.show_ellipsoids, 1, 0)
        self.ellipsoid_probability_label = QLabel("Probability")
        display_controls.addWidget(self.ellipsoid_probability_label, 1, 1)
        self.ellipsoid_probability = QSpinBox()
        self.ellipsoid_probability.setRange(1, 99)
        self.ellipsoid_probability.setValue(50)
        self.ellipsoid_probability.setSuffix("%")
        self.ellipsoid_probability.valueChanged.connect(self._display_changed)
        display_controls.addWidget(self.ellipsoid_probability, 1, 2)
        self.follow_latest_cif = QCheckBox("Follow latest Tonto CIF")
        self.follow_latest_cif.setChecked(True)
        self.follow_latest_cif.setToolTip(
            "Reloads the newest local *.cif or *.cif2 written after each completed "
            "Tonto fit cycle. The structure source shown below confirms each reload."
        )
        display_controls.addWidget(self.follow_latest_cif, 1, 3, 1, 2)
        self.open_adp_cloud = QPushButton("Open displacement cloud…")
        self.open_adp_cloud.setToolTip("Open a Tonto displacement-model JSON or a U-mix archive CIF with its parameter table. Does not change the refinement model.")
        self.open_adp_cloud.clicked.connect(self._open_adp_cloud)
        display_controls.addWidget(self.open_adp_cloud, 1, 5)
        self.open_residual_cube = QPushButton('Open residual cube…')
        self.open_residual_cube.setToolTip('Read-only signed density surfaces from a scalar Gaussian cube. Explicit scalar units and adjustable isovalue; does not change the refinement.')
        self.open_residual_cube.clicked.connect(self._open_residual_cube)
        display_controls.addWidget(self.open_residual_cube, 2, 5)
        self.structure_status = QLabel("Structure: no CIF loaded")
        self.structure_status.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        display_controls.addWidget(self.structure_status, 2, 0, 1, 5)
        self.atom_status = QLabel("No atom selected")
        self.atom_status.setWordWrap(True)
        display_controls.addWidget(self.atom_status, 3, 0, 1, 5)
        display_controls.setColumnStretch(3, 1)
        layout.addWidget(self._control_strip(display_controls))

        self.viewer = StructureView()
        self.viewer.atom_selected.connect(self._atom_selected)
        layout.addWidget(self.viewer, 1)
        self._display_changed()

        bottom = QHBoxLayout()
        help_text = QLabel(
            "Left-drag rotates • wheel zooms • right/middle-drag pans • click an "
            "atom to select it. Two ordered clicks measure a distance; three measure "
            "A–B–C with B as the angle vertex. A fourth atom starts a new selection; "
            "Esc clears it. The last selected atom is used for radius growth. Export "
            "keeps the source unit cell and space "
            "group while adding the displayed atoms to the QM starting fragment."
        )
        help_text.setWordWrap(True)
        bottom.addWidget(help_text, 1)
        export = QPushButton("Export grown CIF…")
        export.clicked.connect(self.export_grown_cif)
        bottom.addWidget(export)
        layout.addLayout(bottom)
        self._grow_mode_changed()
        return panel

    @staticmethod
    def _control_strip(control_layout) -> QScrollArea:
        """Keep viewer controls usable without imposing their width on the splitter."""

        control_layout.setContentsMargins(0, 0, 0, 0)
        control_layout.setHorizontalSpacing(2)
        control_layout.setVerticalSpacing(3)
        content = QWidget()
        content.setLayout(control_layout)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(content)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(0)
        height = (
            content.sizeHint().height()
            + scroll.horizontalScrollBar().sizeHint().height()
            + 4
        )
        scroll.setFixedHeight(height)
        return scroll

    def _option(self, name: str, default: str = "") -> str:
        return self.saved_options.get(name, default)

    def load_options(self, path: str | Path) -> None:
        self.option_path = Path(path).resolve()
        self.saved_options = load_job_options(self.option_path)
        program = self._option("SCFCALCPROG", "Gaussian")
        index = self.program.findData(program)
        self.program.setCurrentIndex(max(0, index))
        self.job_name.setText(self._option("JOBNAME", "my_job"))
        self.qc_reuse_directory.clear()
        self.cif_path.setText(self._option("CIF"))
        self.hkl_path.setText(self._option("HKL"))
        self.complete_structure.setChecked(self._bool_option("COMPLETESTRUCT"))
        self.initial_adp.setChecked(self._bool_option("INITADP"))
        self.initial_adp_path.setText(self._option("INITADPFILE"))
        self.write_header.setChecked(self._bool_option("WRITEHEADER"))
        self.header_on_f.setChecked(self._bool_option("ONF", True))
        self.header_on_f2.setChecked(self._bool_option("ONF2"))
        merg_code = self._int_option("MERGCODE", 2)
        if merg_code == 2 and self._bool_option("USEEQUIV"):
            merg_code = 0
        self.merg_code.setCurrentIndex(
            max(0, self.merg_code.findData(merg_code))
        )
        self.extra_keywords.setText(self._option("EXTRAKEY"))
        self.external_basis.setChecked(self._bool_option("GAUSGEN"))
        self._set_combo_text(
            self.crystal_tonto_basis,
            self._option("CRYSTAL_TONTO_BASIS_NAME"),
        )
        basis_definition = (
            self.option_path.parent / self._basis_definition_filename(program)
        )
        self.basis_definition_path.setText(
            str(basis_definition) if basis_definition.exists() else ""
        )
        self.grimme.setChecked(self._bool_option("GAUSSEMPDISP"))
        self.relativistic.setChecked(self._bool_option("GAUSSREL"))
        self.dkh_basis_confirmed.setChecked(
            self._bool_option("DKH_BASIS_CONFIRMED")
        )
        self.charge.setValue(self._int_option("CHARGE", 0))
        self.multiplicity.setValue(self._int_option("MULTIPLICITY", 1))
        self.crystal_spinlock_cycles.setValue(self._int_option("CRYSTAL_SPINLOCK_CYCLES", 30))
        self.wave.setText(self._option("WAVE", "0.71073"))
        dispersion_source = self._option("DISPERSION_SOURCE", "fprime")
        dispersion_source_index = self.dispersion_source.findData(
            dispersion_source
        )
        self.dispersion_source.setCurrentIndex(
            max(0, dispersion_source_index)
        )
        try:
            self._dispersion_manual_overrides = parse_overrides(
                self._option("DISPERSION_MANUAL_OVERRIDES", "{}")
            )
        except DispersionError:
            # Preserve compatibility with hand-written/old option files. A
            # fresh save replaces malformed legacy text with a valid mapping.
            self._dispersion_manual_overrides = {}
        self.fcut.setText(self._option("FCUT", "3"))
        self.processors.setValue(self._int_option("NUMPROC", 1))
        self.tonto_processors.setValue(self._int_option("NUMPROCTONTO", 1))
        self.convergence.setText(self._option("CONVTOL", "0.01"))
        self.max_cycles.setValue(self._int_option("MAXCYCLE", 50))
        self.memory.setText(self._option("MEM", "1gb"))
        self.pbs_memory.setText(self._option("MEMPBS", "1gb"))
        self.email.setText(self._option("EMAIL"))
        self.use_hm_symbol.setChecked(self._bool_option("USEHMSYM"))
        self.network_compound.setChecked(self._bool_option("DEFRAGNETW"))
        self.use_previous_crystal_guess.setChecked(self._bool_option("USEGUESS"))
        setting_index = self.crystal_setting.findData(
            self._option("CRYSTAL_SETTING", "auto")
        )
        self.crystal_setting.setCurrentIndex(max(0, setting_index))
        stockholder_value = self._option("STOCKHOLDER_MODEL", "cluster")
        if stockholder_value == "periodic-hi" and program not in {
            "Crystal14",
            "CP2K",
        }:
            stockholder_value = "cluster"
        stockholder_index = self.stockholder_model.findData(stockholder_value)
        self.stockholder_model.setCurrentIndex(max(0, stockholder_index))
        self.hirshfeld_i_max_iterations.setValue(
            self._int_option("HIRSHFELD_I_MAX_ITERATIONS", 50)
        )
        self.hirshfeld_i_charge_tolerance.setValue(
            self._float_option("HIRSHFELD_I_CHARGE_TOLERANCE", 5.0e-4)
        )
        self.hirshfeld_i_mixing.setValue(
            self._float_option("HIRSHFELD_I_MIXING", 0.5)
        )
        partition_model = self._option("PARTITION_MODEL", "oc-hirshfeld")
        if partition_model in {
            "auto",
            "tonto",
            "oc-hirshfeld",
            "crystal23",
            "oc-crystal23",
        }:
            partition_model = "oc-hirshfeld"
        elif partition_model == "observed":
            partition_model = "oc-observed"
        partition_index = self.partition_model.findData(partition_model)
        self.partition_model.setCurrentIndex(max(0, partition_index))
        reconstruction_index = self.observed_reconstruction.findData(
            self._option("OBSERVED_DENSITY_RECONSTRUCTION", "constrained")
        )
        self.observed_reconstruction.setCurrentIndex(
            max(0, reconstruction_index)
        )
        motion_index = self.observed_motion_model.findData(
            self._option("OBSERVED_DENSITY_MOTION_MODEL", "static")
        )
        self.observed_motion_model.setCurrentIndex(max(0, motion_index))
        self.observed_r_free.setValue(
            self._int_option("OBSERVED_DENSITY_R_FREE_PERCENTAGE", 10)
        )
        self.observed_prior.setValue(
            self._float_option("OBSERVED_DENSITY_PRIOR_STRENGTH", 0.0)
        )
        self.observed_smoothness.setValue(
            self._float_option("OBSERVED_DENSITY_SMOOTHNESS", 0.01)
        )
        self.observed_step.setValue(
            self._float_option("OBSERVED_DENSITY_STEP_SIZE", 0.25)
        )
        self.observed_max_iterations.setValue(
            self._int_option("OBSERVED_DENSITY_MAX_ITERATIONS", 12)
        )
        self.observed_shrinkage.setValue(
            self._float_option("OBSERVED_DENSITY_SHRINKAGE", 0.5)
        )
        self.observed_min_tf.setValue(
            self._float_option("OBSERVED_DENSITY_MIN_TF", 0.1)
        )
        zero_phase_index = self.observed_zero_phase_sign.findData(
            self._int_option("OBSERVED_ZERO_PHASE_SIGN", 0)
        )
        self.observed_zero_phase_sign.setCurrentIndex(max(0, zero_phase_index))
        self.output_hirshfeld_atom_cubes.setChecked(
            self._bool_option("OUTPUT_HIRSHFELD_ATOM_CUBES")
        )
        self.hirshfeld_atom_cube_label.setText(
            self._option("HIRSHFELD_ATOM_CUBE_LABEL")
        )
        self._partition_model_changed()
        self.sc_charges.setChecked(self._bool_option("SCCHARGES"))
        self.sc_radius.setText(self._option("SCCRADIUS", "8"))
        self.complete_charge_molecules.setChecked(self._bool_option("DEFRAG"))
        self.use_dipoles.setChecked(self._bool_option("SCDIPOLES"))
        self.nuclear_interaction.setChecked(self._bool_option("ADDNUCINTER"))
        self.explicit_molecules.setChecked(self._bool_option("EXPLICITMOL"))
        self.explicit_radius.setText(self._option("EXPLRADIUS", "3"))
        self.complete_explicit_molecules.setChecked(
            self._bool_option("DEFRAGEXPL")
        )
        if self._bool_option("POSONLY"):
            self.refine_pos_only.setChecked(True)
        elif self._bool_option("ADPSONLY"):
            self.refine_adps_only.setChecked(True)
        else:
            self.refine_pos_adp.setChecked(True)
        self.iam_tonto.setChecked(self._bool_option("IAMTONTO"))
        self.only_iam_tonto.setChecked(self._bool_option("ONLYIAMTONTO"))
        self.refine_nothing.setChecked(self._bool_option("REFNOTHING"))
        self.atom_list.setText(self._option("ATOMLIST"))
        self.refine_uiso.setChecked(self._bool_option("REFUISO"))
        self.atom_uiso_list.setText(self._option("ATOMUISOLIST"))
        h_position_model = self._option("H_POSITION_MODEL", "refine").lower()
        if h_position_model == "free":
            h_position_model = "refine"
        h_position_index = self.h_position_model.findData(h_position_model)
        self.h_position_model.setCurrentIndex(max(0, h_position_index))
        self.refine_h_adps.setChecked(self._bool_option("REFHADP", True))
        self.h_adp.setChecked(self._bool_option("HADP"))
        self.refine_anharmonic.setChecked(self._bool_option("REFANHARM"))
        self.anharmonic_atoms.setText(self._option("ANHARMATOMS"))
        self.third_order.setChecked(self._bool_option("THIRDORD"))
        self.fourth_order.setChecked(self._bool_option("FOURTHORD"))
        self.gc_groups.load(self._option("ANHARMONIC_GROUPS_JSON"))
        self.curved_controls.load(self.saved_options)
        self.factor_file.setText(self._option("FACTOR_FILE"))
        self.save_factors.setChecked(self._option("FACTOR_MODE") == "save")
        self.replay_factors.setChecked(self._option("FACTOR_MODE") == "replay")
        self._factor_mode_changed()
        self.output_anharmonic_pdf_cubes.setChecked(
            self._bool_option("OUTPUT_ANHARMONIC_PDF_CUBES")
        )
        self._anharmonic_pdf_selected_atoms = self._option(
            "ANHARMONIC_PDF_CUBE_ATOMS"
        ).split()
        self._update_anharmonic_pdf_atom_summary()
        self.anharmonic_pdf_auto_size.setChecked(
            self._bool_option("ANHARMONIC_PDF_CUBE_AUTOSIZE", True)
        )
        self.anharmonic_pdf_boundary_cutoff.setValue(
            self._float_option(
                "ANHARMONIC_PDF_CUBE_BOUNDARY_CUTOFF", 0.001
            )
        )
        self.anharmonic_pdf_separation.setValue(
            self._float_option("ANHARMONIC_PDF_CUBE_SEPARATION", 0.1)
        )
        self.anharmonic_pdf_width_x.setValue(
            self._float_option("ANHARMONIC_PDF_CUBE_WIDTH_X", 4.0)
        )
        self.anharmonic_pdf_width_y.setValue(
            self._float_option("ANHARMONIC_PDF_CUBE_WIDTH_Y", 4.0)
        )
        self.anharmonic_pdf_width_z.setValue(
            self._float_option("ANHARMONIC_PDF_CUBE_WIDTH_Z", 4.0)
        )
        self.anharmonic_pdf_include_neighbours.setChecked(
            self._bool_option(
                "ANHARMONIC_PDF_CUBE_INCLUDE_NEIGHBOURS", True
            )
        )
        self.anharmonic_pdf_second_order.setChecked(
            self._bool_option("ANHARMONIC_PDF_CUBE_SECOND_ORDER", True)
        )
        self.anharmonic_pdf_third_order.setChecked(
            self._bool_option("ANHARMONIC_PDF_CUBE_THIRD_ORDER", True)
        )
        self.anharmonic_pdf_fourth_order.setChecked(
            self._bool_option("ANHARMONIC_PDF_CUBE_FOURTH_ORDER", True)
        )
        self.anharmonic_pdf_contour_probability.setValue(
            self._int_option("ANHARMONIC_PDF_CUBE_CONTOUR_PROBABILITY", 50)
        )
        self._anharmonic_pdf_controls_changed()
        self.elongate_xh.setChecked(self._bool_option("XHALONG"))
        self.bh_bond.setText(self._option("BHBOND", "1.190"))
        self.ch_bond.setText(self._option("CHBOND", "1.083"))
        self.nh_bond.setText(self._option("NHBOND", "1.009"))
        self.oh_bond.setText(self._option("OHBOND", "0.983"))
        self.dispersion_correction.setChecked(self._bool_option("DISP"))
        self._dispersion_controls_changed()
        self.extinction_correction.setChecked(self._bool_option("EXTI"))
        extinction_model = self._option("EXTINCTION_MODEL", "zachariasen")
        model_index = self.extinction_model.findData(extinction_model)
        self.extinction_model.setCurrentIndex(max(0, model_index))
        extinction_type = self._option("EXTINCTION_TYPE", "type-1")
        type_index = self.extinction_type.findData(extinction_type)
        self.extinction_type.setCurrentIndex(max(0, type_index))
        distribution = self._option(
            "EXTINCTION_DISTRIBUTION", "gaussian"
        )
        distribution_index = self.extinction_distribution.findData(distribution)
        self.extinction_distribution.setCurrentIndex(
            max(0, distribution_index)
        )
        nature = (
            "anisotropic"
            if self._bool_option("EXTINCTION_ANISOTROPIC")
            else "isotropic"
        )
        nature_index = self.extinction_nature.findData(nature)
        self.extinction_nature.setCurrentIndex(max(0, nature_index))
        self.extinction_mean_path.setValue(
            self._float_option("EXTINCTION_MEAN_PATH_MM", 0.3)
        )
        self._extinction_controls_changed()
        self.lambda_half_correction.setChecked(self._bool_option("LAMBDA_HALF"))
        self.lambda_half_start.setValue(
            self._float_option("LAMBDA_HALF_START", 0.0)
        )
        self._lambda_half_controls_changed()
        self.omit_reflections.setPlainText(
            _format_omit_reflections(self._option("OMIT_REFLECTIONS"))
        )
        self.energy_convergence.setText(self._option("CONVTOLE", "0.00001"))
        self.linear_dependence.setText(self._option("LINEDEP"))
        refinement_target = self._option(
            "TONTO_REFINEMENT_TARGET", "f"
        ).lower()
        target_index = self.tonto_refinement_target.findData(refinement_target)
        self.tonto_refinement_target.setCurrentIndex(max(0, target_index))
        weighting_scheme = self._option(
            "TONTO_WEIGHTING_SCHEME", "sigma"
        ).lower()
        weighting_index = self.tonto_weighting_scheme.findData(
            weighting_scheme
        )
        self.tonto_weighting_scheme.setCurrentIndex(max(0, weighting_index))
        shelxl_defaults = {"A": 0.1, "F": 1.0 / 3.0}
        for letter, parameter in zip(
            "ABCDEF", self.shelxl_weight_parameters
        ):
            parameter.setValue(
                self._float_option(
                    f"SHELXL_WEIGHT_{letter}", shelxl_defaults.get(letter, 0.0)
                )
            )
        self._weighting_controls_changed()
        solver = self._option(
            "TONTO_LEAST_SQUARES_SOLVER", "gauss-newton"
        ).lower().replace("_", "-")
        solver_index = self.tonto_least_squares_solver.findData(solver)
        self.tonto_least_squares_solver.setCurrentIndex(max(0, solver_index))
        self.shelxl_damp.setValue(self._float_option("SHELXL_DAMP", 0.7))
        self.shelxl_limse.setValue(self._float_option("SHELXL_LIMSE", 15.0))
        self.lm_initial_lambda.setValue(
            self._float_option("LM_INITIAL_LAMBDA", 1.0e-3)
        )
        self.lm_lambda_up.setValue(self._float_option("LM_LAMBDA_UP", 10.0))
        self.lm_lambda_down.setValue(
            self._float_option("LM_LAMBDA_DOWN", 0.1)
        )
        self.lm_max_trials.setValue(self._int_option("LM_MAX_TRIALS", 8))
        self._solver_controls_changed()
        self.calculate_flack_parameter.setChecked(
            self._bool_option("CALCULATE_FLACK_PARAMETER")
        )
        self.max_ls_cycles.setValue(self._int_option("MAXLSCYCLE", 30))
        self.max_xtal_cycles.setText(self._option("MAXXTALCYCLE"))
        self.crystal_biposize.setText(self._option("BIPOSIZE"))
        self.crystal_ilasize.setText(self._option("ILASIZE"))
        self.supercon.setChecked(self._bool_option("SUPERCON"))
        self.shrink_a.setValue(self._int_option("SHRINKA", 2))
        self.shrink_b.setValue(self._int_option("SHRINKB", 2))
        self._set_combo_text(
            self.crystal_tolinteg,
            self._option("CRYSTAL_TOLINTEG", "auto"),
        )
        self.crystal_toldee.setValue(self._int_option("CRYSTAL_TOLDEE", 7))
        crystal_density_interface_index = self.crystal_density_interface.findData(
            self._option("LAMAGOET_CRYSTAL_DENSITY_INTERFACE", "gred").lower()
        )
        self.crystal_density_interface.setCurrentIndex(
            max(0, crystal_density_interface_index)
        )
        self.crystal_check_kred.setChecked(self._bool_option("CRYSTAL_CHECK_KRED"))
        self.crystal_ldremo.setText(self._option("CRYSTAL_LDREMO"))
        self.max_phar_cycles.setValue(self._int_option("MAXPHARCYCLE", 10))
        self.nsa2_accuracy.setValue(self._int_option("NSA2ACC", 2))
        self.minimum_correlation.setText(self._option("MINCORCOEF"))
        self.powder_har.setChecked(self._bool_option("POWDER_HAR"))
        self.use_nosphera2.setChecked(self._bool_option("USENOSPHERA2"))
        self.use_becke.setChecked(self._bool_option("USEBECKE"))
        self._set_combo_text(
            self.becke_accuracy, self._option("ACCURACY", "extreme")
        )
        self._set_combo_text(
            self.becke_pruning,
            self._option("BECKEPRUNINGSCHEME", "none"),
        )
        self.har_energy_repeat_tol.setText(
            self._option("HAR_ENERGY_REPEAT_TOL", "1.0E-10")
        )
        self.har_scf_rmsd_tol.setText(
            self._option("HAR_SCF_RMSD_TOL", "1.0E-8")
        )
        self.use_gamess.setChecked(self._bool_option("USEGAMESS"))
        self.n_disulfide.setValue(self._int_option("NSSBOND", 0))
        self.disulfide_atoms.setPlainText(self._option("SSBONDATOMS"))
        self.n_tail.setValue(self._int_option("NTAIL", 0))
        self.atom_tail.setValue(self._int_option("ATAIL", 100))
        self.fragment_tail.setValue(self._int_option("FRTAIL", 200))
        self.manual_residue.setPlainText(self._option("MANUALRESIDUE"))
        self.xcw_only.setChecked(self._bool_option("XCWONLY"))
        self.xray_restrained.setChecked(self._bool_option("XWR"))
        xcw_mode_index = self.xcw_mode.findData(
            self._option("XCW_MODE", "molecular")
        )
        self.xcw_mode.setCurrentIndex(max(0, xcw_mode_index))
        self._set_combo_text(self.method_xcw, self._option("METHODXCW", "rhf"))
        self._set_combo_text(
            self.basis_xcw, self._option("BASISSETTXCW", "STO-3G")
        )
        self.xcw_sc_charges.setChecked(self._bool_option("SCCHARGESXCW"))
        self.xcw_sc_radius.setText(self._option("SCCRADIUSXCW", "8"))
        self.xcw_defragment.setChecked(self._bool_option("DEFRAGXCW"))
        self.lambda_initial.setText(self._option("LAMBDAINITIAL", "0"))
        self.lambda_step.setText(self._option("LAMBDASTEP", "0.1"))
        self.lambda_max.setText(self._option("LAMBDAMAX", "1"))
        periodic_method = self._option(
            "PERIODIC_XCW_REFERENCE_DFT", "BLYP"
        ).upper()
        periodic_method_index = self.periodic_xcw_reference_dft.findData(
            periodic_method
        )
        self.periodic_xcw_reference_dft.setCurrentIndex(
            max(0, periodic_method_index)
        )
        self._set_combo_text(
            self.periodic_xcw_reference_basis,
            self._option("PERIODIC_XCW_REFERENCE_BASIS", "POB-TZVP-REV2"),
        )
        self.periodic_xcw_crystal_basis_file.setText(
            self._option("PERIODIC_XCW_CRYSTAL_BASIS_FILE")
        )
        self.periodic_xcw_tonto_basis_file.setText(
            self._option("PERIODIC_XCW_TONTO_BASIS_FILE")
        )
        self.periodic_xcw_tonto_basis_name.setText(
            self._option("PERIODIC_XCW_TONTO_BASIS_NAME")
        )
        custom_periodic_basis = bool(
            self.periodic_xcw_crystal_basis_file.text().strip()
            or self.periodic_xcw_tonto_basis_file.text().strip()
            or self.periodic_xcw_tonto_basis_name.text().strip()
        )
        self.periodic_xcw_custom_basis.setChecked(custom_periodic_basis)
        self._periodic_xcw_custom_basis_changed(custom_periodic_basis)
        self.periodic_xcw_grid.setText(
            self._option("PERIODIC_XCW_GRID", "24 24 24")
        )
        self.periodic_xcw_density_radius.setValue(
            self._int_option("PERIODIC_XCW_DENSITY_RADIUS", 1)
        )
        self.periodic_xcw_exchange_radius.setValue(
            self._int_option("PERIODIC_XCW_EXCHANGE_RADIUS", 4)
        )
        self.periodic_xcw_convergence.setText(
            self._option("PERIODIC_XCW_CONVERGENCE", "1.0E-6")
        )
        self.periodic_xcw_damping.setValue(
            self._float_option("PERIODIC_XCW_DAMPING", 0.5)
        )
        self.periodic_xcw_max_iterations.setValue(
            self._int_option("PERIODIC_XCW_MAX_ITERATIONS", 20)
        )
        self.periodic_xcw_r_free.setValue(
            self._int_option("PERIODIC_XCW_R_FREE_PERCENTAGE", 10)
        )
        self.periodic_xcw_restart.setChecked(
            self._bool_option("PERIODIC_XCW_RESTART")
        )
        self.periodic_xcw_write_checkpoint.setChecked(
            self._bool_option("PERIODIC_XCW_WRITE_CHECKPOINT", True)
        )
        self._periodic_xcw_reference_method_changed()
        self._xcw_mode_changed()
        self.shelxl_residual_map.setChecked(
            self._bool_option("SHELXL_RESIDUAL_MAP")
        )
        self.plot_tonto.setChecked(self._bool_option("PLOT_TONTO"))
        self.plot_deformation.setChecked(self._bool_option("DEFDEN"))
        self.plot_dft_xc.setChecked(self._bool_option("DFTXCPOT"))
        self.plot_density.setChecked(self._bool_option("DENS"))
        self.plot_laplacian.setChecked(self._bool_option("LAPL"))
        self.plot_negative_laplacian.setChecked(self._bool_option("NEGLAPL"))
        self.plot_promolecule.setChecked(self._bool_option("PROMOL"))
        self.plot_angstrom.setChecked(self._bool_option("PLOT_ANGS"))
        self.use_separation.setChecked(self._bool_option("USESEPARATION"))
        self.separation.setText(self._option("SEPARATION"))
        self.use_all_points.setChecked(self._bool_option("USEALLPOINTS"))
        self.points_x.setValue(self._int_option("PTSX", 10))
        self.points_y.setValue(self._int_option("PTSY", 10))
        self.points_z.setValue(self._int_option("PTSZ", 10))
        self.use_center.setChecked(self._bool_option("USECENTER"))
        self.center_atom.setValue(self._int_option("CENTERATOM", 1))
        self.x_axis.setText(self._option("XAXIS", "1 2"))
        self.y_axis.setText(self._option("YAXIS", "1 3"))
        self.width_x.setText(self._option("WIDTHX", "10"))
        self.width_y.setText(self._option("WIDTHY", "10"))
        self.width_z.setText(self._option("WIDTHZ", "10"))
        self.tonto_bin.setText(self._option("TONTO", "tonto"))
        self.gaussian_bin.setText(self._option("GAUSSIAN_BIN", "g09"))
        self.orca_bin.setText(self._option("ORCA_BIN", "orca"))
        self.occ_bin.setText(self._option("OCC_BIN", "occ"))
        self.crystal_bin.setText(self._option("CRYSTAL_BIN", "runcry23"))
        self.crystal_parallel_bin.setText(self._option("CRYSTAL_PARALLEL_BIN"))
        self.elmodb_bin.setText(self._option("ELMODB_BIN", "elmodb"))
        self.gamess_bin.setText(self._option("GAMESS", "gamess_int"))
        self.jana_bin.setText(self._option("JANAEXE", "jana2006"))
        self.basis_directory.setText(
            self._option("BASISSETDIR", "/usr/local/bin/basis_sets")
        )
        self.xcw_basis_directory.setText(
            self._option("BASISSETDIRXCW", "/usr/local/bin/basis_sets")
        )
        self.elmo_library.setText(
            self._option("ELMOLIB", "/usr/local/bin/LIBRARIES")
        )
        self.tonto_basis_directory.setText(self._option("TONTO_BASIS_DIR"))
        self.cp2k_bin.setText(self._option("CP2K_BIN"))
        self._fill_in_tonto_paths()
        self.cp2k_basis_file.setText(
            self._option("CP2K_BASIS_SET_FILE") or self._guess_cp2k_basis_file()
        )
        self.kpoints.setText(self._option("CP2K_KPOINT_GRID", "2 2 2"))
        density_interface_index = self.cp2k_density_interface.findData(
            self._option("CP2K_DENSITY_INTERFACE", "native").lower()
        )
        self.cp2k_density_interface.setCurrentIndex(max(0, density_interface_index))
        self.cp2k_cutoff.setText(self._option("CP2K_CUTOFF", "1200"))
        self.cp2k_rel_cutoff.setText(self._option("CP2K_REL_CUTOFF", "80"))
        self.cp2k_max_scf.setValue(self._int_option("CP2K_MAX_SCF", 100))
        self.cp2k_eps_scf.setText(self._option("CP2K_EPS_SCF", "1.0E-8"))
        self.cp2k_added_mos.setValue(self._int_option("CP2K_ADDED_MOS", 20))
        self.periodic_wavefunction_export.setChecked(
            self._bool_option("PERIODIC_WAVEFUNCTION_EXPORT")
        )
        self.finite_wavefunction_export.setChecked(
            self._bool_option("FINITE_WAVEFUNCTION_EXPORT")
        )
        self.finite_basis_directory.setText(
            self._option(
                "FINITE_WAVEFUNCTION_BASIS_DIR",
                self.basis_directory.text(),
            )
        )
        self._set_combo_text(
            self.finite_basis_name,
            self._option(
                "FINITE_WAVEFUNCTION_BASIS_NAME",
                self._option("BASISSETG", "pob-TZVP-rev2"),
            ),
        )
        self.finite_center_atom.setValue(
            self._int_option("FINITE_WAVEFUNCTION_CENTER_ATOM", 1)
        )
        self.finite_active_radius.setValue(
            self._float_option("FINITE_WAVEFUNCTION_ACTIVE_RADIUS", 2.0)
        )
        self.finite_buffer_radii.setText(
            self._option("FINITE_WAVEFUNCTION_BUFFER_RADII", "4.0,6.0")
        )
        self.finite_cap_boundaries.setChecked(
            self._option("FINITE_WAVEFUNCTION_CAP_BOUNDARIES", "true").lower()
            in {"true", "yes", "1", "on"}
        )
        self.finite_prepare_only.setChecked(
            self._bool_option("FINITE_WAVEFUNCTION_PREPARE_ONLY")
        )
        self._finite_wavefunction_changed()
        self._program_changed()
        saved_method = self._option("METHOD", "rhf")
        if program in {"Gaussian", "optgaussian"}:
            saved_method = gaussian_method_keyword(saved_method)
        self._set_combo_text(self.method, saved_method)
        basis_name = (
            self._option("BASISSETT", "STO-3G")
            if program == "Tonto"
            else self._option("BASISSETG", "STO-3G")
        )
        if self.external_basis.isChecked():
            if program in {"Gaussian", "optgaussian", "Crystal14"}:
                basis_name = "gen"
            elif program in {"Orca", "optorca"}:
                basis_name = "External"
            elif program == "OCC":
                basis_name = "./basis_gen.json"
            elif program == "Tonto":
                basis_name = "basis_gen"
                self.basis_directory.setText(".")
        self._set_combo_text(self.basis, basis_name)
        self._reload_cp2k_bases()
        self._set_combo_text(
            self.cp2k_basis,
            self._option(
                "CP2K_BASIS_SET",
                self._option("CP2K_BASIS", "aug-SZV-MOLOPT-ae-SR"),
            ),
        )
        self._set_combo_text(
            self.cp2k_functional, self._option("CP2K_XC_FUNCTIONAL", "BLYP")
        )
        # A saved job may intentionally override the wavelength reported by
        # its CIF. Preserve that explicit WAVE value when options are loaded.
        self._load_cif_from_field(adopt_wavelength=False)
        self._header_changed()
        self._initial_adp_changed()
        self._external_basis_changed()
        self._cluster_controls_changed()
        self._refinement_controls_changed()
        self.statusBar().showMessage(f"Loaded {self.option_path}", 5000)

    def _int_option(self, name: str, default: int) -> int:
        try:
            return int(float(self._option(name, str(default))))
        except ValueError:
            return default

    def _float_option(self, name: str, default: float) -> float:
        try:
            return float(self._option(name, str(default)))
        except ValueError:
            return default

    def _bool_option(self, name: str, default: bool = False) -> bool:
        value = self._option(name)
        if not value:
            return default
        return value.strip().lower() in {"true", "yes", "1", "on"}

    def _guess_cp2k_basis_file(self) -> str:
        candidates: list[Path] = []
        data_dir = os.environ.get("CP2K_DATA_DIR")
        if data_dir:
            candidates.append(Path(data_dir) / "BASIS_AUG_MOLOPT")
        if self.cp2k_bin.text().strip():
            executable = Path(self.cp2k_bin.text()).expanduser()
            candidates.extend(
                (
                    executable.parent.parent / "share" / "cp2k" / "data" / "BASIS_AUG_MOLOPT",
                    executable.parent.parent.parent
                    / "share"
                    / "cp2k"
                    / "data"
                    / "BASIS_AUG_MOLOPT",
                )
            )
        candidates.extend(
            (
                Path.home()
                / "cp2k-master"
                / "install"
                / "share"
                / "cp2k"
                / "data"
                / "BASIS_AUG_MOLOPT",
                Path("/usr/local/share/cp2k/data/BASIS_AUG_MOLOPT"),
                Path("/usr/share/cp2k/data/BASIS_AUG_MOLOPT"),
            )
        )
        return next((str(path) for path in candidates if path.is_file()), "")

    def _header_changed(self) -> None:
        enabled = self.write_header.isChecked()
        self.header_on_f.setEnabled(enabled)
        self.header_on_f2.setEnabled(enabled)

    def _update_merg_description(self, *_args) -> None:
        code = int(self.merg_code.currentData())
        self.merg_description.setPlainText(
            f"MERG {code}: {MERG_DESCRIPTIONS[code]}"
        )

    def _initial_adp_changed(self) -> None:
        enabled = self.initial_adp.isChecked()
        self.initial_adp_path.setEnabled(enabled)
        self.initial_adp_button.setEnabled(enabled)

    @staticmethod
    def _basis_definition_filename(program: str) -> str:
        """Return the staged external-basis filename for an SCF backend."""

        try:
            return basis_exchange_output_filename(program)
        except BasisExchangeError:
            # ELMOdb has no BSE exporter.  Retain the legacy name for a manual
            # definition so merely opening an older options file stays safe.
            return "basis_gen.txt"

    def _gaussian_relativistic_changed(self, *_args) -> None:
        manual_confirmation = (
            (self.program.currentData() or "Gaussian")
            in {"Gaussian", "optgaussian"}
            and self.relativistic.isChecked()
            and self.external_basis.isChecked()
        )
        self.dkh_basis_confirmed.setVisible(manual_confirmation)

    def _external_basis_changed(self) -> None:
        enabled = self.external_basis.isChecked()
        self.basis_definition_path.setEnabled(enabled)
        self.edit_basis_button.setEnabled(enabled)
        if not enabled:
            self.dkh_basis_confirmed.setChecked(False)
        crystal_reference = (
            enabled
            and self.program.currentData() == "Crystal14"
            and self.crystal_density_interface.currentData() == "xml"
        )
        self.crystal_tonto_basis_label.setVisible(crystal_reference)
        self.crystal_tonto_basis.setVisible(crystal_reference)
        self._gaussian_relativistic_changed()

    def _cluster_controls_changed(self) -> None:
        charge_enabled = self.sc_charges.isChecked()
        self.sc_radius.setEnabled(charge_enabled)
        self.complete_charge_molecules.setEnabled(charge_enabled)
        self.use_dipoles.setEnabled(charge_enabled)
        self.nuclear_interaction.setEnabled(
            charge_enabled
            and self.program.currentData() in {"Orca", "optorca"}
        )
        explicit_enabled = self.explicit_molecules.isChecked()
        self.explicit_radius.setEnabled(explicit_enabled)
        self.complete_explicit_molecules.setEnabled(explicit_enabled)

    def _choose_factors(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose Tonto atomic factors",
            str(self.option_path.parent), "Atomic factors (*.tsf *.tsf.gz)", options=_dialog_options())
        if path:
            self.factor_file.setText(path)

    def _factor_mode_changed(self):
        replay = self.replay_factors.isChecked()
        self.save_factors.setEnabled(not replay)
        self.factor_file.setVisible(replay)
        self.factor_browse.setVisible(replay)
        self.factor_note.setVisible(replay or self.save_factors.isChecked())
        self.factor_note.setText(
            "Uses the saved reference geometry and U, not the open CIF. Choose matching "
            "reflections and change the refinement controls. One structural fit, "
            "with no electronic calculation. Results go to a new folder." if replay else
            "Normal HAR, plus a verified .tsf.gz backup per partition after each successful cycle. Use one Tonto process.")
        self.curved_controls.saved_partition = replay
        self.curved_controls._changed()

    def _refinement_controls_changed(self) -> None:
        self.curved_controls.set_job_context(self.program.currentData(),
            self.iam_tonto.isChecked() and self.only_iam_tonto.isChecked())
        dynamic_observed = self._dynamic_observed_density_selected()
        self.only_iam_tonto.setEnabled(self.iam_tonto.isChecked())
        self.atom_list.setEnabled(self.refine_nothing.isChecked())
        self.refine_uiso.setEnabled(not dynamic_observed)
        self.atom_uiso_list.setEnabled(
            self.refine_uiso.isChecked() and not dynamic_observed
        )
        self.refine_h_adps.setEnabled(not dynamic_observed)
        self.h_position_model.setEnabled(not dynamic_observed)
        self.h_adp.setEnabled(not dynamic_observed)
        self.refine_anharmonic.setEnabled(not dynamic_observed)
        anharmonic = (
            self.refine_anharmonic.isChecked() and not dynamic_observed
        )
        self.anharmonic_atoms.setEnabled(anharmonic)
        self.third_order.setEnabled(anharmonic)
        self.fourth_order.setEnabled(anharmonic)
        self.gc_groups.setEnabled(anharmonic)
        self.anharmonic_h_warning.setVisible(
            anharmonic
            and (self.iam_tonto.isChecked() or self.only_iam_tonto.isChecked())
            and self.refine_h_adps.isChecked()
            and not self.h_adp.isChecked()
        )
        if anharmonic:
            self._apply_anharmonic_solver_safeguard()
        elongate = self.elongate_xh.isChecked()
        for widget in (self.bh_bond, self.ch_bond, self.nh_bond, self.oh_bond):
            widget.setEnabled(elongate)

    def _anharmonic_pdf_controls_changed(self, *_args) -> None:
        enabled = self.output_anharmonic_pdf_cubes.isChecked()
        self.anharmonic_pdf_cube_atoms.setEnabled(enabled)
        self.select_anharmonic_pdf_atoms.setEnabled(enabled)
        self.anharmonic_pdf_options.setEnabled(enabled)
        auto_size = enabled and self.anharmonic_pdf_auto_size.isChecked()
        self.anharmonic_pdf_boundary_cutoff.setEnabled(auto_size)
        for widget in (
            self.anharmonic_pdf_width_x,
            self.anharmonic_pdf_width_y,
            self.anharmonic_pdf_width_z,
        ):
            widget.setEnabled(enabled and not auto_size)

    def _update_anharmonic_pdf_atom_summary(self) -> None:
        if self._anharmonic_pdf_selected_atoms:
            summary = " ".join(self._anharmonic_pdf_selected_atoms)
        else:
            summary = "automatic: all atoms with selected-order coefficients"
        self.anharmonic_pdf_cube_atoms.setText(summary)

    def _choose_anharmonic_pdf_atoms(self) -> None:
        if self.structure is None:
            QMessageBox.information(
                self,
                "Select anharmonic PDF atoms",
                "Open the input CIF first so lamaGOET can list its "
                "asymmetric-unit atoms.",
            )
            return

        atoms = self.structure.asymmetric_unit()
        dialog = QDialog(self)
        dialog.setWindowTitle("Select atoms for anharmonic PDF cubes")
        layout = QVBoxLayout(dialog)
        automatic = QCheckBox(
            "All atoms carrying coefficients for the selected orders (automatic)"
        )
        automatic.setChecked(not self._anharmonic_pdf_selected_atoms)
        layout.addWidget(automatic)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        contents = QWidget()
        atom_layout = QVBoxLayout(contents)
        selected = {label.casefold() for label in self._anharmonic_pdf_selected_atoms}
        refinement_atoms = {
            label.casefold() for label in self.anharmonic_atoms.text().split()
        }
        atom_checks: list[tuple[str, QCheckBox]] = []
        for atom in atoms:
            checkbox = QCheckBox(f"{atom.label} ({atom.element})")
            checkbox.setChecked(
                atom.label.casefold() in selected
                or (
                    not selected
                    and atom.label.casefold() in refinement_atoms
                )
            )
            atom_checks.append((atom.label, checkbox))
            atom_layout.addWidget(checkbox)
        atom_layout.addStretch(1)
        scroll.setWidget(contents)
        layout.addWidget(scroll)

        def update_enabled(checked: bool) -> None:
            for _label, checkbox in atom_checks:
                checkbox.setEnabled(not checked)

        automatic.toggled.connect(update_enabled)
        update_enabled(automatic.isChecked())

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )

        def accept_selection() -> None:
            if automatic.isChecked():
                self._anharmonic_pdf_selected_atoms = []
            else:
                chosen = [
                    label for label, checkbox in atom_checks if checkbox.isChecked()
                ]
                if not chosen:
                    QMessageBox.warning(
                        dialog,
                        "No atom selected",
                        "Select at least one atom, or enable automatic mode.",
                    )
                    return
                self._anharmonic_pdf_selected_atoms = chosen
            self._update_anharmonic_pdf_atom_summary()
            dialog.accept()

        buttons.accepted.connect(accept_selection)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(460, min(650, 170 + 28 * len(atom_checks)))
        dialog.exec()

    def _apply_anharmonic_solver_safeguard(self) -> None:
        """Promote only the unsafe default solver for anharmonic fits."""
        solver = self.tonto_least_squares_solver.currentData()
        if solver not in {"gauss-newton", "levenberg-marquardt"}:
            return
        if solver == "gauss-newton":
            lm_index = self.tonto_least_squares_solver.findData(
                "levenberg-marquardt"
            )
            self.tonto_least_squares_solver.setCurrentIndex(lm_index)
        self.lm_max_trials.setValue(max(20, self.lm_max_trials.value()))
        self.max_ls_cycles.setValue(max(200, self.max_ls_cycles.value()))

    def _lambda_half_controls_changed(self, *_args) -> None:
        enabled = self.lambda_half_correction.isChecked()
        self.curved_controls.lambda_half_info.setVisible(
            enabled and self.curved_controls.model.currentData() != "off"
        )
        self.lambda_half_start_label.setVisible(enabled)
        self.lambda_half_start.setVisible(enabled)

    def _resolved_lambda_half_dispersion_values(
        self,
    ) -> list[DispersionCoefficient]:
        """f′/f″ at λ/2 from the selected source.

        Manual overrides are values at λ and are not carried over.
        """
        elements = self._dispersion_elements()
        if not elements:
            raise DispersionError(
                "Open the job CIF before enabling anomalous dispersion so "
                "lamaGOET can determine all element types."
            )
        return resolve_dispersion(
            elements,
            0.5 * self._dispersion_wavelength(),
            self.dispersion_source.currentData() or "fprime",
            None,
        )

    def _extinction_controls_changed(self, *_args) -> None:
        enabled = self.extinction_correction.isChecked()
        self.extinction_options.setVisible(enabled)
        model = self.extinction_model.currentData() or "zachariasen"
        becker_coppens = model == "becker-coppens"
        for widget in (
            self.extinction_type_label,
            self.extinction_type,
            self.extinction_distribution_label,
            self.extinction_distribution,
            self.extinction_nature_label,
            self.extinction_nature,
        ):
            widget.setVisible(becker_coppens)
        self.extinction_mean_path_label.setVisible(becker_coppens)
        self.extinction_mean_path.setVisible(becker_coppens)
        self.extinction_geometry_scan.setVisible(becker_coppens)
        if not becker_coppens:
            explanation = (
                "Zachariasen's single-parameter correction, also called the "
                "Larson method and used by SHELXL. Choose this for compatibility "
                "with conventional SHELXL refinements."
            )
        else:
            type_text = {
                "type-1": (
                    "Type 1 models secondary extinction dominated by mosaic "
                    "spread."
                ),
                "type-2": (
                    "Type 2 models secondary extinction dominated by finite "
                    "particle size. This pure Type 2 limit follows XD/Xtal "
                    "without an additional primary-extinction multiplier."
                ),
                "mixed": (
                    "Mixed refines separate Type 1 and Type 2 contributions "
                    "and includes primary extinction."
                ),
            }.get(self.extinction_type.currentData(), "")
            explanation = (
                f"{type_text} Gaussian or Lorentzian selects the mosaic "
                "distribution (it has no effect in the Type 2 limit). "
                "An isotropic model can use a standard HKL with an assumed "
                "fixed mean path. XD uses 0.5 mm when tbar is absent; "
                "Tonto currently defaults to 0.3 mm. Enter 0.5 to match "
                "XD's path assumption. The assumed path affects the physical "
                "interpretation of the refined coefficient."
            )
            if self.extinction_nature.currentData() == "anisotropic":
                explanation += (
                    " Tonto's anisotropic option uses the reciprocal-vector "
                    "direction, not XD's beam-direction tensors. XD's full "
                    "anisotropic treatment requires tbar and six direction "
                    "cosines per observation, which a standard HKL lacks. "
                    "These anisotropic implementations are not equivalent."
                )
        self.extinction_explanation.setText(explanation)

    def _inspect_extinction_geometry(self) -> None:
        value = self.cif_path.text().strip()
        if not value:
            QMessageBox.information(self, "CIF geometry", "Select an input CIF first.")
            return
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.option_path.parent / path
        try:
            reports = scan_cif_geometry(path)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Could not inspect CIF geometry", str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Input CIF geometry — read-only inventory")
        layout = QVBoxLayout(dialog)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText(
            str(path) + "\n\n" + "\n\n".join(report.summary() for report in reports)
            + "\n\nUB and a run list alone do not associate each intensity with "
            "its measured orientation. Full beam-direction extinction also needs "
            "the instrument axis conventions and observation-to-run/frame mapping "
            "(or equivalent direction cosines), plus absorption-weighted paths. "
            "Faces and mu can support path calculation after that geometry is known. "
            "This inventory has not matched the CIF records to the selected HKL. "
            "No geometry is passed to Tonto and no refinement options are changed."
        )
        layout.addWidget(text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(720, 470)
        dialog.exec()

    def _weighting_controls_changed(self, *_args) -> None:
        shelxl = self.tonto_weighting_scheme.currentData() == "shelxl"
        if shelxl:
            self.tonto_refinement_target.setCurrentIndex(
                self.tonto_refinement_target.findData("f2")
            )
        self.tonto_refinement_target.setEnabled(not shelxl)
        self.tonto_weighting_parameters.setVisible(shelxl)
        target = self.tonto_refinement_target.currentData()
        if shelxl:
            self.fcut_label.setText("I/sigma(I) reporting threshold (fixed at 2)")
            self.fcut.setEnabled(False)
        else:
            self.fcut_label.setText(
                "I/sigma(I) cutoff" if target == "f2" else "F/sigma(F) cutoff"
            )
            self.fcut.setEnabled(True)
        if shelxl:
            explanation = (
                "For the usual SHELXL instruction 'WGHT a b', enter A=a and "
                "B=b; leave C, D, and E at zero and F at 1/3. Only use six "
                "independent coefficients when the refinement explicitly "
                "supplies the extended form. SHELXL WGHT is defined for "
                "F-squared, so that target has been selected and locked while "
                "this weighting law is active."
            )
        else:
            explanation = (
                "Tonto's established inverse-sigma weighting remains active "
                "for the selected F or F-squared target. The stored SHELXL "
                "A-F values are ignored."
            )
        self.tonto_weighting_explanation.setText(explanation)

    def _solver_controls_changed(self, *_args) -> None:
        if (
            self.refine_anharmonic.isChecked()
            and self.tonto_least_squares_solver.currentData() == "gauss-newton"
        ):
            self._apply_anharmonic_solver_safeguard()
        solver = self.tonto_least_squares_solver.currentData()
        shelxl_damped = solver == "shelxl-damped"
        levenberg_marquardt = solver == "levenberg-marquardt"
        self.tonto_shelxl_damping_parameters.setVisible(shelxl_damped)
        self.tonto_lm_parameters.setVisible(levenberg_marquardt)
        if shelxl_damped:
            explanation = (
                "Uses the same nonlinear weighted least-squares objective as "
                "Gauss-Newton, but applies a fixed SHELXL-style diagonal "
                "multiplier and a LIMSE shift/esd cap. Damped curvature can "
                "underestimate ESDs; use a final Gauss-Newton cycle for "
                "reported uncertainties when the model is stable."
            )
        elif levenberg_marquardt:
            explanation = (
                "Adaptive Levenberg-Marquardt solves the same nonlinear "
                "weighted least-squares objective, rejecting materially "
                "worsening trial "
                "steps and adapting lambda. It is safer for difficult or "
                "oscillating fits; use a final Gauss-Newton cycle for "
                "reported uncertainties when practical."
            )
        elif solver == "gauss-newton-direct":
            explanation = (
                "Explicit undamped Gauss-Newton, including Gram-Charlier "
                "anharmonicity. Requires an updated Tonto executable. "
                "This bypasses automatic LM selection, not step-rejection or "
                "convergence checks. Difficult fits may fail; inspect the "
                "reported convergence before using parameters or uncertainties."
            )
        else:
            explanation = (
                "Tonto already performs nonlinear least squares: each "
                "Gauss-Newton iteration linearizes the model and solves the "
                "full dense normal matrix. This default preserves established "
                "lamaGOET/Tonto results and covariance estimates."
            )
        self.tonto_solver_explanation.setText(explanation)

    def _grow_mode_changed(self) -> None:
        mode = self.grow_mode.currentData()
        uses_distance = mode in {"radius", "short_contacts"}
        self.radius_label.setVisible(uses_distance)
        self.radius.setVisible(uses_distance)
        uses_vdw = mode == "vdw"
        self.vdw_tolerance_label.setVisible(uses_vdw)
        self.vdw_tolerance.setVisible(uses_vdw)

    def _xcw_mode_changed(self, *_args) -> None:
        periodic = self.xcw_mode.currentData() == "periodic"
        self.molecular_xcw_options.setVisible(not periodic)
        self.periodic_xcw_options.setVisible(periodic)
        if periodic:
            self.xcw_mode_explanation.setText(
                "Experimental periodic XCW is a fixed-geometry Tonto orbital "
                "refinement initialized from validated native Crystal23 full-"
                "zone orbitals. "
                "Use XCW-only for the supplied geometry, or XWR after a "
                "Crystal23/CP2K HAR. It is distinct from the legacy finite-"
                "cluster constrained-SCF implementation."
            )
        else:
            self.xcw_mode_explanation.setText(
                "Molecular XCW uses Tonto's established finite-cluster "
                "xray_* constrained-SCF implementation."
            )

    def _periodic_xcw_custom_basis_changed(self, enabled: bool) -> None:
        self.periodic_xcw_crystal_basis_row.setEnabled(enabled)
        self.periodic_xcw_tonto_basis_row.setEnabled(enabled)
        self.periodic_xcw_tonto_basis_name.setEnabled(enabled)
        self.periodic_xcw_reference_basis.setEnabled(not enabled)

    def _periodic_xcw_reference_method_changed(self, *_args) -> None:
        method = self.periodic_xcw_reference_dft.currentData()
        self.periodic_xcw_exchange_radius.setEnabled(method in {"HF", "PBE0"})

    @staticmethod
    def _set_combo_text(combo: QComboBox, text: str) -> None:
        index = combo.findText(text, Qt.MatchFlag.MatchFixedString)
        if index >= 0:
            combo.setCurrentIndex(index)
        else:
            combo.setEditText(text)

    def _crystal_spin_controls_changed(self, *_args) -> None:
        visible = self.program.currentData() == "Crystal14" and self.multiplicity.value() > 1
        self.crystal_spinlock_label.setVisible(visible)
        self.crystal_spinlock_cycles.setVisible(visible)

    def _program_changed(self, *_args) -> None:
        program = self.program.currentData() or "Gaussian"
        self._crystal_spin_controls_changed()
        old_method = self.method.currentText()
        if program in {"Gaussian", "optgaussian"}:
            old_method = gaussian_method_keyword(old_method)
        old_basis = self.basis.currentText()
        self.method.clear()
        self.method.addItems(METHODS.get(program, ()))
        self.basis.clear()
        if program in {"Gaussian", "optgaussian"}:
            self.basis.addItems(GAUSSIAN_BASIS)
        elif program in {"Orca", "optorca"}:
            self.basis.addItems(ORCA_BASIS)
        else:
            self.basis.addItems(BASIS.get(program, ()))
        if old_method:
            self._set_combo_text(self.method, old_method)
        if old_basis:
            self._set_combo_text(self.basis, old_basis)
        legacy_method = program != "CP2K"
        self.method.setVisible(legacy_method)
        self.method_label.setVisible(legacy_method)
        self.basis.setVisible(program != "CP2K")
        self.basis_label.setVisible(program != "CP2K")
        self.periodic_basis_warning.setVisible(
            program in {"Crystal14", "CP2K"}
        )
        self.bse_button.setVisible(program != "elmodb")
        self.basis_definition_path.setPlaceholderText(
            f"{self._basis_definition_filename(program)} in the calculation directory"
        )
        gaussian = program in {"Gaussian", "optgaussian"}
        self.extra_keywords.setVisible(gaussian)
        self.extra_keywords_label.setVisible(gaussian)
        self.gaussian_features.setVisible(gaussian)
        self.cluster_group.setVisible(
            program not in {"elmodb", "Crystal14", "CP2K"}
        )
        self.crystal_group.setVisible(program == "Crystal14")
        self.qc_archive_note.setVisible(program == "Crystal14")
        self.stockholder_group.setVisible(
            program not in {"optgaussian", "optorca"}
        )
        has_reflections = program not in {"optgaussian", "optorca"}
        self.hkl_label.setVisible(has_reflections)
        self.hkl_row.setVisible(has_reflections)
        self.header_group.setVisible(has_reflections)
        self.absolute_structure_group.setVisible(has_reflections)
        self.initial_adp_group.setVisible(program == "elmodb")
        self.nuclear_interaction.setVisible(program in {"Orca", "optorca"})
        self.cp2k_group.setVisible(program == "CP2K")
        self.periodic_wavefunction_group.setVisible(
            program in {"Crystal14", "CP2K"}
        )
        periodic_hi_index = self.stockholder_model.findData("periodic-hi")
        if periodic_hi_index >= 0:
            self.stockholder_model.view().setRowHidden(
                periodic_hi_index, program not in {"Crystal14", "CP2K"}
            )
            if (
                program not in {"Crystal14", "CP2K"}
                and self.stockholder_model.currentData() == "periodic-hi"
            ):
                self.stockholder_model.setCurrentIndex(
                    max(0, self.stockholder_model.findData("cluster"))
                )
        self._partition_model_changed()
        self._cluster_controls_changed()
        self._external_basis_changed()
        self._gaussian_relativistic_changed()
        # Some Linux Qt themes leave this popup visible while the dependent
        # controls are being rebuilt. Explicitly close it after selection.
        QTimer.singleShot(0, self.program.hidePopup)
        QTimer.singleShot(0, self._fit_settings_panel_width)

    def _finite_wavefunction_changed(self, *_args) -> None:
        enabled = self.finite_wavefunction_export.isChecked()
        self.finite_wavefunction_options.setEnabled(enabled)
        if enabled:
            # A finite surrogate never replaces the exact periodic record.
            self.periodic_wavefunction_export.setChecked(True)

    def _dynamic_observed_density_selected(self) -> bool:
        return (
            (self.program.currentData() or "Gaussian") == "Tonto"
            and self.partition_model.currentData() == "oc-observed"
            and self.observed_reconstruction.currentData() == "constrained"
            and self.observed_motion_model.currentData() == "dynamic"
        )

    def _partition_model_changed(self, *_args) -> None:
        program = self.program.currentData() or "Gaussian"
        tonto = program == "Tonto"
        periodic = program in {"Crystal14", "CP2K"}
        observed = tonto and self.partition_model.currentData() == "oc-observed"
        constrained = (
            observed
            and self.observed_reconstruction.currentData() == "constrained"
        )
        dynamic_observed = self._dynamic_observed_density_selected()
        uses_stockholder_choice = periodic or observed
        periodic_hi = (
            periodic and self.stockholder_model.currentData() == "periodic-hi"
        )
        self.stockholder_group.setTitle(
            "Observed-density partition"
            if observed
            else ("Tonto density partition" if tonto else "Periodic density partition")
        )
        self.partition_model_label.setVisible(tonto)
        self.partition_model.setVisible(tonto)
        self.stockholder_model_label.setVisible(uses_stockholder_choice)
        self.stockholder_model.setVisible(uses_stockholder_choice)
        self.hirshfeld_i_group.setVisible(periodic_hi)
        self.hirshfeld_i_group.setEnabled(periodic_hi)
        self.observed_reconstruction_label.setVisible(observed)
        self.observed_reconstruction.setVisible(observed)
        self.observed_motion_model_label.setVisible(constrained)
        self.observed_motion_model.setVisible(constrained)
        self.observed_dynamic_warning.setVisible(dynamic_observed)
        self.convergence_label.setText(
            "Outer RMS |ΔFcalc|/σ tolerance"
            if dynamic_observed
            else "Maximum shift/s.u."
        )
        self.max_ls_cycles_label.setText(
            "Maximum dynamic-density outer cycles"
            if dynamic_observed
            else "Maximum least-squares cycles"
        )
        for widget in (
            self.observed_shrinkage_label,
            self.observed_shrinkage,
            self.observed_min_tf_label,
            self.observed_min_tf,
        ):
            widget.setVisible(observed and not constrained)
        for widget in (
            self.observed_r_free_label,
            self.observed_r_free,
            self.observed_prior_label,
            self.observed_prior,
            self.observed_smoothness_label,
            self.observed_smoothness,
            self.observed_step_label,
            self.observed_step,
            self.observed_max_iterations_label,
            self.observed_max_iterations,
        ):
            widget.setVisible(constrained)
        self.observed_zero_phase_sign_label.setVisible(observed)
        self.observed_zero_phase_sign.setVisible(observed)
        self.hirshfeld_atom_cube_label.setEnabled(
            self.output_hirshfeld_atom_cubes.isChecked()
        )
        for button in (
            self.refine_pos_adp,
            self.refine_pos_only,
            self.refine_adps_only,
        ):
            button.setEnabled(not dynamic_observed)
        self.refine_dynamic_shapes.setVisible(dynamic_observed)
        if dynamic_observed:
            self.refine_dynamic_shapes.setChecked(True)
            self.refine_uiso.setChecked(False)
            self.h_position_model.setCurrentIndex(
                self.h_position_model.findData("fixed")
            )
            self.refine_h_adps.setChecked(False)
            self.h_adp.setChecked(False)
            self.refine_anharmonic.setChecked(False)
            self.third_order.setChecked(False)
            self.fourth_order.setChecked(False)
        elif self.refine_dynamic_shapes.isChecked():
            self.refine_pos_adp.setChecked(True)
        self._refinement_controls_changed()

    def _program_activated(self, *_args) -> None:
        self.program.hidePopup()

    def _dispersion_elements(self) -> list[str]:
        if self.replay_factors.isChecked():
            from .saved_factors import reference_sites
            source = self.option_path.parent / Path(self.factor_file.text().strip()).expanduser()
            try:
                return sorted({element for _, element in reference_sites(source)}, key=str.casefold)
            except (OSError, ValueError) as exc:
                raise DispersionError(f"Select a readable saved factor table: {exc}") from exc
        if self.structure is None:
            return []
        return sorted(
            {atom.element for atom in self.structure.asymmetric_unit()},
            key=str.casefold,
        )

    def _dispersion_wavelength(self) -> float:
        try:
            wavelength = float(self.wave.text().strip())
        except ValueError as exc:
            raise DispersionError(
                "The wavelength must be a positive number before dispersion "
                "coefficients can be calculated."
            ) from exc
        if not math.isfinite(wavelength) or wavelength <= 0.0:
            raise DispersionError(
                "The wavelength must be a positive finite number before "
                "dispersion coefficients can be calculated."
            )
        return wavelength

    def _resolved_dispersion_values(self) -> list[DispersionCoefficient]:
        elements = self._dispersion_elements()
        if not elements:
            raise DispersionError(
                "Open the job CIF before enabling anomalous dispersion so "
                "lamaGOET can determine all element types."
            )
        return resolve_dispersion(
            elements,
            self._dispersion_wavelength(),
            self.dispersion_source.currentData() or "fprime",
            self._dispersion_manual_overrides,
        )

    def _dispersion_source_changed(self, *_args) -> None:
        self._update_dispersion_summary()

    def _dispersion_controls_changed(self, *_args) -> None:
        enabled = self.dispersion_correction.isChecked()
        self.dispersion_source.setEnabled(enabled)
        self.dispersion_override_button.setEnabled(enabled)
        self.dispersion_summary.setEnabled(enabled)
        self._update_dispersion_summary()

    def _update_dispersion_summary(self, *_args) -> None:
        if not self.dispersion_correction.isChecked():
            self.dispersion_summary.setText(
                "Dispersion correction is disabled; Tonto will use f′ = f″ = 0."
            )
            return
        if self.structure is None and not self.replay_factors.isChecked():
            self.dispersion_summary.setText(
                "Open the job CIF to resolve one f′/f″ pair per element."
            )
            return
        try:
            values = self._resolved_dispersion_values()
        except DispersionError as exc:
            self.dispersion_summary.setText(f"Not resolved: {exc}")
            return
        source = (self.dispersion_source.currentData() or "fprime").upper()
        entries = [
            f"{value.element}: f′={value.fp:.6g}, f″={value.fpp:.6g}"
            + (" (manual)" if value.manual else "")
            for value in values
        ]
        self.dispersion_summary.setText(
            f"{source} at λ={self._dispersion_wavelength():.7g} Å — "
            + "; ".join(entries)
        )

    def edit_dispersion_coefficients(self) -> None:
        if self.structure is None and not self.replay_factors.isChecked():
            QMessageBox.information(
                self,
                "Open a CIF first",
                "The CIF is needed to create one dispersion row per element.",
            )
            return
        try:
            self._dispersion_elements()
            wavelength = self._dispersion_wavelength()
        except DispersionError as exc:
            QMessageBox.critical(self, "Dispersion coefficients", str(exc))
            return
        source = self.dispersion_source.currentData() or "fprime"
        dialog = QDialog(self)
        dialog.setWindowTitle("Anomalous-dispersion coefficients")
        dialog.resize(760, 320)
        layout = QVBoxLayout(dialog)
        explanation = QLabel(
            "Each unchecked row follows the selected source at the current "
            "wavelength. Tick Manual only for elements whose f′ and f″ you "
            "want to replace. The resolved table is saved in job_options.txt "
            "so local and cluster runs use exactly the same numbers."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        page = QWidget()
        grid = QGridLayout(page)
        for column, heading in enumerate(
            ("Element", "Calculated source value", "Manual", "f′", "f″")
        ):
            label = QLabel(f"<b>{heading}</b>")
            grid.addWidget(label, 0, column)
        controls: dict[str, tuple[QCheckBox, QDoubleSpinBox, QDoubleSpinBox]] = {}
        errors: list[str] = []
        for row, element in enumerate(self._dispersion_elements(), start=1):
            baseline: DispersionCoefficient | None = None
            try:
                baseline = calculate_dispersion(element, wavelength, source)
                baseline_text = f"f′={baseline.fp:.8g}, f″={baseline.fpp:.8g}"
            except DispersionError as exc:
                baseline_text = "unavailable"
                errors.append(f"{element}: {exc}")
            manual = QCheckBox()
            manual.setChecked(element in self._dispersion_manual_overrides)
            fp = QDoubleSpinBox()
            fpp = QDoubleSpinBox()
            for editor in (fp, fpp):
                editor.setDecimals(10)
                editor.setRange(-999.0, 999.0)
                editor.setSingleStep(0.001)
            if element in self._dispersion_manual_overrides:
                fp_value, fpp_value = self._dispersion_manual_overrides[element]
            elif baseline is not None:
                fp_value, fpp_value = baseline.fp, baseline.fpp
            else:
                fp_value, fpp_value = 0.0, 0.0
                manual.setChecked(True)
            fp.setValue(fp_value)
            fpp.setValue(fpp_value)
            fp.setEnabled(manual.isChecked())
            fpp.setEnabled(manual.isChecked())
            manual.toggled.connect(fp.setEnabled)
            manual.toggled.connect(fpp.setEnabled)
            grid.addWidget(QLabel(element), row, 0)
            grid.addWidget(QLabel(baseline_text), row, 1)
            grid.addWidget(manual, row, 2, Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(fp, row, 3)
            grid.addWidget(fpp, row, 4)
            controls[element] = (manual, fp, fpp)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        layout.addWidget(scroll, 1)
        if errors:
            warning = QLabel(
                "A source value was unavailable for the following row(s); "
                "enter a manual value: " + " | ".join(errors)
            )
            warning.setWordWrap(True)
            warning.setStyleSheet("color: #8a4b00;")
            layout.addWidget(warning)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._dispersion_manual_overrides = {
            element: (fp.value(), fpp.value())
            for element, (manual, fp, fpp) in controls.items()
            if manual.isChecked()
        }
        self._update_dispersion_summary()

    def _reload_cp2k_bases(self) -> None:
        current = self.cp2k_basis.currentText() or "aug-SZV-MOLOPT-ae-SR"
        choices = cp2k_basis_names(self.cp2k_basis_file.text())
        if current and current not in choices:
            choices.insert(0, current)
        if not choices:
            choices = ["aug-SZV-MOLOPT-ae-SR"]
        self.cp2k_basis.clear()
        self.cp2k_basis.addItems(choices)
        self._set_combo_text(self.cp2k_basis, current)

    def _angular_input_structure(self):
        """Read the job input, not a possibly different live result-viewer CIF."""
        value=self.cif_path.text().strip()
        if not value:
            raise ValueError("Select an input CIF first.")
        path=Path(value).expanduser()
        if not path.is_absolute():
            path=self.option_path.parent/path
        return CrystalStructure.from_cif(path)

    def _load_cif_from_field(self, *, adopt_wavelength: bool = True) -> None:
        value = self.cif_path.text().strip()
        if not value:
            self._clear_structure_view()
            return
        if not re_is_cif_path(Path(value)):
            return
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = self.option_path.parent / path
        try:
            self._load_structure(path, adopt_wavelength=adopt_wavelength)
        except (CifError, OSError, ValueError) as exc:
            self._clear_structure_view()
            QMessageBox.critical(self, "Could not load CIF", str(exc))

    def _clear_structure_view(self) -> None:
        """Remove a preceding job's structure when no valid CIF is loaded."""

        self.structure = None
        self._last_structure_with_adps = None
        self.visible_atoms = []
        self.current_grow_description = self.UNGROWN_DESCRIPTION
        self._displayed_cif = None
        self._initial_cif = None
        self._latest_cif_stamp = None
        self._cif_watch_baseline = {}
        self._live_cif_update_count = 0
        self.viewer.cell = None
        self.viewer.atoms = []
        self.viewer.bonds = []
        self.viewer.clear_selection()
        self.structure_status.setText("Structure: no CIF loaded")
        self._update_dispersion_summary()

    def _load_structure(
        self,
        path: Path,
        *,
        automatic: bool = False,
        adopt_wavelength: bool = True,
    ) -> None:
        structure = CrystalStructure.from_cif(path)
        retained_adps = 0
        incoming_has_adps = structure.has_displacement_parameters()
        if (
            automatic
            and not incoming_has_adps
            and self._last_structure_with_adps is not None
        ):
            structure, retained_adps = structure.with_displacement_parameters_from(
                self._last_structure_with_adps
            )
        if automatic:
            if incoming_has_adps:
                self._last_structure_with_adps = structure
        else:
            # A manually opened CIF starts a new viewing session.  Never let
            # tensors from the preceding job leak into it.
            self._last_structure_with_adps = (
                structure if incoming_has_adps else None
            )
        atoms = structure.asymmetric_unit()
        self.structure = structure
        if not automatic and adopt_wavelength and structure.wavelength is not None:
            self.wave.setText(f"{structure.wavelength:.8g}")
        self.visible_atoms = atoms
        self.current_grow_description = self.UNGROWN_DESCRIPTION
        self._displayed_cif = path.resolve()
        if automatic:
            self._cif_watch_baseline[path.resolve()] = self._cif_file_stamp(path)
        else:
            self._initial_cif = path.resolve()
            self._live_cif_update_count = 0
            self._reset_cif_watch_baseline()
        # During a running refinement preserve the user's orientation, zoom,
        # and pan.  Small coordinate changes were previously easy to miss
        # because every automatic reload reset the camera to the same view.
        self.viewer.set_structure(structure.cell, atoms, refit=not automatic)
        prefix = "Automatically refreshed" if automatic else "Loaded"
        if automatic:
            self._live_cif_update_count += 1
            cycle = self._cif_cycle_number(path)
            cycle_text = f" — Tonto cycle {cycle}" if cycle is not None else ""
            self.structure_status.setText(
                f"Live structure update {self._live_cif_update_count}{cycle_text}: "
                f"{path.name}"
            )
        else:
            self.structure_status.setText(f"Initial structure: {path.name}")
        adp_note = (
            f"; retained last refinement ADPs for {retained_adps} atoms"
            if retained_adps
            else ""
        )
        self.statusBar().showMessage(
            f"{prefix} {path.name}: {len(atoms)} asymmetric-unit atoms; "
            f"{len(structure.symmetry_operations)} symmetry operations{adp_note}",
            10000,
        )
        self._update_dispersion_summary()

    @staticmethod
    def _cif_cycle_number(path: Path) -> int | None:
        """Return the Tonto cycle encoded in an output path, if present."""

        for value in (path.name, *(parent.name for parent in path.parents[:2])):
            match = re.match(r"^(\d+)\.", value)
            if match:
                return int(match.group(1))
        return None

    def _cif_file_stamp(self, path: Path) -> tuple[int, int, str | None]:
        """Create a stable change signature for a watched Tonto CIF.

        Numbered cycle snapshots are immutable, so their metadata is enough.
        The root output and cluster ``latest_tonto`` marker are overwritten in
        place; include a compact content digest so an equal-size rewrite with a
        preserved/coarse filesystem timestamp is still detected.
        """

        details = path.stat()
        numbered_snapshot = re.match(r"^\d+\.", path.name) is not None
        digest = None if numbered_snapshot else self._cif_content_digest(path)
        return details.st_mtime_ns, details.st_size, digest

    @staticmethod
    def _cif_content_digest(path: Path) -> str:
        checksum = hashlib.blake2b(digest_size=16)
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                checksum.update(block)
        return checksum.hexdigest()

    @staticmethod
    def _cif_format_priority(path: Path) -> int:
        lower_name = path.name.lower()
        # The archive is in input ASU order, whereas the first member of
        # a grown fragment can be a translated/rotated symmetry mate.
        # The positive-model fractional handoff also contains LOCAL U.
        if lower_name.endswith("archive.cif"):
            return 4
        if lower_name.endswith("cartesian.cif2"):
            return 3
        if lower_name.endswith("fractional.cif1"):
            return 2
        return 0

    @classmethod
    def _cif_candidate_rank(
        cls, item: tuple[Path, tuple[int, int, str | None]]
    ) -> tuple[int, int, int, str]:
        """Order changed CIFs deterministically, including timestamp ties."""

        path, stamp = item
        cycle = cls._cif_cycle_number(path)
        return (
            stamp[0],
            cycle if cycle is not None else -1,
            cls._cif_format_priority(path),
            str(path),
        )

    def _tonto_output_candidates(self) -> list[Path]:
        job_name = self.job_name.text().strip()
        if not job_name:
            return []
        escaped_job = re.escape(job_name)
        output_pattern = re.compile(
            rf"(?:[0-9]+\.)?{escaped_job}\."
            r"(?:cartesian\.cif2|fractional\.cif1|archive\.cif)$",
            re.IGNORECASE,
        )
        live_name = f"{job_name}.latest_tonto.cif".lower()
        periodic = self.program.currentData() in {"Crystal14", "CP2K"}
        result: list[Path] = []
        for path in self.option_path.parent.rglob("*"):
            if not path.is_file():
                continue
            name = path.name
            # An archive holds the ASU, not the user's molecular cluster.
            # Never let it supersede a molecular fragment, even on a later tick.
            if not periodic and name.lower().endswith(".archive.cif"):
                continue
            if name.lower() == live_name or output_pattern.fullmatch(name):
                result.append(path)
        return result

    def _reset_cif_watch_baseline(self) -> None:
        self._latest_cif_stamp = None
        baseline: dict[Path, tuple[int, int, str | None]] = {}
        try:
            for path in self._tonto_output_candidates():
                baseline[path.resolve()] = self._cif_file_stamp(path)
        except OSError:
            pass
        self._cif_watch_baseline = baseline

    def _refresh_latest_cif(self) -> None:
        if not self.follow_latest_cif.isChecked() or self._initial_cif is None:
            return
        try:
            changed: list[tuple[Path, tuple[int, int, str | None]]] = []
            for path in self._tonto_output_candidates():
                resolved = path.resolve()
                stamp = self._cif_file_stamp(path)
                if self._cif_watch_baseline.get(resolved) != stamp:
                    changed.append((path, stamp))
            if not changed:
                return

            # Cycle files may be copied over several ticks. Once the periodic
            # ASU is shown, consume late fragment copies from that cycle but
            # never suppress the next numbered geometry or a new final result.
            if self._latest_cif_stamp is not None:
                shown = self._latest_cif_stamp[0]
                cycle = self._cif_cycle_number(shown)
                if cycle is not None and shown.name.lower().endswith(".archive.cif"):
                    pending = []
                    for path, stamp in changed:
                        if (self._cif_cycle_number(path) is None
                                and path.name.lower().endswith((".archive.cif", ".latest_tonto.cif"))
                                and shown.is_file() and stamp[2] == self._cif_content_digest(shown)):
                            self._cif_watch_baseline[path.resolve()] = stamp
                            continue
                        if path.name.lower().endswith((".cartesian.cif2", ".fractional.cif1")):
                            n = self._cif_cycle_number(path)
                            sibling = shown.with_name(f"{cycle}.{path.name}")
                            if n == cycle or (
                                n is None and sibling.is_file()
                                and stamp[2] == self._cif_content_digest(sibling)
                            ):
                                self._cif_watch_baseline[path.resolve()] = stamp
                                continue
                        pending.append((path, stamp))
                    changed = pending
                    if not changed:
                        return

            # A cluster runner now publishes immutable numbered snapshots.  If
            # several cycles arrive between timer ticks, consume the oldest
            # unseen cycle first instead of collapsing the whole batch to the
            # newest file. Root/latest aliases identical to that snapshot are
            # marked with it; a different alias (for example final residuals)
            # remains pending for the next tick.
            numbered_cycles = sorted(
                {
                    cycle
                    for path, _ in changed
                    if (cycle := self._cif_cycle_number(path)) is not None
                }
            )
            if numbered_cycles:
                selected_cycle = numbered_cycles[0]
                considered = [
                    item
                    for item in changed
                    if self._cif_cycle_number(item[0]) == selected_cycle
                ]
                newest, newest_stamp = max(
                    considered,
                    key=lambda item: (
                        self._cif_format_priority(item[0]),
                        item[1][0],
                        str(item[0]),
                    ),
                )
                # Root aliases of the *other* formats of this same snapshot
                # must not replace the ASU with the grown fragment next tick.
                snapshot_digests = {
                    self._cif_content_digest(path) for path, _ in considered
                }
                considered.extend(
                    item
                    for item in changed
                    if self._cif_cycle_number(item[0]) is None
                    and item[1][2] in snapshot_digests
                )
            else:
                considered = changed
                newest, newest_stamp = max(
                    considered, key=self._cif_candidate_rank
                )

            display_stamp = (newest.resolve(), newest_stamp)
            if display_stamp == self._latest_cif_stamp:
                return
            # A fast external-SCF/residual sequence can create the refined
            # (ADP-bearing) CIF and the final theoretical CIF between two
            # timer events.  Remember the newest ADP-bearing member of that
            # batch before displaying the newest geometry.
            for candidate, _ in sorted(
                considered, key=self._cif_candidate_rank, reverse=True
            ):
                try:
                    candidate_structure = CrystalStructure.from_cif(candidate)
                except (CifError, OSError, ValueError):
                    continue
                if candidate_structure.has_displacement_parameters():
                    self._last_structure_with_adps = candidate_structure
                    break
            self._load_structure(newest, automatic=True)
            # The whole batch has now been considered.  Mark every member as
            # seen so later timer events do not walk backwards through older
            # CIFs from the same calculation step.
            for candidate, candidate_modified in considered:
                self._cif_watch_baseline[candidate.resolve()] = candidate_modified
            self._latest_cif_stamp = display_stamp
        except (CifError, OSError, ValueError):
            # A Tonto CIF can briefly be incomplete while it is being written.
            # The next timer event retries after the file settles.
            return

    def apply_grow(self) -> None:
        if not self.structure:
            QMessageBox.information(self, "No structure", "Open a CIF first.")
            return
        mode = self.grow_mode.currentData()
        try:
            if mode == "asu":
                atoms = self.structure.asymmetric_unit()
                description = "asymmetric unit"
            elif mode == "cell":
                atoms = self.structure.unit_cell()
                description = "complete unit cell"
            elif mode == "molecules":
                atoms = self.structure.complete_molecules(self.visible_atoms)
                description = (
                    f"{self.current_grow_description} + completed fragment(s)/molecule(s)"
                )
            elif mode == "short_contacts":
                atoms = self.structure.short_contacts(
                    self.radius.value(), self.visible_atoms
                )
                description = (
                    f"{self.current_grow_description} + short contacts within "
                    f"{self.radius.value():g} Angstrom"
                )
            elif mode == "vdw":
                atoms = self.structure.vdw_contacts(
                    self.vdw_tolerance.value(), self.visible_atoms
                )
                description = (
                    f"{self.current_grow_description} + contacts within van der Waals radii "
                    f"+ {self.vdw_tolerance.value():g} Angstrom"
                )
            elif mode == "supercell":
                atoms = self.structure.supercell(1)
                description = "3x3x3 neighbouring-cell pack"
            else:
                center = self.viewer.selected_atom()
                if center is None:
                    QMessageBox.information(
                        self,
                        "Select an atom",
                        "Click the atom that should be the centre of radius growth.",
                    )
                    return
                atoms = self.structure.within_radius(
                    center, self.radius.value(), self.visible_atoms
                )
                description = (
                    f"{self.current_grow_description} + atoms within "
                    f"{self.radius.value():g} Angstrom of {center.label}"
                )
            self.visible_atoms = atoms
            self.current_grow_description = description
            self.viewer.set_structure(self.structure.cell, atoms)
            self.statusBar().showMessage(
                f"{description}: {len(atoms)} atoms are now in the export geometry",
                10000,
            )
        except (CifError, ValueError) as exc:
            QMessageBox.critical(self, "Could not grow structure", str(exc))

    #: What ``current_grow_description`` says when nothing has been grown yet.
    UNGROWN_DESCRIPTION = "asymmetric unit"

    def export_grown_cif(self) -> None:
        if not self.structure or not self.visible_atoms:
            QMessageBox.information(self, "No structure", "Open and grow a CIF first.")
            return

        # Opening a CIF shows its asymmetric unit, and this button exports
        # whatever is on screen.  A user who opens a file and exports straight
        # away therefore gets their own structure back unchanged, with nothing
        # to indicate that the grow step was skipped.  That matters: Hirshfeld
        # Atom Refinement runs a quantum-chemistry calculation on the exported
        # fragment, so an asymmetric unit holding a third of a molecule gives a
        # chemically meaningless starting geometry rather than an error.
        if self.current_grow_description == self.UNGROWN_DESCRIPTION:
            answer = QMessageBox.warning(
                self,
                "Nothing has been grown yet",
                f"The structure view is still showing the asymmetric unit "
                f"({len(self.visible_atoms)} atoms), so exporting now would "
                f"copy the original structure unchanged.\n\n"
                "To grow it, choose a mode beside the structure view — "
                "\"Complete fragment(s)/molecule(s)\" is usually what a "
                "refinement needs — and press Apply.\n\n"
                "Export the asymmetric unit anyway?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return

        source = Path(self.cif_path.text()).expanduser()
        if not source.is_absolute():
            source = self.option_path.parent / source
        suggested = source.with_name(source.stem + "_lamagoet_grown.cif")
        filename, _ = QFileDialog.getSaveFileName(
            self, "Export grown structure", str(suggested), "CIF files (*.cif)",
            options=_dialog_options(),
        )
        if not filename:
            return
        try:
            output = write_grown_cif(
                filename,
                self.structure,
                self.visible_atoms,
                source_description=self.current_grow_description,
            )
        except (CifError, OSError) as exc:
            QMessageBox.critical(self, "Could not export CIF", str(exc))
            return
        answer = QMessageBox.question(
            self,
            "Use grown geometry?",
            f"Created {output}\n\nThe original cell and symmetry were retained. "
            "Use this grown QM fragment as the CIF for the job?",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.cif_path.setText(str(output))
        self.statusBar().showMessage(f"Exported {len(self.visible_atoms)} atoms to {output}")

    def _current_values(self) -> dict[str, object]:
        program = self.program.currentData() or "Gaussian"
        extra_gc = self.gc_groups.dump()
        if self.output_anharmonic_pdf_cubes.isChecked() and not any(
            (
                self.anharmonic_pdf_second_order.isChecked(),
                self.anharmonic_pdf_third_order.isChecked(),
                self.anharmonic_pdf_fourth_order.isChecked(),
            )
        ):
            raise ValueError(
                "Select at least one of the second-, third-, or fourth-order "
                "contributions for the anharmonic PDF cubes."
            )
        if (
            self.output_anharmonic_pdf_cubes.isChecked()
            and self._anharmonic_pdf_selected_atoms
        ):
            if self.structure is None:
                raise ValueError(
                    "Open the input CIF before exporting explicitly selected "
                    "anharmonic PDF atoms."
                )
            requested = {
                label.casefold() for label in self._anharmonic_pdf_selected_atoms
            }
            atoms = self.structure.asymmetric_unit()
            available = {atom.label.casefold(): atom.label for atom in atoms}
            missing = sorted(
                label
                for label in self._anharmonic_pdf_selected_atoms
                if label.casefold() not in available
            )
            if missing:
                raise ValueError(
                    "The selected anharmonic PDF atom label(s) are not in the "
                    f"loaded CIF: {', '.join(missing)}"
                )
            # Save exact CIF spelling in asymmetric-unit order even when a
            # legacy options file used different case or ordering.
            self._anharmonic_pdf_selected_atoms = [
                atom.label for atom in atoms if atom.label.casefold() in requested
            ]
            self._update_anharmonic_pdf_atom_summary()
        if (
            self.tonto_weighting_scheme.currentData() == "shelxl"
            and self.tonto_refinement_target.currentData() != "f2"
        ):
            raise ValueError(
                "SHELXL WGHT requires the F-squared least-squares target."
            )
        omit_reflections = " ".join(
            f"{h} {k} {l}"
            for h, k, l in _parse_omit_reflections(
                self.omit_reflections.toPlainText()
            )
        )
        if self.lambda_half_correction.isChecked():
            if self.xcw_only.isChecked() or self.xray_restrained.isChecked():
                raise ValueError(
                    "The λ/2 contamination correction is implemented for HAR "
                    "and IAM only, not for XCW or XWR."
                )
            if self.calculate_flack_parameter.isChecked():
                raise ValueError(
                    "The λ/2 contamination correction cannot be combined "
                    "with the post-refinement Flack analysis."
                )
        if (
            program not in {"optgaussian", "optorca"}
            and self.calculate_flack_parameter.isChecked()
        ):
            if int(self.merg_code.currentData()) != 2:
                raise ValueError(
                    "Post-refinement Flack analysis requires MERG 2: "
                    "symmetry equivalents merged, Friedel opposites separate."
                )
            if not self.dispersion_correction.isChecked():
                raise ValueError(
                    "Post-refinement Flack analysis requires anomalous "
                    "dispersion correction to be enabled."
                )
        if program in {"Gaussian", "optgaussian"} and self.relativistic.isChecked():
            basis_name = self.basis.currentText().strip()
            manual_dkh_basis = (
                self.external_basis.isChecked()
                and self.dkh_basis_confirmed.isChecked()
            )
            if not _is_dkh_named_basis(basis_name) and not manual_dkh_basis:
                raise ValueError(
                    "Gaussian int=dkh requires a DKH-optimized all-electron "
                    "basis. Select an explicitly DKH/DK-named basis, use the "
                    "DKH-filtered Basis Set Exchange selector, or enable a "
                    "manual external basis and affirm the DKH basis confirmation."
                )
        if self.finite_wavefunction_export.isChecked():
            if program not in {"Crystal14", "CP2K"}:
                raise ValueError(
                    "Finite crystal wavefunction output is available only for CP2K or Crystal23."
                )
            if not self.finite_basis_directory.text().strip() or not self.finite_basis_name.currentText().strip():
                raise ValueError(
                    "Select the full-electron Tonto basis directory and name for the finite calculation."
                )
            try:
                radii = sorted(
                    {
                        float(value.strip())
                        for value in self.finite_buffer_radii.text().split(",")
                        if value.strip()
                    }
                )
            except ValueError as exc:
                raise ValueError(
                    "Finite quantum-buffer radii must be comma-separated numbers."
                ) from exc
            if len(radii) < 2:
                raise ValueError(
                    "Enter at least two finite quantum-buffer radii for a boundary-convergence series."
                )
            if radii[0] <= self.finite_active_radius.value():
                raise ValueError(
                    "Every finite quantum-buffer radius must be larger than the active-region radius."
                )
        if program == "Tonto":
            partition_model = self.partition_model.currentData()
        elif program in {"Crystal14", "CP2K"}:
            partition_model = "oc-crystal23"
        else:
            partition_model = "oc-hirshfeld"
        dynamic_observed = (
            program == "Tonto"
            and partition_model == "oc-observed"
            and self.observed_reconstruction.currentData() == "constrained"
            and self.observed_motion_model.currentData() == "dynamic"
        )
        h_position_model = (
            "fixed"
            if dynamic_observed
            else (self.h_position_model.currentData() or "refine")
        )
        if self.xcw_only.isChecked() and self.xray_restrained.isChecked():
            raise ValueError("Select either XCW-only or XWR, not both.")
        periodic_xcw_requested = (
            self.xcw_mode.currentData() == "periodic"
            and (self.xcw_only.isChecked() or self.xray_restrained.isChecked())
        )
        if (
            program == "Crystal14"
            and self.external_basis.isChecked()
            and self.crystal_density_interface.currentData() == "xml"
        ):
            crystal_tonto_basis = self.crystal_tonto_basis.currentText().strip()
            if not crystal_tonto_basis or crystal_tonto_basis.casefold() in {
                "gen",
                "external",
            }:
                raise ValueError(
                    "An external Crystal23 basis requires the exact matching "
                    "Tonto library basis name. Select it under External/custom "
                    "basis definition; GEN is Crystal23 input syntax, not a "
                    "Tonto basis name."
                )
        if periodic_xcw_requested:
            if self.charge.value() != 0 or self.multiplicity.value() != 1:
                raise ValueError(
                    "Periodic XCW currently requires charge 0 and multiplicity 1 "
                    "because the implemented periodic reference is restricted to "
                    "a neutral, closed-shell wavefunction."
                )
            periodic_method = self.periodic_xcw_reference_dft.currentData()
            if periodic_method not in {"BLYP", "PBE", "HF", "PBE0"}:
                raise ValueError(
                    "Periodic XCW reference method must be BLYP, PBE, HF, or PBE0."
                )
            if self.xray_restrained.isChecked() and program not in {
                "Crystal14",
                "CP2K",
            }:
                raise ValueError(
                    "Periodic XWR currently requires a Crystal23 or CP2K HAR."
                )
            try:
                periodic_grid = [
                    int(value) for value in self.periodic_xcw_grid.text().split()
                ]
            except ValueError as exc:
                raise ValueError(
                    "The periodic XCW grid must contain three integer dimensions."
                ) from exc
            if len(periodic_grid) != 3 or any(value < 4 for value in periodic_grid):
                raise ValueError(
                    "The periodic XCW grid must contain three integers of at least 4."
                )
            if (
                not self.periodic_xcw_custom_basis.isChecked()
                and not self.periodic_xcw_reference_basis.currentText().strip()
            ):
                raise ValueError(
                    "Select the common all-electron Crystal23/Tonto reference basis."
                )
            if self.periodic_xcw_custom_basis.isChecked():
                if not self.periodic_xcw_crystal_basis_file.text().strip():
                    raise ValueError(
                        "Select the custom Crystal23 basis block for periodic XCW."
                    )
                if not self.periodic_xcw_tonto_basis_file.text().strip():
                    raise ValueError(
                        "Select the exact matching Tonto basis sidecar for periodic XCW."
                    )
                custom_name = self.periodic_xcw_tonto_basis_name.text().strip()
                if not custom_name:
                    raise ValueError(
                        "Enter the Tonto basis name used by the custom sidecar."
                    )
                if custom_name in {".", ".."} or any(
                    character.isspace() for character in custom_name
                ) or any(character in custom_name for character in "/\\"):
                    raise ValueError(
                        "The custom Tonto basis name must be one file name without spaces."
                    )
            try:
                periodic_convergence = float(
                    self.periodic_xcw_convergence.text().strip()
                )
            except ValueError as exc:
                raise ValueError(
                    "The periodic XCW convergence tolerance must be a positive number."
                ) from exc
            if not math.isfinite(periodic_convergence) or periodic_convergence <= 0:
                raise ValueError(
                    "The periodic XCW convergence tolerance must be a positive finite number."
                )
        dispersion_coefficients = ""
        if self.dispersion_correction.isChecked():
            try:
                dispersion_coefficients = serialize_coefficients(
                    self._resolved_dispersion_values()
                )
            except DispersionError as exc:
                raise ValueError(str(exc)) from exc
        lambda_half_dispersion_coefficients = ""
        if (
            self.dispersion_correction.isChecked()
            and self.lambda_half_correction.isChecked()
        ):
            try:
                lambda_half_dispersion_coefficients = serialize_coefficients(
                    self._resolved_lambda_half_dispersion_values()
                )
            except DispersionError as exc:
                raise ValueError(f"At λ/2: {exc}") from exc
        result: dict[str, object] = {
            "SCFCALCPROG": program,
            "QC_REUSE_DIRECTORY": "",
            "QC_ARCHIVE_DISCOVERY": self._option("QC_ARCHIVE_DISCOVERY", "true"),
            "JOBNAME": self.job_name.text().strip() or "my_job",
            "CIF": self.cif_path.text().strip(),
            "HKL": self.hkl_path.text().strip(),
            "CHARGE": self.charge.value(),
            "MULTIPLICITY": self.multiplicity.value(),
            "CRYSTAL_SPINLOCK_CYCLES": self.crystal_spinlock_cycles.value(),
            "WAVE": self.wave.text().strip(),
            "FCUT": self.fcut.text().strip(),
            "NUMPROC": self.processors.value(),
            "NUMPROCTONTO": self.tonto_processors.value(),
            "CONVTOL": self.convergence.text().strip(),
            "MAXCYCLE": self.max_cycles.value(),
            "MEM": self.memory.text().strip(),
            "MEMPBS": self.pbs_memory.text().strip(),
            "COMPLETESTRUCT": _bool_text(self.complete_structure.isChecked()),
            "INITADP": _bool_text(self.initial_adp.isChecked()),
            "INITADPFILE": self.initial_adp_path.text().strip(),
            "WRITEHEADER": _bool_text(self.write_header.isChecked()),
            "ONF": _bool_text(
                self.write_header.isChecked() and self.header_on_f.isChecked()
            ),
            "ONF2": _bool_text(
                self.write_header.isChecked() and self.header_on_f2.isChecked()
            ),
            "MERGCODE": int(self.merg_code.currentData()),
            # Retain the old variable in complete job_options files. Current
            # runners emit merg_code= and do not emit use_equivalents=.
            "USEEQUIV": _bool_text(int(self.merg_code.currentData()) <= 1),
            "GAUSGEN": _bool_text(self.external_basis.isChecked()),
            "DKH_BASIS_CONFIRMED": _bool_text(
                self.dkh_basis_confirmed.isChecked()
            ),
            "GAUSSEMPDISP": _bool_text(self.grimme.isChecked()),
            "GAUSSREL": _bool_text(self.relativistic.isChecked()),
            "USEHMSYM": _bool_text(self.use_hm_symbol.isChecked()),
            "DEFRAGNETW": _bool_text(self.network_compound.isChecked()),
            "USEGUESS": _bool_text(self.use_previous_crystal_guess.isChecked()),
            "CRYSTAL_SETTING": self.crystal_setting.currentData(),
            "CRYSTAL_LDREMO": self.crystal_ldremo.text().strip(),
            "LAMAGOET_CRYSTAL_DENSITY_INTERFACE": (
                self.crystal_density_interface.currentData()
            ),
            "CRYSTAL_CHECK_KRED": _bool_text(
                program == "Crystal14" and self.crystal_density_interface.currentData() == "gred"
                and not (self.xcw_only.isChecked() or self.xray_restrained.isChecked()
                         or self.replay_factors.isChecked()
                         or (self.iam_tonto.isChecked() and self.only_iam_tonto.isChecked()))
                and self.crystal_check_kred.isChecked()
            ),
            "CRYSTAL_TONTO_BASIS_NAME": (
                self.crystal_tonto_basis.currentText().strip()
            ),
            "PARTITION_MODEL": partition_model,
            "PERIODIC_WAVEFUNCTION_EXPORT": _bool_text(
                self.periodic_wavefunction_export.isChecked()
            ),
            "FINITE_WAVEFUNCTION_EXPORT": _bool_text(
                self.finite_wavefunction_export.isChecked()
            ),
            "FINITE_WAVEFUNCTION_BASIS_DIR": (
                self.finite_basis_directory.text().strip()
            ),
            "FINITE_WAVEFUNCTION_BASIS_NAME": (
                self.finite_basis_name.currentText().strip()
            ),
            "FINITE_WAVEFUNCTION_CENTER_ATOM": self.finite_center_atom.value(),
            "FINITE_WAVEFUNCTION_ACTIVE_RADIUS": self.finite_active_radius.value(),
            "FINITE_WAVEFUNCTION_BUFFER_RADII": (
                self.finite_buffer_radii.text().strip()
            ),
            "FINITE_WAVEFUNCTION_CAP_BOUNDARIES": _bool_text(
                self.finite_cap_boundaries.isChecked()
            ),
            "FINITE_WAVEFUNCTION_PREPARE_ONLY": _bool_text(
                self.finite_prepare_only.isChecked()
            ),
            "STOCKHOLDER_MODEL": self.stockholder_model.currentData(),
            "HIRSHFELD_I_MAX_ITERATIONS": (
                self.hirshfeld_i_max_iterations.value()
            ),
            "HIRSHFELD_I_CHARGE_TOLERANCE": (
                self.hirshfeld_i_charge_tolerance.value()
            ),
            "HIRSHFELD_I_MIXING": self.hirshfeld_i_mixing.value(),
            "OUTPUT_HIRSHFELD_ATOM_CUBES": _bool_text(
                self.output_hirshfeld_atom_cubes.isChecked()
            ),
            "HIRSHFELD_ATOM_CUBE_LABEL": (
                self.hirshfeld_atom_cube_label.text().strip()
            ),
            "OBSERVED_DENSITY_RECONSTRUCTION": (
                self.observed_reconstruction.currentData()
            ),
            "OBSERVED_DENSITY_MOTION_MODEL": (
                "dynamic" if dynamic_observed else "static"
            ),
            "OBSERVED_DENSITY_R_FREE_PERCENTAGE": self.observed_r_free.value(),
            "OBSERVED_DENSITY_PRIOR_STRENGTH": self.observed_prior.value(),
            "OBSERVED_DENSITY_SMOOTHNESS": self.observed_smoothness.value(),
            "OBSERVED_DENSITY_STEP_SIZE": self.observed_step.value(),
            "OBSERVED_DENSITY_MAX_ITERATIONS": (
                self.observed_max_iterations.value()
            ),
            "OBSERVED_DENSITY_SHRINKAGE": self.observed_shrinkage.value(),
            "OBSERVED_DENSITY_MIN_TF": self.observed_min_tf.value(),
            "OBSERVED_ZERO_PHASE_SIGN": self.observed_zero_phase_sign.currentData(),
            "SCCHARGES": _bool_text(self.sc_charges.isChecked()),
            "SCCRADIUS": self.sc_radius.text().strip(),
            "DEFRAG": _bool_text(self.complete_charge_molecules.isChecked()),
            "SCDIPOLES": _bool_text(self.use_dipoles.isChecked()),
            "ADDNUCINTER": _bool_text(
                program in {"Orca", "optorca"}
                and self.nuclear_interaction.isChecked()
            ),
            "EXPLICITMOL": _bool_text(self.explicit_molecules.isChecked()),
            "EXPLRADIUS": self.explicit_radius.text().strip(),
            "DEFRAGEXPL": _bool_text(
                self.complete_explicit_molecules.isChecked()
            ),
            "POSADP": _bool_text(
                self.refine_pos_adp.isChecked() and not dynamic_observed
            ),
            "POSONLY": _bool_text(
                self.refine_pos_only.isChecked() or dynamic_observed
            ),
            "ADPSONLY": _bool_text(
                self.refine_adps_only.isChecked() and not dynamic_observed
            ),
            "IAMTONTO": _bool_text(self.iam_tonto.isChecked()),
            "ONLYIAMTONTO": _bool_text(self.only_iam_tonto.isChecked()),
            "REFNOTHING": _bool_text(self.refine_nothing.isChecked()),
            "ATOMLIST": self.atom_list.text().strip(),
            "REFUISO": _bool_text(
                self.refine_uiso.isChecked() and not dynamic_observed
            ),
            "ATOMUISOLIST": self.atom_uiso_list.text().strip(),
            "H_POSITION_MODEL": h_position_model,
            # Mirror the historical boolean for old job_options consumers.
            # Riding H atoms are dependent rather than freely refined.
            "REFHPOS": _bool_text(h_position_model == "refine"),
            "REFHADP": _bool_text(
                self.refine_h_adps.isChecked() and not dynamic_observed
            ),
            "HADP": (
                "yes"
                if self.h_adp.isChecked() and not dynamic_observed
                else "no"
            ),
            "REFANHARM": _bool_text(
                self.refine_anharmonic.isChecked() and not dynamic_observed
            ),
            "ANHARMATOMS": self.anharmonic_atoms.text().strip(),
            "ANHARMONIC_GROUPS_JSON": extra_gc,
            "THIRDORD": _bool_text(
                self.third_order.isChecked() and not dynamic_observed
            ),
            "FOURTHORD": _bool_text(
                self.fourth_order.isChecked() and not dynamic_observed
            ),
            "OUTPUT_ANHARMONIC_PDF_CUBES": _bool_text(
                self.output_anharmonic_pdf_cubes.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_ATOMS": (
                " ".join(self._anharmonic_pdf_selected_atoms)
            ),
            "ANHARMONIC_PDF_CUBE_AUTOSIZE": _bool_text(
                self.anharmonic_pdf_auto_size.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_BOUNDARY_CUTOFF": (
                self.anharmonic_pdf_boundary_cutoff.value()
            ),
            "ANHARMONIC_PDF_CUBE_SEPARATION": (
                self.anharmonic_pdf_separation.value()
            ),
            "ANHARMONIC_PDF_CUBE_WIDTH_X": (
                self.anharmonic_pdf_width_x.value()
            ),
            "ANHARMONIC_PDF_CUBE_WIDTH_Y": (
                self.anharmonic_pdf_width_y.value()
            ),
            "ANHARMONIC_PDF_CUBE_WIDTH_Z": (
                self.anharmonic_pdf_width_z.value()
            ),
            "ANHARMONIC_PDF_CUBE_INCLUDE_NEIGHBOURS": _bool_text(
                self.anharmonic_pdf_include_neighbours.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_SECOND_ORDER": _bool_text(
                self.anharmonic_pdf_second_order.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_THIRD_ORDER": _bool_text(
                self.anharmonic_pdf_third_order.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_FOURTH_ORDER": _bool_text(
                self.anharmonic_pdf_fourth_order.isChecked()
            ),
            "ANHARMONIC_PDF_CUBE_CONTOUR_PROBABILITY": (
                self.anharmonic_pdf_contour_probability.value()
            ),
            "XHALONG": _bool_text(self.elongate_xh.isChecked()),
            "BHBOND": self.bh_bond.text().strip(),
            "CHBOND": self.ch_bond.text().strip(),
            "NHBOND": self.nh_bond.text().strip(),
            "OHBOND": self.oh_bond.text().strip(),
            "DISP": "yes" if self.dispersion_correction.isChecked() else "no",
            "DISPERSION_SOURCE": (
                self.dispersion_source.currentData() or "fprime"
            ),
            "DISPERSION_MANUAL_OVERRIDES": serialize_overrides(
                self._dispersion_manual_overrides
            ),
            "DISPERSION_COEFFICIENTS": dispersion_coefficients,
            "EXTI": "yes" if self.extinction_correction.isChecked() else "no",
            "EXTINCTION_MODEL": self.extinction_model.currentData(),
            "EXTINCTION_TYPE": self.extinction_type.currentData(),
            "EXTINCTION_DISTRIBUTION": (
                self.extinction_distribution.currentData()
            ),
            "EXTINCTION_ANISOTROPIC": _bool_text(
                self.extinction_nature.currentData() == "anisotropic"
            ),
            "EXTINCTION_MEAN_PATH_MM": self.extinction_mean_path.value(),
            "LAMBDA_HALF": _bool_text(self.lambda_half_correction.isChecked()),
            "LAMBDA_HALF_START": self.lambda_half_start.value(),
            "LAMBDA_HALF_DISPERSION_COEFFICIENTS": (
                lambda_half_dispersion_coefficients
            ),
            "OMIT_REFLECTIONS": omit_reflections,
            "CALCULATE_FLACK_PARAMETER": _bool_text(
                self.calculate_flack_parameter.isChecked()
            ),
            "CONVTOLE": self.energy_convergence.text().strip(),
            "LINEDEP": self.linear_dependence.text().strip(),
            "TONTO_REFINEMENT_TARGET": (
                self.tonto_refinement_target.currentData()
            ),
            "TONTO_WEIGHTING_SCHEME": (
                self.tonto_weighting_scheme.currentData()
            ),
            **{
                f"SHELXL_WEIGHT_{letter}": parameter.value()
                for letter, parameter in zip(
                    "ABCDEF", self.shelxl_weight_parameters
                )
            },
            "TONTO_LEAST_SQUARES_SOLVER": (
                self.tonto_least_squares_solver.currentData()
            ),
            "SHELXL_DAMP": self.shelxl_damp.value(),
            "SHELXL_LIMSE": self.shelxl_limse.value(),
            "LM_INITIAL_LAMBDA": self.lm_initial_lambda.value(),
            "LM_LAMBDA_UP": self.lm_lambda_up.value(),
            "LM_LAMBDA_DOWN": self.lm_lambda_down.value(),
            "LM_MAX_TRIALS": self.lm_max_trials.value(),
            "MAXLSCYCLE": self.max_ls_cycles.value(),
            "MAXXTALCYCLE": self.max_xtal_cycles.text().strip(),
            "BIPOSIZE": self.crystal_biposize.text().strip(),
            "ILASIZE": self.crystal_ilasize.text().strip(),
            "SUPERCON": _bool_text(self.supercon.isChecked()),
            "SHRINKA": self.shrink_a.value(),
            "SHRINKB": self.shrink_b.value(),
            "CRYSTAL_TOLINTEG": self.crystal_tolinteg.currentText().strip(),
            "CRYSTAL_TOLDEE": self.crystal_toldee.value(),
            "MAXPHARCYCLE": self.max_phar_cycles.value(),
            "NSA2ACC": self.nsa2_accuracy.value(),
            "MINCORCOEF": self.minimum_correlation.text().strip(),
            "POWDER_HAR": _bool_text(self.powder_har.isChecked()),
            "USENOSPHERA2": _bool_text(self.use_nosphera2.isChecked()),
            "USEBECKE": _bool_text(self.use_becke.isChecked()),
            "ACCURACY": self.becke_accuracy.currentText().strip(),
            "BECKEPRUNINGSCHEME": self.becke_pruning.currentText().strip(),
            "HAR_ENERGY_REPEAT_TOL": self.har_energy_repeat_tol.text().strip(),
            "HAR_SCF_RMSD_TOL": self.har_scf_rmsd_tol.text().strip(),
            "USEGAMESS": _bool_text(self.use_gamess.isChecked()),
            "NSSBOND": self.n_disulfide.value(),
            "SSBONDATOMS": self.disulfide_atoms.toPlainText(),
            "NTAIL": self.n_tail.value(),
            "ATAIL": self.atom_tail.value(),
            "FRTAIL": self.fragment_tail.value(),
            "MANUALRESIDUE": self.manual_residue.toPlainText(),
            "XCWONLY": _bool_text(self.xcw_only.isChecked()),
            "XWR": _bool_text(self.xray_restrained.isChecked()),
            "XCW_MODE": self.xcw_mode.currentData(),
            "METHODXCW": self.method_xcw.currentText().strip(),
            "BASISSETTXCW": self.basis_xcw.currentText().strip(),
            "SCCHARGESXCW": _bool_text(self.xcw_sc_charges.isChecked()),
            "SCCRADIUSXCW": self.xcw_sc_radius.text().strip(),
            "DEFRAGXCW": _bool_text(self.xcw_defragment.isChecked()),
            "LAMBDAINITIAL": self.lambda_initial.text().strip(),
            "LAMBDASTEP": self.lambda_step.text().strip(),
            "LAMBDAMAX": self.lambda_max.text().strip(),
            "PERIODIC_XCW_REFERENCE_DFT": (
                self.periodic_xcw_reference_dft.currentData()
            ),
            "PERIODIC_XCW_REFERENCE_BASIS": (
                self.periodic_xcw_reference_basis.currentText().strip()
            ),
            "PERIODIC_XCW_CRYSTAL_BASIS_FILE": (
                self.periodic_xcw_crystal_basis_file.text().strip()
                if self.periodic_xcw_custom_basis.isChecked()
                else ""
            ),
            "PERIODIC_XCW_TONTO_BASIS_FILE": (
                self.periodic_xcw_tonto_basis_file.text().strip()
                if self.periodic_xcw_custom_basis.isChecked()
                else ""
            ),
            "PERIODIC_XCW_TONTO_BASIS_NAME": (
                self.periodic_xcw_tonto_basis_name.text().strip()
                if self.periodic_xcw_custom_basis.isChecked()
                else ""
            ),
            "PERIODIC_XCW_GRID": self.periodic_xcw_grid.text().strip(),
            "PERIODIC_XCW_DENSITY_RADIUS": (
                self.periodic_xcw_density_radius.value()
            ),
            "PERIODIC_XCW_EXCHANGE_RADIUS": (
                self.periodic_xcw_exchange_radius.value()
            ),
            "PERIODIC_XCW_CONVERGENCE": (
                self.periodic_xcw_convergence.text().strip()
            ),
            "PERIODIC_XCW_DAMPING": self.periodic_xcw_damping.value(),
            "PERIODIC_XCW_MAX_ITERATIONS": (
                self.periodic_xcw_max_iterations.value()
            ),
            "PERIODIC_XCW_R_FREE_PERCENTAGE": (
                self.periodic_xcw_r_free.value()
            ),
            "PERIODIC_XCW_RESTART": _bool_text(
                self.periodic_xcw_restart.isChecked()
            ),
            "PERIODIC_XCW_WRITE_CHECKPOINT": _bool_text(
                self.periodic_xcw_write_checkpoint.isChecked()
            ),
            "SHELXL_RESIDUAL_MAP": _bool_text(
                self.shelxl_residual_map.isChecked()
            ),
            "PLOT_TONTO": _bool_text(self.plot_tonto.isChecked()),
            "DEFDEN": _bool_text(self.plot_deformation.isChecked()),
            "DFTXCPOT": _bool_text(self.plot_dft_xc.isChecked()),
            "DENS": _bool_text(self.plot_density.isChecked()),
            "LAPL": _bool_text(self.plot_laplacian.isChecked()),
            "NEGLAPL": _bool_text(self.plot_negative_laplacian.isChecked()),
            "PROMOL": _bool_text(self.plot_promolecule.isChecked()),
            "PLOT_ANGS": _bool_text(self.plot_angstrom.isChecked()),
            "USESEPARATION": _bool_text(self.use_separation.isChecked()),
            "SEPARATION": self.separation.text().strip(),
            "USEALLPOINTS": _bool_text(self.use_all_points.isChecked()),
            "PTSX": self.points_x.value(),
            "PTSY": self.points_y.value(),
            "PTSZ": self.points_z.value(),
            "USECENTER": _bool_text(self.use_center.isChecked()),
            "CENTERATOM": self.center_atom.value(),
            "XAXIS": self.x_axis.text().strip(),
            "YAXIS": self.y_axis.text().strip(),
            "WIDTHX": self.width_x.text().strip(),
            "WIDTHY": self.width_y.text().strip(),
            "WIDTHZ": self.width_z.text().strip(),
            "TONTO": self.tonto_bin.text().strip(),
            "GAUSSIAN_BIN": self.gaussian_bin.text().strip(),
            "ORCA_BIN": self.orca_bin.text().strip(),
            "OCC_BIN": self.occ_bin.text().strip(),
            "CRYSTAL_BIN": self.crystal_bin.text().strip(),
            "CRYSTAL_PARALLEL_BIN": self.crystal_parallel_bin.text().strip(),
            "ELMODB_BIN": self.elmodb_bin.text().strip(),
            "GAMESS": self.gamess_bin.text().strip(),
            "JANAEXE": self.jana_bin.text().strip(),
            "BASISSETDIR": self.basis_directory.text().strip(),
            "BASISSETDIRXCW": self.xcw_basis_directory.text().strip(),
            "ELMOLIB": self.elmo_library.text().strip(),
            "TONTO_BASIS_DIR": self.tonto_basis_directory.text().strip(),
            "EXIT": "OK",
        }
        if self.submission_mode == "cluster":
            result["EMAIL"] = self.email.text().strip()
        if program != "CP2K":
            method = self.method.currentText().strip()
            if program in {"Gaussian", "optgaussian"}:
                method = gaussian_method_keyword(method)
            result["METHOD"] = method
            basis_name = self.basis.currentText().strip()
            if self.external_basis.isChecked():
                if program in {"Gaussian", "optgaussian", "Crystal14"}:
                    basis_name = "gen"
                elif program in {"Orca", "optorca"}:
                    basis_name = "External"
                elif program == "OCC":
                    basis_name = "./basis_gen.json"
                elif program == "Tonto":
                    basis_name = "basis_gen"
                    result["BASISSETDIR"] = "."
            result["BASISSETT" if program == "Tonto" else "BASISSETG"] = basis_name
        if program in {"Gaussian", "optgaussian"}:
            result["EXTRAKEY"] = self.extra_keywords.text()
        if program == "CP2K":
            result.update(
                {
                    "CP2K_BIN": self.cp2k_bin.text().strip(),
                    "CP2K_BASIS_SET_FILE": self.cp2k_basis_file.text().strip(),
                    "CP2K_BASIS_SET": self.cp2k_basis.currentText().strip(),
                    "CP2K_XC_FUNCTIONAL": self.cp2k_functional.currentText(),
                    "CP2K_DENSITY_INTERFACE": self.cp2k_density_interface.currentData(),
                    "CP2K_KPOINT_GRID": self.kpoints.text().strip(),
                    "CP2K_CELL_CHARGE": self.charge.value(),
                    "CP2K_CELL_MULTIPLICITY": self.multiplicity.value(),
                    "CP2K_CUTOFF": self.cp2k_cutoff.text().strip(),
                    "CP2K_REL_CUTOFF": self.cp2k_rel_cutoff.text().strip(),
                    "CP2K_MAX_SCF": self.cp2k_max_scf.value(),
                    "CP2K_EPS_SCF": self.cp2k_eps_scf.text().strip(),
                    "CP2K_ADDED_MOS": self.cp2k_added_mos.value(),
                }
            )
        result.update(self.curved_controls.values())
        result.update(FACTOR_MODE="replay" if self.replay_factors.isChecked() else
                      "save" if self.save_factors.isChecked() else "off",
                      FACTOR_FILE=self.factor_file.text().strip())
        if result["FACTOR_MODE"] != "off":
            from .saved_factors import validate
            validate(result)
        validate_curved_options(result)
        if result["REFANHARM"] == "true" and (result["ANHARMATOMS"] or extra_gc):
            groups = groups_from_options(result["ANHARMATOMS"], result["THIRDORD"] == "true",
                                         result["FOURTHORD"] == "true", extra_gc)
            if result["FACTOR_MODE"] == "replay":
                source = self.option_path.parent / Path(result["FACTOR_FILE"]).expanduser()
                validate_gc_targets(groups, tsf=source)
            elif result["CIF"]:
                source = self.option_path.parent / Path(result["CIF"]).expanduser()
                validate_gc_targets(groups, cif=source)
        if result["CURVED_MODEL"] != "off" and result["FACTOR_MODE"] != "replay" and result.get("CIF"):
            start = self.option_path.parent / Path(result["CIF"]).expanduser()
            if start.is_file():
                harmonic_start_block(start)
        from .qc_reuse import validate_options as validate_qc_reuse
        validate_qc_reuse(result, self.option_path.parent)
        return result

    def _prepare_basis_definition(self) -> None:
        if not self.external_basis.isChecked():
            return
        program = self.program.currentData() or "Gaussian"
        target = self.option_path.parent / self._basis_definition_filename(program)
        source_text = self.basis_definition_path.text().strip()
        source = Path(source_text).expanduser() if source_text else target
        if not source.is_absolute():
            source = self.option_path.parent / source
        if not source.is_file():
            raise OSError(
                "External basis input is enabled, but no basis definition exists. "
                "Use “Load file…” or “Edit definition…”."
            )
        if source.resolve() != target.resolve():
            shutil.copy2(source, target)
        self.basis_definition_path.setText(str(target))

    def _prepare_crystal_spacegroup(self) -> None:
        """Stage the Crystal23 setting chosen in Qt for local/PBS runners."""

        needs_periodic_xcw_reference = (
            self.xcw_mode.currentData() == "periodic"
            and (self.xcw_only.isChecked() or self.xray_restrained.isChecked())
        )
        if self.program.currentData() != "Crystal14" and not needs_periodic_xcw_reference:
            return
        structure = self.structure
        if structure is None:
            value = self.cif_path.text().strip()
            if value:
                path = Path(value).expanduser()
                if not path.is_absolute():
                    path = self.option_path.parent / path
                structure = CrystalStructure.from_cif(path)
        if structure is None:
            raise OSError("Open the Crystal23 CIF before saving the job.")
        setting = self.crystal_setting.currentData()
        if setting == "auto":
            cell = structure.cell
            rhombohedral_name = structure.space_group_name.strip().upper().startswith("R")
            rhombohedral_cell = (
                abs(cell.a - cell.b) < 1.0e-5
                and abs(cell.b - cell.c) < 1.0e-5
                and abs(cell.alpha - cell.beta) < 1.0e-4
                and abs(cell.beta - cell.gamma) < 1.0e-4
                and abs(cell.gamma - 120.0) > 1.0e-3
            )
            setting = "r" if rhombohedral_name and rhombohedral_cell else "h"
        # Keep the exact three-column contract produced by SPACEGROUPMENU:
        # number/setting = International Tables symbol/setting = Hall symbol.
        # The shell runner reads column 2 and derives XTALSETTING from its
        # optional :r suffix.
        (self.option_path.parent / "spacegroup.txt").write_text(
            crystal23_spacegroup_record(structure, setting),
            encoding="utf-8",
            newline="\n",
        )

    def _prepare_periodic_xcw_basis_pair(self) -> None:
        """Validate and stage an inseparable Crystal23/Tonto custom basis pair."""

        if not self.periodic_xcw_custom_basis.isChecked():
            return

        def source_path(widget: QLineEdit, description: str) -> Path:
            value = widget.text().strip()
            if not value:
                raise OSError(f"Select the {description}.")
            source = Path(value).expanduser()
            if not source.is_absolute():
                source = self.option_path.parent / source
            if not source.is_file():
                raise OSError(f"{description.capitalize()} was not found: {source}")
            return source.resolve()

        crystal_source = source_path(
            self.periodic_xcw_crystal_basis_file,
            "custom Crystal23 basis block",
        )
        tonto_source = source_path(
            self.periodic_xcw_tonto_basis_file,
            "matching Tonto basis sidecar",
        )
        name = self.periodic_xcw_tonto_basis_name.text().strip()
        if not name:
            name = tonto_source.name
            self.periodic_xcw_tonto_basis_name.setText(name)
        if name in {".", ".."} or any(
            character.isspace() for character in name
        ) or any(character in name for character in "/\\"):
            raise OSError(
                "The custom Tonto basis name must be one file name without spaces."
            )

        records: list[list[str]] = []
        for line in crystal_source.read_text(
            encoding="utf-8", errors="replace"
        ).splitlines():
            stripped = line.strip()
            if stripped and not stripped.startswith(("#", "!")):
                records.append(stripped.split())
        terminators = [
            record
            for record in records
            if record == ["99", "0"]
        ]
        if (
            len(terminators) != 1
            or not records
            or records[-1] != ["99", "0"]
        ):
            raise OSError(
                "The custom Crystal23 basis must contain exactly one final “99 0” terminator."
            )

        crystal_target = self.option_path.parent / "periodic_xcw_crystal_basis.txt"
        tonto_target = self.option_path.parent / "periodic_xcw_tonto_basis.sidecar"
        for source, target in (
            (crystal_source, crystal_target),
            (tonto_source, tonto_target),
        ):
            if source != target.resolve():
                shutil.copy2(source, target)
        self.periodic_xcw_crystal_basis_file.setText(f"./{crystal_target.name}")
        self.periodic_xcw_tonto_basis_file.setText(f"./{tonto_target.name}")

    def save_options(self) -> Path | None:
        try:
            self._prepare_basis_definition()
            self._prepare_periodic_xcw_basis_pair()
            self._prepare_crystal_spacegroup()
            output = save_job_options(
                self.option_path,
                self._current_values(),
                preserved=self.saved_options,
            )
            self.saved_options = load_job_options(output)
        except (CifError, OSError, ValueError) as exc:
            QMessageBox.critical(self, "Could not save options", str(exc))
            return None
        self.statusBar().showMessage(f"Saved {output}", 8000)
        return output

    def _stage_cluster_input(self, widget: QLineEdit, *, required: bool) -> None:
        value = widget.text().strip()
        if not value:
            if required:
                raise SubmissionError("Select the required input file before submitting.")
            return
        source = Path(value).expanduser()
        if not source.is_absolute():
            source = self.option_path.parent / source
        if not source.is_file():
            raise SubmissionError(f"Input file was not found: {source}")
        target = self.option_path.parent / source.name
        if source.resolve() != target.resolve():
            if target.exists() and target.read_bytes() != source.read_bytes():
                raise SubmissionError(
                    f"{target.name} already exists in the calculation directory "
                    "with different contents."
                )
            if not target.exists():
                shutil.copy2(source, target)
        widget.setText(f"./{target.name}")

    def submit_job(self) -> None:
        if self.submission_mode == "local":
            self._start_local_job()
            return
        try:
            self._stage_cluster_input(self.cif_path, required=True)
            if self.program.currentData() not in {"optgaussian", "optorca"}:
                self._stage_cluster_input(self.hkl_path, required=False)
            if self.program.currentData() == "elmodb" and self.initial_adp.isChecked():
                self._stage_cluster_input(self.initial_adp_path, required=True)
            output = self.save_options()
            if output is None:
                return
            values = self._current_values()
            pbs = write_pbs_script(self.option_path.parent / "lamaGOET.pbs", values)
            if os.environ.get("LAMAGOET_QT_DRY_RUN", "").lower() in {
                "1",
                "true",
                "yes",
            }:
                self.statusBar().showMessage(
                    f"Dry run: wrote {output.name} and {pbs.name}", 10000
                )
                return
            qsub = shutil.which("qsub")
            if not qsub:
                raise SubmissionError(
                    f"Wrote {pbs}, but qsub was not found on this submitting computer."
                )
            completed = subprocess.run(
                [qsub, pbs.name],
                cwd=self.option_path.parent,
                text=True,
                capture_output=True,
                check=False,
            )
            if completed.returncode:
                raise SubmissionError(
                    completed.stderr.strip()
                    or completed.stdout.strip()
                    or f"qsub exited with status {completed.returncode}"
                )
        except (OSError, SubmissionError) as exc:
            QMessageBox.critical(self, "Cluster submission failed", str(exc))
            return
        job_id = completed.stdout.strip() or "submitted"
        self.cluster_job_id = job_id.split()[0]
        self.kill_button.setEnabled(job_id != "submitted")
        QMessageBox.information(
            self,
            "Job submitted",
            f"PBS accepted the job: {job_id}\n\n"
            "The window will remain open and follow new local Tonto CIF files.",
        )
        self.statusBar().showMessage(f"Submitted PBS job {job_id}", 15000)

    def _start_local_job(self) -> None:
        try:
            cif_value = self.cif_path.text().strip()
            if not cif_value:
                raise SubmissionError("Select a CIF/PDB input before running.")
            cif_path = Path(cif_value).expanduser()
            if not cif_path.is_absolute():
                cif_path = self.option_path.parent / cif_path
            if not cif_path.is_file():
                raise SubmissionError(f"Input file was not found: {cif_path}")
            if self.program.currentData() == "elmodb" and self.initial_adp.isChecked():
                adp_value = self.initial_adp_path.text().strip()
                adp_path = Path(adp_value).expanduser() if adp_value else Path()
                if not adp_value or (
                    not adp_path.is_absolute()
                    and not (self.option_path.parent / adp_path).is_file()
                ) or (adp_path.is_absolute() and not adp_path.is_file()):
                    raise SubmissionError(
                        "Select the precise-coordinate/ADP CIF before running ELMO."
                    )
            output = self.save_options()
            if output is None:
                return
            if os.environ.get("LAMAGOET_QT_DRY_RUN", "").lower() in {
                "1",
                "true",
                "yes",
            }:
                self.statusBar().showMessage(
                    f"Local dry run: wrote {output.name}; no PBS file was created",
                    10000,
                )
                return
            if self.local_process and self.local_process.poll() is None:
                raise SubmissionError("A local lamaGOET calculation is already running.")
            if os.name == "nt":
                # On native Windows the only bash on PATH is normally WSL's
                # launcher. Handing it a Windows path (C:\...) and a Windows
                # working directory does not work: WSL sees a different
                # filesystem, so the run fails somewhere inside lamaGOET.sh
                # with a message about a missing file. Say so up front.
                raise SubmissionError(
                    "Running a calculation on this computer needs a Unix "
                    "shell, which native Windows does not provide.\n\n"
                    "Start lamaGOET from inside WSL instead, where everything "
                    "behaves as it does on Linux:\n\n"
                    "    bash /path/to/lamaGOET/lamaGOET_qt.sh\n\n"
                    "Cluster submission works from native Windows: use "
                    "GUI_lamaGOET_qt.cmd, which writes job_options.txt and "
                    "lamaGOET.pbs without needing a shell here."
                )
            bash = shutil.which("bash")
            if not bash:
                raise SubmissionError(
                    "bash was not found; lamaGOET.sh cannot be started locally."
                )
            runner = Path(__file__).resolve().parents[1] / "lamaGOET.sh"
            if not runner.is_file():
                raise SubmissionError(f"Local runner was not found: {runner}")
            self.local_process = subprocess.Popen(
                [bash, str(runner), "--run-job-options", str(output)],
                cwd=self.option_path.parent,
                start_new_session=os.name != "nt",
                creationflags=(
                    subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
                ),
            )
        except (OSError, SubmissionError) as exc:
            QMessageBox.critical(self, "Local calculation could not start", str(exc))
            return
        self.statusBar().showMessage(
            f"Started local lamaGOET process {self.local_process.pid}", 15000
        )
        self.kill_button.setEnabled(True)
        QMessageBox.information(
            self,
            "Local calculation started",
            "lamaGOET.sh is running on this computer. Output remains visible in "
            "the launching terminal, and this window will follow new Tonto CIFs.",
        )

    def save_options_as(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(
            self,
            "Save lamaGOET options",
            str(self.option_path),
            "lamaGOET options (*.txt);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.option_path = Path(filename).resolve()
            self.save_options()

    def choose_external_basis(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Load external basis definition",
            str(self.option_path.parent),
            "Basis definition files (*.txt *.gbs *.json);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.basis_definition_path.setText(filename)
            self.dkh_basis_confirmed.setChecked(False)
            self.external_basis.setChecked(True)

    def choose_periodic_xcw_crystal_basis(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open custom Crystal23 basis block",
            str(self.option_path.parent),
            "Basis definition files (*.txt *.d12);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.periodic_xcw_crystal_basis_file.setText(filename)
            self.periodic_xcw_custom_basis.setChecked(True)

    def choose_periodic_xcw_tonto_basis(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open matching Tonto basis sidecar",
            str(self.option_path.parent),
            "Tonto basis files (*);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.periodic_xcw_tonto_basis_file.setText(filename)
            if not self.periodic_xcw_tonto_basis_name.text().strip():
                self.periodic_xcw_tonto_basis_name.setText(Path(filename).name)
            self.periodic_xcw_custom_basis.setChecked(True)

    def edit_external_basis(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("External basis definition")
        dialog.resize(760, 560)
        layout = QVBoxLayout(dialog)
        explanation = QLabel(
            "Enter the complete basis definition in the format required by the "
            "selected SCF program. It will be saved as "
            f"{self._basis_definition_filename(self.program.currentData() or 'Gaussian')}."
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        editor = QPlainTextEdit()
        source_text = self.basis_definition_path.text().strip()
        source = (
            Path(source_text).expanduser()
            if source_text
            else self.option_path.parent
            / self._basis_definition_filename(
                self.program.currentData() or "Gaussian"
            )
        )
        if not source.is_absolute():
            source = self.option_path.parent / source
        if source.is_file():
            editor.setPlainText(
                source.read_text(encoding="utf-8", errors="replace")
            )
        layout.addWidget(editor)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            target = self.option_path.parent / self._basis_definition_filename(
                self.program.currentData() or "Gaussian"
            )
            target.write_text(editor.toPlainText(), encoding="utf-8", newline="\n")
            self.basis_definition_path.setText(str(target))
            self.dkh_basis_confirmed.setChecked(False)
            self.external_basis.setChecked(True)

    def choose_basis_exchange(self) -> None:
        if not self.structure:
            QMessageBox.information(
                self,
                "Open a CIF first",
                "The CIF is needed to determine which element selectors to show.",
            )
            return
        program = self.program.currentData() or "Gaussian"
        elements = sorted(
            {atom.element for atom in self.structure.asymmetric_unit()},
            key=str.casefold,
        )
        require_dkh = (
            program in {"Gaussian", "optgaussian"}
            and self.relativistic.isChecked()
        )
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            available = {
                element: compatible_basis_names(
                    element, program, require_dkh=require_dkh
                )
                for element in elements
            }
        except BasisExchangeError as exc:
            QMessageBox.critical(self, "Basis Set Exchange", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()
        missing = [element for element, names in available.items() if not names]
        if missing:
            QMessageBox.critical(
                self,
                "Basis Set Exchange",
                "No all-electron orbital GTO basis was found for: "
                + ", ".join(missing),
            )
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("Basis Set Exchange - all-electron choices")
        dialog.resize(620, max(260, min(760, 150 + 55 * len(elements))))
        layout = QVBoxLayout(dialog)
        explanation = QLabel(
            "Only orbital GTO bases containing no ECP for the selected element "
            "and supported by the selected program are listed. Choose "
            "independently for each element."
            + (
                " Gaussian DKH is enabled, so this list is restricted to "
                "basis families explicitly published for DKH."
                if require_dkh
                else ""
            )
            + (
                " Crystal23 export assigns neutral-atom CHE shell populations; "
                "you can edit basis_gen.txt afterwards if a deliberately ionic "
                "starting population is required."
                if program == "Crystal14"
                else ""
            )
        )
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        selectors: dict[str, QComboBox] = {}
        preferred = (
            self.cp2k_basis.currentText()
            if program == "CP2K"
            else self.basis.currentText()
        )
        for element in elements:
            selector = QComboBox()
            selector.setMaxVisibleItems(24)
            selector.addItems(available[element])
            initial = common_preferred_basis(
                available[element],
                (preferred, "def2-TZVP", "cc-pVTZ", "6-31G(d,p)", "STO-3G"),
            )
            selector.setCurrentText(initial)
            form.addRow(element, selector)
            selectors[element] = selector
        form_page = QWidget()
        form_page.setLayout(form)
        form_scroll = QScrollArea()
        form_scroll.setWidgetResizable(True)
        form_scroll.setWidget(form_page)
        layout.addWidget(form_scroll, 1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        selections = {
            element: selector.currentText() for element, selector in selectors.items()
        }
        try:
            text, cp2k_map = render_mixed_basis(program, selections)
            target = self.option_path.parent / basis_exchange_output_filename(program)
            target.write_text(text, encoding="utf-8", newline="\n")
        except (BasisExchangeError, OSError) as exc:
            QMessageBox.critical(self, "Basis Set Exchange", str(exc))
            return
        self.basis_definition_path.setText(str(target))
        self.external_basis.setChecked(True)
        self.dkh_basis_confirmed.setChecked(require_dkh)
        if program in {"Gaussian", "optgaussian", "Crystal14"}:
            self._set_combo_text(self.basis, "gen")
            if program == "Crystal14":
                self.crystal_tonto_basis.setEditText("")
                selected_names = {
                    name.casefold(): name for name in selections.values()
                }
                if len(selected_names) == 1:
                    selected_name = next(iter(selected_names.values()))
                    matching_tonto_name = next(
                        (
                            name
                            for name in TONTO_BASIS
                            if name.casefold() == selected_name.casefold()
                        ),
                        "",
                    )
                    if matching_tonto_name:
                        self._set_combo_text(
                            self.crystal_tonto_basis, matching_tonto_name
                        )
                if (
                    self.crystal_density_interface.currentData() == "xml"
                    and not self.crystal_tonto_basis.currentText().strip()
                ):
                    QMessageBox.warning(
                        self,
                        "Matching Tonto basis required",
                        "The selected Crystal23 basis combination has no single "
                        "matching basis in lamaGOET's standard Tonto list. "
                        "Install an exact combined Tonto library entry, then "
                        "enter its name in 'Tonto reference basis for Crystal23 "
                        "HAR' before saving or running the job.",
                    )
        elif program in {"Orca", "optorca"}:
            self._set_combo_text(self.basis, "External")
        elif program == "OCC":
            self._set_combo_text(self.basis, f"./{target.name}")
        elif program == "Tonto":
            self._set_combo_text(self.basis, target.name)
            self.basis_directory.setText(".")
        elif program == "CP2K":
            self.cp2k_basis_file.setText(str(target))
            self._set_combo_text(self.cp2k_basis, next(iter(selections.values())))
            self.saved_options["CP2K_BASIS_MAP"] = cp2k_map
        self.statusBar().showMessage(
            "Created all-electron mixed basis: "
            + ", ".join(
                f"{element}={name}" for element, name in selections.items()
            ),
            15000,
        )


    def choose_options(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open lamaGOET options", str(self.option_path.parent), "Text files (*.txt)",
            options=_dialog_options(),
        )
        if filename:
            self.load_options(filename)

    def choose_cif(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open structure",
            str(Path(self.cif_path.text()).parent if self.cif_path.text() else Path.cwd()),
            "Crystallographic files (*.cif *.pdb);;CIF files (*.cif);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.cif_path.setText(filename)
            self._load_cif_from_field()

            # Reuse is offered only after comparing the generated QC input.


    def choose_hkl(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open reflection file", str(Path.cwd()), "Reflection files (*.hkl);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.hkl_path.setText(filename)

    def choose_initial_adp(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Open precise-coordinate/ADP CIF",
            str(Path.cwd()),
            "CIF files (*.cif);;All files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.initial_adp_path.setText(filename)
            self.initial_adp.setChecked(True)

    def choose_cp2k_basis(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open CP2K basis file", str(Path.cwd()), "CP2K basis files (*)",
            options=_dialog_options(),
        )
        if filename:
            self.cp2k_basis_file.setText(filename)
            self._reload_cp2k_bases()

    def _choose_executable(self, widget: QLineEdit) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self,
            "Select executable",
            str(Path(widget.text()).expanduser().parent if widget.text() else Path.cwd()),
            "All files (*)",
            options=_dialog_options(),
        )
        if filename:
            widget.setText(filename)

    def _choose_directory(self, widget: QLineEdit) -> None:
        directory = QFileDialog.getExistingDirectory(
            self,
            "Select directory",
            str(Path(widget.text()).expanduser() if widget.text() else Path.cwd()),
            options=_dialog_options(),
        )
        if directory:
            widget.setText(directory)

    def kill_job(self) -> None:
        """Terminate the complete local process group or cancel the PBS job."""

        errors: list[str] = []
        if self.local_process and self.local_process.poll() is None:
            try:
                if os.name == "nt":
                    completed = subprocess.run(
                        ["taskkill", "/PID", str(self.local_process.pid), "/T", "/F"],
                        text=True,
                        capture_output=True,
                        check=False,
                    )
                    if completed.returncode:
                        raise OSError(completed.stderr.strip() or completed.stdout.strip())
                else:
                    os.killpg(os.getpgid(self.local_process.pid), signal.SIGTERM)
            except OSError as exc:
                errors.append(f"local job: {exc}")
        if self.cluster_job_id:
            qdel = shutil.which("qdel")
            if not qdel:
                errors.append("PBS job: qdel was not found")
            else:
                completed = subprocess.run(
                    [qdel, self.cluster_job_id],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                if completed.returncode:
                    errors.append(
                        "PBS job: "
                        + (completed.stderr.strip() or completed.stdout.strip())
                    )
                else:
                    self.cluster_job_id = None
        if errors:
            QMessageBox.critical(self, "Could not kill job", "\n".join(errors))
            return
        self.kill_button.setEnabled(False)
        self.statusBar().showMessage("Job termination requested", 10000)

    def _atom_selected(self, atom: DisplayAtom | None) -> None:
        selected = self.viewer.selected_atoms()
        if not selected:
            self.atom_status.setText("No atom selected")
            return
        if len(selected) == 1:
            atom = selected[0]
            x, y, z = atom.fractional
            self.atom_status.setText(
                f"Selected 1: {atom.label} ({atom.element})  "
                f"[{x:.4f}, {y:.4f}, {z:.4f}]"
            )
            return
        if len(selected) == 2:
            left, right = selected
            distance = math.dist(left.cartesian, right.cartesian)
            self.atom_status.setText(
                f"Distance {left.label}–{right.label}: {distance:.4f} Å"
            )
            return

        first, vertex, third = selected
        left_vector = tuple(
            first.cartesian[axis] - vertex.cartesian[axis] for axis in range(3)
        )
        right_vector = tuple(
            third.cartesian[axis] - vertex.cartesian[axis] for axis in range(3)
        )
        left_length = math.sqrt(sum(value * value for value in left_vector))
        right_length = math.sqrt(sum(value * value for value in right_vector))
        if left_length <= 1.0e-12 or right_length <= 1.0e-12:
            self.atom_status.setText(
                f"Angle {first.label}–{vertex.label}–{third.label} "
                f"(vertex {vertex.label}): undefined for coincident atoms"
            )
            return
        cosine = sum(
            left_vector[axis] * right_vector[axis] for axis in range(3)
        ) / (left_length * right_length)
        angle = math.degrees(math.acos(max(-1.0, min(1.0, cosine))))
        self.atom_status.setText(
            f"Angle {first.label}–{vertex.label}–{third.label} "
            f"(vertex {vertex.label}): {angle:.3f}°"
        )

    def _open_disorder_har(self) -> None:
        from .disorder_dialog import DisorderHarDialog
        folder = Path(self.tonto_bin.text().strip()).expanduser().parent / 'experimental'
        dialog = DisorderHarDialog(self, folder)
        dialog.exec()

    def _open_adp_cloud(self) -> None:
        filename, _ = QFileDialog.getOpenFileName(
            self, "Open native displacement model", str(self.options_path.parent) if hasattr(self, "options_path") else "",
            "Tonto displacement model (*.json *.cif);;U-mix archive CIF (*.cif);;Model JSON (*.json)", options=_dialog_options()
        )
        if not filename:
            return
        try:
            from .adp_cloud_dialog import AdpCloudDialog
            dialog = AdpCloudDialog(filename, self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.show()
        except (OSError, ValueError, KeyError, TypeError) as exc:
            QMessageBox.warning(self, "Cannot open displacement cloud", str(exc))

    def _open_residual_cube(self) -> None:
        filename,_=QFileDialog.getOpenFileName(self,'Open residual electron-density cube','',
            'Gaussian cube (*.cube *.cub)',options=_dialog_options())
        if not filename:return
        try:
            from .residual_cube_dialog import ResidualCubeDialog
            dialog=ResidualCubeDialog(filename,self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose);dialog.show()
        except (OSError,ValueError,KeyError,TypeError) as exc:
            QMessageBox.warning(self,'Cannot open residual cube',str(exc))

    def _display_changed(self) -> None:
        self.viewer.show_cell = self.show_cell.isChecked()
        self.viewer.show_labels = self.show_labels.isChecked()
        self.viewer.projection_mode = self.projection_mode.currentData()
        self.viewer.depth_cueing = self.depth_cueing.isChecked()
        self.viewer.show_ellipsoids = self.show_ellipsoids.isChecked()
        self.viewer.ellipsoid_probability = float(
            self.ellipsoid_probability.value()
        )
        enabled = self.show_ellipsoids.isChecked()
        self.ellipsoid_probability_label.setEnabled(enabled)
        self.ellipsoid_probability.setEnabled(enabled)
        self.viewer.update()


#: Drawn by Lorraine Andrade Malaspina for the 2024 workshop notes: lamaGOET
#: takes wavefunctions from any of the quantum-chemistry programs and feeds
#: them to Tonto.
SPLASH_IMAGE = "lamaGOET_splash.png"

#: The lamaGOET logo, used as the window and application icon.
LOGO_IMAGE = "llama.png"

# Linux/Wayland application ID. WSLg uses this to associate a Python-launched
# window with lamagoet.desktop. Without it Windows sees "python3" and displays
# the generic Linux penguin instead of the lamaGOET icon.
DESKTOP_FILE_NAME = "lamagoet"



def _application_icon() -> QIcon:
    """The lamaGOET logo, or an empty icon if it is missing.

    Without this the interface appears as a generic Python process in the
    macOS Dock and in the task switcher, which makes it hard to find among
    other windows.
    """

    image = Path(__file__).resolve().parents[1] / LOGO_IMAGE
    return QIcon(str(image)) if image.is_file() else QIcon()


def _show_splash() -> QSplashScreen | None:
    """Put the lamaGOET drawing on screen while the window is built.

    Startup is not instant: the interface hunts for Tonto and its basis sets,
    then builds six tabs and roughly 170 controls. Returns None when there is
    nothing to show it on, or when the caller has asked for no splash.
    """

    if os.environ.get("LAMAGOET_NO_SPLASH", "").strip().lower() in {"1", "true", "yes"}:
        return None
    if QApplication.platformName() == "offscreen":
        return None

    image = Path(__file__).resolve().parents[1] / SPLASH_IMAGE
    if not image.is_file():
        return None
    pixmap = QPixmap(str(image))
    if pixmap.isNull():
        return None

    screen = QGuiApplication.primaryScreen()
    if screen is not None:
        limit = int(screen.availableGeometry().width() * 0.45)
        if pixmap.width() > limit:
            pixmap = pixmap.scaledToWidth(
                limit, Qt.TransformationMode.SmoothTransformation
            )

    splash = QSplashScreen(pixmap)
    splash.showMessage(
        "lamaGOET — Hirshfeld atom refinement",
        Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter,
    )
    splash.show()
    QApplication.processEvents()
    return splash


def run(
    option_path: str | Path = "job_options.txt",
    *,
    submission_mode: str = "local",
) -> int:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("lamaGOET")
    app.setDesktopFileName(DESKTOP_FILE_NAME)
    app.setWindowIcon(_application_icon())
    splash = _show_splash()
    window = MainWindow(option_path, submission_mode=submission_mode)
    window.show()
    if splash is not None:
        splash.finish(window)
    return app.exec()
