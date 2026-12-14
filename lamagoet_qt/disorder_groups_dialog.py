"""Graphical editing of explicitly supplied disorder membership and joint states."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton,
    QFileDialog, QTableWidget, QTableWidgetItem, QHeaderView, QMessageBox, QCheckBox,
    QSplitter, QWidget)
from . import disorder_groups as model


class DisorderGroupsDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Explicit disorder groups and joint populations — input only')
        self.resize(950, 750)
        self.loaded = None
        self.result = None
        self.state_assemblies = []
        layout = QVBoxLayout(self)
        self.note = note = QLabel('Load a general full-site recipe. Geometry, atom identities, riding definitions and restraints stay unchanged. '
            'Blank assembly AND group means a common atom present in every configuration. Each state chooses one entire '
            'group per assembly. No combinations, symmetry weights, molecular completeness or statistical independence are inferred.')
        note.setWordWrap(True)
        layout.addWidget(note)
        self.load = QPushButton('Load general recipe…')
        self.load.clicked.connect(self.load_selected)
        layout.addWidget(self.load)
        split = QSplitter(Qt.Orientation.Vertical)
        layout.addWidget(split)
        sites_panel = QWidget()
        sites_layout = QVBoxLayout(sites_panel)
        self.site_note = QLabel('Full-site identities and unwrapped fractional positions (read-only); edit assembly/group')
        sites_layout.addWidget(self.site_note)
        self.sites = QTableWidget(0, 5)
        self.sites.setHorizontalHeaderLabels(['Site label', 'Atomic number', 'Fractional x y z', 'Assembly', 'Group'])
        self.sites.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        sites_layout.addWidget(self.sites)
        self.sync = QPushButton('Update state-table assembly columns (preserve choices)')
        self.sync.clicked.connect(self.sync_selected)
        row = QHBoxLayout()
        self.link_parts = QPushButton('Link whole PARTs…')
        self.link_parts.clicked.connect(self.link_selected)
        row.addWidget(self.link_parts)
        row.addWidget(self.sync)
        sites_layout.addLayout(row)
        split.addWidget(sites_panel)
        states_panel = QWidget()
        states_layout = QVBoxLayout(states_panel)
        states_layout.addWidget(QLabel('Explicit complete joint states; probabilities must sum to one (no automatic normalization)'))
        self.states = QTableWidget(0, 1)
        self.states.setHorizontalHeaderLabels(['Probability'])
        self.states.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        states_layout.addWidget(self.states)
        buttons = QHBoxLayout()
        self.add_state = QPushButton('Add empty state')
        self.add_state.clicked.connect(self.add_empty_state)
        self.remove_state = QPushButton('Remove selected states')
        self.remove_state.clicked.connect(self.remove_selected_states)
        buttons.addWidget(self.add_state)
        buttons.addWidget(self.remove_state)
        states_layout.addLayout(buttons)
        split.addWidget(states_panel)
        self.confirm = QCheckBox('I confirm these explicit complete configurations and correlations; native preparation must still validate them')
        self.confirm.toggled.connect(self.update_buttons)
        layout.addWidget(self.confirm)
        self.status = QLabel('No recipe loaded. This editor cannot launch SCF or refinement.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.save = QPushButton('Save new recipe and return to preparation…')
        self.save.clicked.connect(self.save_selected)
        self.close_button = QPushButton('Cancel')
        self.close_button.clicked.connect(self.reject)
        footer.addWidget(self.save)
        footer.addWidget(self.close_button)
        layout.addLayout(footer)
        self.sites.itemChanged.connect(self.invalidate)
        self.states.itemChanged.connect(self.invalidate)
        self.update_buttons()

    def update_buttons(self):
        enabled = self.loaded is not None
        for widget in (self.sites, self.states, self.sync, self.link_parts, self.add_state, self.remove_state, self.confirm):
            widget.setEnabled(enabled)
        self.save.setEnabled(enabled and self.confirm.isChecked())

    def invalidate(self):
        self.result = None
        self.confirm.setChecked(False)
        self.update_buttons()

    @staticmethod
    def item(text, editable=True):
        item = QTableWidgetItem(str(text))
        if not editable:
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        return item

    @staticmethod
    def cell(table, row, col):
        item = table.item(row, col)
        return item.text() if item else ''

    def load_path(self, path):
        loaded = model.load_recipe(path)  # Do not replace the current table on failure.
        spec = loaded['spec']
        self.loaded = loaded
        rows = model.assignments(spec)
        self.sites.setRowCount(len(rows))
        for i, (label, aid, gid) in enumerate(rows):
            values = [label, spec['fullcell']['atomic_numbers'][i],
                      ' '.join(format(x, '.12g') for x in spec['fullcell']['fractional_sites'][i]), aid, gid]
            for col, value in enumerate(values):
                self.sites.setItem(i, col, self.item(value, col >= 3))
        self.state_assemblies = [a['id'] for a in spec['assemblies']]
        self.states.setColumnCount(len(self.state_assemblies) + 1)
        self.states.setHorizontalHeaderLabels(self.state_assemblies + ['Probability'])
        self.states.setRowCount(len(spec['joint_states']))
        for i, state in enumerate(spec['joint_states']):
            for col, aid in enumerate(self.state_assemblies):
                self.states.setItem(i, col, self.item(state['choices'][aid]))
            self.states.setItem(i, len(self.state_assemblies), self.item(repr(state['probability'])))
        self.invalidate()
        self.status.setText('Loaded ' + loaded['path'] + '. Coordinate display is shortened; exact source coordinates are retained. '
            'Native preparation checks symmetry, original CIF occupancies, composition and integer electrons.')

    def load_selected(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Select general full-site recipe', '', 'JSON recipes (*.json)')
        if path:
            try:
                self.load_path(path)
            except (ValueError, OSError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, 'Recipe not loaded', str(exc))

    def site_rows(self):
        return [(self.cell(self.sites, i, 0), self.cell(self.sites, i, 3), self.cell(self.sites, i, 4))
                for i in range(self.sites.rowCount())]

    def sync_columns(self):
        new = list(dict.fromkeys(a for _, a, _ in self.site_rows() if a))
        # Never silently discard declared choices when an assembly is renamed/removed.
        removed = set(self.state_assemblies) - set(new)
        model.require(not any(self.cell(self.states, r, self.state_assemblies.index(a))
                              for a in removed for r in range(self.states.rowCount())),
                      'Clear state choices for removed/renamed assemblies explicitly before updating columns')
        saved = [({a: self.cell(self.states, r, c) for c, a in enumerate(self.state_assemblies)},
                  self.cell(self.states, r, len(self.state_assemblies))) for r in range(self.states.rowCount())]
        self.states.clearContents()
        self.state_assemblies = new
        self.states.setColumnCount(len(new) + 1)
        self.states.setHorizontalHeaderLabels(new + ['Probability'])
        for r, (choices, probability) in enumerate(saved):
            for c, a in enumerate(new):
                self.states.setItem(r, c, self.item(choices.get(a, '')))
            self.states.setItem(r, len(new), self.item(probability))
        self.invalidate()

    def link_selected(self):
        from .disorder_pairs import mapped_sites
        from .disorder_pairs_dialog import LinkedPartsDialog
        try:
            sites = mapped_sites(self.loaded)
        except (ValueError, OSError, KeyError, RuntimeError, TypeError) as exc:
            QMessageBox.warning(self, 'Site mapping failed', str(exc))
            return
        dialog = LinkedPartsDialog(sites, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.replace_choices(*dialog.proposal)

    def replace_choices(self, rows, states):
        model.require([r[0] for r in rows] == [r[0] for r in self.site_rows()],
                      'Site order has changed; reload before pairing')
        self.states.setRowCount(0)
        for i, (_, assembly, group) in enumerate(rows):
            self.sites.item(i, 3).setText(assembly)
            self.sites.item(i, 4).setText(group)
        self.sync_columns()
        for i, state in enumerate(states):
            self.states.insertRow(i)
            for col, aid in enumerate(self.state_assemblies):
                self.states.setItem(i, col, self.item(state['choices'][aid]))
            self.states.setItem(i, len(self.state_assemblies), self.item(repr(state['probability'])))
        self.invalidate()
        self.status.setText('Linked parts applied to this draft. Review images, riding groups and restraints. '
                            'Native preparation must still validate the complete states.')

    def sync_selected(self):
        try:
            self.sync_columns()
        except ValueError as exc:
            QMessageBox.warning(self, 'Choices retained', str(exc))

    def add_empty_state(self):
        self.states.insertRow(self.states.rowCount())
        self.invalidate()

    def remove_selected_states(self):
        for row in sorted({item.row() for item in self.states.selectedItems()}, reverse=True):
            self.states.removeRow(row)
        self.invalidate()

    def state_rows(self):
        return [dict(choices={a: self.cell(self.states, r, c) for c, a in enumerate(self.state_assemblies)},
                     probability=float(self.cell(self.states, r, len(self.state_assemblies))))
                for r in range(self.states.rowCount())]

    def save_path(self, path):
        model.require(self.confirm.isChecked(), 'Explicit model confirmation required')
        self.result = model.save_recipe(self.loaded, self.site_rows(), self.state_rows(), path)
        return self.result

    def save_selected(self):
        if not self.save.isEnabled():
            return
        path, _ = QFileDialog.getSaveFileName(self, 'Save NEW recipe (existing files are refused)', '', 'JSON recipes (*.json)')
        if path:
            try:
                self.save_path(path)
                self.accept()  # Select a recipe only; no prepared result or calculation.
            except (ValueError, OSError, KeyError, TypeError) as exc:
                QMessageBox.warning(self, 'Recipe not saved', str(exc))
