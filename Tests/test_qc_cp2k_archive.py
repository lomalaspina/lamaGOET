"""CP2K archive evidence, no-clobber staging and periodic runner handoff."""
from pathlib import Path
import json
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from Tests.test_cp2k_native_interface import definitions
from Tests.test_runner_regressions import function_body
from lamagoet_tools import cp2k_archive_contract as contract
from lamagoet_qt import qc_cp2k_archive as archive
from lamagoet_qt.qc_archive_restart import sha,next_cycle

ROOT=Path(__file__).resolve().parents[1]
SUBSYS='''&SUBSYS
  &CELL
    A 5.29177210903 0 0
    B 0 5.29177210903 0
    C 0 0 5.29177210903
    PERIODIC XYZ
  &END CELL
  &COORD
    SCALED T
    H 0 0 0
    H 0 0 0.1
  &END COORD
  &KIND H
    ELEMENT H
    BASIS_SET fixture
    POTENTIAL ALL
  &END KIND
&END SUBSYS
'''
MOKP='''# CP2K_KPOINT_MO_DUMP, Version 2.0
# DIMENSIONS: natom nspins nao nkp = 2 1 2 1
# NMO = 2
# USE_REAL_WFN = T
# AO_EXPORT_TYPE = GTO_BASIS
# CELL_VECTORS [Bohr]
10 0 0
0 10 0
0 0 10
# ATOM_LIST: Atom_ID Element Z_nuc Z_eff X [Bohr] Y [Bohr] Z [Bohr] First_AO Last_AO
1 H 1 1 0 0 0 1 1
2 H 1 1 0 0 1 2 2
# KPOINT_LIST: ikp kx ky kz weight
1 0 0 0 1
# GTO_BASIS
1 0
s 1 1.00
1.0 1.0
2 0
s 1 1.00
1.0 1.0
# BEGIN_KPOINT_SPIN ikp ispin = 1 1
# EIGENVALUES
-1 1
# OCCUPATIONS
2 0
# MO_COEFF_RE
1 1 1.0
2 2 1.0
# END_KPOINT_SPIN ikp ispin = 1 1
'''


def deck(path,subsys,basis):
    result=subprocess.run(['bash','-eu','-c',definitions('_cp2k_write_input')+
        'METHOD=PBE\nCP2K_KPOINT_GRID="1 1 1"\n_cp2k_write_input '+
        ' '.join(map(shlex.quote,[str(path),'job',str(basis),'0','1','PBE',str(subsys),'ATOMIC']))],text=True,capture_output=True)
    if result.returncode:raise AssertionError(result.stderr)


def fixture(root):
    cycle=root/'1.CP2K.cycle.job';cycle.mkdir()
    basis=root/'basis';basis.write_text('H fixture\n1\n1 0 0 1 1\n1.0 1.0\n')
    subsys=cycle/'1.job.subsys.inc';subsys.write_text(SUBSYS)
    inp=cycle/'1.job.cp2k.inp';deck(inp,subsys,basis)
    snapshot=cycle/'1.job.cp2k-input.json';contract.capture(snapshot,inp,'/bin/true')
    output=cycle/'1.job.cp2k.out'
    output.write_text('Number of electrons: 2\n*** SCF run converged in 5 steps ***\n'+''.join(
        f'{kind} CSR write| 3 periodic images\nNumber X Y Z\n1 0 0 0\n2 1 0 0\n3 -1 0 0\n' for kind in ('P','S','KS'))+
        'ENERGY| Total FORCE_EVAL ( QS ) energy [hartree] -1.1\nPROGRAM ENDED AT\n')
    mokp=cycle/'job.mokp';mokp.write_text(MOKP)
    for kind in ('P','S','KS'):
        for i in range(1,4):
            values=[] if i!=1 else ([(1,1,2)] if kind=='P' else [(j,j,1 if kind=='S' else -j) for j in (1,2)])
            (cycle/f'native-{kind}_SPIN_1_R_{i}.csr').write_text(''.join(f'{a:8d}{b:8d}{v:23.14E}\n' for a,b,v in values))
    receipt=cycle/'1.job.cp2k-archive.json';contract.archive(snapshot,output,mokp,receipt,0)
    return cycle,snapshot,basis


