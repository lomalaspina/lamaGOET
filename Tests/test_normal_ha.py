"""Automatic normal ha_fit and exact-geometry handoff contracts."""
import io
import os
import subprocess
import tempfile
from pathlib import Path
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from lamagoet_qt import cp2k_ha, normal_ha
from lamagoet_qt.curved_controls import CurvedControls
from lamagoet_qt.options_schema import complete_job_options

CIF = Path(__file__).parent/'inputs'/'calc.cif'


class SymmetryBoundary(unittest.TestCase):
    def test_stabilizer_is_not_just_order(self):
        from lamagoet_qt.normal_cycle import _site_chart
        eye = np.eye(3)
        self.assertEqual(_site_chart([eye, -eye]), 2)
        self.assertEqual(_site_chart([eye, np.diag([-1,-1,1])]), 0)
        turn = np.array([[0,-1,0],[1,0,0],[0,0,1]])
        four = [np.linalg.matrix_power(turn, i) for i in range(4)]
        self.assertEqual(_site_chart(four[::-1]), 4)
        self.assertEqual(_site_chart(four + [-op for op in four]), 8)
        self.assertEqual(_site_chart([eye]*4), 0)

    def test_inversion_excludes_only_population(self):
        from lamagoet_qt.normal_cycle import _boundary
        report = dict(status='constrained_converged', family='mixture',
                      uncertainty='tangent_only', free_shape_parameters='3',
                      excluded_shape_indices='4', site_chart_orders='2',
                      boundary_slopes='0.125', boundary_quartics='0 0 0 .125 0')
        cov = np.diag([1., 1., 1., 1., 0., 1.])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'covariance'
            path.write_text('# Tangent only; excluded: 4\n# Structural tangent: 1\n')
            def result(**overrides):
                return _boundary(report | overrides, [4], [.5,.3,-.2,0.], 1, 5, cov, path)[0]
            state = result()
            self.assertEqual(state['normal_shape_indices_zero_based'], [3])
            self.assertEqual(state['boundary_kinds'], ['population_quartic'])
            for bad in (dict(status='converged'), dict(site_chart_orders='4'),
                        dict(boundary_quartics='0 0 0 .1 0'), dict(boundary_slopes='0')):
                with self.subTest(bad=bad), self.assertRaises(ValueError):
                    result(**bad)
            cov[4,4] = 1.
            with self.assertRaises(ValueError):
                result()


class NormalDispatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_automatic_model_and_source(self):
        w = CurvedControls()
        self.addCleanup(w.close)
        for model in normal_ha.FAMILIES:
            with self.subTest(model=model):
                w.load(dict(CURVED_MODEL=model, SCFCALCPROG='CP2K'))
                self.assertEqual(w.model.currentData(), model)
                self.assertFalse(hasattr(w, 'normal_fit'))
                self.assertTrue(w.bounds['CURVED_JOB_TIMEOUT'].isHidden())
                for program in ('Crystal14', 'Tonto', 'CP2K', 'Gaussian', 'Orca', 'OCC'):
                    w.set_job_context(program, False)
                    self.assertTrue(w.source.isHidden())
                    self.assertTrue(w.fields['CURVED_OUTPUT'].isHidden())
                    self.assertIn('Normal ha_fit', w.scope_note.text())
                    self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'], 'current_har')
                    self.assertNotIn('NORMAL_HA_ADP', w.values())
                w.set_job_context('Tonto', True)
                self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'], 'iam')

    def test_direct_and_pivoted_starts(self):
        for model, n in [('free_surface',10), ('surface',7), ('harmonic_surface',3), ('planar',4),
                         ('shared_u_mixture',4), ('lissajous',6), ('independent_overtone',6)]:
            with self.subTest(model=model):
                opts = complete_job_options(dict(
                    SCFCALCPROG='Tonto', CURVED_MODEL=model, CURVED_TARGET='C1',
                    CURVED_PIVOT='' if model=='free_surface' else 'C2',
                    CURVED_AUTO_GEOMETRY='false', POSITIVE_TARGETS='["C1"]',
                    OVERTONE_DIMENSIONS='2', LISSAJOUS_TARGETS='["C1"]',
                    LISSAJOUS_DIMENSIONS='2', CURVED_ELECTRONIC_SOURCE='current_har'))
                text = normal_ha.make_namelist(opts, CIF)
                self.assertIn("targets(1)='C1'", text)
                self.assertIn(f'parameters(1:{n},1)=', text)
                self.assertEqual("pivots(1)='C2'" in text, model in ('surface','harmonic_surface','planar'))
                self.assertIn('require_molecular_scf=.true.', text)
                replay = normal_ha.make_namelist(opts | {'FACTOR_MODE':'replay'}, CIF)
                self.assertNotIn('require_molecular_scf', replay)

    def test_molecular_growth_only_and_residual_options(self):
        opts = complete_job_options(dict(SCFCALCPROG='Gaussian', CURVED_MODEL='shared_u_mixture',
            POSITIVE_TARGETS='["C1"]', CIF=str(CIF), HKL='obs.hkl', STOCKHOLDER_MODEL='cluster',
            SHELXL_RESIDUAL_MAP='true', RESDENS='true'))
        for program in ('Gaussian','Orca','OCC','Tonto'):
            for mode in ('COMPLETESTRUCT','EXPLICITMOL'):
                normal_ha.validate(opts | {'SCFCALCPROG':program,mode:'true'})
            normal_ha.validate(opts | dict(SCFCALCPROG=program, EXPLICITMOL='true',
                                           COMPLETESTRUCT='true', DEFRAGEXPL='true'))
        for extra in (dict(EXPLICITMOL='true',EXPLRADIUS='0'),
                      dict(EXPLICITMOL='true',COMPLETESTRUCT='true',EXPLRADIUS='nan'),
                      dict(EXPLICITMOL='false',DEFRAGEXPL='true'),
                      dict(STOCKHOLDER_MODEL='periodic',SCFCALCPROG='Crystal14',COMPLETESTRUCT='true')):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                normal_ha.validate(opts | extra)

    def test_molecular_growth_never_renumbers_or_overwrites(self):
        from lamagoet_qt.molecular_ha import check_fragment_labels, complete_before_radius
        with tempfile.TemporaryDirectory() as scratch:
            folder = Path(scratch)
            source, result = folder/'original.cif', folder/'grown.cif'
            header = 'data_example\nloop_\n_atom_site_label\n'
            source.write_text(header+'N H1\n')
            result.write_text(header+'N H1 H2 H3\n')
            check_fragment_labels(source, result)
            for changed in ['N H2 H3 H4', 'N H1 h1', 'N H1 H3 H3', 'N h1 H2']:
                result.write_text(header+changed+'\n')
                with self.subTest(changed=changed), self.assertRaises(ValueError):
                    check_fragment_labels(source, result)
            with self.assertRaises(FileExistsError):
                complete_before_radius(folder,source,'should-not-run',10)
            self.assertEqual(source.read_text(), header+'N H1\n')

    def test_unrelated_fixed_and_isotropic_atoms_are_allowed(self):
        opts = complete_job_options(dict(SCFCALCPROG='Gaussian', CURVED_MODEL='shared_u_mixture',
            POSITIVE_TARGETS='["C1","C2"]', CIF=str(CIF), HKL='obs.hkl', STOCKHOLDER_MODEL='cluster',
            REFNOTHING='true', ATOMLIST='C10 C11', REFUISO='true', ATOMUISOLIST='H2 H3'))
        normal_ha.validate(opts)
        for extra in (dict(ATOMLIST='C2 C10'), dict(ATOMUISOLIST='H2 C1'), dict(POSONLY='true')):
            for mode in ('off','replay'):
                with self.subTest(extra=extra,mode=mode), self.assertRaisesRegex(ValueError,'anisotropic|Positions-only'):
                    normal_ha.validate(opts | extra | dict(FACTOR_MODE=mode))

    def test_unsupported_qc_does_not_substitute_iam(self):
        opts = complete_job_options(dict(SCFCALCPROG='CP2K', CURVED_MODEL='shared_u_mixture',
            CURVED_ELECTRONIC_SOURCE='current_har', STOCKHOLDER_MODEL='periodic',
            POSITIVE_TARGETS='["C1"]', CIF=str(CIF), HKL='obs.hkl'))
        normal_ha.validate(opts)
        for extra in (dict(CP2K_CELL_MULTIPLICITY='2'), dict(CP2K_DENSITY_INTERFACE='xml'),
                      dict(STOCKHOLDER_MODEL='cluster'), dict(SCFCALCPROG='unknown')):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                normal_ha.validate(opts | extra)

    def test_flack_after_joint_fit_only_with_separate_friedel_pairs(self):
        from lamagoet_qt.curved_job import validate_options
        for mode in ('off', 'replay'):
            opts = complete_job_options(dict(
                SCFCALCPROG='Tonto', CURVED_MODEL='shared_u_mixture', POSITIVE_TARGETS='["C1"]',
                STOCKHOLDER_MODEL='cluster', CIF=str(CIF), HKL='obs.hkl', FACTOR_MODE=mode,
                MERGCODE='2', DISP='yes', DISPERSION_COEFFICIENTS='C .02 .03',
                CALCULATE_FLACK_PARAMETER='true'))
            validate_options(opts)
            for bad in (dict(MERGCODE='0'), dict(MERGCODE='3'), dict(DISP='no'),
                        dict(LAMBDA_HALF='true', LAMBDA_HALF_DISPERSION_COEFFICIENTS='C .01 .02')):
                with self.subTest(mode=mode, bad=bad), self.assertRaisesRegex(ValueError, 'Flack'):
                    validate_options(opts | bad)

    def test_flack_report_distinguishes_unavailable_from_zero(self):
        from lamagoet_qt.normal_cycle import _flack_result
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            stdin = root/'stdin'
            archive = root/'job.archive.cif'
            stdin.write_text('   calculate_flack_parameter= true\n')
            archive.write_text('data_job\n_refine_ls_abs_structure_Flack .\n')
            self.assertEqual(_flack_result(root, 'job'), {'status':'unavailable'})
            archive.write_text("data_job\n_refine_ls_abs_structure_Flack 0.000(13)\n"
                               "_refine_ls_abs_structure_details 'Flack x determined using 24 quotients'\n")
            self.assertEqual(_flack_result(root, 'job'),
                             {'status':'reported', 'cif_value':'0.000(13)', 'quotients':24})
            archive.write_text("data_job\n_refine_ls_abs_structure_Flack 0.002(4)\n")
            with self.assertRaisesRegex(ValueError, 'Invalid'):
                _flack_result(root, 'job')
            stdin.write_text('! calculate_flack_parameter= true\n')
            with self.assertRaisesRegex(ValueError, 'missing'):
                _flack_result(root, 'job')


