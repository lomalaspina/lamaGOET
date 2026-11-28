"""Explicit GN survives normalization; old native binaries fail before QC."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_runner_regressions import function_body

ROOT=Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.name=='posix', 'shell runner checks')
class ExplicitGN(unittest.TestCase):
    def test_normalization_input_and_capability(self):
        for runner in ('lamaGOET.sh','RUN_lamaGOET_release.sh'):
            text=(ROOT/runner).read_text()
            definition='_lower(){ printf "%s" "$1" | tr "[:upper:]" "[:lower:]"; }\n'
            for name in ('NORMALISE_ANHARMONIC_SOLVER_OPTIONS','WRITE_TONTO_SOLVER_OPTIONS','VALIDATE_TONTO_SOLVER_CAPABILITY'):
                definition+=name+'(){\n'+function_body(text,name)
            with self.subTest(runner=runner), tempfile.TemporaryDirectory() as tmp:
                p=Path(tmp)
                old=p/'old tonto';old.write_text('#!/bin/sh\nexit 0\n');old.chmod(0o700)
                new=p/'new tonto';new.write_text('#!/bin/sh\n# gauss-newton-direct explicitly selects the same undamped\nexit 0\n');new.chmod(0o700)
                # Marker fixtures exercise the preflight, not native semantics.
                for executable, expected in ((old,1),(new,0),(p/'missing',1)):
                    script=definition+'\nREFANHARM=true\nTONTO_LEAST_SQUARES_SOLVER=gauss-newton-direct\nLM_MAX_TRIALS=8\nMAXLSCYCLE=30\n'
                    script+='NORMALISE_ANHARMONIC_SOLVER_OPTIONS\n'
                    script+='test "$TONTO_LEAST_SQUARES_SOLVER:$LM_MAX_TRIALS:$MAXLSCYCLE" = gauss-newton-direct:8:30 || exit 3\n'
                    script+='WRITE_TONTO_SOLVER_OPTIONS\nTONTO="$1"\nVALIDATE_TONTO_SOLVER_CAPABILITY\n'
                    result=subprocess.run(['bash','-c',script,'test',str(executable)],cwd=p,text=True,capture_output=True)
                    self.assertEqual(result.returncode,expected,result.stderr)
                    self.assertIn('least_squares_solver= gauss-newton-direct',(p/'stdin').read_text())
                    self.assertNotIn('least_squares_solver= levenberg-marquardt',(p/'stdin').read_text())
                    self.assertIn('convergence is not guaranteed',result.stderr)
                # Preflight is run in each full runner after options, before QC.
                self.assertIn('VALIDATE_TONTO_SOLVER_CAPABILITY || exit 2',text)

if __name__=='__main__':unittest.main()
