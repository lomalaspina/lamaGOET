"""No experimental refinement: display accuracy, cube units/geometry and Qt controls."""
import copy,json,os,tempfile,unittest,weakref
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import numpy as np
from Tests.test_adp_cloud import artifact
from Tests.test_overtone_cloud import overtone_artifact
from lamagoet_qt.adp_cloud import CloudModel
from lamagoet_qt.cube_grid import CubeGrid,read_cube,write_probability_cube,BOHR
from lamagoet_qt.overtone_cloud import QuadratureConvergenceError,overtone_nodes

class CubeFeatureTests(unittest.TestCase):
    def test_zoom_connections_do_not_keep_closed_dialogs_alive(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.adp_cloud_dialog import AdpCloudDialog
        from lamagoet_qt.residual_cube_dialog import ResidualCubeDialog
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'model.json';path.write_text(json.dumps(artifact()))
            with patch.object(AdpCloudDialog,'rebuild'):
                dialog=AdpCloudDialog(path)
            dialog.zoom_in.click();dialog.zoom_out.click()
            ref=weakref.ref(dialog);dialog.close();del dialog
            self.assertIsNone(ref(), 'A child-button callback retained the closed cloud dialog')
            cube=Path(d)/'r.cube'
            cube.write_text('one\ntwo\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n-1 -1 -1 -1 1 1 1 1\n')
            dialog=ResidualCubeDialog(cube)
            self.assertIn('raw values',dialog.extrema.text())
            dialog.units.setCurrentIndex(1)
            self.assertIn(f'Minimum: {-1/BOHR**3:.8g}',dialog.extrema.text())
            self.assertIn(f'Maximum: {1/BOHR**3:.8g}',dialog.extrema.text())
            dialog.units.setCurrentIndex(2)
            dialog.isovalue.setValue(2.0)
            self.assertIn('Minimum: -1',dialog.extrema.text())
            self.assertIn('Maximum: 1',dialog.extrema.text())
            self.assertIn('e/Å³',dialog.extrema.text())
            ref=weakref.ref(dialog);dialog.close();del dialog
            self.assertIsNone(ref(), 'A child-button callback retained the closed residual dialog')

    def test_probability_roundtrip_and_no_overwrite(self):
        m=CloudModel(artifact());m.surface(.5)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'p.cube';info=write_probability_cube(p,m);c=read_cube(p)
            origin,axes,values=m.verified_grid()
            np.testing.assert_allclose(c.origin,origin,atol=1e-11)
            np.testing.assert_allclose(c.axes,axes,atol=1e-12)
            np.testing.assert_allclose(c.in_density_A3('bohr^-3'),values,atol=3e-11,rtol=1e-11)
            self.assertEqual(c.field_kind,'probability_density')
            self.assertAlmostEqual(c.values.sum()*abs(np.linalg.det(c.axes))/BOHR**3,1,places=7)
            before=p.read_bytes()
            with self.assertRaises(FileExistsError):write_probability_cube(p,m)
            self.assertEqual(p.read_bytes(),before)
            with self.assertRaises(ValueError):c.in_density_A3('angstrom^-3')
        with self.assertRaises(ValueError):CloudModel(artifact()).verified_grid()

    def test_nonorthogonal_signed_surfaces_and_negative_coordinates(self):
        n=21;g=np.indices((n,n,n)).transpose(1,2,3,0)
        axes=np.array([[.1,.02,0],[0,.12,0],[0,0,-.1]])
        origin=np.array([-1.,-.4,.8]);xyz=origin+g@axes
        # Plane x=.1 has a known affine position, including left-handed axes.
        c=CubeGrid(origin,axes,xyz[...,0],[],('',''),'angstrom^-3').validate()
        result=c.surfaces(.1,'angstrom^-3');self.assertEqual(len(result),2)
        for sign,v,f in result:
            np.testing.assert_allclose(v[:,0],sign*.1,atol=1e-14)
            normal=np.cross(v[f][:,1]-v[f][:,0],v[f][:,2]-v[f][:,0])
            self.assertTrue(np.all(normal[:,0]*sign<1e-15))
        self.assertEqual(c.surfaces(100,'angstrom^-3'),[])

    def test_parser_fail_closed(self):
        base='one\ntwo\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n'+' '.join(['1D+0']*8)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'input.cube';p.write_text(base);c=read_cube(p)
            np.testing.assert_allclose(c.axes,np.eye(3)*BOHR)
            self.assertEqual(c.value_units,'unspecified')
            for text in [base+' 1',base.rsplit(' ',1)[0],base.replace('1D+0','nan'),
                base.replace('0 0 0 0\n','-1 0 0 0\n',1),base.replace('2 1 0 0','-2 1 0 0'),
                base.replace('2 1 0 0','999999999 1 0 0')]:
                p.write_text(text)
                with self.assertRaises(ValueError):read_cube(p)
            p.write_text(base.replace('2 1','-2 1').replace('2 0','-2 0'))
            np.testing.assert_allclose(read_cube(p).axes,np.eye(3))

    def test_auto_phase_order_preserves_metadata(self):
        data=overtone_artifact(2);before=copy.deepcopy(data);m=CloudModel(data)
        from lamagoet_qt.overtone_cloud import check_overtone_density
        def control(model,points,level):
            if model.display_phase_order==16:raise QuadratureConvergenceError('test16 rejection')
            return check_overtone_density(model,points,level)
        with patch('lamagoet_qt.overtone_cloud.check_overtone_density',side_effect=control):mesh=m.surface(.5)
        self.assertEqual(mesh.display_phase_order,32);self.assertEqual(data,before)
        self.assertLess(mesh.quadrature_relative_change,1e-4)
        self.assertTrue(m.accuracy_attempts[0]['status'].endswith('rejected'))
        with patch('lamagoet_qt.overtone_cloud.check_overtone_density',side_effect=QuadratureConvergenceError('unresolved')):
            with self.assertRaisesRegex(ValueError,'maximum'):m.surface(.5)
        with self.assertRaises(ValueError):m.verified_grid()

    def test_zero_axis_exact_integration(self):
        a=overtone_artifact(3);a['amplitudes_A'][2]=0;a['shape_parameters'][2]=0
        U=np.array(a['total_covariance']);U[2,2]-=.07**2/2
        a['total_covariance']=U.tolist();a['atoms'][0]['total_covariance']=U.tolist()
        m=CloudModel(a);self.assertEqual(len(m.nodes),16**2)
        self.assertEqual(len(overtone_nodes(a,m.rotations,order=64)),64**2)
        q=np.array([[1,2,3],[4,5,6.]])
        repeated=np.repeat(m.nodes,16,axis=0)
        np.testing.assert_allclose(np.exp(1j*q@m.nodes.T).mean(1),np.exp(1j*q@repeated.T).mean(1),atol=1e-14)

    def test_context_controls_and_residual_unit_gate(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.adp_cloud_dialog import AdpCloudDialog
        from lamagoet_qt.residual_cube_dialog import ResidualCubeDialog
        app=QApplication.instance() or QApplication([])
        data=artifact();atom=copy.deepcopy(data['atoms'][0]);atom.update(label='Cu1',element='Cu',mean_cartesian=[5,0,0],fractional=[1,0,0]);data['atoms'].append(atom)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'model.json';p.write_text(json.dumps(data))
            with patch.object(AdpCloudDialog,'rebuild'):dialog=AdpCloudDialog(p)
            self.assertEqual(len(dialog.viewer.atoms),2);self.assertTrue(dialog.viewer.wireframe_atoms)
            dialog.local_view.setChecked(True);self.assertEqual(len(dialog.viewer.atoms),1)
            dialog.local_view.setChecked(False);self.assertEqual(len(dialog.viewer.atoms),2)
            dialog._completed(dialog.model.surface(.5));self.assertTrue(dialog.export_cube.isEnabled())
            before=dialog.model.data.copy();mesh=dialog.mesh
            dialog.zoom_in.click();self.assertAlmostEqual(dialog.viewer.zoom,1.25)
            dialog.zoom_out.click();self.assertAlmostEqual(dialog.viewer.zoom,1.)
            dialog.zoom_in.click();dialog.zoom_reset.click();self.assertAlmostEqual(dialog.viewer.zoom,1.)
            dialog.viewer.zoom_by(1e6);self.assertEqual(dialog.viewer.zoom,8.)
            dialog.viewer.zoom_by(1e-9);self.assertEqual(dialog.viewer.zoom,.15)
            self.assertEqual(dialog.model.data,before);self.assertIs(dialog.mesh,mesh)
            dialog.show();app.processEvents();self.assertFalse(dialog.viewer.grab().isNull());dialog.close()
            p=Path(d)/'r.cube';p.write_text('one\ntwo\n0 0 0 0\n2 1 0 0\n2 0 1 0\n2 0 0 1\n-1 -1 -1 -1 1 1 1 1\n')
            r=ResidualCubeDialog(p);r.rebuild();self.assertIn('explicitly',r.status.text());self.assertEqual(r.viewer.scalar_meshes,[])
            r.units.setCurrentIndex(2);meshes=r.cube.surfaces(.2,'angstrom^-3');r._completed(meshes)
            self.assertEqual(len(r.viewer.scalar_meshes),2);r.negative.setChecked(False);self.assertEqual(len(r.viewer.scalar_meshes),1)
            r.show();app.processEvents();self.assertFalse(r.viewer.grab().isNull());r.close()

if __name__=='__main__':unittest.main()
