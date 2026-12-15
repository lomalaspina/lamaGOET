from pathlib import Path
import tempfile,unittest
from lamagoet_qt.qc_crystal_input_match import input_match

class ZeroTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.old=Path(self.tmp.name)/'old';self.new=Path(self.tmp.name)/'new'
        self.text='job\nCRYSTAL\n0 0 0\n87\n6 13\n1\n  1   -0.000000000000   0.500000000000   1.000000000000\nBASISSET\nPOB-TZVP-REV2\nDFT\nPBE0\nEND\nEND\n'
        self.old.write_text(self.text);self.new.write_text(self.text)
    def test_exact(self):self.assertEqual(input_match(self.old,self.new),'byte_exact')
    def test_exact_signed_zero_only(self):
        self.new.write_text(self.text.replace('-0.000000000000',' 0.000000000000'))
        self.assertEqual(input_match(self.old,self.new),'coordinate_signed_zero_only')
    def test_crystal_title_is_not_scientific_input(self):
        self.new.write_text(self.text.replace('job','job2'))
        self.assertEqual(input_match(self.old,self.new),'title_only')
        self.new.write_text(self.text.replace('job','job2').replace('-0.000000000000',' 0.000000000000'))
        self.assertEqual(input_match(self.old,self.new),'title_and_coordinate_signed_zero')
        for altered in ('PBE','SPIN\nPBE0','PBE0\nTOLDEE\n10'):
            self.new.write_text(self.text.replace('job','job2').replace('PBE0',altered))
            with self.assertRaises(ValueError): input_match(self.old,self.new)

    def test_tiny_nonzero_never_underflows_to_equivalence(self):
        self.old.write_text(self.text.replace('-0.000000000000','-1e-400'))
        self.new.write_text(self.text.replace('-0.000000000000',' 0e-400'))
        with self.assertRaises(ValueError):input_match(self.old,self.new)
    def test_other_bytes_including_newlines_not_normalized(self):
        zero=self.text.replace('-0.000000000000',' 0.000000000000')
        for text in [zero.replace('PBE0','PBE'),zero.replace('6 13','6 14'),
                     zero.replace('.500000000000','.500000000001'),zero.replace('\n','\r\n'),zero+'\n']:
            self.new.write_bytes(text.encode())
            with self.assertRaises(ValueError):input_match(self.old,self.new)

if __name__=='__main__':unittest.main()
