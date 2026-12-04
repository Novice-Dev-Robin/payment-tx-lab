#!/usr/bin/env python3
"""Render the single Markdown report and shared diagram JSON into PDF/SVG."""
import hashlib
import html
import json
from datetime import datetime
from pathlib import Path
import re
from zoneinfo import ZoneInfo

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, PageBreak,
                                Table, TableStyle, Image, Flowable)

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT/'.tools/report'
FONT = 'NanumGothic'
INK = colors.HexColor('#17324d')
ACCENT = colors.HexColor('#de7046')


def tokens(text):
    """Small explicit Markdown subset; reject unsupported blocks rather than omit."""
    lines = text.splitlines(); i = 0
    while i < len(lines):
        line = lines[i].strip()
        if not line: i += 1; continue
        if line == '<!-- pagebreak -->': yield ('pagebreak', None); i += 1; continue
        if line.startswith('```'):
            code = []; i += 1
            while i < len(lines) and not lines[i].startswith('```'):
                code.append(lines[i]); i += 1
            if i == len(lines): raise ValueError('Unclosed code block')
            yield ('code', code); i += 1; continue
        if line.startswith('|'):
            table = []
            while i < len(lines) and lines[i].strip().startswith('|'):
                cells = [x.strip() for x in lines[i].strip().strip('|').split('|')]
                if not all(re.fullmatch(r':?-+:?', c) for c in cells): table.append(cells)
                i += 1
            if len({len(row) for row in table}) != 1: raise ValueError('Uneven table')
            yield ('table', table); continue
        image = re.fullmatch(r'!\[([^]]*)\]\(([^)]+)\)', line)
        if image: yield ('image', image.groups()); i += 1; continue
        heading = re.fullmatch(r'(#{1,3}) (.+)', line)
        if heading: yield ('heading', (len(heading[1]), heading[2])); i += 1; continue
        item = re.fullmatch(r'(-|\d+\.) (.+)', line)
        if item: yield ('list-item', item.groups()); i += 1; continue
        paragraph = [line]; i += 1
        while i < len(lines) and lines[i].strip():
            if re.match(r'(?:-|\d+\.) ', lines[i].strip()): break
            if lines[i].strip().startswith(('#', '|', '```', '<!--', '![')):
                raise ValueError('Separate blocks with blank lines')
            paragraph.append(lines[i].strip()); i += 1
        yield ('paragraph', ' '.join(paragraph))


def plain(text):
    text = re.sub(r'\[([^]]+)\]\([^)]+\)', r'\1', text)
    return text.replace('**', '').replace('`', '')


def inline(text):
    escaped = html.escape(text)
    escaped = re.sub(r'\[([^]]+)\]\(([^)]+)\)',
                     lambda m: '<link href="'+m[2]+'" color="#315e83">'+m[1]+'</link>', escaped)
    escaped = re.sub(r'\*\*([^*]+)\*\*', r'<b>\1</b>', escaped)
    return escaped.replace('`', '')


def diagram_svg(data, target):
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{data["width"]}" height="{data["height"]}" viewBox="0 0 {data["width"]} {data["height"]}">',
             '<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8" fill="#52718c"/></marker></defs>',
             '<rect width="100%" height="100%" fill="#f5f8fb"/>']
    for edge in data['edges']:
        points = ' '.join(f'{x},{y}' for x,y in edge['points'])
        parts.append(f'<polyline points="{points}" fill="none" stroke="#52718c" stroke-width="1.5" marker-end="url(#arrow)"/>')
    for node in data['nodes']:
        x,y,w,h = (node[k] for k in ('x','y','w','h'))
        fill = '#fff1e9' if node.get('accent') else '#ffffff'
        parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="#b6c8d6"/>')
        for i,label in enumerate(node['lines']):
            yy = y+h/2+(i-(len(node['lines'])-1)/2)*17+4
            parts.append(f'<text x="{x+w/2}" y="{yy}" text-anchor="middle" font-family="NanumGothic, sans-serif" font-size="12" fill="#17324d">{html.escape(label)}</text>')
    parts.append('</svg>'); target.write_text('\n'.join(parts)+'\n')


class Diagram(Flowable):
    def __init__(self, data, width):
        super().__init__(); self.data=data; self.width=width
        self.height=width*data['height']/data['width']

    def draw(self):
        c=self.canv; d=self.data; c.saveState(); c.scale(self.width/d['width'], self.height/d['height'])
        H=d['height']; c.setFillColor(colors.HexColor('#f5f8fb')); c.rect(0,0,d['width'],H,fill=1,stroke=0)
        for e in d['edges']:
            points=e['points']; c.setStrokeColor(colors.HexColor('#52718c')); c.setLineWidth(1.5)
            path=c.beginPath(); path.moveTo(points[0][0],H-points[0][1])
            for x,y in points[1:]: path.lineTo(x,H-y)
            c.drawPath(path)
            x,y=points[-1]; px,py=points[-2]
            import math
            angle=math.atan2(y-py,x-px)
            for delta in (-.45,.45): c.line(x,H-y,x-7*math.cos(angle+delta),H-(y-7*math.sin(angle+delta)))
        for n in d['nodes']:
            x,y,w,h=(n[k] for k in ('x','y','w','h'))
            c.setFillColor(colors.HexColor('#fff1e9' if n.get('accent') else '#ffffff'))
            c.setStrokeColor(colors.HexColor('#b6c8d6'));c.roundRect(x,H-y-h,w,h,8,fill=1,stroke=1)
            c.setFillColor(INK); c.setFont(FONT,12)
            for i,label in enumerate(n['lines']):
                c.drawCentredString(x+w/2,H-y-h/2-((i-(len(n['lines'])-1)/2)*17)-4,label)
        c.restoreState()


