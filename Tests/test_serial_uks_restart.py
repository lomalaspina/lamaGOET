"""Portable no-SCF guards for the opt-in validated serial UKS extension."""
from pathlib import Path
import hashlib,json,os,subprocess,tempfile,unittest
from unittest.mock import patch
from lamagoet_tools import crystal_restart as cr
from lamagoet_tools.crystal_restart_impl import restart_contract as rc,guessymp_checks as gc

DECK='''synthetic tetragonal parser test
CRYSTAL
0 0 0
87
6 12
2
1 .13 .17 .19
1 .31 .37 .41
KEEPSYMM
NOSHIFT
BASISSET
POB-TZVP-REV2
DFT
SPIN
PBE0
END
SPINLOCK
2 30
SHRINK
4 4
TOLINTEG
8 8 8 8 16
TOLDEE
9
END
'''

class SerialUKS(unittest.TestCase):
 def test_missing_runtime_environment_never_guesses_an_installation(self):
  with tempfile.TemporaryDirectory() as tmp:
   driver=Path(tmp)/'runcry23';driver.write_bytes(b'driver')
   with patch.dict(os.environ,{'CRY23_EXEDIR':'','VERSION':'v1.0.1'}):
    with self.assertRaisesRegex(ValueError,'CRY23_EXEDIR'):cr.runtime(str(driver)+'|1')

 def test_parser_and_physical_distance(self):
  old=rc.parse(DECK);new=rc.parse(DECK.replace('.13 .17 .19','.13 .17 .20'))
  self.assertEqual(old.n_spin,2);self.assertEqual(old.spin_lock,(2,30));self.assertEqual(old.lengths,[6,6,12])
  self.assertEqual(old.invariants(),new.invariants());self.assertAlmostEqual(rc.maximum_displacement(old,new),.12)

 def test_settings_change_is_not_a_geometry_change(self):
  old=rc.parse(DECK)
  for text in (DECK.replace('2 30','4 30'),DECK.replace('2 30','2 20'),DECK.replace('PBE0','PBE'),
               DECK.replace('TOLDEE\n9','TOLDEE\n8'),DECK.replace('6 12','6 13')):
   self.assertNotEqual(rc.parse(text).invariants(),old.invariants())

 def test_invalid_or_unsupported_spin_inputs_fail(self):
  for text in (DECK.replace('2 30','2 -1'),DECK.replace('2 30','2 0'),DECK.replace('2 30','2.5 30'),
               DECK.replace('2 30','2 30 9'),DECK.replace('SPIN\n',''),
               DECK.replace('SPIN\n','SPIN\nSPIN\n'),DECK.replace('PBE0\nEND','PBE0\nXLGRID\nEND'),
               DECK.replace('87\n','88\n'),DECK.replace('6 12\n','6 12 90\n')):
   with self.subTest(text=text),self.assertRaises(ValueError):rc.parse(text)

 def test_scope_and_processor_count_both_required(self):
  with self.assertRaises(ValueError):cr.validated_scope(DECK)
  signature=hashlib.sha256(json.dumps(rc.parse(DECK).invariants(),separators=(',',':')).encode()).hexdigest()
  with patch.object(cr,'SERIAL_UKS_INVARIANTS_SHA',signature):
   self.assertEqual(cr.validated_scope(DECK,{'nproc':1}),'tetragonal_serial_uks')
   with self.assertRaises(ValueError):cr.validated_scope(DECK,{'nproc':2})
   with self.assertRaises(ValueError):cr.validated_scope(DECK.replace('PBE0','PBE'),{'nproc':1})

 def test_total_and_spin_normalization_are_independent(self):
  with tempfile.TemporaryDirectory() as tmp:
   w=Path(tmp)/'9';d=Path(tmp)/'13';w.write_bytes(b'wave');d.write_bytes(b'density')
   r=dict(status='pass_source_pair',source_unchanged=True,clean_properties_completion=True,
          no_SCF=True,exit_code=0,source_sha256=cr.sha(w),reducible_sha256=cr.sha(d),
          validation_scope='tetragonal_serial_uks',dimensions=dict(atoms=27,shells=206,AOs=464),
          F000=[224.,0.],spin_F000=[4.,0.],n_spin=2)
   gc.verify_source_pair(r,w,d)
   for change in ({'n_spin':1},{'spin_F000':[0.,0.]},{'spin_F000':[4.,.1]},
                  {'F000':[4.,0.]},{'F000':[224.,.1]},{'validation_scope':'unknown'},
                  {'dimensions':dict(atoms=27,shells=206,AOs=465)}):
    with self.subTest(change=change),self.assertRaises(ValueError):gc.verify_source_pair(dict(r,**change),w,d)

 def test_co_scope_has_its_own_spin_normalization_and_serial_requirement(self):
  signature=hashlib.sha256(json.dumps(rc.parse(DECK).invariants(),separators=(',',':')).encode()).hexdigest()
  with patch.object(cr,'SERIAL_CO_UKS_INVARIANTS_SHA',signature):
   self.assertEqual(cr.validated_scope(DECK,{'nproc':1}),'tetragonal_co_serial_uks')
   with self.assertRaises(ValueError):cr.validated_scope(DECK,{'nproc':2})
   with self.assertRaises(ValueError):cr.validated_scope(DECK.replace('PBE0','PBE'),{'nproc':1})
  with tempfile.TemporaryDirectory() as tmp:
   w=Path(tmp)/'9';d=Path(tmp)/'13';w.write_bytes(b'wave');d.write_bytes(b'density')
   r=dict(status='pass_source_pair',source_unchanged=True,clean_properties_completion=True,
          no_SCF=True,exit_code=0,source_sha256=cr.sha(w),reducible_sha256=cr.sha(d),
          validation_scope='tetragonal_co_serial_uks',dimensions=dict(atoms=27,shells=206,AOs=464),
          F000=[223.,0.],spin_F000=[5.,0.],n_spin=2)
   gc.verify_source_pair(r,w,d)
   for change in ({'F000':[224.,0.]},{'spin_F000':[4.,0.]},{'n_spin':1},
                  {'validation_scope':'tetragonal_serial_uks'},{'source_unchanged':False}):
    with self.subTest(change=change),self.assertRaises(ValueError):gc.verify_source_pair(dict(r,**change),w,d)

 def test_serial_runtime_uses_serial_hash_and_no_vendor_patch(self):
  with tempfile.TemporaryDirectory() as tmp:
   base=Path(tmp);runner=base/'runcry23';runner.write_bytes(b'serial driver')
   exe=base/'v1.0.1';exe.mkdir();(exe/'crystal').write_bytes(b'serial engine');(exe/'properties').write_bytes(b'properties')
   evidence=base/'evidence';evidence.mkdir()
   with patch.dict(os.environ,{'CRY23_EXEDIR':str(base),'VERSION':'v1.0.1'}),\
        patch.object(cr,'SERIAL_DRIVER_SHA',cr.sha(runner)),\
        patch.object(cr,'SERIAL_ENGINE_SHA',cr.sha(exe/'crystal')),\
        patch.object(cr,'PROPERTIES_SHA',cr.sha(exe/'properties')):
    context,driver,props=cr.runtime(str(runner)+'|1')
    self.assertEqual(context['nproc'],1);self.assertEqual(driver,runner);self.assertEqual(props,exe/'properties')
    copy=cr.adapted_driver(str(runner)+'|1',evidence)
    self.assertEqual(copy.read_bytes(),runner.read_bytes());self.assertEqual(copy.parent,evidence)
    self.assertEqual(cr.adapted_driver(str(runner)+'|1',evidence),copy)
    (exe/'crystal').write_bytes(b'changed')
    with self.assertRaises(ValueError):cr.runtime(str(runner)+'|1')

 def test_source_pair_parser_requires_both_spin_channels(self):
  output=('UNRESTRICTED OPEN SHELL\nN. OF ATOMS PER CELL 27\nNUMBER OF SHELLS 206\nNUMBER OF AO 464\n'
          'ALPHA+BETA ELECTRONS\nREAL PART   IMAG. PART    Fhkl\n\n'
          '  0  0  0  0 0 0  0.2240E+03 0.0000E+00 0.2240E+03\n'
          ' **** second table *****\nALPHA-BETA ELECTRONS\nREAL PART   IMAG. PART    Fhkl\n\n'
          '  0  0  0  0 0 0  0.4000E+01 0.0000E+00 0.4000E+01\nTTTTTT XFAC\nENDPROP\n')
  with tempfile.TemporaryDirectory() as tmp:
   before=Path.cwd();os.chdir(tmp)
   try:
    Path('job.f9').write_bytes(b'wave');Path('properties').write_bytes(b'fake');Path('base').mkdir()
    def run(command,**kw):
     kw['stdout'].write(output.encode());(Path(kw['cwd'])/'fort.13').write_bytes(b'density')
     return subprocess.CompletedProcess(command,0)
    with patch.object(cr.subprocess,'run',side_effect=run):
     folder,record=cr.prepare_pair('job',Path('base'),Path('properties'),'tetragonal_serial_uks')
    self.assertEqual(record['F000'],[224.,0.]);self.assertEqual(record['spin_F000'],[4.,0.]);self.assertEqual(record['n_spin'],2)
    output=output.replace('0.4000E+01','0.0000E+00')
    with patch.object(cr.subprocess,'run',side_effect=run),self.assertRaises(ValueError):
     cr.prepare_pair('job',Path('base'),Path('properties'),'tetragonal_serial_uks')
   finally:os.chdir(before)

if __name__=='__main__':unittest.main(verbosity=2)
