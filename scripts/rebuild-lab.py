#!/usr/bin/env python3
"""Approved four-VM rebuild, checkpointed phases; private state, public receipts.

Does not expunge disks: use cleanup-rebuild-vm.py against the final backup scope.
No mutation is retried automatically. Inspect cloud/state before resuming failures.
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
import re
import shlex
import shutil
import stat
import subprocess
import time
import urllib.parse
import urllib.request
import urllib.error

ROOT=Path(__file__).resolve().parents[1]
ACTIVE=ROOT/'.tools/rebuild/active.private.json'


def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['freeze-backup','plan-destroy','apply-destroy','plan-create','apply-create','ssh'])
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if not args.execute:parser.error('Explicit --execute required; plan phases alter only local configuration')
    os.umask(0o077)
    prep=load('prep',ROOT/'scripts/prepare-rebuild.py')
    recovery=prep.load_recovery()
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('Require key mode 600')
    credpath=Path.home()/'.config/payment-lab/cloudstack-credentials.json'
    if stat.S_IMODE(credpath.stat().st_mode)&0o077:raise ValueError('Credential mode')
    credentials=json.loads(credpath.read_text())
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    if args.phase=='freeze-backup':
        if ACTIVE.exists():raise ValueError('Active rebuild already exists; inspect before resubmission')
        folder=ROOT/'.tools/rebuild'/('execution-'+stamp.lower());folder.mkdir(mode=0o700)
        record=dict(started_at_utc=recovery.utc(),directory=str(folder),timeline=[],approved_scope='four task VMs and their four 20GiB ROOT disks; preserve other five VMs and shared network')
        record['old_inventory']=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
        old_state=json.loads((ROOT/'terraform/terraform.tfstate').read_text())
        record['old_targets']=prep.managed_targets(old_state,record['old_inventory'])
        shutil.copyfile(ROOT/'terraform/terraform.tfstate',folder/'state-before.tfstate')
        shutil.copyfile(ROOT/'terraform/instances.tf',folder/'instances-before.tf')
        shutil.copyfile(ROOT/'terraform/variables.tf',folder/'variables-before.tf')
    else:
        record=json.loads(ACTIVE.read_text());folder=Path(record['directory'])
    inventory=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    log=(folder/(args.phase+'-'+stamp+'.private.log')).open('x')

    def save():ACTIVE.write_text(json.dumps(record,indent=2)+'\n');ACTIVE.chmod(0o600)
    def event(name,**fields):
        record['timeline'].append(dict(event=name,at_utc=recovery.utc(),**fields));save()
    def command(values,source=None,timeout=180):
        result=subprocess.run(values,input=source,text=True,capture_output=True,timeout=timeout)
        log.write(shlex.join(values)+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('Command failed; inspect phase private log')
        return result.stdout.strip()
    def ssh(role,values,source=None,timeout=60,accept_new=False):
        item=inventory[role]
        opts=['-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking='+('accept-new' if accept_new else 'yes'),'-o','ConnectTimeout=8','-i',str(key)]
        if item.get('host_key_alias'):opts+=['-o','HostKeyAlias='+item['host_key_alias']]
        return command(['ssh',*opts,'ubuntu@'+item['ip'],shlex.join(values)],source,timeout)
    def api(command_name,**kwargs):
        if command_name not in {'listAccounts','listVirtualMachines','listVolumes'}:raise ValueError('Read API allowlist')
        values=dict(command=command_name,response='json',apikey=credentials['api_key'],**kwargs)
        canonical='&'.join(k.lower()+'='+urllib.parse.quote(str(v),safe='').lower() for k,v in sorted(values.items()))
        values['signature']=base64.b64encode(hmac.new(credentials['secret_key'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**kw):return None
        req=urllib.request.Request('https://dku.kloud.zone/client/api',data=urllib.parse.urlencode(values).encode(),method='POST')
        with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as response:return json.load(response)[command_name.lower()+'response']
    def all_vms():
        response=api('listVirtualMachines',page=1,pagesize=500)
        rows=response.get('virtualmachine',[])
        if response.get('count',0)>len(rows):raise ValueError('Incomplete VM inventory')
        return rows
    def protected_ok():
        current={v['id']:v for v in all_vms()}
        for v in record['protected_vms']:
            if v['id'] not in current or (current[v['id']]['name'],current[v['id']]['state'])!=(v['name'],v['state']):
                raise ValueError('Protected VM changed; stop')
    def manifest():return json.loads(ssh('db-01',['sudo','-n',*recovery.psql_args(recovery.SOURCE)],recovery.manifest_sql()))
    def freeze_probe():
        base='http://'+inventory['web-01']['ip']
        request=urllib.request.Request(base+'/api/payments',data=b'{}',headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request,timeout=15) as response:code=response.status
        except urllib.error.HTTPError as error:code=error.code
        if code!=503:raise RuntimeError('Mutation gate must reject before app with 503')
        with urllib.request.urlopen(base+'/api/health/ready',timeout=15) as response:
            if json.load(response)['status']!='UP':raise RuntimeError('Read readiness unavailable')
    def tf_env():
        value={k:v for k,v in os.environ.items() if not k.startswith(('TF_LOG','TF_CLI_ARGS','TF_VAR_'))}
        networks={v['network_id'] for v in record['old_targets'].values()}
        if len(networks)!=1:raise ValueError('Network scope mismatch')
        value.update(CLOUDSTACK_API_URL='https://dku.kloud.zone/client/api',CLOUDSTACK_API_KEY=credentials['api_key'],
            CLOUDSTACK_SECRET_KEY=credentials['secret_key'],TF_VAR_network_id=next(iter(networks)),
            TF_VAR_ssh_public_key=(Path.home()/'.ssh/payment-lab_ed25519.pub').read_text().strip(),
            TF_VAR_app_service_offering_name='Small',TF_IN_AUTOMATION='true')
        return value
    def scrub(text):
        for value in [credentials['api_key'],credentials['secret_key'],(Path.home()/'.ssh/payment-lab_ed25519.pub').read_text().strip()]:text=text.replace(value,'[REDACTED]')
        text=re.sub(r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b','[RESOURCE_ID]',text)
        return re.sub(r'\b(?:\d{1,3}\.){3}\d{1,3}\b','[IP]',text)
    def terraform(options):
        receipt=ROOT/'evidence/terraform'/('rebuild-'+args.phase+'-'+stamp+'.txt')
        with receipt.open('x') as public:
            public.write('UTC: '+stamp+'\nApproved scope: four task VMs only; preserve shared network and other five VMs.\n\n')
            process=subprocess.Popen(['terraform','-chdir='+str(ROOT/'terraform'),*options],env=tf_env(),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
            for line in process.stdout:
                log.write(line);log.flush();clean=scrub(line);public.write(clean);public.flush();print(clean,end='',flush=True)
            code=process.wait();public.write('\nExit code: '+str(code)+'\n')
        for path in (ROOT/'terraform').glob('*.tfstate*'):path.chmod(0o600)
        if code:raise RuntimeError('Terraform failed; inspect state before retry')
        return str(receipt.relative_to(ROOT))

    try:
        if args.phase=='freeze-backup':
            vms=all_vms();oldids={x['id'] for x in inventory.values()}
            record['protected_vms']=[dict(id=v['id'],name=v['name'],state=v['state']) for v in vms if v['id'] not in oldids]
            if len(record['protected_vms'])!=5:raise ValueError('Expected five protected VMs')
            if any(not any(v['id']==x['id'] and v['state']=='Running' for v in vms) for x in inventory.values()):raise ValueError('Source VMs not Running')
            save();event('freeze_started')
            current=ssh('web-01',['sudo','-n','docker','exec','payment-lab-web','cat','/etc/nginx/conf.d/default.conf'])
            (folder/'nginx-before.private.conf').write_text(current+'\n')
            needle='    location /api/ {'
            if current.count(needle)!=1 or 'rebuild write freeze' in current:raise ValueError('Unexpected source Nginx config')
            gated=current.replace(needle,needle+'\n        # rebuild write freeze\n        if ($request_method !~ ^(GET|HEAD|OPTIONS)$) { return 503; }')
            code="import subprocess,sys;subprocess.run(['docker','exec','-i','payment-lab-web','sh','-c','cat > /etc/nginx/conf.d/default.conf'],input=sys.stdin.read(),text=True,check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-t'],check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-s','reload'],check=True)"
            ssh('web-01',['sudo','-n','python3','-c',code],gated+'\n')
            time.sleep(2);freeze_probe();event('writes_frozen_verified')
            # Existing active requests must finish before the final exported snapshot.
            for _ in range(30):
                data=manifest()
                if data['pending_payments']==0 and data['unfinished_attempts']==0:break
                time.sleep(1)
            else:raise RuntimeError('Source is not quiescent')
            before=set((ROOT/'.tools/rebuild').glob('[0-9]*'))
            print('Writes frozen; creating final off-host backup and isolated restore.',flush=True)
            output=command(['python3',str(ROOT/'scripts/prepare-rebuild.py'),'--backup-and-verify'],timeout=480)
            print(output,flush=True)
            added=set((ROOT/'.tools/rebuild').glob('[0-9]*'))-before
            if len(added)!=1:raise ValueError('Expected one final backup directory')
            backup=added.pop();proof=json.loads((ROOT/'evidence/terraform'/('rebuild-preparation-'+backup.name.upper()+'.json')).read_text())
            if not proof['all_passed']:raise RuntimeError('Final backup verification incomplete')
            record['backup_dir']=str(backup);record['backup_sha256']=proof['backup']['sha256'];record['snapshot']=proof['snapshot']
            freeze_probe()
            if not recovery.manifests_equal(record['snapshot'],manifest()):raise RuntimeError('Source changed after backup')
            protected_ok();event('final_backup_restored_and_cutoff_verified',backup_sha256=record['backup_sha256'])
        elif args.phase.startswith('plan-'):
            kind=args.phase[5:]
            if not record.get('backup_dir'):raise ValueError('Verified final backup required')
            protected_ok()
            path=ROOT/'terraform/instances.tf';text=path.read_text()
            if kind=='destroy':
                freeze_probe()
                if not recovery.manifests_equal(record['snapshot'],manifest()):raise RuntimeError('Cutoff changed')
                if 'prevent_destroy = true' not in text:raise ValueError('Unexpected lifecycle state')
                path.write_text(text.replace('prevent_destroy = true','prevent_destroy = false'))
            else:
                if not record.get('destroy_complete'):raise ValueError('Destroy must finish before create')
                for target in record['old_targets'].values():
                    if api('listVirtualMachines',id=target['id'],state='Destroyed').get('virtualmachine'):raise ValueError('Old Destroyed VM still exists; reclaim reviewed disks first')
                accounts=api('listAccounts').get('account',[])
                required=dict(vmavailable=4,cpuavailable=5,memoryavailable=10240,primarystorageavailable=80,volumeavailable=4)
                if len(accounts)!=1 or any(int(accounts[0][k])<v for k,v in required.items()):raise ValueError('Recreate quota unavailable')
                record['recreate_quota']={k:accounts[0][k] for k in required}
                path.write_text(text.replace('prevent_destroy = false','prevent_destroy = true'))
                variables=ROOT/'terraform/variables.tf';value=variables.read_text()
                if value.count('= "ssh1"')!=4:raise ValueError('Unexpected instance generation defaults')
                variables.write_text(value.replace('= "ssh1"','= "rebuild1"'))
            plan=folder/(kind+'.tfplan')
            receipt=terraform(['plan','-input=false','-no-color','-out='+str(plan),*(['-destroy'] if kind=='destroy' else [])])
            details=json.loads(subprocess.check_output(['terraform','-chdir='+str(ROOT/'terraform'),'show','-json',str(plan)],env=tf_env(),text=True))
            validation=load('review',ROOT/'scripts/plan-rebuild.py')
            actions=validation.validate_actions(details,'delete' if kind=='destroy' else 'create')
            for change in details['resource_changes']:
                if change.get('mode','managed')!='managed':continue
                role=change['index'];item=change['change']['before' if kind=='destroy' else 'after'];old=record['old_targets'][role]
                if kind=='destroy' and item['id']!=old['id']:raise ValueError('Destroy ID mismatch')
                if (item['network_id'],item['template'],item['service_offering'],item['root_disk_size'])!=(old['network_id'],old['template'],old['service_offering'],old['root_disk_size']):raise ValueError('Sizing/network/template drift')
                if kind=='create' and item['name']!='payment-lab-'+role+'-rebuild1':raise ValueError('Create generation mismatch')
            record[kind+'_plan']=dict(path=str(plan),sha256=prep.digest(plan),actions=actions,receipt=receipt)
            event(kind+'_plan_verified',actions=actions)
        elif args.phase.startswith('apply-'):
            kind=args.phase[6:];plan=record[kind+'_plan'];protected_ok()
            if prep.digest(plan['path'])!=plan['sha256']:raise ValueError('Saved plan changed')
            if record.get(kind+'_apply_submitted'):raise ValueError('Apply already submitted; inspect state before retry')
            if kind=='destroy':
                freeze_probe()
                if not recovery.manifests_equal(record['snapshot'],manifest()):raise ValueError('Final cutoff changed')
            event(kind+'_apply_submitted',plan_sha256=plan['sha256']);record[kind+'_apply_submitted']=True;save()
            receipt=terraform(['apply','-input=false','-no-color',plan['path']])
            record[kind+'_complete']=True;record[kind+'_receipt']=receipt;save();protected_ok();event(kind+'_apply_completed')
            if kind=='create':
                state=json.loads((ROOT/'terraform/terraform.tfstate').read_text())
                current={i['index_key']:i['attributes'] for r in state['resources'] if r.get('mode')=='managed' and r['type']=='cloudstack_instance' for i in r['instances']}
                if set(current)!=prep.ROLES:raise ValueError('Expected four new VMs')
                oldids={x['id'] for x in record['old_targets'].values()}
                if any(x['id'] in oldids for x in current.values()):raise ValueError('Expected all new VM IDs')
                new={role:dict(id=x['id'],ip=x['ip_address'],ssh_user='ubuntu',ssh_auth='unverified',host_key_alias='payment-lab-'+role+'-rebuild1') for role,x in current.items()}
                (ROOT/'.tools/terraform/instances.private.json').write_text(json.dumps(new,indent=2)+'\n')
                event('new_inventory_saved_all_four_ids_changed')
        elif args.phase=='ssh':
            if not record.get('create_complete'):raise ValueError('Create not complete')
            preflight={};reports={}
            for role in ['web-01','app-01','app-02','db-01']:
                code="import json,os,platform,subprocess;print(json.dumps(dict(hostname=platform.node(),arch=platform.machine(),source=os.environ['SSH_CONNECTION'].split()[0],sudo=subprocess.check_output(['sudo','-n','id','-u'],text=True).strip(),cloud=subprocess.run(['cloud-init','status','--wait'],capture_output=True,text=True,timeout=45).returncode)))"
                # TOFU only for an unused role/generation alias; changed keys still rejected.
                value=None
                for _ in range(8):
                    try:value=json.loads(ssh(role,['python3','-c',code],timeout=60,accept_new=True));break
                    except RuntimeError:time.sleep(5)
                if not value or value['hostname']!=role or value['arch']!='x86_64' or value['sudo']!='0' or value['cloud']!=0:raise RuntimeError('New VM SSH/cloud-init verification failed')
                inventory[role]['ssh_auth']='publickey';preflight[role]=dict(source=value['source'])
                reports[role]=dict(authenticated=True,hostname=role,architecture=value['arch'],cloud_init_done=True,sudo_root=True,
                    host_key_policy='TOFU on unused rebuild1 alias; changed keys rejected; console fingerprint not independently verified')
                ssh(role,['true'])
            (ROOT/'.tools/terraform/instances.private.json').write_text(json.dumps(inventory,indent=2)+'\n')
            (ROOT/'.tools/terraform/setup-preflight.private.json').write_text(json.dumps(preflight,indent=2)+'\n')
            record['ssh']=reports;event('all_new_vms_ssh_verified')
    except Exception as error:
        event(args.phase+'_failed',error_type=type(error).__name__)
        # A failed destroy plan must not leave deletion protection disabled.
        if args.phase=='plan-destroy' and not record.get('destroy_plan'):
            path=ROOT/'terraform/instances.tf';path.write_text(path.read_text().replace('prevent_destroy = false','prevent_destroy = true'))
        raise
    finally:
        save();log.close()
        public={k:record[k] for k in ['started_at_utc','approved_scope','timeline']}
        public.update(phase=args.phase,phase_finished_at_utc=recovery.utc(),backup_sha256=record.get('backup_sha256'),
            destroy_complete=record.get('destroy_complete',False),create_complete=record.get('create_complete',False),
            ssh=record.get('ssh'),recreate_quota=record.get('recreate_quota'))
        (ROOT/'evidence/terraform'/('rebuild-progress-'+stamp+'-'+args.phase+'.json')).write_text(json.dumps(public,indent=2)+'\n')


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Rebuild phase stopped: '+type(error).__name__+'; inspect private logs/state before retry') from None
