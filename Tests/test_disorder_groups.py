"""Explicit group editor controls, provenance, and input-only GUI lifecycle."""
from pathlib import Path
import copy
import json
import math
import os
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from lamagoet_qt import disorder_groups as model


def fixture(root):
    (root/'model.cif').write_text('data_unchanged_reference\n')
    (root/'observed.hkl').write_text('1 2 3 -2.5 1.2\n')
    spec = dict(schema=model.SCHEMA, input_cif='model.cif', observations='observed.hkl', basis_name='DZP',
        complete_molecules_confirmed=True, neutral_closed_shell_confirmed=True,
        explicit_joint_state_model_confirmed=True,
        fullcell=dict(site_labels=['C1', 'H1a', 'H1b', 'H2a', 'H2b'], atomic_numbers=[6,1,1,1,1],
                      fractional_sites=[[1.123456789012345, 0., 0.], [1., .1, 0.], [1., -.1, 0.], [1., 0., .1], [1., 0., -.1]]),
        assemblies=[dict(id='A', groups=[dict(id='a', sites=['H1a']), dict(id='b', sites=['H1b'])]),
                    dict(id='B', groups=[dict(id='a', sites=['H2a']), dict(id='b', sites=['H2b'])])],
        joint_states=[dict(choices={'A':a, 'B':b}, probability=p) for a,b,p in
                      [('a','a',.35),('a','b',.15),('b','a',.15),('b','b',.35)]],
        fit_options=dict(riding={'model':'geometry_response','site_images':[{'site':'H1a','lattice_translation':[1,0,0]}]},
                         priors=[{'type':'retained_explicit_definition'}]))
    path=root/'recipe.json'
    path.write_text(json.dumps(spec))
    return path, spec


class GroupEditor(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.path,self.spec=fixture(self.root)
        self.loaded=model.load_recipe(self.path);self.rows=model.assignments(self.spec)

    def test_roundtrip_preserves_exact_geometry_options_and_source(self):
        before={p.name:model.digest(p) for p in self.root.iterdir()}
        other=self.root/'elsewhere';other.mkdir()
        result=model.save_recipe(self.loaded,self.rows,self.spec['joint_states'],other/'new.json')
        out=json.loads((other/'new.json').read_text())
        for key in self.spec:
            if key not in ('input_cif','observations'):self.assertEqual(out[key],self.spec[key])
        for key in ('input_cif','observations'):self.assertEqual(out[key],str(self.root/self.spec[key]))
        self.assertEqual(before,{p.name:model.digest(p) for p in self.root.iterdir() if p.is_file()})
        self.assertFalse(result['source_QM_verified']);self.assertNotIn('covariance',result)
        self.assertIn('native_preparation_required',result['status'])

    def test_joint_correlations_explicit_without_product_assumption(self):
        states=copy.deepcopy(self.spec['joint_states'])
        for state,p in zip(states,[.4,.1,.1,.4]):state['probability']=p
        edited=model.edit_groups(self.spec,self.rows,states)
        self.assertEqual([s['probability'] for s in edited['joint_states']],[.4,.1,.1,.4])
        # Perfect correlation is also explicit: never generate missing states.
        selected=[dict(choices={'A':'a','B':'a'},probability=.5),dict(choices={'A':'b','B':'b'},probability=.5)]
        self.assertEqual(len(model.edit_groups(self.spec,self.rows,selected)['joint_states']),2)
        self.assertEqual(self.spec,self.loaded['spec'])

    def test_common_sites_and_whole_group_assignment(self):
        rows=[('C1','',''),('H1a','A','a'),('H1b','A','b'),('H2a','A','a'),('H2b','A','b')]
        states=[dict(choices={'A':g},probability=.5) for g in ('a','b')]
        out=model.edit_groups(self.spec,rows,states)
        self.assertEqual(out['assemblies'][0]['groups'][0]['sites'],['H1a','H2a'])
        self.assertNotIn('C1',str(out['assemblies']))
        self.assertEqual(out['fullcell'],self.spec['fullcell'])

    def test_invalid_probabilities_rejected_not_normalized(self):
        for probabilities in ([.3,.15,.15,.35],[.5,.5,0.,0.],[math.nan,.15,.15,.35],
                              [math.inf,.15,.15,.35],[-.1,.3,.4,.4],[True,.15,.15,.35]):
            states=copy.deepcopy(self.spec['joint_states'])
            for s,p in zip(states,probabilities):s['probability']=p
            with self.subTest(p=probabilities), self.assertRaises(ValueError):model.edit_groups(self.spec,self.rows,states)

    def test_missing_duplicate_unknown_states_and_partial_assignments_rejected(self):
        tests=[]
        states=copy.deepcopy(self.spec['joint_states']);states[1]['choices']=states[0]['choices'];tests.append(states)
        states=copy.deepcopy(self.spec['joint_states']);states[0]['choices'].pop('B');tests.append(states)
        states=copy.deepcopy(self.spec['joint_states']);states[0]['choices']['B']='missing';tests.append(states)
        for states in tests:
            with self.assertRaises(ValueError):model.edit_groups(self.spec,self.rows,states)
        for rows in (self.rows[::-1], [('C1','','a')]+self.rows[1:], [('C1','X','')]+self.rows[1:]):
            with self.assertRaises(ValueError):model.edit_groups(self.spec,rows,self.spec['joint_states'])

    def test_changed_sources_and_existing_destinations_rejected(self):
        with self.assertRaisesRegex(ValueError,'never overwritten'):
            model.save_recipe(self.loaded,self.rows,self.spec['joint_states'],self.path)
        link=self.root/'dangling.json';link.symlink_to(self.root/'missing')
        with self.assertRaisesRegex(ValueError,'never overwritten'):
            model.save_recipe(self.loaded,self.rows,self.spec['joint_states'],link)
        for source in (self.root/'model.cif',self.path):
            original=source.read_bytes();source.write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'changed'):
                model.save_recipe(self.loaded,self.rows,self.spec['joint_states'],self.root/'new.json')
            self.assertFalse((self.root/'new.json').exists());source.write_bytes(original)

    def test_other_schemas_and_duplicate_sites_not_reinterpreted(self):
        for change in [dict(schema='tonto_explicit_P1_disorder_group_job_v1'),dict(complete_molecules_confirmed=False)]:
            self.path.write_text(json.dumps(self.spec|change))
            with self.assertRaises(ValueError):model.load_recipe(self.path)
        bad=copy.deepcopy(self.spec);bad['assemblies'][0]['groups'][1]['sites']=['H1a']
        self.path.write_text(json.dumps(bad))
        with self.assertRaisesRegex(ValueError,'multiply assigned'):model.load_recipe(self.path)

    def test_unknown_nested_metadata_and_empty_groups_not_silently_discarded(self):
        for kind in ('assembly', 'group', 'empty'):
            bad=copy.deepcopy(self.spec)
            if kind=='assembly':bad['assemblies'][0]['independent']=True
            elif kind=='group':bad['assemblies'][0]['groups'][0]['charge']=1
            else:bad['assemblies'][0]['groups'].append(dict(id='empty',sites=[]))
            self.path.write_text(json.dumps(bad))
            with self.subTest(kind=kind),self.assertRaises(ValueError):model.load_recipe(self.path)


