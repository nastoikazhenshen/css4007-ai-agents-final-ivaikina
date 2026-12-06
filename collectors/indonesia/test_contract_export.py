import json
import tempfile
import unittest
from pathlib import Path

from contract_export import export_collector_runs, make_run, validate, make_raw
from indonesia import relevant


class SchemaIntegrationTests(unittest.TestCase):
    def test_historical_snapshot_satisfies_collector_schema(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            evidence = Path(__file__).parent / 'evidence'
            for name in ('last_run.json', 'active_tenders.json', 'pending_verification.json', 'tender_history.json'):
                (out/name).write_bytes((evidence/name).read_bytes())
            generated = export_collector_runs(out)
            self.assertEqual(len(generated), 6)
            result = {p.stem: json.loads(p.read_text()) for p in generated}
            self.assertEqual(result['pln_batam']['metrics']['records_emitted'], 4)
            self.assertFalse(result['pln_batam']['coverage']['verified_complete'])
            self.assertEqual(result['world_bank']['run_status'], 'partial')
            self.assertFalse(result['world_bank']['coverage']['verified_complete'])
            self.assertEqual(result['pln_vms']['run_status'], 'empty_unverified')
            self.assertEqual(result['pln_eproc']['run_status'], 'unavailable')
            self.assertFalse(any(r['run_status']=='success' and r['coverage']['verified_complete'] for r in result.values()))

    def test_spse_permission_required_blocks_automation(self):
        src = {'source_id':'spse_esdm','status':'permission_required','notes':'SPSE crawling requires operator agreement'}
        run = make_run(src,[], '2026-11-13T10:00:00Z','2026-11-13T10:01:00Z')
        self.assertEqual(run['run_status'],'blocked')
        self.assertEqual(run['metrics']['records_emitted'],0)
        self.assertTrue(validate(run))

    def test_malformed_metrics_are_rejected(self):
        src = {'source_id':'pln_vms','status':'probe_only'}
        run = make_run(src, [], '2026-11-13T10:00:00Z','2026-11-13T10:01:00Z')
        run['metrics']['records_emitted']=2
        with self.assertRaises(ValueError):validate(run)

    def test_scope_any_voltage_ac_dc(self):
        self.assertTrue(relevant('Pembangunan jaringan distribusi 20 kV'))
        self.assertTrue(relevant('Pembangunan jaringan tegangan rendah'))
        self.assertTrue(relevant('Rekonstruksi SUTET 500 kV HVDC'))
        self.assertTrue(relevant('Penggantian saluran kabel SKTM 20 kV'))
        self.assertFalse(relevant('Studi kelayakan jaringan transmisi'))
        self.assertFalse(relevant('Pemasangan wiring instalasi gedung'))

if __name__ == '__main__':unittest.main()
