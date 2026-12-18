"""Prepared-source GUI lifecycle: mock numerical work, never repeat sources/fits."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt import disorder_job as job


def preview(verified=False,can_start=True):
    return dict(schema='tonto_prepared_molecular_disorder_preview_v1',source_mode='prepared',
        source_QM_verified=verified,self_consistent_HAR=False,can_start=can_start,can_continue=can_start,
        initial_source_action='reuse_verified' if verified else 'run_once',QM_representatives=2,
        electrons_per_representative=[18,18],starting_orbit_weights=[.37,.63],free_population_parameters=1)


class PreparedJob(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.tools=self.root/'tools';self.tools.mkdir();self.previous=self.root/'prepared';self.previous.mkdir()
        (self.previous/'preparation.json').write_text('{}');self.output=self.root/'new'
        for name in ('disorder_har.py','disorder_har_consistency.py','disorder_prepared_har.py'):
            (self.tools/name).write_text('# fake test tool\n')
        self.data=dict(installed_sha256={p.name:job.digest(p) for p in self.tools.iterdir()},
            python=sys.executable,source_executable=sys.executable,fit_executable=sys.executable,
            source_executable_sha256=job.digest(sys.executable),fit_executable_sha256=job.digest(sys.executable),
            basis_library=str(self.root),prepared_plan_supported=True,automatic_wall_time_limits=False)
        self.manifest=self.tools/'deployment.json';self.save()
    def save(self):self.manifest.write_text(json.dumps(self.data))
    def test_requires_capability_and_hashed_controller(self):
        for key in ('capability','file'):
            if key=='capability':self.data['prepared_plan_supported']=False
            else:
                self.data['prepared_plan_supported']=True
                self.data['installed_sha256'].pop('disorder_prepared_har.py')
            self.save()
            with patch.object(job.subprocess,'run') as run,self.assertRaisesRegex(ValueError,'prepared-source HAR'):
                job.inspect_workflow(self.manifest,self.previous,'prepared')
            run.assert_not_called()
    def test_mixed_states_split_one_orbit_probability_and_uncertainty(self):
        from lamagoet_qt.disorder_populations import configuration_lines
        # Deliberately non-adjacent mixed states and non-independent weights.
        data = dict(configuration_orbits=[0,1,2,1],
                    configuration_probabilities=[.32,.18,.32,.18],
                    starting_orbit_weights=[.32,.36,.32],free_population_parameters=2)
        lines = configuration_lines(data)
        self.assertIn('State 4, orbit 2: 0.18',lines[4])
        self.assertNotIn('±',' '.join(lines))
        with self.assertRaises(ValueError):
            configuration_lines(dict(data,configuration_probabilities=[.32,.17,.32,.19]))
        with self.assertRaises(ValueError):
            configuration_lines(dict(data,configuration_esds=[0.]*4))
        data.update(source_mode='continue',configuration_esds=[.02,.015,.02,.015],
                    orbits=[dict(population=p,conditional_esd=s) for p,s in
                            zip(data.pop('starting_orbit_weights'),[.02,.03,.02])])
        self.assertIn('0.18 ± 0.015',configuration_lines(data)[2])
        with self.assertRaises(ValueError):
            configuration_lines(dict(data,configuration_esds=[.02,.03,.02,.03]))

    def test_native_preview_preserves_unrun_verified_and_locked_states(self):
        for verified,can_start in ((False,True),(True,True),(True,False),(False,False)):
            native=preview(verified,can_start)
            with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(native),'')) as run:
                result=job.inspect_workflow(self.manifest,self.previous,'prepared')
            self.assertEqual(result['source_QM_verified'],verified);self.assertEqual(result['can_continue'],can_start)
            self.assertNotIn('verified',result);self.assertNotIn('covariance',result)
            self.assertEqual(result['input_sha256'],job.digest(self.previous/'preparation.json'))
            self.assertIn('inspect_prepared',run.call_args.args[0][2]);self.assertFalse(self.output.exists())
            self.assertEqual(list(self.previous.iterdir()),[self.previous/'preparation.json'])
    def test_preview_binds_site_counts_to_verified_input(self):
        source=self.previous/'fullcell-sources.json'
        source.write_text(json.dumps(dict(membership=[[True,False],[False,True]],site_labels=['A','B'])))
        record=self.previous/'preparation.json'
        record.write_text(json.dumps(dict(free_population_parameters=1,starting_orbit_weights=[.37,.63],
            orbits=dict(index_base=0,orbit_index=[0,1],occupancy_map=[[1.,0.],[0.,1.]]),
            generated_sha256={source.name:job.digest(source)})))
        native=dict(preview(),preparation_sha256=job.digest(record))
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(native),'')):
            result=job.inspect_workflow(self.manifest,self.previous,'prepared')
            self.assertEqual(result['occupancy_information'],dict(rank=1,undetermined=0))
            for path in (record,source):
                original=path.read_bytes()
                path.write_bytes(original+b' ')
                with self.assertRaisesRegex(ValueError,'changed during preview'):
                    job.inspect_workflow(self.manifest,self.previous,'prepared')
                path.write_bytes(original)

    def test_active_partial_and_failed_audit_not_hidden(self):
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','Source family is active, partial or failed')):
            with self.assertRaisesRegex(ValueError,'active, partial or failed'):
                job.inspect_workflow(self.manifest,self.previous,'prepared')
        self.assertFalse(self.output.exists())
    def test_malformed_preview_never_claims_verified_QM(self):
        for change in (dict(source_QM_verified=1),dict(can_start='yes'),dict(initial_source_action='reuse_verified'),
                       dict(self_consistent_HAR=True),dict(schema='tonto_disorder_initial_plan_preview_v1')):
            with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(preview()|change),'')):
                with self.assertRaisesRegex(ValueError,'authoritative'):
                    job.inspect_workflow(self.manifest,self.previous,'prepared')
    def test_authoritative_prepared_dispatch_no_fallback(self):
        for i,(schema,status,consistent,rc,expected) in enumerate([
            ('tonto_prepared_molecular_disorder_HAR_v1','converged_complete_molecular_disorder_HAR',True,0,True),
            ('tonto_complete_molecular_disorder_HAR_v1','converged_complete_molecular_disorder_HAR',True,0,False),
            ('tonto_prepared_molecular_disorder_HAR_v1','running_initial_complete_sources',False,0,False),
            ('tonto_prepared_molecular_disorder_HAR_v1','converged_complete_molecular_disorder_HAR',False,0,False),
            ('tonto_prepared_molecular_disorder_HAR_v1','converged_complete_molecular_disorder_HAR',True,2,False)]):
            output=self.root/f'new-{i}'
            def popen(command,**kwargs):
                self.assertEqual(command[1],str(self.tools/'disorder_prepared_har.py'))
                self.assertEqual(command[2:4],[str(self.previous),str(output/'prepared-HAR')])
                self.assertTrue(kwargs['start_new_session']);self.assertNotIn('shell',kwargs)
                native=output/'prepared-HAR';native.mkdir()
                (native/'prepared-HAR.json').write_text(json.dumps(dict(schema=schema,status=status,self_consistent_HAR=consistent)))
                process=MagicMock();process.pid=123456789;process.wait.return_value=rc;return process
            with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',side_effect=popen) as launch:
                result=job.run_job(self.manifest,self.previous,output,source_mode='prepared')
            self.assertEqual(launch.call_count,1);self.assertEqual(result['status']=='converged',expected)
            self.assertEqual(result['authoritative_record'],str(output/'prepared-HAR/prepared-HAR.json'))
    def test_duplicate_claim_no_output_or_launch(self):
        with patch.object(job,'inspect_workflow',return_value=preview(can_start=False)),patch.object(job.subprocess,'Popen') as launch:
            with self.assertRaisesRegex(ValueError,'already started'):
                job.run_job(self.manifest,self.previous,self.output,source_mode='prepared')
        launch.assert_not_called();self.assertFalse(self.output.exists())
    def test_prepared_timeout_terminates_only_owned_group(self):
        process=MagicMock();process.pid=123456789;process.wait.side_effect=[subprocess.TimeoutExpired('fake',1),0,0]
        with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',return_value=process),patch.object(job.os,'killpg') as kill:
            with self.assertRaises(subprocess.TimeoutExpired):
                job.run_job(self.manifest,self.previous,self.output,job_timeout=1,source_mode='prepared')
        self.assertTrue(kill.called);self.assertTrue(all(c.args[0]==process.pid for c in kill.call_args_list))
        result=json.loads((self.output/'job.json').read_text())
        self.assertEqual(result['status'],'interrupted_or_failed_requires_inspection')


class PreparedDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])
    def dialog(self,kind='har'):
        from PySide6.QtCore import QEvent
        from lamagoet_qt.disorder_dialog import DisorderHarDialog
        from lamagoet_qt.disorder_prepare_dialog import DisorderPrepareDialog
        d=DisorderHarDialog() if kind=='har' else DisorderPrepareDialog()
        def close():
            d.close();d.deleteLater();self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()
        self.addCleanup(close);return d
    def test_prepared_preview_never_invents_fit_or_esds(self):
        d=self.dialog();d.mode.setCurrentIndex(d.mode.findData('prepared'));d.output.setText('/new/result')
        for verified in (False,True):
            d.show_preview(preview(verified));text=d.summary.toPlainText()
            self.assertIn('No fitted parameters, ESDs or structural-rank claim',text)
            self.assertIn('they will be reused' if verified else 'NOT RUN or QM-verified',text)
            self.assertNotIn('+/-',text)
        self.assertFalse(d.start.isEnabled());d.confirm.setChecked(True);self.assertTrue(d.start.isEnabled())
        d.show_preview(dict(preview(),free_population_parameters=2,occupancy_information=dict(rank=1,undetermined=1)))
        self.assertIn('constrain 1 of 2',d.summary.toPlainText())
        self.assertIn('Different joint populations',d.summary.toPlainText())
        d.show_preview(preview(can_start=False));self.assertFalse(d.start.isEnabled())
        d.previous.setText('/different');self.assertFalse(d.confirm.isChecked())
    def test_handoff_is_explicit_and_requires_fresh_verification(self):
        from test_disorder_preparation import summary
        d=self.dialog('prepare');h=self.dialog()
        data=summary()|dict(output='/prepared',deployment='/tools/deployment.json',prepared_plan_supported=True)
        d.show_result(data);self.assertTrue(d.use_prepared.isEnabled());self.assertFalse(d.handoff_requested)
        with patch.object(d.process,'start') as start:
            d.request_handoff()
        start.assert_not_called();self.assertTrue(d.handoff_requested)
        with patch.object(h.process,'start') as start:
            h.select_prepared(d.result)
        start.assert_not_called();self.assertEqual(h.mode.currentData(),'prepared')
        self.assertEqual(h.previous.text(),'/prepared');self.assertIsNone(h.preview)
        self.assertFalse(h.confirm.isChecked());self.assertFalse(h.start.isEnabled())
    def test_old_deployment_retains_input_only_dialog(self):
        from test_disorder_preparation import summary
        d=self.dialog('prepare');d.show_result(summary());self.assertFalse(d.use_prepared.isEnabled())
        d.request_handoff();self.assertFalse(d.handoff_requested)
    def test_prepared_progress_uses_outer_record_when_available(self):
        d=self.dialog();d.mode.setCurrentIndex(d.mode.findData('prepared'));d.action='run'
        with tempfile.TemporaryDirectory() as temp:
            d.active_output=Path(temp);d.poll_record()  # Nothing written yet.
            for name,status in [('prepared-HAR/prepared-HAR.json','running_initial_complete_sources'),
                ('prepared-HAR/initial-HAR/start.json','running_outer_HAR'),
                ('prepared-HAR/initial-HAR/HAR/har.json','converged_complete_molecular_disorder_HAR')]:
                path=Path(temp)/name;path.parent.mkdir(parents=True,exist_ok=True)
                path.write_text(json.dumps(dict(status=status,cycles=[{},{}])))
                d.poll_record();self.assertIn(status,d.status.text())


if __name__=='__main__':unittest.main()