def render():
    for suffix in ('Regular','Bold'):
        path=FONT_DIR/f'NanumGothic-{suffix}.ttf'
        name=FONT if suffix=='Regular' else FONT+'-Bold'
        pdfmetrics.registerFont(TTFont(name,str(path)))
    pdfmetrics.registerFontFamily(FONT,normal=FONT,bold=FONT+'-Bold',italic=FONT,boldItalic=FONT+'-Bold')
    style=ParagraphStyle('body',fontName=FONT,fontSize=9.4,leading=15.2,textColor=INK,
                         spaceAfter=8,wordWrap='CJK',alignment=TA_LEFT)
    h1=ParagraphStyle('title',parent=style,fontName=FONT+'-Bold',fontSize=27,leading=39,spaceAfter=25)
    h2=ParagraphStyle('section',parent=style,fontName=FONT+'-Bold',fontSize=17,leading=26,spaceAfter=16,keepWithNext=True)
    h3=ParagraphStyle('subsection',parent=h2,fontSize=12,leading=19,spaceAfter=9)
    list_style=ParagraphStyle('list',parent=style,leftIndent=15,firstLineIndent=0,
                              bulletIndent=0,bulletFontName=FONT,bulletFontSize=9.4,spaceAfter=5)
    cell=ParagraphStyle('cell',parent=style,fontSize=8.2,leading=12.5,spaceAfter=0)
    code_style=ParagraphStyle('code',parent=style,fontSize=8,leading=12,spaceAfter=2)
    doc=SimpleDocTemplate(str(ROOT/'docs/REPORT.pdf'),pagesize=(595.276,841.89),
                          leftMargin=44,rightMargin=44,topMargin=53,bottomMargin=49,
                          title='가상 결제 트랜잭션 검증 대시보드',author='32222615 양준호')
    width=doc.width; story=[]; blocks=list(tokens((ROOT/'docs/REPORT.md').read_text()))
    for path in sorted((ROOT/'docs/diagrams').glob('*.json')):
        diagram_svg(json.loads(path.read_text()),path.with_suffix('.svg'))
    for kind,value in blocks:
        if kind=='pagebreak': story.append(PageBreak())
        elif kind=='heading':
            if value[0]==1: story.append(Spacer(1,46))
            story.append(Paragraph(inline(value[1]),{1:h1,2:h2,3:h3}[value[0]]))
        elif kind=='paragraph': story.append(Paragraph(inline(value),style))
        elif kind=='list-item': story.append(Paragraph(inline(value[1]),list_style,bulletText=value[0]))
        elif kind=='code':
            for line in value: story.append(Paragraph(html.escape(line).replace(' ','&#160;'),code_style))
            story.append(Spacer(1,9))
        elif kind=='table':
            rows=[[Paragraph(inline(t),cell) for t in row] for row in value]
            weights=[max(len(plain(row[i])) for row in value) for i in range(len(value[0]))]
            weights=[min(60,max(13,x)) for x in weights];total=sum(weights)
            table=Table(rows,colWidths=[width*x/total for x in weights],hAlign='LEFT',repeatRows=1)
            table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#e8eff5')),
                ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#f7f9fb')]),
                ('LINEBELOW',(0,0),(-1,0),.7,colors.HexColor('#a9bdcf')),
                ('LINEBELOW',(0,1),(-1,-1),.3,colors.HexColor('#d7e0e8')),
                ('VALIGN',(0,0),(-1,-1),'TOP'),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)]))
            story.extend([table,Spacer(1,11)])
        elif kind=='image':
            alt,target=value; path=(ROOT/'docs'/target).resolve()
            if path.suffix=='.svg': story.append(Diagram(json.loads(path.with_suffix('.json').read_text()),width))
            else:
                from PIL import Image as PILImage
                with PILImage.open(path) as im: iw,ih=im.size
                scale=min(width/iw,550/ih)
                story.append(Image(str(path),width=iw*scale,height=ih*scale))
            story.extend([Spacer(1,6),Paragraph(inline(alt),cell),Spacer(1,9)])
    report_date=datetime.now(ZoneInfo('Asia/Seoul')).date().isoformat()
    def footer(canvas, document):
        canvas.saveState();canvas.setFont(FONT,7);canvas.setFillColor(colors.HexColor('#60788b'))
        canvas.drawString(44,817,'PAYMENT LAB  |  인프라 설계 및 구축  |  '+report_date)
        canvas.setStrokeColor(colors.HexColor('#d4dfe8'));canvas.line(44,808,551,808)
        canvas.drawString(44,28,'32222615 양준호 · 실제 증빙과 가정을 구분한 최종 보고서')
        canvas.drawRightString(551,28,str(document.page));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    print(json.dumps(dict(pdf='docs/REPORT.pdf',source_sha256=hashlib.sha256((ROOT/'docs/REPORT.md').read_bytes()).hexdigest(),blocks=len(blocks))))


if __name__=='__main__': render()
