"""Positive HAR is a current-density route, never an implicit IAM fallback."""
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from lamagoet_qt.curved_job import make_stdin, validate_options
from lamagoet_qt.options_schema import complete_job_options
from lamagoet_qt.positive_har_job import _energy, _check_start, target_labels
from lamagoet_qt.positive_cycle import PositiveCycle, _geometry, _digest, cycle_shift, stage_restart
from lamagoet_qt.positive_options import make_namelist


class AngularPeriodic(unittest.TestCase):
    def test_targets(self):
        o = options(CURVED_MODEL='free_surface', CURVED_TARGET='Co1',
                    CURVED_ADDITIONAL_TARGETS='[{"target":"V1","model":"free_surface"}]')
        validate_options(o)
        self.assertEqual(target_labels(o), ['Co1','V1'])
        with self.assertRaisesRegex(ValueError, 'ordinary QC loop'):
            make_stdin(o)
        with self.assertRaisesRegex(ValueError, 'GRED'):
            validate_options(o | dict(LAMAGOET_CRYSTAL_DENSITY_INTERFACE='xml'))
        validate_options(o | dict(CURVED_MODEL='surface', CURVED_PIVOT='O1'))
        validate_options(o | dict(H_POSITION_MODEL='riding'))


def options(**extra):
    return complete_job_options(dict(
        SCFCALCPROG='Crystal14', STOCKHOLDER_MODEL='periodic',
        CURVED_ELECTRONIC_SOURCE='current_har', CURVED_MODEL='shared_u_mixture',
        POSITIVE_TARGETS='["Co1","V1"]', CURVED_LOCAL_U_CONFIRMED='true',
        TONTO_REFINEMENT_TARGET='f2', CIF='input.cif', HKL='data.hkl') | extra)


