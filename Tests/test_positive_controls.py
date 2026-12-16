"""Positive-model selectors, persistence, native mapping and fail-closed runner."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from lamagoet_qt.positive_options import configuration,make_namelist,target_labels
from lamagoet_qt.curved_job import validate_options,prepare,run,make_stdin
from lamagoet_qt.options_schema import complete_job_options
from lamagoet_qt.job_options import save_job_options,load_job_options

class PositiveOptionsTest(unittest.TestCase):
    def options(self,model='shared_u_mixture',**kw):
        return complete_job_options(dict(CURVED_MODEL=model,CURVED_ELECTRONIC_SOURCE='iam',
            POSITIVE_TARGET='C1',CURVED_LOCAL_U_CONFIRMED='true',
            TONTO_REFINEMENT_TARGET='f2',FCUT='0',CIF=str(Path(__file__).parent/'inputs/calc.cif'),HKL='data.hkl',TONTO='/bin/true')|kw)
    def test_mapping_and_roundtrip(self):
        for model,dim,count in [('shared_u_mixture','3',4),('independent_overtone','2',6),('independent_overtone','3',7)]:
            o=self.options(model,OVERTONE_DIMENSIONS=dim)
            validate_options(o);c=configuration(o)
            self.assertEqual(c['shape_parameter_count'],count)
            nml=make_namelist(o);self.assertIn('&positive_adp',nml)
            self.assertNotIn('pivot',nml);self.assertNotIn('winding',nml);self.assertNotIn('phases_rad',nml)
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'options';save_job_options(p,o)
                self.assertEqual(make_namelist(load_job_options(p)),nml)
    def test_special_points_not_assumed_singular(self):
        c=configuration(self.options(MIXTURE_POPULATION='.5'));self.assertEqual(c['population'],.5)
        c=configuration(self.options('independent_overtone',OVERTONE_COEFFICIENTS_3D='0 0 0'))
        self.assertEqual(c['overtones_A'],[0,0,0])
        c=configuration(self.options('independent_overtone',OVERTONE_AMPLITUDES_3D='0 .02 .03'))
        self.assertEqual(c['amplitudes_A'][0],0)  # Actual native rank decides; no GUI ESD.
    def test_invalid_inputs(self):
        for model,key,value in [
          ('shared_u_mixture','MIXTURE_POPULATION','0'),('shared_u_mixture','MIXTURE_POPULATION','1'),
          ('shared_u_mixture','MIXTURE_POPULATION','nan'),('shared_u_mixture','MIXTURE_AUTO_DIRECTION','yes'),
          ('shared_u_mixture','MIXTURE_SEPARATION','1 2'),
          ('independent_overtone','OVERTONE_DIMENSIONS','4'),
          ('independent_overtone','OVERTONE_AMPLITUDES_3D','-.1 .2 .3'),
          ('independent_overtone','OVERTONE_COEFFICIENTS_3D','.1 .1 0'),
          ('independent_overtone','OVERTONE_ORIENTATION','4 0 0'),
          ('independent_overtone','OVERTONE_ENABLED_3D','true no false')]:
            with self.subTest(key=key,value=value),self.assertRaises(ValueError):configuration(self.options(model,**{key:value}))
    def test_f_target_and_scalar_extinction(self):
        for kind in ('shared_u_mixture','independent_overtone'):
            o=self.options(kind,TONTO_REFINEMENT_TARGET='f',TONTO_WEIGHTING_SCHEME='sigma',
                           EXTI='yes',EXTINCTION_MODEL='zachariasen',FCUT='1.5',DISP='no')
            validate_options(o)
            self.assertIn("target_labels(1)='C1'",make_namelist(o))
            text=make_stdin(o).replace('= ', '=')
            for item in ('f_sigma_cutoff=1.5','i_sigma_cutoff=0','least_squares_target=f\n',
                         'refine_extinction=true','extinction_model=zachariasen'):
                self.assertIn(item,text)
            self.assertIn('refine_extinction=false',make_stdin(o|dict(EXTI='no')).replace('= ', '='))
            for invalid in (dict(EXTINCTION_MODEL='becker-coppens'),dict(TONTO_WEIGHTING_SCHEME='shelxl')):
                with self.assertRaises(ValueError):
                    validate_options(o|invalid)

    def test_one_observation_list_with_lambda_half(self):
        for kind in ('shared_u_mixture', 'independent_overtone'):
            o = self.options(kind, LAMBDA_HALF='true', LAMBDA_HALF_START='0.0', DISP='yes',
                             DISPERSION_COEFFICIENTS='Cl .3 .2 C .1 .1',
                             LAMBDA_HALF_DISPERSION_COEFFICIENTS='C .01 .02 Cl .05 .1')
            validate_options(o)
            deck = make_stdin(o).replace('= ', '=')
            self.assertEqual(deck.count('REDIRECT reflections.hkl'), 1)
            self.assertIn('refine_lambda_half=true', deck)
            self.assertIn('lambda_half_fraction=0', deck)
            self.assertIn('lambda_half_dispersion=', deck)
            self.assertIn('C .01 .02 Cl .05 .1', deck)
            for bad in (dict(LAMBDA_HALF_START='nan'),dict(LAMBDA_HALF_START='-0.1'),
                        dict(LAMBDA_HALF_DISPERSION_COEFFICIENTS='Cl .2 .1')):
                with self.assertRaises(ValueError):
                    validate_options(o | bad)
            self.assertNotIn('lambda_half', make_stdin(o | dict(LAMBDA_HALF='false')))

    def test_scope(self):
        for model in ('shared_u_mixture','independent_overtone'):
            validate_options(self.options(model,CURVED_LOCAL_U_CONFIRMED='false'))
            for key,value in [('POSITIVE_TARGET',''),('REFANHARM','true'),
                              ('TONTO_REFINEMENT_TARGET','unknown'),
                              ('H_POSITION_MODEL','riding'),('XCW','true')]:
                with self.subTest(model=model,key=key),self.assertRaises(ValueError):validate_options(self.options(model,**{key:value}))
    def test_one_authoritative_joint_target_table(self):
        for model in ('shared_u_mixture','independent_overtone'):
            o=self.options(model,POSITIVE_TARGETS='["C1","C2"]',POSITIVE_TARGET='ignored_old_label',
                           CURVED_ADDITIONAL_TARGETS='[{"target":"saved_angular_only"}]')
            validate_options(o);self.assertEqual(configuration(o)['target_labels'],['C1','C2'])
            nml=make_namelist(o);self.assertIn("target_labels(1)='C1'",nml);self.assertIn("target_labels(2)='C2'",nml)
            self.assertNotIn('target_label=',nml);self.assertNotIn('saved_angular',nml);self.assertNotIn('ignored',nml)
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'options';save_job_options(p,o)
                self.assertEqual(make_namelist(load_job_options(p)),nml)
        self.assertEqual(target_labels({'POSITIVE_TARGET':'C1'}),['C1'])
        self.assertEqual(target_labels({'POSITIVE_TARGET':'  V1  Ni1 '}),['V1','Ni1'])
        with self.assertRaises(ValueError):
            target_labels({'POSITIVE_TARGET':'V1 V1'})
        self.assertEqual(target_labels({'POSITIVE_TARGET':'C1','POSITIVE_TARGETS':'[]'}),[])
        for bad in ('["C1","C1"]','[""]','["C1 C2"]','[1]','{}','not json',json.dumps(['C'+str(i) for i in range(65)])):
            with self.subTest(bad=bad),self.assertRaises(ValueError):target_labels({'POSITIVE_TARGETS':bad})
    def test_joint_preparation_requires_native_capability_before_output(self):
        for model in ('shared_u_mixture','independent_overtone'):
            with tempfile.TemporaryDirectory() as d:
                root=Path(d);p=root/'options';(root/'data.hkl').write_text('1 2 3 -4 2\n')
                save_job_options(p,self.options(model,POSITIVE_TARGETS='["C1","C2"]'))
                def help_result(text):return subprocess.CompletedProcess([],0,text,'')
                with patch('lamagoet_qt.curved_job.subprocess.run',return_value=help_result('--positive-adp')):
                    with self.assertRaisesRegex(ValueError,'validated joint'):prepare(p)
                self.assertFalse((root/'curved-refinement').exists())
                self.assertFalse((root/'1.tonto_cycle.my_job').exists())
                with patch('lamagoet_qt.curved_job.subprocess.run',return_value=help_result('--positive-adp positive_adp_joint_targets_v1')):
                    out,rec=prepare(p)
                self.assertEqual(out,root/'1.tonto_cycle.my_job')
                self.assertEqual([t['target'] for t in rec['angular_targets']],['C1','C2'])
                self.assertIn("target_labels(2)='C2'",(out/'positive.nml').read_text())
                self.assertEqual((root/'data.hkl').read_text(),'1 2 3 -4 2\n')
    def test_prepare_and_input_preservation(self):
        for model in ('shared_u_mixture','independent_overtone'):
            with tempfile.TemporaryDirectory() as d:
                p=Path(d)/'options';(Path(d)/'data.hkl').write_text('1 2 3 -4 2\n')
                save_job_options(p,self.options(model))
                with self.assertRaisesRegex(ValueError,'does not provide --positive-adp'):prepare(p)
                self.assertFalse((Path(d)/'curved-refinement').exists())
                with patch('lamagoet_qt.curved_job.subprocess.run',return_value=subprocess.CompletedProcess([],0,'--positive-adp','')):
                    out,rec=prepare(p)
                    self.assertEqual(rec['command'],['/bin/true','--positive-adp','positive.nml'])
                    self.assertEqual(rec['positive_configuration']['model'],model)
                    self.assertIn('1 2 3 -4 2',(out/'reflections.hkl').read_text())
                    with self.assertRaises(FileExistsError):prepare(p)
                self.assertEqual((Path(d)/'data.hkl').read_text(),'1 2 3 -4 2\n')
    def test_total_U_guard_for_all_routes(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'data.hkl').write_text('1 2 3 -4 2\n')
            cif=root/'total.cif'
            cif.write_text(Path(self.options()['CIF']).read_text()+'\n_tonto_positive_model mixture\n')
            for model in ('shared_u_mixture','independent_overtone','lissajous'):
                p=root/'options';save_job_options(p,self.options(model,CIF=str(cif),LISSAJOUS_TARGET='C1'))
                with self.assertRaisesRegex(ValueError,'total-U CIF'):prepare(p)
    def test_authoritative_status(self):
        with tempfile.TemporaryDirectory() as d:
            out=Path(d);(out/'curved.summary').write_text('status converged\n')
            rec=dict(command=['fake'],job_timeout_seconds=10,result_prefix='positive')
            with patch('lamagoet_qt.curved_job.subprocess.run',return_value=subprocess.CompletedProcess([],0)):
                self.assertEqual(run(out,rec),2)
                for state,rc in [('fixed_parameter_evaluation',2),('not_converged',2),('converged',0)]:
                    (out/'positive.summary').write_text('status '+state+'\n');self.assertEqual(run(out,rec),rc)
    def test_controls_preserve_explicit_values_and_old_models(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.curved_controls import CurvedControls
        app=QApplication.instance() or QApplication([]);w=CurvedControls()
        for model in ('shared_u_mixture','independent_overtone'):
            w.load(self.options(model,MIXTURE_POPULATION='.41',MIXTURE_AUTO_DIRECTION='false',OVERTONE_COEFFICIENTS_3D='-.012 0 0'))
            self.assertFalse(w.positive.isHidden());self.assertTrue(w.lissajous.isHidden())
            self.assertTrue(w.fields['CURVED_PIVOT'].isHidden());self.assertTrue(w.additional.isHidden())
            self.assertTrue(w.source.isHidden());self.assertTrue(w.fields['CURVED_OUTPUT'].isHidden())
            self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'],'current_har')
            w.positive.advanced.setChecked(True)
            o=w.values();w.load(o);self.assertEqual(w.values(),o)
            self.assertEqual(w.positive.fields['MIXTURE_POPULATION'].text(),'.41')
            self.assertEqual(w.positive.fields['OVERTONE_COEFFICIENTS_3D'].text(),'-.012 0 0')
        w.model.setCurrentIndex(w.model.findData('lissajous'))
        self.assertTrue(w.positive.isHidden());self.assertFalse(w.lissajous.isHidden())
        w.load({'CURVED_MODEL':'off'});self.assertTrue(w.details.isHidden());self.assertTrue(w.positive.isHidden())
        w.close();app.processEvents()
    def test_table_edits_and_saved_angular_rows_stay_separate(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.curved_controls import CurvedControls
        app=QApplication.instance() or QApplication([]);w=CurvedControls()
        w.load(self.options(POSITIVE_TARGET='V1 Ni1',CURVED_MODEL='off'))
        self.assertEqual(json.loads(w.values()['POSITIVE_TARGETS']),['V1','Ni1'])
        w.load(self.options(POSITIVE_TARGET='C1'))
        self.assertNotIn('POSITIVE_TARGET',w.positive.fields)
        self.assertEqual(w.positive.targets.item(0,0).text(),'C1')
        w.positive.add_target('C2');o=w.values()
        self.assertEqual(json.loads(o['POSITIVE_TARGETS']),['C1','C2'])
        w.add_target();w.additional.item(0,0).setText('O1');w._changed()
        self.assertTrue(w.additional.isHidden());self.assertTrue(w.target_buttons.isHidden())
        o=w.values()
        validate_options(self.options(SCFCALCPROG='Crystal14',STOCKHOLDER_MODEL='periodic')|o)
        w.load(o)
        self.assertEqual(json.loads(w.values()['POSITIVE_TARGETS']),['C1','C2'])
        self.assertEqual(w.additional.item(0,0).text(),'O1')
        w.positive.targets.setCurrentCell(1,0);w.positive.remove_targets()
        self.assertEqual(json.loads(w.values()['POSITIVE_TARGETS']),['C1'])
        w.positive.targets.setCurrentCell(0,0);w.positive.remove_targets()
        w.load(w.values());self.assertEqual(w.positive.targets.rowCount(),0)
        w.close();app.processEvents()

if __name__=='__main__':unittest.main()
