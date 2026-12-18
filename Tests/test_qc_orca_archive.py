"""Portable read-only ORCA archive tests, no proprietary fixtures or engine."""
from pathlib import Path
import tempfile
import unittest
from lamagoet_qt import qc_orca_archive as adapter

DECK='! HF STO-3G\n\n* xyz 0 1\nH1 0 0 0\nH2A 0 0 1\n*\n'
MOLDEN='''[Molden Format]
[Atoms] Angs
H 1 1 0 0 0
H 2 1 0 0 1
[GTO]
1 0
s 1 1.0
1.0 1.0
2 0
s 1 1.0
1.0 1.0
[MO]
Sym= A
Ene= -1.0
Spin= Alpha
Occup= 2.0
1 1.0
2 0.0
Sym= B
Ene= 0.1
Spin= Alpha
Occup= 0.0
1 0.0
2 1.0
'''
def output(deck=DECK):
    return '\n'.join(f'| {i+1}> {row}' for i,row in enumerate(deck.splitlines()))+'''
Number of basis functions ... 2
Total Charge Charge .... 0
Multiplicity Mult .... 1
Number of Electrons NEL .... 2
SCF CONVERGED AFTER 4 CYCLES
ORBITAL ENERGIES
NO OCC E(Eh) E(eV)
0 2.0000 -1.000000 -27.2114
1 0.0000 0.100000 2.72114
MOLECULAR ORBITALS
FINAL SINGLE POINT ENERGY -1.1
****ORCA TERMINATED NORMALLY****
'''


class OrcaArchive(unittest.TestCase):
    program='Orca'
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.archive=self.root/'1.Orca.cycle.test';self.archive.mkdir()
        self.input=self.root/'test.inp';self.input.write_text(DECK)
        self.deck=self.archive/'1.test.inp';self.deck.write_text(DECK)
        self.out=self.archive/'1.test.out';self.out.write_text(output())
        self.wave=self.archive/'1.test.molden.input';self.wave.write_text(MOLDEN)

    def inspect(self):return adapter.inspect_archive(self.archive,'test',self.input)

    def test_compressed_scf_receipt_and_damage(self):
        import gzip
        path=self.out
        original=path.read_bytes()
        hashes=self.inspect()['hashes']
        packed=path.with_suffix('.out.gz')
        packed.write_bytes(gzip.compress(original))
        self.assertEqual(self.inspect()['hashes'],hashes)
        path.write_bytes(original+b'conflict')
        with self.assertRaisesRegex(ValueError,'disagree'):self.inspect()
        path.unlink()
        self.assertEqual(self.inspect()['hashes'],hashes)
        packed.write_bytes(packed.read_bytes()[:-3])
        with self.assertRaises(ValueError):self.inspect()

    def test_matching_archive_unchanged(self):
        before={p:adapter.sha(p) for p in self.archive.iterdir()}
        result=self.inspect();self.assertEqual(result['electrons'],2)
        self.assertEqual(before,{p:adapter.sha(p) for p in before})

    def test_vendor_end_of_input_marker_not_part_of_deck(self):
        self.out.write_text(output().replace('Number of basis functions','| 8> ****END OF INPUT****\nNumber of basis functions'))
        self.assertEqual(self.inspect()['basis_functions'],2)

    def test_input_and_echo_must_match(self):
        self.input.write_text(DECK+'\n')
        with self.assertRaisesRegex(ValueError,'byte-identical'):self.inspect()
        self.input.write_text(DECK);self.out.write_text(output().replace('HF STO-3G','HF 6-31G'))
        with self.assertRaisesRegex(ValueError,'echoed'):self.inspect()

    def test_normal_termination_without_convergence_rejected(self):
        self.out.write_text(output().replace('SCF CONVERGED AFTER 4 CYCLES','SCF NOT CONVERGED'))
        with self.assertRaises(ValueError):self.inspect()

    def test_stale_geometry_or_energies_rejected(self):
        for text in (MOLDEN.replace('H 2 1 0 0 1','H 2 1 0 0 1.1'),MOLDEN.replace('Ene= 0.1','Ene= 0.2')):
            self.wave.write_text(text)
            with self.assertRaises(ValueError):self.inspect()

    def test_wrong_dimensions_and_missing_orbitals(self):
        for text in (MOLDEN.replace('2 1.0\n',''),MOLDEN.replace('Spin= Alpha','Spin= Beta'),MOLDEN.replace('1.0 1.0','-1.0 1.0')):
            self.wave.write_text(text)
            with self.assertRaises(ValueError):self.inspect()

    def test_external_inputs_and_optimisations_rejected(self):
        for keyword in ('Opt','%moinp "old.gbw"','MP2','Freq'):
            with self.subTest(keyword=keyword):
                text=DECK.replace('HF STO-3G','HF STO-3G '+keyword)
                self.deck.write_text(text);self.input.write_text(text)
                with self.assertRaisesRegex(ValueError,'unsupported'):self.inspect()

    def test_au_and_angs_consistency(self):
        self.wave.write_text(MOLDEN.replace('[Atoms] Angs','[Atoms] AU').replace('H 2 1 0 0 1','H 2 1 0 0 '+str(1/adapter.BOHR_ANGSTROM)))
        self.assertLess(self.inspect()['geometry_max_A'],1e-14)

    def test_symlink_refused(self):
        original=self.root/'wave';self.wave.rename(original);self.wave.symlink_to(original)
        with self.assertRaisesRegex(ValueError,'nonregular'):self.inspect()

    def test_both_runner_first_fit_and_following_cycle(self):
        from test_qc_gaussian_archive import GaussianArchive
        GaussianArchive.test_both_runner_first_fit_and_following_cycle(self)

    def test_unrestricted_both_orbital_channels_and_spin(self):
        deck=DECK.replace('HF STO','UHF STO').replace('xyz 0 1','xyz 0 3')
        self.input.write_text(deck);self.deck.write_text(deck)
        header,mo=MOLDEN.split('[MO]\n')
        alpha=mo.replace('Occup= 2.0','Occup= 1.0').replace('Occup= 0.0','Occup= 1.0')
        beta=mo.replace('Spin= Alpha','Spin= Beta').replace('Occup= 2.0','Occup= 0.0')
        self.wave.write_text(header+'[MO]\n'+alpha+beta)
        report=output(deck).replace('Multiplicity Mult .... 1','Multiplicity Mult .... 3')
        report=report.replace('0 2.0000 -1.000000 -27.2114\n1 0.0000 0.100000 2.72114',
             'SPIN UP ORBITALS\n0 1.0000 -1.000000 -27.2114\n1 1.0000 0.100000 2.72114\n'
             'SPIN DOWN ORBITALS\n0 0.0000 -1.000000 -27.2114\n1 0.0000 0.100000 2.72114')
        self.out.write_text(report);self.assertEqual(self.inspect()['electrons'],2)
        self.wave.write_text(header+'[MO]\n'+alpha)
        with self.assertRaisesRegex(ValueError,'orbital counts'):self.inspect()


if __name__=='__main__':unittest.main()
