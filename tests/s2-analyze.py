#!/usr/bin/env python3
"""Cross-check all completed S2 trials and build a reproducible aggregate, without network writes."""
import collections,hashlib,importlib.util,json,re
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('s2',ROOT/'tests/s2-load.py');s2=importlib.util.module_from_spec(spec);spec.loader.exec_module(s2)
EVIDENCE=ROOT/'evidence/S2-traffic-growth'

def aggregate(rows):
    measured=[r for r in rows if r['stage']=='measured']
    post=[r for r in measured if r['method']=='POST']
    def latency(method):
        values=[r['duration_ms'] for r in measured if r['method']==method]
        return dict(count=len(values),**{name:s2.quantile(values,p) for name,p in [('p50_ms',.5),('p95_ms',.95),('p99_ms',.99),('max_ms',1)]})
    return dict(requests=len(measured),success=sum(r['success'] for r in measured),
        system_errors=sum(not r['success'] for r in measured),payments=len(post),
        payments_confirmed=sum(r['payment_confirmed'] for r in post),
        unconfirmed=sum(not r['payment_confirmed'] for r in post),
        intentional_fault_injection=0,business_rejections=sum(r.get('payment_status')=='REJECTED' for r in post),
        latency={method:latency(method) for method in ['GET','POST']},
        app_distribution=dict(collections.Counter(r['server'] for r in measured)))

