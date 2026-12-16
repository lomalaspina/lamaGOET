"""Fragment display reduction and Tonto Cartesian displacement interoperability."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from pathlib import Path
import tempfile
import unittest
from lamagoet_qt.crystal import CrystalStructure, Cell

CIF = '''data_fragment
_cell_length_a 8
_cell_length_b 9
_cell_length_c 10
_cell_angle_alpha 90
_cell_angle_beta 103
_cell_angle_gamma 90
loop_
_space_group_symop_operation_xyz
'x,y,z'
'-x,-y,-z'
loop_
_atom_site_Cartn_label
_atom_site_Cartn_x
_atom_site_Cartn_y
_atom_site_Cartn_z
_atom_site_Cartn_U_iso_or_equiv
_atom_site_Cartn_occupancy
O6 1 2 3 .02 1
O6_img2 -1 -2 -3 .02 1
H6A 1 2 4 .03 1
loop_
_atom_site_Cartn_ADP2_U_label
_atom_site_Cartn_ADP2_U_11
_atom_site_Cartn_ADP2_U_22
_atom_site_Cartn_ADP2_U_33
_atom_site_Cartn_ADP2_U_12
_atom_site_Cartn_ADP2_U_13
_atom_site_Cartn_ADP2_U_23
O6 .01 .02 .04 .001 .002 .003
O6_img2 .01 .02 .04 .001 .002 .003
'''

class TontoViewerIdentity(unittest.TestCase):
    def test_live_cif_prefers_periodic_asu_but_keeps_molecular_cluster(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.main_window import MainWindow, PROGRAMS
        app=QApplication.instance() or QApplication([])
        for _,program in PROGRAMS:
            with self.subTest(program=program), tempfile.TemporaryDirectory() as d:
                root=Path(d)
                w=MainWindow(root/'job_options.txt')
                w.program.setCurrentIndex(w.program.findData(program))
                w.job_name.setText('demo')
                w.follow_latest_cif.setChecked(True)
                initial=root/'initial.cif2'
                initial.write_text(CIF)
                w._load_structure(initial)
                periodic=program in {'Crystal14','CP2K'}
                # The archive omits the additional fragment image.
                archive='\n'.join(l for l in CIF.splitlines() if not l.startswith('O6_img2'))+'\n'
                for cycle,formats in [(1,('archive.cif','cartesian.cif2')),
                                      (2,('cartesian.cif2','archive.cif'))]:
                    for suffix in formats:
                        data=archive if suffix=='archive.cif' else CIF
                        (root/f'{cycle}.demo.{suffix}').write_text(data)
                        w._refresh_latest_cif()
                        (root/f'demo.{suffix}').write_text(data)
                        w._refresh_latest_cif()
                    self.assertEqual(len(w.structure.asymmetric_atoms),2 if periodic else 3)
                    self.assertTrue(w._displayed_cif.name.endswith(
                        'archive.cif' if periodic else 'cartesian.cif2'))
                w.close()

    def test_cartesian_tensors_and_asu_are_display_only(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'fragment.cif2'; p.write_text(CIF)
            s = CrystalStructure.from_cif(p)
            self.assertEqual(len(s.asymmetric_atoms), 3)  # QM source retained
            shown = s.asymmetric_unit()
            self.assertEqual([a.label for a in shown], ['O6', 'H6A'])
            for a,b in zip(shown[0].u_cartesian, (.01,.02,.04,.001,.002,.003)):
                self.assertAlmostEqual(a,b,places=13)
            self.assertEqual(shown[1].u_iso,.03)
            self.assertEqual(p.read_text(), CIF)

    def test_cartesian_roundtrip_nonorthogonal_cell(self):
        cell=Cell.from_parameters(8,9,10,75,103,81)
        from lamagoet_qt.crystal import SymmetryOperation
        identity=SymmetryOperation(((1,0,0),(0,1,0),(0,0,1)),(0,0,0),'x,y,z')
        values=(.01,.02,.04,.001,.002,.003)
        _,cart=cell.transform_uij(cell.cartesian_covariance_to_uij(values),identity)
        for a,b in zip(cart,values): self.assertAlmostEqual(a,b,places=13)

    def test_asu_does_not_merge_disorder(self):
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'f.cif';p.write_text(CIF)
            s=CrystalStructure.from_cif(p)
            s.asymmetric_atoms[1]=replace(s.asymmetric_atoms[1],disorder_group=2)
            self.assertEqual(len(s.asymmetric_unit()),3)

    def test_images_multiple_cells_away_are_equivalent(self):
        from lamagoet_qt.crystal import _periodically_equal
        self.assertTrue(_periodically_equal((.1,.2,.3),(3.1,-1.8,5.3)))
        self.assertFalse(_periodically_equal((.1,.2,.3),(3.11,-1.8,5.3)))

    def test_manual_grow_and_wheel_and_labels_while_viewing(self):
        from PySide6.QtWidgets import QApplication
        from PySide6.QtCore import QPoint, QPointF, Qt
        from PySide6.QtGui import QWheelEvent
        from lamagoet_qt.main_window import MainWindow
        from lamagoet_qt.residual_cube_dialog import ResidualCubeDialog
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'f.cif2';p.write_text(CIF)
            w=MainWindow(Path(d)/'job_options.txt');w._load_structure(p)
            w.grow_mode.setCurrentIndex(w.grow_mode.findData('cell'));w.apply_grow()
            self.assertEqual(len(w.visible_atoms),4)
            w.grow_mode.setCurrentIndex(w.grow_mode.findData('asu'));w.apply_grow()
            self.assertEqual(len(w.visible_atoms),2)
            before=w.viewer._ellipsoid_axes(w.visible_atoms[0])[0]
            w.ellipsoid_probability.setValue(90)
            after=w.viewer._ellipsoid_axes(w.visible_atoms[0])[0]
            self.assertTrue(all(b>a for a,b in zip(before,after)))
            w._load_structure(p,automatic=True)
            self.assertEqual(len(w.visible_atoms),2)
            w.close()
            p=Path(d)/'r.cube'
            p.write_text('one\ntwo\n1 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n17 0 0 0 0\n-1 -1 -1 -1 1 1 1 1\n')
            r=ResidualCubeDialog(p)
            r.labels.setChecked(False);self.assertFalse(r.viewer.show_labels)
            r.labels.setChecked(True);self.assertTrue(r.viewer.show_labels)
            event=QWheelEvent(QPointF(20,20),QPointF(20,20),QPoint(),QPoint(0,120),
                             Qt.NoButton,Qt.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
            app.sendEvent(r.viewer,event)
            self.assertAlmostEqual(r.viewer.zoom,1.15)
            r.close()

if __name__=='__main__': unittest.main()
