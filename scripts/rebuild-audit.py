#!/usr/bin/env python3
"""Read-only final evidence for the approved four-VM reconstruction."""
import base64
from datetime import datetime,timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def main():
    os.umask(0o077)
    record=json.loads((ROOT/'.tools/rebuild/active.private.json').read_text())
    if not record.get('verification_complete'):raise ValueError('Functional recovery not complete')
    inv=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text());backup=Path(record['backup_dir'])
    credentials=json.loads((Path.home()/'.config/payment-lab/cloudstack-credentials.json').read_text())
    deployment=json.loads((Path.home()/'.config/payment-lab/deployment-secrets.json').read_text())
    state=json.loads((ROOT/'terraform/terraform.tfstate').read_text())
    targets={i['index_key']:i['attributes'] for r in state['resources'] if r.get('mode')=='managed' and r['type']=='cloudstack_instance' for i in r['instances']}
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    log=(Path(record['directory'])/('audit-'+stamp+'.private.log')).open('x')

    def api(name,**kwargs):
        if name not in {'listVirtualMachines','listVolumes','listAccounts'}:raise ValueError('Read API allowlist')
        values=dict(command=name,response='json',apikey=credentials['api_key'],**kwargs)
        canonical='&'.join(k.lower()+'='+urllib.parse.quote(str(v),safe='').lower() for k,v in sorted(values.items()))
        values['signature']=base64.b64encode(hmac.new(credentials['secret_key'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**kw):return None
        request=urllib.request.Request('https://dku.kloud.zone/client/api',data=urllib.parse.urlencode(values).encode(),method='POST')
        with urllib.request.build_opener(NoRedirect).open(request,timeout=20) as response:return json.load(response)[name.lower()+'response']
    def remote(role,args,source=None):
        command=['ssh','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
            '-o','HostKeyAlias='+inv[role]['host_key_alias'],'-i',str(Path.home()/'.ssh/payment-lab_ed25519'),
            'ubuntu@'+inv[role]['ip'],shlex.join(args)]
        result=subprocess.run(command,input=source,text=True,capture_output=True,timeout=60)
        log.write(role+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('Remote audit failed; inspect private log')
        return result.stdout.strip()
    def load_recovery():
        s=importlib.util.spec_from_file_location('r',ROOT/'scripts/db-recovery.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
    vms=api('listVirtualMachines',page=1,pagesize=500).get('virtualmachine',[])
    volumes=api('listVolumes',page=1,pagesize=500).get('volume',[])
    before=json.loads((backup/'cloud-inventory.private.json').read_text())
    oldids={x['id'] for x in record['old_targets'].values()}
    for old in record['old_targets'].values():
        assert not api('listVirtualMachines',id=old['id'],state='Destroyed').get('virtualmachine')
        assert not any(x['id']==old['id'] for x in vms)
    oldroots=[v for v in before['volumes'] if v.get('virtualmachineid') in oldids]
    assert len(oldroots)==4 and not any(v['id'] in {x['id'] for x in oldroots} for v in volumes)
    for protected in record['protected_vms']:
        assert any(v['id']==protected['id'] and (v['name'],v['state'])==(protected['name'],protected['state']) for v in vms)
    for volume in before['volumes']:
        if volume.get('virtualmachineid') in oldids:continue
        assert any((v['id'],v['size'],v.get('virtualmachineid'))==(volume['id'],volume['size'],volume.get('virtualmachineid')) for v in volumes)
    services={}
    for role,item in inv.items():
        assert targets[role]['id']==item['id'] and item['id'] not in oldids
        assert targets[role]['network_id']==record['old_targets'][role]['network_id']
        vm=next(v for v in vms if v['id']==item['id']);assert vm['state']=='Running'
        roots=[v for v in volumes if v.get('virtualmachineid')==item['id']]
        assert len(roots)==1 and roots[0]['type']=='ROOT' and roots[0]['size']==20*1024**3
        container='payment-lab-'+('app' if role.startswith('app') else role.split('-')[0])
        raw=json.loads(remote(role,['sudo','-n','docker','inspect',container]))[0]
        env=dict(x.split('=',1) for x in raw['Config']['Env']);host=raw['HostConfig']
        assert raw['State']['Running'] and host['NetworkMode']=='host' and not host['PortBindings']
        env_name='app' if role.startswith('app') else role.split('-')[0]
        mode=remote(role,['sudo','-n','stat','-c','%u %a','/etc/payment-lab/'+env_name+'.env'])
        assert mode=='0 600'
        if role.startswith('app'):
            assert raw['Image']=='sha256:0951adef88b7916ec07548f14c1f4010aa82c2dc6147f570b26feb588abf3701'
            assert env['DB_USER']=='payment_lab_app' and env['DB_MIGRATION_ENABLED']=='false' and env['DB_POOL_SIZE']=='10'
            assert env['LAB_ADMIN_ADDRESSES']==inv['web-01']['ip'] and inv['db-01']['ip'] in env['DB_URL']
        if role=='db-01':assert raw['State']['Health']['Status']=='healthy'
        if role=='web-01':
            assert raw['Image']=='sha256:55e94cc9da6fa42bd461062551631d7828f9b0d84a6eae9274754996bbc8036c'
            cfg=remote(role,['sudo','-n','docker','exec',container,'cat','/etc/nginx/conf.d/default.conf'])
            assert 'rebuild_block' not in cfg and 'rebuild write freeze' not in cfg
            assert all(inv[r]['ip']+':8080' in cfg for r in ['app-01','app-02'])
        assert remote(role,['systemctl','is-active','docker'])=='active'
        ufw=remote(role,['sudo','-n','ufw','status','verbose']);assert ufw.startswith('Status: active')
        rules=remote(role,['sudo','-n','ufw','show','added'])
        management=json.loads((ROOT/'.tools/terraform/setup-preflight.private.json').read_text())[role]['source']
        expected={(management,22)}
        if role=='web-01':expected.add((management,80))
        elif role.startswith('app'):expected.add((inv['web-01']['ip'],8080))
        else:expected.update((inv[r]['ip'],5432) for r in ['app-01','app-02'])
        actual=set()
        for line in rules.splitlines():
            if not line.startswith('ufw '):continue
            match=re.fullmatch(r'ufw allow from (\S+) to any port (\d+) proto tcp',line);assert match
            value=match[1];assert '/' not in value or value.endswith('/32');actual.add((value.removesuffix('/32'),int(match[2])))
        assert actual==expected
        assert remote(role,['sudo','-n','docker','ps','-q'])==raw['Id'][:12]
        services[role]=dict(vm_state='Running',cpu=vm['cpunumber'],memory_mib=vm['memory'],root_gib=20,
            image=raw['Image'],container_running=True,restart_count=raw['RestartCount'],root_env_mode_600=True,
            exact_firewall_rules_verified=True,memory_limit_bytes=host['Memory'])
    assert deployment['db_instance_id']==inv['db-01']['id']
    r=load_recovery();current=json.loads(remote('db-01',['sudo','-n',*r.psql_args(r.SOURCE)],r.manifest_sql()));r.check_manifest(current)
    verification=sorted((ROOT/'evidence/terraform').glob('rebuild-service-verification-*.json'))[-1]
    tested=json.loads(verification.read_text());assert tested['all_passed'] and r.manifests_equal(tested['final_snapshot'],current)
    assert 'prevent_destroy = true' in (ROOT/'terraform/instances.tf').read_text()
    assert json.loads((ROOT/'evidence/security/tflint-rebuild.json').read_text())=={'issues':[],'errors':[]}
    latest_plan=sorted((ROOT/'evidence/terraform').glob('plan-20*.txt'))[-1]
    assert 'No changes.' in latest_plan.read_text() and 'Exit code: 0' in latest_plan.read_text()
    assert stat.S_IMODE(backup.stat().st_mode)==0o700
    assert all(stat.S_IMODE(p.stat().st_mode)==0o600 for p in backup.rglob('*') if p.is_file())
    assert hashlib.sha256((backup/'database.dump').read_bytes()).hexdigest()==record['backup_sha256']
    secrets=[credentials['api_key'],credentials['secret_key']]+[v for k,v in deployment.items() if k.endswith(('PASSWORD','TOKEN'))]
    private_values=[x[k] for x in [*inv.values(),*record['old_inventory'].values()] for k in ['id','ip']]
    private_values += [x['source'] for x in json.loads((ROOT/'.tools/terraform/setup-preflight.private.json').read_text()).values()]
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z']).decode().split('\0')
    for name in names:
        path=ROOT/name
        if not name or not path.is_file():continue
        raw=path.read_bytes()
        if b'\0' in raw:continue
        text=raw.decode(errors='replace')
        assert not any(v in text for v in secrets if isinstance(v,str) and len(v)>15),'Secret found; inspect privately'
        assert not any(v in text for v in private_values),'Private identifier found; inspect privately'
        assert not re.search(r'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----',text)
    subprocess.run(['git','check-ignore','--quiet',str(backup/'database.dump')],check=True)
    subprocess.run(['git','diff','--check'],check=True)
    links=0
    for path in [ROOT/'README.md',ROOT/'terraform/README.md',*(ROOT/'docs').glob('*.md')]:
        for target in re.findall(r'\]\(([^)]+)\)',path.read_text()):
            target=target.strip('<>')
            if target.startswith(('http','/','#')):continue
            assert (path.parent/target.split('#')[0]).exists(),'Missing document target'
            links+=1
    events=record['timeline'];at=lambda name:datetime.fromisoformat(next(e['at_utc'] for e in events if e['event']==name))
    end=datetime.fromisoformat(record['service_recovered_at_utc'])
    summary=dict(checked_at_utc=datetime.now(timezone.utc).isoformat(),all_passed=True,
        scope='Actual Terraform destroy of four task VMs, permanent recovery of their four ROOT disks, Terraform create, new guest setup, restore, same images and API verification',
        old_four_vms_and_roots_absent=True,all_four_vm_ids_changed=True,protected_five_vms_and_other_volumes_preserved=True,
        same_shared_network_referenced=True,services=services,backup_sha256=record['backup_sha256'],
        source_snapshot_tables=record['snapshot']['tables'],final_tables=current['tables'],final_wallets=current['wallets'],
        total_balance=current['total_balance'],historical_data_loss_detected=False,normal_payment_additions=1,
        rollback_payment_additions=1,extra_attempts=3,write_gate_removed=True,prevent_destroy_restored=True,
        terraform_no_changes_evidence=str(latest_plan.relative_to(ROOT)),tflint_passed=True,
        metrics=dict(controlled_write_unavailability_seconds=(end-at('writes_frozen_verified')).total_seconds(),
            destroy_submission_to_verified_recovery_seconds=(end-at('destroy_apply_submitted')).total_seconds(),
            terraform_destroy_seconds=(at('destroy_apply_completed')-at('destroy_apply_submitted')).total_seconds(),
            terraform_create_seconds=(at('create_apply_completed')-at('create_apply_submitted')).total_seconds(),
            scope='Conservative end at successful functional verification; includes approvals, script preparation, installation and validation; no continuous HTTP outage sampling',
            controlled_cutoff_lost_confirmed_payments=0,uncontrolled_failure_rpo_not_measured=True,scheduled_backup_cadence_not_configured=True),
        timeline=events,verification_evidence=str(verification.relative_to(ROOT)),secret_or_private_identifier_matches=0,
        markdown_links_checked=links,git_diff_check_passed=True,
        host_key_trust='TOFU per unused role/rebuild1 alias; changed keys refused; independent console fingerprint not verified')
    output=ROOT/'evidence/terraform'/('rebuild-complete-'+stamp+'.json');output.write_text(json.dumps(summary,indent=2)+'\n')
    log.close()
    print(json.dumps(dict(evidence=str(output.relative_to(ROOT)),all_passed=True,metrics=summary['metrics'],
        tables=summary['final_tables'],web_url='http://'+inv['web-01']['ip']+'/')))


if __name__=='__main__':main()
