"""Read-only signed residual-density cube surfaces with explicit scalar units."""
from pathlib import Path
import numpy as np
from PySide6.QtCore import QObject,QRunnable,QThreadPool,Signal,Slot
from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QDoubleSpinBox,QCheckBox,QPushButton
from .cube_grid import read_cube,ELEMENTS,BOHR
from .crystal import DisplayAtom
from .viewer import StructureView

class _Signals(QObject):
    finished=Signal(object)
    failed=Signal(str)

class _SurfaceTask(QRunnable):
    def __init__(self,cube,level,units):
        super().__init__();self.cube=cube;self.level=level;self.units=units;self.signals=_Signals()
    def run(self):
        try:self.signals.finished.emit(self.cube.surfaces(self.level,self.units))
        except Exception as exc:self.signals.failed.emit(str(exc))

class ResidualCubeDialog(QDialog):
    def __init__(self,path,parent=None):
        super().__init__(parent);self.setWindowTitle('Residual density cube — signed isosurfaces');self.resize(1000,800)
        self.cube=read_cube(path)
        if self.cube.field_kind=='probability_density':
            raise ValueError('This is a displacement-probability cube, not a residual electron-density cube')
        self.meshes=[];layout=QVBoxLayout(self)
        source=QLabel(str(Path(path))+'\nCube coordinates and atoms are used as supplied; no alignment to another CIF is assumed.');source.setWordWrap(True);layout.addWidget(source)
        row=QHBoxLayout();row.addWidget(QLabel('Input density values:'))
        self.units=QComboBox();self.units.addItem('Choose scalar units (not inferred from coordinates)',None)
        self.units.addItem('e / Bohr³','bohr^-3');self.units.addItem('e / Å³','angstrom^-3')
        if self.cube.value_units!='unspecified':self.units.setCurrentIndex(self.units.findData(self.cube.value_units));self.units.setEnabled(False)
        row.addWidget(self.units);row.addWidget(QLabel('± isovalue (e / Å³):'))
        self.isovalue=QDoubleSpinBox();self.isovalue.setDecimals(5);self.isovalue.setRange(.00001,10000);self.isovalue.setValue(.2);self.isovalue.setSingleStep(.05);row.addWidget(self.isovalue)
        self.apply=QPushButton('Update surfaces');self.apply.clicked.connect(self.rebuild);row.addWidget(self.apply);layout.addLayout(row)
        self.extrema=QLabel()
        self.extrema.setWordWrap(True)
        layout.addWidget(self.extrema)
        self._range=(float(self.cube.values.min()),float(self.cube.values.max()))
        self.units.currentIndexChanged.connect(self._show_range)
        self._show_range()
        row=QHBoxLayout();self.positive=QCheckBox('Positive — green');self.negative=QCheckBox('Negative — red')
        for box in (self.positive,self.negative):box.setChecked(True);box.toggled.connect(self._show_meshes);row.addWidget(box)
        self.labels=QCheckBox('Atom labels');self.labels.setChecked(True)
        self.labels.setToolTip('Cube files do not carry CIF labels: displayed labels are element + cube atom order.')
        row.addWidget(self.labels);layout.addLayout(row)
        self.status=QLabel('Select the density units, then Update surfaces.');self.status.setWordWrap(True);layout.addWidget(self.status)
        self.viewer=StructureView();self.viewer.show_cell=False;self.viewer.wireframe_atoms=True;self.viewer.show_labels=True
        self.viewer.setToolTip('Wheel: zoom • left drag: rotate • right/middle drag: pan. Display only; the density grid is unchanged.')
        zoom_row=QHBoxLayout()
        for label,slot in (('Zoom out −',self._zoom_out),('Zoom in +',self._zoom_in)):
            button=QPushButton(label);button.clicked.connect(slot);zoom_row.addWidget(button)
        reset=QPushButton('Fit view');reset.clicked.connect(self.viewer.reset_framing);zoom_row.addWidget(reset);layout.addLayout(zoom_row)
        self.labels.toggled.connect(self._labels_changed)
        atoms=[DisplayAtom(ELEMENTS[z]+str(i+1),ELEMENTS[z],(0,0,0),tuple(p),i,0,occupancy=1)
               for i,(z,_,p) in enumerate(self.cube.atoms)]
        self.viewer.set_structure(None,atoms);layout.addWidget(self.viewer,1)
        if self.cube.value_units!='unspecified':self.rebuild()
    @Slot()
    def _show_range(self):
        units=self.units.currentData()
        scale=1/BOHR**3 if units=='bohr^-3' else 1
        low,high=self._range
        suffix='e/Å³' if units else 'raw values — select density units above'
        self.extrema.setText(f'Full cube   •   Minimum: {low*scale:.8g}   •   Maximum: {high*scale:.8g}   ({suffix})')

    @Slot()
    def _zoom_in(self):self.viewer.zoom_by(1.25)
    @Slot()
    def _zoom_out(self):self.viewer.zoom_by(1/1.25)
    def _labels_changed(self,value):self.viewer.show_labels=value;self.viewer.update()
    def _show_meshes(self):
        self.viewer.set_scalar_meshes([(v,f,'#31ba68' if sign==1 else '#e74755') for sign,v,f in self.meshes
            if (self.positive.isChecked() if sign==1 else self.negative.isChecked())])
    def rebuild(self):
        units=self.units.currentData()
        if units is None:self.status.setText('Scalar units must be explicitly selected. Coordinate units do not determine density units.');return
        self.meshes=[];self.viewer.set_scalar_meshes([])
        self.apply.setEnabled(False);self.isovalue.setEnabled(False);self.units.setEnabled(False)
        self.status.setText('Extracting signed surfaces from the supplied grid (no resampling or density renormalization)…')
        self.worker=_SurfaceTask(self.cube,self.isovalue.value(),units)
        self.worker.signals.finished.connect(self._completed);self.worker.signals.failed.connect(self._failed)
        QThreadPool.globalInstance().start(self.worker)
    def _enable(self):
        self.apply.setEnabled(True);self.isovalue.setEnabled(True);self.units.setEnabled(self.cube.value_units=='unspecified')
    def _completed(self,meshes):
        self.meshes=meshes;self._show_meshes();self._enable()
        present=', '.join('positive' if s==1 else 'negative' for s,_,_ in meshes) or 'none at this level'
        self.status.setText(f'Isovalue ±{self.isovalue.value():g} e/Å³; surfaces: {present}. Source grid {self.cube.values.shape}. No spatial-resolution convergence is implied by viewing a supplied cube.')
    def _failed(self,message):
        self.meshes=[];self.viewer.set_scalar_meshes([]);self._enable();self.status.setText('Residual surfaces NOT displayed: '+message)
