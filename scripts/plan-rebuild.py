#!/usr/bin/env python3
"""Generate REVIEW-ONLY destroy/create plans in copied configuration and state.

No apply command exists here. The real configuration, state and prevent_destroy
stay unchanged. Plans from these copied states MUST NOT be applied to the real lab.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def validate_actions(plan, expected):
    actual = {r['address']: r['change']['actions'] for r in plan.get('resource_changes', [])
              if r.get('mode', 'managed') == 'managed' and r['change']['actions'] != ['no-op']}
    wanted = {'cloudstack_instance.lab["' + role + '"]': [expected]
              for role in ('web-01', 'app-01', 'app-02', 'db-01')}
    if actual != wanted: raise ValueError('Plan must affect exactly the four lab VMs')
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generation', default='rebuild1')
    args = parser.parse_args()
    if not re.fullmatch('[a-z0-9]{1,12}', args.generation): parser.error('Invalid generation')
    os.umask(0o077)
    spec = importlib.util.spec_from_file_location('prep', ROOT/'scripts/prepare-rebuild.py')
    prep = importlib.util.module_from_spec(spec); spec.loader.exec_module(prep)
    state_path = ROOT/'terraform/terraform.tfstate'
    original_bytes = state_path.read_bytes()
    original_hash = hashlib.sha256(original_bytes).hexdigest()
    state = json.loads(original_bytes)
    inventory = json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    targets = prep.managed_targets(state, inventory)
    credentials_path = Path.home()/'.config/payment-lab/cloudstack-credentials.json'
    if stat.S_IMODE(credentials_path.stat().st_mode) & 0o077: raise ValueError('Credentials must be private')
    credentials = json.loads(credentials_path.read_text())
    network_ids = {x['network_id'] for x in targets.values()}
    if len(network_ids) != 1: raise ValueError('Require the verified shared network')
    public_key = (Path.home()/'.ssh/payment-lab_ed25519.pub').read_text().strip()
    env = {k:v for k,v in os.environ.items() if not k.startswith(('TF_LOG','TF_CLI_ARGS','TF_VAR_'))}
    env.update(CLOUDSTACK_API_URL='https://dku.kloud.zone/client/api', CLOUDSTACK_API_KEY=credentials['api_key'],
               CLOUDSTACK_SECRET_KEY=credentials['secret_key'], TF_VAR_network_id=next(iter(network_ids)),
               TF_VAR_ssh_public_key=public_key, TF_VAR_app_service_offering_name='Small')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    directory = ROOT/'.tools/rebuild'/('plans-'+stamp.lower())
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    summary = dict(created_at_utc=stamp, review_only=True, apply_executed=False,
                   real_prevent_destroy_unchanged=True, real_state_sha256=original_hash,
                   create_generation=args.generation, plans={})
    secrets = [credentials['api_key'],credentials['secret_key'],public_key]

    def scrub(value):
        # Terraform's generic footer would suggest applying a copied-state plan.
        value = re.sub(r'To perform exactly these actions, run the following command to apply:\n\s+terraform apply[^\n]*',
                       'Copied-state review only: regenerate a real-state plan before any approved apply.', value)
        for secret in secrets: value = value.replace(secret, '[REDACTED]')
        value = re.sub(r'\b[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}\b','[RESOURCE_ID]',value)
        return re.sub(r'\b(?:\d{1,3}\.){3}\d{1,3}\b','[IP]',value)

    for kind, expected in [('destroy', 'delete'), ('create', 'create')]:
        working = directory/kind; working.mkdir(mode=0o700)
        for path in (ROOT/'terraform').glob('*.tf'):
            text = path.read_text()
            if path.name == 'instances.tf':
                if text.count('prevent_destroy = true') != 1: raise ValueError('Unexpected lifecycle configuration')
                text = text.replace('prevent_destroy = true', 'prevent_destroy = false')
            (working/path.name).write_text(text)
        shutil.copyfile(ROOT/'terraform/.terraform.lock.hcl', working/'.terraform.lock.hcl')
        (working/'.terraform').symlink_to(ROOT/'terraform/.terraform', target_is_directory=True)
        if kind == 'destroy': (working/'terraform.tfstate').write_bytes(original_bytes)
        else:
            # New names avoid collision with the old Destroyed VM names.
            (working/'generation.auto.tfvars.json').write_text(json.dumps(dict(instance_generations={r:args.generation for r in targets})))
        command = ['terraform', '-chdir='+str(working), 'plan', '-input=false', '-no-color', '-lock-timeout=10s',
                   '-out=review-only.tfplan', *(['-destroy'] if kind == 'destroy' else [])]
        result = subprocess.run(command, env=env, text=True, capture_output=True, timeout=180)
        (working/'plan.private.log').write_text(result.stdout+'\n'+result.stderr)
        receipt = ROOT/'evidence/terraform'/('rebuild-review-'+kind+'-'+stamp+'.txt')
        receipt.write_text('REVIEW ONLY. COPIED STATE. DO NOT APPLY THIS PLAN.\nApply executed: false\n\n'+scrub(result.stdout+result.stderr))
        if result.returncode: raise RuntimeError('Review plan failed; inspect private plan log')
        plan = json.loads(subprocess.check_output(['terraform','-chdir='+str(working),'show','-json','review-only.tfplan'],env=env,text=True))
        (working/'plan.private.json').write_text(json.dumps(plan))
        summary['plans'][kind] = dict(actions=validate_actions(plan,expected),
            receipt=str(receipt.relative_to(ROOT)), plan_sha256=prep.digest(working/'review-only.tfplan'))
        print(kind+': exactly four VM '+expected+' actions; no apply.',flush=True)
    if state_path.read_bytes()!=original_bytes: raise RuntimeError('Real Terraform state changed during review planning')
    summary['real_state_unchanged']=True
    (ROOT/'evidence/terraform'/('rebuild-review-'+stamp+'.json')).write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary))


if __name__ == '__main__':
    try: main()
    except Exception as error:
        raise SystemExit('Review planning stopped: '+type(error).__name__+'; inspect ignored plan logs') from None
