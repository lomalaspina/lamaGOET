#!/usr/bin/env python3
"""Synthetic, nonconfidential AFIX inventory/recipe/UI tests. No calculations."""
import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import gemmi
from PySide6.QtCore import Qt,QEvent,QCoreApplication
from PySide6.QtWidgets import QApplication,QTableWidgetItem,QMessageBox
from lamagoet_qt.riding_table import parse_res,read_cif_inventory,update_explicit_recipe,afix_description
from lamagoet_qt.riding_tab import RidingTab

RES='''TITL synthetic fixture only
SFAC C H O
UNIT 8 12 4 1 2 3
C1 1 .2 .3 .4 11 .03
AFIX 137 1.09
H1 2 .3 .3 .4 11 -1.5
H2 2 .2 .4 .4 11 -1.5
H3 2 .2 .3 .5 11 -1.5
AFIX 0
O1 3 .1 .3 .4 11 .03
HKLF 4
'''
def cif(path,res=RES):
    d=gemmi.cif.Document();b=d.add_new_block('synthetic')
    for k,v in zip(('length_a','length_b','length_c','angle_alpha','angle_beta','angle_gamma'),(10,10,10,90,90,90)):b.set_pair('_cell_'+k,str(v))
    b.set_pair('_space_group_name_H-M_alt',"'P 1'")
    loop=b.init_loop('_atom_site_',['label','type_symbol','fract_x','fract_y','fract_z','occupancy','U_iso_or_equiv'])
    for row in [('C1','C','.2','.3','.4','1','.03'),('H1','H','.3','.3','.4','1','.045'),
      ('H2','H','.2','.4','.4','1','.045'),('H3','H','.2','.3','.5','1','.045'),('O1','O','.1','.3','.4','1','.03')]:loop.add_row(list(row))
    if res is not None:b.set_pair('_shelx_res_file',gemmi.cif.quote(res))
    d.write_file(str(path))

def recipe():
    return dict(input_cif='model.cif',observations='reflections.hkl',assemblies=['unchanged'],fit_options=dict(
      riding=dict(model='geometry_response',site_images=[dict(site='H1',lattice_translation=[1,0,0])],angles_rad=[],
        groups=[dict(parent='C1',hydrogens=['H1','H2','H3'],neighbors=['O1'],geometry=13,mode=7,
          bond_length_A=1.08,Uiso_multiplier=1.5)])))

class TableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def test_res_explicit_groups_no_instruction_execution(self):
        a,g,w=parse_res(RES.replace('HKLF 4','+not-read.res\nHFIX 43 C2\nHKLF 4'))
        self.assertEqual(len(a),5);self.assertEqual(len(g),1);self.assertEqual(g[0]['code'],137)
        self.assertEqual(g[0]['parent'],'C1');self.assertEqual(g[0]['hydrogens'],['H1','H2','H3'])
        self.assertEqual(len(w),2)
        for code in (13,23,43,137,163):self.assertIn('Supported',afix_description(code))
        for code in (14,24,33,83,93,123,147,153,164,167,168,169,65):self.assertIn('Not implemented',afix_description(code))
        self.assertIn('Rigid-group pivot',afix_description(66))
    def test_inventory_embedded_identity_and_geometry(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'model.cif';cif(path);before=path.read_bytes();d=read_cif_inventory(path)
            self.assertEqual(path.read_bytes(),before);self.assertEqual(len(d['rows']),1)
            row=d['rows'][0];self.assertEqual(row['afix'],137);self.assertEqual(row['Uiso_multiplier'],1.5)
            self.assertEqual(row['issues'],[]);self.assertFalse(d['ordinary_HAR_changed'])
            cif(path,RES.replace('H1 2 .3','H1 2 .31'))
            self.assertIn('differs',read_cif_inventory(path)['rows'][0]['issues'][0])
            cif(path,None);d=read_cif_inventory(path);self.assertTrue(d['rows']);self.assertTrue(all(r['afix']==0 for r in d['rows']))
    def test_recipe_preserves_membership_and_images(self):
        original=recipe();saved=copy.deepcopy(original)
        row=dict(parent='C1',hydrogens=['H1','H2','H3'],neighbors=['O1'],afix=137,bond_length_A=1.1,Uiso_multiplier=1.5)
        result=update_explicit_recipe(original,[row]);self.assertEqual(original,saved)
        self.assertEqual(result['assemblies'],saved['assemblies']);self.assertEqual(result['fit_options']['riding']['site_images'],saved['fit_options']['riding']['site_images'])
        self.assertEqual(result['fit_options']['riding']['groups'][0]['bond_length_A'],1.1)
        for change in (dict(afix=147),dict(parent='missing'),dict(neighbors=[]),dict(Uiso_multiplier=None),dict(bond_length_A=-1)):
            with self.assertRaises(ValueError):update_explicit_recipe(original,[dict(row,**change)])
    def test_gui_read_edit_save_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);path=root/'model.cif';cif(path);w=RidingTab(lambda:str(path));w.reload_cif()
            self.assertEqual(w.table.rowCount(),1);self.assertEqual(w.rows()[0]['afix'],137)
            source=root/'recipe.json';source.write_text(json.dumps(recipe()));target=root/'new.json'
            with patch('lamagoet_qt.riding_tab.QFileDialog.getOpenFileName',return_value=(str(source),'')),patch('lamagoet_qt.riding_tab.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes):w.load_recipe()
            self.assertEqual(w.rows()[0]['bond_length_A'],1.09) # retain embedded explicit value
            self.assertEqual(w.rows()[0]['neighbors'],['O1'])
            w.table.item(0,0).setCheckState(Qt.CheckState.Checked)
            w.table.setItem(0,5,QTableWidgetItem('1.10'))
            with patch('lamagoet_qt.riding_tab.QFileDialog.getSaveFileName',return_value=(str(target),'')):w.save_recipe()
            data=json.loads(target.read_text());self.assertEqual(data['input_cif'],str(path))
            self.assertEqual(data['fit_options']['riding']['groups'][0]['bond_length_A'],1.10)
            before=target.read_bytes()
            with patch('lamagoet_qt.riding_tab.QFileDialog.getSaveFileName',return_value=(str(target),'')),patch.object(w,'error') as error:w.save_recipe();self.assertTrue(error.called)
            self.assertEqual(before,target.read_bytes());w.close();w.deleteLater();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)

    def test_linear163_explicit_group_and_guards(self):
        original=recipe();g=original['fit_options']['riding']['groups'][0]
        g.update(hydrogens=['H1'],neighbors=['C2'],geometry=16,mode=3)
        row=dict(parent='C1',hydrogens=['H1'],neighbors=['C2'],afix=163,bond_length_A=1.06,Uiso_multiplier=1.2)
        updated=update_explicit_recipe(original,[row]);out=updated['fit_options']['riding']['groups'][0]
        self.assertEqual((out['geometry'],out['mode']),(16,3))
        self.assertEqual(updated['assemblies'],original['assemblies'])
        self.assertEqual(updated['fit_options']['riding']['site_images'],original['fit_options']['riding']['site_images'])
        for change in (dict(afix=164),dict(afix=167),dict(neighbors=[]),dict(neighbors=['C2','C3']),dict(hydrogens=['H1','H2'])):
            with self.assertRaises(ValueError):update_explicit_recipe(original,[dict(row,**change)])
        text=RES.replace('AFIX 137 1.09','AFIX 163 1.06').replace('H2 2 .2 .4 .4 11 -1.5\n','').replace('H3 2 .2 .3 .5 11 -1.5\n','')
        _,groups,_=parse_res(text);self.assertEqual(groups[0]['code'],163)
        self.assertEqual(groups[0]['hydrogens'],['H1'])

if __name__=='__main__':unittest.main()
