#!/usr/bin/env python3
"""Install DB VM backup timer; source services/data/manual backups are preserved.

Uses private local inventory and strict SSH. Refuses existing units or backup root.
Does not install a Mac schedule or automate an external backup destination.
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

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--execute',action='store_true');args=parser.parse_args()
    os.umask(0o077)
    spec=importlib.util.spec_from_file_location('prep',ROOT/'scripts/prepare-rebuild.py');prep=importlib.util.module_from_spec(spec);spec.loader.exec_module(prep)
    inv=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    prep.managed_targets(json.loads((ROOT/'terraform/terraform.tfstate').read_text()),inv)
    item=inv['db-01'];key=Path.home()/'.ssh/payment-lab_ed25519'
    if item['ssh_auth']!='publickey' or stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('Require verified key authentication')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory=ROOT/'.tools/scheduled-backup'/stamp.lower();directory.mkdir(mode=0o700,parents=True)
    log=(directory/'install.private.log').open('x')

    def remote(values,source=None,check=True):
        command=['ssh','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
            '-o','HostKeyAlias='+item['host_key_alias'],'-i',str(key),'ubuntu@'+item['ip'],shlex.join(values)]
        result=subprocess.run(command,input=source,text=True,capture_output=True,timeout=60)
        log.write(shlex.join(values)+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if check and result.returncode:raise RuntimeError('Schedule setup failed; inspect ignored installation log')
        return result.stdout.strip()
    def write(path,text,mode='644'):
        code="from pathlib import Path;import sys;p=Path(sys.argv[1]);p.parent.mkdir(parents=True,exist_ok=True);f=p.open('x');f.write(sys.stdin.read());f.close();p.chmod(int(sys.argv[2],8))"
        remote(['sudo','-n','python3','-c',code,path,mode],text)
        digest=hashlib.sha256(text.encode()).hexdigest()
        if remote(['sudo','-n','sha256sum',path]).split()[0]!=digest:raise RuntimeError('Installed file SHA mismatch')
        return digest
    report=dict(started_at_utc=datetime.now(timezone.utc).isoformat(),execute_requested=args.execute,all_passed=False,
                interval_seconds=120,keep_successful=30,manual_backups_preserved=True,external_copy_automated=False)
    try:
        preflight_code="import json,shutil;from pathlib import Path;print(json.dumps(dict(hostname=Path('/etc/hostname').read_text().strip(),role=Path('/etc/payment-lab-role').read_text().strip(),free_bytes=shutil.disk_usage('/').free,exists=any(Path(p).exists() for p in ['/etc/systemd/system/payment-lab-backup.service','/etc/systemd/system/payment-lab-backup.timer','/var/backups/payment-lab/scheduled']))))"
        preflight=json.loads(remote(['sudo','-n','python3','-c',preflight_code]))
        if preflight['hostname']!='db-01' or preflight['role']!='db' or preflight['exists'] or preflight['free_bytes']<2*1024**3:raise ValueError('Unexpected existing schedule or DB setup')
        report['calendar_analysis']=remote(['systemd-analyze','calendar','--iterations=3','*-*-* *:0/2:00 UTC'])
        if args.execute:
            install='/opt/payment-lab/scheduled-backup/'+stamp.lower()
            hashes={}
            for name in ['scheduled-backup.py','db-recovery.py']:
                hashes['scripts/'+name]=write(install+'/'+name,(ROOT/'scripts'/name).read_text())
            root='/var/backups/payment-lab/scheduled'
            remote(['sudo','-n','install','-d','-m','700',root])
            write(root+'/owner.json',json.dumps(dict(owner='payment-lab-scheduled-backup-v1'))+'\n','600')
            service=(ROOT/'config/systemd/payment-lab-backup.service.template').read_text().replace('${SCRIPT_DIR}',install)
            hashes['service']=write('/etc/systemd/system/payment-lab-backup.service',service)
            hashes['timer']=write('/etc/systemd/system/payment-lab-backup.timer',(ROOT/'config/systemd/payment-lab-backup.timer').read_text())
            report['systemd_verify']=remote(['sudo','-n','systemd-analyze','verify','/etc/systemd/system/payment-lab-backup.service','/etc/systemd/system/payment-lab-backup.timer'])
            remote(['sudo','-n','systemctl','daemon-reload'])
            # Timer only. A service start would not prove an actual calendar invocation.
            remote(['sudo','-n','systemctl','enable','--now','payment-lab-backup.timer'])
            enabled=remote(['systemctl','is-enabled','payment-lab-backup.timer'])
            active=remote(['systemctl','is-active','payment-lab-backup.timer'])
            if (enabled,active)!=('enabled','active'):raise RuntimeError('Timer is not active/enabled')
            report.update(timer_enabled=True,timer_active=True,files_sha256=hashes,
                next_elapse=remote(['systemctl','show','payment-lab-backup.timer','-p','NextElapseUSecRealtime','-p','LastTriggerUSec','-p','TimersCalendar']))
            (directory/'deployment.private.json').write_text(json.dumps(dict(install=install,db_id=item['id'],created_at_utc=stamp),indent=2)+'\n')
        report.update(all_passed=True,completed_at_utc=datetime.now(timezone.utc).isoformat())
    except Exception as error:
        report.update(error_type=type(error).__name__,error='Inspect private install log; do not overwrite existing units blindly');raise
    finally:
        output=ROOT/'evidence/backup-restore'/('scheduled-install-'+stamp+'.json')
        output.write_text(json.dumps(report,indent=2)+'\n');log.close()
        print(json.dumps(dict(evidence=str(output.relative_to(ROOT)),all_passed=report['all_passed'],execute_requested=args.execute)),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Backup schedule setup stopped: '+type(error).__name__+'; inspect private install log') from None
