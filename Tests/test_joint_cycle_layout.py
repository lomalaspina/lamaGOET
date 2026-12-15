"""Exercise the archive contract without an SCF or a least-squares run."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from lamagoet_qt import positive_har_job as job
from lamagoet_qt.curved_job import standalone_directory
from lamagoet_qt.options_schema import complete_job_options


class JointCycleLayout(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = stack.enter_context(tempfile.TemporaryDirectory())
        stack.callback(os.chdir, Path.cwd())
        os.chdir(tmp)
        self.run_info = dict(binding={'job': 'test'}, started=1)
        self.opts = complete_job_options(dict(
            JOBNAME='test', CURVED_MODEL='shared_u_mixture', POSITIVE_TARGETS='["Cl1"]',
            CURVED_ELECTRONIC_SOURCE='current_har', TONTO_REFINEMENT_TARGET='f2',
            CURVED_TARGET='Cl1', CURVED_OUTPUT='curved-refinement'))
        Path('test.GRED').write_text('density')
        Path('test.out').write_text('SCF ENDED - CONVERGENCE ON ENERGY E(AU) -123.4\n')
        Path('source.cif').write_text('initial')
        Path('obs').write_text('observations')
        Path('stdin').write_text('process_cif_and_c23_gred\npartition_model= oc-crystal23\n'
            'stockholder_model= periodic\nfile_name= source.cif\nc23_gred_file_name= test.GRED\nredirect obs\n')
        self.native = stack.enter_context(patch.object(job, '_run_native', side_effect=self.stub))
        for name in ('read_accepted_cycle', 'read_periodic_angular'):
            stack.enter_context(patch.object(job, name, side_effect=self.state))
        stack.enter_context(patch.object(job, 'cycle_shift', return_value={'max_shift_over_esd': 0.0}))

    @staticmethod
    def stub(folder, exe, remaining, density, option):
        prefix = 'curved' if option == '--curved-adp' else 'positive'
        for ext in ('cif', 'fcf', 'restart', 'model.json'):
            (folder/(prefix+'.'+ext)).write_text('simulated '+ext)
        (folder/(prefix+'.factors')).write_text('1 0 0 1 1\n0 1 0 1 1\n')
        (folder/'stdout').write_text('simulated')

    @staticmethod
    def state(folder, source, crystal23):
        prefix = 'curved' if (folder/'curved.restart').exists() else 'positive'
        name = prefix+'.restart'
        prov = dict(source_directory=str(folder.resolve()), sha256={name:job._digest(folder/name)})
        if prefix == 'curved':
            prov['angular_restart'] = job.angular_targets(dict(
                complete_job_options({}), CURVED_MODEL='free_surface', CURVED_TARGET='Cl1'))
        return SimpleNamespace(local_cif='local', xyz=lambda crystal: 'xyz',
                               targets=[('Cl1',)], provenance=prov)

    def fit(self, step, **kwargs):
        return job.fit(self.opts, 'tonto', Path('curved-refinement'), step, step+7, step+6,
                       100, run=kwargs.get('run', self.run_info))

    def test_reused_seven_then_eight(self):
        for model in ('shared_u_mixture', 'independent_overtone', 'free_surface'):
            with self.subTest(model=model):
                self.opts['CURVED_MODEL'] = model
                Path(model).mkdir()
                for name in ('source.cif','test.GRED','test.out','obs','stdin'):
                    Path(model,name).write_bytes(Path(name).read_bytes())
                os.chdir(model)
                self.assertFalse(self.fit(1))
                first, second = Path('8.tonto_cycle.test'), Path('9.tonto_cycle.test')
                self.assertEqual(json.loads((first/'accepted.json').read_text())['density_cycle'],7)
                self.assertFalse((first/'converged.json').exists())
                self.assertEqual((first/'8.test.archive.cif').read_text(),'simulated cif')
                Path('source.cif').write_bytes((first/'8.test.fractional.cif1').read_bytes())
                self.assertTrue(self.fit(2))
                prefix = 'curved' if model == 'free_surface' else 'positive'
                if prefix == 'positive':
                    self.assertEqual((second/'previous/positive.restart').read_text(),'simulated restart')
                self.assertTrue((second/(prefix+'.model.json')).is_file())
                self.assertEqual((second/'accepted.json').read_bytes(),(second/'converged.json').read_bytes())
                self.assertFalse(Path('curved-refinement').exists())
                with self.assertRaisesRegex(ValueError,'preserved'):
                    self.fit(2)
                os.chdir('..')

    def test_receipt_and_restart_must_match(self):
        self.fit(1)
        with self.assertRaisesRegex(ValueError,'another run'):
            self.fit(2, run=dict(self.run_info, started=2))
        Path('8.tonto_cycle.test/positive.restart').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'state changed'):
            self.fit(2)
        self.assertFalse(Path('9.tonto_cycle.test').exists())
        self.assertEqual(self.native.call_count,1)

    def test_no_cross_layout_or_false_acceptance(self):
        root = Path('curved-refinement')
        root.mkdir()
        self.assertFalse(self.fit(1, run=None))
        self.assertTrue((root/'fit-1/accepted.json').is_file())
        with self.assertRaises(FileNotFoundError):
            self.fit(2)
        Path('source.cif').write_text('local')
        self.assertTrue(self.fit(2, run=None))
        self.assertTrue((root/'converged.json').is_file())

    def test_failure_preserves_diagnostics_without_acceptance(self):
        def stop(folder, *args):
            (folder/'positive.summary').write_text(
                'status not_converged\nreason Iteration limit\nundamped_metric 0.1177\nrelative_undamped_step 1657\n')
            raise subprocess.CalledProcessError(2, 'tonto')
        self.native.side_effect = stop
        with self.assertRaisesRegex(RuntimeError, 'Iteration limit') as exc:
            self.fit(1)
        self.assertIn('metric=0.1177', str(exc.exception))
        self.assertIn('8.tonto_cycle.test/positive.summary', Path('test.lst').read_text())
        self.assertFalse(Path('8.tonto_cycle.test/accepted.json').exists())
        self.assertFalse(Path('test.xyz').exists())
        with self.assertRaises(FileNotFoundError):
            self.fit(2)
        self.assertEqual(self.native.call_count,1)

    def test_default_and_legacy_standalone_names(self):
        for old in ('', 'curved-refinement'):
            self.assertEqual(standalone_directory(dict(self.opts, CURVED_OUTPUT=old)), '1.tonto_cycle.test')
        self.assertEqual(standalone_directory(dict(self.opts, CURVED_OUTPUT='explicit')), 'explicit')
        with self.assertRaises(ValueError):
            standalone_directory(dict(self.opts, JOBNAME='../other'))


if __name__ == '__main__':
    unittest.main()
