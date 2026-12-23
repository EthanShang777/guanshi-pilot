"""Generate the public reading views using only checked-in, reviewed content."""
import json
import re
from datetime import date
from pathlib import Path
from hashlib import sha256
from papers.edition import extend
from .professional import apply
from .depth import render, FIELDS as DEEP_FIELDS
from .practice import attach
from datetime import datetime,timedelta,timezone

ROOT = Path(__file__).parent


def catalog():
    works = []
    scenes = (ROOT / 'scenes.js').read_text()
    for file in sorted((ROOT / 'articles').glob('*.json')):
        work = json.loads(file.read_text())
        if (work['id'] != file.stem or not re.fullmatch('[a-z0-9-]+', file.stem)
                or work['track'] not in ('AI', '具身') or not work['source'].startswith('https://')
                or len(work['sections']) < 4 or len(work['steps']) != 3 or len(work['quiz']) != 2
                or not (work.get('range') or work.get('options')) or f"scenes['{file.stem}']" not in scenes):
            raise ValueError(file)
        date.fromisoformat(work['date'])
        works.append(work)
    people = json.loads((ROOT / 'people.json').read_text())
    for p in people:
        if (p['work'] not in {w['id'] for w in works} or not p['links'] or p['position'] < 1
                or not all(url.startswith('https://') for _, url in p['links'] + ([p['corresponding']] if p.get('corresponding') else []))):
            raise ValueError(p['name'])
    extend(works,people)
    for w in works:
        if w['id']=='paper-6f16340ca6b081b4':
            w['preprint']=dict(date='2026-05-21',url='https://arxiv.org/abs/2605.22791')
        revision=ROOT/'revisions'/(w['id']+'.json')
        if revision.exists():
            w.pop('table',None)
            render(w,json.loads(revision.read_bytes()))
        elif 'pointers' in w:
            render(w,{k:w[k] for k in DEEP_FIELDS})
    roster={(p['work'],p['name']):p for p in people}
    for work,name,status,org,fact,title,url in json.loads((ROOT/'profiles.json').read_text()):
        if work.startswith('paper-') and work not in {w['id'] for w in works}:
            continue
        person=roster[work,name]
        if 'profile' in person or status not in ('background','founded','intent') or not url.startswith('https://'):
            raise ValueError(name)
        person['profile']=dict(status=status,org=org,fact=fact,title=title,url=url,checked='2026-12-23')
    today=datetime.now(timezone(timedelta(hours=8))).date()
    apply(people,today)
    attach(people,today)
    return dict(works=sorted(works, key=lambda w:w['date'], reverse=True), people=people)


def build(out):
    from investor_publication import header
    def rev(name):
        return sha256((out / name).read_bytes()).hexdigest()[:12]
    items=catalog()
    def summary(rows,keys):
        return [{k:row[k] for k in keys if k in row} for row in rows]
    def encode(works,people):
        return json.dumps(dict(works=works,people=people),ensure_ascii=False,separators=(',', ':')).replace('<', '\\u003c')
    data=encode(items['works'],summary(items['people'],('name','zh','position','work')))
    talent_data=encode(summary(items['works'],('id','name','track','company','source')),items['people'])
    styles = (ROOT / 'reader.css').read_text()
    js = (ROOT / 'scenes.js').read_text() + '\n' + (ROOT / 'reader.js').read_text()
    tabs_list=[('papers','论文'),('briefings','报告'),('talent','人才')]
    views=(data,styles,js)
    for mode,label in tabs_list:
        data,styles,js=views
        if mode=='talent':
            data=talent_data
            js=(ROOT/'reader.js').read_text()
        if mode=='briefings':
            from .archive import read_archive
            rows=read_archive()
            if not rows:
                raise ValueError('Missing report archive')
            for row in rows:
                row['key']=sha256(row['url'].encode()).hexdigest()[:14]
                row.pop('modified')
            data=json.dumps(rows,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
            styles+='\n'+(ROOT/'reports.css').read_text()
            js=(ROOT/'reports.js').read_text()
        tabs = ''.join(f'<a href="{name}.html"' + (' aria-current="page"' if name == mode else '') +
                       f'>{text}</a>' for name,text in tabs_list)
        page = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer">
<title>{label} · 观势</title>
<link rel="stylesheet" href="investor-desk.css?v={rev('investor-desk.css')}">
<link rel="stylesheet" href="desk-flow.css?v={rev('desk-flow.css')}"><style>{styles}</style>
<script defer src="answer-work.js?v={rev('answer-work.js')}"></script></head>
<body>{header('papers',rev('records/answer-version.json'))}
<main id="library" data-view="{mode}">
<div class="lib-tools"><nav aria-label="论文栏目">{tabs}</nav><div id="filters"></div></div>
<div id="reading"><aside><nav aria-label="{label}目录" id="shelf"></nav></aside><article id="study"></article></div>
<noscript>请启用 JavaScript 查看栏目与交互内容。</noscript></main>
<script type="application/json" id="edition">{data}</script><script>(()=>{{"use strict";
{js}
}})()</script></body></html>"""
        (out / (mode + '.html')).write_text(page)
