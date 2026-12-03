#!/usr/bin/env python3
"""Prepare VM recreation: read-only cloud inventory; optional backup and isolated restore.

Never stops source services, submits CloudStack mutations, applies Terraform or deletes data.
Private credentials/state/env/archives stay in ignored .tools/rebuild directories.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import shlex
import shutil
import stat
import subprocess
import urllib.parse
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1]
ROLES = {'web-01', 'app-01', 'app-02', 'db-01'}


def load_recovery():
    spec = importlib.util.spec_from_file_location('recovery', ROOT / 'scripts/db-recovery.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    with Path(path).open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def managed_targets(state, inventory):
    managed = {i['index_key']: i['attributes'] for r in state['resources']
               if r.get('mode') == 'managed' and r['type'] == 'cloudstack_instance' and r['name'] == 'lab'
               for i in r['instances']}
    other = [r for r in state['resources'] if r.get('mode') == 'managed' and
             (r['type'], r['name']) != ('cloudstack_instance', 'lab')]
    if set(managed) != ROLES or set(inventory) != ROLES or other:
        raise ValueError('Require exactly four managed lab VMs and matching inventory')
    if len({x['id'] for x in managed.values()}) != 4:
        raise ValueError('Require distinct VM identities')
    for role, item in managed.items():
        if (item['id'], item['ip_address']) != (inventory[role]['id'], inventory[role]['ip']):
            raise ValueError('State/inventory identity mismatch')
    return managed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup-and-verify', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    local = ROOT / '.tools/rebuild' / stamp.lower()
    local.mkdir(mode=0o700, parents=True, exist_ok=False)
    evidence = ROOT / 'evidence/terraform' / ('rebuild-preparation-' + stamp + '.json')
    recovery = load_recovery()
    inventory = json.loads((ROOT / '.tools/terraform/instances.private.json').read_text())
    state = json.loads((ROOT / 'terraform/terraform.tfstate').read_text())
    managed = managed_targets(state, inventory)
    key = Path.home() / '.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode) != 0o600:
        raise ValueError('Require SSH key mode 600')
    credentials_path = Path.home() / '.config/payment-lab/cloudstack-credentials.json'
    if stat.S_IMODE(credentials_path.stat().st_mode) & 0o077:
        raise ValueError('Require private cloud credentials')
    credentials = json.loads(credentials_path.read_text())
    report = dict(started_at_utc=recovery.utc(), all_passed=False, vm_mutations_submitted=False,
                  terraform_apply_executed=False, source_payments_submitted=False, timeline=[])
    log = (local / 'execution.private.log').open('x')

    def event(name):
        report['timeline'].append(dict(event=name, observed_at_utc=recovery.utc()))

    def api(command, **kwargs):
        if command not in {'listAccounts', 'listVirtualMachines', 'listVolumes'}:
            raise ValueError('Read-only API allowlist violation')
        values = dict(command=command, response='json', apikey=credentials['api_key'], **kwargs)
        canonical = '&'.join(k.lower() + '=' + urllib.parse.quote(str(v), safe='').lower()
                             for k, v in sorted(values.items()))
        values['signature'] = base64.b64encode(hmac.new(credentials['secret_key'].encode(), canonical.encode(), hashlib.sha1).digest()).decode()
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **kw): return None
        request = urllib.request.Request('https://dku.kloud.zone/client/api',
                                         data=urllib.parse.urlencode(values).encode(), method='POST')
        log.write('Read API: ' + command + '\n'); log.flush()
        try:
            with urllib.request.build_opener(NoRedirect).open(request, timeout=20) as response:
                return json.load(response)[command.lower() + 'response']
        except urllib.error.HTTPError as error:
            log.write('HTTP status: ' + str(error.code) + '\n' + error.read().decode(errors='replace') + '\n'); log.flush()
            raise RuntimeError('Read API failed: ' + command + ', HTTP ' + str(error.code)) from None

    def options(role):
        item = inventory[role]
        if item['ssh_auth'] != 'publickey': raise ValueError('Require verified SSH key authentication')
        result = ['-o', 'BatchMode=yes', '-o', 'IdentitiesOnly=yes', '-o', 'StrictHostKeyChecking=yes',
                  '-o', 'ConnectTimeout=8', '-i', str(key)]
        if item.get('host_key_alias'): result += ['-o', 'HostKeyAlias=' + item['host_key_alias']]
        return result

    def command(values, source=None, timeout=180):
        result = subprocess.run(values, input=source, text=True, capture_output=True, timeout=timeout)
        log.write(shlex.join(values) + '\n' + result.stdout + '\n' + result.stderr + '\n'); log.flush()
        if result.returncode: raise RuntimeError('Command failed; inspect private execution log')
        return result.stdout.strip()

    def remote(role, values, source=None, timeout=180):
        return command(['ssh', *options(role), 'ubuntu@' + inventory[role]['ip'], shlex.join(values)], source, timeout)

    def upload(path, target):
        command(['scp', '-q', *options('db-01'), str(path), 'ubuntu@' + inventory['db-01']['ip'] + ':' + target])
        if remote('db-01', ['sha256sum', target]).split()[0] != digest(path):
            raise RuntimeError('Transferred artifact SHA-256 mismatch')

    def source_manifest():
        return json.loads(remote('db-01', ['sudo', '-n', *recovery.psql_args(recovery.SOURCE)], recovery.manifest_sql()))

    try:
        accounts = api('listAccounts').get('account', [])
        if len(accounts) != 1: raise ValueError('Require one unambiguous account')
        quota = {k: accounts[0].get(k) for k in ('vmlimit', 'vmtotal', 'vmavailable', 'cpulimit', 'cputotal',
                 'cpuavailable', 'memorylimit', 'memorytotal', 'memoryavailable', 'primarystoragelimit',
                 'primarystoragetotal', 'primarystorageavailable', 'volumeavailable')}
        vm_response = api('listVirtualMachines', listall='true', page=1, pagesize=500)
        volume_response = api('listVolumes', listall='true', page=1, pagesize=500)
        vms = vm_response.get('virtualmachine', [])
        volumes = volume_response.get('volume', [])
        if vm_response.get('count', 0) > len(vms) or volume_response.get('count', 0) > len(volumes):
            raise ValueError('Inventory pagination incomplete')
        recovery.private_json(local / 'cloud-inventory.private.json', dict(vms=vms, volumes=volumes, quota=quota))
        vm_by_id = {v['id']: v for v in vms}
        identities = {}
        for role, item in managed.items():
            vm = vm_by_id[item['id']]
            if vm['name'] != item['name'] or vm['state'] != 'Running':
                raise ValueError('Require expected running VMs')
            roots = [v for v in volumes if v.get('virtualmachineid') == item['id'] and v['type'] == 'ROOT']
            if len(roots) != 1 or roots[0]['size'] != 20 * 1024**3:
                raise ValueError('Unexpected root disks; review scope')
            identities[role] = dict(state=vm['state'], offering=vm['serviceofferingname'], cpu=vm['cpunumber'],
                memory_mib=vm['memory'], root_gib=roots[0]['size'] // 1024**3)
        report.update(quota=quota, vms=identities,
            other_vm_count=len([v for v in vms if v['id'] not in {x['id'] for x in managed.values()}]),
            other_vms_preserved=True, shared_network_managed=False,
            recreate_required=dict(cpu=5, memory_mib=10240, root_storage_gib=80),
            retained_root_disks_may_require_explicit_expunge=True)
        event('cloud_inventory_and_four_targets_verified')
        print('Cloud inventory verified; no VM mutation submitted.', flush=True)
        for name in ['terraform/terraform.tfstate', '.tools/terraform/instances.private.json',
                     '.tools/terraform/app-deployed.private.json', '.tools/terraform/web-deployed.private.json']:
            target = local / Path(name).name
            shutil.copyfile(ROOT / name, target); target.chmod(0o600)
        secret_source = Path.home() / '.config/payment-lab/deployment-secrets.json'
        shutil.copyfile(secret_source, local / 'deployment-secrets.private.json')
        (local / 'deployment-secrets.private.json').chmod(0o600)
        env_paths = {'web-01': ['/etc/payment-lab/web.env'], 'app-01': ['/etc/payment-lab/app.env', '/etc/payment-lab/migration.env'],
                     'app-02': ['/etc/payment-lab/app.env'], 'db-01': ['/etc/payment-lab/db.env', '/etc/payment-lab/pg_hba.conf']}
        observed_images = {}
        for role in sorted(ROLES):
            role_dir = local / role; role_dir.mkdir(mode=0o700)
            for name in env_paths[role]:
                value = remote(role, ['sudo', '-n', 'cat', name])
                target = role_dir / (Path(name).name + '.private')
                target.write_text(value + '\n'); target.chmod(0o600)
            container = 'payment-lab-' + ('app' if role.startswith('app') else role.split('-')[0])
            data = json.loads(remote(role, ['sudo', '-n', 'docker', 'inspect', container, '--format', '{{json .}}']))
            if not data['State']['Running']: raise RuntimeError('Source service not running')
            recovery.private_json(role_dir / 'container.private.json', data)
            observed_images[role] = data['Image']
        archives = {}
        for name, roles, metadata in [('payment-lab-back-s2.tar', ['app-01', 'app-02'], '.tools/terraform/app-deployed.private.json'),
                                      ('payment-lab-web-s1.tar', ['web-01'], '.tools/terraform/web-deployed.private.json')]:
            artifact = ROOT / '.tools/images' / name
            saved = json.loads((ROOT / metadata).read_text())
            reference = saved['roles']['app-01'] if 'roles' in saved else saved
            # App deployment metadata uses a role-keyed object; never trust a mutable Docker tag.
            if 'image_id' not in reference:
                reference = saved['instances']['app-01']
            sha = digest(artifact)
            if sha != reference['archive_sha256'] or any(observed_images[r] != reference['image_id'] for r in roles):
                raise RuntimeError('Current deployed image differs from preserved archive')
            archives[name] = dict(sha256=sha, image_id=reference['image_id'], bytes=artifact.stat().st_size)
        report['preserved_archives'] = archives
        event('private_state_settings_and_current_artifacts_preserved')
        if args.backup_and_verify:
            initial = source_manifest(); recovery.check_manifest(initial)
            preflight_code = "import json,shutil;from pathlib import Path;m=dict((l.split(':')[0],int(l.split()[1])) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith(('MemAvailable:',)));print(json.dumps(dict(memory_available_kib=m['MemAvailable'],disk_free=shutil.disk_usage('/').free)))"
            headroom = json.loads(remote('db-01', ['sudo', '-n', 'python3', '-c', preflight_code]))
            if headroom['memory_available_kib'] < 1600000 or headroom['disk_free'] < 2*1024**3:
                raise RuntimeError('Insufficient isolated recovery headroom')
            server = '/var/backups/payment-lab/rebuild-' + stamp.lower()
            install = '/opt/payment-lab/rebuild-' + stamp.lower()
            export = '/home/ubuntu/payment-lab-rebuild-' + stamp.lower()
            remote('db-01', ['sudo', '-n', 'install', '-d', '-m', '700', install, server])
            for name in ['db-recovery.py', 'backup-db.sh', 'restore-db.sh']:
                code = "from pathlib import Path;import sys;p=Path(sys.argv[1]);p.write_text(sys.stdin.read());p.chmod(0o600)"
                remote('db-01', ['sudo', '-n', 'python3', '-c', code, install + '/' + name], (ROOT/'scripts'/name).read_text())
                if remote('db-01', ['sudo', '-n', 'sha256sum', install+'/'+name]).split()[0] != digest(ROOT/'scripts'/name):
                    raise RuntimeError('Script SHA mismatch')
            event('fresh_backup_started')
            backup = json.loads(remote('db-01', ['sudo', '-n', 'bash', install+'/backup-db.sh', '--output', server+'/backup']))
            remote('db-01', ['sudo', '-n', 'install', '-d', '-m', '700', '-o', 'ubuntu', export])
            for name in ['database.dump', 'manifest.json']:
                remote('db-01', ['sudo', '-n', 'install', '-m', '600', '-o', 'ubuntu', server+'/backup/'+name, export+'/'+name])
                command(['scp', '-q', *options('db-01'), 'ubuntu@'+inventory['db-01']['ip']+':'+export+'/'+name, str(local/name)])
                (local/name).chmod(0o600)
            manifest = json.loads((local/'manifest.json').read_text())
            if digest(local/'database.dump') != manifest['sha256']: raise RuntimeError('Mac backup SHA mismatch')
            event('off_host_backup_verified')
            backend = observed_images['app-01']
            archive = ROOT/'.tools/images/payment-lab-back-s2.tar'
            upload(archive, export+'/backend.tar')
            remote('db-01', ['sudo', '-n', 'docker', 'load', '-i', export+'/backend.tar'])
            # Restore from the downloaded Mac file, never the original server dump.
            upload(local/'database.dump', export+'/restore-from-mac.dump')
            upload(local/'manifest.json', export+'/restore-from-mac.manifest.json')
            print('Fresh off-host backup verified; starting isolated restore with the current S2 backend.', flush=True)
            restored = json.loads(remote('db-01', ['sudo', '-n', 'bash', install+'/restore-db.sh',
                '--archive', export+'/restore-from-mac.dump', '--manifest', export+'/restore-from-mac.manifest.json',
                '--output', server+'/verification', '--run-id', stamp.lower(), '--backend-image', backend,
                '--verify-snapshot'], timeout=240))
            final = source_manifest(); recovery.check_manifest(final)
            if not recovery.manifests_equal(initial, manifest['data']) or not recovery.manifests_equal(final, manifest['data']):
                raise RuntimeError('Source changed during preparation; preserve snapshot but require a new controlled cutoff')
            stopped = {}
            for name in [restored['db_container'], restored['app_container']]:
                stopped[name] = remote('db-01', ['sudo', '-n', 'docker', 'inspect', name, '--format', '{{.State.Running}}']) == 'false'
            if not all(stopped.values()): raise RuntimeError('Temporary recovery containers not stopped')
            report.update(backup=backup, snapshot=manifest['data'], isolated_restore=restored,
                          source_unchanged=True, temporary_containers_stopped=stopped,
                          private_backup_relative_path=str(local.relative_to(ROOT)),
                          final_write_freeze_not_started=True, actual_vm_recovery_rto_not_measured=True)
            event('isolated_restore_and_source_integrity_verified')
        report.update(all_passed=True, completed_at_utc=recovery.utc(),
            next_gate='Review plan and disk-retention scope; freeze writes and take a final verified snapshot before any deletion')
    except Exception as error:
        report.update(completed_at_utc=recovery.utc(), error_type=type(error).__name__,
                      error='Preparation incomplete; inspect ignored execution log; no automated source reset or infrastructure mutation')
        raise
    finally:
        evidence.write_text(json.dumps(report, indent=2)+'\n')
        log.close()
        print(json.dumps(dict(evidence=str(evidence.relative_to(ROOT)), all_passed=report['all_passed'])), flush=True)


if __name__ == '__main__':
    try: main()
    except Exception as error:
        raise SystemExit('Rebuild preparation stopped: ' + type(error).__name__ + '; details retained privately') from None
