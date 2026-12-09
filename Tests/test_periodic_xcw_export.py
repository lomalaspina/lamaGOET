"""Refined-state export contracts; no external SCF is run by these tests."""
from pathlib import Path
import json
import sys
import tempfile
import unittest
import subprocess
import shlex
from unittest.mock import patch

import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from cp2k_tonto_bridge import AtomRecord, ShellRecord
from periodic_wavefunction_export import CrystalGredBasis, ExportError,validate_trexio
from periodic_xcw_export import export_xcw, prepare_xcw, read_state
from Tests.test_runner_regressions import function_body


def fixture(path, *, theta=.2, second_shift=.05):
    k=np.array([[0.,0.,0.],[.5,0.,0.]])
    C=np.array([[[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]] for t in (theta,theta+second_shift)])
    S=np.tile(np.eye(2),(2,1,1)); P=2*C[:,:,:1]@C[:,:,:1].transpose(0,2,1)
    P0=np.tile(np.diag([2.,0.]),(2,1,1))
    latt=np.array([[-1,0,0],[0,0,0],[1,0,0]])
    ref=np.array([np.eye(2)*.03,np.diag([2.,0.]),np.eye(2)*.03])
    direct=ref+np.einsum('gk,kij->gij',np.exp(-2j*np.pi*latt@k.T)/2,P-P0).real
    lines=['TONTO_PERIODIC_XCW_EXPORT_V1','2 2 3 1 1 2','.001 -.001 1e-10 1e-8',
           '4 0 0','0 4 0','0 0 4','1 2 0 0 0',
           '2','0 1','1.0 1.0','0 1','.5 1.0','2','1']
    for ik in range(2):
        lines.append(' '.join(map(str,k[ik])))
        for i in range(2):
            for j in range(2):
                lines.append(' '.join(str(x) for m in (C,S,P,P0) for x in (m[ik,i,j],0)))
    for ig in range(3):
        lines.append(' '.join(map(str,latt[ig])))
        for i in range(2):
            for j in range(2):lines.append(f'{direct[ig,i,j]:.17g} {ref[ig,i,j]:.17g}')
    path.write_text('\n'.join(lines)+'\nEND_TONTO_PERIODIC_XCW_EXPORT\n')
    return C,P,direct


class ExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.state=self.root/'accepted.state';self.C,self.P,self.direct=fixture(self.state)
        self.gred=self.root/'reference.GRED';self.gred.write_text('basis fixture')
        shells=[[ShellRecord(0, np.array([1.]), np.array([1.])),
                 ShellRecord(0, np.array([.5]), np.array([1.]))]]
        self.basis=CrystalGredBasis(4*np.eye(3),[AtomRecord(1,'He',2,2,(0.,0.,0.),1,2)],shells,2)
        self.mock=patch('periodic_xcw_export.read_crystal23_gred_basis',return_value=self.basis)
        self.mock.start();self.addCleanup(self.mock.stop);self.addCleanup(self.tmp.cleanup)

    def test_refined_projector_and_source_AO_map(self):
        mo,arrays,checks,controls=prepare_xcw(self.state,self.gred)
        np.testing.assert_allclose(mo.coefficients[:,0],self.C[:,[1,0]],atol=0,rtol=0)
        np.testing.assert_allclose(arrays['accepted_direct_density'],self.direct[:,[1,0]][:,:,[1,0]],atol=0,rtol=0)
        self.assertGreater(checks['direct_vs_absolute_inverse_relative'],0)
        self.assertFalse(mo.write_orbital_energies)
        self.assertEqual(mo.state_kind,'accepted_refined_periodic_XCW')

    def test_TREXIO_bundle_roundtrip_and_no_overwrite(self):
        import trexio
        output=self.root/'xcw.trexio';r=export_xcw(self.state,self.gred,output)
        with trexio.File(str(output),'r',trexio.TREXIO_AUTO) as f:
            self.assertFalse(trexio.has_mo_energy(f))
            c=np.asarray(trexio.read_mo_coefficient(f)).reshape(2,2,2).transpose(0,2,1)
            np.testing.assert_allclose(2*c[:,:,:1]@c[:,:,:1].transpose(0,2,1),self.P[:,[1,0]][:,:,[1,0]])
        self.assertFalse(r['standalone_TREXIO_reproduces_Tonto_direct_density'])
        self.assertTrue(validate_trexio(output)['XCW_bundle']['hashes_verified'])
        self.assertEqual(json.loads((self.root/'xcw.trexio.json').read_text()),r)
        before=output.read_bytes()
        with self.assertRaises(ExportError):export_xcw(self.state,self.gred,output)
        self.assertEqual(before,output.read_bytes())

    def test_missing_density_sidecar_is_not_validated_as_standalone(self):
        output=self.root/'missing.trexio';export_xcw(self.state,self.gred,output)
        (self.root/'missing.trexio.density.npz').rename(self.root/'retained-density.npz')
        with self.assertRaisesRegex(ExportError,'sidecars'):validate_trexio(output)

    def test_corrupted_density_sidecar_rejected(self):
        output=self.root/'corrupt.trexio';export_xcw(self.state,self.gred,output)
        (self.root/'corrupt.trexio.density.npz').write_bytes(b'corrupted')
        with self.assertRaisesRegex(ExportError,'hash mismatch'):validate_trexio(output)

    def test_zero_lambda_reference_limit(self):
        fixture(self.state,theta=0,second_shift=0)
        self.state.write_text(self.state.read_text().replace('.001 -.001','0 0'))
        mo,arrays,_,controls=prepare_xcw(self.state,self.gred)
        np.testing.assert_array_equal(arrays['accepted_direct_density'],arrays['reference_direct_density'])
        np.testing.assert_array_equal(arrays['accepted_bloch_density'],arrays['reference_bloch_density'])
        self.assertEqual(controls[0],0)

    def test_full_k_grid_is_not_one_repeated_representative(self):
        mo,_,_,_=prepare_xcw(self.state,self.gred)
        self.assertGreater(np.linalg.norm(mo.coefficients[0]-mo.coefficients[1]),.01)

    def test_bad_gradient_rejected(self):
        self.state.write_text(self.state.read_text().replace('1e-10 1e-8','1e-7 1e-8'))
        with self.assertRaisesRegex(ExportError,'gradient'):read_state(self.state)

    def test_missing_end_rejected(self):
        self.state.write_text(self.state.read_text().replace('END_TONTO_PERIODIC_XCW_EXPORT',''))
        with self.assertRaises(ExportError):read_state(self.state)

    def test_nonfinite_rejected(self):
        self.state.write_text(self.state.read_text().replace('-.001','nan'))
        with self.assertRaisesRegex(ExportError,'nonfinite'):read_state(self.state)

    def test_bad_AO_map_rejected(self):
        self.state.write_text(self.state.read_text().replace('\n2\n1\n','\n1\n1\n'))
        with self.assertRaisesRegex(ExportError,'bijective'):read_state(self.state)

    def test_reference_geometry_mismatch_rejected(self):
        self.state.write_text(self.state.read_text().replace('1 2 0 0 0','1 2 .001 0 0'))
        with self.assertRaisesRegex(ExportError,'coordinates'):prepare_xcw(self.state,self.gred)

    def test_same_size_basis_change_rejected(self):
        self.state.write_text(self.state.read_text().replace('.5 1.0','.6 1.0'))
        with self.assertRaisesRegex(ExportError,'exponents'):prepare_xcw(self.state,self.gred)

    def test_wrong_projector_not_blessed_by_convergence_flag(self):
        data=read_state(self.state);data['matrices'][2,0,0,0]+=.01
        with patch('periodic_xcw_export.read_state',return_value=data):
            with self.assertRaisesRegex(ExportError,'projector'):prepare_xcw(self.state,self.gred)

    def test_corrupt_physical_density_rejected(self):
        data=read_state(self.state);data['direct'][0,1,0,0]+=.01
        with patch('periodic_xcw_export.read_state',return_value=data):
            with self.assertRaisesRegex(ExportError,'density'):prepare_xcw(self.state,self.gred)

    def test_wrong_reference_projector_rejected(self):
        data=read_state(self.state);data['matrices'][3]*=.9
        with patch('periodic_xcw_export.read_state',return_value=data):
            with self.assertRaisesRegex(ExportError,'reference'):prepare_xcw(self.state,self.gred)


