#!/usr/bin/env python3
"""S1 power operations: only current Terraform-managed app-01, never destroy."""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import time
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
API='https://dku.kloud.zone/client/api'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def validate_target(inventory,state,role='app-01'):
    if role!='app-01': raise ValueError('Only app-01 is authorized for S1 power operations')
    managed=[i['attributes'] for r in state['resources']
        if r.get('mode')=='managed' and r['type']=='cloudstack_instance' and r['name']=='lab'
        for i in r['instances'] if i['index_key']==role]
    if len(managed)!=1 or managed[0]['id']!=inventory[role]['id']:
        raise ValueError('Inventory must exactly match Terraform-managed app-01')
    if managed[0]['ip_address']!=inventory[role]['ip']:
        raise ValueError('Terraform and inventory IP differ')
    if inventory['app-01']['id']==inventory['app-02']['id']:
        raise ValueError('Two different app VM IDs are required')
    return managed[0]


class CloudPower:
    def __init__(self,receipt_dir,notify=lambda *args,**kwargs:None):
        self.inventory=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
        self.target=validate_target(self.inventory,json.loads((ROOT/'terraform/terraform.tfstate').read_text()))
        path=Path.home()/'.config/payment-lab/cloudstack-credentials.json'
        if stat.S_IMODE(path.stat().st_mode)&0o077: raise ValueError('Credentials must have mode 600')
        self.credentials=json.loads(path.read_text())
        self.receipt_dir=Path(receipt_dir);self.receipt_dir.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.notify=notify

    def api(self,command,**kwargs):
        if command not in {'listApis','listVirtualMachines','queryAsyncJobResult','stopVirtualMachine','startVirtualMachine'}:
            raise ValueError('API allowlist violation')
        if command in {'stopVirtualMachine','startVirtualMachine'} and kwargs!={'id':self.target['id']}:
            raise ValueError('Power operation target must be current app-01 only')
        params=dict(command=command,response='json',apikey=self.credentials['api_key'],**kwargs)
        canonical='&'.join(k.lower()+'='+urllib.parse.quote(str(v),safe='').lower() for k,v in sorted(params.items()))
        params['signature']=base64.b64encode(hmac.new(self.credentials['secret_key'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
        req=urllib.request.Request(API,data=urllib.parse.urlencode(params).encode(),method='POST')
        try:
            with urllib.request.build_opener(NoRedirect).open(req,timeout=20) as response:
                return json.load(response)[command.lower()+'response']
        except Exception:
            # No raw request, signature, credential, error URL or provider body is printed.
            raise RuntimeError('Cloud API outcome uncertain; inspect state before any mutation retry') from None

    def vm(self):
        vms=self.api('listVirtualMachines',id=self.target['id']).get('virtualmachine',[])
        if len(vms)!=1 or vms[0]['id']!=self.target['id'] or vms[0]['name']!=self.target['name']:
            raise ValueError('Unexpected VM identity; refuse power operation')
        return vms[0]

    def preflight(self):
        apis=self.api('listApis').get('api',[])
        required=['stopVirtualMachine','startVirtualMachine','queryAsyncJobResult']
        for name in required:
            candidates=[a for a in apis if a['name']==name]
            if len(candidates)!=1: raise ValueError('Required API unavailable: '+name)
        states={}
        for role,entry in self.inventory.items():
            vms=self.api('listVirtualMachines',id=entry['id']).get('virtualmachine',[])
            if len(vms)!=1 or vms[0]['id']!=entry['id'] or vms[0]['state']!='Running':
                raise ValueError('All four expected VMs must be Running before S1')
            states[role]=vms[0]['state']
        self.vm()
        return dict(states=states,required_api_available=required,target_verified_against_terraform=True)

    def power(self,action,label):
        command,initial,expected={'stop':('stopVirtualMachine','Running','Stopped'),
                                  'start':('startVirtualMachine','Stopped','Running')}[action]
        vm=self.vm()
        if vm['state']==expected: return {'already_in_expected_state':True,'state':expected}
        if vm['state']!=initial: raise ValueError('Unexpected VM state; inspect pending power job')
        receipt=dict(command=command,role='app-01',id=self.target['id'],
                     submitted_at_utc=datetime.now(timezone.utc).isoformat())
        path=self.receipt_dir/(label+'-'+action+'.private.json')
        if path.exists(): raise ValueError('Power submission receipt already exists; never resubmit blindly')
        path.write_text(json.dumps(receipt));path.chmod(0o600)
        self.notify(action+'_requested')
        result=self.api(command,id=self.target['id'])
        receipt['response']=result;path.write_text(json.dumps(receipt))
        jobid=result.get('jobid')
        if not jobid and result.get('success') is not True:
            raise RuntimeError('Power result unknown; inspect VM state')
        deadline=time.monotonic()+180
        if jobid:
            while True:
                job=self.api('queryAsyncJobResult',jobid=jobid)
                if job['jobstatus']==1: break
                if job['jobstatus']==2: raise RuntimeError('Cloud power job failed; inspect state')
                if time.monotonic()>deadline: raise RuntimeError('Cloud power job still pending; do not resubmit')
                time.sleep(1)
        while True:
            state=self.vm()['state']
            if state==expected:break
            if time.monotonic()>deadline:raise RuntimeError('Expected VM state not observed; do not resubmit')
            time.sleep(1)
        self.notify(action+'_confirmed',state=expected)
        return dict(state=expected,async_job_completed=bool(jobid),graceful=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recover-only',action='store_true')
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    os.umask(0o077)
    client=CloudPower(ROOT/'.tools/S1/manual-recovery')
    if args.recover_only and args.execute:
        print(json.dumps(client.power('start',datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))))
    elif args.recover_only: print(json.dumps(dict(role='app-01',state=client.vm()['state'],inspection_only=True)))
    else: print(json.dumps(client.preflight()))