class GroupEditorDialog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PySide6.QtWidgets import QApplication
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        from lamagoet_qt.disorder_groups_dialog import DisorderGroupsDialog
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.root=Path(temp.name);self.path,self.spec=fixture(self.root)
        self.dialog=DisorderGroupsDialog();self.dialog.load_path(self.path)
        self.addCleanup(self.close_dialog)

    def close_dialog(self):
        from PySide6.QtCore import QEvent
        self.dialog.close();self.dialog.deleteLater()
        self.app.sendPostedEvents(None,QEvent.Type.DeferredDelete);self.app.processEvents()

    def test_exact_geometry_readonly_confirmation_and_no_job(self):
        from PySide6.QtCore import Qt
        d=self.dialog
        self.assertFalse(d.save.isEnabled())
        self.assertFalse(d.sites.item(0,0).flags() & Qt.ItemFlag.ItemIsEditable)
        self.assertFalse(d.sites.item(0,2).flags() & Qt.ItemFlag.ItemIsEditable)
        d.confirm.setChecked(True);self.assertTrue(d.save.isEnabled())
        d.states.item(0,2).setText('.35');self.assertFalse(d.save.isEnabled())
        d.confirm.setChecked(True)
        with patch('subprocess.Popen',side_effect=AssertionError('No external job from editor')):
            result=d.save_path(self.root/'new.json')
        self.assertFalse(result['source_QM_verified'])
        self.assertEqual(json.loads(Path(result['path']).read_text())['fullcell'],self.spec['fullcell'])

    def test_assembly_update_preserves_and_never_silently_drops_choices(self):
        d=self.dialog;original=d.state_rows()
        d.sync_columns();self.assertEqual(d.state_rows(),original)
        for row in (3,4):d.sites.item(row,3).setText('C')
        with self.assertRaisesRegex(ValueError,'Clear state choices'):d.sync_columns()
        self.assertEqual(d.state_rows(),original)
        for row in range(d.states.rowCount()):d.states.item(row,1).setText('')
        d.sync_columns();self.assertEqual(d.state_assemblies,['A','C'])
        self.assertTrue(all(d.cell(d.states,row,1)=='' for row in range(d.states.rowCount())))
        self.assertEqual([d.cell(d.states,r,2) for r in range(4)],['0.35','0.15','0.15','0.35'])

    def test_handoff_only_selects_recipe_and_invalidates_old_result(self):
        from lamagoet_qt.disorder_prepare_dialog import DisorderPrepareDialog
        from lamagoet_qt.disorder_groups_dialog import DisorderGroupsDialog
        p=DisorderPrepareDialog();p.recipe.setText('/previous.json');p.confirm.setChecked(True)
        def save_child(child):
            child.result={'path':str(self.root/'edited.json')}
        with patch.object(DisorderGroupsDialog,'exec',save_child):p.edit_selected()
        self.assertEqual(p.recipe.text(),str(self.root/'edited.json'))
        self.assertFalse(p.confirm.isChecked());self.assertIsNone(p.result)
        self.assertFalse(p.prepare.isEnabled());self.assertFalse(p.use_prepared.isEnabled())
        self.assertIn('not validated',p.status.text());self.assertFalse(p.busy())
        p.close();p.deleteLater();self.app.processEvents()


if __name__=='__main__':unittest.main()
