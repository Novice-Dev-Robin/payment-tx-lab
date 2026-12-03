#!/usr/bin/env python3
"""Losslessly gzip completed public k6 metric series; retain hashes and refuse overwrite."""
import argparse,gzip,hashlib,json,re,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DIRECTORY=ROOT/'evidence/S2-traffic-growth'

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--compress',action='store_true');args=p.parse_args()
    files=[x for x in DIRECTORY.glob('*-k6-metrics.ndjson') if re.fullmatch(r'(before|after)-(5|50)-[12]-\d{8}T\d{6}Z-k6-metrics.ndjson',x.name)]
    if not args.compress:
        print(json.dumps(dict(inspection_only=True,files=len(files),bytes=sum(x.stat().st_size for x in files))));return
    summary=json.loads((DIRECTORY/'summary.json').read_text())
    if not summary['all_cross_checks_passed'] or len(summary['trials'])!=8:raise ValueError('Only completed, analyzed series can be packed')
    records=[]
    for source in sorted(files):
        target=source.with_suffix(source.suffix+'.gz')
        if target.exists():raise ValueError('Archive exists; never overwrite')
        original=hashlib.sha256(source.read_bytes()).hexdigest();size=source.stat().st_size
        with source.open('rb') as inp,gzip.open(target,'xb') as out:shutil.copyfileobj(inp,out)
        with gzip.open(target,'rb') as inp:restored=hashlib.sha256(inp.read()).hexdigest()
        if restored!=original:raise ValueError('Round-trip hash mismatch; original retained')
        records.append(dict(file=target.name,original_sha256=original,gzip_sha256=hashlib.sha256(target.read_bytes()).hexdigest(),original_bytes=size,gzip_bytes=target.stat().st_size,round_trip_identical=True))
        # Delete only this newly generated uncompressed copy after byte-identical recovery.
        source.unlink()
    if records:
        (DIRECTORY/'metrics-archives.json').write_text(json.dumps(records,indent=2)+'\n')
    print(json.dumps(dict(series=len(records),original_bytes=sum(x['original_bytes'] for x in records),gzip_bytes=sum(x['gzip_bytes'] for x in records))))

if __name__=='__main__':main()
