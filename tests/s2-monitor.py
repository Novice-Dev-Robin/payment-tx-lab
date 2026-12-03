#!/usr/bin/env python3
"""Read-only, finite VM sampler; launched via strict SSH by s2-load.py."""
import argparse,json,os,subprocess,time
from datetime import datetime,timezone

ACTIVITY="""SELECT json_build_object(
 'connections',count(*),'active',count(*) FILTER(WHERE state='active'),
 'lock_waits',count(*) FILTER(WHERE wait_event_type='Lock'),
 'waits',(SELECT coalesce(json_agg(w),'[]') FROM (SELECT state,wait_event_type,wait_event,count(*) FROM pg_stat_activity WHERE datname=current_database() GROUP BY 1,2,3) w),
 'active_queries',(SELECT coalesce(json_agg(q),'[]') FROM (SELECT left(query,160) query,count(*),max(extract(epoch FROM clock_timestamp()-query_start)) age_s FROM pg_stat_activity WHERE datname=current_database() AND state='active' AND pid<>pg_backend_pid() GROUP BY 1 ORDER BY 2 DESC LIMIT 8) q))
 FROM pg_stat_activity WHERE datname=current_database();"""

def main():
    p=argparse.ArgumentParser();p.add_argument('--container',required=True);p.add_argument('--seconds',type=int,default=240)
    args=p.parse_args()
    if args.container not in ['payment-lab-web','payment-lab-app','payment-lab-db'] or not 1<=args.seconds<=300:raise ValueError('Invalid sampler scope')
    end=time.monotonic()+args.seconds
    while time.monotonic()<end:
        tick=time.monotonic()
        row=dict(at_utc=datetime.now(timezone.utc).isoformat(),loadavg=os.getloadavg(),host_memory={})
        try:
            with open('/proc/meminfo') as f:
                for line in f:
                    if line.split(':')[0] in ['MemTotal','MemAvailable','SwapTotal','SwapFree']:row['host_memory'][line.split(':')[0]]=line.split(':')[1].strip()
            result=subprocess.run(['docker','stats','--no-stream','--format','{{json .}}',args.container],capture_output=True,text=True,timeout=8)
            value=json.loads(result.stdout)
            row['container']={k:value.get(k) for k in ['CPUPerc','MemUsage','MemPerc','PIDs','BlockIO','NetIO']}
            if args.container=='payment-lab-db':
                r=subprocess.run(['docker','exec','-i','--user','postgres',args.container,'psql','-XqAt','-U','postgres','-d','payment_lab_test','-v','ON_ERROR_STOP=1'],input=ACTIVITY,capture_output=True,text=True,timeout=8)
                row['db_activity']=json.loads(r.stdout)
        except Exception as e:row['collection_error']=type(e).__name__
        print(json.dumps(row),flush=True)
        time.sleep(max(0,3-(time.monotonic()-tick)))

if __name__=='__main__':main()
