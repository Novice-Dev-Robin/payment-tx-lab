#!/usr/bin/env python3
"""Finite read-only Mac driver CPU/RSS and VPN-path ICMP measurements. No addresses in output."""
import argparse,json,os,re,subprocess,time
from datetime import datetime,timezone
from pathlib import Path

def main():
    p=argparse.ArgumentParser();p.add_argument('--seconds',type=int,default=2100);args=p.parse_args()
    if not 1<=args.seconds<=3600:raise ValueError('Finite duration required')
    root=Path(__file__).resolve().parents[1]
    inv=json.loads((root/'.tools/terraform/instances.private.json').read_text())
    out=root/'evidence/S2-traffic-growth/driver-observations.ndjson'
    end=time.monotonic()+args.seconds
    while time.monotonic()<end:
        row=dict(at_utc=datetime.now(timezone.utc).isoformat(),host_loadavg=os.getloadavg(),k6_processes=[])
        data=subprocess.check_output(['ps','-axo','pid=,pcpu=,rss=,comm='],text=True)
        for line in data.splitlines():
            fields=line.split(None,3)
            if len(fields)==4 and fields[3].endswith('/k6'):
                row['k6_processes'].append(dict(pid=int(fields[0]),cpu_percent=float(fields[1]),rss_kib=int(fields[2])))
        try:
            r=subprocess.run(['ping','-n','-c','3','-W','1000',inv['web-01']['ip']],capture_output=True,text=True,timeout=8)
            match=re.search(r'= ([\d.]+)/([\d.]+)/([\d.]+)/([\d.]+) ms',r.stdout)
            loss=re.search(r'([\d.]+)% packet loss',r.stdout)
            row['vpn_path_icmp']=dict(exit_code=r.returncode,packet_loss_percent=float(loss[1]) if loss else None,
                min_avg_max_stddev_ms=[float(x) for x in match.groups()] if match else None)
        except subprocess.TimeoutExpired:row['vpn_path_icmp']={'timeout':True}
        with out.open('a') as f:f.write(json.dumps(row)+'\n')
        time.sleep(min(15,max(0,end-time.monotonic())))

if __name__=='__main__':main()
