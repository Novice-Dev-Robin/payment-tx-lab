#!/usr/bin/env python3
"""Observe real calendar invocations; optional off-host copy and isolated restore.

No manual service start, source writes/stops/resets, cleanup of existing backups,
automatic Mac scheduling, or changes to infrastructure/firewalls.
"""
import argparse
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import time
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restore-check',action='store_true')
    parser.add_argument('--minimum-runs',type=int,default=2)
    args=parser.parse_args()
    if not 1<=args.minimum_runs<=3:parser.error('Minimum runs must be 1..3')
    os.umask(0o077)
    inv=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    installs=sorted((ROOT/'.tools/scheduled-backup').glob('*/deployment.private.json'))
    if not installs:raise ValueError('Schedule not installed')
    deployment=json.loads(installs[-1].read_text())
    if deployment['db_id']!=inv['db-01']['id']:raise ValueError('Schedule metadata belongs to an old VM')
    revision=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');run_id=revision.lower()
    local=ROOT/'.tools/scheduled-backup'/('verification-'+run_id);local.mkdir(mode=0o700)
    log=(local/'execution.private.log').open('x')
    spec=importlib.util.spec_from_file_location('r',ROOT/'scripts/db-recovery.py');r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('Require key mode 600')
    report=dict(started_at_utc=r.utc(),all_passed=False,minimum_runs=args.minimum_runs,
                source_payments_submitted=False,source_stopped_or_reset=False,manual_service_start=False,
                external_copy_automated=False,scheduled_interval_seconds=120,keep_successful=30)
    evidence=ROOT/'evidence/backup-restore'/('scheduled-verification-'+revision+'.json')

    def options(role):
        if inv[role]['ssh_auth']!='publickey':raise ValueError('Require verified SSH auth')
        return ['-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
                '-o','HostKeyAlias='+inv[role]['host_key_alias'],'-i',str(key)]
    def command(values,source=None,timeout=180):
        result=subprocess.run(values,input=source,text=True,capture_output=True,timeout=timeout)
        log.write(shlex.join(values)+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('Verification command failed; inspect private log')
        return result.stdout.strip()
    def remote(role,values,source=None,timeout=180):
        return command(['ssh',*options(role),'ubuntu@'+inv[role]['ip'],shlex.join(values)],source,timeout)
    def upload(path,target):
        command(['scp','-q',*options('db-01'),str(path),'ubuntu@'+inv['db-01']['ip']+':'+target])
        if remote('db-01',['sha256sum',target]).split()[0]!=sha(path):raise RuntimeError('Transfer SHA mismatch')
    def sha(path):
        with Path(path).open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()
    def manifest():return json.loads(remote('db-01',['sudo','-n',*r.psql_args(r.SOURCE)],r.manifest_sql()))
    def observe():
        code="""import importlib.util,json,subprocess,sys
from pathlib import Path
s=importlib.util.spec_from_file_location('job',Path(sys.argv[1])/'scheduled-backup.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def command(values):return subprocess.run(values,capture_output=True,text=True).stdout.strip()
successes=[m.verified_success(p) for p in sorted(m.ROOT.iterdir())];successes=[x for x in successes if x]
journal=[]
for line in command(['journalctl','-u','payment-lab-backup.service','--no-pager','-o','json','-n','100']).splitlines():
 value=json.loads(line)
 try:message=json.loads(value.get('MESSAGE',''))
 except ValueError:continue
 if message.get('event') in ('backup_success','backup_failed','backup_guard_failed'):
  journal.append(dict(message=message,invocation_id=value.get('_SYSTEMD_INVOCATION_ID'),journal_realtime_us=value.get('__REALTIME_TIMESTAMP')))
print(json.dumps(dict(status=m.status(),successful_runs=successes,journal=journal,timer_enabled=command(['systemctl','is-enabled','payment-lab-backup.timer']),timer_active=command(['systemctl','is-active','payment-lab-backup.timer']),timer_properties=command(['systemctl','show','payment-lab-backup.timer','-p','LastTriggerUSec','-p','NextElapseUSecRealtime','-p','TimersCalendar']),service_properties=command(['systemctl','show','payment-lab-backup.service','-p','Result','-p','ExecMainStatus','-p','TriggeredBy']))))
"""
        return json.loads(remote('db-01',['sudo','-n','python3','-',deployment['install']],code))

    try:
        deadline=time.monotonic()+360;last=-1
        while True:
            observation=observe();count=len(observation['successful_runs'])
            if count!=last:print('Observed '+str(count)+' successful calendar backups.',flush=True);last=count
            if count>=args.minimum_runs:break
            if time.monotonic()>deadline:raise RuntimeError('Scheduled successes not observed before deadline')
            time.sleep(10)
        if observation['timer_enabled']!='enabled' or observation['timer_active']!='active':raise RuntimeError('Timer not enabled/active')
        if not observation['status']['local_snapshot_fresh'] or observation['status']['last_attempt']['result']!='success':raise RuntimeError('Latest scheduled snapshot is failed/stale')
        if 'Result=success' not in observation['service_properties'] or 'ExecMainStatus=0' not in observation['service_properties']:raise RuntimeError('Service failed')
        journal_successes={e['message']['run']:e for e in observation['journal'] if e['message']['event']=='backup_success'}
        latest_runs=observation['successful_runs'][-args.minimum_runs:]
        if not all(x['run'] in journal_successes for x in latest_runs):raise RuntimeError('Successful files missing journal provenance')
        invocation_ids=[journal_successes[x['run']]['invocation_id'] for x in latest_runs]
        if len(set(invocation_ids))!=len(latest_runs) or not all(invocation_ids):raise RuntimeError('Require distinct systemd invocations')
        snapshot_times=[datetime.fromisoformat(x['snapshot_observed_at']) for x in latest_runs]
        intervals=[(b-a).total_seconds() for a,b in zip(snapshot_times,snapshot_times[1:])]
        if intervals and not all(90<=x<=150 for x in intervals):raise RuntimeError('Observed cadence outside predefined 90..150 second check')
        report.update(observation=observation,distinct_systemd_invocations=True,observed_snapshot_intervals_seconds=intervals,
                      observed_runs_goal_met=True,local_freshness_goal_seconds=300)
        if args.restore_check:
            chosen=latest_runs[-1];report['verified_run']=chosen['run']
            source_before=manifest();r.check_manifest(source_before)
            code="import json,shutil;from pathlib import Path;m=dict((l.split(':')[0],int(l.split()[1])) for l in Path('/proc/meminfo').read_text().splitlines() if l.startswith('MemAvailable:'));print(json.dumps(dict(memory_kib=m['MemAvailable'],free_disk_bytes=shutil.disk_usage('/').free)))"
            headroom=json.loads(remote('db-01',['sudo','-n','python3','-c',code]))
            if headroom['memory_kib']<1600000 or headroom['free_disk_bytes']<2*1024**3:raise RuntimeError('Insufficient recovery headroom')
            export='/home/ubuntu/payment-lab-scheduled-verification-'+run_id
            remote('db-01',['sudo','-n','install','-d','-m','700','-o','ubuntu',export])
            source='/var/backups/payment-lab/scheduled/'+chosen['run']+'/data'
            for name in ['database.dump','manifest.json']:
                remote('db-01',['sudo','-n','install','-m','600','-o','ubuntu',source+'/'+name,export+'/'+name])
                command(['scp','-q',*options('db-01'),'ubuntu@'+inv['db-01']['ip']+':'+export+'/'+name,str(local/name)])
                (local/name).chmod(0o600)
            saved=json.loads((local/'manifest.json').read_text())
            if sha(local/'database.dump')!=saved['sha256'] or saved['sha256']!=chosen['sha256']:raise RuntimeError('Off-host SHA mismatch')
            upload(local/'database.dump',export+'/restore-from-mac.dump');upload(local/'manifest.json',export+'/restore-from-mac.manifest.json')
            install='/opt/payment-lab/scheduled-verification/'+run_id
            for name in ['db-recovery.py','restore-db.sh']:
                path=install+'/'+name;text=(ROOT/'scripts'/name).read_text()
                code="from pathlib import Path;import sys;p=Path(sys.argv[1]);p.parent.mkdir(parents=True,exist_ok=True);f=p.open('x');f.write(sys.stdin.read());f.close();p.chmod(0o600)"
                remote('db-01',['sudo','-n','python3','-c',code,path],text)
                if remote('db-01',['sudo','-n','sha256sum',path]).split()[0]!=hashlib.sha256(text.encode()).hexdigest():raise RuntimeError('Recovery helper transfer mismatch')
            metadata=json.loads((ROOT/'.tools/terraform/app-deployed.private.json').read_text())['instances']
            backend=metadata['app-01']['image_id']
            for role in ['app-01','app-02']:
                if remote(role,['sudo','-n','docker','inspect','payment-lab-app','--format','{{.Image}} {{.State.Running}}'])!=backend+' true':raise RuntimeError('Current app artifact mismatch')
            archive=ROOT/'.tools/images/payment-lab-back-s2.tar'
            if sha(archive)!=metadata['app-01']['archive_sha256']:raise RuntimeError('Recovery artifact hash mismatch')
            upload(archive,export+'/backend.tar');remote('db-01',['sudo','-n','docker','load','-i',export+'/backend.tar'])
            print('Mac backup verified; restoring to isolated DB/app with current image.',flush=True)
            restored=json.loads(remote('db-01',['sudo','-n','bash',install+'/restore-db.sh','--archive',export+'/restore-from-mac.dump',
                '--manifest',export+'/restore-from-mac.manifest.json','--output','/var/backups/payment-lab/scheduled-verification-'+run_id,
                '--run-id',run_id,'--backend-image',backend,'--verify-snapshot'],timeout=240))
            source_after=manifest();r.check_manifest(source_after)
            if not r.manifests_equal(source_before,source_after):raise RuntimeError('Source changed during restore; do not claim unchanged')
            stopped={name:remote('db-01',['sudo','-n','docker','inspect',name,'--format','{{.State.Running}}'])=='false' for name in [restored['db_container'],restored['app_container']]}
            if not all(stopped.values()):raise RuntimeError('Recovery containers not stopped')
            with urllib.request.urlopen('http://'+inv['web-01']['ip']+'/api/dashboard',timeout=15) as response:
                if not json.load(response)['validation']['valid']:raise RuntimeError('Source service validation failed')
            report.update(off_host_backup=dict(bytes=saved['bytes'],sha256=saved['sha256'],mode='0600',directory_mode='0700',
                          copy_and_restore_verified_at_utc=r.utc(),snapshot_observed_at=saved['snapshot_observed_at'],relative_path=str(local.relative_to(ROOT))),
                          recovery=restored,source_unchanged=True,source_snapshot=source_after,temporary_containers_stopped=stopped,
                          restore_tested_for_selected_run_only=True)
        final=observe()
        if not final['status']['local_snapshot_fresh'] or final['status']['last_attempt']['result']!='success':raise RuntimeError('Timer no longer healthy after recovery')
        report.update(final_observation=final,all_passed=True,completed_at_utc=r.utc(),
                      limits=['Short observation window; no sustained-load cadence or reboot recovery test',
                              'Local schedule shares the DB root disk; Mac off-host copy is point-in-time and not automatically refreshed',
                              'Processing/unfinished snapshots are refused; monitor last-success age and service failures'])
    except Exception as error:
        report.update(error_type=type(error).__name__,error='Inspect private verification log; no automated source reset',completed_at_utc=r.utc());raise
    finally:
        evidence.write_text(json.dumps(report,indent=2)+'\n');log.close()
        print(json.dumps(dict(evidence=str(evidence.relative_to(ROOT)),all_passed=report['all_passed'])),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Scheduled backup verification stopped: '+type(error).__name__+'; inspect private log') from None
