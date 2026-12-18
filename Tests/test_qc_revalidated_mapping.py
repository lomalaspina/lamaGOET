"""Retrospective certificate handoff controls; synthetic data, no CRYSTAL."""
import copy,hashlib,json,unittest
from pathlib import Path
import test_qc_reuse as fixture
from lamagoet_qt import qc_archive_restart as qc

class RevalidatedMappingTest(unittest.TestCase):
    def setUp(self):
        fixture.ReuseTest.setUp(self)
        self.input.write_bytes((self.archive/'1.old.d12').read_bytes())
        self.old={'status':'ordering_not_certified_fresh_scf_required','error':'old ambiguity','restart_certified':False}
        self.orderfile.write_text(json.dumps(self.old))
        self.certificate=self.archive/'1.old.atom-order-revalidated.json'
        self.record=dict(version=1,status='independently_revalidated_archive_mapping',no_SCF=True,restart_certified=False,
            ordered_input_sha256=qc.sha(self.input),output_order=self.order['output_order'],
            archive_artifact_sha256={p.name:qc.sha(p) for p in self.archive.iterdir()},
            binary_formatted_output_binding=dict(formatted_wavefunction_sha256=qc.sha(self.archive/'1.old.f98'),
                energy_Ha=-1.,maximum_ordered_periodic_geometry_error_A=0.),
            GRED_geometry=dict(ordered_cartesian_error_A=0.,lattice_error_A=0.,atoms=1,basis=1,spin=1,finite_density=True))
        self.write()
    def write(self):
        payload={k:v for k,v in self.record.items() if k!='payload_sha256'}
        self.record['payload_sha256']=hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        self.certificate.write_text(json.dumps(self.record))
    def inspect(self):return qc.inspect_archive(self.archive,'old',self.input,self.cif)
    def test_compressed_scf_receipt_and_damage(self):
        import gzip
        path=self.archive/'1.old.out'
        original=path.read_bytes()
        hashes=self.inspect()['hashes']
        packed=path.with_suffix('.out.gz')
        packed.write_bytes(gzip.compress(original))
        self.assertEqual(self.inspect()['hashes'],hashes)
        path.write_bytes(original+b'conflict')
        with self.assertRaisesRegex(ValueError,'disagree'):self.inspect()
        path.unlink()
        self.assertEqual(self.inspect()['hashes'],hashes)
        record=qc.stage(self.inspect(),self.source,'old',self.input,self.cif,2)
        self.assertEqual((self.source/'old.out').read_bytes(),original)
        packed.write_bytes(packed.read_bytes()[:-3])
        with self.assertRaises(ValueError):self.inspect()

    def test_accept_and_preserve_failed_producer(self):
        c=self.inspect();self.assertIn('atom-order-revalidated.json',c['files'])
        record=qc.stage(c,self.source,'old',self.input,self.cif,2)
        self.assertEqual(json.loads(self.orderfile.read_text()),self.old)
        staged=Path(record['evidence_directory'])
        self.assertTrue((staged/'2.old.atom-order-revalidated.json').exists())
        order=json.loads((staged/'2.old.atom-order.json').read_text())
        self.assertEqual(order['status'],'reused_independently_revalidated_archive_mapping')
        self.assertFalse(order['restart_certified'])
        self.assertEqual(record['first_tonto_cycle'],2)
        self.assertEqual(record['next_new_scf_cycle'],2)
        self.assertFalse((self.source/'2.Crystal14.cycle.old').exists())
    def test_missing_certificate(self):
        self.certificate.unlink()
        with self.assertRaisesRegex(ValueError,'explicit legacy'):self.inspect()
    def test_payload_edit(self):
        self.certificate.write_text(self.certificate.read_text().replace('-1.0','-2.0'))
        with self.assertRaisesRegex(ValueError,'certificate changed'):self.inspect()
    def test_each_bound_artifact_change(self):
        for name in self.record['archive_artifact_sha256']:
            if name.endswith('.d12') or name.endswith('.atom-order.json'):continue
            path=self.archive/name;original=path.read_bytes()
            path.write_bytes(original+b'\n')
            with self.assertRaisesRegex(ValueError,'artifacts changed'):self.inspect()
            path.write_bytes(original)
    def test_extra_density_not_implicitly_trusted(self):
        (self.archive/'1.old.KRED').write_text('new unbound channel')
        with self.assertRaisesRegex(ValueError,'artifacts changed'):self.inspect()
    def test_no_guess_certification(self):
        self.record['restart_certified']=True;self.write()
        with self.assertRaisesRegex(ValueError,'Unsupported'):self.inspect()
    def test_proof_metrics_required(self):
        valid=copy.deepcopy(self.record)
        for key,value in [('ordered_cartesian_error_A',3e-9),('lattice_error_A',float('nan')),('finite_density',False)]:
            self.record=copy.deepcopy(valid);self.record['GRED_geometry'][key]=value;self.write()
            with self.assertRaisesRegex(ValueError,'passing'):self.inspect()
    def test_ambiguous_renaming_not_allowed(self):
        self.record['output_order'][0]['label']='H9';self.write()
        with self.assertRaisesRegex(ValueError,'labels'):self.inspect()
    def test_input_changes_still_rejected(self):
        self.input.write_text(self.input.read_text().replace('POB','OTHER'))
        with self.assertRaisesRegex(ValueError,'byte-identical'):self.inspect()
    def test_present_but_stale_producer_cannot_be_bypassed(self):
        self.orderfile.write_text(json.dumps(dict(self.old,ordered_input_sha256='0'*64)))
        with self.assertRaisesRegex(ValueError,'input hash'):self.inspect()

if __name__=='__main__':unittest.main()
