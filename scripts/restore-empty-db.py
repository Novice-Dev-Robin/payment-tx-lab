#!/usr/bin/env python3
"""Restore into an explicitly identified EMPTY initialized DB; never drops/cleans.

Run on the new DB VM after setup-db.sh but BEFORE Flyway or app startup.
Existing business/schema objects are a hard refusal, including a previous restore.
"""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import time

spec = importlib.util.spec_from_file_location('recovery', Path(__file__).with_name('db-recovery.py'))
recovery = importlib.util.module_from_spec(spec); spec.loader.exec_module(recovery)
PG_IMAGE = 'sha256:882236b897e39051d2368c5ccc6cda944904723506b2dfc97f2a8f5bc9afa382'


def validate_target(info, expected_id, container, port):
    if not re.fullmatch('[0-9a-f]{64}', expected_id) or info['Id'] != expected_id:
        raise ValueError('Expected exact container ID; refuse name-only restore')
    if container != 'payment-lab-db' and not re.fullmatch('payment-lab-primary-rehearsal-[a-z0-9]{8,24}', container):
        raise ValueError('Unexpected DB container name')
    if (container == 'payment-lab-db') != (port == 5432):
        raise ValueError('Production port/name mismatch')
    if info['Image'] != PG_IMAGE or not info['State']['Running']:
        raise ValueError('Require the pinned running PostgreSQL image')


def restore(args):
    manifest = json.loads(args.manifest.read_text())
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != manifest['sha256']:
        raise ValueError('Backup SHA-256 mismatch')
    recovery.check_manifest(manifest['data'])
    info = json.loads(recovery.run(['docker','inspect',args.container]))[0]
    validate_target(info,args.expected_container_id,args.container,args.port)
    if args.output.exists(): raise ValueError('Existing restore output; inspect previous attempt')

    def sql(statement):
        return recovery.run(['docker','exec','-i','--user','postgres',args.container,'psql','-X','-q','-At',
                             '-U','postgres','-p',str(args.port),'-d',recovery.DATABASE,'-v','ON_ERROR_STOP=1'],statement)

    # A new DB created by setup-db.sh has roles/ACL but no business schema yet.
    empty = int(sql("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','p','v','m','S','f');"))
    if empty != 0: raise RuntimeError('Target database is not empty; refuse overwrite')
    sessions = int(sql("SELECT count(*) FROM pg_stat_activity WHERE datname=current_database() AND pid<>pg_backend_pid();"))
    if sessions != 0: raise RuntimeError('Other target DB sessions present; do not start apps before restore')
    owner = sql('SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname=current_database();')
    if owner != 'payment_lab_migrator': raise RuntimeError('Expected initialized least-privilege DB owner')
    args.output.mkdir(mode=0o700,parents=True,exist_ok=False)
    started, tick = recovery.utc(), time.monotonic()
    # Read archive over stdin: no shared /tmp pathname and no password in argv.
    with args.archive.open('rb') as archive, (args.output/'restore.private.stderr').open('xb') as errors:
        subprocess.run(['docker','exec','-i','--user','postgres',args.container,'pg_restore','-U','postgres',
            '-p',str(args.port),'--single-transaction','--exit-on-error','--dbname',recovery.DATABASE],
            stdin=archive,stdout=errors,stderr=errors,check=True,timeout=180)
    actual = json.loads(sql(recovery.manifest_sql())); recovery.check_manifest(actual)
    if not recovery.manifests_equal(manifest['data'],actual):
        recovery.private_json(args.output/'mismatch.private.json',dict(expected=manifest['data'],actual=actual))
        raise RuntimeError('Restored rows/schema/permissions mismatch; do not open traffic')
    report = dict(started_at_utc=started,completed_at_utc=recovery.utc(),all_passed=True,
                  restore_and_verification_seconds=time.monotonic()-tick,archive_sha256=manifest['sha256'],
                  target_was_empty=True,existing_data_deleted=False,snapshot_matches=True,
                  tables=actual['tables'],total_balance=actual['total_balance'])
    recovery.private_json(args.output/'result.json',report)
    print(json.dumps(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--container',default='payment-lab-db')
    parser.add_argument('--port',type=int,default=5432)
    parser.add_argument('--expected-container-id',required=True)
    parser.add_argument('--expected-hostname',required=True)
    args=parser.parse_args()
    if os.geteuid()!=0: parser.error('Run with sudo on the intended DB VM')
    if socket.gethostname()!=args.expected_hostname or Path('/etc/payment-lab-role').read_text().strip()!='db':
        parser.error('DB VM hostname/role mismatch')
    if any(not getattr(args,k).is_absolute() for k in ('archive','manifest','output')):
        parser.error('Require absolute paths')
    os.umask(0o077)
    restore(args)


if __name__=='__main__': main()
