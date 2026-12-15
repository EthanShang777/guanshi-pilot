"""Dated, independently sourced follow-ups to immutable weekly articles.

The discovery feed is private. Nothing here reads it or treats popularity as evidence.
"""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from html import escape as h
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from reader import TOPICS
from investor_scope import role_only
from research_cycle import check_daily, require

FILE = 'research-updates.json'
STATES = {'support': '得到支持', 'challenge': '出现反证', 'open': '仍待验证', 'follow': '新进展'}


def source_key(url):
    """Remove referral tracking without dropping meaningful article identifiers."""
    source = urlsplit(url)
    key = (source.hostname or '').lower().removeprefix('www.') + source.path.rstrip('/')
    if source.query:
        parts = [v for v in source.query.split('&') if not v.lower().startswith(('utm_', 'gclid=', 'fbclid='))]
        if parts:
            key += '?' + '&'.join(sorted(parts))
    return sha256(key.encode()).hexdigest()[:18]


def identity(row):
    key=source_key(row['sources'][0]['url'])
    # Two legacy morning articles can discuss one paper in different research areas.
    if row.get('kind')!='update':
        return sha256((key+':'+row['report']).encode()).hexdigest()[:18]
    return key


def original(url):
    host = (urlsplit(url).hostname or '').lower().strip('.')
    return not any(host==d or host.endswith('.'+d) for d in
                   ('aihot.news','aihot.virxact.com','aihot.space'))


def impacted(row):
    return row.get('impacts') or [dict(report=row['report'], state='follow', why=row['question'])]


def discovery_url(value):
    return isinstance(value,str) and bool(re.fullmatch(r'https://aihot\.news/(?:items/[a-zA-Z0-9_-]{6,90}|story/[a-f0-9-]{36})',value))


def check_update(row, reports):
    day = date.fromisoformat(row['edition'])
    check_daily(dict(date=str(day),items=[row]),reports)
    require(row['kind'] in ('daily','update') and (row.get('impacts') or row['kind']=='daily'),
            'missing editorial comparison')
    if 'discovery' in row:
        require(discovery_url(row['discovery']), 'invalid discovery link')
    ids = set()
    for item in impacted(row):
        rid = item['report']
        require(rid not in ids and rid in reports and item['state'] in STATES and item['why'].strip(),
                'unknown, duplicate or incomplete follow-up')
        ids.add(rid)
        report = reports[rid]
        require((report.get('published') or report['week']) <= str(day), 'referenced week not released')
        prior = {source_key(s['url']) for s in report['sources']}
        require(any(s['date']>report['end'] and source_key(s['url']) not in prior for s in row['sources']),
                'no new source since weekly evidence')
    require(row['report'] in ids, 'missing primary report')
    for source in row['sources']:
        require(original(source['url']), 'cite original sources')


def combined(archive, issue):
    """Dated briefs stay readable after tomorrow's edition replaces research-daily."""
    rows = {identity(v):v for v in archive}
    require(len(rows)==len(archive),'duplicate archived original')
    for item in issue['items']:
        key=identity(item)
        require(key not in rows, 'duplicate daily original')
        rows[key]=dict(item,edition=issue['date'],kind='daily')
    return sorted(rows.values(),key=lambda r:r['edition'],reverse=True)


def load(reports, issue=None):
    if issue is None:
        issue = json.loads(Path('research-daily.json').read_bytes())
    archive = json.loads(Path(FILE).read_bytes())
    rows=combined(archive,issue)
    for row in rows:
        check_update(row,reports)
    return rows


def ref(rid, key):
    return 'report-'+rid+'.html#update-'+key


def impact_list(rows):
    groups = defaultdict(list)
    for row in rows:
        for impact in impacted(row):
            groups[impact['report']].append((row,impact))
    return groups


def lead_links(row, reports):
    """A cross-topic comparison is a link to a question, not evidence about an issuer."""
    out=[]
    for target in impacted(row):
        rid=target['report']
        if rid==row['report']:
            continue
        report=reports[rid]
        out.append((TOPICS[report['topic']]+'周报',ref(rid,identity(row))))
    return out


