"""No QC program needed: split vendor inputs, both runner contracts, joint staging."""
from pathlib import Path
import os
import subprocess as sp
import tempfile
import unittest
from test_runner_regressions import RUNNERS, function_body
from lamagoet_qt.positive_har_job import _stage_input, _run_native

ROOT = Path(__file__).resolve().parents[1]


class CheckedKred(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.wd = Path(tmp.name)

    def shell(self, text):
        return sp.run(['bash', '-c', f'source "{ROOT}/lamagoet_shell_env.sh"\n'+text],
                      cwd=self.wd, capture_output=True, text=True)

    def test_scf_cannot_run_previous_properties_deck(self):
        for name in ('properties.d3', 'test.d3', 'test.d12', 'test.f9', 'test.f98'):
            (self.wd/name).write_text(name)
        (self.wd/'old').mkdir()
        (self.wd/'old/r.f9').write_text('restart')
        driver = self.wd/'runcry23'
        driver.write_text("""#!/bin/bash
set -eu
test ! -e "$CRY23_INP/$1.d3"
test ! -e "$CRY23_INP/properties.d3"
grep -qx test.d12 "$CRY23_INP/$1.d12"
grep -qx restart "$CRY23_INP/$2.f9"
""")
        driver.chmod(0o755)
        p = self.shell('''set -e
_lamagoet_run_crystal23 ./runcry23 1 test old/r
dir=$(_lamagoet_kred_deck test 4 6)
test ! -e "$dir/test.f98"
grep -qx test.f9 "$dir/test.f9"
cat "$dir/test.d3"
''')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "NEWK\n4 6\n1 0\nCRYAPI_OUT\nEND\n")
        self.assertEqual((self.wd/'test.d3').read_text(), 'test.d3')
        self.assertEqual((self.wd/'properties.d3').read_text(), 'properties.d3')

    def test_checked_artifacts_and_keyword_order(self):
        for runner in RUNNERS:
            text = runner.read_text()
            code = '\n'.join(n+'(){\n'+function_body(text,n) for n in
                ('CRYSTAL_GRED_IMPORT_SUPPORTED','CRYSTAL_GRED_TONTO_PROATOM_BASIS',
                 'CRYSTAL_DENSITY_ARTIFACT_READY','READ_CRYSTAL_WFN'))
            code += '''
JOBNAME=test
CRYSTAL_CHECK_KRED=true
LAMAGOET_CRYSTAL_DENSITY_INTERFACE=gred
CRYSTAL_DENSITY_ARTIFACT_READY || exit 3
READ_CRYSTAL_WFN
'''
            for ext in ('GRED','KRED'):
                (self.wd/('test.'+ext)).write_text(ext)
            log = self.wd/'test.outp'
            log.write_text('ERROR **** F90MAIN3 **** NEWK\nEEEEEEEEEE TERMINATION\n')
            self.assertEqual(self.shell(code).returncode, 3)
            log.write_text('EEEEEEEEEE TERMINATION\n')
            (self.wd/'stdin').write_text('')
            p = self.shell(code)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('process_cif_and_c23_gred\n   check_har_kred= test.KRED',
                          (self.wd/'stdin').read_text())
            (self.wd/'test.KRED').unlink()
            self.assertEqual(self.shell(code).returncode, 3)

    def test_prior_successful_log_cannot_certify_new_properties(self):
        for name in ('runprop23', 'runcry23'):
            driver = self.wd/name
            driver.write_text('#!/bin/bash\necho new > "$1"_dat.GRED\necho new > "$1"_dat.KRED\n')
            driver.chmod(0o755)
        (self.wd/'job.outp').write_text('EEEEEEEEEE TERMINATION\n')
        (self.wd/'job.f9').write_text('wave')
        p = self.shell('''kred_inputs=$(_lamagoet_kred_deck job 3 3)
_lamagoet_run_crystal23_properties ./runcry23 1 job job job
''')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('Missing current NEWK', p.stderr)
        self.assertFalse((self.wd/'job.KRED').exists())

    def test_joint_stages_only_the_matched_pair(self):
        folder = self.wd/'cycle'
        folder.mkdir()
        previous = Path.cwd()
        self.addCleanup(os.chdir, previous)
        os.chdir(self.wd)
        for name in ['test.GRED','test.KRED','model.cif','data']:
            Path(name).write_text(name)
        Path('stdin').write_text('''file_name= model.cif
c23_gred_file_name= test.GRED
process_cif_and_c23_gred
check_har_kred= test.KRED
partition_model= oc-crystal23
stockholder_model= periodic
redirect data
phar_defragment
ha_fit
''')
        inputs,_ = _stage_input(folder, 'test')
        self.assertIn('kred', inputs)
        self.assertIn('check_har_kred= density.KRED', (folder/'stdin').read_text())
        exe = self.wd/'tonto'
        exe.write_text('#!/bin/bash\nset -e\ngrep -qx test.GRED density.GRED\ngrep -qx test.KRED density.KRED\n')
        exe.chmod(0o755)
        _run_native(folder,exe,10,Path('test.GRED'),'--ha-adp',kred=Path('test.KRED'))
        self.assertFalse(list(folder.glob('density.*')))


if __name__ == '__main__':
    unittest.main()
