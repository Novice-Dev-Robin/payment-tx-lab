import importlib.util,json,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('s2',Path(__file__).with_name('s2-load.py'))
s2=importlib.util.module_from_spec(spec);spec.loader.exec_module(s2)

class EvidenceTests(unittest.TestCase):
    def test_console_escaping_and_unrelated_log(self):
        row={'probe_id':'s2_trial_measured_1','method':'GET','success':True}
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'log';p.write_text('time="now" level=info msg='+json.dumps(json.dumps(row))+' source=console\n'+ 'time="now" level=info msg="ordinary message" source=console\n')
            self.assertEqual(s2.parse_console(p),[row])
    def test_duplicate_evidence_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'log';p.write_text('{"probe_id":"duplicate"}\n'*2)
            with self.assertRaises(ValueError):s2.parse_console(p)
    def test_quantiles_keep_tail_and_interpolate(self):
        self.assertEqual(s2.quantile([1,2,3,100],1),100)
        self.assertAlmostEqual(s2.quantile([1,2,3,100],.95),85.45)
        self.assertIsNone(s2.quantile([],.95))

if __name__=='__main__':unittest.main()
