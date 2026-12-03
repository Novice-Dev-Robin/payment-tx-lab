import argparse
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,ROOT/path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


prep=load('prep','scripts/prepare-rebuild.py')
plan=load('plan','scripts/plan-rebuild.py')
restore=load('restore','scripts/restore-empty-db.py')


class RebuildSafetyTest(unittest.TestCase):
    def test_state_inventory_mismatch_and_extra_managed_resources_are_refused(self):
        inventory={r:dict(id=r,ip=r) for r in prep.ROLES}
        state=dict(resources=[dict(mode='managed',type='cloudstack_instance',name='lab',instances=[
            dict(index_key=r,attributes=dict(id=r,ip_address=r)) for r in prep.ROLES])])
        self.assertEqual(set(prep.managed_targets(state,inventory)),prep.ROLES)
        wrong=copy.deepcopy(state);wrong['resources'][0]['instances'][0]['attributes']['id']='other'
        with self.assertRaises(ValueError):prep.managed_targets(wrong,inventory)
        wrong=copy.deepcopy(state);wrong['resources'].append(dict(mode='managed',type='cloudstack_network',name='shared'))
        with self.assertRaises(ValueError):prep.managed_targets(wrong,inventory)

    def test_unrelated_delete_and_replacement_actions_are_refused(self):
        value=dict(resource_changes=[dict(address='cloudstack_instance.lab["'+r+'"]',change=dict(actions=['delete'])) for r in prep.ROLES])
        plan.validate_actions(value,'delete')
        extra=copy.deepcopy(value);extra['resource_changes'].append(dict(address='cloudstack_network.shared',change=dict(actions=['delete'])))
        with self.assertRaises(ValueError):plan.validate_actions(extra,'delete')
        wrong=copy.deepcopy(value);wrong['resource_changes'][0]['change']['actions']=['delete','create']
        with self.assertRaises(ValueError):plan.validate_actions(wrong,'delete')

    def test_container_identity_or_production_port_mismatch_refuses(self):
        cid='a'*64
        info=dict(Id=cid,Image=restore.PG_IMAGE,State=dict(Running=True))
        restore.validate_target(info,cid,'payment-lab-db',5432)
        with self.assertRaises(ValueError):restore.validate_target(info,'b'*64,'payment-lab-db',5432)
        with self.assertRaises(ValueError):restore.validate_target(info,cid,'payment-lab-db',25432)
        with self.assertRaises(ValueError):restore.validate_target(info,cid,'other-database',5432)

    def test_corrupt_backup_refused_before_docker_access(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);archive=root/'database.dump';archive.write_bytes(b'corrupted')
            manifest=root/'manifest.json';manifest.write_text(json.dumps(dict(sha256='wrong')))
            args=argparse.Namespace(archive=archive,manifest=manifest)
            with patch.object(restore.recovery,'run') as command:
                with self.assertRaisesRegex(ValueError,'SHA-256'):restore.restore(args)
                command.assert_not_called()


if __name__=='__main__':unittest.main()
