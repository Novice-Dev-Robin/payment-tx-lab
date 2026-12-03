#!/usr/bin/env python3
"""Finite k6 S2 tests. No reset, VM power action, or Terraform mutation. Default inspection only."""
import argparse,collections,concurrent.futures,hashlib,importlib.util,json,os,re,shlex,stat,subprocess,time,urllib.request
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def quantile(values,p):
    if not values:return None
    a=sorted(values);index=(len(a)-1)*p;lo=int(index);hi=min(lo+1,len(a)-1)
    return a[lo]+(a[hi]-a[lo])*(index-lo)

def parse_console(path):
    rows=[]
    for line in path.read_text().splitlines():
        if 'msg=' in line:
            message=json.JSONDecoder().raw_decode(line.split('msg=',1)[1])[0]
        else:message=line
        try:row=json.loads(message)
        except (ValueError,TypeError):continue
        if isinstance(row,dict) and 'probe_id' in row:rows.append(row)
    if len({r['probe_id'] for r in rows})!=len(rows):raise ValueError('Duplicate iteration IDs')
    return rows

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--phase',choices=['before','after'],required=True)
    p.add_argument('--rate',type=int,choices=[5,50],required=True);p.add_argument('--execute',action='store_true');args=p.parse_args()
    os.umask(0o077)
    inv_path=ROOT/'.tools/terraform/instances.private.json'
    if stat.S_IMODE(inv_path.stat().st_mode)!=0o600:raise ValueError('Inventory must be 600')
    inv=json.loads(inv_path.read_text())
    key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('SSH key must be 600')
    db=load('db_s2',ROOT/'scripts/db-recovery.py')
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory=ROOT/'.tools/S2'/f'{args.phase}-{args.rate}-{stamp}';directory.mkdir(parents=True,exist_ok=False)
    evidence=ROOT/'evidence/S2-traffic-growth';evidence.mkdir(parents=True,exist_ok=True)
    def scrub(text):
        for role,e in inv.items():text=text.replace(e['ip'],role).replace(e['id'],'[RESOURCE_ID]')
        return text
    def ssh(role,command,source=None,timeout=60):
        opts=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','IdentitiesOnly=yes','-o','ConnectTimeout=5','-i',str(key)]
        if inv[role].get('host_key_alias'):opts+=['-o','HostKeyAlias='+inv[role]['host_key_alias']]
        result=subprocess.run(['ssh',*opts,'ubuntu@'+inv[role]['ip'],shlex.join(command)],input=source,text=True,capture_output=True,timeout=timeout)
        if result.returncode:
            with (directory/('ssh-failure-'+role+'.private.log')).open('a') as f:f.write(result.stdout+'\n'+result.stderr+'\n')
            raise RuntimeError('SSH inspection failed for '+role)
        return result.stdout.strip()
    def sql(statement):return ssh('db-01',['sudo','-n',*db.psql_args(db.SOURCE)],statement)
    def snapshot():
        value=json.loads(sql(db.manifest_sql()));db.check_manifest(value);return value
    base='http://'+inv['web-01']['ip']
    def dashboard():
        with urllib.request.urlopen(base+'/api/dashboard',timeout=15) as r:return json.load(r)
    state=dashboard();assert state['validation']['valid']
    wallets={w['role']:w for w in state['wallets']}
    assert wallets['BUYER']['balance']>=args.rate*21*2+1000
    binary=ROOT/'.tools/k6/k6';version=subprocess.check_output([str(binary),'version'],text=True).strip()
    assert 'v1.8.3' in version
    if not args.execute:
        print(json.dumps(dict(inspection_only=True,version=version,rate=args.rate,balance_sufficient=True)));return
    report=dict(started_at_utc=db.utc(),phase=args.phase,rate=args.rate,trials=[],all_completed=False,
      conditions=dict(warmup_seconds=30,drain_gap_seconds=5,measured_seconds=180,read_percent=90,payment_percent=10,
        amount=1,driver='Mac native ARM64 k6 over OpenVPN',trials=2,max_vus=150,preallocated_vus=100,
        http_timeout_seconds=15,confirmation_deadline_seconds=30,data_reset=False,random_seed='none; deterministic iteration modulo 10',
        goals=dict(http_success_min=.99,system_error_max_exclusive=.01,payment_confirmation_min=.99,read_p95_ms=500,payment_p95_ms=1000)),
      k6_version=version,source_hashes={str(f.relative_to(ROOT)):hashlib.sha256(f.read_bytes()).hexdigest() for f in [Path(__file__).resolve(),ROOT/'tests/k6/mixed.js',ROOT/'tests/s2-monitor.py']})
    report_path=evidence/f'{args.phase}-{args.rate}-{stamp}.json'
    def save():report_path.write_text(json.dumps(report,indent=2)+'\n')
    save()
    for trial in [1,2]:
        run=f's2_{stamp}_{args.phase}_{args.rate}_{trial}'
        trialdir=directory/str(trial);trialdir.mkdir()
        before=snapshot()
        # Capture immutable images/config and DB settings without environment/addresses.
        images={role:json.loads(ssh(role,['sudo','-n','docker','inspect',name,'--format','{{json .Image}}'])) for role,name in [('web-01','payment-lab-web'),('app-01','payment-lab-app'),('app-02','payment-lab-app'),('db-01','payment-lab-db')]}
        assert images['app-01']==images['app-02']
        config=ssh('web-01',['sudo','-n','docker','exec','payment-lab-web','cat','/etc/nginx/conf.d/default.conf'])
        settings=json.loads(sql("SELECT json_object_agg(name,setting) FROM pg_settings WHERE name IN ('max_connections','shared_buffers','work_mem','fsync','synchronous_commit','full_page_writes');"))
        started=db.utc();print(json.dumps(dict(event='trial_started',run=run,at_utc=started)),flush=True)
        sampler=(ROOT/'tests/s2-monitor.py').read_text()
        pool=concurrent.futures.ThreadPoolExecutor(max_workers=4)
        monitor={role:pool.submit(ssh,role,['sudo','-n','python3','-','--container',name,'--seconds','230'],sampler,250) for role,name in [('web-01','payment-lab-web'),('app-01','payment-lab-app'),('app-02','payment-lab-app'),('db-01','payment-lab-db')]}
        env={**os.environ,'BASE_URL':base,'RATE':str(args.rate),'RUN_ID':run,'BUYER_ID':wallets['BUYER']['id'],'MERCHANT_ID':wallets['MERCHANT']['id'],'SUMMARY_FILE':str(trialdir/'summary.json'),'K6_NO_USAGE_REPORT':'true','K6_NO_COLOR':'true'}
        cmd=[str(binary),'run','--quiet','--no-color','--console-output',str(trialdir/'requests.log'),'--out','json='+str(trialdir/'metrics.ndjson'),str(ROOT/'tests/k6/mixed.js')]
        last=0;health_failures=0;probes=[];origin=time.monotonic();safety=[]
        with (trialdir/'k6.private.log').open('w') as out:
            process=subprocess.Popen(cmd,env=env,stdout=out,stderr=out)
            sleep_guard=subprocess.Popen(['/usr/bin/caffeinate','-i','-w',str(process.pid)],stdout=out,stderr=out)
            try:
                while process.poll() is None:
                    elapsed=time.monotonic()-origin
                    if elapsed-last>=30:
                        print(json.dumps(dict(event='progress',run=run,elapsed_seconds=round(elapsed))),flush=True);last=elapsed
                    t=time.monotonic()
                    try:
                        request=urllib.request.Request(base+'/api/health/ready',headers={'X-Lab-Probe-Id':run+'_safety_'+str(len(probes))})
                        with urllib.request.urlopen(request,timeout=5) as r:
                            good=r.status==200 and json.load(r).get('status')=='UP'
                        health_failures=0 if good else health_failures+1
                        probes.append(dict(at_utc=db.utc(),success=good,duration_ms=(time.monotonic()-t)*1000))
                    except Exception:
                        health_failures+=1;probes.append(dict(at_utc=db.utc(),success=False,duration_ms=(time.monotonic()-t)*1000))
                    if health_failures>=5 or elapsed>270:
                        safety.append('readiness_failure_limit' if health_failures>=5 else 'finite_time_limit');process.terminate();break
                    time.sleep(5)
                process.wait(timeout=40)
            finally:
                if process.poll() is None:process.kill();process.wait()
                try:sleep_guard.wait(timeout=5)
                except subprocess.TimeoutExpired:sleep_guard.terminate();sleep_guard.wait(timeout=5)
        resources={}
        for role,future in monitor.items():
            try:resources[role]=[json.loads(line) for line in future.result().splitlines()]
            except Exception as e:resources[role]=[dict(collection_error=type(e).__name__)]
        pool.shutdown(wait=True)
        rows=parse_console(trialdir/'requests.log')
        summary=json.loads((trialdir/'summary.json').read_text())
        after=snapshot()
        post=[r for r in rows if r['method']=='POST']
        key_prefix=run+'_'
        verified=json.loads(sql("SELECT json_build_object('payments',count(*),'succeeded',count(*) FILTER(WHERE status='SUCCEEDED'),'transfers',(SELECT count(*) FROM transfers t JOIN payments p ON p.id=t.payment_id WHERE p.request_key LIKE '"+key_prefix+"%'),'attempts',(SELECT count(*) FROM payment_attempts a JOIN payments p ON p.id=a.payment_id WHERE p.request_key LIKE '"+key_prefix+"%')) FROM payments WHERE request_key LIKE '"+key_prefix+"%';"))
        logs=ssh('web-01',['sudo','-n','docker','logs','--since',started,'payment-lab-web'],timeout=60)
        nginx=[]
        for line in logs.splitlines():
            try:row=json.loads(scrub(line))
            except ValueError:continue
            if row.get('probeId','').startswith(run):nginx.append(row)
        measured=[r for r in rows if r['stage']=='measured']
        latency={method:{'count':len([r for r in measured if r['method']==method]),**{label:quantile([r['duration_ms'] for r in measured if r['method']==method],p) for label,p in [('p50_ms',.5),('p95_ms',.95),('p99_ms',.99),('max_ms',1)]}} for method in ['GET','POST']}
        result=dict(run_id=run,started_at_utc=started,completed_at_utc=db.utc(),k6_exit_code=process.returncode,safety_aborts=safety,
          images=images,nginx_sha256=hashlib.sha256(config.encode()).hexdigest(),db_settings=settings,source_before=before,source_after=after,
          measured_requests=len(measured),expected_measured_requests=args.rate*180,measured_success=sum(r['success'] for r in measured),
          measured_payment_confirmed=sum(r['payment_confirmed'] is True for r in measured),measured_payments=sum(r['method']=='POST' for r in measured),
          all_post_database_verification=verified,latency=latency,app_distribution=dict(collections.Counter(r['server'] for r in measured)),
          logged_post_without_registered_payment=len(post)-verified['payments'],
          dropped_iterations=summary['metrics'].get('dropped_iterations',{}).get('values',{}).get('count',0),
          confirmation_poll_requests=sum(r['confirmation_polls'] for r in rows))
        prefix=f'{args.phase}-{args.rate}-{trial}-{stamp}'
        for name,value in [('http',rows),('resources',resources),('nginx',nginx),('safety-probes',probes),('k6-summary',summary)]:
            (evidence/f'{prefix}-{name}.json').write_text(scrub(json.dumps(value,indent=2))+'\n')
        # Raw time-series output is retained, with private endpoint strings replaced.
        with (trialdir/'metrics.ndjson').open() as source,(evidence/f'{prefix}-k6-metrics.ndjson').open('w') as output:
            for line in source:output.write(scrub(line))
        report['trials'].append(result);save()
        print(json.dumps(dict(event='trial_completed',run=run,metrics={k:result[k] for k in ['k6_exit_code','measured_requests','measured_success','latency','dropped_iterations','app_distribution']})),flush=True)
        # Persist all observations BEFORE integrity or generation checks can fail.
        if not verified['payments']==verified['succeeded']==verified['transfers']==verified['attempts']:
            raise RuntimeError('Registered payment/transfer/attempt mismatch; evidence retained')
        if after['total_balance']!=before['total_balance'] or after['tables']['transfers']['rows']-before['tables']['transfers']['rows']!=verified['transfers']:
            raise RuntimeError('Ledger delta mismatch; evidence retained')
        if safety or process.returncode not in [0,99]:raise RuntimeError('Safety abort or unexpected k6 exit; inspect retained evidence')
    report['all_completed']=True;report['completed_at_utc']=db.utc();save()
    print(json.dumps(dict(event='profile_completed',report=str(report_path.relative_to(ROOT)))),flush=True)

if __name__=='__main__':main()
