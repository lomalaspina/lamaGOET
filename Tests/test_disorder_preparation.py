"""Input-only GUI lifecycle; no quantum or refinement subprocess is launched."""
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt import disorder_preparation as prep


def summary():
    return dict(schema='lamagoet_disorder_preparation_summary_v1',status='prepared_complete_sources_not_run',
        states=2,QM_representatives=1,free_population_parameters=0,starting_orbit_weights=[1.],
        electrons_per_representative=[10],riding_model=None,riding_groups=0,
        source_QM_verified=False,self_consistent_HAR=False,source_run='/new/source-run',
        fit_plan='/new/fit-plan.json',limitations=['Explicit neutral molecular RHF only'])


class PopulationInformation(unittest.TestCase):
    def audit(self, labels, rows):
        from lamagoet_qt.disorder_populations import occupancy_information
        count = max(labels)+1
        info = dict(orbit_index=labels, index_base=0, occupancy_map=[
            [sum(row[i] for i,o in enumerate(labels) if o==j)/labels.count(j)
             for j in range(count)] for row in rows])
        record = dict(free_population_parameters=count-1, starting_orbit_weights=[1/count]*count,
                      orbits=info)
        return occupancy_information(record, dict(membership=[[bool(v) for v in row] for row in rows],
                                                   site_labels=list(range(len(rows)))))

    def test_complement_and_symmetry_fixed(self):
        methyl = [[1,0]]*4+[[0,1]]*4+[[1,1]]
        self.assertEqual(self.audit([0,1],methyl),dict(rank=1,undetermined=0))
        self.assertEqual(self.audit([0,0],methyl),dict(rank=0,undetermined=0))

    def test_full_joint_states_with_and_without_symmetry_exchange(self):
        sites = [[1,1,0,0],[0,0,1,1],[1,0,1,0],[0,1,0,1]]
        self.assertEqual(self.audit([0,1,2,3],sites),dict(rank=2,undetermined=1))
        self.assertEqual(self.audit([0,1,1,2],sites),dict(rank=1,undetermined=1))
        # The dependent orbit may have size two.
        self.assertEqual(self.audit([0,2,2,1],sites),dict(rank=1,undetermined=1))

    def test_nonbinary_orbit_sizes_and_malformed_record(self):
        sites = [[1,0,0,0,1,0],[0,1,0,1,0,0],[0,0,1,0,0,1]]
        self.assertEqual(self.audit([0,1,1,2,2,2],sites),dict(rank=1,undetermined=1))
        self.assertEqual(self.audit([0,1,1,2,2,2],sites+[[0,0,0,1,0,0]]),dict(rank=2,undetermined=0))
        from lamagoet_qt.disorder_populations import occupancy_information
        with self.assertRaisesRegex(ValueError,'Inconsistent'):
            occupancy_information(dict(orbits=dict(orbit_index=[0,0],index_base=0,occupancy_map=[[1.]]),
                starting_orbit_weights=[1.],free_population_parameters=0),
                dict(membership=[[True,False]],site_labels=['H1']))


