"""Input-only preparation, separate from the ordinary job and HAR launcher."""
import json
import os
from pathlib import Path
import sys
from .disorder_populations import occupancy_lines, configuration_lines
from PySide6.QtCore import QProcess,QProcessEnvironment
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QFormLayout,QHBoxLayout,QLabel,
    QLineEdit,QPushButton,QFileDialog,QCheckBox,QPlainTextEdit,QWidget)


class DisorderPrepareDialog(QDialog):
    def __init__(self,parent=None,deployment_file=''):
        super().__init__(parent)
        self.setWindowTitle('Prepare explicit disorder inputs — no SCF')
        self.resize(780,590);self.buffer='';self.result=None;self.handoff_requested=False
        layout=QVBoxLayout(self)
        note=QLabel('Create a recipe from a CIF or prepare an explicit general-group or single-assembly P1 JSON recipe. '
            'Review and confirm complete molecules, images, group membership and joint populations. '
            'This does not infer SHELXL PART/FVAR/AFIX groups or alter the main CIF. No calculation is launched.')
        note.setWordWrap(True);layout.addWidget(note)
        self.inputs=QWidget();form=QFormLayout(self.inputs);layout.addWidget(self.inputs)
        self.deployment=QLineEdit(deployment_file);self.recipe=QLineEdit();self.output=QLineEdit()
        for label,field,kind in [('Validated deployment.json',self.deployment,'deployment'),
            ('Explicit disorder recipe JSON',self.recipe,'recipe'),('New preparation directory',self.output,'output')]:
            row=QHBoxLayout();row.addWidget(field);button=QPushButton('Browse…')
            button.clicked.connect(lambda checked=False,k=kind:self.browse(k));row.addWidget(button);form.addRow(label,row)
            field.textChanged.connect(self.invalidate)
        self.confirm=QCheckBox('I intend the complete molecular configurations and group correlations declared in this recipe')
        self.confirm.toggled.connect(self.update_buttons);layout.addWidget(self.confirm)
        self.new_cif=QPushButton('New disorder recipe from CIF…')
        self.new_cif.clicked.connect(self.from_cif);layout.addWidget(self.new_cif)
        self.edit_groups=QPushButton('Edit explicit groups and joint populations…')
        self.edit_groups.clicked.connect(self.edit_selected);layout.addWidget(self.edit_groups)
        self.summary=QPlainTextEdit();self.summary.setReadOnly(True);layout.addWidget(self.summary)
        self.status=QLabel('Input preparation only: no QM, refinement, ESDs or HAR convergence.')
        self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QHBoxLayout();layout.addLayout(buttons)
        self.prepare=QPushButton('Prepare input files only');self.prepare.clicked.connect(self.start_preparation)
        self.use_prepared=QPushButton('Use prepared inputs for HAR…')
        self.use_prepared.clicked.connect(self.request_handoff)
        self.close_button=QPushButton('Close');self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.prepare);buttons.addWidget(self.use_prepared);buttons.addWidget(self.close_button)
        self.process=QProcess(self);self.process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.finished);self.process.errorOccurred.connect(self.process_error)
        self.update_buttons()

    def busy(self):return self.process.state()!=QProcess.ProcessState.NotRunning

    def invalidate(self):
        self.result=None;self.handoff_requested=False
        if hasattr(self,'confirm'):self.confirm.setChecked(False)
        self.update_buttons()

    def update_buttons(self):
        if not hasattr(self,'prepare'):return
        busy=self.busy() if hasattr(self,'process') else False
        self.inputs.setEnabled(not busy);self.confirm.setEnabled(not busy);self.close_button.setEnabled(not busy)
        self.edit_groups.setEnabled(not busy)
        self.new_cif.setEnabled(not busy)
        self.prepare.setEnabled(not busy and self.result is None and self.confirm.isChecked() and os.name!='nt' and
                                all(w.text().strip() for w in (self.deployment,self.recipe,self.output)))
        self.use_prepared.setEnabled(not busy and bool(self.result and self.result.get('prepared_plan_supported') is True)
                                     and os.name!='nt')

    def request_handoff(self):
        if not self.use_prepared.isEnabled():return
        self.handoff_requested=True
        self.accept()  # Select input only. The parent still requires verification and confirmation.

    def from_cif(self):
        if self.busy():return
        from .disorder_cif_dialog import DisorderCifDialog
        self.select_recipe(DisorderCifDialog(self))

    def edit_selected(self):
        if self.busy():return
        from .disorder_groups_dialog import DisorderGroupsDialog
        self.select_recipe(DisorderGroupsDialog(self))

    def select_recipe(self,dialog):
        dialog.exec()
        dialog.deleteLater()
        if dialog.result:
            self.recipe.setText(dialog.result['path'])
            self.invalidate()
            self.summary.clear()
            self.status.setText('New recipe selected, not validated or prepared. Confirm and prepare it with the '
                                'validated native tools; no SCF or refinement was started.')

    def browse(self,kind):
        if kind=='output':
            value,_=QFileDialog.getSaveFileName(self,'Choose a NEW preparation directory (not a file)','','All names (*)')
        else:
            value,_=QFileDialog.getOpenFileName(self,'Select '+kind,'','JSON files (*.json)')
        if value:getattr(self,kind).setText(value)

    def start_preparation(self):
        if not self.prepare.isEnabled():return
        self.buffer='';self.summary.clear()
        self.process.setProgram(sys.executable)
        self.process.setArguments(['-m','lamagoet_qt.disorder_preparation',self.deployment.text().strip(),
                                  self.recipe.text().strip(),self.output.text().strip()])
        env=QProcessEnvironment.systemEnvironment();env.insert('PYTHONPATH',str(Path(__file__).resolve().parents[1]))
        env.insert('PYTHONUNBUFFERED','1');self.process.setProcessEnvironment(env)
        self.process.start();self.status.setText('Validating explicit configurations and preparing inputs. No SCF or fit…')
        self.update_buttons()

    def read_output(self):self.buffer+=bytes(self.process.readAllStandardOutput()).decode('utf-8',errors='replace')

    def show_result(self,data):
        if (data.get('schema')!='lamagoet_disorder_preparation_summary_v1' or
            data.get('status')!='prepared_complete_sources_not_run' or data.get('source_QM_verified') is not False or
            data.get('self_consistent_HAR') is not False):raise ValueError('No authoritative unrun preparation result')
        lines=[f"Prepared complete states: {data['states']}; QM representatives: {data['QM_representatives']}",
               f"Independent group-population parameters: {data['free_population_parameters']}",
               *occupancy_lines(data),
               'Starting orbit weights: '+', '.join(f'{p:.8g}' for p in data['starting_orbit_weights']),
               *configuration_lines(data),
               'Integer electrons per QM representative: '+', '.join(map(str,data['electrons_per_representative']))]
        if data.get('riding_model'):lines.append(f"Riding H: {data['riding_model']}; {data['riding_groups']} explicit groups")
        lines+=['','QM sources are NOT RUN or verified. No fitted parameters or ESDs.',
                'Prepared source directory: '+data['source_run'],'Future fit plan: '+data['fit_plan'],'',
                ('Use prepared inputs for HAR to select this preparation in the parent window; '
                 'verification and explicit confirmation are still required before any calculation.'
                 if data.get('prepared_plan_supported') is True else
                 'Run and verify the complete source family before selecting that fit plan for initial HAR.'),
                'Do not submit another source family if an equivalent one is already running or completed.',
                '',*data['limitations']]
        self.summary.setPlainText('\n'.join(lines));self.result=data;self.update_buttons()

    def finished(self,code,status):
        self.read_output();errors=bytes(self.process.readAllStandardError()).decode('utf-8',errors='replace')
        try:
            if code!=0:raise ValueError(errors[-8000:] or self.buffer[-8000:] or 'Preparation process failed')
            self.show_result(json.loads(self.buffer))
            self.status.setText('Input files prepared and recorded. No calculation was started.')
        except (ValueError,KeyError,TypeError) as exc:
            self.result=None;self.summary.setPlainText(str(exc))
            self.status.setText('Preparation failed. Preserve any partial preparation record; never overwrite it.')
        self.update_buttons()

    def process_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.status.setText('Preparation launcher did not start: '+self.process.errorString());self.update_buttons()

    def reject(self):
        if not self.busy():super().reject()

    def closeEvent(self,event):
        if self.busy():event.ignore()
        else:super().closeEvent(event)
