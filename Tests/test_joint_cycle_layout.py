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
            JOBNAME='test', SCFCALCPROG='Crystal14', CURVED_MODEL='shared_u_mixture', POSITIVE_TARGETS='["Cl1"]',
            CURVED_ELECTRONIC_SOURCE='current_har', TONTO_REFINEMENT_TARGET='f2',
            CURVED_TARGET='Cl1', CURVED_OUTPUT='curved-refinement'))
        Path('test.GRED').write_text('density')
        Path('test.out').write_text('SCF ENDED - CONVERGENCE ON ENERGY E(AU) -123.4\n')
        Path('source.cif').write_text('initial')
        Path('obs').write_text('observations')
        Path('stdin').write_text('process_cif_and_c23_gred\npartition_model= oc-crystal23\n'
            'stockholder_model= periodic\nfile_name= source.cif\nc23_gred_file_name= test.GRED\nredirect obs\nphar_defragment\nha_fit\n')
        self.native = stack.enter_context(patch.object(job, '_run_native', side_effect=self.stub))
        stack.enter_context(patch.object(job, 'read_cycle', side_effect=self.state))
        stack.enter_context(patch.object(job, 'make_namelist', return_value='synthetic'))
        stack.enter_context(patch.object(job, 'cycle_shift', return_value={'max_shift_over_esd': 0.0}))

    @staticmethod
    def stub(folder, exe, remaining, density, option):
        assert option=='--ha-adp'
        for ext in ('cif', 'fcf'):
            (folder/('test.archive.'+ext)).write_text('simulated '+ext)
        (folder/'ha_adp.restart').write_text('simulated restart')
        (folder/'ha_adp.observations').write_text('1 0 0 1 1\n0 1 0 1 1\n')
        (folder/'stdout').write_text('simulated')

    @staticmethod
    def state(folder, source, crystal23, *, opts):
        prov = dict(source_directory=str(folder.resolve()),
                    sha256={name:job._digest(folder/name) for name in ('ha_adp.restart','ha_adp.observations')})
        return SimpleNamespace(local_cif='local', xyz=lambda crystal: 'xyz',
                               targets=[('Cl1',)], provenance=prov)

    def fit(self, step, **kwargs):
        return job.fit(self.opts, 'tonto', step, step+7, step+6,
                       100, run=kwargs.get('run', self.run_info))

    def test_normal_har_no_elapsed_timeout_but_retains_cycle_limit(self):
        opts = dict(self.opts, MAXCYCLE='50', CURVED_JOB_TIMEOUT='1', STOCKHOLDER_MODEL='periodic',
                    CIF='source.cif', HKL='obs')
        path = Path('settings')
        path.write_text('test')
        exe = Path('mock-tonto').absolute()
        exe.write_text('binary')
        receipt = dict(started=job.time.time()-35*86400, binding=dict(job='test',
            executable=str(exe), binary=job._digest(exe), options=job._digest(path)))
        argv = ['runner','fit','--options',str(path),'--tonto',str(exe),
                '--run-json',json.dumps(receipt),'--cycle','55','--density','54','--step']
        with patch.object(job,'load_job_options',return_value=opts), patch.object(job,'fit') as fit:
            with patch('sys.argv',argv+['50']):
                job.main()
            self.assertIsNone(fit.call_args.args[5])
            with patch('sys.argv',argv+['51']), self.assertRaisesRegex(ValueError,'cycle bounds'):
                job.main()
            fit.assert_called_once()

    def test_energy_uses_final_record(self):
        out = Path('test.out')
        self.assertEqual(job._energy(out), -123.4)
        with out.open('ab') as f:
            f.write(b'SCF ENDED - CONVERGENCE ON ENERGY E(AU) -1.234D+03\n')
        self.assertEqual(job._energy(out), -1234)
        with out.open('ab') as f:
            f.write(b'SCF ENDED - TOO MANY CYCLES\n')
        with self.assertRaisesRegex(ValueError,'successful final SCF'):
            job._energy(out)

    def test_reused_seven_then_eight(self):
        for model in ('shared_u_mixture', 'independent_overtone', 'free_surface', 'lissajous'):
            with self.subTest(model=model):
                self.opts['CURVED_MODEL'] = model
                self.opts['LISSAJOUS_TARGETS'] = '["Cl1"]'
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
                self.assertEqual((second/'cycle.nml').read_bytes(),(first/'ha_adp.restart').read_bytes())
                self.assertEqual((second/'accepted.json').read_bytes(),(second/'converged.json').read_bytes())
                self.assertFalse(Path('curved-refinement').exists())
                with self.assertRaisesRegex(ValueError,'preserved'):
                    self.fit(2)
                os.chdir('..')

    def test_older_verified_crystal_density_not_renumbered(self):
        base = Path.cwd()/'.lamagoet_qc_reuse'/'8.tonto_cycle.test.attempt-1'
        base.mkdir(parents=True)
        receipt = base/'qc-reuse.json'
        rec = dict(source_cycle=2, first_tonto_cycle=8, destination_job='test',
                   evidence_directory=str(base),
                   status='reused_completed_SCF_no_new_SCF_or_properties',
                   generated_cif_sha256=job._digest(Path('source.cif')),
                   restored_working_hashes={k:job._digest(Path('test.'+k)) for k in ['GRED','out']})
        receipt.write_text(json.dumps(rec))
        self.assertFalse(job.fit(self.opts,'tonto',1,8,7,100,run=self.run_info,crystal_receipt=receipt))
        first = Path('8.tonto_cycle.test')
        self.assertEqual(json.loads((first/'accepted.json').read_text())['density_cycle'],2)
        Path('source.cif').write_bytes((first/'8.test.fractional.cif1').read_bytes())
        self.assertTrue(self.fit(2))
        second = Path('9.tonto_cycle.test')
        self.assertEqual(json.loads((second/'accepted.json').read_text())['density_cycle'],8)

    def test_receipt_and_restart_must_match(self):
        self.fit(1)
        with self.assertRaisesRegex(ValueError,'another run'):
            self.fit(2, run=dict(self.run_info, started=2))
        Path('8.tonto_cycle.test/ha_adp.restart').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'state changed'):
            self.fit(2)
        self.assertFalse(Path('9.tonto_cycle.test').exists())
        self.assertEqual(self.native.call_count,1)

    def test_edited_model_or_energy_stops_before_next_fit(self):
        self.fit(1)
        first = Path('8.tonto_cycle.test')
        for name in ('cycle.nml','stdin','reflections','input.cif'):
            original = (first/name).read_bytes()
            (first/name).write_bytes(original+b' changed')
            with self.assertRaisesRegex(ValueError, 'inputs'):
                self.fit(2)
            (first/name).write_bytes(original)
        accepted = json.loads((first/'accepted.json').read_text())
        accepted['energy'] += 1
        (first/'accepted.json').write_text(json.dumps(accepted))
        with self.assertRaisesRegex(ValueError, 'energy'):
            self.fit(2)
        self.assertEqual(self.native.call_count, 1)
        self.assertFalse(Path('9.tonto_cycle.test').exists())

    def test_native_failure_before_summary(self):
        def stop(folder, *args):
            (folder/'process.log').write_text('ERROR STOP No certified molecular SCF\nBacktrace\n')
            raise subprocess.CalledProcessError(1, 'tonto')
        self.native.side_effect = stop
        with self.assertRaisesRegex(RuntimeError, 'No certified molecular SCF'):
            self.fit(1)
        self.assertFalse(Path('8.tonto_cycle.test/accepted.json').exists())

    def test_no_cross_layout_or_false_acceptance(self):
        with self.assertRaisesRegex(ValueError, 'receipt'):
            self.fit(1,run=None)
        self.assertFalse(Path('curved-refinement').exists())
        self.assertFalse(Path('8.tonto_cycle.test').exists())
        self.native.assert_not_called()

    def test_failure_preserves_diagnostics_without_acceptance(self):
        def stop(folder, *args):
            (folder/'ha_adp.summary').write_text(
                'status not_converged\nreason Iteration limit\nundamped_metric 0.1177\nrelative_undamped_step 1657\n')
            raise subprocess.CalledProcessError(2, 'tonto')
        self.native.side_effect = stop
        with self.assertRaisesRegex(RuntimeError, 'Iteration limit') as exc:
            self.fit(1)
        self.assertIn('metric=0.1177', str(exc.exception))
        self.assertIn('8.tonto_cycle.test/ha_adp.summary', Path('test.lst').read_text())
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
