"""Review atom blocks and link entire parts before native disorder preparation."""
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)
from . import disorder_pairs as model


class LinkedPartsDialog(QDialog):
    def __init__(self, sites, parent=None):
        super().__init__(parent)
        self.inventory = sites
        self.proposal = None
        self.setWindowTitle('Link whole disorder PARTs')
        self.resize(960, 620)
        layout = QVBoxLayout(self)
        note = QLabel('Each row is a choice between two mutually exclusive blocks. '
                      'All left blocks go together, as do all right blocks. '
                      'Enter exact site labels separated by spaces or commas. Common atoms are already included.')
        note.setWordWrap(True)
        layout.addWidget(note)
        info = QPlainTextEdit()
        info.setReadOnly(True)
        info.setMaximumHeight(108)
        info.setPlainText('Partial sites    |    CIF q    |    ASU    |    Operation    |    CIF assembly / group\n' +
            '\n'.join(f"{s['label']}    |    {s['occupancy']}    |    {s['parent']}    |    "
                      f"{s['operation']}    |    {' / '.join(s['tags'])}"
                      for s in sites if s['occupancy'] < 1))
        layout.addWidget(info)
        tools = QHBoxLayout()
        layout.addLayout(tools)

        def button(row, title, handler):
            btn = QPushButton(title)
            btn.clicked.connect(handler)
            row.addWidget(btn)
            return btn

        self.ordinary = button(tools, 'Ordinary CIF groups (AA / BB)', lambda: self.fill(model.ordinary_pairs))
        self.exclusive = button(tools, 'Exclusive symmetry mates', lambda: self.fill(model.exclusive_pairs))
        tools.addStretch()
        button(tools, 'Add pair', lambda: self.add_pair())
        button(tools, 'Remove row', self.remove_row)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['Assembly', 'Left PART', 'Left sites', 'Right PART', 'Right sites', ''])
        for col in (2, 4):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
        self.table.setColumnWidth(5, 76)
        layout.addWidget(self.table, 2)
        mix = QHBoxLayout()
        self.four = QCheckBox('Include both mixed states (two rows only)')
        mix.addWidget(self.four)
        mix.addWidget(QLabel('Probability of each mixed state:'))
        self.t = QLineEdit()
        self.t.setEnabled(False)
        self.t.setPlaceholderText('Enter t')
        self.four.toggled.connect(self.t.setEnabled)
        mix.addWidget(self.t)
        layout.addLayout(mix)
        self.summary = QPlainTextEdit()
        self.summary.setReadOnly(True)
        self.summary.setMaximumHeight(112)
        layout.addWidget(self.summary, 1)
        self.review = QCheckBox('Replace the group assignments and state table in this draft only. Keep all shifts and fit settings.')
        layout.addWidget(self.review)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        actions.addStretch()
        button(actions, 'Cancel', self.reject)
        self.apply = button(actions, 'Apply to draft', self.accept)
        self.table.itemChanged.connect(self.preview)
        self.four.toggled.connect(self.preview)
        self.t.textChanged.connect(self.preview)
        self.review.toggled.connect(self.update_button)
        self.add_pair()

    def add_pair(self, values=None):
        i = self.table.rowCount()
        self.table.insertRow(i)
        with QSignalBlocker(self.table):
            for col, value in enumerate(values or ('',)*5):
                self.table.setItem(i, col, QTableWidgetItem(value))
        swap = QPushButton('Swap')
        swap.clicked.connect(lambda: self.swap_row(swap))
        self.table.setCellWidget(i, 5, swap)
        self.table.setCurrentCell(i, 0)
        if not self.table.signalsBlocked():
            self.preview()

    def swap_row(self, btn):
        i = next(i for i in range(self.table.rowCount()) if self.table.cellWidget(i, 5) is btn)
        for col in (1, 2):
            a = self.table.item(i, col)
            b = self.table.item(i, col+2)
            old = a.text()
            a.setText(b.text())
            b.setText(old)

    def remove_row(self):
        if self.table.currentRow() >= 0:
            self.table.removeRow(self.table.currentRow())
            self.preview()

    def pairs(self):
        return [tuple(self.table.item(i, col).text().strip() for col in range(5))
                for i in range(self.table.rowCount())]

    def fill(self, template):
        try:
            pairs = template(self.inventory)
        except ValueError as exc:
            QMessageBox.warning(self, 'No suggestion made', str(exc))
            return
        if any(any(pair) for pair in self.pairs()):
            if QMessageBox.question(self, 'Replace pair rows?', 'Replace the pair rows with this suggestion?',
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        with QSignalBlocker(self.table):
            self.table.setRowCount(0)
            for pair in pairs:
                self.add_pair(pair)
        self.preview()

    def update_button(self):
        self.apply.setEnabled(self.proposal is not None and self.review.isChecked())

    def preview(self):
        self.review.setChecked(False)
        self.proposal = None
        try:
            if self.four.isChecked() and not self.t.text().strip():
                raise ValueError('Specify a probability for each mixed state; there is no automatic choice.')
            mix = float(self.t.text()) if self.four.isChecked() else None
            rows, states = model.compile_pairs(self.inventory, self.pairs(), mix)
            lines = []
            for i, state in enumerate(states, 1):
                choices = state['choices']
                sites = [label for label, a, g in rows if a and choices[a] == g]
                parts = ', '.join(f'{a}:{g}' for a, g in choices.items())
                lines.append(f"{i}. {state['probability']:.12g}   [{parts}]   {' '.join(sites)}")
            self.summary.setPlainText('Proposed states (+ common sites); native symmetry checks pending:\n' +
                                      '\n'.join(lines))
            self.proposal = rows, states
        except ValueError as exc:
            self.summary.setPlainText(str(exc))
        self.review.setEnabled(self.proposal is not None)
        self.update_button()

    def accept(self):
        if self.apply.isEnabled():
            super().accept()
