"""Dimension-specific settings; no bond input or silent phase/randomness change."""
import json
from PySide6.QtWidgets import (QWidget, QFormLayout, QComboBox, QLineEdit, QLabel,
                               QTableWidget, QTableWidgetItem, QHeaderView, QPushButton, QHBoxLayout)
from .lissajous_options import DEFAULTS, configuration, target_labels


class LissajousControls(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.form = QFormLayout(self)
        self.dimensions = QComboBox()
        self.dimensions.addItem('2D trajectory + 3D Gaussian broadening', '2')
        self.dimensions.addItem('3D trajectory + 3D Gaussian broadening', '3')
        self.form.addRow('Lissajous dimensions', self.dimensions)
        self.fields = {}
        self.targets = QTableWidget(0, 1)
        self.targets.setHorizontalHeaderLabels(['Independent target atom label'])
        self.targets.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.targets.setMinimumHeight(115)
        self.targets.setMaximumHeight(190)
        self.form.addRow('Lissajous targets (no bond or pivot)', self.targets)
        buttons = QHBoxLayout()
        self.add_button = QPushButton('Add target')
        self.remove_button = QPushButton('Remove selected targets')
        buttons.addWidget(self.add_button)
        buttons.addWidget(self.remove_button)
        self.form.addRow(buttons)
        self.add_button.clicked.connect(lambda: self.add_target())
        self.remove_button.clicked.connect(self.remove_targets)
        for dim in (2, 3):
            for suffix, label in (
                    ('RATIO', 'Discrete winding ratio (not frequencies)'),
                    ('AMPLITUDES', 'Starting amplitudes (Å)'),
                    ('PHASES', 'Starting phase differences (rad)')):
                key = f'LISSAJOUS_{suffix}_{dim}D'
                field = QLineEdit(DEFAULTS[key]); self.fields[key] = field
                self.form.addRow(f'{dim}D — {label}', field)
        self.fields['LISSAJOUS_ORIENTATION'] = QLineEdit(DEFAULTS['LISSAJOUS_ORIENTATION'])
        self.form.addRow('Starting 3D orientation vector (rad)', self.fields['LISSAJOUS_ORIENTATION'])
        self.note = QLabel('')
        self.note.setWordWrap(True); self.form.addRow(self.note)
        self.dimensions.currentIndexChanged.connect(self._changed)
        self._changed()

    def add_target(self, label=''):
        row = self.targets.rowCount()
        if row >= 64:
            return
        self.targets.insertRow(row)
        item = QTableWidgetItem(label)
        self.targets.setItem(row, 0, item)
        self.targets.setCurrentItem(item)
        self.add_button.setEnabled(row < 63)

    def remove_targets(self):
        for row in sorted({i.row() for i in self.targets.selectedIndexes()}, reverse=True):
            self.targets.removeRow(row)
        self.add_button.setEnabled(self.targets.rowCount() < 64)

    def _changed(self):
        dim = self.dimensions.currentData()
        for key, field in self.fields.items():
            visible = key.endswith(dim+'D') or key.endswith('ORIENTATION')
            field.setVisible(visible); self.form.labelForField(field).setVisible(visible)
        count = 2*int(dim)+2
        self.note.setText(f'Each target has {count} shape parameters plus local Gaussian U before site constraints. '
                          'All rows use the same winding ratio and starting values, then refine separate shapes '
                          'with one intensity scale and joint covariance. The phase is shared within each atom, '
                          'not between atoms. The last phase fixes the time origin. No frequencies are fitted. '
                          'A failed or rank-deficient fit is not a usable refined model.')

    def load(self, options):
        o = DEFAULTS | options
        dim = str(o['LISSAJOUS_DIMENSIONS'])
        if dim not in {'2', '3'}:
            raise ValueError('Invalid saved Lissajous dimension; expected 2 or 3')
        self.dimensions.setCurrentIndex(self.dimensions.findData(dim))
        self.targets.setRowCount(0)
        self.add_button.setEnabled(True)
        for label in target_labels(o):
            self.add_target(label)
        for key, field in self.fields.items():
            field.setText(str(o[key]))
        self._changed()

    def values(self):
        labels = [self.targets.item(row, 0).text().strip() for row in range(self.targets.rowCount())]
        return {'LISSAJOUS_DIMENSIONS': self.dimensions.currentData(),
                'LISSAJOUS_TARGETS': json.dumps(labels), 'LISSAJOUS_TARGET': '',
                **{key: field.text().strip() for key, field in self.fields.items()}}

    def configuration(self):
        return configuration(self.values())
