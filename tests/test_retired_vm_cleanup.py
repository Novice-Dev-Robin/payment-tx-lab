"""Safety checks for irreversible cleanup; all HTTP and SSH calls are mocked."""
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.parse

SPEC = importlib.util.spec_from_file_location('retired_cleanup', Path(__file__).resolve().parents[1] / 'scripts/cleanup-retired-vm.py')
CLEANUP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CLEANUP)

class RetiredCleanupSafetyTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.home = self.root / 'home'
        for name in ('.tools/terraform', 'terraform', 'evidence/terraform', 'home/.config/payment-lab', 'home/.ssh'):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        credentials = self.home / '.config/payment-lab/cloudstack-credentials.json'
        credentials.write_text(json.dumps({'api_key': 'unit-test-key', 'secret_key': 'unit-test-secret'}))
        credentials.chmod(0o600)
        private = self.home / '.ssh/payment-lab_ed25519'
        private.write_text('unit-test-placeholder')
        private.chmod(0o600)
        (self.root / '.tools/terraform/instances.before-web-recovery.private.json').write_text(json.dumps({'app-01': {'id': 'original-test-id'}}))
        self.write_state('replacement-test-id')
        self.old_state = 'Destroyed'
        self.volume_type = 'ROOT'
        self.expunged = False
        self.calls = []

    def write_state(self, vm_id):
        (self.root / 'terraform/terraform.tfstate').write_text(json.dumps({'resources': [{
            'mode': 'managed', 'type': 'cloudstack_instance', 'instances': [{
                'index_key': 'app-01', 'attributes': {'id': vm_id, 'ip_address': '192.0.2.10'}
            }]
        }]}))

    def fake_open(self, request, timeout):
        params = {k: v[0] for k, v in urllib.parse.parse_qs(request.data.decode()).items()}
        command = params['command']
        self.calls.append((command, params.get('id')))
        if command == 'listVirtualMachines':
            payload = {'virtualmachine': [] if self.expunged else [{'id': 'original-test-id', 'name': 'payment-lab-app-01', 'state': self.old_state}]}
        elif command == 'listVolumes':
            payload = {'volume': [] if self.expunged else [{'id': 'test-root-volume', 'virtualmachineid': 'original-test-id', 'type': self.volume_type, 'size': 20 * 1024**3}]}
        elif command == 'listAccounts':
            payload = {'account': [{'vmavailable': '7', 'cpuavailable': '3', 'memoryavailable': '6144', 'primarystorageavailable': '40', 'volumeavailable': '6'}]}
        elif command == 'expungeVirtualMachine':
            self.assertEqual(params['id'], 'original-test-id')
            self.expunged = True
            payload = {'success': True}
        else:
            self.fail('Unexpected API command: ' + command)
        return io.BytesIO(json.dumps({command.lower() + 'response': payload}).encode())

    def run_cleanup(self, execute=False, ssh_code=0):
        arguments = ['cleanup-retired-vm.py', '--role', 'app-01'] + (['--execute'] if execute else [])
        opener = SimpleNamespace(open=self.fake_open)
        with patch.object(CLEANUP, 'ROOT', self.root), patch.object(Path, 'home', return_value=self.home), \
             patch.object(CLEANUP.sys, 'argv', arguments), patch.object(CLEANUP.urllib.request, 'build_opener', return_value=opener), \
             patch.object(CLEANUP.subprocess, 'run', return_value=SimpleNamespace(returncode=ssh_code)) as ssh, \
             contextlib.redirect_stdout(io.StringIO()):
            CLEANUP.main()
            return ssh

    def test_refuses_original_id_still_in_terraform_state(self):
        self.write_state('original-test-id')
        with self.assertRaisesRegex(ValueError, 'still managed'):
            self.run_cleanup(execute=True)
        self.assertEqual(self.calls, [])

    def test_inspection_never_mutates_or_runs_ssh(self):
        ssh = self.run_cleanup()
        ssh.assert_not_called()
        self.assertNotIn('expungeVirtualMachine', [c[0] for c in self.calls])

    def test_refuses_unexpected_data_disk(self):
        self.volume_type = 'DATADISK'
        with self.assertRaisesRegex(ValueError, 'Unexpected disk'):
            self.run_cleanup(execute=True)
        self.assertFalse(self.expunged)

    def test_refuses_cleanup_if_replacement_health_fails(self):
        with self.assertRaisesRegex(ValueError, 'health|check failed'):
            self.run_cleanup(execute=True, ssh_code=255)
        self.assertFalse(self.expunged)

    def test_expunges_only_original_after_replacement_health_check(self):
        ssh = self.run_cleanup(execute=True)
        ssh.assert_called_once()
        self.assertEqual([c for c in self.calls if c[0] == 'expungeVirtualMachine'], [('expungeVirtualMachine', 'original-test-id')])

if __name__ == '__main__':
    unittest.main()
