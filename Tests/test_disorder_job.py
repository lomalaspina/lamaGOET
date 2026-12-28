"""GUI continuation lifecycle and provenance; never run an SCF/refinement."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt import disorder_job as job


def preview():
    return dict(schema='lamagoet_disorder_preview_v1',verified=True,states=2,
        free_population_parameters=1,reflections=100,independent_parameters=20,
        orbits=[dict(index=1,population=.35,conditional_esd=.02,configuration_count=1),
                dict(index=2,population=.65,conditional_esd=.02,configuration_count=1)],
        sites=[dict(label='C1A',q=.35,conditional_esd=.02),dict(label='H1A',q=.35,conditional_esd=.02),
               dict(label='C1B',q=.65,conditional_esd=.02),dict(label='N1',q=1.,conditional_esd=0.)],
        uncertainty='Conditional-density covariance, not calibrated intervals',can_continue=True)


class DisorderJob(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);self.root=Path(temp.name)
        self.tools=self.root/'tools';self.tools.mkdir();self.previous=self.root/'previous';self.previous.mkdir()
        (self.previous/'workflow.json').write_text('{}');self.out=self.root/'new'
        for name in ('disorder_har.py','disorder_har_consistency.py'):(self.tools/name).write_text('# fake test tool\n')
        self.data=dict(installed_sha256={p.name:job.digest(p) for p in self.tools.iterdir()},
            python=sys.executable,source_executable=sys.executable,fit_executable=sys.executable,
            source_executable_sha256=job.digest(sys.executable),fit_executable_sha256=job.digest(sys.executable),
            basis_library=str(self.root),automatic_wall_time_limits=False)
        self.manifest=self.tools/'deployment.json';self.save()
    def save(self):self.manifest.write_text(json.dumps(self.data))
    def test_hashes_and_old_deployment_are_enforced(self):
        job.deployment(self.manifest)
        self.data['installed_sha256'].pop('disorder_har.py');self.save()
        with self.assertRaisesRegex(ValueError,'complete molecular'):job.deployment(self.manifest)
    def test_unlisted_observation_module_rejected(self):
        module=self.tools/'disorder_observation_contract.py'
        module.write_text('# synthetic module')
        with self.assertRaisesRegex(ValueError,'Unverified disorder observation'):
            job.deployment(self.manifest)
        self.data['installed_sha256'][module.name]=job.digest(module)
        self.save()
        job.deployment(self.manifest)
        module.write_text('# changed after validation')
        with self.assertRaisesRegex(ValueError,'Installed tool changed'):
            job.deployment(self.manifest)
    def test_changed_files_and_paths_rejected(self):
        (self.tools/'disorder_har.py').write_text('changed')
        with self.assertRaisesRegex(ValueError,'changed'):job.deployment(self.manifest)
        self.data['installed_sha256']['disorder_har.py']=job.digest(self.tools/'disorder_har.py')
        self.data['installed_sha256']['../external.py']='irrelevant';self.save()
        with self.assertRaisesRegex(ValueError,'file name'):job.deployment(self.manifest)
    def test_changed_binary_rejected(self):
        self.data['fit_executable_sha256']='0'*64;self.save()
        with self.assertRaisesRegex(ValueError,'Executable differs'):job.deployment(self.manifest)
    def test_native_inspection_does_not_start_QM_or_claim_seed(self):
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(preview()),'')) as run:
            p=job.inspect_workflow(self.manifest,self.previous)
        self.assertTrue(p['can_continue']);self.assertEqual(p['free_population_parameters'],1)
        self.assertIn('verified_workflow',run.call_args.args[0][2])
        self.assertFalse((self.previous/'outer-har-execution.lock').exists());self.assertFalse(self.out.exists())
        (self.previous/'outer-har-execution.lock').write_text('retained')
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(preview()),'')):
            self.assertFalse(job.inspect_workflow(self.manifest,self.previous)['can_continue'])
    def test_native_verification_failure_is_not_hidden(self):
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','identity failed')):
            with self.assertRaisesRegex(ValueError,'identity failed'):job.inspect_workflow(self.manifest,self.previous)
    def test_bounds_and_output_guards(self):
        for count in (0,101,True,1.5):
            with self.assertRaises(ValueError):job.bounds(count,1,1,1)
        for values in ((1,0,1,1),(1,1,False,1),(1,1,1,-2)):
            with self.assertRaises(ValueError):job.bounds(*values)
        self.out.mkdir()
        with self.assertRaisesRegex(ValueError,'already exists'):job.run_job(self.manifest,self.previous,self.out)
        with self.assertRaisesRegex(ValueError,'outside'):job.run_job(self.manifest,self.previous,self.previous/'new')
    def test_duplicate_seed_rejected_before_new_output(self):
        with patch.object(job,'inspect_workflow',return_value=preview()|{'can_continue':False}):
            with self.assertRaisesRegex(ValueError,'already started'):job.run_job(self.manifest,self.previous,self.out)
        self.assertFalse(self.out.exists())
    def fake_popen(self,command,**kwargs):
        self.assertTrue(kwargs['start_new_session']);self.assertNotIn('shell',kwargs)
        (self.out/'HAR').mkdir();(self.out/'HAR/har.json').write_text(json.dumps(self.native))
        p=MagicMock();p.pid=123456789;p.wait.return_value=self.rc;return p
    def test_only_authoritative_outer_success_is_reported(self):
        for i,(status,consistent,rc,accepted) in enumerate([
            ('converged_complete_molecular_disorder_HAR',True,0,True),
            ('not_converged_outer_cycle_limit',False,2,False),
            ('running',False,0,False),('converged_complete_molecular_disorder_HAR',False,0,False),
            ('converged_complete_molecular_disorder_HAR',True,1,False)]):
            self.out=self.root/f'new{i}';self.rc=rc
            self.native=dict(schema='tonto_complete_molecular_disorder_HAR_v1',status=status,self_consistent_HAR=consistent)
            with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',side_effect=self.fake_popen):
                result=job.run_job(self.manifest,self.previous,self.out)
            self.assertEqual(result['status']=='converged',accepted)
            self.assertTrue((self.out/'job.json').exists());self.assertTrue((self.out/'process.log').exists())
    def test_default_no_wall_clock_limit(self):
        self.native={'status':'running'};self.rc=2
        with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',side_effect=self.fake_popen):
            result=job.run_job(self.manifest,self.previous,self.out)
        self.assertIsNone(result['job_timeout'])
        for flag in ('--source-timeout','--fit-timeout'):
            self.assertEqual(result['command'][result['command'].index(flag)+1],'none')

    def test_legacy_time_bounds_refused_before_claim(self):
        self.data.pop('automatic_wall_time_limits');self.save()
        with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen') as child:
            with self.assertRaisesRegex(ValueError,'updated disorder deployment'):
                job.run_job(self.manifest,self.previous,self.out)
            child.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_timeout_preserves_records_and_targets_only_owned_group(self):
        process=MagicMock();process.pid=123456789
        process.wait.side_effect=[subprocess.TimeoutExpired('fake',1),0,0]
        with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',return_value=process),patch.object(job.os,'killpg') as kill:
            with self.assertRaises(subprocess.TimeoutExpired):job.run_job(self.manifest,self.previous,self.out,job_timeout=1)
        self.assertTrue(kill.called);self.assertTrue(all(c.args[0]==process.pid for c in kill.call_args_list))
        result=json.loads((self.out/'job.json').read_text());self.assertEqual(result['status'],'interrupted_or_failed_requires_inspection')

    def initial_deployment(self):
        script=self.tools/'disorder_har_start.py';script.write_text('# fake initial test tool\n')
        self.data['installed_sha256'][script.name]=job.digest(script)
        self.data['initial_plan_supported']=True;self.save()
        self.plan=self.root/'initial-plan.json';self.plan.write_text('{}')

    def test_initial_preview_requires_compatible_deployment(self):
        with self.assertRaisesRegex(ValueError,'continuation only'):
            job.inspect_workflow(self.manifest,self.root/'plan.json','initial')
        self.initial_deployment()
        p=preview()|dict(schema='tonto_disorder_initial_plan_preview_v1',independent_parameters=None,
                        site_scope='Full-cell sites')
        with patch.object(job.subprocess,'run',return_value=subprocess.CompletedProcess([],0,json.dumps(p),'')) as run:
            result=job.inspect_workflow(self.manifest,self.plan,'initial')
        self.assertEqual(result['source_mode'],'initial');self.assertEqual(result['input_sha256'],job.digest(self.plan))
        self.assertIn('inspect_initial_plan',run.call_args.args[0][2])
        self.assertFalse(self.out.exists());self.assertFalse(self.plan.with_name(self.plan.name+'.initial-har.lock').exists())

    def test_initial_dispatch_and_authoritative_status(self):
        self.initial_deployment()
        def popen(command,**kwargs):
            self.assertEqual(command[1],str(self.tools/'disorder_har_start.py'))
            self.assertEqual(command[2],str(self.plan));self.assertTrue(kwargs['start_new_session'])
            (self.out/'initial-HAR').mkdir()
            (self.out/'initial-HAR/start.json').write_text(json.dumps(self.native))
            process=MagicMock();process.pid=123456789;process.wait.return_value=self.rc;return process
        for i,(schema,status,consistent,rc,accepted) in enumerate([
            ('tonto_complete_molecular_disorder_initial_HAR_v1','converged_complete_molecular_disorder_HAR',True,0,True),
            ('tonto_complete_molecular_disorder_HAR_v1','converged_complete_molecular_disorder_HAR',True,0,False),
            ('tonto_complete_molecular_disorder_initial_HAR_v1','running_outer_HAR',False,0,False),
            ('tonto_complete_molecular_disorder_initial_HAR_v1','converged_complete_molecular_disorder_HAR',True,2,False)]):
            self.out=self.root/f'initial-{i}';self.rc=rc
            self.native=dict(schema=schema,status=status,self_consistent_HAR=consistent)
            with patch.object(job,'inspect_workflow',return_value=preview()),patch.object(job.subprocess,'Popen',side_effect=popen):
                result=job.run_job(self.manifest,self.plan,self.out,source_mode='initial')
            self.assertEqual(result['status']=='converged',accepted)
            self.assertEqual(result['authoritative_record'],str(self.out/'initial-HAR/start.json'))

    def test_unknown_input_mode_rejected(self):
        with self.assertRaisesRegex(ValueError,'input mode'):job.inspect_workflow(self.manifest,self.previous,'guess')


class DisorderDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        # Match the application lifecycle: the app outlives the dialog and
        # its QProcess/queued signals, including unittest's own teardown.
        cls.app=QApplication.instance() or QApplication([])

    def test_observation_preview_distinguishes_fitted_from_start(self):
        from lamagoet_qt.disorder_dialog import observation_lines
        opts = dict(dispersion=True, wavelength_A=.71073, wght=[.04,.3,0,0,0,1/3],
                    refine_extinction=True, extinction_start=.002)
        def summary():
            return ' '.join(observation_lines({'observation':opts}))
        self.assertIn('dispersion on',summary())
        self.assertIn('SHELXL WGHT 0.04 0.3',summary())
        self.assertIn('start 0.002 (not fitted yet)',summary())
        self.assertNotIn('+/-',summary())
        opts.update(extinction=.012,extinction_esd=.03205)
        self.assertIn('fitted 0.012 +/- 0.0321 (conditional)',summary())
        opts.update(wght=None,refine_extinction=False)
        self.assertIn('1/σ²(I)',summary())
        self.assertIn('extinction: off',summary())

    def test_preview_and_opt_in_without_modifying_main_job(self):
        from PySide6.QtCore import QEvent
        from lamagoet_qt.disorder_dialog import DisorderHarDialog
        d=DisorderHarDialog()
        self.assertFalse(d.start.isEnabled());d.output.setText('/tmp/fresh-disorder-test')
        d.show_preview(preview());self.assertFalse(d.start.isEnabled())
        d.confirm.setChecked(True);self.assertEqual(d.start.isEnabled(),os.name!='nt')
        text=d.summary.toPlainText();self.assertIn('independent population parameters: 1',text)
        self.assertIn('NOT independent atomic variables',text);self.assertIn('C1A: 0.35',text)
        d.show_preview(preview()|{'riding':dict(model='geometry_response',groups=2,linked_H_Uiso=True)})
        self.assertIn('Riding H: geometry_response; 2 explicit groups',d.summary.toPlainText())
        d.show_preview(preview()|{'can_continue':False});self.assertFalse(d.start.isEnabled())
        d.show_preview(preview());d.previous.setText('/changed');self.assertFalse(d.start.isEnabled())
        d.close();d.deleteLater();self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()

    def test_initial_mode_no_invented_esds_or_rank_and_invalidates_old_preview(self):
        from PySide6.QtCore import QEvent
        from lamagoet_qt.disorder_dialog import DisorderHarDialog
        d=DisorderHarDialog();d.previous.setText('/old/accepted');d.output.setText('/new/result')
        d.show_preview(preview());d.confirm.setChecked(True)
        d.mode.setCurrentIndex(1)
        self.assertFalse(d.start.isEnabled());self.assertEqual(d.previous.text(),'');self.assertFalse(d.confirm.isChecked())
        p=preview()|dict(source_mode='initial',site_scope='Full-cell sites',independent_parameters=None,
                        uncertainty='Starting populations only; no ESDs before fit')
        for row in p['orbits']+p['sites']:row['conditional_esd']=None
        d.show_preview(p);text=d.summary.toPlainText()
        self.assertIn('starting value; not fitted',text);self.assertIn('checked during first native fit',text)
        self.assertIn('Full-cell sites',text);self.assertNotIn('+/-',text)
        d.confirm.setChecked(True);self.assertEqual(d.start.isEnabled(),os.name!='nt')
        d.close();d.deleteLater();self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()


if __name__=='__main__':unittest.main()
