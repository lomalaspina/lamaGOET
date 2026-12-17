"""Exact-input discovery and safe counter/artifact restart, without an SCF."""
import gzip,json,os
from pathlib import Path
import subprocess,sys,tempfile,unittest
from unittest.mock import patch
import test_qc_reuse as legacy_fixture
from test_runner_regressions import RUNNERS,function_body
from lamagoet_qt import qc_archive_restart as restart

REPO=Path(__file__).resolve().parents[1]

class ArchiveRestartTest(unittest.TestCase):
    def setUp(self):
        legacy_fixture.ReuseTest.setUp(self)
        self.input.write_bytes((self.archive/'1.old.d12').read_bytes())

    def candidates(self):
        return restart.discover(self.source,'old',self.input,self.cif)

    def test_kred_required_only_for_checked_har(self):
        args = self.source, 'old', self.input, self.cif, 'gred+kred'
        self.assertFalse(restart.discover(*args)[0])
        self.assertTrue(self.candidates()[0])
        (self.archive/'1.old.KRED.gz').write_bytes(gzip.compress(b'kred'))
        candidate = restart.discover(*args)[0][0]
        record = restart.stage(candidate, self.source, 'new', self.input, self.cif, 2, 'gred+kred')
        self.assertEqual((self.source/'new.KRED').read_bytes(), b'kred')
        self.assertIn('KRED',record['restored_working_hashes'])

    def test_exact_only_and_success_required(self):
        candidates,rejected=self.candidates()
        self.assertEqual(len(candidates),1);self.assertFalse(rejected)
        original=self.input.read_text()
        for altered in [original.replace('POB','other'),original.replace('1 0 0 0','1 .01 0 0'),
                        original.replace('2 2','2 3')]:
            self.input.write_text(altered)
            self.assertFalse(self.candidates()[0])
        self.input.write_text(original)
        (self.archive/'1.old.out').write_text('SCF failed')
        self.assertFalse(self.candidates()[0])

    def test_other_job_archive_and_destination_counter(self):
        self.input.write_text(self.input.read_text().replace('old\n','new\n',1))
        c=restart.discover(self.source,'new',self.input,self.cif)[0][0]
        self.assertEqual(c['source_job'],'old')
        self.assertEqual(c['input_match'],'title_only')
        self.assertEqual(restart.resume_number(self.source,'new',c),2)
        (self.source/'6.tonto_cycle.new').mkdir()
        (self.source/'99.tonto_cycle.unrelated').mkdir()
        with self.assertRaisesRegex(ValueError,'new cycle'):
            restart.stage(c,self.source,'new',self.input,self.cif,2)
        self.assertEqual(restart.resume_number(self.source,'new',c),7)
        record=restart.stage(c,self.source,'new',self.input,self.cif,7)
        self.assertEqual(record['source_job'],'old')
        self.assertEqual(record['destination_job'],'new')
        self.assertEqual((self.source/'new.GRED').read_bytes(),self.gred)
        self.assertFalse((self.source/'old.GRED').exists())
        self.assertEqual(record['first_tonto_cycle'],7)
        self.assertEqual(record['next_new_scf_cycle'],7)
        (self.archive/'1.old.d12').write_bytes(self.input.read_bytes())
        good,bad=restart.discover(self.source,'new',self.input,self.cif)
        self.assertFalse(good)
        self.assertIn('hash',bad[0]['reason'])

    def test_labels_and_corrupt_density_refused(self):
        self.order['output_order'][0]['label']='H2';self.orderfile.write_text(json.dumps(self.order))
        self.assertFalse(self.candidates()[0])
        self.order['output_order'][0]['label']='H1';self.orderfile.write_text(json.dumps(self.order))
        (self.archive/'1.old.GRED.gz').write_bytes(b'invalid gzip')
        self.assertFalse(self.candidates()[0])

    def test_raw_density_reused_and_new_evidence_compressed(self):
        compressed=self.archive/'1.old.GRED.gz'
        raw=self.archive/'1.old.GRED';raw.write_bytes(gzip.decompress(compressed.read_bytes()));compressed.unlink()
        before={p:restart.sha(p) for p in self.archive.iterdir()}
        candidate=self.candidates()[0][0]
        self.assertIn('GRED',candidate['files'])
        record=restart.stage(candidate,self.source,'old',self.input,self.cif,2)
        new=Path(record['evidence_directory'])
        self.assertEqual(gzip.decompress((new/'2.old.GRED.gz').read_bytes()),self.gred)
        self.assertFalse((new/'2.old.GRED').exists())
        self.assertEqual((self.source/'old.GRED').read_bytes(),self.gred)
        self.assertEqual(before,{p:restart.sha(p) for p in before})
        self.assertEqual(len(self.candidates()[0]),1)
        self.assertFalse((self.source/'2.Crystal14.cycle.old').exists())

    def test_dual_density_representations_must_agree(self):
        raw=self.archive/'1.old.GRED';raw.write_bytes(self.gred)
        self.assertIn('GRED.gz',self.candidates()[0][0]['files'])
        raw.write_bytes(b'different density')
        candidates,rejected=self.candidates()
        self.assertFalse(candidates);self.assertIn('disagree',rejected[0]['reason'])

    def test_sole_element_label_alias_does_not_rename_current_cif(self):
        self.order['output_order'][0]['label']='H';self.orderfile.write_text(json.dumps(self.order))
        original=self.cif.read_bytes();c=self.candidates()[0][0]
        self.assertEqual(c['label_aliases'],{'H':'H1'})
        record=restart.stage(c,self.source,'old',self.input,self.cif,2)
        saved=json.loads((Path(record['evidence_directory'])/'2.old.atom-order.json').read_text())
        self.assertEqual(saved['output_order'],[{'label':'H1','atomic_number':1}])
        self.assertEqual(record['source_label_to_current_label'],{'H':'H1'})
        self.assertEqual(self.cif.read_bytes(),original)
        self.assertEqual(len(self.candidates()[0]),1)
        with self.assertRaises(ValueError):
            restart.archive_label_mapping([{'label':'H','atomic_number':1},{'label':'H2','atomic_number':1}],
                                          [{'label':'H1','atomic_number':1},{'label':'H2','atomic_number':1}])

    def test_raw_optional_kred_xml_and_symlink_rejection(self):
        for ext in ('KRED','XML'):(self.archive/f'1.old.{ext}').write_bytes(('valid '+ext).encode())
        candidate=self.candidates()[0][0]
        record=restart.stage(candidate,self.source,'old',self.input,self.cif,2)
        for ext in ('KRED','XML'):
            self.assertEqual((self.source/f'old.{ext}').read_bytes(),('valid '+ext).encode())
            self.assertTrue((Path(record['evidence_directory'])/f'2.old.{ext}.gz').exists())
        raw=self.archive/'1.old.GRED';raw.symlink_to(self.archive/'1.old.f9')
        with self.assertRaisesRegex(ValueError,'nonregular'):
            restart.inspect_archive(self.archive,'old',self.input,self.cif)

    def test_malformed_order_evidence_rejected_without_crashing_discovery(self):
        with self.assertRaisesRegex(ValueError,'identities'):
            restart.archive_label_mapping([{'label':'Ni','atomic_number':28},None],
                                          [{'label':'Ni1','atomic_number':28},{'label':'H1','atomic_number':1}])
        self.order['output_order']=[None];self.orderfile.write_text(json.dumps(self.order))
        candidates,rejected=self.candidates()
        self.assertFalse(candidates);self.assertIn('identities',rejected[0]['reason'])

    def test_explicit_xml_requires_xml_and_unknown_interface_is_rejected(self):
        self.assertFalse(restart.discover(self.source,'old',self.input,self.cif,'xml')[0])
        with gzip.open(self.archive/'1.old.XML.gz','wb') as f:f.write(b'<xml>fixture</xml>')
        c=restart.discover(self.source,'old',self.input,self.cif,'xml')[0][0]
        restart.stage(c,self.source,'old',self.input,self.cif,2,'xml')
        self.assertEqual((self.source/'old.XML').read_bytes(),b'<xml>fixture</xml>')
        with self.assertRaisesRegex(ValueError,'Unknown density interface'):
            restart.inspect_archive(self.archive,'old',self.input,self.cif,'automatic')

    def test_stage_preserves_source_and_never_reuses_existing_number(self):
        c=self.candidates()[0][0]
        before={p:restart.sha(p) for p in self.archive.iterdir()}
        (self.source/'old.out').write_text('old working output')
        number=restart.next_cycle(self.source,'old')
        self.assertEqual(number,2)
        record=restart.stage(c,self.source,'old',self.input,self.cif,number)
        self.assertEqual(record['new_cycle'],2)
        self.assertEqual((self.source/'old.GRED').read_bytes(),self.gred)
        saved=Path(record['evidence_directory'])
        self.assertEqual((saved/'previous-working-files/old.out').read_text(),'old working output')
        self.assertEqual(before,{p:restart.sha(p) for p in before})
        # Evidence alone is not a result. A real numbered result still blocks
        # the same number, including a partially populated result directory.
        (self.source/'2.tonto_cycle.old').mkdir()
        with self.assertRaisesRegex(ValueError,'new cycle'):
            restart.stage(c,self.source,'old',self.input,self.cif,number)

    def test_abandoned_hidden_attempts_do_not_advance_physical_cycle(self):
        evidence=self.source/'.lamagoet_qc_reuse';evidence.mkdir()
        for n in (3,4):
            old=evidence/f'{n}.tonto_cycle.old';old.mkdir()
            (old/'qc-reuse.json').write_text('{"legacy":true}')
        before={p:restart.sha(p) for p in evidence.rglob('*') if p.is_file()}
        self.assertEqual(restart.next_cycle(self.source,'old'),2)
        c=self.candidates()[0][0];attempts=[]
        for unused in range(3):
            record=restart.stage(c,self.source,'old',self.input,self.cif,2)
            attempts.append(Path(record['evidence_directory']))
            self.assertEqual(restart.next_cycle(self.source,'old'),2)
            self.assertEqual(record['current_scf_counter'],1)
            self.assertEqual(record['first_tonto_cycle'],2)
            self.assertEqual(record['next_new_scf_cycle'],2)
            self.assertEqual(before,{p:restart.sha(p) for p in before})
            before.update({p:restart.sha(p) for p in attempts[-1].rglob('*') if p.is_file()})
        self.assertEqual(len(set(attempts)),3)
        self.assertFalse((self.source/'2.tonto_cycle.old').exists())

    def test_real_result_paths_still_protected_and_bad_evidence_refused(self):
        for name in ('2.Crystal14.cycle.old','2.tonto_cycle.old'):
            p=self.source/name;p.write_text('incomplete result path')
            self.assertEqual(restart.next_cycle(self.source,'old'),3);p.unlink()
        evidence=self.source/'.lamagoet_qc_reuse';evidence.symlink_to(self.dest,target_is_directory=True)
        with self.assertRaisesRegex(ValueError,'Nonregular'):
            restart.next_cycle(self.source,'old')
        with self.assertRaisesRegex(ValueError,'Nonregular'):
            restart.evidence_directory(self.source,'old',2)

    def test_changed_source_and_later_tonto_archive(self):
        c=self.candidates()[0][0]
        (self.source/'5.tonto_cycle.old').mkdir()
        self.assertEqual(restart.next_cycle(self.source,'old'),6)
        (self.archive/'1.old.f9').write_text('changed')
        with self.assertRaisesRegex(ValueError,'changed'):
            restart.stage(c,self.source,'old',self.input,self.cif,6)
        self.assertFalse((self.source/'6.Crystal14.cycle.old').exists())

    def test_absent_optional_density_is_backed_up_not_reused(self):
        (self.source/'old.KRED').write_bytes(b'stale KRED')
        (self.source/'old.XML').write_bytes(b'stale XML')
        c=self.candidates()[0][0]
        record=restart.stage(c,self.source,'old',self.input,self.cif,2)
        archive=Path(record['evidence_directory'])
        for ext in ('KRED','XML'):
            self.assertFalse((self.source/f'old.{ext}').exists())
            self.assertEqual((archive/f'previous-working-files/old.{ext}').read_bytes(),f'stale {ext}'.encode())
        self.assertFalse((archive/'old.GRED').exists())
        self.assertEqual(restart.sha(self.source/'old.GRED'),record['restored_working_hashes']['GRED'])
        self.assertEqual(len(self.candidates()[0]),1)

    def test_nonregular_working_target_rejected_before_publication(self):
        victim=self.dest/'unrelated';victim.write_text('do not touch')
        (self.source/'old.KRED').symlink_to(victim)
        with self.assertRaisesRegex(ValueError,'Nonregular'):
            restart.stage(self.candidates()[0][0],self.source,'old',self.input,self.cif,2)
        self.assertFalse((self.source/'2.Crystal14.cycle.old').exists())
        self.assertEqual(victim.read_text(),'do not touch')

    def test_failed_working_replace_rolls_back_and_is_not_reusable(self):
        for ext in ('out','f9','f98','GRED'):(self.source/f'old.{ext}').write_text('old '+ext)
        before={p:restart.sha(p) for p in self.source.glob('old.*')}
        real_replace=os.replace
        def fail_third(src,dst):
            if Path(dst).name=='old.f98':raise OSError('simulated disk error')
            return real_replace(src,dst)
        with patch.object(restart.os,'replace',side_effect=fail_third):
            with self.assertRaisesRegex(OSError,'simulated'):
                restart.stage(self.candidates()[0][0],self.source,'old',self.input,self.cif,2)
        self.assertEqual(before,{p:restart.sha(p) for p in before})
        failed=list((self.source/'.lamagoet_qc_reuse').glob('*/FAILED_REUSE_TRANSACTION'))
        self.assertEqual(len(failed),1)
        self.assertEqual(restart.next_cycle(self.source,'old'),2)
        failed_before={p:restart.sha(p) for p in failed[0].parent.rglob('*') if p.is_file()}
        retry=restart.stage(self.candidates()[0][0],self.source,'old',self.input,self.cif,2)
        self.assertNotEqual(Path(retry['evidence_directory']),failed[0].parent)
        self.assertEqual(failed_before,{p:restart.sha(p) for p in failed_before})
        self.assertEqual(len(self.candidates()[0]),1)

    def test_actual_runner_yes_branch_skips_scf_and_numbers_first_fit(self):
        # Use the real runner's post-input dispatch, real archive discovery and
        # real restore. Only the modal answer and expensive TESTGEOM are stubbed.
        (self.dest/'sitecustomize.py').write_text(
            'from PySide6.QtWidgets import QMessageBox\n'
            'QMessageBox.question=lambda *a: QMessageBox.StandardButton.Yes\n')
        (self.source/'old.d12').write_bytes(self.input.read_bytes())
        original={p:restart.sha(p) for p in self.archive.iterdir()}
        for index,runner in enumerate(RUNNERS):
            t=runner.read_text()
            body=function_body(t,'TONTO_TO_CRYSTAL')
            begin=body.index('\tif ! _lamagoet_crystal_cycle_zero')
            end=body.index('\techo "Running Crystal, cycle number $I"',begin)
            branch=body[begin:end]
            increment=body[:body.index('if [[ "$SPACEGROUPHM"')]
            script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+f'''
_lamagoet_qc_python() {{ printf '%s\\n' '{sys.executable}'; }}
_lamagoet_crystal_cycle_zero() {{ test -s old.d12; }}
probe() {{
{branch}
echo SCF_WOULD_RUN
}}
JOBNAME=old
I=1; J=0
LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.old
probe || exit 7
printf 'before-fit %s %s\\n' "$I" "$J"
PROCESS_CIF() {{
{function_body(t,'PROCESS_CIF')}
SCFCALCPROG=Crystal14
POWDER_HAR=false
PROCESS_CIF
J=$((J+1))
printf 'first-tonto-cycle %s\\n' "$J"
unset LAMAGOET_FIRST_FIT_CIF LAMAGOET_INITIAL_CRYSTAL
next_scf_entry() {{
{increment}
printf 'following-scf-cycle %s\\n' "$I"
}}
next_scf_entry
test ! -e "$I.Crystal14.cycle.$JOBNAME" || exit 8
mkdir "$J.tonto_cycle.$JOBNAME"
printf 'data_previous_asu\n' > "$J.tonto_cycle.$JOBNAME/$J.$JOBNAME.archive.cif"
PROCESS_CIF
J=$((J+1))
printf 'following-tonto-cycle %s\\n' "$J"
'''
            p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True,
                timeout=30,env=dict(os.environ,DISPLAY=':fixture',PYTHONPATH=str(self.dest)+':'+str(REPO)))
            self.assertEqual(p.returncode,0,p.stderr)
            number=2
            self.assertIn(f'before-fit {number-1} {number-1}',p.stdout)
            self.assertIn(f'first-tonto-cycle {number}',p.stdout)
            self.assertNotIn('SCF_WOULD_RUN',p.stdout)
            self.assertIn(f'following-scf-cycle {number}',p.stdout)
            self.assertIn(f'following-tonto-cycle {number+1}',p.stdout)
            self.assertIn('0.tonto_cycle.old/0.old.fractional.cif1',(self.source/'stdin').read_text())
            self.assertIn(f'{number}.tonto_cycle.old/{number}.old.archive.cif',(self.source/'stdin').read_text())
            (self.source/f'{number}.tonto_cycle.old/{number}.old.archive.cif').unlink()
            (self.source/f'{number}.tonto_cycle.old').rmdir()
            self.assertEqual((self.source/'old.GRED').read_bytes(),self.gred)
            receipts=list((self.source/'.lamagoet_qc_reuse').glob('*/qc-reuse.json'))
            self.assertEqual(len(receipts),index+1)
            self.assertTrue(all(json.loads(p.read_text())['new_cycle']==2 for p in receipts))
            self.assertFalse((self.source/f'{number}.Crystal14.cycle.old').exists())
        self.assertEqual(original,{p:restart.sha(p) for p in original})

    def test_actual_runner_raw_yes_branch_skips_scf_and_numbers_first_fit(self):
        compressed=self.archive/'1.old.GRED.gz'
        (self.archive/'1.old.GRED').write_bytes(gzip.decompress(compressed.read_bytes()))
        compressed.unlink()
        self.test_actual_runner_yes_branch_skips_scf_and_numbers_first_fit()

    def test_prompt_defaults_no_and_no_display_never_reuses(self):
        from PySide6.QtWidgets import QApplication,QMessageBox
        app=QApplication.instance() or QApplication([])
        c=self.candidates()[0][0]
        with patch.dict(os.environ,{'DISPLAY':':test'}),patch.object(QMessageBox,'question',return_value=QMessageBox.StandardButton.No) as ask:
            self.assertFalse(restart.question(c,2))
            self.assertEqual(ask.call_args.args[-1],QMessageBox.StandardButton.No)
            self.assertIn('cycle 2',ask.call_args.args[2])
        with patch.dict(os.environ,{},clear=True):self.assertFalse(restart.question(c,2))

    def test_no_branch_preserves_zero_and_counters_without_overwrite(self):
        (self.source/'old.d12').write_bytes(self.input.read_bytes())
        original={p:restart.sha(p) for p in self.source.rglob('*') if p.is_file()}
        script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+'''
JOBNAME=old; I=1; J=0
_lamagoet_initial_archive_directory || exit 3
printf '%s\n' "$LAMAGOET_ZERO_DIRECTORY" > zero-path
QC_ARCHIVE_DISCOVERY=false
_lamagoet_try_completed_crystal
status=$?
printf '%s %s %s\n' "$status" "$I" "$J"
'''
        p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'2 1 0')
        self.assertIn('No SCF was started',p.stderr)
        self.assertNotEqual((self.source/'zero-path').read_text().strip(),'0.tonto_cycle.old')
        self.assertEqual(original,{p:restart.sha(p) for p in original})

    def test_new_directory_no_match_keeps_first_cycle(self):
        self.archive.rename(self.dest/self.archive.name)
        script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+'''
JOBNAME=old; I=1; J=0
LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.old
QC_ARCHIVE_DISCOVERY=false
_lamagoet_try_completed_crystal
printf '%s %s %s\n' "$?" "$I" "$J"
'''
        p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'1 1 0')

    def test_declined_real_prompt_branch_never_advances_or_starts_scf(self):
        (self.source/'old.d12').write_bytes(self.input.read_bytes())
        (self.dest/'sitecustomize.py').write_text('from PySide6.QtWidgets import QMessageBox\nQMessageBox.question=lambda *a: QMessageBox.StandardButton.No\n')
        script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+f'''
_lamagoet_qc_python() {{ printf '%s\\n' '{sys.executable}'; }}
JOBNAME=old; I=1; J=0; LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.old
_lamagoet_try_completed_crystal
printf '%s %s %s\\n' "$?" "$I" "$J"
'''
        p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True,timeout=30,
            env=dict(os.environ,DISPLAY=':test',PYTHONPATH=str(self.dest)+':'+str(REPO)))
        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'2 1 0')
        self.assertIn('declined',p.stderr);self.assertIn('No SCF was started',p.stderr)
        self.assertFalse((self.source/'2.Crystal14.cycle.old').exists())

    def test_failed_identity_or_missing_display_never_advances_counters(self):
        (self.source/'old.d12').write_bytes(self.input.read_bytes())
        script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+f'''
_lamagoet_qc_python() {{ printf '%s\\n' '{sys.executable}'; }}
JOBNAME=old; I=1; J=0; LAMAGOET_ZERO_DIRECTORY=0.tonto_cycle.old
_lamagoet_try_completed_crystal
printf '%s %s %s\\n' "$?" "$I" "$J"
'''
        environment=dict(os.environ,PYTHONPATH=str(REPO))
        environment.pop('DISPLAY',None);environment.pop('WAYLAND_DISPLAY',None)
        for label,reason in [('H1','no graphical display'),('H2','atom labels do not match')]:
            self.order['output_order'][0]['label']=label;self.orderfile.write_text(json.dumps(self.order))
            original={p:restart.sha(p) for p in self.archive.iterdir()}
            p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True,
                             timeout=30,env=environment)
            self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'2 1 0')
            self.assertIn(reason,p.stderr);self.assertIn('No SCF was started',p.stderr)
            self.assertFalse((self.source/'2.Crystal14.cycle.old').exists())
            self.assertEqual(original,{p:restart.sha(p) for p in original})

    def test_unsupported_workflows_keep_original_counters(self):
        for options in ('unset LAMAGOET_ZERO_DIRECTORY',
                        'LAMAGOET_ZERO_DIRECTORY=zero; POWDER_HAR=true',
                        'LAMAGOET_ZERO_DIRECTORY=zero; XCW_MODE=periodic; XCWONLY=true',
                        'LAMAGOET_ZERO_DIRECTORY=zero; XCW_MODE=periodic; XWR=true'):
            script=f'source "{REPO}/lamagoet_shell_env.sh"\n'+f'''
I=1; J=0; JOBNAME=old
{options}
_lamagoet_qc_python() {{ echo unexpected-call >&2; return 2; }}
_lamagoet_try_completed_crystal
printf '%s %s %s\\n' "$?" "$I" "$J"
'''
            p=subprocess.run(['bash','-c',script],cwd=self.source,text=True,capture_output=True)
            self.assertEqual(p.stdout.strip(),'1 1 0');self.assertNotIn('unexpected-call',p.stderr)

    def test_cycle_geometry_respects_qc_scope(self):
        """Run the actual CIF selectors, not any QC executable."""
        periodic = {'Crystal14', 'CP2K'}
        molecular = {'Tonto', 'Gaussian', 'Orca', 'OCC', 'elmodb', 'optgaussian', 'optorca'}
        prefix = '2.tonto_cycle.sample/2.sample.'
        (self.dest / '2.tonto_cycle.sample').mkdir()
        for suffix in ('fractional.cif1', 'cartesian.cif2', 'archive.cif'):
            (self.dest / (prefix + suffix)).write_text('data_' + suffix)
            (self.dest / ('sample.' + suffix)).write_text('data_' + suffix)
        for runner in RUNNERS:
            text = runner.read_text()
            definitions = '\n'.join(name+'(){\n'+function_body(text, name)
                                    for name in ('PROCESS_CIF', 'PROCESS_FINAL_REFINED_CIF',
                                                 '_lamagoet_publish_latest_cif'))
            script = definitions + r'''
unset LAMAGOET_FIRST_FIT_CIF
JOBNAME=sample J=2 POWDER_HAR=false COMPLETESTRUCT=true EXPLICITMOL=true
LAMAGOET_LIVE_CIF_DIRECTORY=/fake LAMAGOET_LIVE_CIF_SERVER=fake
SCFCALCPROG=$1 _joint_positive_har=$2
scp() { printf '%s\n' "$8"; }
PROCESS_CIF
PROCESS_FINAL_REFINED_CIF
_lamagoet_publish_latest_cif
'''
            for program in sorted(periodic | molecular):
                for joint in ('true','false'):
                    with self.subTest(runner=runner.name, program=program, joint=joint):
                        result = subprocess.run(['bash','-c',script,'test',program,joint],
                                                cwd=self.dest,text=True,capture_output=True)
                        self.assertEqual(result.returncode,0,result.stderr)
                        fit = 'archive.cif' if program in periodic and joint=='false' else 'fractional.cif1'
                        final = 'cartesian.cif2' if program in {'Gaussian','Orca','OCC','elmodb'} else fit
                        stdin = self.dest/'stdin'
                        paths = [line.split()[-1] for line in stdin.read_text().splitlines()
                                 if 'file_name=' in line]
                        stdin.unlink()
                        self.assertEqual(paths,[prefix + fit, prefix + final])
                        published = 'archive.cif' if program in periodic else 'cartesian.cif2'
                        self.assertEqual(result.stdout.splitlines(), ['sample.' + published]*2)

    def test_no_cross_scope_fallback(self):
        # A missing periodic archive must not be replaced by a generated
        # fragment, and a missing molecular fragment must not publish an ASU.
        folder=self.dest/'3.tonto_cycle.demo'
        folder.mkdir()
        (folder/'3.demo.fractional.cif1').write_text('data_fragment')
        (self.dest/'demo.archive.cif').write_text('data_asu')
        for runner in RUNNERS:
            text=runner.read_text()
            defs='\n'.join(name+'(){\n'+function_body(text,name)
                           for name in ('PROCESS_CIF','_lamagoet_publish_latest_cif'))
            script=defs+'''
unset LAMAGOET_FIRST_FIT_CIF
JOBNAME=demo J=3 POWDER_HAR=false SCFCALCPROG=$1
LAMAGOET_LIVE_CIF_DIRECTORY=/fake LAMAGOET_LIVE_CIF_SERVER=fake
scp() { echo unexpected; }
_lamagoet_publish_latest_cif
PROCESS_CIF
'''
            for program in ('Gaussian','Crystal14','CP2K'):
                result=subprocess.run(['bash','-c',script,'test',program],
                                      cwd=self.dest,text=True,capture_output=True)
                inp=self.dest/'stdin'
                if program=='Gaussian':
                    self.assertEqual(result.returncode,0,result.stderr)
                    self.assertNotIn('unexpected',result.stdout)
                    self.assertIn('3.demo.fractional.cif1',inp.read_text())
                else:
                    self.assertEqual(result.returncode,2,result.stderr)
                    self.assertIn('Missing previous periodic HAR asymmetric unit',result.stderr)
                    self.assertNotIn('file_name=',inp.read_text())
                inp.unlink()

    def test_first_fit_uses_selected_initial_cif_not_stale_cycle(self):
        for runner in RUNNERS:
            body=function_body(runner.read_text(),'PROCESS_CIF')
            script='PROCESS_CIF(){\n'+body+'''\nPOWDER_HAR=false
SCFCALCPROG=Crystal14
J=4
JOBNAME=old
LAMAGOET_FIRST_FIT_CIF=.lamagoet_initial_inputs/current/0.old.fractional.cif1
PROCESS_CIF
'''
            p=subprocess.run(['bash','-c',script],cwd=self.dest,text=True,capture_output=True)
            self.assertEqual(p.returncode,0,p.stderr)
            text=(self.dest/'stdin').read_text()
            self.assertIn('.lamagoet_initial_inputs/current/0.old.fractional.cif1',text)
            self.assertNotIn('4.tonto_cycle',text)
            (self.dest/'stdin').unlink()

if __name__=='__main__':unittest.main()