class NormalRouting(unittest.TestCase):
    def test_shell_and_options_select_the_same_driver(self):
        script = Path(__file__).resolve().parents[1]/'lamagoet_shell_env.sh'
        for extra, expected in [
                ({}, 'current_har'), (dict(IAMTONTO='true'), 'current_har'),
                (dict(IAMTONTO='true', ONLYIAMTONTO='true'), 'iam'),
                (dict(FACTOR_MODE='replay'), 'current_har'),
                (dict(CURVED_ELECTRONIC_SOURCE='iam'), 'iam')]:
            with self.subTest(extra=extra):
                opts = dict(CURVED_MODEL='shared_u_mixture', **extra)
                self.assertEqual(complete_job_options(opts)['CURVED_ELECTRONIC_SOURCE'], expected)
                prog = 'source "$1" && _lamagoet_default_adp_source && echo "$CURVED_ELECTRONIC_SOURCE"'
                answer = subprocess.check_output(['bash','-c',prog,'test',str(script)],
                    env=dict(PATH=os.environ['PATH'],**opts),text=True)
                self.assertEqual(answer.strip(), expected)

    def test_resume_preserves_the_density_number_and_skips_existing_results(self):
        from lamagoet_qt.positive_har_job import _next_density
        def following(step, cycle, density):
            return _next_density(dict(step=step,cycle=cycle,density_cycle=density))
        self.assertEqual(following(1,1,1),2)
        self.assertEqual(following(1,8,7),8)
        self.assertEqual(following(1,11,7),11)
        self.assertEqual(following(2,12,11),12)
        for bad in [(2,12,7), (1,1,2), (1,2,0)]:
            with self.assertRaisesRegex(ValueError,'density sequence'):
                following(*bad)

    def test_staging_does_not_accept_incorrect_reader_or_indirect_wave(self):
        from lamagoet_qt.positive_har_job import _stage_input
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path.cwd()
            try:
                os.chdir(tmp)
                for name in ('cell','data','wave'):
                    Path(name).write_text(name)
                Path('alias').symlink_to('wave')
                folder = Path('test')
                folder.mkdir()
                for reader, wave in [('read_g09_fchk_file','wave'),('read_occ_fchk_file','alias')]:
                    Path('stdin').write_text(
                        f'{reader} {wave}\nfile_name= cell\nprocess_cif\npartition_model= oc-hirshfeld\n'
                        'redirect data\nha_fit\n')
                    with self.assertRaisesRegex(ValueError,'ambiguous native input|indirect wavefunction'):
                        _stage_input(folder,'test',molecular=True,external='OCC')
            finally:
                os.chdir(cwd)


