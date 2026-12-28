"""Read-only displacement-model viewer; no refinement settings are changed."""
from pathlib import Path
import math
import numpy as np
from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot, Qt
from PySide6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QSpinBox, QComboBox, QCheckBox, QPushButton, QFileDialog, QMessageBox
from .adp_cloud import CloudModel, model_paths
from .crystal import Cell, DisplayAtom
from .viewer import StructureView


class _Signals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class _BuildMesh(QRunnable):
    def __init__(self, model, probability):
        super().__init__()
        self.model, self.probability = model, probability
        self.signals = _Signals()

    def run(self):
        try:
            self.signals.finished.emit(self.model.surface(self.probability))
        except Exception as exc:
            self.signals.failed.emit(str(exc))


class AdpCloudDialog(QDialog):
    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Multi-harmonic angular ADP - probability cloud")
        self.resize(900, 760)
        self.model_files = model_paths(path)
        self.model = CloudModel.read(self.model_files[0][1], self.model_files[0][0])
        self._model_title()
        if self.model.data['target_label'] != self.model_files[0][0]:
            raise ValueError("Joint manifest and model atom identities disagree")
        self.mesh = None
        self._building = False
        self._valid_target = True
        self._cloud_status = ""
        layout = QVBoxLayout(self)
        self.target_selector = QComboBox()
        for label, filename in self.model_files:
            self.target_selector.addItem(label, str(filename))
        self.target_selector.setVisible(len(self.model_files) > 1)
        self.target_selector.currentIndexChanged.connect(self._target_changed)
        layout.addWidget(self.target_selector)
        self.source = QLabel(f"{self.model_files[0][1]}\nModel: {self.model.data['model']} — status: {self.model.data.get('fit_status', 'unknown')}")
        self.source.setWordWrap(True)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.source)
        row = QHBoxLayout()
        self.mode = QComboBox()
        self.mode.addItems(["Total displacement probability cloud", "Equivalent ellipsoid — total U",
                            "Model only — no local Gaussian", "Local Gaussian ellipsoid only"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        row.addWidget(self.mode)
        row.addWidget(QLabel("Enclosed probability"))
        self.probability = QSpinBox();self.probability.setRange(1, 99);self.probability.setValue(50);self.probability.setSuffix("%")
        self.probability.valueChanged.connect(self.rebuild)
        row.addWidget(self.probability)
        self.focus_target = QCheckBox("Focus target")
        self._framing_chosen = False
        self.focus_target.setToolTip("Centre on the selected atom at a common scale for comparing all views.")
        self.focus_target.toggled.connect(self._focus_changed)
        row.addWidget(self.focus_target)
        layout.addLayout(row)
        self.local_view = QCheckBox("Local environment within 4 Å of the modelled atom")
        self.local_view.setChecked(False);self.local_view.toggled.connect(self._set_structure)
        self.local_view.setToolTip('Unchecked: all asymmetric-unit atoms supplied by the native model, without changing their representatives. Checked: local4Å subset. Missing atoms are never borrowed from another job.')
        layout.addWidget(self.local_view)
        row=QHBoxLayout()
        self.wireframe=QCheckBox('Wireframe atom/bond context (all supplied asymmetric-unit atoms)')
        self.wireframe.setChecked(True);self.wireframe.toggled.connect(self._context_style)
        row.addWidget(self.wireframe)
        self.export_cube=QPushButton('Export probability cube…');self.export_cube.clicked.connect(self._export_cube)
        row.addWidget(self.export_cube);layout.addLayout(row)
        self.status = QLabel();self.status.setWordWrap(True);layout.addWidget(self.status)
        self.moment = QLabel()
        self.moment.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.moment.setWordWrap(True)
        layout.addWidget(self.moment)
        self.viewer = StructureView();self.viewer.show_labels = True;self.viewer.show_ellipsoids = True;self.viewer.show_cell = False
        self.viewer.wireframe_atoms=True
        self.viewer.ellipsoid_only_labels={self.model.data['target_label']}
        zoom_row = QHBoxLayout()
        self.zoom_out = QPushButton('Zoom out −')
        self.zoom_in = QPushButton('Zoom in +')
        self.zoom_reset = QPushButton('Fit view')
        # Bound QObject slots avoid a Python closure retaining the dialog
        # through its own child button until after QApplication teardown.
        self.zoom_out.clicked.connect(self._zoom_out)
        self.zoom_in.clicked.connect(self._zoom_in)
        self.zoom_reset.clicked.connect(self.viewer.reset_framing)
        for button in (self.zoom_out, self.zoom_in, self.zoom_reset): zoom_row.addWidget(button)
        zoom_row.addWidget(QLabel('Mouse wheel: zoom; left drag: rotate; right drag: pan'))
        layout.addLayout(zoom_row)
        layout.addWidget(self.viewer, 1)
        self._set_structure()
        self.rebuild()

    @Slot()
    def _zoom_in(self):
        self.viewer.zoom_by(1.25)

    @Slot()
    def _zoom_out(self):
        self.viewer.zoom_by(1/1.25)

    def _context_style(self):
        self.viewer.wireframe_atoms=self.wireframe.isChecked()
        self.viewer.ellipsoid_only_labels={self.model.data['target_label']} if self.wireframe.isChecked() else None
        self.viewer.update()

    def _export_cube(self):
        if self.mesh is None or self.mode.currentIndex() != 0:return
        filename,_=QFileDialog.getSaveFileName(self,'Export normalized displacement probability (not electron density)',
            self.model.data['target_label']+'.probability.cube','Gaussian cube (*.cube *.cub)')
        if not filename:return
        try:
            from .cube_grid import write_probability_cube
            result=write_probability_cube(filename,self.model)
            self.status.setText(self.status.text()+f" Exported probability cube: {result['path']}; integral {result['integral']:.8f}. Coordinates Bohr, probability/Bohr³.")
        except (OSError,ValueError) as exc:
            QMessageBox.warning(self,'Probability cube not exported',str(exc))

    def _target_changed(self, index):
        try:
            label, path = self.model_files[index]
            model = CloudModel.read(path, label)
            if model.data['target_label'] != label:
                raise ValueError("Joint manifest and model atom identities disagree")
            self.model = model
            self._valid_target = True
            self.viewer.ellipsoid_only_labels={model.data['target_label']} if self.wireframe.isChecked() else None
            self._model_title()
            self.mesh = None;self.viewer.probability_meshes.clear()
            self.source.setText(f"{path}\nModel: {model.data['model']} — status: {model.data.get('fit_status', 'unknown')}")
            self._set_structure()
            self.rebuild()
        except (ValueError, OSError, KeyError) as exc:
            self._valid_target = False
            self.mode.setEnabled(False)
            self.export_cube.setEnabled(False)
            self.probability.setEnabled(False)
            self.viewer.motion_support = None
            self.moment.clear()
            self.source.setText(str(path))
            self.mesh = None;self.viewer.probability_meshes.clear();self.viewer.setVisible(False)
            self.status.setText(f"Cannot load selected angular target: {exc}")

    def _model_title(self):
        title = {'tonto.shared-u-mixture-adp': 'Shared-U two-Gaussian ADP',
                 'tonto.independent-overtone-adp': 'Independent-axis overtone ADP',
                 'tonto.lissajous-adp': 'Shared-phase Lissajous ADP'}.get(
                     self.model.data['schema'], 'Multi-harmonic angular ADP')
        self.setWindowTitle(title + ' - probability cloud')

    def _set_structure(self, *, refit=True):
        if not self._valid_target:
            return
        vectors = self.model.direct.T
        lengths = np.linalg.norm(vectors, axis=1)
        angles = [math.degrees(math.acos(np.clip(np.dot(vectors[i], vectors[j]) / (lengths[i] * lengths[j]), -1, 1)))
                  for i, j in ((1, 2), (0, 2), (0, 1))]
        cell = Cell(*lengths, *angles, tuple(map(tuple, vectors)))
        atoms = []
        for i, a in enumerate(self.model.data["atoms"]):
            if self.local_view.isChecked() and np.linalg.norm(np.asarray(a["mean_cartesian"]) - self.model.mean) > 4:
                continue
            u = np.asarray(a["total_covariance"])
            if a["label"] == self.model.data["target_label"]:
                u = self.model.local_u if self.mode.currentIndex() == 3 else self.model.total_u
            six = tuple(u[r, c] for r, c in ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)))
            atoms.append(DisplayAtom(a["label"], a["element"], tuple(a["fractional"]), tuple(a["mean_cartesian"]),
                                     i, 0, occupancy=a["occupancy"], u_iso=float(np.trace(u) / 3), u_cartesian=six))
        self.viewer.set_structure(cell, atoms, refit=refit)
        if self.mesh is not None:
            self.viewer.set_probability_mesh(self.model.data["target_label"], self.mesh.vertices, self.mesh.faces)
        self._show_mode()

    def _focus_changed(self):
        self._framing_chosen = True
        self.viewer.reset_framing()
        self._apply_focus()

    def _apply_focus(self):
        if self.focus_target.isChecked():
            self.viewer.projection_mode = "orthographic"
            radius = max(np.linalg.norm(self.model.motion.offsets, axis=1).max(),
                         2 * math.sqrt(np.linalg.eigvalsh(self.model.total_u)[-1]))
            self.viewer.target_frame = (tuple(self.model.mean), float(radius) * 1.15)
        else:
            self.viewer.projection_mode = "perspective"
            self.viewer.target_frame = None
        self.viewer.update()

    def _mode_changed(self):
        if self.mode.currentIndex() == 2 and not self._framing_chosen:
            self.focus_target.setChecked(True)
        self._set_structure(refit=False)
        if self.mode.currentIndex() == 0 and self.mesh is None and not self._building:
            self.rebuild()

    def _show_mode(self):
        if not self._valid_target:
            return
        mode = self.mode.currentIndex()
        target = self.model.data["target_label"]
        motion = self.model.motion
        self.viewer.motion_support = (target, motion) if mode == 2 else None
        self.viewer.show_probability_clouds = mode == 0 and self.mesh is not None
        self.viewer.ellipsoid_probability = float(self.probability.value())
        self.export_cube.setEnabled(self.viewer.show_probability_clouds)
        self.mode.setEnabled(True)
        self.probability.setEnabled(mode != 2 and not self._building)
        visible = mode != 0 or self.mesh is not None
        self.viewer.setEnabled(visible)
        self.viewer.setVisible(visible)
        self._apply_focus()
        u = (self.model.total_u, self.model.total_u, motion.covariance, self.model.local_u)[mode]
        component = ("total", "total", "model", "local")[mode]
        values = ", ".join(f"{u[i,j]:.6g}" for i,j in ((0,0),(1,1),(2,2),(0,1),(0,2),(1,2)))
        self.moment.setText(f"{target} · Cartesian U ({component}), Å² [11, 22, 33, 12, 13, 23]: {values}"
                            f"   ·   RMS displacement: {math.sqrt(np.trace(u)):.5f} Å")
        if mode == 2:
            if not np.any(motion.offsets):
                text = "Zero model displacement: all weight lies at the mean."
            elif motion.discrete:
                text = (f"{len(motion.offsets)} component centres after site symmetry. "
                        "Marker area represents weight, not atomic size.")
            else:
                text = ("Sampled model displacements after site symmetry. Brighter pixels carry more "
                        "projected weight (log scale), not a 3D probability density.")
            self.status.setText(text + " Cyan cross: atomic mean. No Gaussian broadening.")
        elif mode == 0:
            self.status.setText(self._cloud_status)
        elif mode == 1:
            self.status.setText("Total U = local Gaussian U + model covariance. Ellipsoid of equal second moment only.")
        else:
            self.status.setText("Local Gaussian U only. The additional model displacement is excluded.")

    def rebuild(self):
        if self._building or not self._valid_target:
            return
        # Do not display the preceding percentage's cloud under a new label.
        self.mesh = None;self.viewer.probability_meshes.clear()
        if self.mode.currentIndex() != 0:
            self._show_mode()
            return
        self.target_selector.setEnabled(False)
        self._building = True
        self._cloud_status = "Computing the normalized distribution and checking grid convergence…"
        self._show_mode()
        self.worker = _BuildMesh(self.model, self.probability.value() / 100)
        self.worker.signals.finished.connect(self._completed)
        self.worker.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(self.worker)

    def _completed(self, mesh):
        self._building = False
        self.target_selector.setEnabled(True)
        self.mesh = mesh
        self.viewer.set_probability_mesh(self.model.data["target_label"], mesh.vertices, mesh.faces)
        self._cloud_status = (f"Actual cloud: {100 * mesh.enclosed_mass:.2f}% enclosed; grid integral {mesh.integrated_mass:.6f}; "
                            f"{mesh.grid_size}³ grid. Surface level {mesh.level:.5g} Å⁻³. "
                            "The equivalent ellipsoid shows only the second moment, not this complete distribution.")
        if mesh.quadrature_relative_change is not None:
            self._cloud_status += f" N/2N phase-quadrature change: {mesh.quadrature_relative_change:.3g} of the surface level."
        if mesh.display_phase_order is not None:
            self._cloud_status += f" Automatic display phase order: {mesh.display_phase_order}; fitted parameters unchanged."
        self._show_mode()

    def _failed(self, message):
        self._building = False
        self.target_selector.setEnabled(True)
        self._cloud_status = "Cloud NOT displayed: " + message
        self.mesh = None
        self.viewer.probability_meshes.clear()
        # Never leave a substitute ellipsoid on screen after a failed PDF.
        # Only an explicitly selected unbroadened measure is independent of
        # the grid under construction.
        if self.mode.currentIndex() != 2:
            previous = self.mode.blockSignals(True)
            self.mode.setCurrentIndex(0)
            self.mode.blockSignals(previous)
        self._show_mode()
