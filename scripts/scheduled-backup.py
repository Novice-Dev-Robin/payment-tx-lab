#!/usr/bin/env python3
"""DB VM timer job: strict snapshot backup; rotate only own verified successes.

Manual/rebuild backups and failed/foreign/symlinked directories are preserved.
No source writes, Docker restarts, infrastructure changes or external transfers.
"""
import argparse
from datetime import datetime,timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import stat
import subprocess
import sys
import uuid

ROOT=Path('/var/backups/payment-lab/scheduled')
OWNER='payment-lab-scheduled-backup-v1'
KEEP=30
STALE_SECONDS=300
RUN_PATTERN=r'[0-9]{8}T[0-9]{6}Z_[0-9a-f]{8}'


def utc():return datetime.now(timezone.utc).isoformat()


def sha(path):
    with Path(path).open('rb') as handle:return hashlib.file_digest(handle,'sha256').hexdigest()


def atomic_json(path,value):
    temp=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex)
    with temp.open('x') as handle:json.dump(value,handle,indent=2);handle.write('\n')
    temp.chmod(0o600);os.replace(temp,path)


def verified_success(path):
    if path.is_symlink() or not path.is_dir() or not re.fullmatch(RUN_PATTERN,path.name):return None
    allowed={'owner.json','execution.private.log','success.json','data','data/database.dump',
             'data/manifest.json','data/catalog.txt','data/backup.private.stderr'}
    try:
        # Never follow a symlink or delete any unexpectedly added file.
        for child in path.rglob('*'):
            if child.is_symlink() or (not child.is_file() and not child.is_dir()) or str(child.relative_to(path)) not in allowed:return None
        if {p.name for p in path.iterdir()}!={'owner.json','execution.private.log','success.json','data'}:return None
        owner=json.loads((path/'owner.json').read_text())
        success=json.loads((path/'success.json').read_text())
        manifest=json.loads((path/'data/manifest.json').read_text())
        if owner!={'owner':OWNER,'run':path.name} or success['owner']!=OWNER or success['run']!=path.name:return None
        if success['sha256']!=manifest['sha256'] or sha(path/'data/database.dump')!=manifest['sha256']:return None
        if not (path/'data/catalog.txt').is_file():return None
        return success
    except (OSError,ValueError,KeyError):return None


def rotate(root,keep=KEEP):
    if keep<1:raise ValueError('Keep at least one valid backup')
    if root.is_symlink() or json.loads((root/'owner.json').read_text())!={'owner':OWNER}:raise ValueError('Unexpected rotation root')
    successes=sorted(p for p in root.iterdir() if verified_success(p) is not None)
    removed=[]
    for path in successes[:-keep]:
        # Revalidate immediately before deletion; only root may write this directory.
        if verified_success(path) is None:raise RuntimeError('Rotation candidate changed')
        shutil.rmtree(path);removed.append(path.name)
    return removed


def status(root=ROOT):
    value=json.loads((root/'status.json').read_text()) if (root/'status.json').exists() else {}
    last=value.get('last_success')
    age=(datetime.now(timezone.utc)-datetime.fromisoformat(last['snapshot_observed_at'])).total_seconds() if last else None
    return dict(value,checked_at_utc=utc(),snapshot_age_seconds=age,
                local_snapshot_fresh=age is not None and 0<=age<=STALE_SECONDS,stale_threshold_seconds=STALE_SECONDS,
                external_copy_automated=False,keep_successful=KEEP,interval_seconds=120)


def execute():
    if os.geteuid()!=0 or Path('/etc/payment-lab-role').read_text().strip()!='db':raise ValueError('Require DB-role VM and root')
    if ROOT.is_symlink() or ROOT.resolve()!=ROOT or stat.S_IMODE(ROOT.stat().st_mode)!=0o700 or ROOT.stat().st_uid!=0:
        raise ValueError('Require root-owned private backup root')
    if json.loads((ROOT/'owner.json').read_text())!={'owner':OWNER}:raise ValueError('Unrecognized scheduled root')
    with Path('/run/payment-lab-backup/backup.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        prior=json.loads((ROOT/'status.json').read_text()) if (ROOT/'status.json').exists() else {}
        run=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]
        directory=ROOT/run;directory.mkdir(mode=0o700)
        atomic_json(directory/'owner.json',dict(owner=OWNER,run=run))
        started=utc()
        try:
            if shutil.disk_usage(ROOT).free<1024**3:raise RuntimeError('Require at least one GiB free before backup')
            helper=Path(__file__).with_name('db-recovery.py')
            with (directory/'execution.private.log').open('x') as private:
                process=subprocess.Popen([sys.executable,str(helper),'backup','--output',str(directory/'data')],
                    stdout=private,stderr=private,text=True,start_new_session=True)
                try:code=process.wait(timeout=90)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL);process.wait();raise RuntimeError('Backup timeout') from None
                if code:raise RuntimeError('Backup did not pass its snapshot/catalog checks')
            manifest=json.loads((directory/'data/manifest.json').read_text())
            if sha(directory/'data/database.dump')!=manifest['sha256']:raise RuntimeError('Archive verification failed')
            result=dict(owner=OWNER,run=run,started_at_utc=started,completed_at_utc=utc(),
                        snapshot_observed_at=manifest['snapshot_observed_at'],bytes=manifest['bytes'],sha256=manifest['sha256'],
                        snapshot_checks_passed=True,catalog_checked=True,restore_tested=False)
            atomic_json(directory/'success.json',result)
            # Do not publish a successful latest pointer unless the retention validator agrees.
            if verified_success(directory) is None:raise RuntimeError('Managed backup validation failed')
            prior['last_success']=result
            removed=rotate(ROOT)
            prior.update(last_attempt=dict(run=run,started_at_utc=started,completed_at_utc=utc(),result='success'),removed_runs=removed)
            atomic_json(ROOT/'status.json',prior)
            print(json.dumps(dict(event='backup_success',**result,rotated_count=len(removed))),flush=True)
            return 0
        except Exception as error:
            prior.update(last_attempt=dict(run=run,started_at_utc=started,completed_at_utc=utc(),result='failed',error_type=type(error).__name__))
            atomic_json(ROOT/'status.json',prior)
            print(json.dumps(dict(event='backup_failed',run=run,error_type=type(error).__name__,previous_success_preserved=True)),flush=True)
            return 1


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--status',action='store_true');args=parser.parse_args()
    os.umask(0o077)
    if args.status:
        value=status();print(json.dumps(value));return 0 if value['local_snapshot_fresh'] and value.get('last_attempt',{}).get('result')=='success' else 1
    return execute()


if __name__=='__main__':
    try:sys.exit(main())
    except Exception as error:
        print(json.dumps(dict(event='backup_guard_failed',error_type=type(error).__name__)),flush=True);sys.exit(1)
