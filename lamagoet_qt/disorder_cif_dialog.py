"""Input-only, reviewed full-site expansion for molecular disorder HAR."""
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QFormLayout, QPushButton, QCheckBox, QSpinBox, QFileDialog, QMessageBox, QHeaderView)
from . import disorder_cif as model
from .disorder_groups_dialog import DisorderGroupsDialog


class CifGroupsDialog(DisorderGroupsDialog):
    def __init__(self, draft, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Review symmetry images and complete states — input only')
        self.load.hide()
        self.loaded = draft
        self.resize(1120, 740)
        self.note.setText('Review every image. The displayed fractional positions are before integer lattice shifts. '
            'Leave both Assembly and Group blank only for common sites. Every state must select one group '
            'per assembly. CIF tags are hints, not proof of correlations. No PART, riding H or restraint import.')
        self.site_note.setText('Edit Assembly, Group and Shift. Original labels and full-precision coordinates are preserved.')
        self.sites.setColumnCount(10)
        self.sites.setHorizontalHeaderLabels(['Site', 'Z', 'Fractional x y z', 'Assembly', 'Group',
            'Shift a b c', 'CIF q', 'ASU', 'Operation', 'CIF tags'])
        self.sites.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        self.sites.setRowCount(len(draft['sites']))
        for i, (site, row) in enumerate(zip(draft['sites'], draft['rows'])):
            values = [row[0], site['Z'], ' '.join(format(v, '.12g') for v in site['xyz']),
                      row[1], row[2], '0 0 0', repr(site['occupancy']), site['parent'],
                      site['operation'], ' / '.join(site['tags'])]
            for col, value in enumerate(values):
                self.sites.setItem(i, col, self.item(value, col in (3, 4, 5)))
        self.sites.resizeColumnsToContents()
        for c, width in enumerate((78, 42, 195, 103, 84, 100, 70, 70, 114, 94)):
            self.sites.setColumnWidth(c, max(width, self.sites.columnWidth(c)))
        self.sync_columns()
        for row, state in enumerate(draft['states']):
            self.add_empty_state()
            for col, a in enumerate(self.state_assemblies):
                self.states.setItem(row, col, self.item(state['choices'][a]))
            self.states.setItem(row, len(self.state_assemblies), self.item(repr(state['probability'])))
        self.confirm.setText('I confirm complete neutral closed-shell molecules, their unwrapped images, '
                             'groups and joint probabilities.')
        opt = draft['fit_options']
        controls = opt.get('observation_model', {})
        weights = 'sigma weights' if controls.get('wght') is None else 'SHELXL WGHT'
        ex = 'refined EXTI' if controls.get('refine_extinction') else 'no EXTI'
        self.status.setText(f"{len(draft['sites'])} sites · {draft['operations']} symmetry operations · "
            f"RHF / {draft['basis']} · {opt['wavelength_A']:.10g} Å · "
            f"dispersion {'on' if opt['correct_dispersion'] else 'off'} · {weights} · {ex}. "
            'Check any suggested choices. Native preparation must still validate the new recipe.')
        self.invalidate()

    def save_path(self, path):
        shifts = [self.cell(self.sites, i, 5) for i in range(self.sites.rowCount())]
        self.result = model.save(self.loaded, self.site_rows(), shifts, self.state_rows(), path,
                                 confirmed=self.confirm.isChecked())
        return self.result


class DisorderCifDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('New disorder recipe from CIF')
        self.resize(690, 410)
        self.result = None
        layout = QVBoxLayout(self)
        intro = QLabel('Only for one complete neutral closed-shell molecular configuration per state. '
            'Not periodic QM. Expansion uses the explicit CIF operations, not bond perception. '
            'The next screen lets you review molecular images, groups and probabilities.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        layout.addLayout(form)
        self.cif = QLineEdit()
        self.observations = QLineEdit()
        for label, field, pattern in [('Structure CIF', self.cif, 'CIF (*.cif *.cif1 *.cif2);;All files (*)'),
                                     ('F² observations', self.observations, 'Reflections (*.hkl *.txt);;All files (*)')]:
            row = QHBoxLayout()
            row.addWidget(field)
            button = QPushButton('Browse…')
            button.clicked.connect(lambda checked=False, f=field, p=pattern: self.browse(f, p))
            row.addWidget(button)
            form.addRow(label, row)
        self.observations.setPlaceholderText('Unique rows: h k l I sigma(I), no 0 0 0 terminator')
        self.basis = QLineEdit()
        self.basis.setPlaceholderText('Installed Tonto basis for molecular RHF')
        form.addRow('Basis name', self.basis)
        self.wavelength = QLineEdit()
        self.wavelength.setPlaceholderText('Blank uses the single wavelength from the CIF')
        form.addRow('Wavelength (Å)', self.wavelength)
        self.iterations = QSpinBox()
        self.iterations.setRange(1, 10000)
        self.iterations.setValue(50)
        form.addRow('Inner iteration limit', self.iterations)
        self.dispersion = QCheckBox('Include dispersion')
        self.dispersion.setChecked(True)
        form.addRow('', self.dispersion)
        self.use_wght = QCheckBox('SHELXL weights')
        self.wght = QLineEdit()
        self.wght.setPlaceholderText('a b  or  a b c d e f')
        self.exti = QCheckBox('Refine extinction')
        self.exti_start = QLineEdit('0')
        self.exti_start.setToolTip('Starting SHELXL EXTI coefficient, not an intensity scale')
        self.uncorrected = QCheckBox('F² and σ(F²) have not already been corrected for extinction')
        def update_controls():
            self.wght.setEnabled(self.use_wght.isChecked())
            self.exti_start.setEnabled(self.exti.isChecked())
            self.uncorrected.setVisible(self.use_wght.isChecked() or self.exti.isChecked())
        self.use_wght.toggled.connect(update_controls)
        self.exti.toggled.connect(update_controls)
        form.addRow(self.use_wght, self.wght)
        form.addRow(self.exti, self.exti_start)
        form.addRow('', self.uncorrected)
        update_controls()
        policy = QLabel('Signed F², sigma weights unless WGHT is selected, fitted scale and native site constraints '
            'on positions and anisotropic ADPs. No restraints or riding H yet. Use Riding / restraints '
            'on the saved recipe before preparation if needed. No calculation will run here.')
        policy.setWordWrap(True)
        layout.addWidget(policy)
        buttons = QHBoxLayout()
        layout.addLayout(buttons)
        self.review = QPushButton('Review sites and states…')
        self.review.clicked.connect(self.review_selected)
        buttons.addWidget(self.review)
        cancel = QPushButton('Cancel')
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)

    def browse(self, field, pattern):
        chosen, _ = QFileDialog.getOpenFileName(self, 'Choose input', field.text(), pattern)
        if chosen:
            field.setText(chosen)

    def review_selected(self):
        try:
            draft = model.begin(self.cif.text().strip(), self.observations.text().strip(),
                self.basis.text().strip(), self.wavelength.text().strip(), self.dispersion.isChecked(),
                self.iterations.value(),
                wght=self.wght.text() if self.use_wght.isChecked() else None,
                extinction_start=self.exti_start.text() if self.exti.isChecked() else None,
                uncorrected=self.uncorrected.isChecked())
            dialog = CifGroupsDialog(draft, self)
            dialog.exec()
            dialog.deleteLater()
            if dialog.result:
                self.result = dialog.result
                self.accept()
        except (ValueError, TypeError, RuntimeError, KeyError, OSError) as exc:
            QMessageBox.warning(self, 'Cannot review CIF', str(exc))
