"""Target-only positive ADP starts; no bond, ratio or shared-phase input."""
import json
from PySide6.QtWidgets import (QWidget, QFormLayout, QLineEdit, QComboBox, QCheckBox, QLabel,
                              QTableWidget, QTableWidgetItem, QHeaderView, QPushButton, QHBoxLayout)
from .positive_options import DEFAULTS, configuration, target_labels

class PositiveControls(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.model='shared_u_mixture';self.form=QFormLayout(self);self.fields={}
        self.targets=QTableWidget(0,1)
        self.targets.setHorizontalHeaderLabels(['Independent target atom label'])
        self.targets.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.targets.setMinimumHeight(115);self.targets.setMaximumHeight(190)
        self.form.addRow('Targets (one distribution per atom; no bond or pivot)',self.targets)
        buttons=QWidget();layout=QHBoxLayout(buttons);layout.setContentsMargins(0,0,0,0)
        self.add_button=QPushButton('Add target');self.remove_button=QPushButton('Remove selected targets')
        layout.addWidget(self.add_button);layout.addWidget(self.remove_button);self.form.addRow(buttons)
        self.add_button.clicked.connect(lambda:self.add_target())
        self.remove_button.clicked.connect(self.remove_targets)
        self.advanced=QCheckBox('Edit starting values (free parameters, not restraints)')
        self.form.addRow(self.advanced)
        self.auto=QCheckBox('Start along largest principal axis of local U')
        self.auto.setChecked(True);self.form.addRow(self.auto)
        self.periodic = False
        self.site_start = QCheckBox('Avoid symmetry-aligned automatic starts at special sites')
        self.site_start.setChecked(True)
        self.site_start.setToolTip('First fit only. Explicit mixture vectors and nonzero orientation vectors are always retained.')
        self.form.addRow(self.site_start)
        self.dimensions=QComboBox()
        self.dimensions.addItem('Two independent axes + 3D Gaussian broadening','2')
        self.dimensions.addItem('Three independent axes + 3D Gaussian broadening','3')
        self.dimensions.setCurrentIndex(1);self.form.addRow('Independent-phase dimensions',self.dimensions)
        labels={'MIXTURE_POPULATION':'Starting population w',
                'MIXTURE_INITIAL_SEPARATION':'Automatic starting separation length (Å)',
                'MIXTURE_SEPARATION':'Explicit starting separation vector (Å)',
                'OVERTONE_ORIENTATION':'Starting 3D orientation vector (rad)'}
        for dim in (2,3):
            labels.update({f'OVERTONE_AMPLITUDES_{dim}D':f'{dim}D starting fundamental amplitudes (Å)',
                           f'OVERTONE_COEFFICIENTS_{dim}D':f'{dim}D starting signed overtones (Å)',
                           f'OVERTONE_ENABLED_{dim}D':f'{dim}D refine overtones (true/false per axis)'})
        for key,label in labels.items():
            self.fields[key]=QLineEdit(DEFAULTS[key]);self.form.addRow(label,self.fields[key])
        self.note=QLabel();self.note.setWordWrap(True);self.form.addRow(self.note)
        self.advanced.toggled.connect(self._changed);self.auto.toggled.connect(self._changed)
        self.dimensions.currentIndexChanged.connect(self._changed);self._changed()
    def set_model(self,model, *, periodic=False):
        self.periodic=periodic
        self.model=model;self._changed()
    def add_target(self,label=''):
        if self.targets.rowCount()>=64:return
        row=self.targets.rowCount();self.targets.insertRow(row)
        self.targets.setItem(row,0,QTableWidgetItem(label));self.targets.setCurrentCell(row,0)
    def remove_targets(self):
        for row in sorted({i.row() for i in self.targets.selectedIndexes()},reverse=True):self.targets.removeRow(row)
    def _changed(self):
        mixture=self.model=='shared_u_mixture';advanced=self.advanced.isChecked()
        self.form.setRowVisible(self.auto,mixture and advanced)
        self.form.setRowVisible(self.site_start,self.periodic and advanced and (not mixture or self.auto.isChecked()))
        self.form.setRowVisible(self.dimensions,not mixture)
        for key,field in self.fields.items():
            visible=False
            if advanced and key.startswith('MIXTURE_') and mixture:
                visible=key!='MIXTURE_SEPARATION' or not self.auto.isChecked()
                if key=='MIXTURE_INITIAL_SEPARATION':visible=self.auto.isChecked()
            if advanced and key.startswith('OVERTONE_') and not mixture:
                visible=key.endswith(self.dimensions.currentData()+'D') or key=='OVERTONE_ORIENTATION'
            self.form.setRowVisible(field,visible)
        self.note.setText(
            'Two Gaussians share one local U and a refined mean; four shape parameters plus six local U terms at a general site. '
            'The automatic direction is only a numerical start; separation and population refine freely. '
            'Population can be weak or branch-dependent, not a measured microscopic occupancy.'
            if mixture else
            'Independent phases on different axes; a fundamental and enabled second harmonic on each axis. '
            'The default one-overtone 3D choice has seven shape parameters plus six local U terms. '
            'No frequency ratio or inter-axis phase is fitted. Boundary solutions have nonregular uncertainties; this remains experimental.'
        )
        self.note.setText(self.note.text()+' Each table row has its own shape parameters. Starting values below apply to every row; '
                          'the structural fit, intensity scale and covariance are joint. Saved angular-model targets are separate.')
        if self.periodic:
            self.note.setText(self.note.text()+' Special sites can use an oblique numerical start. Inversion symmetry removes all odd moments.')
    def load(self,options):
        o=DEFAULTS|options
        self.targets.setRowCount(0)
        for label in target_labels(options):self.add_target(label)
        self.auto.setChecked(str(o['MIXTURE_AUTO_DIRECTION']).lower()=='true')
        # Preserve the exact initialization of already active saved jobs.
        self.site_start.setChecked(str(o.get('POSITIVE_SITE_START',o.get('CURVED_MODEL','off')=='off')).lower()=='true')
        dim=str(o['OVERTONE_DIMENSIONS'])
        if dim not in {'2','3'}:raise ValueError('Invalid saved independent-phase dimension')
        self.dimensions.setCurrentIndex(self.dimensions.findData(dim))
        for key,field in self.fields.items():field.setText(str(o[key]))
        self._changed()
    def values(self):
        return {**{key:field.text().strip() for key,field in self.fields.items()},
                'POSITIVE_TARGETS':json.dumps([self.targets.item(row,0).text().strip() for row in range(self.targets.rowCount())]),
                'POSITIVE_TARGET':'',
                'POSITIVE_SITE_START':str(self.site_start.isChecked()).lower(),
                'MIXTURE_AUTO_DIRECTION':str(self.auto.isChecked()).lower(),
                'OVERTONE_DIMENSIONS':self.dimensions.currentData()}
    def configuration(self):
        return configuration(self.values()|{'CURVED_MODEL':self.model})
