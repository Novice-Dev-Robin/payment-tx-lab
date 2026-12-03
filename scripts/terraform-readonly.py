#!/usr/bin/env python3
"""Only init/fmt/validate and plans. No apply/destroy; private SSH keys never enter Terraform."""
import argparse
import datetime
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
API = 'https://dku.kloud.zone/client/api'

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['init', 'fmt', 'validate', 'plan', 'plan-s2-app-scale', 'plan-destroy-guard', 'plan-web-ssh-recovery', 'plan-ssh-recovery'])
    parser.add_argument('--role', choices=['web-01', 'app-01', 'app-02', 'db-01'])
    args = parser.parse_args()
    action = args.action
    if (action == 'plan-ssh-recovery') != (args.role is not None):
        parser.error('--role is required only for plan-ssh-recovery')
    os.umask(0o077)
    env = os.environ.copy()
    for key in list(env):
        if key.startswith('TF_LOG') or key.startswith('TF_CLI_ARGS'):
            env.pop(key)
    secrets = []
    if action in {'plan', 'plan-s2-app-scale', 'plan-destroy-guard', 'plan-web-ssh-recovery', 'plan-ssh-recovery'}:
        path = Path.home() / '.config/payment-lab/cloudstack-credentials.json'
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError('Credential file must have mode 600 or stricter')
        credentials = json.loads(path.read_text())
        api_key, secret = credentials['api_key'], credentials['secret_key']
        secrets = [api_key, secret]
        public_key_path = Path.home() / '.ssh/payment-lab_ed25519.pub'
        if not public_key_path.is_file():
            raise ValueError('Dedicated SSH public key is required before planning')
        public_key = public_key_path.read_text().strip()
        if not re.fullmatch(r'ssh-ed25519 [A-Za-z0-9+/]+={0,3}(?: [^\r\n]*)?', public_key):
            raise ValueError('Invalid Ed25519 public key; private keys are never accepted')
        env['TF_VAR_ssh_public_key'] = public_key
        secrets.append(public_key)

        def read_api(command, **args):
            if command not in {'listZones', 'listNetworks'}:
                raise ValueError('Read API allowlist violation')
            params = dict(command=command, response='json', apikey=api_key, **args)
            canonical = '&'.join(k.lower() + '=' + urllib.parse.quote(str(v), safe='').lower()
                                 for k, v in sorted(params.items()))
            params['signature'] = base64.b64encode(hmac.new(secret.encode(), canonical.encode(), hashlib.sha1).digest()).decode()
            request = urllib.request.Request(API, data=urllib.parse.urlencode(params).encode(), method='POST')
            with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
                payload = json.load(response)
            return payload[command.lower() + 'response']

        zones = [item for item in read_api('listZones').get('zone', []) if item.get('name') == 'DKU']
        if len(zones) != 1:
            raise ValueError('Exactly one DKU zone is required')
        networks = read_api('listNetworks', zoneid=zones[0]['id'], canusefordeploy='true', type='Shared').get('network', [])
        if len(networks) != 1 or networks[0].get('state') != 'Setup':
            raise ValueError('Exactly one ready Shared network is required; choose explicitly if ambiguous')
        env.update(CLOUDSTACK_API_URL=API, CLOUDSTACK_API_KEY=api_key, CLOUDSTACK_SECRET_KEY=secret,
                   TF_VAR_network_id=networks[0]['id'])
        (ROOT / '.tools/terraform').mkdir(parents=True, exist_ok=True)

    options = {
        'init': ['init', '-backend=false', '-input=false'],
        'fmt': ['fmt', '-check', '-recursive'],
        'validate': ['validate', '-no-color'],
        'plan': ['plan', '-input=false', '-no-color', '-out=../.tools/terraform/deploy.tfplan'],
        # Plan only: validate the larger app offering without touching running VMs.
        'plan-s2-app-scale': ['plan', '-input=false', '-no-color', '-var=app_service_offering_name=Medium',
                              '-out=../.tools/terraform/s2-app-scale.tfplan'],
        # Read-only NEGATIVE test: prevent_destroy must reject this plan.
        'plan-destroy-guard': ['plan', '-destroy', '-input=false', '-no-color',
                               '-out=../.tools/terraform/destroy-guard.tfplan'],
        # Exceptional targeted repair: review/apply web only, then review a full plan.
        'plan-web-ssh-recovery': ['plan', '-input=false', '-no-color',
                                  '-target=cloudstack_instance.lab["web-01"]',
                                  '-replace=cloudstack_instance.lab["web-01"]',
                                  '-out=../.tools/terraform/ssh-recovery-web.tfplan'],
        'plan-ssh-recovery': ['plan', '-input=false', '-no-color',
                              '-target=cloudstack_instance.lab["' + str(args.role) + '"]',
                              '-replace=cloudstack_instance.lab["' + str(args.role) + '"]',
                              '-out=../.tools/terraform/ssh-recovery-' + str(args.role) + '.tfplan'],
    }[action]
    result = subprocess.run(['terraform', '-chdir=' + str(ROOT / 'terraform'), *options],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    output = result.stdout
    for value in secrets:
        if value:
            output = output.replace(value, '[REDACTED]')
    output = re.sub(r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b', '[RESOURCE_ID]', output)
    output = re.sub(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', '[IP]', output)
    receipt_dir = ROOT / 'evidence/terraform'
    receipt_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    plain = re.sub(r'\x1b\[[0-9;]*m', '', output)
    label = action + ('-' + args.role if args.role else '')
    (receipt_dir / (label + '-' + stamp + '.txt')).write_text(
        'UTC: ' + stamp + '\nAction: ' + action + '\nExit code: ' + str(result.returncode)
        + '\nResource IDs/IPs and credentials redacted; apply was not executed.\n\n' + plain)
    print(output, end='')
    return result.returncode

if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as error:
        print('Read-only Terraform operation failed: ' + type(error).__name__ + ' (sensitive details suppressed)', file=sys.stderr)
        sys.exit(1)

