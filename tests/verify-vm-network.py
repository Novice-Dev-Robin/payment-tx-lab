#!/usr/bin/env python3
"""Test fresh VM firewalls with temporary host-network Nginx containers.

Run from the Mac while VPN is connected, BEFORE deploying real services.
Reads the ignored private inventory; never prints real addresses or SSH errors.
Only containers created for this run are removed. No volumes are created.
"""
import concurrent.futures
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import socket
import subprocess
import traceback

ROOT = Path(__file__).resolve().parent.parent
IMAGE = 'nginx:stable-alpine@sha256:8eb04fe3b385090e9aa02961f77398ad09b6bf33ab07f6669a5bb7acce22c0d3'
PORTS = {'web-01': 80, 'app-01': 8080, 'app-02': 8080, 'db-01': 5432}


def main():
    inventory = json.loads((ROOT / '.tools/terraform/instances.private.json').read_text())
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    name = 'payment-lab-network-probe-' + run_id.lower()
    created = []
    checks = []
    containers = {}
    cleanup = {}
    private_log = ROOT / '.tools/terraform' / f'network-probe-{run_id}.private.log'
    private_log.touch(mode=0o600, exist_ok=False)

    def ssh(role, command, *, source=None, timeout=30, check=True):
        entry = inventory[role]
        args = ['ssh', '-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes',
                '-o', 'StrictHostKeyChecking=yes', '-o', 'ConnectTimeout=8',
                '-i', str(Path.home() / '.ssh/payment-lab_ed25519')]
        if entry.get('host_key_alias'):
            args += ['-o', 'HostKeyAlias=' + entry['host_key_alias']]
        result = subprocess.run(args + ['ubuntu@' + entry['ip'], command],
                                input=source, capture_output=True, text=True, timeout=timeout)
        with private_log.open('a') as handle:
            handle.write(role + '\n' + result.stdout + '\n' + result.stderr + '\n')
        if check and result.returncode:
            raise RuntimeError(role + ': remote command failed; see private log')
        return result

    def token(role):
        return 'payment-lab-probe::' + role + '::' + run_id

    def probe(source, target, port, expected):
        code = '''import json, socket, sys
host, port, token = sys.argv[1], int(sys.argv[2]), sys.argv[3]
connected=False
try:
 with socket.create_connection((host,port),timeout=2) as s:
  connected=True
  matched=None
  if token:
   s.sendall(b'GET / HTTP/1.0\\r\\nHost: probe\\r\\n\\r\\n')
   data=b''
   while True:
    chunk=s.recv(4096)
    if not chunk: break
    data+=chunk
   matched=token.encode() in data
 print(json.dumps({"connected":connected,"token_matched":matched,"error":None}))
except OSError as e:
 print(json.dumps({"connected":connected,"token_matched":False,"error":type(e).__name__}))
'''
        wanted = token(target) if port != 22 else ''
        if source == 'management':
            result = subprocess.run(['python3', '-c', code, inventory[target]['ip'], str(port), wanted],
                                    capture_output=True, text=True, timeout=8)
            if result.returncode:
                raise RuntimeError('Local probe failed')
        else:
            command = shlex.join(['python3', '-c', code, inventory[target]['ip'], str(port), wanted])
            result = ssh(source, command, timeout=12)
        outcome = json.loads(result.stdout)
        # Refused is not accepted as firewall proof. The listener must be alive.
        passed = (outcome['connected'] and outcome['token_matched'] is True) if expected else (
            not outcome['connected'] and outcome['error'] in ('TimeoutError', 'timeout'))
        return dict(source=source, target=target, port=port,
                    expected='allow' if expected else 'deny', **outcome, passed=passed)

    failure = None
    try:
        for role, port in PORTS.items():
            # Refuse to replace a service already bound to the test port.
            occupied = ssh(role, shlex.join(['sudo', '-n', 'python3', '-c',
                'import socket,sys; s=socket.socket(); s.bind(("0.0.0.0",int(sys.argv[1]))); s.close()', str(port)]), check=False)
            if occupied.returncode:
                raise RuntimeError(role + ': test port is occupied; refuse to replace service')
            print(role + ': pulling pinned probe image', flush=True)
            ssh(role, shlex.join(['sudo', '-n', 'docker', 'pull', '--platform', 'linux/amd64', IMAGE]), timeout=300)
            config = ('pid /tmp/probe.pid; events {} http { access_log off; server { '
                      f'listen 0.0.0.0:{port}; location / {{ default_type text/plain; '
                      f'return 200 "{token(role)}\\n"; }} }} }}')
            args = ['sudo', '-n', 'docker', 'run', '-d', '--name', name,
                    '--label', 'payment-lab.test=network-probe', '--label', 'payment-lab.run=' + run_id,
                    '--network', 'host', '--restart', 'no', '--entrypoint', '/bin/sh', IMAGE,
                    '-c', 'printf %s "$1" > /tmp/probe.conf; exec nginx -c /tmp/probe.conf -g "daemon off;"', 'sh', config]
            # Unique name and ownership labels permit safe cleanup even after an ambiguous SSH reply.
            created.append(role)
            ssh(role, shlex.join(args))
            local = ssh(role, shlex.join(['curl', '--fail', '--silent', '--max-time', '3', f'http://127.0.0.1:{port}/']))
            if local.stdout.strip() != token(role):
                raise RuntimeError(role + ': local listener response does not match')
            state = json.loads(ssh(role, shlex.join(['sudo', '-n', 'docker', 'inspect', name,
                '--format', '{{json .}}'])).stdout)
            containers[role] = dict(network_mode=state['HostConfig']['NetworkMode'],
                                    port_bindings=state['HostConfig']['PortBindings'],
                                    running=state['State']['Running'], image_id=state['Image'],
                                    loopback_token_verified=True)
            if containers[role]['network_mode'] != 'host' or containers[role]['port_bindings']:
                raise RuntimeError('Probe is not using the intended host network')
            print(role + ': container running; loopback verified', flush=True)

        matrix = [
            ('management', 'web-01', 80, True),
            ('web-01', 'app-01', 8080, True), ('web-01', 'app-02', 8080, True),
            ('app-01', 'db-01', 5432, True), ('app-02', 'db-01', 5432, True),
            ('management', 'app-01', 8080, False), ('management', 'app-02', 8080, False),
            ('management', 'db-01', 5432, False), ('web-01', 'db-01', 5432, False),
            ('app-01', 'app-02', 8080, False), ('db-01', 'app-01', 8080, False),
            ('app-01', 'web-01', 80, False), ('db-01', 'web-01', 80, False),
            ('web-01', 'app-01', 22, False), ('app-01', 'db-01', 22, False),
        ]
        # These probes are independent read-only TCP requests.
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            checks = list(pool.map(lambda row: probe(*row), matrix))
        # A blocked result is meaningful only if every intended listener still works afterwards.
        for role, port in PORTS.items():
            response = ssh(role, shlex.join(['curl', '--fail', '--silent', '--max-time', '3', f'http://127.0.0.1:{port}/']))
            if response.stdout.strip() != token(role):
                raise RuntimeError(role + ': listener disappeared during probes')
            containers[role]['loopback_after_tests_verified'] = True
    except Exception as error:
        with private_log.open('a') as handle:
            handle.write(traceback.format_exc())
        # Generic subprocess errors can contain real addresses in their argv.
        failure = type(error).__name__ + ': ' + (
            str(error) if isinstance(error, RuntimeError) else 'inspect private execution log')
    finally:
        for role in created:
            # Do not remove a container unless BOTH ownership labels match this run.
            try:
                labels = json.loads(ssh(role, shlex.join(['sudo', '-n', 'docker', 'inspect', name,
                    '--format', '{{json .Config.Labels}}'])).stdout)
                if labels.get('payment-lab.test') != 'network-probe' or labels.get('payment-lab.run') != run_id:
                    raise RuntimeError('Container ownership mismatch')
                ssh(role, shlex.join(['sudo', '-n', 'docker', 'rm', '-f', name]))
                remaining = ssh(role, shlex.join(['sudo', '-n', 'docker', 'ps', '-aq', '--filter', 'name=^/' + name + '$'])).stdout.strip()
                cleanup[role] = not remaining
            except Exception:
                cleanup[role] = False
    all_passed = (failure is None and len(checks) == 15 and all(x['passed'] for x in checks)
                  and len(cleanup) == 4 and all(cleanup.values()))
    report = dict(checked_at_utc=datetime.now(timezone.utc).isoformat(), image=IMAGE,
                  purpose='Temporary Docker host-network IPv4 TCP firewall verification, not application tests',
                  containers=containers, checks=checks, temporary_containers_removed=cleanup,
                  error=failure, all_passed=all_passed)
    evidence = ROOT / 'evidence/security' / f'vm-network-{run_id}.json'
    evidence.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(dict(evidence=str(evidence.relative_to(ROOT)), passed=all_passed,
                          checks=len(checks), cleanup=cleanup, error=failure)), flush=True)
    return 0 if all_passed else 1


if __name__ == '__main__':
    raise SystemExit(main())
