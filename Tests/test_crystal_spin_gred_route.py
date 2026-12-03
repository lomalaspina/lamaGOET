"""Exercise the actual runner functions; never launch a QC calculation."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from test_runner_regressions import RUNNERS, function_body

class SpinGredRoute(unittest.TestCase):
    def run_case(self,runner,interface,multiplicity,method,artifact):
        text=runner.read_text(encoding='utf-8')
        names=('CRYSTAL_GRED_IMPORT_SUPPORTED','CRYSTAL_DENSITY_ARTIFACT_READY',
               'CRYSTAL_GRED_TONTO_PROATOM_BASIS','READ_CRYSTAL_WFN')
        definitions='\n'.join(n+'(){\n'+function_body(text,n) for n in names)
        script=definitions+'''
_lower(){ printf '%s' "$1" | tr '[:upper:]' '[:lower:]'; }
if CRYSTAL_DENSITY_ARTIFACT_READY; then echo ready; else echo missing; fi
READ_CRYSTAL_WFN
'''
        with tempfile.TemporaryDirectory() as d:
            if artifact:(Path(d)/artifact).write_text('fixture')
            env=dict(os.environ,LAMAGOET_CRYSTAL_DENSITY_INTERFACE=interface,
                     MULTIPLICITY=str(multiplicity),METHOD=method,BASISSETDIR='/unused/basis',JOBNAME='probe')
            p=subprocess.run(['bash','-c',script],cwd=d,env=env,capture_output=True,text=True)
            content=(Path(d)/'stdin').read_text() if (Path(d)/'stdin').exists() else ''
            return p,content

    def test_gred_does_not_switch_for_spin_or_method(self):
        for runner in RUNNERS:
            for m in (1,2,6):
                for method in ('rhf','PBE0','uhf','uks','ublyp','ub3lyp','upbe','upbepbe','upbe0','upbe1pbe'):
                    with self.subTest(runner=runner.name,m=m,method=method):
                        p,text=self.run_case(runner,'gred',m,method,'GenerateXML_dat.GRED')
                        self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'ready')
                        self.assertIn('process_cif_and_c23_gred',text);self.assertNotIn('process_cif_and_c23_xml',text)
                        self.assertNotIn('   basis_name=',text);self.assertIn('slaterbasis_name=',text)

    def test_missing_gred_does_not_use_available_xml(self):
        for runner in RUNNERS:
            p,text=self.run_case(runner,'gred',6,'PBE0','GenerateXML.XML')
            self.assertEqual(p.stdout.strip(),'missing');self.assertIn('process_cif_and_c23_gred',text)
            self.assertNotIn('process_cif_and_c23_xml',text)

    def test_xml_only_by_explicit_selection(self):
        for runner in RUNNERS:
            p,text=self.run_case(runner,'xml',6,'PBE0','GenerateXML.XML')
            self.assertEqual(p.returncode,0,p.stderr);self.assertEqual(p.stdout.strip(),'ready')
            self.assertIn('process_cif_and_c23_xml',text);self.assertNotIn('process_cif_and_c23_gred',text)

    def test_unknown_interface_fails_without_output(self):
        for runner in RUNNERS:
            p,text=self.run_case(runner,'typo',6,'PBE0','GenerateXML.XML')
            self.assertEqual(p.returncode,2);self.assertIn('no automatic fallback',p.stderr);self.assertEqual(text,'')

if __name__=='__main__':unittest.main()
