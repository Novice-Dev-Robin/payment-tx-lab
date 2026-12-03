#!/usr/bin/env python3
"""Install the pinned official macOS ARM64 k6 binary inside ignored .tools only."""
import argparse,hashlib,json,os,platform,subprocess,urllib.request,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
VERSION='1.8.3'
ARCHIVE='k6-v1.8.3-macos-arm64.zip'
ARCHIVE_SHA='ca33d6435a410f7c90e77bd345b2e71bb46fdbf1c1dfefcc3ab9c27ee62ad3da'
CHECKSUM_SHA='40ef1a1d2f1dfb0359d6394950b1928a7f9837f705f2cfc6367cb9652c7e8501'
BASE='https://github.com/grafana/k6/releases/download/v'+VERSION+'/'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--install',action='store_true');args=p.parse_args()
    if platform.system()!='Darwin' or platform.machine()!='arm64':raise ValueError('This pinned installer is for macOS ARM64 only')
    directory=ROOT/'.tools/k6'
    if not args.install:
        print(json.dumps(dict(version=VERSION,official_url=BASE+ARCHIVE,archive_sha256=ARCHIVE_SHA,installed=(directory/'k6').is_file())));return
    os.umask(0o077);directory.mkdir(mode=0o700,parents=True,exist_ok=True)
    archive=directory/ARCHIVE
    if not archive.exists():
        with urllib.request.urlopen(BASE+ARCHIVE,timeout=120) as r:content=r.read()
        if hashlib.sha256(content).hexdigest()!=ARCHIVE_SHA:raise ValueError('Archive hash mismatch; not installed')
        archive.write_bytes(content)
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=ARCHIVE_SHA:raise ValueError('Existing archive hash mismatch')
    with urllib.request.urlopen(BASE+'k6-v1.8.3-checksums.txt',timeout=30) as response:checks=response.read()
    if hashlib.sha256(checks).hexdigest()!=CHECKSUM_SHA:raise ValueError('Checksum file hash mismatch')
    if ARCHIVE_SHA+'  '+ARCHIVE not in checks.decode():raise ValueError('Archive checksum entry missing')
    with zipfile.ZipFile(archive) as z:
        member=next(x for x in z.namelist() if x.endswith('/k6'));content=z.read(member)
    binary=directory/'k6'
    # Never overwrite a different binary or write into a running executable.
    if binary.exists():
        if binary.read_bytes()!=content:raise ValueError('Existing k6 differs; review rather than overwrite')
    else:binary.write_bytes(content);binary.chmod(0o755)
    version=subprocess.check_output([str(binary),'version'],text=True).strip()
    receipt=dict(version=version,official_url=BASE+ARCHIVE,archive_sha256=ARCHIVE_SHA,
        binary_sha256=hashlib.sha256(content).hexdigest(),official_checksum_verified=True)
    (directory/'install-receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt))

if __name__=='__main__':main()