class CP2KArchiveTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix='cp2k archive ');self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.cycle,self.snapshot,self.basis=fixture(self.root)
        self.cif=self.root/'current.cif';self.cif.write_text('current CIF fixture\n')

    def inspect(self):return archive.inspect_archive(self.cycle,'job',self.snapshot)

    def test_compressed_scf_receipt_and_damage(self):
        import gzip
        path=self.cycle/'1.job.cp2k.out'
        original=path.read_bytes()
        hashes=self.inspect()['hashes']
        packed=path.with_suffix('.out.gz')
        packed.write_bytes(gzip.compress(original))
        self.assertEqual(self.inspect()['hashes'],hashes)
        path.write_bytes(original+b'conflict')
        with self.assertRaisesRegex(ValueError,'disagree'):self.inspect()
        path.unlink()
        self.assertEqual(self.inspect()['hashes'],hashes)
        found=self.inspect()
        found['cif_sha256']=sha(self.cif)
        record=archive.stage(found,self.root,'job',self.snapshot,self.cif,2)
        self.assertEqual(Path(record['output']).read_bytes(),original)
        packed.write_bytes(packed.read_bytes()[:-3])
        with self.assertRaises(ValueError):self.inspect()

    def test_complete_archive_and_repeated_retry_keep_cycle_two(self):
        before={p.name:sha(p) for p in self.cycle.iterdir()}
        for _ in range(3):
            candidate=self.inspect();candidate['cif_sha256']=sha(self.cif)
            record=archive.stage(candidate,self.root,'job',self.snapshot,self.cif,2)
            self.assertEqual(record['cycle'],1);self.assertEqual(record['first_tonto_cycle'],2)
            self.assertEqual(record['trace_PS'],2);self.assertEqual(next_cycle(self.root,'job','CP2K'),2)
        self.assertEqual(before,{p.name:sha(p) for p in self.cycle.iterdir()})
        self.assertEqual(len(list((self.root/'.lamagoet_qc_reuse').iterdir())),3)

    def test_path_relocation_only(self):
        another=self.root/'new input';another.mkdir()
        sub=another/'cell.inc';sub.write_text(SUBSYS);basis=another/'basis';basis.write_bytes(self.basis.read_bytes())
        inp=another/'fresh.inp';deck(inp,sub,basis)
        new=another/'input.json';contract.capture(new,inp,'/bin/true')
        self.assertEqual(self.inspect()['energy'],archive.inspect_archive(self.cycle,'job',new)['energy'])
        inp.write_text(inp.read_text().replace('EPS_SCF 1.0E-8','EPS_SCF 1.0E-9'))
        with self.assertRaisesRegex(ValueError,'changed since capture'):archive.inspect_archive(self.cycle,'job',new)

    def test_missing_producer_record_and_changed_basis_rejected(self):
        self.basis.write_text('changed basis\n')
        with self.assertRaisesRegex(ValueError,'dependencies changed'):self.inspect()
        (self.cycle/'1.job.cp2k-archive.json').unlink()
        accepted,rejected=archive.discover(self.root,'job',self.snapshot)
        self.assertFalse(accepted);self.assertIn('artifact',rejected[0]['reason'])

    def test_unbound_dependency_and_uks_rejected(self):
        inp=self.cycle/'1.job.cp2k.inp';original=inp.read_text()
        for change in ['    WFN_RESTART_FILE_NAME secret.kp\n','    UKS T\n','    @SET FOO 1\n']:
            with self.subTest(change=change):
                inp.write_text(original.replace('    CHARGE 0\n',change+'    CHARGE 0\n'))
                with self.assertRaises(ValueError):contract.contract(inp,'/bin/true')

    def test_failed_and_unconverged_outputs(self):
        output=self.cycle/'1.job.cp2k.out';original=output.read_text();settings=contract.current_input(self.snapshot)
        for text in [original.replace('SCF run converged','SCF run NOT converged'),original+'ABORT\n',original.replace('PROGRAM ENDED AT','killed')]:
            with self.subTest(text=text[-100:]):
                output.write_text(text)
                with self.assertRaises(ValueError):archive.validate_outputs(output,self.cycle/'job.mokp',settings)

    def test_matrix_corruption_is_rejected_not_clipped(self):
        path=self.cycle/'native-P_SPIN_1_R_1.csr';original=path.read_text();settings=contract.current_input(self.snapshot)
        for text in [original+original,f'{3:8d}{1:8d}{1:23.14E}\n',f'{1:8d}{1:8d}{3:23.14E}\n',f'{1:8d}{1:8d}{"NaN":>23}\n']:
            with self.subTest(text=text):
                path.write_text(text)
                with self.assertRaises(ValueError):archive.validate_outputs(self.cycle/'1.job.cp2k.out',self.cycle/'job.mokp',settings)

    def test_geometry_spin_and_orbital_corruption(self):
        path=self.cycle/'job.mokp';settings=contract.current_input(self.snapshot)
        for text in [MOKP.replace('0 0 1 2 2','0 0 2 2 2'),MOKP.replace('nkp = 2 1','nkp = 2 2'),MOKP.replace('1 1 1.0','1 1 NaN'),MOKP.replace('# END_KPOINT_SPIN','truncated')]:
            with self.subTest(text=text[:80]):
                path.write_text(text)
                with self.assertRaises(ValueError):archive.validate_outputs(self.cycle/'1.job.cp2k.out',path,settings)

    def test_changed_files_or_cif_while_popup_open(self):
        candidate=self.inspect();candidate['cif_sha256']=sha(self.cif)
        self.cif.write_text('changed CIF\n')
        with self.assertRaisesRegex(ValueError,'CIF changed'):archive.stage(candidate,self.root,'job',self.snapshot,self.cif,2)
        candidate['cif_sha256']=sha(self.cif)
        (self.root/'2.tonto_cycle.job').mkdir()
        with self.assertRaisesRegex(ValueError,'New result'):archive.stage(candidate,self.root,'job',self.snapshot,self.cif,2)

    def test_no_display_never_consents(self):
        with patch.dict(os.environ,{},clear=True):self.assertFalse(archive.question(self.inspect(),2))

    def test_main_no_keeps_all_archived_bytes(self):
        before={p.name:sha(p) for p in self.cycle.iterdir()}
        with patch.object(archive,'question',return_value=False),patch('sys.argv',['archive','--job','job','--root',str(self.root),'--input',str(self.snapshot),'--cif',str(self.cif)]):
            self.assertEqual(archive.main(),1)
        self.assertEqual(before,{p.name:sha(p) for p in self.cycle.iterdir()})

    def shell_handoff(self,answer):
        # Real adapter/receipt with a mocked Yes/No only; no Qt or chemistry.
        wrapper=self.root/'archive_python'
        wrapper.write_text('#!/bin/bash\nif [ "${1:-}" = -m ] && [ "${2:-}" = lamagoet_qt.qc_cp2k_archive ]; then\nshift 2\nexec '+shlex.quote(sys.executable)+
            ' -c '+shlex.quote('import sys; from lamagoet_qt import qc_cp2k_archive as a; a.question=lambda *x: '+str(answer)+'; sys.exit(a.main())')+' "$@"\nfi\nexec '+shlex.quote(sys.executable)+' "$@"\n')
        wrapper.chmod(0o700)
        base=f'export PYTHONPATH={shlex.quote(str(ROOT))}\nLAMAGOET_DIR={shlex.quote(str(ROOT))}\n'
        base+=f'source {shlex.quote(str(ROOT/"lamagoet_qc_archive.sh"))}\n_lamagoet_qc_python(){{ printf "%s\\n" {shlex.quote(str(wrapper))}; }}\n'
        base+='JOBNAME=job\nI=0\nJ=0\nCP2K_DENSITY_INTERFACE=native\n'
        base+='status=0\n_lamagoet_try_completed_cp2k '+shlex.quote(str(self.snapshot))+' '+shlex.quote(str(self.cif))+' || status=$?\n'
        base+='printf "RESULT %s %s %s %s\\n" "$status" "$I" "$J" "${CP2K_DENSITY_SOURCE_CYCLE:-none}"\n'
        return base

    def test_runner_yes_no_and_following_scf_counter(self):
        for answer in (False,True):
            with self.subTest(answer=answer):
                source=self.shell_handoff(answer)
                if answer:
                    source+='test -s "$CP2K_MOKP_FILE"\ntest -s "$CP2K_LAST_OUTPUT"\n'
                    source+='J=$((J+1)); printf "FIRST_FIT %s source %s\\n" "$J" "$CP2K_DENSITY_SOURCE_CYCLE"\n'
                    source+='I=$((I+1)); printf "NEXT_SCF %s\\n" "$I"\n'
                p=subprocess.run(['bash','-eu','-c',source],cwd=self.root,text=True,capture_output=True)
                self.assertEqual(p.returncode,0,p.stderr)
                self.assertIn('RESULT 0 1 1 1' if answer else 'RESULT 2 0 0 none',p.stdout)
                if answer:self.assertIn('FIRST_FIT 2 source 1\nNEXT_SCF 2',p.stdout)

    def test_native_cycle_after_reuse_copies_the_saved_guess(self):
        source=self.shell_handoff(True)
        source+=definitions('CP2K_VALIDATE_LAMAGOET_MODE','_cp2k_write_input','_cp2k_require_native_matrices','TONTO_TO_CP2K')
        source+='''
_cp2k_require_command(){ :; }
_cp2k_resolve_executable(){ printf '/bin/true\\n'; }
_cp2k_abspath(){ realpath "$1"; }
_cp2k_geometry_cif(){ printf '%s/current.cif\\n' "$PWD"; }
_cp2k_functional(){ printf 'PBE\\n'; }
_cp2k_log(){ :; }
python3(){
    while [ "$#" -gt 0 ]; do
        if [ "$1" = --output ]; then printf 'subsystem fixture\\n' > "$2"; break; fi
        shift
    done
}
_cp2k_run(){
    grep -q 'SCF_GUESS RESTART' "$2" || return 91
    grep -qx '    WFN_RESTART_FILE_NAME job-RESTART.kp' "$2" || return 93
    cmp job-RESTART.kp "$CP2K_RESTART_TEST_ORIGINAL" || return 92
    printf 'ENERGY| Total FORCE_EVAL -1.1\\nPROGRAM ENDED AT\\n' > "$3"
    printf 'MO_KP fixture\\n' > job.mokp
    for kind in P S KS; do printf 'CSR fixture\\n' > "native-${kind}_SPIN_1_R_1.csr"; done
}
METHOD=PBE
CP2K_BASIS_SET_FILE="$PWD/basis"
CP2K_BASIS_SET=fixture
CP2K_CIF_TO_SUBSYS="$PWD/converter.py"
LAMAGOET_SCRIPT_DIR="$PWD"
CP2K_RESTART_TEST_ORIGINAL="$CP2K_LAST_CYCLE_DIR/job-RESTART.kp"
printf 'converter fixture\\n' > converter.py
TONTO_TO_CP2K
printf 'SECOND %s source %s\\n' "$I" "$CP2K_DENSITY_SOURCE_CYCLE"
'''
        # A producer-bound optional restart is distinct from required native
        # density artifacts. Synthetic bytes here test shell copying only.
        kp=self.cycle/'job-RESTART.kp';kp.write_text('synthetic restart fixture\n')
        receipt=self.cycle/'1.job.cp2k-archive.json';r=json.loads(receipt.read_text());r['files'][kp.name]=sha(kp);receipt.write_text(json.dumps(r))
        p=subprocess.run(['bash','-eu','-c',source],cwd=self.root,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr);self.assertIn('SECOND 2 source 2',p.stdout)
        self.assertEqual((self.root/'2.CP2K.cycle.job/job-RESTART.kp').read_bytes(),kp.read_bytes())

    def test_existing_numbered_folder_not_overwritten(self):
        source=definitions('CP2K_VALIDATE_LAMAGOET_MODE','_cp2k_write_input','TONTO_TO_CP2K')
        source+='''
_cp2k_require_command(){ :; }
_cp2k_resolve_executable(){ printf '/bin/true\\n'; }
_cp2k_abspath(){ realpath "$1"; }
_cp2k_geometry_cif(){ printf '%s/current.cif\\n' "$PWD"; }
_cp2k_functional(){ printf 'PBE\\n'; }
_cp2k_log(){ :; }
python3(){ while [ "$#" -gt 0 ]; do if [ "$1" = --output ]; then printf 'fixture\\n' > "$2"; break; fi; shift; done; }
I=0
J=0
JOBNAME=job
METHOD=PBE
CP2K_BASIS_SET_FILE="$PWD/basis"
CP2K_BASIS_SET=fixture
CP2K_CIF_TO_SUBSYS="$PWD/current.cif"
LAMAGOET_SCRIPT_DIR="$PWD"
status=0
TONTO_TO_CP2K || status=$?
printf 'STATUS %s COUNTERS %s %s\\n' "$status" "$I" "$J"
'''
        before={p.name:sha(p) for p in self.cycle.iterdir()}
        p=subprocess.run(['bash','-eu','-c',source],cwd=self.root,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr);self.assertIn('STATUS 1 COUNTERS 0 0',p.stdout)
        self.assertEqual(before,{p.name:sha(p) for p in self.cycle.iterdir()})

    def test_energy_log_uses_true_source_cycle_when_results_have_gaps(self):
        script=definitions('CP2K_CHECK_ENERGY')+'''
_cp2k_log(){ printf '%s\\n' "$*"; }
I=4
CP2K_DENSITY_SOURCE_CYCLE=1
CP2K_LAST_ENERGY=-1.0
CP2K_CHECK_ENERGY
I=5
CP2K_DENSITY_SOURCE_CYCLE=5
CP2K_LAST_ENERGY=-1.1
CP2K_CHECK_ENERGY
'''
        p=subprocess.run(['bash','-eu','-c',script],cwd=self.root,text=True,capture_output=True)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertIn('CP2K cycle number 1,',p.stdout);self.assertIn('Delta E (cycle  5 - 1)',p.stdout)


if __name__=='__main__':unittest.main()
