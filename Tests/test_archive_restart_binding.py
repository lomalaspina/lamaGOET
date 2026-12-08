"""Completed-density adoption is not an unchecked SCF-provenance shortcut."""
import copy,json,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from lamagoet_tools import crystal_restart as cr

class ArchiveBinding(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  old=Path.cwd();os.chdir(self.temp.name);self.addCleanup(os.chdir,old)
  self.receipt=Path('.lamagoet_qc_reuse/2.tonto_cycle.job/qc-reuse.json')
  self.receipt.parent.mkdir(parents=True)
  for ext in ('d12','out','f9','f98'):Path('job.'+ext).write_text('synthetic '+ext)
  self.record=dict(status='reused_completed_SCF_no_new_SCF_or_properties',
   generated_input_sha256=cr.sha('job.d12'),restored_working_hashes={x:cr.sha('job.'+x) for x in ('out','f9','f98')})
  self.write_receipt()
 def write_receipt(self):self.receipt.write_text(json.dumps(self.record))
 def test_accepted_receipt_requests_independent_binary_binding(self):
  with patch.object(cr,'record_source') as record:
   cr.adopt('job','fixture|1',self.receipt)
   record.assert_called_once_with('job','fixture|1',import_receipt=self.receipt.resolve())
 def test_changed_working_artifact_cannot_be_adopted(self):
  for ext in ('d12','out','f9','f98'):
   p=Path('job.'+ext);original=p.read_bytes();p.write_bytes(original+b'changed')
   with self.subTest(ext=ext),patch.object(cr,'record_source') as record:
    with self.assertRaises(ValueError):cr.adopt('job','fixture|1',self.receipt)
    record.assert_not_called()
   p.write_bytes(original)
 def test_incomplete_or_unaccepted_restore_cannot_be_adopted(self):
  for status in ('pending','failed','declined'):
   self.record['status']=status;self.write_receipt()
   with patch.object(cr,'record_source') as record:
    with self.assertRaises(ValueError):cr.adopt('job','fixture|1',self.receipt)
    record.assert_not_called()
  self.record['status']='reused_completed_SCF_no_new_SCF_or_properties';self.write_receipt()
  for name in ('REUSE_TRANSACTION_PENDING','FAILED_REUSE_TRANSACTION'):
   p=self.receipt.parent/name;p.touch()
   with patch.object(cr,'record_source') as record:
    with self.assertRaises(ValueError):cr.adopt('job','fixture|1',self.receipt)
    record.assert_not_called()
   p.unlink()
 def test_receipt_must_be_owned(self):
  other=Path('qc-reuse.json');other.write_text(self.receipt.read_text())
  with patch.object(cr,'record_source') as record:
   with self.assertRaises(ValueError):cr.adopt('job','fixture|1',other)
   record.assert_not_called()
 def geometry_fixture(self,name='props',shift=0.):
  p=Path(name);p.mkdir();(p/'fort.98').write_text('bound formatted wavefunction')
  (p/'fort.34').write_text('3 1 1 E -10.5 DE-1e-10( 20)\n'
   '4 0 0\n0 4 0\n0 0 4\n1\n1 0 0\n0 1 0\n0 0 1\n0 0 0\n2\n'
   f'1 {4*shift+.4} .8 1.2\n1 1.2 1.6 2.0\n')
  table=dict(lattice=[[4.,0.,0.],[0.,4.,0.],[0.,0.,4.]],operations=[{}],
   atoms=[dict(z=1,xyz=[.1,.2,.3]),dict(z=1,xyz=[.3,.4,.5])])
  return p,dict(f98_sha256=cr.sha(p/'fort.98'),energy_Ha=-10.5,geometry=table)
 def test_properties_metadata_and_ordered_periodic_images(self):
  folder,expected=self.geometry_fixture(shift=1.)
  r=cr.bind_archive_geometry(folder,expected)
  self.assertLess(r['maximum_ordered_periodic_geometry_error_A'],1e-12)
  self.assertEqual(r['energy_Ha'],-10.5)
  self.assertIn(' E ',(folder/'fort.34').read_text().splitlines()[0])
  self.assertEqual((folder/'properties-geometry.gui').read_text().splitlines()[0],'3 1 1')
  with self.assertRaises(FileExistsError):cr.bind_archive_geometry(folder,expected)
 def test_binary_format_energy_and_order_mismatch_are_rejected(self):
  for i,kind in enumerate(('format','energy','element','position','order','cell','symmetry')):
   folder,expected=self.geometry_fixture(str(i))
   if kind=='format':expected['f98_sha256']='0'*64
   if kind=='energy':expected['energy_Ha']+=.001
   if kind=='element':expected['geometry']['atoms'][0]['z']=8
   if kind=='position':expected['geometry']['atoms'][0]['xyz'][0]+=.01
   if kind=='order':expected['geometry']['atoms'].reverse()
   if kind=='cell':expected['geometry']['lattice'][0][0]+=.01
   if kind=='symmetry':expected['geometry']['operations'].append({})
   with self.subTest(kind=kind),self.assertRaises(ValueError):cr.bind_archive_geometry(folder,expected)
 def test_missing_energy_metadata_is_rejected(self):
  folder,expected=self.geometry_fixture()
  text=(folder/'fort.34').read_text();(folder/'fort.34').write_text(text.replace(' E -10.5 DE-1e-10( 20)',''))
  with self.assertRaises(ValueError):cr.bind_archive_geometry(folder,expected)

if __name__=='__main__':unittest.main()
