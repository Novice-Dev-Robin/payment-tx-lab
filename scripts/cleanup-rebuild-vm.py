#!/usr/bin/env python3
"""Inspect one backed-up lab VM; --execute permanently expunges it AFTER Terraform destroy.

Requires separate human approval of the four VM/root-disk deletion scope. Never
destroys active VMs, removes arbitrary volumes or changes Terraform ownership.
"""
import argparse
import base64
from datetime import datetime, timezone
import hashlib
import hmac
import importlib.util
import json
import os
from pathlib import Path
import stat
import time
import urllib.parse
import urllib.request

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scope-dir',type=Path,required=True)
    parser.add_argument('--role',choices=['web-01','app-01','app-02','db-01'],required=True)
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args();os.umask(0o077)
    directory=args.scope_dir.resolve()
    if directory.parent != (ROOT/'.tools/rebuild').resolve():parser.error('Require a preserved rebuild backup directory')
    spec=importlib.util.spec_from_file_location('prep',ROOT/'scripts/prepare-rebuild.py')
    prep=importlib.util.module_from_spec(spec);spec.loader.exec_module(prep)
    inventory=json.loads((directory/'instances.private.json').read_text())
    old_state=json.loads((directory/'terraform.tfstate').read_text())
    targets=prep.managed_targets(old_state,inventory);target=targets[args.role]
    manifest=json.loads((directory/'manifest.json').read_text())
    if prep.digest(directory/'database.dump')!=manifest['sha256']:raise ValueError('Off-host backup SHA mismatch')
    preparation=json.loads((ROOT/'evidence/terraform'/('rebuild-preparation-'+directory.name.upper()+'.json')).read_text())
    if not preparation['all_passed'] or not preparation['isolated_restore']['pre_probe_manifest_matches']:
        raise ValueError('Require a successfully restored snapshot')
    current=json.loads((ROOT/'terraform/terraform.tfstate').read_text())
    active_in_state=any(i['attributes'].get('id')==target['id'] for r in current.get('resources',[])
                        if r.get('mode')=='managed' for i in r.get('instances',[]))
    if args.execute and active_in_state:raise ValueError('Target is still Terraform managed; refuse expunge')
    path=Path.home()/'.config/payment-lab/cloudstack-credentials.json'
    if stat.S_IMODE(path.stat().st_mode)&0o077:raise ValueError('Credentials must be private')
    credentials=json.loads(path.read_text())

    def api(command,**kwargs):
        allowed={'listVirtualMachines','listVolumes','queryAsyncJobResult'}
        if args.execute:allowed.add('expungeVirtualMachine')
        if command not in allowed:raise ValueError('API allowlist violation')
        if command=='expungeVirtualMachine' and kwargs!={'id':target['id']}:raise ValueError('Unexpected expunge target')
        values=dict(command=command,response='json',apikey=credentials['api_key'],**kwargs)
        canonical='&'.join(k.lower()+'='+urllib.parse.quote(str(v),safe='').lower() for k,v in sorted(values.items()))
        values['signature']=base64.b64encode(hmac.new(credentials['secret_key'].encode(),canonical.encode(),hashlib.sha1).digest()).decode()
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*a,**kw):return None
        request=urllib.request.Request('https://dku.kloud.zone/client/api',data=urllib.parse.urlencode(values).encode(),method='POST')
        with urllib.request.build_opener(NoRedirect).open(request,timeout=30) as response:
            return json.load(response)[command.lower()+'response']

    def observe():
        rows=[]
        for parameters in ({'id':target['id']},{'id':target['id'],'state':'Destroyed'}):
            rows+=api('listVirtualMachines',**parameters).get('virtualmachine',[])
        vms=list({v['id']:v for v in rows}.values())
        volumes=api('listVolumes',virtualmachineid=target['id'],page=1,pagesize=500).get('volume',[])
        if any(v['id']!=target['id'] or v['name']!=target['name'] for v in vms):raise ValueError('VM identity mismatch')
        if len(volumes)>1 or any(v.get('virtualmachineid')!=target['id'] or v['type']!='ROOT' or v['size']!=20*1024**3 for v in volumes):
            raise ValueError('Unexpected disk scope')
        return vms,volumes

    vms,volumes=observe()
    result=dict(checked_at_utc=datetime.now(timezone.utc).isoformat(),role=args.role,execute_requested=args.execute,
                active_in_terraform_state=active_in_state,states=[v['state'] for v in vms],root_volumes=len(volumes),
                off_host_backup_hash_verified=True)
    if args.execute:
        if any(v['state']!='Destroyed' for v in vms):raise ValueError('Only already Destroyed VMs may be expunged')
        if not vms and volumes:raise ValueError('Orphan disk requires separate review')
        if vms:
            receipt=directory/('expunge-'+args.role+'.private.json')
            # x prevents resubmitting an uncertain operation, including a failed job.
            with receipt.open('x') as handle:json.dump(dict(target_id=target['id'],submitted_at_utc=result['checked_at_utc']),handle)
            answer=api('expungeVirtualMachine',id=target['id'])
            receipt.write_text(json.dumps(answer))
            if answer.get('jobid'):
                for _ in range(90):
                    job=api('queryAsyncJobResult',jobid=answer['jobid'])
                    if job.get('jobstatus')==1:break
                    if job.get('jobstatus')==2:raise RuntimeError('Expunge job failed; inspect before retry')
                    time.sleep(2)
                else:raise RuntimeError('Job pending; do not resubmit')
            elif answer.get('success') is not True:raise RuntimeError('Unknown outcome; do not resubmit')
            remaining_vms,remaining_disks=observe()
            if remaining_vms or remaining_disks:raise RuntimeError('Resources still visible; inspect before retry')
        result['result']='retired VM and attached ROOT disk absent'
    else:result['result']='inspection only; no mutation submitted'
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    (ROOT/'evidence/terraform'/('rebuild-cleanup-'+args.role+'-'+stamp+'.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result))


if __name__=='__main__':
    try:main()
    except Exception as error:raise SystemExit('Rebuild cleanup stopped: '+type(error).__name__+'; inspect private state before retry') from None