class Cp2kPrecision(unittest.TestCase):
    cell = np.diag([11.338356789123, 13.228083121121, 15.117808987654])
    atoms = [dict(element='H', fractional=[.13, .21, .31])]
    data = b"""# DIMENSIONS: natom nspins nao nkp = 1 1 2 8
# CELL_VECTORS [Bohr]
11.338357 0.000000 0.000000
0.000000 13.228083 0.000000
0.000000 0.000000 15.117809
# ATOM_LIST: Atom_ID Element Z_nuc Z_eff X [Bohr] Y [Bohr] Z [Bohr] First_AO Last_AO
1 H 1 1 1.473986 2.777897 4.686521 1 2
# ELECTRONIC_DATA
untouched\x00\xff
"""

    def test_recover_only_verified_precision(self):
        out = io.BytesIO()
        cp2k_ha._restore_header(io.BytesIO(self.data), out, self.cell, self.atoms)
        rows = out.getvalue().splitlines()
        np.testing.assert_array_equal(np.array([r.split() for r in rows[2:5]],float), self.cell)
        np.testing.assert_array_equal(np.array(rows[6].split()[4:7],float),
                                      np.array(self.atoms[0]['fractional']) @ self.cell)
        self.assertTrue(out.getvalue().endswith(b'# ELECTRONIC_DATA\nuntouched\x00\xff\n'))

    def test_reject_one_last_digit_or_wrong_atom(self):
        for a,b in [(b'1.473986',b'1.473987'),(b'13.228083',b'13.228082'),
                    (b'1 H 1', b'1 F 1'),(b'1.473986',b'1.47399')]:
            with self.subTest(change=b), self.assertRaises(ValueError):
                cp2k_ha._restore_header(io.BytesIO(self.data.replace(a,b)), io.BytesIO(), self.cell, self.atoms)


if __name__ == '__main__':
    unittest.main()
