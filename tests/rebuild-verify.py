#!/usr/bin/env python3
"""Verify restored snapshot/firewalls, then isolated maintenance-window API probes.

--exercise-and-open creates ONE 1-won payment, replays its key, injects ONE rollback,
and opens the write gate only after validation. Never resets data or retries POST.
"""
import argparse
import concurrent.futures
from datetime import datetime,timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import time
import urllib.request
import urllib.error
import uuid

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--exercise-and-open',action='store_true');args=parser.parse_args()
    os.umask(0o077)
    active=ROOT/'.tools/rebuild/active.private.json';record=json.loads(active.read_text())
    if not record.get('web_deployed_with_write_gate'):raise ValueError('Restore and deploy all services first')
    if args.exercise_and_open and record.get('verification_posts_submitted'):raise ValueError('POSTs already submitted; inspect original keys before any repeat')
    inv=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text());folder=Path(record['directory'])
    spec=importlib.util.spec_from_file_location('r',ROOT/'scripts/db-recovery.py');r=importlib.util.module_from_spec(spec);spec.loader.exec_module(r)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');log=(folder/('verification-'+stamp+'.private.log')).open('x')
    report=dict(started_at_utc=r.utc(),all_passed=False,source_reset=False,checks=[])
    public=ROOT/'evidence/terraform'/('rebuild-service-verification-'+stamp+'.json')

    def save():active.write_text(json.dumps(record,indent=2)+'\n')
    def remote(role,values,source=None,timeout=60):
        options=['-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=8',
            '-o','HostKeyAlias='+inv[role]['host_key_alias'],'-i',str(Path.home()/'.ssh/payment-lab_ed25519')]
        result=subprocess.run(['ssh',*options,'ubuntu@'+inv[role]['ip'],shlex.join(values)],input=source,capture_output=True,text=True,timeout=timeout)
        log.write(role+': '+shlex.join(values)+'\n'+result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('Remote verification failed; inspect private log')
        return result.stdout.strip()
    def sql(statement):return remote('db-01',['sudo','-n',*r.psql_args(r.SOURCE)],statement)
    def manifest():return json.loads(sql(r.manifest_sql()))
    def check(name,condition):
        report['checks'].append(dict(name=name,passed=bool(condition)))
        if not condition:raise RuntimeError('Verification failed: '+name)
    def api(path,payload=None,key=None,local=False):
        if local:
            code="import json,sys,urllib.request,urllib.error;req=urllib.request.Request('http://127.0.0.1/api'+sys.argv[1],data=sys.argv[2].encode() if sys.argv[2] else None,headers={'Content-Type':'application/json',**({'Idempotency-Key':sys.argv[3]} if sys.argv[3] else {})});\ntry:response=urllib.request.urlopen(req,timeout=15)\nexcept urllib.error.HTTPError as error:response=error\nprint(json.dumps(dict(status=response.status,headers=dict(response.headers),body=json.load(response))))"
            return json.loads(remote('web-01',['python3','-c',code,path,json.dumps(payload) if payload else '',key or '']))
        request=urllib.request.Request('http://'+inv['web-01']['ip']+'/api'+path,data=json.dumps(payload).encode() if payload else None,headers={'Content-Type':'application/json',**({'Idempotency-Key':key} if key else {})})
        try:response=urllib.request.urlopen(request,timeout=15)
        except urllib.error.HTTPError as error:response=error
        with response:return dict(status=response.status,headers=dict(response.headers),body=json.load(response) if response.status!=503 else None)
    def nginx(source):
        code="import subprocess,sys;subprocess.run(['docker','exec','-i','payment-lab-web','sh','-c','cat > /etc/nginx/conf.d/default.conf'],input=sys.stdin.read(),text=True,check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-t'],check=True);subprocess.run(['docker','exec','payment-lab-web','nginx','-s','reload'],check=True)"
        remote('web-01',['sudo','-n','python3','-c',code],source);time.sleep(1)
    def probe(row):
        source,target,port,allow=row
        code="import json,socket,sys;\ntry:\n s=socket.create_connection((sys.argv[1],int(sys.argv[2])),timeout=2);s.close();print(json.dumps(dict(connected=True,error=None)))\nexcept OSError as error:print(json.dumps(dict(connected=False,error=type(error).__name__)))"
        if source=='management':
            result=subprocess.run(['python3','-c',code,inv[target]['ip'],str(port)],capture_output=True,text=True,timeout=8)
            if result.returncode:raise RuntimeError('TCP probe failed')
            value=json.loads(result.stdout)
        else:value=json.loads(remote(source,['python3','-c',code,inv[target]['ip'],str(port)],timeout=15))
        passed=value['connected'] if allow else not value['connected'] and value['error'] in ('TimeoutError','timeout')
        return dict(source=source,target=target,port=port,expected='allow' if allow else 'deny',**value,passed=passed)

    try:
        initial=manifest();r.check_manifest(initial);check('restored complete snapshot',r.manifests_equal(record['snapshot'],initial))
        report['restored_tables']=initial['tables'];report['restored_wallets']=initial['wallets']
        check('external POST blocked by maintenance gate',api('/payments',dict(probe=True))['status']==503)
        instances=[]
        for _ in range(8):
            response=api('/dashboard');headers={k.lower():v for k,v in response['headers'].items()}
            check('dashboard actual Nginx and valid DB',response['status']==200 and response['body']['validation']['valid'] and headers.get('x-lab-entry-proxy')=='nginx')
            instances.append(headers.get('x-app-instance'))
        check('both app servers observed through Nginx',set(instances)=={'app-01','app-02'});report['observed_app_instances']=instances
        matrix=[('management','web-01',80,True),('web-01','app-01',8080,True),('web-01','app-02',8080,True),
            ('app-01','db-01',5432,True),('app-02','db-01',5432,True),('management','app-01',8080,False),
            ('management','app-02',8080,False),('management','db-01',5432,False),('web-01','db-01',5432,False),
            ('app-01','app-02',8080,False),('db-01','app-01',8080,False),('app-01','web-01',80,False),
            ('db-01','web-01',80,False),('web-01','app-01',22,False),('app-01','db-01',22,False)]
        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:report['network_checks']=list(pool.map(probe,matrix))
        check('IPv4 allow5 deny10 with actual listeners',all(x['passed'] for x in report['network_checks']))
        settings=json.loads(sql((ROOT/'tests/db-configuration.sql').read_text()));report['database_settings']=settings
        check('DB durable defaults and HBA',settings['hba_parse_errors']==0 and settings['max_connections']==40 and settings['shared_buffers']=='256MB' and all(settings[k]=='on' for k in ['fsync','synchronous_commit','full_page_writes']))
        check('DB runtime least privilege',not any(settings[k] for k in ['runtime_schema_create','runtime_database_create','runtime_database_temp']) and all(x['password_is_scram'] and not any(x[k] for k in ['superuser','create_db','create_role','replication','bypass_rls']) for x in settings['roles']))
        with urllib.request.urlopen('http://'+inv['web-01']['ip']+'/',timeout=10) as response:html=response.read().decode()
        scripts=re.findall(r'<script[^>]+src="(/assets/[^"<>]+\.js)"',html)
        check('frontend HTML has bundled script',bool(scripts))
        for path in scripts:
            with urllib.request.urlopen('http://'+inv['web-01']['ip']+path,timeout=10) as response:check('frontend JS served',response.status==200 and len(response.read())>1000)
        check('pre-exercise snapshot still unchanged',r.manifests_equal(initial,manifest()))
        if args.exercise_and_open:
            original=remote('web-01',['sudo','-n','docker','exec','payment-lab-web','cat','/etc/nginx/conf.d/default.conf'])
            marker='        if ($request_method !~ ^(GET|HEAD|OPTIONS)$) { return 503; }'
            if original.count(marker)!=1:raise ValueError('Expected write gate')
            # Only SSH-local tests may POST during maintenance; external requests stay blocked.
            guarded='map "$request_method:$remote_addr" $rebuild_block { default 1; ~^(GET|HEAD|OPTIONS): 0; ~^POST:127\\.0\\.0\\.1$ 0; }\n'+original.replace(marker,'        if ($rebuild_block) { return 503; }')
            nginx(guarded);check('external gate stays closed during probes',api('/payments',dict(probe=True))['status']==503)
            wallets={w['role']:w for w in api('/dashboard')['body']['wallets']}
            payload=dict(buyerWalletId=wallets['BUYER']['id'],merchantWalletId=wallets['MERCHANT']['id'],amount=1,faultMode='NONE')
            keys=dict(normal='rebuild_normal_'+uuid.uuid4().hex,rollback='rebuild_rollback_'+uuid.uuid4().hex)
            record['verification_posts_submitted']=True;record['verification_keys']=keys;save();report['request_keys']=keys
            normal=api('/payments',payload,keys['normal'],local=True);report['normal']=normal
            public.write_text(json.dumps(report,indent=2)+'\n')
            check('normal payment confirmed',normal['status']==201 and normal['body']['confirmation']=='CONFIRMED' and normal['body']['payment']['status']=='SUCCEEDED')
            replay=api('/payments',payload,keys['normal'],local=True);report['replay']=replay
            check('same key replay confirms same payment',replay['status']==200 and replay['body']['replayed'] and replay['body']['payment']['id']==normal['body']['payment']['id'])
            before_rollback=manifest()
            rolled=api('/payments',dict(payload,faultMode='AFTER_BUYER_DEBIT'),keys['rollback'],local=True);report['rollback']=rolled
            check('injected rollback confirmed',rolled['status']==409 and rolled['body']['confirmation']=='CONFIRMED' and rolled['body']['payment']['status']=='ROLLED_BACK')
            final=manifest();r.check_manifest(final)
            check('rollback preserves wallets and transfers',before_rollback['wallets']==final['wallets'] and before_rollback['tables']['transfers']==final['tables']['transfers'])
            check('exact expected test additions',all(final['tables'][k]['rows']==initial['tables'][k]['rows']+n for k,n in [('payments',2),('transfers',1),('payment_attempts',3)]))
            check('total balance preserved',final['total_balance']==initial['total_balance']==100000)
            known=[normal['body']['payment']['id'],rolled['body']['payment']['id']]
            for value in known:uuid.UUID(value)
            literals=','.join("'"+v+"'::uuid" for v in known)
            for table,column in [('payments','id'),('transfers','payment_id'),('payment_attempts','payment_id')]:
                value=sql("SELECT md5(coalesce(string_agg(to_jsonb(t)::text,E'\\n' ORDER BY id),'')) FROM "+table+' t WHERE '+column+' NOT IN ('+literals+');')
                check('all historical '+table+' rows preserved',value==initial['tables'][table]['md5'])
            independent=api('/validation');check('independent database validation',independent['status']==200 and independent['body']['valid'])
            report['final_snapshot']=final
            # Restore the original immutable-image config, removing only our maintenance gate.
            nginx(original.replace('        # rebuild write freeze\n'+marker+'\n',''))
            # An invalid payload now reaches input validation, with no payment write.
            probe_result=api('/payments',dict(probe=True));check('external write gate removed',probe_result['status']==400)
            check('final readiness',api('/health/ready')['body']['status']=='UP')
            record['service_recovered_at_utc']=r.utc();record['verification_complete']=True;save()
            record['timeline'].append(dict(event='service_recovered_functionally_verified',at_utc=record['service_recovered_at_utc']));save()
            report['service_recovered_at_utc']=record['service_recovered_at_utc']
            first=next(x['at_utc'] for x in record['timeline'] if x['event']=='writes_frozen_verified')
            report['controlled_write_unavailability_seconds']=(datetime.fromisoformat(record['service_recovered_at_utc'])-datetime.fromisoformat(first)).total_seconds()
            report['snapshot_matches_before_tests']=True;report['historical_data_loss_detected']=False;report['write_gate_removed']=True
        report.update(all_passed=True,completed_at_utc=r.utc())
    except Exception as error:
        report.update(error_type=type(error).__name__,error='Inspect private verification log; preserve original request keys; do not reset/retry POST blindly',completed_at_utc=r.utc());raise
    finally:
        # App response headers contain only fake request IDs and role labels here.
        public.write_text(json.dumps(report,indent=2)+'\n');log.close()
        print(json.dumps(dict(evidence=str(public.relative_to(ROOT)),all_passed=report['all_passed'],checks=len(report['checks']))),flush=True)


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Rebuild verification stopped: '+type(error).__name__+'; preserve gate and inspect private log') from None
