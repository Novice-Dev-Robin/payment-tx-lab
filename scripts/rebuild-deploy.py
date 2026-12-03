#!/usr/bin/env python3
"""Install and restore the approved NEW rebuild VMs from off-host artifacts.

Preserves existing data: DB restore refuses a nonempty DB; role setup refuses
prepared guests; app/web deployment refuses existing containers. No reset API.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import tarfile
import time

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase',choices=['prepare','db','restore','apps','web'])
    parser.add_argument('--role',choices=['web-01','app-01','app-02','db-01'])
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if not args.execute or ((args.phase=='prepare')!=(args.role is not None)):parser.error('Require --execute; --role only for prepare')
    os.umask(0o077)
    active=ROOT/'.tools/rebuild/active.private.json';record=json.loads(active.read_text());folder=Path(record['directory'])
    if not record.get('create_complete') or not record.get('ssh'):raise ValueError('All new VMs must pass SSH before setup')
    inv=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    old_ids={x['id'] for x in record['old_targets'].values()}
    if any(x['id'] in old_ids or x['ssh_auth']!='publickey' for x in inv.values()):raise ValueError('Require verified new VM identities')
    state=json.loads((ROOT/'terraform/terraform.tfstate').read_text())
    ids={i['attributes']['id'] for r in state['resources'] if r.get('mode')=='managed' and r['type']=='cloudstack_instance' for i in r['instances']}
    if ids!={x['id'] for x in inv.values()}:raise ValueError('Terraform identity drift')
    backup=Path(record['backup_dir'])
    secrets_path=Path.home()/'.config/payment-lab/deployment-secrets.json'
    values=json.loads(secrets_path.read_text())
    if values['db_instance_id'] not in (record['old_targets']['db-01']['id'],inv['db-01']['id']):raise ValueError('Secrets belong to an unrelated DB')
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('Require SSH key mode 600')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    log=(folder/('deploy-'+args.phase+'-'+(args.role or 'all')+'-'+stamp+'.private.log')).open('x')
    evidence={};complete=False

    def save():active.write_text(json.dumps(record,indent=2)+'\n')
    def event(name,**fields):
        record['timeline'].append(dict(event=name,at_utc=datetime.now(timezone.utc).isoformat(),**fields));save()
    def command(command,source=None,timeout=180):
        result=subprocess.run(command,input=source,text=True,capture_output=True,timeout=timeout)
        log.write(shlex.join(command)+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('Command failed; inspect private deployment log')
        return result.stdout.strip()
    def options(role):
        return ['-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
                '-o','HostKeyAlias='+inv[role]['host_key_alias'],'-i',str(key)]
    def remote(role,command_args,source=None,timeout=180):
        return command(['ssh',*options(role),'ubuntu@'+inv[role]['ip'],shlex.join(command_args)],source,timeout)
    def sha(path):
        with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
    def upload(role,path,target):
        command(['scp','-q',*options(role),str(path),'ubuntu@'+inv[role]['ip']+':'+target])
        if remote(role,['sha256sum',target]).split()[0]!=sha(path):raise RuntimeError('SCP hash mismatch')
        return sha(path)
    def write(role,target,text,mode='600'):
        code="from pathlib import Path;import sys;p=Path(sys.argv[1]);p.parent.mkdir(parents=True,exist_ok=True);f=p.open('x');f.write(sys.stdin.read());f.close();p.chmod(int(sys.argv[2],8))"
        remote(role,['sudo','-n','python3','-c',code,target,mode],text)
        if remote(role,['sudo','-n','sha256sum',target]).split()[0]!=hashlib.sha256(text.encode()).hexdigest():raise RuntimeError('Config transfer hash mismatch')
    def private_env(path):return dict(line.split('=',1) for line in path.read_text().splitlines() if line and not line.startswith('#'))
    def sql(statement):
        return remote('db-01',['sudo','-n','docker','exec','-i','--user','postgres','payment-lab-db','psql','-X','-q','-At','-U','postgres','-d','payment_lab_test','-v','ON_ERROR_STOP=1'],statement)
    def recovery_module():
        s=importlib.util.spec_from_file_location('rec',ROOT/'scripts/db-recovery.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
    def source_matches():
        r=recovery_module();current=json.loads(sql(r.manifest_sql()))
        if not r.manifests_equal(record['snapshot'],current):raise RuntimeError('Restored snapshot changed before traffic opened')
        return current
    def image(role,archive,image_id,expected_sha,tag):
        if sha(archive)!=expected_sha:raise RuntimeError('Local artifact changed')
        target='/home/ubuntu/'+archive.name
        upload(role,archive,target)
        remote(role,['sudo','-n','docker','load','-i',target],timeout=180)
        actual=remote(role,['sudo','-n','docker','image','inspect',image_id,'--format','{{.Id}} {{.Os}}/{{.Architecture}}'])
        if actual!=image_id+' linux/amd64':raise RuntimeError('Loaded image ID/architecture mismatch')
        # Archives may retain :s2 rather than :local. The immutable ID is authoritative.
        remote(role,['sudo','-n','docker','tag',image_id,tag])

    try:
        if args.phase=='prepare':
            role=args.role
            if role in record.get('prepared',{}):raise ValueError('Role already prepared; do not overwrite')
            expected=json.loads((ROOT/'.tools/terraform/setup-preflight.private.json').read_text())[role]['source']
            source=remote(role,['python3','-c',"import os;print(os.environ['SSH_CONNECTION'].split()[0])"])
            if source!=expected:raise ValueError('SSH management source changed')
            if remote(role,['hostname'])!=role:raise ValueError('VM hostname mismatch')
            cache=ROOT/'.tools/package-cache.tar'
            if cache.exists():
                with tarfile.open(cache) as archive:
                    if not archive.getmembers() or any(not x.isfile() or '/' in x.name or not x.name.endswith('.deb') for x in archive):raise ValueError('Unexpected package cache contents')
                upload(role,cache,'/home/ubuntu/payment-lab-package-cache.tar')
                remote(role,['sudo','-n','tar','--no-same-owner','-xf','/home/ubuntu/payment-lab-package-cache.tar','-C','/var/cache/apt/archives'])
            target='/home/ubuntu/payment-lab-prepare-vm.sh';upload(role,ROOT/'scripts/prepare-vm.sh',target)
            peers=[inv['web-01']['ip']] if role.startswith('app') else [inv[x]['ip'] for x in ('app-01','app-02')] if role=='db-01' else []
            print(role+': installing Docker and exact source firewall rules.',flush=True)
            remote(role,['sudo','-n','bash',target,role.split('-')[0],source+'/32',*peers],timeout=900)
            if remote(role,['sudo','-n','id','-u'])!='0':raise RuntimeError('Fresh SSH failed')
            ufw=remote(role,['sudo','-n','ufw','status','verbose'])
            if 'Status: active' not in ufw or remote(role,['systemctl','is-active','payment-lab-ufw-rollback.timer'])!='active':raise RuntimeError('Firewall/timer check failed')
            remote(role,['sudo','-n','systemctl','stop','payment-lab-ufw-rollback.timer'])
            packages=remote(role,['cat','/var/lib/payment-lab/packages.tsv'])
            version=remote(role,['sudo','-n','docker','version','--format','{{.Server.Version}}'])
            record.setdefault('prepared',{})[role]=dict(docker_version=version,script_sha256=sha(ROOT/'scripts/prepare-vm.sh'))
            evidence=dict(role=role,docker_version=version,packages=packages,fresh_ssh_verified=True,firewall_active=True,rollback_timer_cancelled=True)
            event(role+'_docker_firewall_ready')
        elif args.phase=='db':
            if set(record.get('prepared',{}))!=set(inv):raise ValueError('Prepare all four VMs first')
            if remote('db-01',['sudo','-n','docker','ps','-aq']) or remote('db-01',['sudo','-n','docker','volume','ls','-q']):raise ValueError('New DB is not empty')
            # Preserve the same role passwords but bind the private metadata to verified new ID.
            if values['db_instance_id']!=inv['db-01']['id']:
                values['previous_db_instance_id']=values['db_instance_id'];values['db_instance_id']=inv['db-01']['id']
                values['rebound_at_utc']=datetime.now(timezone.utc).isoformat()
                secrets_path.write_text(json.dumps(values,indent=2)+'\n');secrets_path.chmod(0o600)
            for name in ['scripts/setup-db.sh','config/postgres/entrypoint.sh','config/postgres/init-roles.sh','config/postgres/pg_hba.conf.template']:
                write('db-01','/opt/payment-lab/db-setup/'+name,(ROOT/name).read_text(),'644')
            write('db-01','/etc/payment-lab/db.env',''.join(k+'='+values[k]+'\n' for k in ['POSTGRES_PASSWORD','MIGRATOR_DB_PASSWORD','APP_DB_PASSWORD']))
            remote('db-01',['sudo','-n','bash','/opt/payment-lab/db-setup/scripts/setup-db.sh','/etc/payment-lab/db.env',inv['db-01']['ip'],inv['app-01']['ip'],inv['app-02']['ip']],timeout=600)
            for _ in range(45):
                value=json.loads(remote('db-01',['sudo','-n','docker','inspect','payment-lab-db','--format','{{json .State}}']))
                if not value['Running']:raise RuntimeError('DB stopped; do not reinitialize volume')
                if value.get('Health',{}).get('Status')=='healthy':break
                time.sleep(2)
            else:raise RuntimeError('DB readiness timeout')
            record['db_initialized']=True;evidence=dict(healthy=True,new_volume=True,roles_initialized=True,flyway_not_executed=True)
            event('new_db_initialized_empty')
        elif args.phase=='restore':
            if not record.get('db_initialized'):raise ValueError('DB initialization required')
            if sha(backup/'database.dump')!=record['backup_sha256']:raise ValueError('Final backup hash mismatch')
            base='/home/ubuntu/payment-lab-rebuild-restore'
            remote('db-01',['install','-d','-m','700',base])
            for name in ['database.dump','manifest.json']:upload('db-01',backup/name,base+'/'+name)
            for name in ['db-recovery.py','restore-empty-db.py']:write('db-01','/opt/payment-lab/recovery/'+name,(ROOT/'scripts'/name).read_text())
            cid=remote('db-01',['sudo','-n','docker','inspect','payment-lab-db','--format','{{.Id}}'])
            result=json.loads(remote('db-01',['sudo','-n','python3','/opt/payment-lab/recovery/restore-empty-db.py',
                '--archive',base+'/database.dump','--manifest',base+'/manifest.json','--output','/var/backups/payment-lab/rebuilt-primary',
                '--expected-hostname','db-01','--expected-container-id',cid],timeout=240))
            source_matches();record['db_restored']=True;evidence=result;event('new_primary_snapshot_restored_and_verified')
        elif args.phase=='apps':
            if not record.get('db_restored'):raise ValueError('Restore before app startup')
            source_matches();meta=json.loads((backup/'app-deployed.private.json').read_text());results={}
            for role in ['app-01','app-02']:
                if remote(role,['sudo','-n','docker','ps','-aq']):raise ValueError('Existing app container')
                reference=meta['instances'][role]
                image(role,ROOT/'.tools/images/payment-lab-back-s2.tar',reference['image_id'],reference['archive_sha256'],'payment-lab-back:local')
                env=private_env(backup/role/'app.env.private')
                env['DB_URL']='jdbc:postgresql://'+inv['db-01']['ip']+':5432/payment_lab_test'
                env['LAB_ADMIN_ADDRESSES']=inv['web-01']['ip']
                if env['DB_USER']!='payment_lab_app' or env['DB_MIGRATION_ENABLED']!='false' or env['DB_PASSWORD']!=values['APP_DB_PASSWORD']:raise ValueError('Unexpected runtime config')
                write(role,'/etc/payment-lab/app.env',''.join(k+'='+v+'\n' for k,v in env.items()))
                if role=='app-01':
                    migration=private_env(backup/role/'migration.env.private')
                    migration['DB_URL']=env['DB_URL'];migration['PGHOST']=inv['db-01']['ip']
                    write(role,'/etc/payment-lab/migration.env',''.join(k+'='+v+'\n' for k,v in migration.items()))
                write(role,'/opt/payment-lab/deploy-app.sh',(ROOT/'scripts/deploy-app.sh').read_text(),'644')
                remote(role,['sudo','-n','bash','/opt/payment-lab/deploy-app.sh','/etc/payment-lab/app.env',role])
                check="import json,urllib.request;print(json.dumps(json.load(urllib.request.urlopen('http://127.0.0.1:8080/api/health/ready',timeout=5))))"
                for _ in range(45):
                    try:
                        if json.loads(remote(role,['python3','-c',check]))['status']=='UP':break
                    except RuntimeError:pass
                    time.sleep(2)
                else:raise RuntimeError('App readiness timeout')
                results[role]=dict(image_id=reference['image_id'],archive_sha256=reference['archive_sha256'],readiness_up=True,db_migration_enabled=False)
                event(role+'_latest_app_ready')
            source_matches()
            (ROOT/'.tools/terraform/app-deployed.private.json').write_text(json.dumps(dict(completed_at_utc=datetime.now(timezone.utc).isoformat(),instances=results),indent=2)+'\n')
            record['apps_deployed']=True;evidence=dict(instances=results,snapshot_unchanged=True)
        elif args.phase=='web':
            if not record.get('apps_deployed'):raise ValueError('Both apps must be ready')
            role='web-01';reference=json.loads((backup/'web-deployed.private.json').read_text())
            if remote(role,['sudo','-n','docker','ps','-aq']):raise ValueError('Existing web container')
            management=json.loads((ROOT/'.tools/terraform/setup-preflight.private.json').read_text())[role]['source']
            # Keep external HTTP closed until the newly started web has its write gate.
            remote(role,['sudo','-n','ufw','delete','allow','from',management+'/32','to','any','port','80','proto','tcp'])
            image(role,ROOT/'.tools/images/payment-lab-web-s1.tar',reference['image_id'],reference['archive_sha256'],'payment-lab-web:local')
            env='APP_UPSTREAM_1='+inv['app-01']['ip']+':8080\nAPP_UPSTREAM_2='+inv['app-02']['ip']+':8080\n'
            write(role,'/etc/payment-lab/web.env',env)
            write(role,'/opt/payment-lab/deploy-web.sh',(ROOT/'scripts/deploy-web.sh').read_text(),'644')
            remote(role,['sudo','-n','bash','/opt/payment-lab/deploy-web.sh','/etc/payment-lab/web.env'])
            code="import subprocess;v=subprocess.check_output(['docker','exec','payment-lab-web','cat','/etc/nginx/conf.d/default.conf'],text=True);assert v.count('    location /api/ {')==1;v=v.replace('    location /api/ {','    location /api/ {\\n        # rebuild write freeze\\n        if ($request_method !~ ^(GET|HEAD|OPTIONS)$) { return 503; }');subprocess.run(['docker','exec','-i','payment-lab-web','sh','-c','cat > /etc/nginx/conf.d/default.conf'],input=v,text=True,check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-t'],check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-s','reload'],check=True)"
            remote(role,['sudo','-n','python3','-c',code]);time.sleep(1)
            remote(role,['sudo','-n','ufw','allow','from',management+'/32','to','any','port','80','proto','tcp'])
            source_matches();record['web_deployed_with_write_gate']=True
            (ROOT/'.tools/terraform/web-deployed.private.json').write_text(json.dumps(dict(completed_at_utc=datetime.now(timezone.utc).isoformat(),image_id=reference['image_id'],archive_sha256=reference['archive_sha256'],nginx_syntax_valid=True),indent=2)+'\n')
            evidence=dict(image_id=reference['image_id'],archive_sha256=reference['archive_sha256'],write_gate_enabled=True,snapshot_unchanged=True)
            event('new_web_ready_with_write_gate')
        complete=True
    except Exception as error:event('deploy_'+args.phase+'_failed',error_type=type(error).__name__);raise
    finally:
        save();log.close()
        evidence.update(phase=args.phase,role=args.role,completed_at_utc=datetime.now(timezone.utc).isoformat(),
            phase_complete=complete)
        path=ROOT/'evidence/terraform'/('rebuild-deploy-'+args.phase+'-'+(args.role or 'all')+'-'+stamp+'.json')
        path.write_text(json.dumps(evidence,indent=2)+'\n');print(json.dumps(dict(evidence=str(path.relative_to(ROOT)),**evidence)),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Rebuild deployment stopped: '+type(error).__name__+'; inspect private deployment log') from None