class Preparation(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name);self.tools=self.root/'tools';self.tools.mkdir()
        for name in ['disorder_har.py','disorder_har_consistency.py','disorder_group_prepare.py',
                     'disorder_general_prepare.py','disorder_fullcell_workflow.py']:
            (self.tools/name).write_text('# fake validated tool\n')
        self.data=dict(installed_sha256={p.name:prep.digest(p) for p in self.tools.iterdir()},python=sys.executable,
            source_executable=sys.executable,fit_executable=sys.executable,basis_library=str(self.root),
            source_executable_sha256=prep.digest(sys.executable),fit_executable_sha256=prep.digest(sys.executable))
        self.manifest=self.tools/'deployment.json';self.save()
        self.recipe=self.root/'recipe.json';self.recipe.write_text('{}')
        self.output=self.root/'new'
    def save(self):self.manifest.write_text(json.dumps(self.data))
    def native(self,command,**kwargs):
        self.assertEqual(command[1],'-c');self.assertIn('prepare_general_job',command[2])
        self.assertNotIn('run_disorder_conditional_source',command);self.assertNotIn('shell',kwargs)
        self.output.mkdir()
        (self.output/'fit-plan.json').write_text(json.dumps(dict(riding=dict(model='geometry_response',groups=[{},{}]))))
        (self.output/'fullcell-sources.json').write_text(json.dumps(dict(site_labels=['N1','H1','H2'],membership=[[True,True],[True,False],[False,True]])))
        record=dict(status='prepared_complete_sources_not_run',source_QM_verified=False,self_consistent_HAR=False,
                    recipe=str(self.recipe),recipe_sha256=prep.digest(self.recipe),starting_orbit_weights=[1.],
                    free_population_parameters=0,electrons_per_representative=[10],limitations=['Test scope'],
                    generated_sha256={p.name:prep.digest(p) for p in self.output.iterdir()})
        (self.output/'preparation.json').write_text(json.dumps(record))
        return subprocess.CompletedProcess(command,0,json.dumps(record),'')
    def test_prepares_and_records_without_QM_or_HAR_claim(self):
        with patch.object(prep.subprocess,'run',side_effect=self.native) as run:
            result=prep.prepare_recipe(self.manifest,self.recipe,self.output)
        self.assertEqual(run.call_count,1);self.assertEqual(result['states'],2)
        self.assertEqual(result['free_population_parameters'],0);self.assertEqual(result['riding_groups'],2)
        self.assertFalse(result['source_QM_verified']);self.assertFalse(result['self_consistent_HAR'])
        self.assertNotIn('covariance',result);self.assertEqual(json.loads((self.output/'gui-preparation.json').read_text()),result)
    def test_output_and_deployment_guards_before_subprocess(self):
        for output in (self.tools/'new',self.root/'missing'/'new',self.recipe):
            with patch.object(prep.subprocess,'run') as run,self.assertRaises(ValueError):
                prep.prepare_recipe(self.manifest,self.recipe,output)
            run.assert_not_called()
    def test_compatible_hashed_preparer_required(self):
        self.data['installed_sha256'].pop('disorder_general_prepare.py');self.save()
        with patch.object(prep.subprocess,'run') as run,self.assertRaisesRegex(ValueError,'lacks validated'):
            prep.prepare_recipe(self.manifest,self.recipe,self.output)
        run.assert_not_called()
    def test_observation_controls_require_hashed_deployment(self):
        self.recipe.write_text(json.dumps({'fit_options':{'observation_model':{
            'refine_extinction':True,'extinction_start':.002,'wght':None,
            'uncorrected_intensities_confirmed':True}}}))
        with patch.object(prep.subprocess,'run') as run:
            with self.assertRaisesRegex(ValueError,'WGHT/EXTI'):
                prep.prepare_recipe(self.manifest,self.recipe,self.output)
            run.assert_not_called()
            self.assertFalse(self.output.exists())
        module=self.tools/'disorder_observation_contract.py'
        module.write_text('# synthetic module')
        self.data['installed_sha256'][module.name]=prep.digest(module)
        self.save()
        with patch.object(prep.subprocess,'run',side_effect=self.native) as run:
            prep.prepare_recipe(self.manifest,self.recipe,self.output)
            run.assert_called_once()
    def test_failed_native_preparation_is_not_promoted(self):
        with patch.object(prep.subprocess,'run',return_value=subprocess.CompletedProcess([],2,'','invalid group')):
            with self.assertRaisesRegex(ValueError,'invalid group'):prep.prepare_recipe(self.manifest,self.recipe,self.output)
        self.assertFalse(self.output.exists())
    def test_changed_recipe_and_generated_input_rejected(self):
        for kind in ('recipe','input'):
            self.output=self.root/kind
            def corrupt(*a,**kw):
                result=self.native(*a,**kw)
                if kind=='recipe':self.recipe.write_text('{"changed":true}')
                else:(self.output/'fit-plan.json').write_text('{}')
                return result
            with patch.object(prep.subprocess,'run',side_effect=corrupt),self.assertRaisesRegex(ValueError,'changed'):
                prep.prepare_recipe(self.manifest,self.recipe,self.output)
            self.assertFalse((self.output/'gui-preparation.json').exists())
    def test_no_silent_QM_promotion_or_electron_rounding(self):
        process=self.native([sys.executable,'-c',prep.PREPARE_CODE])
        record=json.loads(process.stdout)
        for change in (dict(source_QM_verified=True),dict(self_consistent_HAR=True),dict(electrons_per_representative=[9])):
            with self.assertRaises(ValueError):prep.preparation_summary(self.output,record|change)


class PreparationDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])
    def test_explicit_confirmation_and_no_automatic_HAR_selection(self):
        from PySide6.QtCore import QEvent
        from lamagoet_qt.disorder_prepare_dialog import DisorderPrepareDialog
        d=DisorderPrepareDialog(deployment_file='/tools/deployment.json')
        d.recipe.setText('/recipe.json');d.output.setText('/new');self.assertFalse(d.prepare.isEnabled())
        d.confirm.setChecked(True);self.assertEqual(d.prepare.isEnabled(),os.name!='nt')
        d.show_result(summary());self.assertFalse(d.prepare.isEnabled())
        text=d.summary.toPlainText();self.assertIn('NOT RUN',text);self.assertIn('No fitted parameters or ESDs',text)
        self.assertNotIn('+/-',text);self.assertIn('Independent group-population parameters: 0',text)
        d.show_result(dict(summary(),free_population_parameters=2,occupancy_information=dict(rank=1,undetermined=1)))
        self.assertIn('constrain 1 of 2',d.summary.toPlainText())
        self.assertIn('Different joint populations',d.summary.toPlainText())
        d.output.setText('/different');self.assertFalse(d.confirm.isChecked());self.assertIsNone(d.result)
        d.close();d.deleteLater();self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()
    def test_completed_source_claim_not_accepted_as_preparation(self):
        from PySide6.QtCore import QEvent
        from lamagoet_qt.disorder_prepare_dialog import DisorderPrepareDialog
        d=DisorderPrepareDialog()
        with self.assertRaisesRegex(ValueError,'unrun'):d.show_result(summary()|dict(source_QM_verified=True))
        d.close();d.deleteLater();self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()


if __name__=='__main__':unittest.main()
