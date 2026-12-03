#!/usr/bin/env python3
"""Check PDF content against every Markdown block and shared diagram source."""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unicodedata

import pymupdf
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('report', ROOT/'scripts/render-report.py')
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def norm(text):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', text))


def verify():
    source = (ROOT/'docs/REPORT.md').read_text()
    blocks = list(report.tokens(source))
    pdf = pymupdf.open(ROOT/'docs/REPORT.pdf')
    text = '\n'.join(page.get_text() for page in pdf)
    reader = PdfReader(ROOT/'docs/REPORT.pdf')
    independent_text = '\n'.join(page.extract_text() for page in reader.pages)
    expected = []; diagram_lines = []; image_hashes = {}
    for kind,value in blocks:
        if kind == 'heading': expected.append(value[1])
        elif kind == 'paragraph': expected.append(report.plain(value))
        elif kind == 'list-item': expected.append(report.plain(value[1]))
        elif kind == 'table': expected.extend(report.plain(cell) for row in value for cell in row)
        elif kind == 'code': expected.extend(value)
        elif kind == 'image':
            expected.append(value[0]); path=(ROOT/'docs'/value[1]).resolve()
            image_hashes[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
            if path.suffix=='.svg':
                data=json.loads(path.with_suffix('.json').read_text())
                diagram_lines.extend(line for node in data['nodes'] for line in node['lines'])
    assert all(norm(unit) in norm(text) for unit in expected), 'Missing source text in PDF'
    assert all(norm(unit) in norm(independent_text) for unit in expected), 'Independent extractor mismatch'
    assert all(norm(line) in norm(text) for line in diagram_lines), 'Diagram label missing'
    assert '\ufffd' not in text and '\ufffd' not in independent_text
    assert len(pdf)>0 and len(pdf)==len(reader.pages)
    headings=[value[1] for kind,value in blocks if kind=='heading' and value[0]==2]
    body_sections=[value for value in headings if re.match(r'\d+\. ',value)]
    assert [int(re.match(r'\d+',value)[0]) for value in body_sections]==list(range(1,16))
    first_body=next(i for i,page in enumerate(pdf) if norm(body_sections[0]) in norm(page.get_text()))
    appendix_headings=[value for value in headings if value.startswith('부록 ')]
    appendix_start=next(i for i,page in enumerate(pdf) if norm(appendix_headings[0]) in norm(page.get_text()))
    assert len(appendix_headings)==2 and first_body>0 and appendix_start>first_body
    for page in pdf:
        for block in page.get_text('dict')['blocks']:
            if block['type']!=0: continue
            for line in block['lines']:
                x0,y0,x1,y1=line['bbox']
                assert x0>=40 and x1<=556 and y0>=12 and y1<=828, 'Text outside layout bounds'
    # Values are independently read from the execution receipts, not invented by rendering.
    s1=json.loads((ROOT/'evidence/S1-app-failure/summary.json').read_text())
    assert sum(t['issued'] for t in s1['trials'])==3000
    assert sum(t['payments_confirmed'] for t in s1['trials'])==300
    s2=json.loads((ROOT/'evidence/S2-traffic-growth/summary.json').read_text())
    assert sum(v['requests'] for v in s2['profiles'].values())==39607
    assert sum(v['payments_confirmed'] for v in s2['profiles'].values())==3967
    rebuild=json.loads((ROOT/'evidence/terraform/rebuild-complete-20261203T075350Z.json').read_text())
    assert round(rebuild['metrics']['controlled_write_unavailability_seconds'],3)==1469.826
    for value in ['39,607/39,607','3,967/3,967','549.471','1469.826','1,032/1,439']:
        assert norm(value) in norm(source) and norm(value) in norm(text), 'Required result missing'
    assert './COST.md' not in source and '../evidence/cost/estimates.json' not in source
    links=0
    for target in re.findall(r'\]\(([^)]+)\)',source):
        if target.startswith(('http','#')):continue
        assert (ROOT/'docs'/target).exists(),'Report reference missing'
        links+=1
    output=ROOT/'evidence/report';output.mkdir(exist_ok=True)
    result=dict(verified_at_utc=datetime.now(timezone.utc).isoformat(),all_passed=True,pages=len(pdf),
                body_sections=len(body_sections),body_pages=appendix_start-first_body,
                appendix_pages=len(pdf)-appendix_start,cover_pages=first_body,markdown_text_units=len(expected),
                missing_text_units=0,diagram_label_lines=len(diagram_lines),
                independent_extractors=['PyMuPDF','pypdf'],text_bounds_passed=True,
                report_links_checked=links,source_metric_cross_checks=True,
                source_sha256=hashlib.sha256((ROOT/'docs/REPORT.md').read_bytes()).hexdigest(),
                pdf_sha256=hashlib.sha256((ROOT/'docs/REPORT.pdf').read_bytes()).hexdigest(),
                figure_sha256=image_hashes,
                visual_review='Recorded separately after inspection of every rendered page')
    (output/'report-verification.json').write_text(json.dumps(result,indent=2)+'\n')
    private=ROOT/'.tools/report';private.mkdir(parents=True,exist_ok=True)
    (private/'pdf-text.private.txt').write_text(text)
    print(json.dumps({k:result[k] for k in ['all_passed','pages','markdown_text_units','missing_text_units','report_links_checked']}))


if __name__=='__main__': verify()