class RunnerStateTests(unittest.TestCase):
    def test_both_runners_dispatch_HAR_and_XCW_separately(self):
        root=Path(__file__).resolve().parents[1]
        for runner in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            text=(root/runner).read_text()
            native=function_body(text,'RUN_PERIODIC_XCW') if 'RUN_PERIODIC_XCW(){' in text else ''
            # This is an additional source gate; the function dispatch below
            # actually runs in bash, rather than merely grepping keywords.
            self.assertIn('echo "   put_periodic_xcw_export"',text)
            self.assertIn('EXPORT_FINAL_PERIODIC_WAVEFUNCTION xcw "$xcw_job.periodic_xcw_export"',text)
            for state in ('har','xcw','missing-xcw'):
                with self.subTest(runner=runner,state=state),tempfile.TemporaryDirectory() as tmp:
                    work=Path(tmp)
                    fake=work/'exporter.py'
                    fake.write_text('import pathlib,sys,json\na=sys.argv[1:]\npathlib.Path("args.json").write_text(json.dumps(a))\no=pathlib.Path(a[a.index("--output")+1]);o.write_text("test")\npathlib.Path(str(o)+".json").write_text("{}")\n')
                    (work/'job.GRED').write_text('test');(work/'job.XML').write_text('test')
                    if state=='xcw':(work/'accepted.state').write_text('test')
                    script='PERIODIC_WAVEFUNCTION_EXPORT_ENABLED(){ return 0; }\n'
                    script+='EXPORT_FINAL_PERIODIC_WAVEFUNCTION(){\n'+function_body(text,'EXPORT_FINAL_PERIODIC_WAVEFUNCTION')
                    script+='\nJOBNAME=job\nSCFCALCPROG=Crystal14\nPERIODIC_WAVEFUNCTION_EXPORTER='+shlex.quote(str(fake))+'\n'
                    script+='LAMAGOET_PERIODIC_EXPORT_PYTHON='+shlex.quote(sys.executable)+'\n'
                    script+='EXPORT_FINAL_PERIODIC_WAVEFUNCTION'+('' if state=='har' else ' xcw accepted.state')+'\n'
                    p=subprocess.run(['bash','-eu','-c',script],cwd=work,text=True,capture_output=True)
                    if state=='missing-xcw':
                        self.assertNotEqual(p.returncode,0);self.assertFalse((work/'args.json').exists())
                        self.assertIn('no reference fallback',p.stderr)
                    else:
                        self.assertEqual(p.returncode,0,p.stdout+p.stderr)
                        args=json.loads((work/'args.json').read_text())
                        self.assertEqual(args[0],'crystal23' if state=='har' else 'tonto-xcw')
                        self.assertEqual(args[args.index('--output')+1],
                            'job.periodic.trexio' if state=='har' else 'job.periodic_XCW.periodic.trexio')
                        # Existing bundles must survive a retry unchanged.
                        retry=subprocess.run(['bash','-eu','-c',script],cwd=work,text=True,capture_output=True)
                        self.assertNotEqual(retry.returncode,0)
                        self.assertIn('preserving existing',retry.stderr)


if __name__=='__main__':unittest.main()
