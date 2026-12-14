#!/usr/bin/env python3
"""Restraint inventory tests; no source modification or scientific jobs."""
import json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QTableWidgetItem
from PySide6.QtCore import QEvent,QCoreApplication,Qt
from lamagoet_qt.restraint_table import parse_restraints,read_restraints,apply_distance_rows
from lamagoet_qt.riding_tab import RidingTab
from test_riding_table import cif,RES,recipe

class RestraintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_dang_distance_defaults_and_activation(self):
        labels=['C1','H1','O1']
        for prefix,sigma in [('',.04),('DEFS .015\n',.03)]:
            rows=parse_restraints(prefix+'DANG 2.1 C1 H1\nDANG 1.99 .06 H1 O1',labels)
            self.assertEqual([r['sigma'] for r in rows],[sigma,.06])
            groups=apply_distance_rows(recipe(),rows,labels)['fit_options']['distance_restraints']
            self.assertEqual([g['kind'] for g in groups],['DANG','DANG'])
            self.assertEqual([g['target_A'] for g in groups],[2.1,1.99])
        for line in ['DANG 21 C1 H1','DANG -1 C1 H1','DANG 2 C1','DANG 2 0 C1 H1','DANG_1 2 C1 H1']:
            with self.assertRaises(ValueError):
                apply_distance_rows(recipe(),parse_restraints(line,labels),labels)
        w=RidingTab(lambda:'')
        w.display_restraints([dict(kind='DFIX',value=1.5,sigma=.02,origin='manual',labels=labels[:2])])
        w.restraints.cellWidget(0,1).setCurrentText('DANG')
        row=w.restraint_rows()[0]
        self.assertEqual(row['sigma'],'0.04')
        self.assertIsNone(row['value'])
        self.assertFalse(row['selected'])
        w.close();w.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_values_defaults_pairs_and_continuation(self):
        rows=parse_restraints('DFIX 1.10 .03 C1 H1 =\n C1 H2 ! comment\nSADI C1 H1 C1 H2\nDEFS .025 .1\n',
                              ['C1','H1','H2'])
        self.assertEqual(len(rows),2);self.assertEqual(rows[0]['value'],1.1);self.assertEqual(rows[0]['sigma'],.03)
        self.assertEqual(rows[1]['sigma'],.025);self.assertEqual(rows[0]['labels'],['C1','H1','C1','H2'])
        self.assertEqual(rows[0]['issues'],[]);self.assertEqual(rows[1]['issues'],[])
        self.assertEqual(parse_restraints('SADI c1 h1 C1 H2',['C1','H1','H2'])[0]['sigma'],.02)
    def test_unsupported_not_silently_reinterpreted(self):
        for line in ('DFIX -1.2 C1 H1','DFIX 21.2 C1 H1','DFIX 1.2 0 C1 H1',
                     'SADI C1 H1 H1 C1','SADI C1 H1','SADI C1 H1 C1 H2_$1',
                     'SADI_1 C1 H1 C1 H2','SADI C1 H1 C1 > H3','DELU .01 C1 H1'):
            with self.subTest(line=line):self.assertTrue(parse_restraints(line,['C1','H1','H2','H3'])[0]['issues'])
        rows=parse_restraints('DEFS .02\nDEFS .04\nSADI C1 H1 C1 H2',['C1','H1','H2'])
        self.assertTrue(rows[0]['issues'])
        self.assertEqual(parse_restraints('+never-read.res\nREM DFIX 1.2 A B',[]),[])
        with self.assertRaises(ValueError):parse_restraints('DFIX 1.2 C1 =',['C1'])
    def test_exact_source_preserved_for_other_cards(self):
        rows=parse_restraints('SIMU .04 .08 1.7 C1 H1\nISOR .1 .2 C1\nDELU .01 C1 H1',['C1','H1'])
        self.assertEqual(rows[0]['numeric_values'],[.04,.08,1.7]);self.assertIn('1.7',rows[0]['source_text'])
        self.assertTrue(all(r['issues'] for r in rows));self.assertEqual(rows[2]['kind'],'DELU')
    def test_recipe_distance_mapping_and_image_preservation(self):
        p=recipe();row=dict(kind='SADI',value=None,sigma=.03,labels=['C1','H1','C1','H2'],issues=[])
        result=apply_distance_rows(p,[row],['C1','H1','H2'])
        self.assertNotIn('distance_restraints',p['fit_options']);self.assertEqual(result['assemblies'],p['assemblies'])
        self.assertEqual(result['fit_options']['riding'],p['fit_options']['riding'])
        group=result['fit_options']['distance_restraints'][0];group['pairs'][0]['images'][1]=[1,0,0]
        row['native_group']=group
        result=apply_distance_rows(p,[row],['C1','H1','H2'])
        self.assertEqual(result['fit_options']['distance_restraints'][0]['pairs'][0]['images'][1],[1,0,0])
        for changed in (dict(kind='DELU'),dict(value=1.2),dict(sigma=0),dict(labels=['C1','H1','C1','Missing'])):
            with self.assertRaises(ValueError):apply_distance_rows(p,[dict(row,**changed)],['C1','H1','H2'])
    def test_gui_inventory_edit_persist_and_refuse_silent_drop(self):
        with tempfile.TemporaryDirectory() as t:
            folder=Path(t);path=folder/'model.cif';cif(path,RES+'\nDFIX 1.1 .02 C1 H1\nSADI .03 C1 H1 C1 H2\n')
            before=path.read_bytes();self.assertEqual(len(read_restraints(path)),2)
            w=RidingTab(lambda:str(path));w.reload_cif();self.assertEqual(w.restraints.rowCount(),2)
            self.assertEqual(w.restraints.cellWidget(0,1).currentText(),'DFIX')
            w.restraints.setItem(0,2,QTableWidgetItem('1.12'));w.recipe=recipe();w.recipe_path=folder/'recipe.json'
            with patch.object(w,'error') as error:w.save_recipe();self.assertTrue(error.called)
            saved=folder/'table.json'
            with patch('lamagoet_qt.riding_tab.QFileDialog.getSaveFileName',return_value=(str(saved),'')):w.save_table()
            d=json.loads(saved.read_text());self.assertEqual(d['restraints'][0]['value'],'1.12')
            self.assertTrue(all(r['activation']=='not_applied_until_new_recipe_saved' for r in d['restraints']))
            w.restraints.item(0,0).setCheckState(Qt.CheckState.Checked)
            target=folder/'selected.json'
            with patch('lamagoet_qt.riding_tab.QFileDialog.getSaveFileName',return_value=(str(target),'')):w.save_recipe()
            written=json.loads(target.read_text());self.assertEqual(written['fit_options']['distance_restraints'][0]['target_A'],1.12)
            self.assertEqual(written['fit_options']['riding'],recipe()['fit_options']['riding'])
            self.assertEqual(path.read_bytes(),before)
            w.restraints.selectRow(0);w.remove_restraints();self.assertEqual(w.restraints.rowCount(),1)
            w.close();w.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

if __name__=='__main__':unittest.main()
