#!/usr/bin/env python3
"""Open SSH to a verified lab VM using private local inventory, never a password."""
import argparse
import json
import os
from pathlib import Path
import stat

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('role', choices=['web-01', 'app-01', 'app-02', 'db-01'])
args = parser.parse_args()
root = Path(__file__).resolve().parent.parent
inventory = json.loads((root / '.tools/terraform/instances.private.json').read_text())
entry = inventory[args.role]
if entry.get('ssh_auth') != 'publickey':
    parser.error('This VM has not completed public-key login verification')
private_key = Path.home() / '.ssh/payment-lab_ed25519'
if stat.S_IMODE(private_key.stat().st_mode) != 0o600:
    parser.error('Private key must have mode 600')
command = ['ssh', '-i', str(private_key), '-o', 'IdentitiesOnly=yes', '-o', 'PreferredAuthentications=publickey', '-o', 'StrictHostKeyChecking=yes']
if entry.get('host_key_alias'):
    command += ['-o', 'HostKeyAlias=' + entry['host_key_alias']]
command += ['ubuntu@' + entry['ip']]
os.execvp(command[0], command)
