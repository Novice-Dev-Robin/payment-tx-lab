#!/usr/bin/env python3
"""Roll an immutable backend image through app-01/app-02. Old containers and data are retained."""
import argparse,hashlib,importlib.util,json,os,re,shlex,stat,subprocess,time,urllib.request
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive',type=Path,required=True);p.add_argument('--image',required=True)
    p.add_argument('--expected-old-image',required=True);p.add_argument('--execute',action='store_true');args=p.parse_args()
    for value in [args.image,args.expected_old_image]:
        if not value.startswith('sha256:') or len(value)!=71 or any(c not in '0123456789abcdef' for c in value[7:]):raise ValueError('Explicit immutable image IDs required')
    if not args.archive.is_file():raise ValueError('Archive missing')
    os.umask(0o077)
    inv_path=ROOT/'.tools/terraform/instances.private.json';key=Path.home()/'.ssh/payment-lab_ed25519'
    if stat.S_IMODE(inv_path.stat().st_mode)!=0o600 or stat.S_IMODE(key.stat().st_mode)!=0o600:raise ValueError('Inventory and key must have mode 600')
    inv=json.loads(inv_path.read_text());stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    private=ROOT/'.tools/S2'/('rollout-'+stamp);private.mkdir(parents=True,exist_ok=False)
    def opts(role):
        values=['-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','IdentitiesOnly=yes','-o','ConnectTimeout=5','-i',str(key)]
        return values+(['-o','HostKeyAlias='+inv[role]['host_key_alias']] if inv[role].get('host_key_alias') else [])
    def ssh(role,command,source=None,timeout=60,check=True):
        r=subprocess.run(['ssh',*opts(role),'ubuntu@'+inv[role]['ip'],shlex.join(command)],input=source,text=True,capture_output=True,timeout=timeout)
        with (private/'execution.private.log').open('a') as f:f.write(r.stdout+'\n'+r.stderr+'\n')
        if check and r.returncode:raise RuntimeError('Rollout command failed for '+role+'; inspect private log')
        return r.stdout.strip()
    def http(role,path,port=8080):
        return json.loads(ssh(role,['python3','-c',"import json,sys,urllib.request;print(json.dumps(json.load(urllib.request.urlopen('http://127.0.0.1:'+sys.argv[1]+'/api'+sys.argv[2],timeout=15))))",str(port),path]))
    def state(role):return json.loads(ssh(role,['sudo','-n','docker','inspect','payment-lab-app','--format','{{json .}}']))
    spec=importlib.util.spec_from_file_location('db_rollout',ROOT/'scripts/db-recovery.py');db=importlib.util.module_from_spec(spec);spec.loader.exec_module(db)
    def snapshot():
        value=json.loads(ssh('db-01',['sudo','-n',*db.psql_args(db.SOURCE)],db.manifest_sql()));db.check_manifest(value);return value
    before=snapshot()
    for role in ['app-01','app-02']:
        x=state(role)
        if not x['State']['Running'] or x['Image']!=args.expected_old_image:raise ValueError('Current image/state mismatch for '+role)
        if 'DB_MIGRATION_ENABLED=false' not in x['Config']['Env']:raise ValueError('Runtime migration must be disabled')
        if x['HostConfig']['Memory']!=1468006400 or x['HostConfig']['NetworkMode']!='host':raise ValueError('Unexpected runtime limits/network')
    if not args.execute:
        print(json.dumps(dict(inspection_only=True,old_image_matches_both=True,data_valid=True)));return
    # The S2 comparison must finish on the old image before any rollout begins.
    for rate in [5,50]:
        profiles=sorted(x for x in (ROOT/'evidence/S2-traffic-growth').glob('before-'+str(rate)+'-*.json') if re.fullmatch(r'before-'+str(rate)+r'-\d{8}T\d{6}Z.json',x.name))
        if not profiles or not json.loads(profiles[-1].read_text())['all_completed']:raise ValueError('Before-change trials incomplete')
    sha=hashlib.sha256(args.archive.read_bytes()).hexdigest()
    report=dict(started_at_utc=db.utc(),old_image=args.expected_old_image,new_image=args.image,archive_sha256=sha,
        roles={},source_before=before,completed=False,measurement_window=False)
    out=ROOT/'evidence/S2-traffic-growth'/('app-rollout-'+stamp+'.json')
    def save():out.write_text(json.dumps(report,indent=2)+'\n')
    save()
    for role in ['app-01','app-02']:
        print(json.dumps(dict(event='rollout_started',role=role,at_utc=db.utc())),flush=True)
        target='/home/ubuntu/payment-lab-back-s2-'+stamp.lower()+'.tar'
        subprocess.run(['scp','-q',*opts(role),str(args.archive),'ubuntu@'+inv[role]['ip']+':'+target],capture_output=True,check=True,timeout=180)
        if ssh(role,['sha256sum',target]).split()[0]!=sha:raise ValueError('Transferred archive hash mismatch')
        ssh(role,['sudo','-n','docker','load','-i',target],timeout=180)
        if ssh(role,['sudo','-n','docker','image','inspect','payment-lab-back:s2','--format','{{.Id}}'])!=args.image:raise ValueError('Loaded image mismatch')
        candidate='payment-lab-app-s2-check-'+stamp.lower()
        # Test the new image beside the old app, using only loopback and GETs.
        ssh(role,['sudo','-n','docker','run','-d','--name',candidate,'--network','host','--read-only','--tmpfs','/tmp:rw,nosuid,noexec,size=128m',
            '--cap-drop','ALL','--security-opt','no-new-privileges','--memory','1400m','--env-file','/etc/payment-lab/app.env',
            '-e','SERVER_ADDRESS=127.0.0.1','-e','SERVER_PORT=18081','-e','APP_INSTANCE_ID='+role,args.image])
        try:
            for _ in range(45):
                try:
                    if http(role,'/health/ready',18081)['status']=='UP':break
                except RuntimeError:pass
                time.sleep(2)
            else:raise RuntimeError('Candidate readiness failed')
            new=http(role,'/dashboard',18081);reference=http(role,'/validation',18081)
            if not new['validation']['valid'] or not new['wallets'] or new['validation']['source']!='DATABASE':raise ValueError('Candidate validation failed')
            # Independent legacy validator is retained as the comparison oracle.
            for field in ['valid','initialTotal','currentTotal','walletChecks','violations','pendingPayments','unfinishedAttempts','source']:
                if new['validation'][field]!=reference[field]:raise ValueError('Independent validator mismatch: '+field)
        finally:ssh(role,['sudo','-n','docker','stop','--time','10',candidate])
        old='payment-lab-app-before-s2-'+stamp.lower()
        ssh(role,['sudo','-n','docker','stop','--time','15','payment-lab-app'])
        ssh(role,['sudo','-n','docker','rename','payment-lab-app',old])
        try:
            ssh(role,['sudo','-n','docker','tag',args.image,'payment-lab-back:local'])
            ssh(role,['sudo','-n','bash','/opt/payment-lab/deploy-app.sh','/etc/payment-lab/app.env',role])
            for _ in range(45):
                try:
                    if http(role,'/health/ready')['status']=='UP':break
                except RuntimeError:pass
                time.sleep(2)
            else:raise RuntimeError('Replacement readiness failed')
            current=state(role)
            if not current['State']['Running'] or current['Image']!=args.image:raise ValueError('Replacement state/image mismatch')
            if not http(role,'/dashboard')['validation']['valid']:raise ValueError('Replacement validation failed')
        except Exception:
            ssh(role,['sudo','-n','docker','stop','payment-lab-app'],check=False)
            ssh(role,['sudo','-n','docker','rename','payment-lab-app','payment-lab-app-failed-s2-'+stamp.lower()],check=False)
            ssh(role,['sudo','-n','docker','rename',old,'payment-lab-app'])
            ssh(role,['sudo','-n','docker','tag',args.expected_old_image,'payment-lab-back:local'])
            ssh(role,['sudo','-n','docker','start','payment-lab-app'])
            raise
        report['roles'][role]=dict(completed_at_utc=db.utc(),image_id=args.image,archive_sha256=sha,
            deployment_script_sha256=hashlib.sha256((ROOT/'scripts/deploy-app.sh').read_bytes()).hexdigest(),
            previous_container_preserved=old,candidate_container_stopped_preserved=candidate,
            independent_validator_matches=True,readiness_up=True)
        save();print(json.dumps(dict(event='rollout_ready',role=role)),flush=True)
    after=snapshot()
    if before!=after:raise ValueError('Business data changed during rollout; inspect before proceeding')
    with urllib.request.urlopen('http://'+inv['web-01']['ip']+'/api/dashboard',timeout=15) as response:
        if not json.load(response)['validation']['valid']:raise ValueError('Final validation failed')
    report.update(completed=True,completed_at_utc=db.utc(),source_after=after,business_data_unchanged=True);save()
    metadata=ROOT/'.tools/terraform/app-deployed.private.json';prior=json.loads(metadata.read_text())
    metadata.write_text(json.dumps(dict(completed_at_utc=db.utc(),instances=report['roles'],previous_deployment=prior),indent=2)+'\n');metadata.chmod(0o600)
    print(json.dumps(dict(event='rollout_completed',evidence=str(out.relative_to(ROOT)))),flush=True)

if __name__=='__main__':main()