def render_article(rid, pairs, reports):
    if not pairs:
        return ''
    items=[]
    for row, impact in pairs:
        key=identity(row)
        sources=''.join(f'<a href="{h(s["url"])}" target="_blank" rel="noreferrer">{h(s["date"][5:].replace("-", "."))} {h(s["title"])} ↗</a>'
                        for s in row['sources'])
        if row.get('discovery'):
            sources+=f'<a href="{h(row["discovery"])}" target="_blank" rel="noreferrer">AIHOT 线索 ↗</a>'
        others=''.join(f'<a href="{ref(t["report"],key)}">{h(TOPICS[reports[t["report"]]["topic"]])}周报 →</a>'
                       for t in impacted(row) if t['report']!=rid)
        state=impact['state']
        note=impact['why'] if state!='follow' else row['question']
        items.append(f'<details class="proof-entry" id="update-{key}"><summary>'
                     f'<time datetime="{row["edition"]}">{row["edition"]} 更新</time><span class="proof-state {state}">{STATES[state]}</span>'
                     f'<strong>{h(note)}</strong></summary>'
                     f'<a class="proof-return" href="#story">回看原问题 · {h(reports[rid]["question"])} ↑</a>'
                     f'<p>{h(row["read"])}</p>'
                     f'<p class="proof-next"><b>核验</b>　{h(row["check"])}</p>'
                     f'<div class="proof-links">{sources}{others}</div></details>')
    return ('<section id="updates" class="proof-after" aria-labelledby="proof-heading">'
            '<h2 id="proof-heading">本期判断追踪</h2>'+''.join(items)+'</section>')


def research_status(item):
    for impact in item.get('impacts',[]):
        if impact['report']==item['report']:
            state=impact['state']
            return (f'<p class="brief-impact"><b class="proof-state {state}">{STATES[state]}</b>'
                    f'<span>{h(impact["why"])}</span></p>')
    return ''


# Verified companion original for the 14 Dec round. A second announcement is only
# interchangeable for this transaction and only when the press reference remains attached.
COMPANIONS = {
    ('e5c2f90a0856f4913d532af8','https://www.chinaventure.com.cn/flash/20261214-90359.html'):
        'https://www.dmrobot.com/news/267.html',
}


def supported(row,key,day,urls):
    originals={source_key(u) for u in urls}
    originals.update(source_key(COMPANIONS[key,u]) for u in urls if (key,u) in COMPANIONS)
    return any(s['date']==day and source_key(s['url']) in originals for s in row['sources'])


def exact_deal(row, deals):
    """Never use a portfolio or a topic as evidence of participation in a round."""
    given=row.get('deal')
    candidates=[deals.get(given['id'])] if given else deals.values()
    matches=[]
    for event in candidates:
        if not event or not event['title'] or event['title'] not in row['read']:
            continue
        company=re.fullmatch(r'company\.html\?id=([a-f0-9]{24})',event.get('objectHref',''))
        if not company or not supported(row,event['id'],event['day'],event['sources']):
            continue
        ref=dict(id=event['id'],name=event['title'],company=company[1])
        if not given or given==ref:
            matches.append(ref)
    return matches[0] if len(matches)==1 else {}


def write_relations(root, rows, days):
    """Join a company, its named investors and the transaction from the same disclosure."""
    links=defaultdict(list)
    shards={}
    by_day={}
    for row in rows:
        deal=row.get('deal')
        if not deal:
            options={}
            for s in row['sources']:
                d=s['date']
                if d not in by_day:
                    path=root/f'today-{d}.json'
                    events=days.get(d)
                    if events is None:
                        events=json.loads(path.read_bytes()) if path.is_file() else []
                    by_day[d]={e['id']:dict(e,day=d) for e in events if e['kind']=='融资' and e.get('sources')}
                options.update(by_day[d])
            deal=exact_deal(row,options)
        if not deal or deal['name'] not in row['read']:
            continue
        key=deal['id']
        shard=key[:2]
        if shard not in shards:
            path=root/f'deal-{shard}.json'
            shards[shard]=json.loads(path.read_bytes()) if path.exists() else {}
        d=shards[shard].get(key) or {}
        if d.get('key')!=key or d.get('company')!=deal['name'] or d.get('companyHref')!='company.html?id='+deal['company']:
            continue
        if not supported(row,key,d.get('day'),d.get('sources') or []):
            continue
        targets={'deal:'+key,'company:'+deal['company']}
        for name,url in d.get('parties',[]):
            if url.startswith('institution.html?id=') and not role_only(name):
                targets.add('institution:'+url.split('=')[-1])
        for target in sorted(targets):
            links[target].append(dict(date=row['edition'],href=ref(row['report'],identity(row)),
                                      title=row['question'],name=deal['name'],deal=key))
    (root/'research-relations.json').write_text(json.dumps(links,ensure_ascii=False,sort_keys=True,separators=(',',':')))
