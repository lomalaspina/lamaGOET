"""Separate experimental disorder HAR, never ordinary job settings."""
import json
import os
from pathlib import Path
import sys
from .disorder_populations import occupancy_lines, configuration_lines
from PySide6.QtCore import QProcess, QProcessEnvironment, QTimer
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QFormLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QFileDialog, QSpinBox, QPlainTextEdit,
    QCheckBox, QMessageBox, QWidget, QComboBox)


def observation_lines(data):
    obs = data.get('observation')
    if not obs:
        return []
    scheme = ('1/σ²(I)' if obs['wght'] is None else
              'SHELXL WGHT ' + ' '.join(f'{v:.10g}' for v in obs['wght']))
    ex = 'off'
    if obs['refine_extinction']:
        if 'extinction' in obs:
            ex = f"fitted {obs['extinction']:.10g} +/- {obs['extinction_esd']:.3g} (conditional)"
        else:
            ex = f"start {obs['extinction_start']:.10g} (not fitted yet)"
    return [f"Signed F² at {obs['wavelength_A']:.10g} Å; dispersion {'on' if obs['dispersion'] else 'off'}",
            'Weights: ' + scheme, 'Isotropic extinction: ' + ex]


class DisorderHarDialog(QDialog):
    def __init__(self, parent=None, deployment_directory=''):
        super().__init__(parent)
        self.setWindowTitle('Molecular disorder HAR — experimental')
        self.resize(850, 700);self.preview=None;self.action=None;self.buffer='';self.active_output=None
        layout=QVBoxLayout(self)
        note=QLabel('Use explicit prepared configurations, a verified-source initial plan or an accepted molecular disorder fit. '
            'Complete neutral RHF molecules only — not periodic disorder, automatic SHELXL PART/FVAR import, '
            'or the ordinary HAR options. The main job/CIF is not changed.')
        note.setWordWrap(True);layout.addWidget(note)
        self.inputs=QWidget();form=QFormLayout(self.inputs);layout.addWidget(self.inputs)
        self.mode=QComboBox();self.mode.addItem('Continue an accepted fit','continue')
        self.mode.addItem('Initial fit from verified completed QM sources','initial')
        self.mode.addItem('Prepared configurations (calculate/reuse sources)','prepared');form.addRow('Starting point',self.mode)
        self.deployment=QLineEdit();self.previous=QLineEdit();self.output=QLineEdit()
        self.deployment.setText(os.environ.get('LAMAGOET_DISORDER_DEPLOYMENT',''))
        self.previous_label=QLabel('Accepted fit directory (workflow.json)')
        self.deployment_directory=str(deployment_directory)
        for label,field,kind in [('Validated deployment.json',self.deployment,'deployment'),
                                 (self.previous_label,self.previous,'previous'),
                                 ('New result directory (must not exist)',self.output,'output')]:
            row=QHBoxLayout();row.addWidget(field);button=QPushButton('Browse…')
            button.clicked.connect(lambda checked=False,k=kind:self.browse(k));row.addWidget(button);form.addRow(label,row)
            field.textChanged.connect(self.invalidate)
        self.cycles=QSpinBox();self.cycles.setRange(1,100);self.cycles.setValue(20)
        form.addRow('Maximum additional HAR cycles',self.cycles)
        form.addRow('Elapsed time',QLabel('No time limit. Use “Stop this continuation” to interrupt.'))
        self.confirm=QCheckBox('Use this explicit complete-molecule model, not the main job/CIF settings')
        self.confirm.toggled.connect(self.update_buttons);layout.addWidget(self.confirm)
        self.summary=QPlainTextEdit();self.summary.setReadOnly(True);layout.addWidget(self.summary)
        self.status=QLabel('Inspect the accepted ensemble before starting. No calculation has been launched.')
        self.status.setWordWrap(True);layout.addWidget(self.status)
        self.prepare_inputs=QPushButton('Prepare explicit configuration inputs… (no SCF)')
        self.prepare_inputs.clicked.connect(self.prepare_selected);layout.addWidget(self.prepare_inputs)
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
        self.mode.currentIndexChanged.connect(self.mode_changed)
        self.update_buttons()

    def mode_changed(self):
        mode=self.mode.currentData()
        self.previous.clear();self.preview=None;self.confirm.setChecked(False)
        self.previous_label.setText({'initial':'Verified initial fit-plan JSON',
            'prepared':'Prepared directory (preparation.json)','continue':'Accepted fit directory (workflow.json)'}[mode])
        self.start.setText('Continue molecular disorder HAR' if mode=='continue' else 'Start molecular disorder HAR')
        self.summary.clear()
        self.status.setText('Verify the selected input before starting. Prepared sources are calculated only if unrun; '
                            'completed sources must pass verification before reuse.')
        self.update_buttons()

    def busy(self):
        return self.process.state()!=QProcess.ProcessState.NotRunning

    def invalidate(self):
        self.preview=None;self.confirm.setChecked(False);self.update_buttons()

    def update_buttons(self):
        busy=self.busy() if hasattr(self,'process') else False
        self.inputs.setEnabled(not busy);self.confirm.setEnabled(not busy)
        self.inspect.setEnabled(not busy);self.close_button.setEnabled(not busy)
        self.prepare_inputs.setEnabled(not busy and os.name!='nt')
        self.stop.setEnabled(busy and self.action=='run')
        self.start.setEnabled(not busy and bool(self.preview and self.preview.get('can_continue')) and
                              self.confirm.isChecked() and bool(self.output.text().strip()) and os.name!='nt')

    def browse(self,kind):
        if kind=='deployment':
            value,_=QFileDialog.getOpenFileName(self,'Select validated molecular disorder deployment',self.deployment_directory,'Deployment (deployment.json)')
        elif kind=='previous':
            if self.mode.currentData()=='initial':
                value,_=QFileDialog.getOpenFileName(self,'Select verified initial fit plan','','JSON plans (*.json)')
            else:value=QFileDialog.getExistingDirectory(self,'Select prepared inputs with preparation.json' if
                    self.mode.currentData()=='prepared' else 'Select accepted fit with workflow.json')
        else:
            value,_=QFileDialog.getSaveFileName(self,'Choose a NEW result directory name (not a file)','','All names (*)')
        if value:getattr(self,kind).setText(value)

    def launch(self,action):
        if self.busy():return
        if not self.deployment.text().strip() or not self.previous.text().strip():
            QMessageBox.warning(self,'Missing paths','Select deployment.json and the input matching the starting-point mode.');return
        self.action=action;self.buffer=''
        args=['-m','lamagoet_qt.disorder_job',action,self.deployment.text().strip(),self.previous.text().strip(),
              '--source-mode',self.mode.currentData()]
        if action=='run':
            self.active_output=Path(self.output.text().strip()).expanduser().resolve()
            args+=['--output',str(self.active_output),'--max-cycles',str(self.cycles.value())]
        env=QProcessEnvironment.systemEnvironment()
        env.insert('PYTHONPATH',str(Path(__file__).resolve().parents[1]));env.insert('PYTHONUNBUFFERED','1')
        self.process.setProcessEnvironment(env);self.process.setProgram(sys.executable);self.process.setArguments(args)
        self.process.start();self.timer.start();self.update_buttons()
        self.status.setText('Verifying source, geometry, covariance and tool provenance…' if action=='inspect'
                            else 'Starting guarded HAR; progress and logs are retained in the new result directory.')

    def inspect_selected(self):self.launch('inspect')

    def prepare_selected(self):
        if self.busy():return
        from .disorder_prepare_dialog import DisorderPrepareDialog
        dialog=DisorderPrepareDialog(self,self.deployment.text().strip())
        dialog.exec()
        if dialog.handoff_requested:
            self.select_prepared(dialog.result)

    def select_prepared(self,result):
        # An explicit button transfers only the paths, never an acceptance flag.
        self.mode.setCurrentIndex(self.mode.findData('prepared'))
        self.deployment.setText(result['deployment']);self.previous.setText(result['output'])
        self.preview=None;self.confirm.setChecked(False);self.summary.clear()
        self.status.setText('Prepared inputs selected. Verify and preview, choose a new result directory, '
                            'then confirm before starting. No SCF or fit was launched.')
        self.update_buttons()

    def start_selected(self):
        if self.start.isEnabled():self.launch('run')

    def read_output(self):
        self.buffer+=bytes(self.process.readAllStandardOutput()).decode('utf-8',errors='replace')

    def show_preview(self,data):
        self.preview=data
        if data.get('source_mode')=='prepared':
            action=('Completed initial sources verified; they will be reused.' if data['source_QM_verified'] else
                    'Initial sources are NOT RUN or QM-verified. Starting will calculate each representative once.')
            lines=[f"Prepared QM representatives: {data['QM_representatives']}; independent population parameters: {data['free_population_parameters']}",
                *observation_lines(data), *occupancy_lines(data),
                'Integer electrons per representative: '+', '.join(map(str,data['electrons_per_representative'])),
                'Starting orbit weights: '+', '.join(f'{p:.8g}' for p in data['starting_orbit_weights']),
                *configuration_lines(data),
                '',action,'No fitted parameters, ESDs or structural-rank claim from preparation.',
                'Changed-geometry sources will be calculated during outer HAR.',
                'Only a completed outer certificate establishes HAR convergence.']
            if not data['can_continue']:lines.append('This preparation is already claimed. Inspect its retained lock/output; do not repeat it.')
            self.summary.setPlainText('\n'.join(lines));self.update_buttons();return
        initial=data.get('source_mode')=='initial'
        count=data['independent_parameters'] if data['independent_parameters'] is not None else 'checked during first native fit'
        def esd(row):
            value=row['conditional_esd']
            return ' (starting value; not fitted)' if value is None else f" +/- {value:.3g}"
        lines=[f"Verified complete states: {data['states']}; independent population parameters: {data['free_population_parameters']}",
               f"Reflections: {data['reflections']}; total independent parameters: {count}",
               *observation_lines(data),
               '', 'Starting whole-configuration orbit populations:' if initial else 'Whole-configuration orbit populations (conditional ESDs):']
        for row in data['orbits']:
            lines.append(f"  Orbit {row['index']}: {row['population']:.8g}{esd(row)}; {row['configuration_count']} state(s)")
        lines += configuration_lines(data)
        lines+=['',data.get('site_scope','ASU sites')+' — linked marginals, NOT independent atomic variables:']
        for row in data['sites']:lines.append(f"  {row['label']}: {row['q']:.8g}{esd(row)}")
        riding=data.get('riding',{})
        if riding.get('model'):
            lines+=['',f"Riding H: {riding['model']}; {riding['groups']} explicit groups; linked Uiso and joint covariance."]
        lines+=['',data['uncertainty'], 'Only a completed outer certificate establishes HAR convergence.']
        if not data['can_continue']:lines.append('This seed already has a continuation lock. Inspect that output; do not repeat it.')
        self.summary.setPlainText('\n'.join(lines));self.update_buttons()

    def poll_record(self):
        if self.action!='run' or self.active_output is None:return
        try:
            candidates={'continue':['HAR/har.json'],
                'initial':['initial-HAR/HAR/har.json','initial-HAR/start.json'],
                'prepared':['prepared-HAR/initial-HAR/HAR/har.json','prepared-HAR/initial-HAR/start.json',
                            'prepared-HAR/prepared-HAR.json']}[self.mode.currentData()]
            path=next(self.active_output/name for name in candidates if (self.active_output/name).exists())
            record=json.loads(path.read_text())
            self.status.setText(f"Native status: {record['status']}; additional cycles recorded: {len(record.get('cycles',[]))}. "
                               f"Logs: {self.active_output}")
        except (OSError,ValueError,KeyError,StopIteration):pass  # A record may be mid-write.

    def finished(self,code,exit_status):
        self.read_output();self.timer.stop()
        if self.action=='inspect' and code==0:
            try:self.show_preview(json.loads(self.buffer));self.status.setText('Verified preview; no SCF or fit was run.')
            except (ValueError,KeyError) as exc:self.preview=None;self.status.setText('Invalid preview: '+str(exc))
        else:
            self.preview=None;self.summary.setPlainText(self.buffer[-20000:])
            self.status.setText('Process finished. Only an accepted outer HAR status means convergence; job.json identifies the native record.'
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
