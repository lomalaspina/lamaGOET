"""Separate experimental disorder-HAR continuation, never ordinary job settings."""
import json
import os
from pathlib import Path
import sys
from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFileDialog, QSpinBox, QPlainTextEdit,
    QCheckBox, QMessageBox, QWidget)


class DisorderHarDialog(QDialog):
    def __init__(self, parent=None, deployment_directory=''):
        super().__init__(parent)
        self.setWindowTitle('Molecular disorder HAR continuation — experimental')
        self.resize(850, 700);self.preview=None;self.action=None;self.buffer='';self.active_output=None
        layout=QVBoxLayout(self)
        note=QLabel('Continue an accepted, explicitly configured molecular disorder fit. '
            'Complete neutral RHF molecules only — not periodic disorder, automatic SHELXL PART/FVAR import, '
            'or the ordinary HAR options. The main job/CIF is not changed.')
        note.setWordWrap(True);layout.addWidget(note)
        self.inputs=QWidget();form=QFormLayout(self.inputs);layout.addWidget(self.inputs)
        self.deployment=QLineEdit();self.previous=QLineEdit();self.output=QLineEdit()
        self.deployment_directory=str(deployment_directory)
        for label,field,kind in [('Validated deployment.json',self.deployment,'deployment'),
                                 ('Accepted fit directory (workflow.json)',self.previous,'previous'),
                                 ('New result directory (must not exist)',self.output,'output')]:
            row=QHBoxLayout();row.addWidget(field);button=QPushButton('Browse…')
            button.clicked.connect(lambda checked=False,k=kind:self.browse(k));row.addWidget(button);form.addRow(label,row)
            field.textChanged.connect(self.invalidate)
        self.cycles=QSpinBox();self.cycles.setRange(1,100);self.cycles.setValue(20)
        self.source_seconds=QSpinBox();self.source_seconds.setRange(1,604800);self.source_seconds.setValue(600)
        self.fit_seconds=QSpinBox();self.fit_seconds.setRange(1,604800);self.fit_seconds.setValue(3600)
        self.job_seconds=QSpinBox();self.job_seconds.setRange(1,2592000);self.job_seconds.setValue(86400)
        for label,widget in [('Maximum additional HAR cycles',self.cycles),('Per-configuration SCF time limit (s)',self.source_seconds),
                             ('Per-fit time limit (s)',self.fit_seconds),('Whole-job time limit (s)',self.job_seconds)]:
            form.addRow(label,widget)
        self.confirm=QCheckBox('I am continuing this explicit complete-molecule model, not the main job/CIF settings')
        self.confirm.toggled.connect(self.update_buttons);layout.addWidget(self.confirm)
        self.summary=QPlainTextEdit();self.summary.setReadOnly(True);layout.addWidget(self.summary)
        self.status=QLabel('Inspect the accepted ensemble before starting. No calculation has been launched.')
        self.status.setWordWrap(True);layout.addWidget(self.status)
        buttons=QHBoxLayout();layout.addLayout(buttons)
        self.inspect=QPushButton('Verify and preview populations');self.inspect.clicked.connect(self.inspect_selected)
        self.start=QPushButton('Continue molecular disorder HAR');self.start.clicked.connect(self.start_selected)
        self.stop=QPushButton('Stop this continuation');self.stop.clicked.connect(self.stop_selected)
        self.close_button=QPushButton('Close');self.close_button.clicked.connect(self.reject)
        for widget in (self.inspect,self.start,self.stop,self.close_button):buttons.addWidget(widget)
        self.process=QProcess(self);self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output);self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.poll_record)
        self.update_buttons()

    def busy(self):
        return self.process.state()!=QProcess.ProcessState.NotRunning

    def invalidate(self):
        self.preview=None;self.update_buttons()

    def update_buttons(self):
        busy=self.busy() if hasattr(self,'process') else False
        self.inputs.setEnabled(not busy);self.confirm.setEnabled(not busy)
        self.inspect.setEnabled(not busy);self.close_button.setEnabled(not busy)
        self.stop.setEnabled(busy and self.action=='run')
        self.start.setEnabled(not busy and bool(self.preview and self.preview.get('can_continue')) and
                              self.confirm.isChecked() and bool(self.output.text().strip()) and os.name!='nt')

    def browse(self,kind):
        if kind=='deployment':
            value,_=QFileDialog.getOpenFileName(self,'Select validated molecular disorder deployment',self.deployment_directory,'Deployment (deployment.json)')
        elif kind=='previous':
            value=QFileDialog.getExistingDirectory(self,'Select accepted fit with workflow.json')
        else:
            value,_=QFileDialog.getSaveFileName(self,'Choose a NEW result directory name (not a file)','','All names (*)')
        if value:getattr(self,kind).setText(value)

    def launch(self,action):
        if self.busy():return
        if not self.deployment.text().strip() or not self.previous.text().strip():
            QMessageBox.warning(self,'Missing paths','Select deployment.json and the accepted fit directory.');return
        self.action=action;self.buffer=''
        args=['-m','lamagoet_qt.disorder_job',action,self.deployment.text().strip(),self.previous.text().strip()]
        if action=='run':
            self.active_output=Path(self.output.text().strip()).expanduser().resolve()
            args+=['--output',str(self.active_output),'--max-cycles',str(self.cycles.value()),
                   '--source-timeout',str(self.source_seconds.value()),'--fit-timeout',str(self.fit_seconds.value()),
                   '--job-timeout',str(self.job_seconds.value())]
        env=QProcessEnvironment.systemEnvironment()
        env.insert('PYTHONPATH',str(Path(__file__).resolve().parents[1]));env.insert('PYTHONUNBUFFERED','1')
        self.process.setProcessEnvironment(env);self.process.setProgram(sys.executable);self.process.setArguments(args)
        self.process.start();self.timer.start();self.update_buttons()
        self.status.setText('Verifying source, geometry, covariance and tool provenance…' if action=='inspect'
                            else 'Starting guarded continuation; progress and logs are retained in the new result directory.')

    def inspect_selected(self):self.launch('inspect')

    def start_selected(self):
        if self.start.isEnabled():self.launch('run')

    def read_output(self):
        self.buffer+=bytes(self.process.readAllStandardOutput()).decode('utf-8',errors='replace')

    def show_preview(self,data):
        self.preview=data
        lines=[f"Verified complete states: {data['states']}; independent population parameters: {data['free_population_parameters']}",
               f"Reflections: {data['reflections']}; total independent parameters: {data['independent_parameters']}",
               '', 'Whole-configuration orbit populations (conditional ESDs):']
        for row in data['orbits']:
            lines.append(f"  Orbit {row['index']}: {row['population']:.8g} +/- {row['conditional_esd']:.3g}; {row['configuration_count']} state(s)")
        lines+=['','ASU site occupancies — linked marginals, NOT independent atomic variables:']
        for row in data['sites']:lines.append(f"  {row['label']}: {row['q']:.8g} +/- {row['conditional_esd']:.3g}")
        lines+=['',data['uncertainty'], 'An accepted inner fit does not certify outer HAR convergence.']
        if not data['can_continue']:lines.append('This seed already has a continuation lock. Inspect that output; do not repeat it.')
        self.summary.setPlainText('\n'.join(lines));self.update_buttons()

    def poll_record(self):
        if self.action!='run' or self.active_output is None:return
        try:
            record=json.loads((self.active_output/'HAR/har.json').read_text())
            self.status.setText(f"Native status: {record['status']}; additional cycles recorded: {len(record['cycles'])}. "
                                f"Logs: {self.active_output}")
        except (OSError,ValueError,KeyError):pass  # A record may be mid-write.

    def finished(self,code,exit_status):
        self.read_output();self.timer.stop()
        if self.action=='inspect' and code==0:
            try:self.show_preview(json.loads(self.buffer));self.status.setText('Verified preview; no SCF or fit was run.')
            except (ValueError,KeyError) as exc:self.preview=None;self.status.setText('Invalid preview: '+str(exc))
        else:
            self.preview=None;self.summary.setPlainText(self.buffer[-20000:])
            self.status.setText('Process finished. Only an accepted outer HAR status means convergence; inspect job.json and HAR/har.json.'
                                if self.action=='run' else 'Verification failed; no calculation was started.')
        self.update_buttons()

    def process_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.timer.stop();self.preview=None;self.status.setText('Launcher did not start: '+self.process.errorString());self.update_buttons()

    def stop_selected(self):
        if not self.busy() or self.action!='run':return
        if QMessageBox.question(self,'Stop this continuation?','Stop only this disorder continuation and retain all logs?',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            self.process.terminate();self.status.setText('Stopping this continuation; retaining logs and failed/interrupted status…')

    def reject(self):
        if self.busy():return
        super().reject()

    def closeEvent(self,event):
        if self.busy():event.ignore()
        else:super().closeEvent(event)
