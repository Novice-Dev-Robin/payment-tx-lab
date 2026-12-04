#!/usr/bin/env python3
"""Copy only public deliverables; archive only a separately audited staging tree."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import stat
import subprocess
import zipfile

ROOT=Path(__file__).resolve().parents[1]
TOP={'app','config','docs','evidence','scenarios','scripts','terraform','tests'}
ROOT_FILES={'README.md','AGENTS.md','THIRD_PARTY.md','ai-log.md','.gitignore','.gitattributes','.env.example'}
FORBIDDEN_DIRS={'.git','.terraform','.tools','.preview','.gradle','node_modules','build','dist','__pycache__'}
ARCHIVE_ROOT='32222615_양준호_최종과제'


def allowed(name):
    p=Path(name)
    if p.is_absolute() or '..' in p.parts or any(x in FORBIDDEN_DIRS for x in p.parts):return False
    if p.parts[0] not in TOP and name not in ROOT_FILES:return False
    n=p.name
    if n.endswith('.example'):return True
    if (n=='.env' or n.startswith('.env.') or '.tfstate' in n or n.endswith(('.tfvars','.tfplan','.env','.pem','.key','.p12','.ovpn','.dump','.backup','.tar','.tar.gz','.zip','.pyc'))):return False
    if '.private.' in n or n.endswith('.private.json'):return False
    return True


def public_files():
    names=subprocess.check_output(['git','ls-files','--cached','--others','--exclude-standard','-z'],cwd=ROOT).decode().split('\0')
    result=[]
    for name in sorted(set(names)):
        if not name or not allowed(name):continue
        if name=='evidence/report/submission-audit.json':continue
        p=ROOT/name
        if p.is_symlink():raise ValueError('Symlink in public candidates')
        if p.is_file():result.append(name)
    return result


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def stage():
    base=ROOT/'.tools/report/staging'
    base.mkdir(mode=0o700,parents=True,exist_ok=True)
    folder=base/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    folder.mkdir(mode=0o700)
    for name in public_files():
        target=folder/name;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/name,target)
        shutil.copymode(ROOT/name,target)
    print(str(folder.relative_to(ROOT)))


def archive(relative_stage, output_name):
    folder=(ROOT/relative_stage).resolve()
    if not folder.is_relative_to((ROOT/'.tools/report/staging').resolve()):raise ValueError('Only owned staging paths allowed')
    audit=json.loads((ROOT/'evidence/report/submission-audit.json').read_text())
    if not audit['all_passed'] or audit['staging_relative_path']!=str(folder.relative_to(ROOT)):
        raise ValueError('A successful audit of this exact stage is required')
    audited={item['path']:item['sha256'] for item in audit['payload']}
    audited_modes={item['path']:item['mode'] for item in audit['payload']}
    # The audit is generated last. Its payload hashes cover the other staged files.
    receipt_name='evidence/report/submission-audit.json'
    target=folder/receipt_name;target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(ROOT/receipt_name,target)
    actual=[p for p in folder.rglob('*') if p.is_file()]
    manifest={}
    for p in actual:
        name=str(p.relative_to(folder))
        if p.is_symlink() or not allowed(name):raise ValueError('Forbidden staged file')
        if name!=receipt_name and audited.get(name)!=digest(p):raise ValueError('Stage changed after audit')
        if name!=receipt_name and audited_modes[name]!=stat.S_IMODE(p.stat().st_mode):raise ValueError('Staged mode changed')
        if not (ROOT/name).is_file() or digest(p)!=digest(ROOT/name):raise ValueError('Source changed after staging')
        if stat.S_IMODE(p.stat().st_mode)!=stat.S_IMODE((ROOT/name).stat().st_mode):raise ValueError('Source permissions differ')
        manifest[name]=digest(p)
    if set(manifest)-{receipt_name} != set(audited):raise ValueError('Staged membership changed')
    for required in ['docs/REPORT.md','docs/REPORT.pdf','AGENTS.md','THIRD_PARTY.md','terraform/.terraform.lock.hcl','app/back/gradle/wrapper/gradle-wrapper.jar']:
        if required not in manifest:raise ValueError('Required deliverable missing')
    output=ROOT/'submission';output.mkdir(exist_ok=True)
    if Path(output_name).name!=output_name or not output_name.endswith('.zip'):
        raise ValueError('Output must be a ZIP filename without directory components')
    path=output/output_name
    if path.exists():raise ValueError('Archive already exists; preserve it and choose a new output explicitly')
    receipt_path=path.with_suffix('.receipt.json')
    if receipt_path.exists() or (output/(path.name+'.sha256')).exists():
        raise ValueError('Output receipts already exist; preserve them and select a new filename')
    try:
        with zipfile.ZipFile(path,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
            for name in sorted(manifest):z.write(folder/name,ARCHIVE_ROOT+'/'+name)
        with zipfile.ZipFile(path) as z:
            if z.testzip() is not None:raise ValueError('ZIP CRC failed')
            for name,sha in manifest.items():
                if hashlib.sha256(z.read(ARCHIVE_ROOT+'/'+name)).hexdigest()!=sha:raise ValueError('ZIP payload hash mismatch')
                mode=stat.S_IMODE(z.getinfo(ARCHIVE_ROOT+'/'+name).external_attr>>16)
                if mode!=stat.S_IMODE((folder/name).stat().st_mode):raise ValueError('ZIP mode mismatch')
    except Exception:
        # Retain a failed artifact for diagnosis, never silently replace or delete it.
        raise
    sha=digest(path)
    receipt=dict(created_at_utc=datetime.now(timezone.utc).isoformat(),archive_name=path.name,bytes=path.stat().st_size,
                 sha256=sha,files=len(manifest),zip_crc_and_payload_hashes_verified=True,executable_modes_verified=True,payload_sha256=manifest,
                 note='Receipt is outside ZIP to avoid a self-referential archive hash; no LMS upload or Git push')
    receipt_path.write_text(json.dumps(receipt,indent=2,ensure_ascii=False)+'\n')
    (output/(path.name+'.sha256')).write_text(sha+'  '+path.name+'\n')
    print(json.dumps({k:v for k,v in receipt.items() if k!='payload_sha256'},ensure_ascii=False))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive-stage',help='Owned staging path after independent audit')
    parser.add_argument('--output-name',default=ARCHIVE_ROOT+'.zip',help='New ZIP filename; existing archives are never overwritten')
    args=parser.parse_args()
    if args.archive_stage:archive(args.archive_stage,args.output_name)
    else:stage()
