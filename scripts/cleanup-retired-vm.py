#!/usr/bin/env python3
"""Inspect an original, retired lab VM; --execute requires prior scope approval.

Only original IDs in the private recovery inventory are eligible. Terraform must
no longer manage the old ID, and its replacement must pass SSH/cloud-init checks.
This does not create/destroy active VMs or remove arbitrary volumes.
"""
import argparse
import base64
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--role', required=True, choices=['web-01', 'app-01', 'app-02', 'db-01'])
    parser.add_argument('--execute', action='store_true', help='Permanently expunge only the validated retired VM')
    args = parser.parse_args()
    os.umask(0o077)
    credentials_path = Path.home() / '.config/payment-lab/cloudstack-credentials.json'
    if stat.S_IMODE(credentials_path.stat().st_mode) & 0o077:
        raise ValueError('Credentials must be private')
    credentials = json.loads(credentials_path.read_text())
    originals = json.loads((ROOT / '.tools/terraform/instances.before-web-recovery.private.json').read_text())
    original_id = originals[args.role]['id']
    state = json.loads((ROOT / 'terraform/terraform.tfstate').read_text())
    instances = next(r for r in state['resources'] if r.get('mode') == 'managed' and r['type'] == 'cloudstack_instance')['instances']
    if any(i['attributes']['id'] == original_id for i in instances):
        raise ValueError('Old VM is still managed; refuse cleanup')
    replacement = next(i['attributes'] for i in instances if i['index_key'] == args.role)
    if replacement['id'] == original_id:
        raise ValueError('Replacement is the original VM')
    def api(command, **kwargs):
        allowed = {'listVirtualMachines', 'listVolumes', 'listAccounts', 'queryAsyncJobResult'}
        if args.execute:
            allowed.add('expungeVirtualMachine')
        if command not in allowed:
            raise ValueError('API allowlist violation')
        if command == 'expungeVirtualMachine' and kwargs != {'id': original_id}:
            raise ValueError('Unexpected expunge target')
        params = dict(command=command, response='json', apikey=credentials['api_key'], **kwargs)
        canonical = '&'.join(k.lower() + '=' + urllib.parse.quote(str(v), safe='').lower() for k, v in sorted(params.items()))
        params['signature'] = base64.b64encode(hmac.new(credentials['secret_key'].encode(), canonical.encode(), hashlib.sha1).digest()).decode()
        request = urllib.request.Request('https://dku.kloud.zone/client/api', data=urllib.parse.urlencode(params).encode(), method='POST')
        with urllib.request.build_opener(NoRedirect).open(request, timeout=30) as response:
            return json.load(response)[command.lower() + 'response']
    def old_volumes():
        return [v for v in api('listVolumes', page=1, pagesize=500).get('volume', []) if v.get('virtualmachineid') == original_id]
    def old_vms():
        normal = api('listVirtualMachines', id=original_id, page=1, pagesize=500).get('virtualmachine', [])
        destroyed = api('listVirtualMachines', id=original_id, state='Destroyed', page=1, pagesize=500).get('virtualmachine', [])
        return list({v['id']: v for v in normal + destroyed}.values())
    vms, volumes = old_vms(), old_volumes()
    if any(v['state'] != 'Destroyed' or v['name'] != 'payment-lab-' + args.role for v in vms):
        raise ValueError('Old VM is not the expected Destroyed lab VM')
    if any(v.get('type') != 'ROOT' or v.get('size') != 20 * 1024**3 for v in volumes) or len(volumes) > 1:
        raise ValueError('Unexpected disk contents/scope')
    report = {'checked_at_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'role': args.role,
              'execute_requested': args.execute, 'old_id_not_managed': True, 'replacement_id_different': True,
              'old_vm_states_before': [v['state'] for v in vms], 'old_root_volumes_before': len(volumes)}
    if not vms and not volumes:
        report['result'] = 'already_absent; no mutation requested'
    elif not args.execute:
        report['result'] = 'inspection_only; replacement health must be checked again before execution'
    else:
        if not vms:
            raise ValueError('Orphan volume requires separate review; no volume deletion attempted')
        private_key = Path.home() / '.ssh/payment-lab_ed25519'
        if stat.S_IMODE(private_key.stat().st_mode) != 0o600:
            raise ValueError('Private key permissions')
        command = ['ssh', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
                   '-o', 'ConnectTimeout=5', '-i', str(private_key)]
        if args.role != 'web-01':
            command += ['-o', 'HostKeyAlias=payment-lab-' + args.role + '-ssh1']
        command += ['ubuntu@' + replacement['ip_address'], 'sudo', '-n', 'cloud-init', 'status', '--wait']
        health = subprocess.run(command, capture_output=True, text=True, timeout=45)
        if health.returncode != 0:
            raise ValueError('Replacement SSH/sudo/cloud-init check failed; old VM retained')
        report['replacement_health_check'] = 'passed'
        # No automatic mutation retry: an uncertain result must be inspected first.
        submitted = {'role': args.role, 'old_id': original_id, 'old_volume_ids': [v['id'] for v in volumes], 'submitted_at_utc': report['checked_at_utc']}
        private_receipt = ROOT / '.tools/terraform' / ('cleanup-' + args.role + '.private.json')
        private_receipt.write_text(json.dumps(submitted, indent=2) + '\n')
        result = api('expungeVirtualMachine', id=original_id)
        if result.get('jobid'):
            submitted['jobid'] = result['jobid']
            private_receipt.write_text(json.dumps(submitted, indent=2) + '\n')
            for _ in range(12):
                job = api('queryAsyncJobResult', jobid=result['jobid'])
                if job.get('jobstatus') == 1:
                    break
                if job.get('jobstatus') == 2:
                    raise ValueError('Expunge async job failed; inspect state before retry')
                time.sleep(5)
            else:
                raise ValueError('Expunge job still pending; do not resubmit')
        elif result.get('success') is not True:
            raise ValueError('Unknown expunge result; inspect state before retry')
        for attempt in range(6):
            report['old_vm_states_after'] = [v['state'] for v in old_vms()]
            report['old_root_volumes_after'] = len(old_volumes())
            if not report['old_vm_states_after'] and not report['old_root_volumes_after']:
                break
            if attempt < 5:
                time.sleep(2)
        if report['old_vm_states_after'] or report['old_root_volumes_after']:
            raise ValueError('Expunge accepted but resources still visible; do not resubmit')
        report['result'] = 'expunged; original VM and attached ROOT volume no longer listed'
    accounts = api('listAccounts', page=1, pagesize=500).get('account', [])
    if len(accounts) != 1:
        raise ValueError('Ambiguous account')
    report['remaining_quota'] = {k: accounts[0].get(k) for k in ('vmavailable', 'cpuavailable', 'memoryavailable', 'primarystorageavailable', 'volumeavailable')}
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    receipt = ROOT / 'evidence/terraform' / ('cleanup-retired-' + args.role + '-' + stamp + '.json')
    receipt.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    print('Receipt: ' + str(receipt.relative_to(ROOT)))

if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print('Retired VM cleanup stopped: ' + type(error).__name__ + ' (sensitive details suppressed)', file=sys.stderr)
        sys.exit(1)
