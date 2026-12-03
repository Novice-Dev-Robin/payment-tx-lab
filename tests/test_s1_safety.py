import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('power',Path(__file__).resolve().parents[1]/'scripts/cloudstack-power.py')
power=importlib.util.module_from_spec(spec);spec.loader.exec_module(power)


class S1SafetyTest(unittest.TestCase):
    def setUp(self):
        self.inventory={'app-01':{'id':'a','ip':'app-address'},'app-02':{'id':'b'}}
        self.state={'resources':[{'mode':'managed','type':'cloudstack_instance','name':'lab',
            'instances':[{'index_key':'app-01','attributes':{'id':'a','ip_address':'app-address'}}]}]}

    def test_only_current_terraform_target_is_accepted(self):
        self.assertEqual(power.validate_target(self.inventory,self.state)['id'],'a')
        self.inventory['app-01']['id']='retired'
        with self.assertRaises(ValueError):power.validate_target(self.inventory,self.state)

    def test_other_role_is_refused(self):
        with self.assertRaises(ValueError):power.validate_target(self.inventory,self.state,'db-01')

    def test_identical_app_ids_are_refused(self):
        self.inventory['app-02']['id']='a'
        with self.assertRaises(ValueError):power.validate_target(self.inventory,self.state)

    def test_api_mutation_allowlist_rejects_destroy_and_other_vm(self):
        client=power.CloudPower.__new__(power.CloudPower);client.target={'id':'a'}
        with self.assertRaises(ValueError):client.api('destroyVirtualMachine',id='a')
        with self.assertRaises(ValueError):client.api('stopVirtualMachine',id='b')


if __name__=='__main__':unittest.main()
