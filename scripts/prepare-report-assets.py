#!/usr/bin/env python3
"""Download only the three pinned OFL font assets; never executable code."""
import hashlib
import json
from pathlib import Path
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sources = json.loads((ROOT/'docs/report-tool-sources.json').read_text())
target = ROOT/'.tools/report'
target.mkdir(parents=True, exist_ok=True, mode=0o700)
allowed = {'NanumGothic-Regular.ttf','NanumGothic-Bold.ttf','OFL.txt'}
assert {item['filename'] for item in sources['fonts']} == allowed
for item in sources['fonts']:
    assert item['source_url'].startswith('https://raw.githubusercontent.com/google/fonts/')
    path = target/item['filename']
    if path.is_symlink(): raise ValueError('Refuse symlink')
    if path.exists():
        data = path.read_bytes()
    else:
        with urllib.request.urlopen(item['source_url'], timeout=60) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != item['sha256']:
        raise ValueError('Font asset SHA-256 mismatch; existing file not overwritten')
    if not path.exists(): path.write_bytes(data)
print('Three pinned font assets verified')
