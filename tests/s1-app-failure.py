#!/usr/bin/env python3
"""Finite S1 workload + actual app-01 VM stop/start. Default inspection only."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import shlex
import signal
import stat
import subprocess
import threading
import time
import urllib.error
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('power',ROOT/'scripts/cloudstack-power.py')
power=importlib.util.module_from_spec(spec);spec.loader.exec_module(power)
spec=importlib.util.spec_from_file_location('db',ROOT/'scripts/db-recovery.py')
db=importlib.util.module_from_spec(spec);spec.loader.exec_module(db)


def percentile(values,p):
    return sorted(values)[max(0,math.ceil(len(values)*p)-1)] if values else None


def transition_seconds(probes,start,server='app-02',count=10):
    consecutive=0
    for sample in sorted(probes,key=lambda x:x['scheduled_s']):
        if sample['started_s']<start:continue
        consecutive=consecutive+1 if sample['success'] and sample['server']==server else 0
        if consecutive==count:return sample['completed_s']-start
    return None


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase',choices=['before','after'],required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    private=ROOT/'.tools/S1'/(args.phase+'-'+stamp)
    private.mkdir(mode=0o700,parents=True,exist_ok=False)
    client=power.CloudPower(private)
    preflight=client.preflight()
    if not args.execute:
        print(json.dumps(preflight));return
    inventory=client.inventory
    base='http://'+inventory['web-01']['ip']
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('SSH key mode must be 600')
    evidence=ROOT/'evidence/S1-app-failure';evidence.mkdir(parents=True,exist_ok=True)
    log=(private/'execution.private.log').open('x')
    guard=threading.Lock()
    stop=threading.Event()
    signal.signal(signal.SIGTERM,lambda *x:(_ for _ in ()).throw(KeyboardInterrupt()))

    def remote(role,command,source=None,timeout=30):
        entry=inventory[role]
        opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','IdentitiesOnly=yes','-o','ConnectTimeout=5','-i',str(key)]
        if entry.get('host_key_alias'):opts+=['-o','HostKeyAlias='+entry['host_key_alias']]
        result=subprocess.run(['ssh',*opts,'ubuntu@'+entry['ip'],shlex.join(command)],input=source,text=True,capture_output=True,timeout=timeout)
        with guard:log.write(result.stdout+'\n'+result.stderr+'\n');log.flush()
        if result.returncode:raise RuntimeError('SSH inspection failed for '+role+'; inspect private log')
        return result.stdout.strip()

    def source_data():
        return json.loads(remote('db-01',['sudo','-n',*db.psql_args(db.SOURCE)],db.manifest_sql()))

    def dashboard():
        with urllib.request.urlopen(base+'/api/dashboard',timeout=15) as response:return json.load(response)

    def restore_vm(label):
        # Do not race a still-running async stop/start or resubmit uncertain mutations.
        deadline=time.monotonic()+180
        while client.vm()['state'] in ['Stopping','Starting']:
            if time.monotonic()>deadline:raise RuntimeError('Pending power job requires inspection')
            time.sleep(1)
        if client.vm()['state']=='Stopped':client.power('start',label+'-finally')
        if client.vm()['state']!='Running':raise RuntimeError('app-01 is not Running after recovery')

    configuration=remote('web-01',['sudo','-n','docker','exec','payment-lab-web','cat','/etc/nginx/conf.d/default.conf'])
    config_sha=hashlib.sha256(configuration.encode()).hexdigest()
    baseline=source_data();db.check_manifest(baseline)
    report=dict(started_at_utc=datetime.now(timezone.utc).isoformat(),phase=args.phase,
        conditions=dict(rps=5,read_percent=90,payment_percent=10,amount=1,duration_seconds=150,
        stop_requested_at_seconds=30,start_requested_at_seconds=90,probe_interval_seconds=1,
        http_timeout_seconds=15,normal_worker_limit=20,probe_worker_limit=4,trials=2,
        driver='Mac Python stdlib over VPN; k6 not used',normal_expected_requests_per_trial=750,
        probe_expected_requests_per_trial=150),
        goals=dict(http_success_ratio=.99,system_error_ratio_below=.01,payment_confirmed_ratio=.99,
            transition_seconds=30,rejoin_seconds=60,read_p95_ms=500,payment_p95_ms=1000),
        preflight=preflight,nginx_rendered_config_sha256=config_sha,source_before=baseline,trials=[])
    path=evidence/(args.phase+'-'+stamp+'.json')
    try:
        for trial_number in [1,2]:
            client.preflight()
            before=source_data();db.check_manifest(before)
            state=dashboard()
            wallets={w['role']:w for w in state['wallets']}
            if wallets['BUYER']['balance']<75:raise RuntimeError('Not enough virtual funds')
            label=args.phase+'-'+str(trial_number)
            trial_start_utc=datetime.now(timezone.utc).isoformat()
            samples=[];probes=[];events=[];resources=[]
            origin=time.monotonic()
            normal_pool=ThreadPoolExecutor(max_workers=20)
            probe_pool=ThreadPoolExecutor(max_workers=4)
            failure=[]

            def event(name,**values):
                item=dict(event=name,at_utc=datetime.now(timezone.utc).isoformat(),elapsed_s=time.monotonic()-origin,**values)
                with guard:events.append(item)
                print(json.dumps(dict(trial=label,**item)),flush=True)

            client.notify=event

            def request(sequence,scheduled,probe=False):
                method='GET' if probe or sequence%10 else 'POST'
                route='/health/ready' if probe else '/dashboard' if method=='GET' else '/payments'
                request_key='s1_'+stamp+'_'+args.phase+'_'+str(trial_number)+'_'+str(sequence)
                payload=dict(buyerWalletId=wallets['BUYER']['id'],merchantWalletId=wallets['MERCHANT']['id'],amount=1,faultMode='NONE') if method=='POST' else None
                item=dict(sequence=sequence,scheduled_s=scheduled,started_s=time.monotonic()-origin,method=method,
                    path=route,status=None,server=None,request_id=None,success=False,payment_confirmed=None,
                    request_key=request_key if payload else None)
                request=urllib.request.Request(base+'/api'+route,data=json.dumps(payload).encode() if payload else None,
                    headers={'Content-Type':'application/json','X-Lab-Probe-Id':label+'-'+('p' if probe else 'r')+'-'+str(sequence),
                             **({'Idempotency-Key':request_key} if payload else {})})
                tick=time.monotonic()
                try:
                    try:response=urllib.request.urlopen(request,timeout=15)
                    except urllib.error.HTTPError as error:response=error
                    with response:
                        item['status']=response.code;item['server']=response.headers.get('X-App-Instance')
                        item['request_id']=response.headers.get('X-Request-Id')
                        body=json.loads(response.read())
                    contract_valid=(body.get('status')=='UP') if probe else (body.get('validation',{}).get('valid') is True) if method=='GET' else bool(body.get('payment'))
                    item['success']=200<=item['status']<300 and contract_valid and item['server'] in ['app-01','app-02']
                    if method=='GET' and not probe and body.get('validation',{}).get('valid') is False:
                        failure.append('Database validation mismatch');stop.set()
                    if payload:
                        item['payment_id']=body.get('payment',{}).get('id')
                        item['payment_status']=body.get('payment',{}).get('status')
                        item['payment_confirmed']=item['payment_status']=='SUCCEEDED' and body.get('confirmation')=='CONFIRMED'
                except (urllib.error.URLError,TimeoutError,ConnectionError,OSError,ValueError):
                    item['error']='network_timeout_or_response_contract_error'
                item['duration_ms']=(time.monotonic()-tick)*1000
                item['completed_s']=time.monotonic()-origin
                if payload and not item['payment_confirmed']:
                    deadline=tick+30
                    while time.monotonic()<deadline:
                        try:
                            with urllib.request.urlopen(base+'/api/payments/by-key/'+request_key,timeout=5) as response:
                                found=json.load(response)
                            if found.get('confirmation')=='CONFIRMED':
                                item['payment_confirmed']=found['payment']['status']=='SUCCEEDED'
                                item['payment_status']=found['payment']['status'];item['payment_id']=found['payment']['id'];break
                        except (urllib.error.URLError,TimeoutError,OSError):pass
                        time.sleep(.5)
                    item['confirmation_checked_with_original_key']=True
                    item['confirmation_completed_s']=time.monotonic()-origin
                with guard:(probes if probe else samples).append(item)
                return item

            def fault():
                try:
                    if stop.wait(max(0,origin+30-time.monotonic())):return
                    client.power('stop',label)
                    stop.wait(max(0,origin+90-time.monotonic()))
                    client.power('start',label)
                except Exception as error:
                    failure.append(type(error).__name__+': power operation interrupted');stop.set()

            def monitor():
                while not stop.is_set() and time.monotonic()-origin<150:
                    item=dict(elapsed_s=time.monotonic()-origin,containers={})
                    for role,name in [('web-01','payment-lab-web'),('app-02','payment-lab-app'),('db-01','payment-lab-db')]:
                        try:
                            raw=remote(role,['sudo','-n','docker','stats','--no-stream','--format','{{json .}}',name])
                            value=json.loads(raw)
                            item['containers'][role]={k:value.get(k) for k in ['CPUPerc','MemUsage','MemPerc','PIDs']}
                        except Exception:item['containers'][role]={'collection_failed':True}
                    try:
                        item['db_activity']=json.loads(remote('db-01',['sudo','-n',*db.psql_args(db.SOURCE)],
                            "SELECT json_build_object('connections',count(*),'active',count(*) FILTER(WHERE state='active'),'lock_waits',count(*) FILTER(WHERE wait_event_type='Lock')) FROM pg_stat_activity WHERE datname=current_database();"))
                    except Exception:item['db_activity']={'collection_failed':True}
                    resources.append(item)
                    stop.wait(5)

            fault_thread=threading.Thread(target=fault);monitor_thread=threading.Thread(target=monitor)
            fault_thread.start();monitor_thread.start()
            event('trial_started')
            futures=[];probe_futures=[];dropped=[]
            try:
                for seq in range(750):
                    if stop.wait(max(0,origin+seq/5-time.monotonic())):break
                    if sum(not f.done() for f in futures)>=20:dropped.append(seq)
                    else:futures.append(normal_pool.submit(request,seq,seq/5))
                    if seq%5==0:probe_futures.append(probe_pool.submit(request,seq//5,seq/5,True))
                    if seq and seq%150==0:event('progress',scheduled_requests=seq,received=len(samples))
                    with guard:
                        latest=sorted(probes,key=lambda x:x['scheduled_s'])[-5:]
                    if len(latest)==5 and all(not p['success'] for p in latest):
                        failure.append('Five consecutive readiness failures');stop.set();break
                stop.wait(max(0,origin+150-time.monotonic()))
            finally:
                stop.set()
                normal_pool.shutdown(wait=True,cancel_futures=True);probe_pool.shutdown(wait=True,cancel_futures=True)
                fault_thread.join(timeout=240);monitor_thread.join(timeout=90)
                if fault_thread.is_alive():raise RuntimeError('Power worker pending; inspect async receipt')
                restore_vm(label)
            for name,rows in [('http',samples),('probes',probes),('resources',resources),('events',events)]:
                (evidence/(label+'-'+stamp+'-'+name+'.json')).write_text(json.dumps(rows,indent=2)+'\n')
            for _ in range(60):
                try:
                    ready=json.loads(remote('web-01',['python3','-c',
                        "import json,urllib.request;print(json.dumps(json.load(urllib.request.urlopen('http://"+inventory['app-01']['ip']+":8080/api/health/ready',timeout=3))))"],timeout=8))
                    if ready['status']=='UP':break
                except Exception:pass
                time.sleep(1)
            else:raise RuntimeError('app-01 readiness not restored')
            after=source_data();db.check_manifest(after)
            if after['total_balance']!=before['total_balance']:raise RuntimeError('Total balance changed')
            post=[x for x in samples if x['method']=='POST']
            succeeded=[x for x in post if x['payment_confirmed']]
            if after['tables']['transfers']['rows']-before['tables']['transfers']['rows']!=len(succeeded):
                raise RuntimeError('Committed transfers do not match confirmed S1 payments; inspect writes')
            stop_event=next((x for x in events if x['event']=='stop_requested'),None)
            stopped_event=next((x for x in events if x['event']=='stop_confirmed'),None)
            start_event=next((x for x in events if x['event']=='start_requested'),None)
            transition=transition_seconds(probes,stop_event['elapsed_s']) if stop_event else None
            transition_after_stopped=transition_seconds(probes,stopped_event['elapsed_s']) if stopped_event else None
            rejoin=min((p['completed_s']-start_event['elapsed_s'] for p in probes if start_event and p['started_s']>=start_event['elapsed_s'] and p['success'] and p['server']=='app-01'),default=None)
            ratio=sum(x['success'] for x in samples)/len(samples) if samples else 0
            delays={method:{'p50_ms':percentile([x['duration_ms'] for x in samples if x['method']==method],.5),
                            'p95_ms':percentile([x['duration_ms'] for x in samples if x['method']==method],.95),
                            'max_ms':max((x['duration_ms'] for x in samples if x['method']==method),default=None)} for method in ['GET','POST']}
            logs=remote('web-01',['sudo','-n','docker','logs','--since',trial_start_utc,'payment-lab-web'],timeout=30)
            nginx=[]
            for line in logs.splitlines():
                try:
                    row=json.loads(line)
                    if row.get('path') not in ['/api/dashboard','/api/payments','/api/health/ready']:continue
                    # The original log embeds addresses. Replace every known upstream first.
                    upstream=row.get('upstream','')
                    for role,entry in inventory.items():upstream=upstream.replace(entry['ip'],role)
                    row['upstream']=upstream
                    nginx.append(row)
                except ValueError:pass
            for name,rows in [('http',samples),('probes',probes),('resources',resources),('nginx',nginx)]:
                (evidence/(label+'-'+stamp+'-'+name+'.json')).write_text(json.dumps(rows,indent=2)+'\n')
            summary=dict(trial=label,started_at_utc=trial_start_utc,events=events,
                issued=len(samples),planned=750,successes=sum(x['success'] for x in samples),http_success_ratio=ratio,
                http_status_counts=dict(Counter(str(x['status']) for x in samples)),
                system_errors=sum(not x['success'] for x in samples),dropped_generation=dropped,
                actual_scheduled_rps=len(samples)/150,max_generation_lag_ms=max((1000*(x['started_s']-x['scheduled_s']) for x in samples),default=0),
                payments_issued=len(post),payments_confirmed=len(succeeded),payment_confirmed_ratio=len(succeeded)/len(post) if post else 0,
                response_server_distribution=dict(Counter(x['server'] for x in samples if x['server'])),
                probe_count=len(probes),probe_errors=sum(not p['success'] for p in probes),
                transition_from_stop_request_seconds=transition,transition_from_stopped_confirmation_seconds=transition_after_stopped,
                app_rejoin_from_start_request_seconds=rejoin,latency=delays,source_before=before,source_after=after,
                db_integrity_valid=True,resource_samples=len(resources),nginx_entries=len(nginx),
                goals_met=dict(http_success=ratio>=.99,system_errors=(1-ratio)<.01,
                    payment_confirmed=(len(succeeded)/len(post)>=.99) if post else False,
                    failover=transition is not None and transition<=30,rejoin=rejoin is not None and rejoin<=60,
                    read_p95=delays['GET']['p95_ms'] is not None and delays['GET']['p95_ms']<=500,
                    payment_p95=delays['POST']['p95_ms'] is not None and delays['POST']['p95_ms']<=1000),
                failures=failure)
            report['trials'].append(summary)
            path.write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(dict(event='trial_complete',phase=args.phase,trial=trial_number,issued=len(samples),
                errors=summary['system_errors'],transition_seconds=transition,rejoin_seconds=rejoin,goals=summary['goals_met'])),flush=True)
            if failure or dropped:raise RuntimeError('Incomplete controlled trial; review evidence before another run')
            stop.clear()
        report['completed_at_utc']=datetime.now(timezone.utc).isoformat();report['all_completed']=True
    except BaseException:
        report['interrupted']=True
        raise
    finally:
        stop.set()
        restore_vm(args.phase+'-outer-finally')
        report['final_vm_state']=client.vm()['state']
        path.write_text(json.dumps(report,indent=2)+'\n');log.close()
    print(json.dumps(dict(evidence=str(path.relative_to(ROOT)),all_completed=True,vm_restored=report['final_vm_state'])),flush=True)


if __name__=='__main__':main()
