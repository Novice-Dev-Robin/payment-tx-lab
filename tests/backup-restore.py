#!/usr/bin/env python3
"""VPN drill: two 1-won source markers, off-host backup, isolated restore/app probe.

No source stop/reset/drop. Recovery containers are stopped and all data retained.
Requires .tools/terraform/instances.private.json and the verified external SSH key.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shlex
import stat
import shutil
import subprocess
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('recovery',ROOT/'scripts/db-recovery.py')
recovery=importlib.util.module_from_spec(spec);spec.loader.exec_module(recovery)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',help='UTC stamp of a failed drill; reuse markers and backup without source POSTs')
    args=parser.parse_args()
    os.umask(0o077)
    inventory=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600: raise RuntimeError('Require SSH key mode 600')
    revision=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    stamp=args.resume or revision
    if not recovery.re.fullmatch('[0-9]{8}T[0-9]{6}Z',stamp): raise ValueError('Invalid drill stamp')
    run_id=stamp.lower()
    local=ROOT/'.tools/backups'/run_id
    if args.resume:
        prior_path=ROOT/'evidence/backup-restore'/('drill-'+stamp+'.json')
        prior=json.loads(prior_path.read_text())
        if prior['all_passed']: raise RuntimeError('Do not resume a successful drill')
        shutil.copyfile(prior_path,prior_path.with_name('drill-'+stamp+'-failed-'+revision+'.json'))
        timeline=prior['timeline']
    else:
        local.mkdir(mode=0o700,parents=True,exist_ok=False)
        timeline=[]
    log=(local/'execution.private.log').open('a' if args.resume else 'x')

    def event(name, **values):
        timeline.append(dict(event=name,observed_at_utc=recovery.utc(),**values))

    def options(role):
        entry=inventory[role]
        if entry['ssh_auth']!='publickey': raise RuntimeError('Require verified key authentication')
        opts=['-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes',
              '-o','ConnectTimeout=8','-i',str(key)]
        if entry.get('host_key_alias'): opts+=['-o','HostKeyAlias='+entry['host_key_alias']]
        return opts

    def command(args, source=None, timeout=180):
        result=subprocess.run(args,input=source,text=True,capture_output=True,timeout=timeout)
        log.write(shlex.join(args)+'\n'+result.stdout+'\n'+result.stderr+'\n'); log.flush()
        if result.returncode: raise RuntimeError('Command failed; inspect private execution log')
        return result.stdout.strip()

    def remote(role,args,source=None,timeout=180):
        return command(['ssh',*options(role),'ubuntu@'+inventory[role]['ip'],shlex.join(args)],source,timeout)

    def upload(source,target):
        command(['scp','-q',*options('db-01'),str(source),'ubuntu@'+inventory['db-01']['ip']+':'+target])
        digest=hashlib.sha256(Path(source).read_bytes()).hexdigest()
        if remote('db-01',['sha256sum',target]).split()[0]!=digest: raise RuntimeError('Upload SHA-256 mismatch')
        return digest

    def sql(statement):
        return remote('db-01',['sudo','-n',*recovery.psql_args(recovery.SOURCE)],statement)

    def clock():
        return sql('SELECT clock_timestamp();')

    def get_manifest():
        return json.loads(sql(recovery.manifest_sql()))

    base='http://'+inventory['web-01']['ip']

    def api(path,payload=None,request_key=None):
        request=urllib.request.Request(base+'/api'+path,data=json.dumps(payload).encode() if payload else None,
            headers={'Content-Type':'application/json',**({'Idempotency-Key':request_key} if request_key else {})})
        with urllib.request.urlopen(request,timeout=20) as response:
            result=json.loads(response.read())
            if path=='/payments' and response.headers.get('X-Lab-Entry-Proxy')!='nginx':
                raise RuntimeError('Marker must pass through actual web entry')
            return result

    def marker(label,wallets):
        request_key='backup_'+label+'_'+uuid.uuid4().hex
        result=api('/payments',dict(buyerWalletId=wallets['BUYER']['id'],merchantWalletId=wallets['MERCHANT']['id'],
                                   amount=1,faultMode='NONE'),request_key)
        if result['payment']['status']!='SUCCEEDED' or result['confirmation']!='CONFIRMED':
            raise RuntimeError('Source marker not confirmed; do not automatically re-POST')
        value=dict(request_key=request_key,payment_id=result['payment']['id'],amount=1,
                   payment_completed_at=result['payment']['completedAt'],acknowledgement_observed_at=clock())
        event(label+'_marker_confirmed',**value)
        return value

    report_path=ROOT/'evidence/backup-restore'/('drill-'+stamp+'.json')
    report_path.parent.mkdir(parents=True,exist_ok=True)
    # Immutable, trial-specific target paths. No backup or target reuse.
    server='/var/backups/payment-lab/'+run_id
    install='/opt/payment-lab/recovery/'+run_id+'/'+revision.lower()
    export='/home/ubuntu/payment-lab-backup-'+run_id
    try:
        event('preflight_started',rpo_goal_seconds=300,rto_goal_seconds=900)
        preflight=json.loads(remote('db-01',['sudo','-n','python3','-c',
            "import json,shutil;from pathlib import Path;m=dict((x.split(':')[0],int(x.split()[1])) for x in Path('/proc/meminfo').read_text().splitlines() if x.startswith(('MemTotal:','MemAvailable:')));print(json.dumps({'available_memory_kib':m['MemAvailable'],'free_disk_bytes':shutil.disk_usage('/').free,'role':Path('/etc/payment-lab-role').read_text().strip()}))"]))
        if preflight['role']!='db' or preflight['available_memory_kib']<1600000 or preflight['free_disk_bytes']<2*1024**3:
            raise RuntimeError('Not enough isolated recovery headroom')
        initial=get_manifest(); recovery.check_manifest(initial)
        dashboard=api('/dashboard')
        wallets={w['role']:w for w in dashboard['wallets']}
        if not dashboard['validation']['valid'] or wallets['BUYER']['balance']<2:
            raise RuntimeError('Require valid dataset and at least 2 virtual won')
        # Install exact revision without overwriting existing server scripts.
        files={}
        for name in ['db-recovery.py','backup-db.sh','restore-db.sh']:
            content=(ROOT/'scripts'/name).read_text()
            remote('db-01',['sudo','-n','python3','-c',
                "from pathlib import Path;import sys;p=Path(sys.argv[1]);p.parent.mkdir(parents=True,exist_ok=True);f=p.open('x');f.write(sys.stdin.read());f.close();p.chmod(0o644)",install+'/'+name],content)
            digest=hashlib.sha256(content.encode()).hexdigest()
            if remote('db-01',['sudo','-n','sha256sum',install+'/'+name]).split()[0]!=digest:
                raise RuntimeError('Installed script SHA-256 mismatch')
            files['scripts/'+name]=digest
        backend=json.loads(command(['docker','image','inspect','payment-lab-back:local']))[0]['Id']
        source_images={}
        for role in ['app-01','app-02']:
            source_images[role]=remote(role,['sudo','-n','docker','inspect','payment-lab-app','--format','{{.Image}}'])
            if source_images[role]!=backend: raise RuntimeError('Backend artifact must match both deployed apps')
        backend_tar=ROOT/'.tools/images/payment-lab-back.tar'
        upload(backend_tar,'/home/ubuntu/payment-lab-recovery-back-'+run_id+'.tar')
        remote('db-01',['sudo','-n','docker','load','-i','/home/ubuntu/payment-lab-recovery-back-'+run_id+'.tar'])
        if remote('db-01',['sudo','-n','docker','image','inspect','payment-lab-back:local','--format','{{.Id}}'])!=backend:
            raise RuntimeError('Recovery backend image mismatch')
        event('recovery_assets_prepositioned')
        if args.resume:
            before=next(e for e in timeline if e['event']=='before_marker_confirmed')
            after=next(e for e in timeline if e['event']=='after_marker_confirmed')
            event('resume_without_new_source_payments',revision=revision)
        else:
            before=marker('before',wallets)
            event('backup_started')
            backup=json.loads(remote('db-01',['sudo','-n','bash',install+'/backup-db.sh','--output',server+'/backup']))
            event('backup_completed',sha256=backup['sha256'],bytes=backup['bytes'])
            # Export only dump + nonsecret manifest as ubuntu:600 for SCP download.
            remote('db-01',['sudo','-n','install','-d','-m','700','-o','ubuntu',export])
            for name in ['database.dump','manifest.json']:
                remote('db-01',['sudo','-n','install','-m','600','-o','ubuntu',server+'/backup/'+name,export+'/'+name])
                command(['scp','-q',*options('db-01'),'ubuntu@'+inventory['db-01']['ip']+':'+export+'/'+name,str(local/name)])
                (local/name).chmod(0o600)
        manifest=json.loads((local/'manifest.json').read_text())
        if hashlib.sha256((local/'database.dump').read_bytes()).hexdigest()!=manifest['sha256']:
            raise RuntimeError('Off-host backup SHA-256 mismatch')
        event('off_host_backup_verified',sha256=manifest['sha256'])
        if not args.resume: after=marker('after',wallets)
        source_before_restore=get_manifest(); recovery.check_manifest(source_before_restore)
        # Detect unrelated concurrent writes rather than misreporting a clean cutoff.
        for table in ['payments','transfers','payment_attempts']:
            if source_before_restore['tables'][table]['rows']!=manifest['data']['tables'][table]['rows']+1:
                raise RuntimeError('Concurrent source writes detected; keep backup, rerun in a controlled window')
        simulated_failure=next(e['database_clock'] for e in timeline if e['event']=='simulated_recovery_start') if args.resume else clock()
        if not args.resume: event('simulated_recovery_start',database_clock=simulated_failure,source_service_stopped=False)
        recovery_tick=time.monotonic()
        # Recovery actually consumes the Mac copy, uploaded under a DIFFERENT name.
        upload(local/'database.dump',export+'/restore-from-mac.dump')
        upload(local/'manifest.json',export+'/restore-from-mac.manifest.json')
        event('mac_backup_return_transfer_verified')
        result=json.loads(remote('db-01',['sudo','-n','bash',install+'/restore-db.sh',
            '--archive',export+'/restore-from-mac.dump','--manifest',export+'/restore-from-mac.manifest.json',
            '--output',server+'/recovery-'+revision.lower(),'--run-id',run_id+('r'+revision[-5:-1] if args.resume else ''),'--backend-image',backend,
            '--before-key',before['request_key'],'--after-key',after['request_key']],timeout=240))
        latest_attempt_seconds=time.monotonic()-recovery_tick
        recovery_with_transfer=datetime.fromisoformat(clock()).timestamp()-datetime.fromisoformat(simulated_failure).timestamp()
        event('restore_application_payment_and_cleanup_completed')
        final_source=get_manifest(); recovery.check_manifest(final_source)
        if final_source!=source_before_restore: raise RuntimeError('Source changed during isolated recovery; inspect private log')
        if not api('/dashboard')['validation']['valid']: raise RuntimeError('Original service is not valid')
        for role,image in source_images.items():
            if remote(role,['sudo','-n','docker','inspect','payment-lab-app','--format','{{.Image}} {{.State.Running}}'])!=image+' true':
                raise RuntimeError('Original app state changed')
        stopped={}
        for name in [result['db_container'],result['app_container']]:
            stopped[name]=remote('db-01',['sudo','-n','docker','inspect',name,'--format','{{.State.Running}}'])=='false'
        if not all(stopped.values()): raise RuntimeError('Temporary containers must be stopped')
        epoch=lambda value:datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
        rpo_ack=epoch(simulated_failure)-epoch(before['acknowledgement_observed_at'])
        # completed_at is SQL observation BEFORE commit; acknowledgement is AFTER.
        rpo_upper=epoch(simulated_failure)-epoch(before['payment_completed_at'])
        snapshot_age=epoch(simulated_failure)-epoch(manifest['snapshot_observed_at'])
        report=dict(completed_at_utc=recovery.utc(),all_passed=True,
            scope='simulated logical data loss; isolated same-VM DB and backend; original service kept running; no VM rebuild',
            goals=dict(rpo_seconds=300,rto_seconds=900),timeline=timeline,preflight=preflight,
            script_sha256=files,backup={k:v for k,v in manifest.items() if k!='data'},
            backup_relative_local_path=str((local/'database.dump').relative_to(ROOT)),
            backup_local_mode=oct(stat.S_IMODE((local/'database.dump').stat().st_mode)),
            backup_returned_from_mac_and_sha256_verified=True,source_before_backup=manifest['data'],
            known_payments=dict(before=before,after=after),source_after_markers=source_before_restore,
            recovery=result,
            metrics=dict(rpo_ack_observation_seconds=rpo_ack,rpo_commit_time_bound_seconds=[rpo_ack,rpo_upper],
                         snapshot_age_at_simulated_failure_seconds=snapshot_age,
                         exact_commit_timestamp_collected=False,
                         rto_conservative_seconds=recovery_with_transfer,
                         latest_attempt_including_transfer_seconds=latest_attempt_seconds,
                         failed_attempt_and_repair_time_included=bool(args.resume),
                         rto_scope='start before Mac return transfer through restore, app readiness, validation, confirmed payment and container stop; no infrastructure recreation',
                         lost_confirmed_payments_in_restored_snapshot=1,lost_amount_in_virtual_won=1,
                         rpo_goal_met_by_upper_bound=rpo_upper<=300,rto_goal_met=recovery_with_transfer<=900),
            source_database_not_deleted_or_stopped=True,source_unchanged_during_recovery=True,
            temporary_containers_stopped=stopped,recovery_volume_and_private_files_preserved=True,
            remaining=['scheduled backup cadence','actual DB/VM outage and infrastructure-inclusive recovery'])
        report_path.write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(dict(evidence=str(report_path.relative_to(ROOT)),all_passed=True,
            backup_bytes=manifest['bytes'],sha256=manifest['sha256'],rpo_seconds_bound=[rpo_ack,rpo_upper],
            rto_conservative_seconds=recovery_with_transfer,lost_payments=1,source_preserved=True)))
    except Exception:
        report_path.write_text(json.dumps(dict(completed_at_utc=recovery.utc(),all_passed=False,
            timeline=timeline,error='Inspect ignored backup execution log; source not automatically reset; do not blindly rerun writes'),indent=2)+'\n')
        raise
    finally:
        log.close()


if __name__=='__main__': main()
