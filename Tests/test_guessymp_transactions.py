"""No SCF: restart transactions and shell fallback must fail closed."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from lamagoet_tools import crystal_restart as cr
from lamagoet_tools.crystal_restart_impl import guessymp_checks as checks
from test_runner_regressions import RUNNERS, function_body

ROOT=Path(__file__).resolve().parents[1]
SHELL_ROOT=Path(os.environ.get('LAMAGOET_TEST_RUNNER_ROOT',ROOT))
REFUSAL='ERROR **** PGGP **** G-VECTOR NOT FOUND IN PREVIOUS DENSITY MATRIX\n'

class Transactions(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='restart-transaction-')
        self.addCleanup(self.temp.cleanup)
        self.old=Path.cwd();os.chdir(self.temp.name);self.addCleanup(os.chdir,self.old)
        self.base,self.provenance,self.meta=cr.paths('job')
        self.folder=self.base/'attempt';self.folder.mkdir()
        self.cold=b'cold input\r\nEND\r\n'
        self.warm=b'warm input\nGUESSYMP\nSAVEPRED\nEND\n'
        for name,data in [('cold.d12',self.cold),('candidate.d12',self.warm),
                          ('restart.f9',b'original source 9'),('restart.f13',b'original source 13')]:
            (self.folder/name).write_bytes(data)
        self.adapter=self.base/'adapter';self.adapter.write_text('test adapter')
        self.context=dict(test_runtime='fixture')
        self.record=dict(status='prepared',folder=str(self.folder.resolve()),context=self.context,
            input_sha256=cr.sha(self.folder/'cold.d12'),candidate_sha256=cr.sha(self.folder/'candidate.d12'),
            source_wave_sha256=cr.sha(self.folder/'restart.f9'),
            source_reducible_sha256=cr.sha(self.folder/'restart.f13'),
            adapter=str(self.adapter.resolve()),adapter_sha256=cr.sha(self.adapter))
        self.record['payload_sha256']=cr.common.payload_hash(self.record)
        cr.save(self.meta,self.record)
        Path('job.d12').write_bytes(self.cold);Path('job.f9').write_bytes(b'original source 9')
        self.runtime=patch.object(cr,'runtime',return_value=(self.context,None,None))
        self.runtime.start();self.addCleanup(self.runtime.stop)

    def promote(self):
        prefix=cr.promote('job','fixture|2')
        self.assertFalse(Path(prefix).is_absolute())
        self.assertEqual(Path(prefix+'.f9').read_bytes(),b'original source 9')
        self.assertEqual(Path(prefix+'.f13').read_bytes(),b'original source 13')
        self.assertEqual(Path('job.d12').read_bytes(),self.warm)

    def test_promote_preserves_previous_output_and_removes_stale_success(self):
        Path('job.out').write_text('previous SCF ENDED')
        self.promote()
        self.assertFalse(Path('job.out').exists())
        self.assertEqual((self.folder/'previous.out').read_text(),'previous SCF ENDED')

    def test_source_failure_retains_reason_and_does_not_prepare_or_launch(self):
        # A formerly valid source must not survive a failed new certification.
        cr.save(self.provenance,dict(status='verified_source_pair',source_pair_file='stale'))
        with patch.object(cr.provenance,'plain_input',return_value='fixture'), \
             patch.object(cr,'validated_scope',side_effect=ValueError('Outside validated spin settings')), \
             patch.object(cr,'prepare_pair') as make_pair, \
             patch.object(cr.subprocess,'run') as launch:
            with self.assertRaisesRegex(ValueError,'Outside validated spin settings'):
                cr.record_source('job','fixture|2')
            rejected=json.loads(self.provenance.read_text())
            self.assertEqual(rejected['status'],'invalid_no_completed_source_pair')
            self.assertEqual(rejected['failure_stage'],'source_certification')
            with self.assertRaisesRegex(ValueError,'Outside validated spin settings'):
                cr.prepare('job','fixture|2')
            make_pair.assert_not_called();launch.assert_not_called()
        self.assertEqual(json.loads(self.meta.read_text())['status'],'invalid_no_candidate')
        self.assertEqual(Path('job.d12').read_bytes(),self.cold)
        self.assertEqual(Path('job.f9').read_bytes(),b'original source 9')

    def test_legacy_invalid_or_incomplete_source_records_have_actionable_refusals(self):
        cases=[(dict(status='invalid_no_completed_source_pair'),'preceding certification warning'),
               (dict(status='verified_source_pair'),'provenance or checksum')]
        incomplete=dict(status='verified_source_pair',version=3,method='GUESSYMP')
        incomplete['payload_sha256']=cr.common.payload_hash(incomplete)
        cases.append((incomplete,'missing its reducible-density path'))
        for record,message in cases:
            with self.subTest(record=record),patch.object(cr,'runtime') as runtime:
                cr.save(self.provenance,record)
                with self.assertRaisesRegex(ValueError,message):cr.prepare('job','fixture|2')
                runtime.assert_not_called()
        self.provenance.unlink()
        with self.assertRaisesRegex(ValueError,'No previous successful SCF'):
            cr.prepare('job','fixture|2')

    def test_only_supported_refusal_rolls_back_byte_exact_and_preserves_logs(self):
        self.promote();Path('job.out').write_text(REFUSAL)
        (self.base/'job.scf-wrapper.log').write_text('wrapper failure log')
        cr.rollback_missing_vector('job','fixture|2')
        self.assertEqual(Path('job.d12').read_bytes(),self.cold)
        self.assertEqual((self.folder/'failed-restart.out').read_text(),REFUSAL)
        self.assertEqual((self.folder/'failed-wrapper.log').read_text(),'wrapper failure log')
        self.assertEqual(json.loads((self.folder/'fallback.json').read_text())['restored_input_sha256'],
                         hashlib.sha256(self.cold).hexdigest())
        with self.assertRaises(ValueError):cr.rollback_missing_vector('job','fixture|2')

    def test_other_errors_or_scf_started_never_get_automatic_cold_retry(self):
        self.promote()
        for output in ('',REFUSAL+'CYC   1 ETOT(AU) -10\n',REFUSAL+'SCF ENDED\n',
                       REFUSAL+'ERROR **** OTHER **** failure\n',REFUSAL+'NaN\n','SIGSEGV\n'):
            with self.subTest(output=output):
                Path('job.out').write_text(output)
                with self.assertRaises(ValueError):cr.rollback_missing_vector('job','fixture|2')
                self.assertEqual(Path('job.d12').read_bytes(),self.warm)
                self.assertFalse((self.folder/'failed-restart.out').exists())

    def test_artifact_tampering_is_rejected_before_promotion(self):
        for name in ('cold.d12','candidate.d12','restart.f9','restart.f13'):
            with self.subTest(name=name):
                path=self.folder/name;original=path.read_bytes();path.write_bytes(original+b'bad')
                with self.assertRaises(ValueError):cr.promote('job','fixture|2')
                self.assertEqual(Path('job.d12').read_bytes(),self.cold)
                path.write_bytes(original)
        for path in (self.adapter,Path('job.f9'),Path('job.d12')):
            original=path.read_bytes();path.write_bytes(original+b'bad')
            with self.assertRaises(ValueError):cr.promote('job','fixture|2')
            path.write_bytes(original)

    def test_metadata_runtime_and_path_tampering_are_rejected(self):
        for change in (dict(context={'test_runtime':'different'}),dict(folder=str(self.old)),
                       dict(status='completed')):
            bad=dict(self.record,**change);bad['payload_sha256']=cr.common.payload_hash(bad);cr.save(self.meta,bad)
            with self.subTest(change=change),self.assertRaises(ValueError):cr.promote('job','fixture|2')
        bad=dict(self.record,source_wave_sha256='0'*64);cr.save(self.meta,bad)
        with self.assertRaises(ValueError):cr.promote('job','fixture|2')

    def test_failed_attempt_that_modified_source_cannot_retry(self):
        self.promote();Path('job.out').write_text(REFUSAL);Path('job.f9').write_bytes(b'changed')
        with self.assertRaises(ValueError):cr.rollback_missing_vector('job','fixture|2')
        self.assertEqual(Path('job.d12').read_bytes(),self.warm)

    def test_completion_checks_require_matching_input_and_output(self):
        self.promote()
        with self.assertRaises(FileNotFoundError):cr.verify_attempt('job','fixture|2')
        Path('job.out').write_text('synthetic output')
        with patch.object(cr.provenance,'verify_completed_attempt',return_value={'cycles':3}) as verify:
            result=cr.verify_attempt('job','fixture|2')
            self.assertEqual(result['status'],'completed_geometry_and_mapping_checks')
            verify.assert_called_once()
            self.assertTrue((self.folder/'completion.json').exists())
            Path('job.d12').write_text('different input')
            with self.assertRaises(ValueError):cr.verify_attempt('job','fixture|2')

    def test_runtime_rejects_unsupported_rank_before_accessing_driver(self):
        self.runtime.stop()
        for context in ('runcry23|3','runcry23|4','invalid','runcry23|0'):
            with self.subTest(context=context),self.assertRaises(ValueError):cr.runtime(context)

    def test_source_pair_normalization_and_checksums(self):
        wave=self.folder/'restart.f9';reducible=self.folder/'restart.f13'
        record=dict(status='pass_source_pair',source_unchanged=True,clean_properties_completion=True,
            no_SCF=True,exit_code=0,source_sha256=cr.sha(wave),reducible_sha256=cr.sha(reducible),
            dimensions=dict(atoms=46,shells=360,AOs=776),F000=[380.,0.])
        checks.verify_source_pair(record,wave,reducible)
        for change in (dict(no_SCF=False),dict(exit_code=1),dict(F000=[379.,0.]),
                       dict(dimensions=dict(atoms=46,shells=360,AOs=777)),dict(source_sha256='0'*64)):
            with self.subTest(change=change),self.assertRaises(ValueError):
                checks.verify_source_pair(dict(record,**change),wave,reducible)

    def test_incomplete_mapping_is_not_accepted(self):
        good='NUMBER OF COUPLE SETS (NEW, OLD, FOUND): 10 11 10\nNUMBER OF IRREDUCIBLE G VECTORS : 20 22 20\n'
        checks.mapping_evidence(good)
        for value in ('',good*2,good.replace('10 11 10','10 11 9'),good.replace('20 22 20','20 19 20'),good+REFUSAL):
            with self.subTest(value=value),self.assertRaises(ValueError):checks.mapping_evidence(value)

    def test_density_preparation_parsing_and_failure_records_without_scf(self):
        properties=Path('synthetic-properties');properties.write_bytes(b'not an executable')
        output=('N. OF ATOMS PER CELL 46\nNUMBER OF SHELLS 360\nNUMBER OF AO 776\n'
                'REAL PART   IMAG. PART    Fhkl\n\n'
                '  0  0  0  0.000  0.000  0.000  0.3800E+03  0.0000E+00  0.3800E+03\n'
                ' TTTTTTT XFAC\n ENDPROP\n')
        for suffix,success in (('',True),('ERROR **** invalid result\n',False),('NaN\n',False)):
            def fake_process(command,**kwargs):
                kwargs['stdout'].write((output+suffix).encode())
                (Path(kwargs['cwd'])/'fort.13').write_bytes(b'test reducible density')
                return subprocess.CompletedProcess(command,0)
            with patch.object(cr.subprocess,'run',side_effect=fake_process):
                if success:
                    folder,record=cr.prepare_pair('job',self.base,properties)
                    self.assertEqual(record['F000'],[380.,0.])
                    self.assertEqual(record['status'],'pass_source_pair')
                    self.assertEqual((folder/'INPUT').read_text(),'XFAC\n1 0\n0 0 0\nEND\nEND\n')
                    self.assertTrue(record['source_unchanged'])
                else:
                    before=set(self.base.glob('job.source-pair.*'))
                    with self.assertRaises(ValueError):cr.prepare_pair('job',self.base,properties)
                    created=set(self.base.glob('job.source-pair.*'))-before
                    self.assertEqual(len(created),1)
                    self.assertEqual(json.loads((created.pop()/'run.json').read_text())['status'],'failed')

@unittest.skipUnless(os.name=='posix' and shutil.which('bash'),'requires bash')
class ShellControl(unittest.TestCase):
    def shell(self,code):
        with tempfile.TemporaryDirectory(prefix='guessymp-shell-') as tmp:
            return subprocess.run(['bash','-c','source "$1"\n'+code,'test',
                str(SHELL_ROOT/'lamagoet_shell_env.sh')],cwd=tmp,text=True,capture_output=True,
                env=dict(os.environ,LAMAGOET_DIR=str(ROOT)))

    def run_case(self,scenario):
        code='''
LAMAGOET_CRYSTAL_RESTART_KIND=GUESSYMP
_lamagoet_guessymp_tool() {
 printf '%s\\n' "$1" >> tool-calls
 case "$1" in
 driver) printf '%s\\n' /test-adapter;;
 verify) [ "$scenario" = success ];;
 rollback) [ "$scenario" = missing ];;
 esac
}
_lamagoet_run_crystal23() {
 printf 'launch:%s:%s\\n' "${4:-cold}" "${CRYSTAL_PARALLEL_BIN:-normal}" >> launches
 if [ -n "$4" ] && [ "$scenario" != success ]; then return 1; fi
}
_lamagoet_run_crystal23_verified runcry23 2 job saved-pair
rc=$?
cat launches tool-calls
exit "$rc"
'''
        return self.shell('scenario='+scenario+'\n'+code)

    def test_success_one_attempt_and_completion_check(self):
        result=self.run_case('success');self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.count('launch:'),1)
        self.assertIn('launch:saved-pair:/test-adapter',result.stdout)
        self.assertIn('verify\n',result.stdout);self.assertNotIn('rollback',result.stdout)

    def test_supported_refusal_one_cold_retry_only(self):
        result=self.run_case('missing');self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual(result.stdout.count('launch:'),2)
        self.assertIn('launch:cold:normal',result.stdout);self.assertIn('rollback',result.stdout)
        self.assertIn('retrying the identical geometry with a fresh SCF from scratch',result.stderr)
        self.assertNotIn('cold',result.stderr.lower())

    def test_unrecognized_failure_no_cold_retry(self):
        result=self.run_case('other');self.assertNotEqual(result.returncode,0)
        self.assertEqual(result.stdout.count('launch:'),1)
        self.assertNotIn('launch:cold',result.stdout)

    def test_legacy_promotion_uses_only_f9_not_unrelated_f13(self):
        result=self.shell('''
mkdir .lamagoet_crystal_mpi
printf 'cold\\nEND\\n' > job.d12
printf 'old wave' > job.f9
printf 'unrelated density' > job.f13
LAMAGOET_CRYSTAL_RESTART_KIND=GUESSP
prefix=$(_lamagoet_promote_crystal_restart job 'runcry23|1') || exit 1
cmp job.f9 "$prefix.f9" || exit 2
[ ! -e "$prefix.f13" ] || exit 3
grep -q GUESSP job.d12
''')
        self.assertEqual(result.returncode,0,result.stderr)

    @unittest.skipUnless(shutil.which('bc'),'runner requires bc')
    def test_both_real_input_generators_bind_guessymp_and_one_cold_fallback(self):
        setup=r'''
I=1 JOBNAME=job SPACEGROUPHM=unused CIF=input.cif
USEHMSYM=false XTALSETTING=0 SUPERCON=false GAUSGEN=false
BASISSETG=POB-TZVP-REV2 METHOD=pbe SHRINKA=4 SHRINKB=4
SCFCALC_BIN=runcry23 NUMPROC=2 USEGUESS=true
printf 'a cell parameter ............ 5\nb cell parameter ............ 6\nc cell parameter ............ 7\nalpha angle ................. 90\nbeta  angle ................. 90\ngamma angle ................. 90\n' > stdout
printf '_symmetry_Int_Tables_number 16\n' > input.cif
printf '2\ncomment\n1 0.1 0.2 0.3\n1 0.4 0.2 0.3\n' > job.xyz
_lamagoet_crystal_cycle_zero() { return 0; }
_lamagoet_can_reuse_crystal_restart() { LAMAGOET_CRYSTAL_RESTART_KIND=GUESSYMP; return 0; }
_lamagoet_guessymp_tool() {
 case "$1" in
 promote) cp job.d12 saved-cold.d12; sed -i '$iGUESSYMP\nSAVEPRED' job.d12; printf '%s\n' saved-pair;;
 driver) printf '%s\n' /test-adapter;;
 verify) printf '%s\n' verified; [ "$scenario" = success ];;
 rollback) [ "$scenario" = missing ] || return 2; cp job.out preserved-failure.out; cp saved-cold.d12 job.d12;;
 *) return 2;;
 esac
}
_lamagoet_run_crystal23() {
 printf 'launch:%s\n' "${4:-cold}"
 if [ -n "$4" ]; then
   [ "$4" = saved-pair ] && [ "${CRYSTAL_PARALLEL_BIN:-}" = /test-adapter ] || return 3
   grep -q GUESSYMP job.d12 && grep -q SAVEPRED job.d12 || return 4
   if [ "$scenario" = missing ]; then printf 'known failure\n' > job.out; return 1; fi
 else
   ! grep -q GUESSYMP job.d12 && cmp saved-cold.d12 job.d12 && test -s preserved-failure.out || return 5
 fi
 printf '== SCF ENDED - CONVERGENCE ON ENERGY\n' > job.out
}
_lamagoet_record_crystal_restart() { printf '%s\n' recorded-completed; exit 0; }
TONTO_TO_CRYSTAL
'''
        for runner in RUNNERS:
            for scenario in ('success','missing'):
                with self.subTest(runner=runner.name,scenario=scenario):
                    function='TONTO_TO_CRYSTAL() {\n'+function_body(runner.read_text(),'TONTO_TO_CRYSTAL')+'\n'
                    result=self.shell(function+'\nscenario='+scenario+'\n'+setup)
                    self.assertEqual(result.returncode,0,result.stdout+result.stderr)
                    self.assertEqual(result.stdout.count('launch:'),1 if scenario=='success' else 2)
                    self.assertEqual(result.stdout.count('recorded-completed'),1)
                    self.assertIn('launch:saved-pair',result.stdout)
                    self.assertIn('verified' if scenario=='success' else 'launch:cold',result.stdout)

if __name__=='__main__':unittest.main(verbosity=2)
