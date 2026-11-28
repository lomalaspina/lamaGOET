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
        self.model = CloudModel.read(self.model_files[0][1])
        self._model_title()
        if self.model.data['target_label'] != self.model_files[0][0]:
            raise ValueError("Joint manifest and model atom identities disagree")
        self.mesh = None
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
        self.mode.addItems(["Actual displacement probability cloud", "Equivalent second-moment ellipsoid"])
        self.mode.currentIndexChanged.connect(self._mode_changed)
        row.addWidget(self.mode)
        row.addWidget(QLabel("Enclosed probability"))
        self.probability = QSpinBox();self.probability.setRange(1, 99);self.probability.setValue(50);self.probability.setSuffix("%")
        self.probability.valueChanged.connect(self.rebuild)
        row.addWidget(self.probability);layout.addLayout(row)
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
        if self.mesh is None:return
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
            model = CloudModel.read(path)
            if model.data['target_label'] != label:
                raise ValueError("Joint manifest and model atom identities disagree")
            self.model = model
            self.viewer.ellipsoid_only_labels={model.data['target_label']} if self.wireframe.isChecked() else None
            self._model_title()
            self.mesh = None;self.viewer.probability_meshes.clear()
            self.source.setText(f"{path}\nModel: {model.data['model']} — status: {model.data.get('fit_status', 'unknown')}")
            self._set_structure();self.rebuild()
        except (ValueError, OSError, KeyError) as exc:
            self.mesh = None;self.viewer.probability_meshes.clear();self.viewer.setVisible(False)
            self.status.setText(f"Cannot load selected angular target: {exc}")

    def _model_title(self):
        title = {'tonto.shared-u-mixture-adp': 'Shared-U two-Gaussian ADP',
                 'tonto.independent-overtone-adp': 'Independent-axis overtone ADP',
                 'tonto.lissajous-adp': 'Shared-phase Lissajous ADP'}.get(
                     self.model.data['schema'], 'Multi-harmonic angular ADP')
        self.setWindowTitle(title + ' - probability cloud')

    def _set_structure(self):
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
            six = tuple(u[r, c] for r, c in ((0, 0), (1, 1), (2, 2), (0, 1), (0, 2), (1, 2)))
            atoms.append(DisplayAtom(a["label"], a["element"], tuple(a["fractional"]), tuple(a["mean_cartesian"]),
                                     i, 0, occupancy=a["occupancy"], u_iso=float(np.trace(u) / 3), u_cartesian=six))
        self.viewer.set_structure(cell, atoms)
        self.viewer.show_probability_clouds = True
        if self.mesh is not None:
            self.viewer.set_probability_mesh(self.model.data["target_label"], self.mesh.vertices, self.mesh.faces)
            self._mode_changed()

    def _mode_changed(self):
        self.viewer.show_probability_clouds = self.mode.currentIndex() == 0 and self.mesh is not None
        self.viewer.ellipsoid_probability = float(self.probability.value())
        self.viewer.update()

    def rebuild(self):
        self.export_cube.setEnabled(False)
        self.target_selector.setEnabled(False)
        self.probability.setEnabled(False);self.mode.setEnabled(False)
        # Do not display the preceding percentage's cloud under a new label.
        self.mesh = None;self.viewer.probability_meshes.clear()
        self.viewer.setEnabled(False)
        self.viewer.setVisible(False)
        self.status.setText("Computing the normalized distribution and checking grid convergence…")
        self.worker = _BuildMesh(self.model, self.probability.value() / 100)
        self.worker.signals.finished.connect(self._completed)
        self.worker.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(self.worker)

    def _completed(self, mesh):
        self.target_selector.setEnabled(True)
        self.mesh = mesh
        self.viewer.set_probability_mesh(self.model.data["target_label"], mesh.vertices, mesh.faces)
        self.status.setText(f"Actual cloud: {100 * mesh.enclosed_mass:.2f}% enclosed; grid integral {mesh.integrated_mass:.6f}; "
                            f"{mesh.grid_size}³ grid. Surface level {mesh.level:.5g} Å⁻³. "
                            "The equivalent ellipsoid shows only the second moment, not this complete distribution.")
        if mesh.quadrature_relative_change is not None:
            self.status.setText(self.status.text()+f" N/2N phase-quadrature change: {mesh.quadrature_relative_change:.3g} of the surface level.")
        if mesh.display_phase_order is not None:
            self.status.setText(self.status.text()+f" Automatic display phase order: {mesh.display_phase_order}; fitted parameters unchanged.")
        self.export_cube.setEnabled(True)
        self.probability.setEnabled(True);self.mode.setEnabled(True);self.viewer.setEnabled(True)
        self.viewer.setVisible(True)
        self._mode_changed()

    def _failed(self, message):
        self.export_cube.setEnabled(False)
        self.target_selector.setEnabled(True)
        self.status.setText("Cloud NOT displayed: " + message)
        self.probability.setEnabled(True)
        self.mesh = None;self.viewer.probability_meshes.clear();self.viewer.setEnabled(False)
        self.viewer.setVisible(False)
        # Keep the view disabled: no misleading ellipsoid fallback.
