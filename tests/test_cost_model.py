import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('cost', ROOT/'scripts/estimate-cost.py')
cost = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cost)


class CostModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prices = json.loads((ROOT/'evidence/cost/aws-prices.json').read_text())

    def test_monthly_quote_matches_independent_hand_calculation(self):
        result = cost.estimate(self.prices)
        self.assertEqual(result['unrounded_subtotal_usd'], '137.9660000000')
        self.assertEqual(result['subtotal_usd'], '137.97')
        self.assertEqual(result['per_assumed_monthly_user_usd'],
                         {'1':'137.97', '10':'13.80', '100':'1.38'})
        self.assertIsNone(result['solid_actual_bill_usd'])

    def test_stopped_vm_does_not_cancel_retained_disk_or_ipv4(self):
        retained = cost.estimate(self.prices, compute_hours='48')
        released = cost.estimate(self.prices, compute_hours='48',
                                 storage_hours='48', ipv4_hours='48')
        self.assertEqual(retained['subtotal_usd'], '19.30')
        self.assertEqual(released['subtotal_usd'], '9.07')

    def test_account_free_transfer_budget_is_not_per_vm(self):
        self.assertEqual(cost.estimate(self.prices, egress_gb='500')['subtotal_usd'], '188.37')
        self.assertEqual(cost.estimate(self.prices, free_egress_gb='0')['subtotal_usd'], '144.27')

    def test_app_scale_and_billable_cpu_credit_sensitivity(self):
        self.assertEqual(cost.estimate(self.prices, app_size='medium')['subtotal_usd'], '175.93')
        self.assertEqual(cost.estimate(self.prices, surplus_vcpu_hours='100')['subtotal_usd'], '142.97')

    def test_invalid_quantities_and_unsupported_tiers_are_rejected(self):
        for changes in [{'egress_gb':'-1'}, {'compute_hours':'NaN'},
                        {'ipv4_hours':'Infinity'}, {'egress_gb':'10241'},
                        {'free_egress_gb':'101'}, {'month_hours':'0'},
                        {'storage_hours':'731'}, {'app_size':'large'}]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                cost.estimate(self.prices, **changes)


if __name__ == '__main__':
    unittest.main()
