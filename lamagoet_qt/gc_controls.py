"""Additional independent Gram–Charlier atom groups; first row stays compatible."""
import json
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QTableWidget,QTableWidgetItem,QCheckBox,QPushButton,QHeaderView

class GCGroupControls(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        layout=QVBoxLayout(self);layout.setContentsMargins(0,0,0,0)
        self.table=QTableWidget(0,3)
        self.table.setHorizontalHeaderLabels(['Additional atom labels','3rd order','4th order'])
        self.table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
        self.table.setMinimumHeight(100);self.table.setMaximumHeight(200)
        layout.addWidget(self.table)
        buttons=QHBoxLayout()
        self.add_button=QPushButton('Add anharmonic group')
        self.remove_button=QPushButton('Remove selected groups')
        self.add_button.clicked.connect(lambda:self.add_group())
        self.remove_button.clicked.connect(self.remove_selected)
        buttons.addWidget(self.add_button);buttons.addWidget(self.remove_button);buttons.addStretch()
        layout.addLayout(buttons)
        self.setToolTip('Disjoint atom groups refine jointly. Select third only, fourth only, or both. '
                        'Tonto reduces each group by its site symmetry. Mixed groups require an updated Tonto.')

    def add_group(self,atoms='',third=False,fourth=False):
        row=self.table.rowCount();self.table.insertRow(row)
        self.table.setItem(row,0,QTableWidgetItem(atoms))
        for column,value in ((1,third),(2,fourth)):
            box=QCheckBox();box.setChecked(value);self.table.setCellWidget(row,column,box)

    def remove_selected(self):
        for row in sorted({i.row() for i in self.table.selectedIndexes()},reverse=True):
            self.table.removeRow(row)

    def dump(self):
        rows=[]
        for row in range(self.table.rowCount()):
            item=self.table.item(row,0)
            data=dict(atoms=item.text().strip() if item else '',
                      third=self.table.cellWidget(row,1).isChecked(),fourth=self.table.cellWidget(row,2).isChecked())
            if data['atoms'] or data['third'] or data['fourth']:rows.append(data)
        return json.dumps(rows,separators=(',',':')) if rows else ''

    def load(self,value):
        self.table.setRowCount(0)
        for row in json.loads(value or '[]'):self.add_group(**row)
