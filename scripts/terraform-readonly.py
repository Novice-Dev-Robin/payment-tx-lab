#!/usr/bin/env python3
"""Only init/fmt/validate/plan. Credentials and real network IDs stay out of Git."""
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
    parser.add_argument('action', choices=['init', 'fmt', 'validate', 'plan'])
    action = parser.parse_args().action
    os.umask(0o077)
    env = os.environ.copy()
    for key in list(env):
        if key.startswith('TF_LOG') or key.startswith('TF_CLI_ARGS'):
            env.pop(key)
    secrets = []
    if action == 'plan':
        path = Path.home() / '.config/payment-lab/cloudstack-credentials.json'
        if stat.S_IMODE(path.stat().st_mode) & 0o077:
            raise ValueError('Credential file must have mode 600 or stricter')
        credentials = json.loads(path.read_text())
        api_key, secret = credentials['api_key'], credentials['secret_key']
        secrets = [api_key, secret]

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
    (receipt_dir / (action + '-' + stamp + '.txt')).write_text(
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

