#!/usr/bin/env python3
"""DB VM logical backup and isolated recovery drill. Never drops existing data."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid

DATABASE = 'payment_lab_test'
SOURCE = 'payment-lab-db'
TABLES = ['wallets', 'payments', 'transfers', 'payment_attempts', 'flyway_schema_history']


def utc():
    return datetime.now(timezone.utc).isoformat()


def run(args, source=None, timeout=60):
    result = subprocess.run(args, input=source, text=True, capture_output=True, timeout=timeout)
    if result.returncode:
        # Docker inspect/environment and SQL can contain passwords. Never echo inputs.
        directory=Path('/var/backups/payment-lab')
        directory.mkdir(mode=0o700,parents=True,exist_ok=True)
        path=directory / ('command-failure-'+uuid.uuid4().hex+'.private.log')
        path.write_text(result.stderr); path.chmod(0o600)
        raise RuntimeError('Command failed: ' + args[0] + '; private stderr: ' + str(path))
    return result.stdout.strip()


def exists(kind, name):
    return subprocess.run(['docker', kind, 'inspect', name], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


def psql_args(container, database=DATABASE):
    return ['docker', 'exec', '-i', '--user', 'postgres', container, 'psql', '-X', '-q', '-At',
            '-U', 'postgres', '-p', '5432' if container == SOURCE else '15432', '-d', database, '-v', 'ON_ERROR_STOP=1']


def sql(container, statement, database=DATABASE):
    return run(psql_args(container, database), statement)


def manifest_sql():
    tables = []
    for table in TABLES:
        key = 'installed_rank' if table == 'flyway_schema_history' else 'id'
        tables.append("'%s', (SELECT jsonb_build_object('rows',count(*),'md5',"
                      "md5(coalesce(string_agg(to_jsonb(t)::text,E'\\n' ORDER BY t.%s),''))) FROM %s t)"
                      % (table, key, table))
    return """SELECT jsonb_build_object(
      'tables',jsonb_build_object(%s),
      'wallets',(SELECT coalesce(jsonb_agg(jsonb_build_object('id',id,'balance',balance,'initial',initial_balance) ORDER BY id),'[]') FROM wallets),
      'payment_counts',(SELECT coalesce(jsonb_object_agg(status,n),'{}') FROM (SELECT status,count(*) n FROM payments GROUP BY status) p),
      'total_balance',(SELECT sum(balance) FROM wallets),
      'negative_wallets',(SELECT count(*) FROM wallets WHERE balance<0),
      'ledger_mismatches',(SELECT count(*) FROM wallets w WHERE balance<>initial_balance+coalesce((SELECT sum(amount) FROM transfers WHERE merchant_wallet_id=w.id),0)-coalesce((SELECT sum(amount) FROM transfers WHERE buyer_wallet_id=w.id),0)),
      'status_transfer_mismatches',(SELECT count(*) FROM payments p WHERE (p.status='SUCCEEDED')<>(EXISTS(SELECT 1 FROM transfers t WHERE t.payment_id=p.id))),
      'pending_payments',(SELECT count(*) FROM payments WHERE status='PROCESSING'),
      'unfinished_attempts',(SELECT count(*) FROM payment_attempts WHERE finished_at IS NULL),
      'constraints',(SELECT jsonb_agg(jsonb_build_object('table',rel.relname,'name',con.conname,'definition',pg_get_constraintdef(con.oid)) ORDER BY rel.relname,con.conname)
        FROM pg_constraint con JOIN pg_class rel ON rel.oid=con.conrelid JOIN pg_namespace ns ON ns.oid=rel.relnamespace WHERE ns.nspname='public'),
      'indexes',(SELECT jsonb_agg(jsonb_build_object('table',tablename,'name',indexname,'definition',indexdef) ORDER BY tablename,indexname) FROM pg_indexes WHERE schemaname='public'),
      'table_permissions',(SELECT jsonb_agg(jsonb_build_object('table',c.relname,'owner',pg_get_userbyid(c.relowner),'acl',(SELECT jsonb_agg(a::text ORDER BY a::text) FROM unnest(c.relacl) a)) ORDER BY c.relname)
        FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind='r'),
      'schema_permissions',(SELECT jsonb_build_object('owner',pg_get_userbyid(nspowner),'acl',(SELECT jsonb_agg(a::text ORDER BY a::text) FROM unnest(nspacl) a)) FROM pg_namespace WHERE nspname='public'),
      'database_permissions',(SELECT jsonb_build_object('owner',pg_get_userbyid(datdba),'acl',(SELECT jsonb_agg(a::text ORDER BY a::text) FROM unnest(datacl) a)) FROM pg_database WHERE datname=current_database())
    );""" % ','.join(tables)


def check_manifest(value):
    for key in ['negative_wallets', 'ledger_mismatches', 'status_transfer_mismatches',
                'pending_payments', 'unfinished_attempts']:
        if value[key] != 0:
            raise RuntimeError('Source/restore integrity or quiescence check failed: ' + key)
    if value['tables']['wallets']['rows'] != 2:
        raise RuntimeError('Require the initialized two-wallet lab dataset')


def canonical_constraint(definition):
    # pg_dump round-trip may distribute varchar[] -> text[] into per-item casts.
    # Normalize ONLY a literal uppercase-enum array, preserving every enum/value/operator.
    pattern=r"\(\(ARRAY\[((?:'[A-Z_]+'::character varying)(?:, '[A-Z_]+'::character varying)*)\]\)::text\[\]\)"
    return re.sub(pattern, lambda m: '(ARRAY[' + re.sub(r"('[A-Z_]+'::character varying)",r'(\1)::text',m[1]) + '])', definition)


def manifests_equal(expected,actual):
    def normalized(value):
        return {**value,'constraints':[{**c,'definition':canonical_constraint(c['definition'])} for c in value['constraints']]}
    return normalized(expected)==normalized(actual)


def constraint_probes(container):
    # Each rejected insert runs in a PL/pgSQL exception subtransaction; outer rollback.
    probes=[
        ("INSERT INTO wallets SELECT (jsonb_populate_record(NULL::wallets,to_jsonb(w)||jsonb_build_object('id',gen_random_uuid(),'balance',-1))).* FROM wallets w LIMIT 1",'wallets_balance_check','check_violation'),
        ("INSERT INTO payments SELECT (jsonb_populate_record(NULL::payments,to_jsonb(p)||jsonb_build_object('id',gen_random_uuid(),'request_key','probe_'||replace(gen_random_uuid()::text,'-',''),'status','INVALID'))).* FROM payments p WHERE status='SUCCEEDED' LIMIT 1",'payments_status_check','check_violation'),
        ("INSERT INTO payments SELECT (jsonb_populate_record(NULL::payments,to_jsonb(p)||jsonb_build_object('id',gen_random_uuid()))).* FROM payments p LIMIT 1",'payments_request_key_key','unique_violation'),
        ("INSERT INTO transfers SELECT (jsonb_populate_record(NULL::transfers,to_jsonb(t)||jsonb_build_object('id',gen_random_uuid()))).* FROM transfers t LIMIT 1",'transfers_payment_id_key','unique_violation'),
    ]
    statements=['BEGIN;']
    for statement,name,error in probes:
        statements.append("DO $$ DECLARE constraint_seen text; BEGIN BEGIN "+statement+
            "; RAISE EXCEPTION 'Expected rejection was not enforced'; EXCEPTION WHEN "+error+
            " THEN GET STACKED DIAGNOSTICS constraint_seen=CONSTRAINT_NAME; IF constraint_seen<>'"+name+
            "' THEN RAISE EXCEPTION 'Unexpected constraint: %',constraint_seen; END IF; END; END $$;")
    statements.append('ROLLBACK;')
    sql(container,'\n'.join(statements))
    return [p[1] for p in probes]


def private_json(path, value):
    with Path(path).open('x') as handle:
        json.dump(value, handle, indent=2)
        handle.write('\n')
    Path(path).chmod(0o600)


def backup(output):
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    started, tick = utc(), time.monotonic()
    # One repeatable-read snapshot feeds BOTH pg_dump and comparison hashes.
    with (output / 'backup.private.stderr').open('x') as errors:
        session = subprocess.Popen(psql_args(SOURCE), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=errors, text=True, bufsize=1)
        try:
            session.stdin.write("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SET statement_timeout='30s';\n"
                                "SELECT json_build_object('snapshot',pg_export_snapshot(),'observed_at',clock_timestamp());\n")
            session.stdin.flush()
            snapshot = json.loads(session.stdout.readline())
            session.stdin.write(manifest_sql() + '\n'); session.stdin.flush()
            data = json.loads(session.stdout.readline())
            check_manifest(data)
            archive = output / 'database.dump'
            # stdout is binary archive; no credentials/roles/password hashes in dump.
            with archive.open('xb') as handle:
                subprocess.run(['docker', 'exec', '--user', 'postgres', SOURCE, 'pg_dump', '-U', 'postgres',
                                '-d', DATABASE, '--format=custom', '--snapshot=' + snapshot['snapshot'],
                                '--lock-wait-timeout=10s'], stdout=handle, stderr=errors, check=True, timeout=120)
            archive.chmod(0o600)
        finally:
            if session.poll() is None:
                try:
                    session.stdin.write('ROLLBACK;\n\\q\n'); session.stdin.flush(); session.stdin.close()
                    session.wait(timeout=10)
                except (BrokenPipeError, subprocess.TimeoutExpired):
                    session.terminate(); session.wait(timeout=10)
    version = run(['docker', 'exec', '--user', 'postgres', SOURCE, 'pg_dump', '--version'])
    result = dict(started_at_utc=started, completed_at_utc=utc(), duration_seconds=time.monotonic()-tick,
                  snapshot_observed_at=snapshot['observed_at'], database=DATABASE, pg_dump_version=version,
                  bytes=archive.stat().st_size, sha256=hashlib.sha256(archive.read_bytes()).hexdigest(), data=data)
    private_json(output / 'manifest.json', result)
    # Read the archive catalog without importing anything into the source DB.
    with archive.open('rb') as handle:
        catalog=subprocess.run(['docker','exec','-i','--user','postgres',SOURCE,'pg_restore','--list'],
            stdin=handle,stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True,timeout=30).stdout.decode()
    if not all('TABLE DATA public '+table in catalog for table in TABLES):
        raise RuntimeError('Archive catalog is missing expected table data')
    (output/'catalog.txt').write_text(catalog)
    print(json.dumps({k: result[k] for k in result if k != 'data'}))


def free_port(port):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', port))


def api(path, payload=None, key=None):
    request = urllib.request.Request('http://127.0.0.1:18080/api' + path,
        data=json.dumps(payload).encode() if payload else None,
        headers={'Content-Type':'application/json', **({'Idempotency-Key':key} if key else {})})
    with urllib.request.urlopen(request, timeout=8) as response:
        return json.loads(response.read())


def restore(args):
    if not re.fullmatch(r'[a-z0-9]{8,24}', args.run_id):
        raise ValueError('run-id must contain 8..24 lowercase letters or digits')
    expected = json.loads(args.manifest.read_text())
    if hashlib.sha256(args.archive.read_bytes()).hexdigest() != expected['sha256']:
        raise RuntimeError('Backup SHA-256 mismatch; refuse restore')
    db = 'payment-lab-recovery-db-' + args.run_id
    app = 'payment-lab-recovery-app-' + args.run_id
    volume = 'payment-lab-recovery-data-' + args.run_id
    for kind, name in [('container', db), ('container', app), ('volume', volume)]:
        if exists(kind, name):
            raise RuntimeError('Existing recovery resource; refuse replacement')
    for port in [15432, 18080]:
        free_port(port)
    # Exact locally prepositioned artifacts; no image pull or source deployment.
    source_image = json.loads(run(['docker', 'inspect', SOURCE]))[0]['Image']
    backend = json.loads(run(['docker', 'image', 'inspect', args.backend_image]))[0]
    if backend['Architecture'] != 'amd64':
        raise RuntimeError('Require amd64 backend artifact')
    args.output.mkdir(mode=0o700, parents=True, exist_ok=False)
    app_password, postgres_password = secrets.token_hex(32), secrets.token_hex(32)
    env_db = args.output / 'db.env'
    env_app = args.output / 'app.env'
    with env_db.open('x') as handle:
        handle.write('POSTGRES_PASSWORD='+postgres_password+'\nPOSTGRES_INITDB_ARGS=--auth-local=peer --auth-host=scram-sha-256\n')
    with env_app.open('x') as handle:
        handle.write('DB_URL=jdbc:postgresql://127.0.0.1:15432/'+DATABASE+'\nDB_USER=payment_lab_app\nDB_PASSWORD='+app_password+
          '\nDB_MIGRATION_ENABLED=false\nDB_POOL_SIZE=2\nSERVER_ADDRESS=127.0.0.1\nSERVER_PORT=18080\nAPP_INSTANCE_ID=recovery-01\nLAB_TEST_OPERATIONS_ENABLED=false\n')
    env_db.chmod(0o600); env_app.chmod(0o600)
    started, tick = utc(), time.monotonic()
    created = []
    try:
        run(['docker','volume','create',volume])
        run(['docker','run','-d','--name',db,'--network','host','--restart','no','--memory','512m',
             '--security-opt','no-new-privileges','--log-driver','local','--log-opt','max-size=5m','--log-opt','max-file=2',
             '--env-file',str(env_db),'-v',volume+':/var/lib/postgresql',source_image,
             'postgres','-c','port=15432','-c','listen_addresses=127.0.0.1','-c','shared_buffers=64MB','-c','max_connections=20'])
        created.append(db)
        deadline = time.monotonic()+45
        while True:
            try:
                sql(db, 'SELECT 1;', 'postgres'); break
            except RuntimeError:
                if time.monotonic()>deadline: raise
                time.sleep(.5)
        # Roles are cluster-level, outside pg_dump. New isolated credentials only.
        sql(db,"CREATE ROLE payment_lab_migrator LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;\n"
               "CREATE ROLE payment_lab_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '"+app_password+"';",'postgres')
        run(['docker','cp',str(args.archive),db+':/tmp/restore.dump'])
        run(['docker','exec','--user','root',db,'chmod','644','/tmp/restore.dump'])
        restore_tick = time.monotonic()
        run(['docker','exec','--user','postgres',db,'pg_restore','-U','postgres','-p','15432','--exit-on-error','--create','-d','postgres','/tmp/restore.dump'],timeout=120)
        sql_seconds = time.monotonic()-restore_tick
        restored = json.loads(sql(db, manifest_sql()))
        check_manifest(restored)
        if not manifests_equal(expected['data'],restored):
            private_json(args.output / 'mismatch.private.json',dict(expected=expected['data'],restored=restored))
            raise RuntimeError('Restored hashes/schema/permissions differ; inspect private mismatch report')
        probes=constraint_probes(db)
        if not manifests_equal(restored,json.loads(sql(db,manifest_sql()))):
            raise RuntimeError('Constraint probes must leave data unchanged')
        # A rebuild preparation snapshot needs no writes to the source database.
        markers = [] if getattr(args, 'verify_snapshot', False) else [(args.before_key, 1), (args.after_key, 0)]
        for key, count in markers:
            if not re.fullmatch('[A-Za-z0-9_-]{8,128}',key): raise ValueError('Invalid marker key')
            if int(sql(db,"SELECT count(*) FROM payments WHERE request_key='"+key+"' AND status='SUCCEEDED';")) != count:
                raise RuntimeError('Backup marker cutoff mismatch')
        run(['docker','run','-d','--name',app,'--network','host','--restart','no','--memory','768m',
             '--read-only','--tmpfs','/tmp:rw,nosuid,noexec,size=128m','--cap-drop','ALL',
             '--security-opt','no-new-privileges','--log-driver','local','--log-opt','max-size=5m','--log-opt','max-file=2',
             '--env-file',str(env_app),args.backend_image])
        created.append(app)
        deadline=time.monotonic()+90
        while True:
            try:
                if api('/health/ready')['status']=='UP': break
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                pass
            if time.monotonic()>deadline: raise RuntimeError('Recovery app readiness timeout')
            time.sleep(.5)
        dashboard = api('/dashboard')
        if not dashboard['validation']['valid']: raise RuntimeError('Recovered service validation failed')
        wallets={w['role']:w for w in dashboard['wallets']}
        payment=api('/payments',dict(buyerWalletId=wallets['BUYER']['id'],merchantWalletId=wallets['MERCHANT']['id'],
                    amount=1,faultMode='NONE'),'restore_probe_'+uuid.uuid4().hex)
        if payment['payment']['status']!='SUCCEEDED' or payment['confirmation']!='CONFIRMED':
            raise RuntimeError('Recovered service payment failed')
        after=api('/dashboard')
        if not after['validation']['valid'] or after['validation']['currentTotal']!=dashboard['validation']['currentTotal']:
            raise RuntimeError('Recovered service post-payment integrity failed')
        if after['paymentCounts']['SUCCEEDED']!=dashboard['paymentCounts']['SUCCEEDED']+1:
            raise RuntimeError('Recovered normal payment was not committed once')
        final = json.loads(sql(db, manifest_sql()))
        check_manifest(final)
        result=dict(started_at_utc=started,completed_at_utc=utc(),restore_to_payment_seconds=time.monotonic()-tick,
            sql_restore_seconds=sql_seconds,pre_probe_manifest_matches=True,restored_data=restored,
            constraint_rejection_checks=probes,
            before_marker_restored=True if markers else None,after_marker_restored=False if markers else None,
            snapshot_verification_without_source_markers=not bool(markers),normal_payment_resumed=True,
            recovery_probe_payment_id=payment['payment']['id'],post_probe_data=final,
            db_container=db,app_container=app,volume=volume,db_image_id=source_image,backend_image_id=backend['Id'],
            listen_addresses=dict(database='127.0.0.1:15432',application='127.0.0.1:18080'),
            scope='isolated same-VM logical restore plus application restart and successful payment; no VM recreation')
        private_json(args.output / 'result.json',result)
        print(json.dumps(result))
    finally:
        # Preserve all recovery files and volumes; free temporary runtime resources.
        for name in reversed(created):
            run(['docker','stop','--time','10',name],timeout=30)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='action',required=True)
    back=commands.add_parser('backup'); back.add_argument('--output',type=Path,required=True)
    recover=commands.add_parser('restore')
    recover.add_argument('--archive',type=Path,required=True); recover.add_argument('--manifest',type=Path,required=True)
    recover.add_argument('--output',type=Path,required=True); recover.add_argument('--run-id',required=True)
    recover.add_argument('--backend-image',required=True); recover.add_argument('--before-key')
    recover.add_argument('--after-key')
    recover.add_argument('--verify-snapshot',action='store_true',help='Compare the complete snapshot without source marker payments')
    args=parser.parse_args()
    if args.action=='restore' and (args.verify_snapshot == bool(args.before_key or args.after_key) or
                                  (not args.verify_snapshot and not (args.before_key and args.after_key))):
        parser.error('Use either --verify-snapshot or both --before-key and --after-key')
    if os.geteuid()!=0: parser.error('Run on DB VM with sudo')
    if Path('/etc/payment-lab-role').read_text().strip()!='db': parser.error('Require DB-role VM')
    for name in ['output','archive','manifest']:
        if hasattr(args,name) and not getattr(args,name).is_absolute(): parser.error('Require absolute paths')
    os.umask(0o077)
    if args.action=='backup': backup(args.output)
    else: restore(args)


if __name__=='__main__':
    main()