def main():
    report=dict(generated_at_utc=datetime.now(timezone.utc).isoformat(),profiles={},trials=[],all_cross_checks_passed=False)
    combined=[]
    for phase in ['before','after']:
        for rate in [5,50]:
            paths=sorted(EVIDENCE.glob(f'{phase}-{rate}-*.json'))
            paths=[p for p in paths if re.fullmatch(rf'{phase}-{rate}-\d{{8}}T\d{{6}}Z.json',p.name)]
            if len(paths)!=1:raise ValueError('Exactly one completed report required: '+phase+' '+str(rate))
            path=paths[0];profile=json.loads(path.read_text());assert profile['all_completed'] and len(profile['trials'])==2
            stamp=path.stem.rsplit('-',1)[1]
            all_rows=[];all_nginx=[];all_resources=collections.defaultdict(list)
            for i,trial in enumerate(profile['trials'],1):
                prefix=f'{phase}-{rate}-{i}-{stamp}'
                rows=json.loads((EVIDENCE/(prefix+'-http.json')).read_text())
                nginx=json.loads((EVIDENCE/(prefix+'-nginx.json')).read_text())
                summaries=json.loads((EVIDENCE/(prefix+'-k6-summary.json')).read_text())
                mapping={r['probeId']:r for r in nginx if not '_safety_' in r['probeId'] and not '_confirm_' in r['probeId']}
                assert len(mapping)==len(rows)
                for r in rows:
                    n=mapping[r['probe_id']]
                    assert r['status']==n['status'] and r['request_id']==n['requestId'] and r['server']==n['instance']
                measured=[r for r in rows if r['stage']=='measured']
                values=aggregate(rows)
                assert values['requests']==trial['measured_requests']
                assert values['success']==trial['measured_success']
                assert values['payments_confirmed']==trial['measured_payment_confirmed']
                assert summaries['metrics']['normal_success']['values']['passes']==values['success']
                assert summaries['metrics']['normal_success']['values']['fails']==values['system_errors']
                assert summaries['metrics']['payment_count']['values']['count']==values['payments']
                for method,metric in [('GET','read_wall_ms'),('POST','payment_wall_ms')]:
                    if abs(summaries['metrics'][metric]['values']['p(95)']-values['latency'][method]['p95_ms'])>1e-6:raise ValueError('Raw and k6 p95 mismatch')
                assert trial['source_after']['total_balance']==trial['source_before']['total_balance']
                assert all(trial['source_after'][k]==0 for k in ['ledger_mismatches','status_transfer_mismatches','negative_wallets','pending_payments','unfinished_attempts'])
                values.update(run_id=trial['run_id'],phase=phase,rate=rate,
                    actual_rps=len(measured)/180,committed_payment_tps=values['payments_confirmed']/180,
                    dropped_iterations=trial['dropped_iterations'],k6_exit_code=trial['k6_exit_code'],
                    all_k6_thresholds_passed=all(t.get('ok',False) for metric in summaries['metrics'].values() for t in metric.get('thresholds',{}).values()),
                    source_rows_before={k:v['rows'] for k,v in trial['source_before']['tables'].items()},
                    source_rows_after={k:v['rows'] for k,v in trial['source_after']['tables'].items()},
                    nginx_matched_normal_requests=len(rows))
                normal_nginx=[mapping[r['probe_id']] for r in measured]
                values['nginx_latency']={method:{name:s2.quantile([float(n['seconds'])*1000 for n in normal_nginx if n['method']==method],p)
                    for name,p in [('p50_ms',.5),('p95_ms',.95),('p99_ms',.99),('max_ms',1)]} for method in ['GET','POST']}
                resources=json.loads((EVIDENCE/(prefix+'-resources.json')).read_text())
                window_start=min(datetime.fromisoformat(r['started_at_utc'].replace('Z','+00:00')) for r in measured)
                window_end=window_start+timedelta(seconds=180)
                resources={role:[x for x in samples if x.get('at_utc') and window_start<=datetime.fromisoformat(x['at_utc'])<window_end] for role,samples in resources.items()}
                values['resources']={role:dict(samples=len(samples),collection_errors=sum('collection_error' in x for x in samples),
                    cpu_percent_peak=max((float(x.get('container',{}).get('CPUPerc','0%').rstrip('%')) for x in samples),default=None),
                    cpu_percent_median=s2.quantile([float(x['container']['CPUPerc'].rstrip('%')) for x in samples if 'container' in x],.5),
                    db_connections_peak=max((x['db_activity']['connections'] for x in samples if 'db_activity' in x),default=None),
                    db_lock_waiters_peak=max((x['db_activity']['lock_waits'] for x in samples if 'db_activity' in x),default=None))
                    for role,samples in resources.items()}
                report['trials'].append(values)
                all_rows+=rows;all_nginx+=normal_nginx
                for role,samples in resources.items():all_resources[role]+=samples
            values=aggregate(all_rows)
            values.update(actual_rps=values['requests']/360,committed_payment_tps=values['payments_confirmed']/360)
            values['nginx_latency']={method:{name:s2.quantile([float(n['seconds'])*1000 for n in all_nginx if n['method']==method],p)
                for name,p in [('p50_ms',.5),('p95_ms',.95),('p99_ms',.99),('max_ms',1)]} for method in ['GET','POST']}
            values['resources']={role:dict(samples=len(samples),collection_errors=sum('collection_error' in x for x in samples),
                cpu_percent_peak=max((float(x.get('container',{}).get('CPUPerc','0%').rstrip('%')) for x in samples),default=None),
                cpu_percent_median=s2.quantile([float(x['container']['CPUPerc'].rstrip('%')) for x in samples if 'container' in x],.5),
                db_connections_peak=max((x['db_activity']['connections'] for x in samples if 'db_activity' in x),default=None),
                db_lock_waiters_peak=max((x['db_activity']['lock_waits'] for x in samples if 'db_activity' in x),default=None)) for role,samples in all_resources.items()}
            report['profiles'][phase+'_'+str(rate)]=values
            combined+=all_rows
    report['total_measured']=aggregate(combined)
    report['total_warmup_requests']=sum(r['stage']=='warmup' for r in combined)
    report['total_all_payments']=sum(r['method']=='POST' for r in combined)
    report['total_all_http_requests']=len(combined)
    report['all_cross_checks_passed']=True
    if (EVIDENCE/'interruption.json').exists():
        incident=json.loads((EVIDENCE/'interruption.json').read_text())
        report['interrupted_trial_separately_preserved']={k:incident[k] for k in ['run_id','status','full_180_second_measurement','dropped_iterations','measured_k6_success','measured_k6_payment_confirmation','confirmed_in_database','late_lookup_confirmed','late_lookup_not_registered']}
    report['analysis_script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    path=EVIDENCE/'summary.json';path.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'evidence':str(path.relative_to(ROOT)),**report},ensure_ascii=False))

if __name__=='__main__':main()
