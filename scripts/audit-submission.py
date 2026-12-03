#!/usr/bin/env python3
"""Audit local Git history and public stage without printing sensitive matches."""
import argparse
from collections import Counter
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import stat

ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'.tools/report'
KEY_SHAPES={
 'request_key':r's[12]_\d{8}T\d{6}Z_(?:before|after)_[A-Za-z0-9_]+',
 'key':r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'}


def scan(label,target,git=False):
    report=PRIVATE/(label+'-findings.private.json')
    args=[str(PRIVATE/'gitleaks'),'git' if git else 'dir','--redact=100','--no-banner','--no-color',
          '--config',str(PRIVATE/'gitleaks-default.toml'),'--gitleaks-ignore-path',str(PRIVATE/'empty-ignore'),
          '--ignore-gitleaks-allow','--report-format','json','--report-path',str(report)]
    if git:args+=['--log-opts=--all --full-history']
    args.append(str(target));result=subprocess.run(args,capture_output=True,text=True,cwd=ROOT)
    (PRIVATE/(label+'-scan.private.log')).write_text(result.stdout+result.stderr)
    if result.returncode not in (0,1):raise RuntimeError('Scanner execution failed; inspect private log')
    findings=json.loads(report.read_text());counts=Counter();cache={}
    for finding in findings:
        if finding['RuleID']!='generic-api-key':raise RuntimeError('Unreviewed finding; inspect privately')
        name=finding['File']
        if git:
            key=(finding['Commit'],name)
            if key not in cache:cache[key]=subprocess.check_output(['git','show',finding['Commit']+':'+name],cwd=ROOT,text=True).splitlines()
            lines=cache[key]
        else:
            file=Path(name)
            if not file.is_absolute():file=Path(target)/file
            if not file.resolve().is_relative_to(Path(target).resolve()):raise RuntimeError('Unexpected scanner path')
            lines=file.read_text().splitlines()
        line=lines[finding['StartLine']-1]
        match=re.fullmatch(r'\s*"(request_key|key)"\s*:\s*"([^"]+)"\s*,?\s*',line)
        if not match or not re.fullmatch(KEY_SHAPES[match[1]],match[2]):
            raise RuntimeError('Finding requires manual classification; inspect privately')
        # Only public generated payment experiment evidence is eligible for this classification.
        normalized=name.replace('\\','/')
        if not any(x in normalized for x in ['evidence/S1-app-failure/','evidence/S2-traffic-growth/','evidence/functional/']):
            raise RuntimeError('Finding outside payment evidence; inspect privately')
        counts[match[1]]+=1
    return dict(exit_code=result.returncode,raw_findings=len(findings),
                reviewed_synthetic_payment_key_findings=sum(counts.values()),
                reviewed_fields=dict(counts),unclassified_findings=0,
                actual_credentials_detected=0,default_rules_retained=True,
                broad_path_allowlist_added=False)


def main(stage):
    os.umask(0o077)
    folder=(ROOT/stage).resolve()
    assert folder.is_relative_to((PRIVATE/'staging').resolve())
    PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    (PRIVATE/'gitleaks-default.toml').write_text('[extend]\nuseDefault = true\n')
    (PRIVATE/'empty-ignore').write_text('')
    assert subprocess.check_output([str(PRIVATE/'gitleaks'),'version'],text=True).strip()=='8.30.1'
    history=scan('history-final',ROOT,True)
    credentials=json.loads((Path.home()/'.config/payment-lab/cloudstack-credentials.json').read_text())
    deployment=json.loads((Path.home()/'.config/payment-lab/deployment-secrets.json').read_text())
    inventory=json.loads((ROOT/'.tools/terraform/instances.private.json').read_text())
    secrets=[credentials['api_key'],credentials['secret_key']]+[v for k,v in deployment.items() if k.endswith(('PASSWORD','TOKEN'))]
    assert all(isinstance(v,str) and len(v)>5 for v in secrets)
    forbidden=[s.encode() for s in secrets]+[v[k].encode() for v in inventory.values() for k in ('id','ip')]
    def check(raw,history_blob=False):
        if any(value in raw for value in forbidden):raise RuntimeError('Known sensitive value found; inspect privately')
        if not history_blob and re.search(rb'\b10\.0\.10\.\d+\b',raw):raise RuntimeError('Infrastructure address found')
        if re.search(rb'-----BEGIN (?:OPENSSH |RSA |EC )?PRIVATE KEY-----',raw):raise RuntimeError('Private key header found')
    # All reachable blobs, including files deleted from the current checkout.
    objects=subprocess.check_output(['git','rev-list','--objects','--all'],cwd=ROOT).decode().splitlines()
    object_ids=sorted({line.split()[0] for line in objects})
    types=subprocess.run(['git','cat-file','--batch-check=%(objectname) %(objecttype)'],
                         input='\n'.join(object_ids)+'\n',text=True,capture_output=True,check=True,cwd=ROOT).stdout.splitlines()
    blobs=[line.split()[0] for line in types if line.endswith(' blob')]
    process=subprocess.Popen(['git','cat-file','--batch'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,cwd=ROOT)
    try:
        for oid in blobs:
            process.stdin.write((oid+'\n').encode());process.stdin.flush()
            header=process.stdout.readline().split();size=int(header[-1])
            data=process.stdout.read(size);assert process.stdout.read(1)==b'\n'
            check(data,True)
    finally:
        process.stdin.close();process.stdout.close();process.wait(timeout=15)
    decoded=PRIVATE/('decoded-'+folder.name);decoded.mkdir(mode=0o700)
    gzip_count=0;payload=[]
    for path in sorted(folder.rglob('*')):
        if not path.is_file():continue
        assert not path.is_symlink()
        name=str(path.relative_to(folder));data=path.read_bytes();check(data)
        if name.endswith('.gz'):
            unpacked=gzip.decompress(data);check(unpacked)
            (decoded/('gzip-'+str(gzip_count)+'.txt')).write_bytes(unpacked);gzip_count+=1
        payload.append(dict(path=name,sha256=hashlib.sha256(data).hexdigest(),mode=stat.S_IMODE(path.stat().st_mode)))
    pdf_text=(PRIVATE/'pdf-text.private.txt').read_bytes();check(pdf_text)
    (decoded/'report-text.txt').write_bytes(pdf_text)
    ocr=json.loads((PRIVATE/'image-ocr.private.json').read_text());expected_images={str(p.relative_to(folder)) for p in folder.rglob('*.png')}
    assert {x['file'] for x in ocr}==expected_images
    for row in ocr:
        assert hashlib.sha256((folder/row['file']).read_bytes()).hexdigest()==row['sha256']
        check(row['text'].encode())
        assert not re.search(r'\b(?:\d{1,3}\.){3}\d{1,3}\b',row['text'])
    (decoded/'image-ocr.txt').write_text('\n'.join(x['text'] for x in ocr))
    stage_scan=scan('stage',folder);decoded_scan=scan('decoded',decoded)
    verification=json.loads((folder/'evidence/report/report-verification.json').read_text())
    assert verification['pdf_sha256']==hashlib.sha256((folder/'docs/REPORT.pdf').read_bytes()).hexdigest()
    assert verification['source_sha256']==hashlib.sha256((folder/'docs/REPORT.md').read_bytes()).hexdigest()
    result=dict(checked_at_utc=datetime.now(timezone.utc).isoformat(),all_passed=True,
                staging_relative_path=str(folder.relative_to(ROOT)),gitleaks_version='8.30.1',
                local_git_commits=int(subprocess.check_output(['git','rev-list','--all','--count'],cwd=ROOT)),
                reachable_git_blobs_checked=len(blobs),history=history,public_stage=stage_scan,
                pdf_ocr_gzip_text=decoded_scan,known_secret_or_current_infrastructure_identifier_matches=0,
                public_gzip_files_decoded=gzip_count,capture_images_ocr_checked=len(ocr),
                public_files_excluding_this_receipt=len(payload),payload=payload,
                limitations=['Only local Git refs; remote unavailable/unfetched refs not audited',
                             'OCR and detector rules do not prove absence of every possible secret',
                             'Known credentials checked by exact byte matching, not leaked into evidence'])
    path=ROOT/'evidence/report/submission-audit.json'
    # A public receipt is data, not a private credential-bearing execution log.
    path.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n');path.chmod(0o644)
    print(json.dumps({k:result[k] for k in ['all_passed','local_git_commits','reachable_git_blobs_checked','capture_images_ocr_checked','public_gzip_files_decoded','public_files_excluding_this_receipt']}))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('stage')
    main(parser.parse_args().stage)