class TestPositiveHar(unittest.TestCase):
    def test_lambda_half_is_visible_without_changing_the_job(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.main_window import MainWindow
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(Path(tmp)/'job_options.txt')
            controls = window.curved_controls
            window.lambda_half_correction.setChecked(True)
            self.assertTrue(controls.lambda_half_info.isHidden())
            controls.model.setCurrentIndex(controls.model.findData('shared_u_mixture'))
            self.assertFalse(controls.lambda_half_info.isHidden())
            self.assertTrue(window.lambda_half_correction.isChecked())
            self.assertIn('one measured reflection file', controls.lambda_half_info.text())
            validate_options(options(LAMBDA_HALF='true', LAMBDA_HALF_START='0.0', DISP='no'))
            window.lambda_half_correction.setChecked(False)
            self.assertTrue(controls.lambda_half_info.isHidden())
            self.assertEqual(controls.model.currentData(),'shared_u_mixture')
            window.close()
        app.processEvents()

    def test_initial_cif_not_a_user_attestation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'input.cif'
            plain = ('data_start\n# _tonto_positive_model only in a comment\n'
                     "_audit_creation_method 'not _tonto_curved_model'\n"
                     'loop_\n_atom_site_label\nCo1\nV1\n'
                     'loop_\n_atom_site_aniso_label\n'
                     + ''.join('_atom_site_aniso_U_' + key + '\n'
                               for key in ('11','22','33','12','13','23'))
                     + 'Co1 .02 .01 .01 0 0 0\nV1 .01 .02 .01 0 0 0\n')
            path.write_text(plain)
            o = options(CIF=str(path), CURVED_LOCAL_U_CONFIRMED='false')
            for flag in ('false', 'true', None):
                new = dict(o, CURVED_LOCAL_U_CONFIRMED=flag)
                if flag is None:
                    new.pop('CURVED_LOCAL_U_CONFIRMED')
                validate_options(new)
                _check_start(new)
            for marker, reason in (
                    ("_ToNtO_PoSiTiVe_model 'mixture'", 'total-U CIF'),
                    ('loop_\n_tonto_angular_target_label\nCo1', 'total-U CIF'),
                    ('_tonto_lissajous_fit_status converged', 'total-U CIF'),
                    ('_tonto_curved_model_file shape.json', 'total-U CIF'),
                    ('_tonto_positive_covariance_role local_Gaussian_not_total', 'intermediate CIF')):
                path.write_text(plain+marker+'\n')
                with self.subTest(marker=marker), self.assertRaisesRegex(ValueError,reason):
                    _check_start(o|dict(CURVED_LOCAL_U_CONFIRMED='true'))

    def test_site_start_is_only_for_automatic_new_fits(self):
        for kind in ('shared_u_mixture','independent_overtone'):
            o=options(CURVED_MODEL=kind, POSITIVE_SITE_START='true')
            self.assertIn('site_aware_start=.true.',make_namelist(o,har_cycle=True))
            self.assertNotIn('site_aware_start',make_namelist(o,har_cycle=True,resume=True))
            self.assertNotIn('site_aware_start',make_namelist(o|dict(POSITIVE_SITE_START='false'),har_cycle=True))
            manual=o|dict(MIXTURE_AUTO_DIRECTION='false',OVERTONE_ORIENTATION='.1 .2 .3')
            self.assertNotIn('site_aware_start',make_namelist(manual,har_cycle=True))
            self.assertNotIn('site_aware_start',make_namelist(o|dict(CURVED_ELECTRONIC_SOURCE='iam')))

    def test_gc_input_requires_separate_harmonic_cif(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'input.cif'
            for gc in ('_atom_site_anharm_GC_D_label Co1\n',
                       '_atom_site_anharm_GC_C_scale_factor 1000\n'*2):
                path.write_text('data_input\nloop_\n_atom_site_label\nCo1\nV1\n'+gc)
                with self.assertRaisesRegex(ValueError,'harmonic CIF'):
                    _check_start(options(CIF=str(path)))

    def test_uses_current_density_for_one_or_multiple_targets(self):
        for kind in ('shared_u_mixture', 'independent_overtone'):
            for labels in (['Ni1'], ['Ni1','V1']):
                o = options(CURVED_MODEL=kind, POSITIVE_TARGETS=json.dumps(labels))
                validate_options(o)
                with self.assertRaisesRegex(ValueError, 'ordinary QC loop'):
                    make_stdin(o)
                text = make_namelist(o, har_cycle=True, resume=True)
                self.assertIn('har_cycle=.true.', text)
                self.assertIn("electronic_source='current_har'", text)
                self.assertIn("restart_file='previous/positive.restart'", text)
                self.assertNotIn('initial_covariance_is_local', text)
                self.assertNotIn('target_label=', text)
                for i, label in enumerate(labels, 1):
                    self.assertIn(f"target_labels({i})='{label}'", text)

    def test_unsupported_choices_do_not_fall_back(self):
        for key, value in [('SCFCALCPROG','Gaussian'), ('LAMAGOET_CRYSTAL_DENSITY_INTERFACE','xml'),
                           ('STOCKHOLDER_MODEL','cluster'), ('REFANHARM','true'),
                           ('PLOT_TONTO','true'), ('IAMTONTO','true'), ('TONTO_REFINEMENT_TARGET','other'),
                           ('MAXCYCLE','1'), ('CONVTOL','0')]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate_options(options(**{key:value}))

    def test_same_fit_residual_maps(self):
        validate_options(options(RESDENS='true'))
        validate_options(options(SHELXL_RESIDUAL_MAP='true', OMIT_REFLECTIONS='1 2 0'))

    def test_current_har_f_zachariasen(self):
        for kind in ('shared_u_mixture','independent_overtone'):
            o=options(CURVED_MODEL=kind, TONTO_REFINEMENT_TARGET='f', TONTO_WEIGHTING_SCHEME='sigma',
                      EXTI='yes', EXTINCTION_MODEL='zachariasen')
            validate_options(o)
            for bad in (dict(EXTINCTION_MODEL='becker-coppens'), dict(TONTO_WEIGHTING_SCHEME='shelxl')):
                with self.assertRaises(ValueError):
                    validate_options(o|bad)

    def test_early_target_and_status_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'input.cif'
            path.write_text('data_input\nloop_\n_atom_site_label\nCo1\nV1\n')
            _check_start(options(CIF=str(path)))
            with self.assertRaisesRegex(ValueError, 'asymmetric unit'):
                _check_start(options(CIF=str(path), POSITIVE_TARGETS='["V2"]'))
            path.write_text(path.read_text()+'_tonto_positive_fit_status converged\n')
            with self.assertRaisesRegex(ValueError, 'total U'):
                _check_start(options(CIF=str(path)))
            out = Path(tmp)/'scf.out'
            out.write_text(' == SCF ENDED - CONVERGENCE ON ENERGY      E(AU) -3.141D+00 CYCLES 9\n')
            self.assertEqual(_energy(out), -3.141)
            with out.open('ab') as stream:
                stream.write(b'\xff\n == SCF ENDED - incomplete\n')
            with self.assertRaises(ValueError):
                _energy(out)
            out.write_text(' == SCF ENDED - CONVERGENCE ON ENERGY      E(AU) -3.141D+00 CYCLES 9\n')
            out.write_text(out.read_text()+' == SCF ENDED - TOO MANY CYCLES   E(AU) -2.5E+00 CYCLES 50\n')
            with self.assertRaises(ValueError):
                _energy(out)

    def test_distinct_asu_and_representative_order_and_shift(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'geometry'
            header = ('TONTO_POSITIVE_HAR_GEOMETRY_V1\n2 3 cartesian_bohr_local_U_total_U_bohr2\n'
                      '10 0 0\n0 12 0\n0 0 15\n')
            rows = ['Co1 Co 27 1 0 0 1 1 2 3','V1 V 23 2 0 0 1 2 3 4',
                    'V1 V 23 2 1 0 1 2 3 4','Co1 Co 27 1 2 0 1 1 2 3','Co2 Co 27 1 0 0 1 11 2 3']
            path.write_text(header + ''.join(row + ' .1 .2 .3 0 0 0 .2 .3 .4 0 0 0\n' for row in rows))
            direct, asu, frag, reps = _geometry(path)
            labels = [a.label for a in reps]
            self.assertEqual(labels,['V1','Co1'])
            state = PositiveCycle(labels, [], np.zeros(2), np.eye(2), direct, asu, frag, '', {})
            self.assertEqual(state.xyz(crystal=True).splitlines()[0], '2')
            self.assertEqual(state.xyz(crystal=False).splitlines()[0], '3')
            self.assertAlmostEqual(float(state.xyz(crystal=True).splitlines()[2].split()[1]), .1)
            self.assertEqual(cycle_shift(state, replace(state, parameters=np.array([1.,2.])))['max_shift_over_esd'], 2.)
            with self.assertRaises(ValueError):
                cycle_shift(state, replace(state, labels=labels[::-1]))
            state.provenance = dict(source_directory=tmp, sha256={'geometry':_digest(path)})
            path.write_text(path.read_text().replace('Co1 Co 27','Co1 Co 28'))
            with self.assertRaises(ValueError):
                stage_restart(state, tmp)
            with self.assertRaises(ValueError):
                _geometry(path)

    def test_boundary_restart_implicit_fortran_exponent(self):
        from lamagoet_qt.positive_cycle import _restart_values
        raw = '-2.83002573506004566-100 1.10000000000000000E+00'
        self.assertEqual(list(map(float,_restart_values(raw))), [-2.83002573506004566e-100,1.1])
        with self.assertRaises(ValueError):
            float(_restart_values('1.0-10')[0])

    def test_conditional_fourfold_shift_and_face_transition(self):
        from lamagoet_qt.positive_cycle import _fourfold_normals
        r = np.array([[0,-1,0],[1,0,0],[0,0,1]])
        ops = [np.linalg.matrix_power(r,i) for i in range(4)]
        data = dict(site_rotations=ops+[-v for v in ops], shape_parameters=[0,0,.07,0])
        fields = dict(population_quartic_1='M1 1', mixed_quartic_1='M1 -1.5', fourfold_quartic_1='M1 1')
        self.assertEqual(_fourfold_normals(fields,1,'M1',data),[0,1,3])
        with self.assertRaisesRegex(ValueError,'coupled'):
            _fourfold_normals(fields | dict(mixed_quartic_1='M1 -2'),1,'M1',data)
        with self.assertRaisesRegex(ValueError,'label'):
            _fourfold_normals(fields,1,'M2',data)
        j = np.array([[1.],[1e-16]])
        cov = np.zeros((4,4))
        cov[:2,:2] = j @ j.T
        cov[3,3] = .25
        s = PositiveCycle([], [], np.zeros(4), cov, np.eye(3), [], [], '',
                          {'normal_shape_indices_zero_based':[0]}, j)
        step = replace(s,parameters=np.array([.1,1e-17+2e-20,0,.25]))
        self.assertAlmostEqual(cycle_shift(s,step)['max_shift_over_esd'],.5)
        with self.assertRaisesRegex(ValueError,'structural constraints'):
            cycle_shift(s,replace(step,parameters=np.array([.1,1e-10,0,.25])))
        with self.assertRaisesRegex(ValueError,'zero-variance'):
            cycle_shift(s,replace(step,parameters=np.array([.1,1e-17,.01,.25])))
        transition = cycle_shift(s,replace(step,provenance={}))
        self.assertTrue(transition['face_changed'])
        self.assertIsNone(transition['max_shift_over_esd'])

    def test_gui_tracks_job_not_separate_selector(self):
        from PySide6.QtWidgets import QApplication
        from lamagoet_qt.curved_controls import CurvedControls
        app = QApplication.instance() or QApplication([])
        w = CurvedControls()
        w.load(options(CURVED_MODEL='off'))
        w.model.setCurrentIndex(w.model.findData('shared_u_mixture'))
        w.positive.advanced.setChecked(True)
        self.assertFalse(w.positive.site_start.isHidden())
        self.assertEqual(w.values()['POSITIVE_SITE_START'],'true')
        for kind in ('shared_u_mixture', 'independent_overtone'):
            w.load(options(CURVED_MODEL=kind))
            self.assertEqual(w.values()['POSITIVE_SITE_START'],'false')
            w.positive.site_start.setChecked(True)
            w.load(options(**w.values()))
            self.assertEqual(w.values()['POSITIVE_SITE_START'],'true')
            self.assertTrue(w.source.isHidden())
            self.assertTrue(w.molecule.isHidden())
            self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'],'current_har')
            self.assertEqual(json.loads(w.values()['POSITIVE_TARGETS']),['Co1','V1'])
            self.assertTrue(w.fields['CURVED_OUTPUT'].isHidden())
            self.assertIn('numbered Tonto cycle', w.scope_note.text())
            self.assertIn('Only full-rank interior', w.scope_note.text())
            self.assertNotIn('conditional uncertainties', w.scope_note.text())
            self.assertIn('Normal ha_fit', w.scope_note.text())
            self.assertNotIn('NORMAL_HA_ADP', w.values())
            w.set_job_context('Crystal14', True)
            self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'],'iam')
            self.assertFalse(w.fields['CURVED_OUTPUT'].isHidden())
            w.set_job_context('elmodb', False)
            self.assertTrue(w.source.isHidden())
            self.assertEqual(w.values()['CURVED_ELECTRONIC_SOURCE'], 'current_har')
            self.assertIn('not yet supported', w.scope_note.text())
        w.close()
        app.processEvents()


if __name__ == '__main__':
    unittest.main()
