"""Build research leads from the same public files as the daily table. No personal data."""
from collections import defaultdict
from datetime import date, timedelta
from hashlib import sha256
from html import escape as h
from pathlib import Path
from urllib.parse import urlsplit
import json
import re

from reader import TOPICS, event_url
import research_updates as updates
from research_cycle import check_daily, today as shanghai_today

ORDER = ['embodied-intelligence', 'world-model', 'ai-applications', 'ai-infra', 'ai4s', 'rsi', 'ai-hardware']
ID = re.compile(r'(company|institution)\.html\?id=([a-f0-9]{24})')


def stamp(s):
    return s[5:10].replace('-', '.')


def issues(reports):
    latest = {}
    for rid, r in reports.items():
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}-[a-z0-9-]+', rid):
            continue
        day = r['week']
        topic = r['topic']
        if topic in TOPICS and (topic not in latest or day > latest[topic]['day']):
            latest[topic] = dict(day=day, published=r.get('published'), start=r.get('start'), end=r.get('end'),
                                 title=r.get('question') or r['title'], backfilled=r.get('backfilled'), name=TOPICS[topic],
                                 url='report-'+rid+'.html', rid=rid)
    return {t: latest[t] for t in dict.fromkeys(ORDER + list(TOPICS)) if t in latest}


def watch_topics(reports):
    # Inert topic data supports watch matching. The directory lives on reports.html.
    current = issues(reports)
    common = {(r['day'], r['published'], r['start'], r['end']) for r in current.values()}
    rows = []
    for topic, r in current.items():
        day = '' if len(common) == 1 else '<time>'+h(stamp(r['day']))+'</time>'
        report = reports[r['rid']]
        focus = next((e for e in report.get('events', []) if e['title'] == report.get('lead_evidence')), None)
        excerpt = report.get('reading_lead') or report.get('summary') or ''
        if len(excerpt) > 240:
            excerpt = excerpt[:239] + '…'
        check = report.get('check','')
        proof = event_url(r['rid'], focus) if focus else ''
        rows.append(f'<li data-topic="{h(topic)}" data-read="{h(excerpt)}" data-check="{h(check or "")}" '
                    f'data-proof="{h(proof)}"><a href="{h(r["url"])}">'
                    f'<strong>{h(r["name"])}</strong><span>{h(r["title"])}</span>{day}</a></li>')
    return '<template id="watch-topics-data"><ul>'+''.join(rows)+'</ul></template>'


def candidates(reports, days, through, evidence=()):
    """Only connect named, sourced facts. A story expires even if no newer deal exists."""
    cutoff = (date.fromisoformat(through) - timedelta(days=13)).isoformat()
    deals = {r['id']: dict(r, day=d) for d in sorted(days, reverse=True) if cutoff <= d <= through
             for r in days[d] if r['kind'] == '融资' and r.get('sources')
             and re.fullmatch(r'[0-9a-f]{24}', r['id']) and r.get('href') == 'deal.html?id='+r['id']
             and ID.fullmatch(r.get('objectHref', ''))}
    rows = []

    def add(label, question, read, check, actor, name, events, links, topic=''):
        target = ID.fullmatch(actor)
        if not target:
            return
        rows.append(dict(label=label, question=question, read=read, check=check,
                         actor=actor, name=name, key=':'.join(target.groups()), topic=topic,
                         events=events, day=max(e['day'] for e in events), links=links))

    # A prior report may have multiple actors. Never promote a group mention into a company claim.
    anchored = defaultdict(list)
    for proof in evidence:
        targets = proof.get('targets') or []
        if len(targets)!=1 or targets[0].get('type')!='company' or not proof.get('sources'):
            continue
        anchor = re.fullmatch(r'report-([a-z0-9-]+)\.html#evidence-[a-f0-9]{14}', proof.get('href', ''))
        if anchor and anchor[1] in reports and targets[0].get('id'):
            r = reports[anchor[1]]
            anchored['company.html?id='+targets[0]['id']].append((r.get('published') or r['week'],r,proof))
    for item in deals.values():
        choices = [v for v in anchored[item['objectHref']] if v[0]<item['day']]
        if not choices or not item.get('stage'):
            continue
        day, report, old = max(choices,key=lambda p:p[0])
        name=item['title']
        add('周报回访', f'{name} 的{item["stage"]}能回答周报里的问题吗？',
            f'{stamp(day)} 期周报曾记录“{old["title"]}”。{stamp(item["day"])} 的档案披露了{item["stage"]}，仍需核对两项材料的业务进展。',
            '对照当时提到的项目，检查本次披露是否给出了可比的结果、验收时间或付款依据。',
            item['objectHref'],name,[item],[(stamp(day)+' 周报原文',old['href']),
                (stamp(item['day'])+' 融资披露',item['href'])],report['topic'])
        break
    # Group only explicitly named lead roles with one institutional ID and distinct company IDs.
    leads = defaultdict(dict)
    for deal in deals.values():
        if not deal.get('stage') or not deal.get('sectorId') or deal['sectorId']=='unknown':
            continue
        for name, url in deal.get('parties', []):
            if not ID.fullmatch(url) or not url.startswith('institution.') or not (
                    {'领投','联合领投'} & set(deal.get('roles', {}).get(name, []))):
                continue
            leads[url, name, deal['sectorId'], deal['stage']].setdefault(deal['objectHref'], deal)
    for (url, name, sector, stage), group in leads.items():
        if len(group) < 2:
            continue
        a,b = list(group.values())[:2]
        same = '同日披露' if a['day']==b['day'] else '近期披露'
        label = a.get('section') if a.get('section')==b.get('section') else ''
        category = 'AI' if label=='人工智能' else (label or '')
        stage_label = re.sub(r'([A-Z])轮', r'\1 轮', stage)
        titles = [f'{x["title"]}（{x.get("amount") or "金额未披露"}）' for x in (a,b)]
        add('机构动向', f'{name} 领投的两笔 {category} {stage_label}{same}',
            f'{titles[0]}与 {titles[1]} 都披露了这家机构的领投角色。轮次和方向相同，单凭两笔交易还无法判断机构的整体策略。',
            '比较两家公司的采购决策人和续约条件，再核对这家机构在同一方向的其他投资。', url, name, [a,b],
            [(stamp(x['day'])+' '+x['title'], x['href']) for x in (a,b)])
        break
    for x in deals.values():
        if re.search(r'轮.{1,18}轮合计', x.get('amount') or ''):
            add('融资核对', x['title']+'的融资额为什么不能全算进一轮？',
                '档案保留的金额原文为“'+x['amount']+'”。做同轮次比较时，把这条记录单列，以免高估单轮规模。',
                '查找各轮独立公告或交割文件，分别核对金额与日期。',x['objectHref'], x['title'], [x],
                [(stamp(x['day'])+' '+x['title']+' 披露',x['href'])])
            break
    if not rows:
        # An unreviewed date can still carry the latest evidence. Never recycle yesterday's conclusions.
        for x in deals.values():
            if not x.get('stage') or not x.get('amount'):
                continue
            add('最新披露', x['title']+' 的'+x['stage']+'，哪些信息可以确认？',
                f'{x["title"]} 披露的融资金额为{x["amount"]}。该记录采用{x.get("dateKind") or "档案日期"}。',
                '从原始披露核对交易范围、投资方角色和实际交割日期。',x['objectHref'],x['title'],[x],
                [(stamp(x['day'])+' 融资档案',x['href'])])
            break
    return rows[:3]


def lead(item, first, root=None):
    def cite(label, url):
        # Preserve the evidence as seen when following. Do not use the interpretation as evidence.
        content = {}
        if url.startswith('report-') and root:
            key = sha256(url.encode()).hexdigest()[:24]
            path = root / f'report-evidence-{key[:2]}.json'
            entry = json.loads(path.read_bytes()).get(key) if path.exists() else None
            if entry and entry.get('href')==url:
                content = {'evidenceId':key, 'snapshot':{k:entry.get(k,'') for k in (
                    'excerpt','attribute','date','period','report','topic','sources')}}
        elif url.startswith('deal.html'):
            row = next(e for e in item['events'] if e['href']==url)
            content = {'snapshot':dict(date=row['day'], attribute=row.get('dateKind') or '融资披露',
                excerpt=' · '.join(filter(None,[row['title'],row.get('stage'),row.get('amount'),
                    '、'.join(name+''.join(roles) for name,roles in row.get('roles',{}).items() if roles)])),
                sources=[dict(url=u,title=urlsplit(u).hostname or '披露来源') for u in row['sources'][:4] if isinstance(u,str) and u.startswith('https://')])}
        meta=h(json.dumps(content,ensure_ascii=False,separators=(',',':')))
        outbound = ' rel="noreferrer" target="_blank"' if url.startswith("https://") else ""
        return f'<a{outbound} href="{h(url)}" data-reference="{meta}">{h(label)}</a>'
    links = ''.join(cite(label, url) for label, url in item['links'])
    targets = {item['key'], *item.get('related', [])}
    if item['topic']:
        targets.add('sector:topic-'+item['topic'])
    for event in item['events']:
        if event.get('sectorId') and event['sectorId']!='unknown':
            targets.add('sector:'+event['sectorId'])
        for url in [event['objectHref'], *[party[1] for party in event.get('parties', [])]]:
            if m := ID.fullmatch(url):
                targets.add(':'.join(m.groups()))
    attrs = ' '.join(f'data-{key}="{h(item[key])}"' for key in ('key','name','actor','day'))
    lenses = h(json.dumps(item.get('lenses',[]),ensure_ascii=False,separators=(',',':')))
    attrs += f' data-lenses="{lenses}" data-case="{h(" ".join(item.get("case",[])))}"'
    # Surface a complete statement on compact rows without cutting numbers or qualifications.
    sentences=re.split('(?<=[。！？])',item['read'])
    fact=next((v.strip() for v in sentences[:2] if 18<=len(v.strip())<=78
               and v.strip().endswith('。') and not re.match(r'^(上期|上周|.{0,10}周报|.{0,10}论文选读)',v.strip())), '')
    teaser=f'<span class="brief-fact">{h(fact)}</span>' if fact else ''
    marker = ('<span class="brief-toggle" aria-hidden="true"></span>' if item.get('lenses') else
              f'<time datetime="{h(item["day"])}">{stamp(item["day"])}</time>')
    discovery=''
    if item.get('discovery'):
        attrs+=' data-hot="true"'
        discovery=f'<a class="hot-origin" href="{h(item["discovery"])}" rel="noreferrer" target="_blank">AIHOT 线索 ↗</a>'
    if item.get('kind')=='update':
        attrs+=' data-update="true"'
    note=('<em class="brief-date">'+stamp(item['day'])+' 更新</em>' if item.get('dated') else
          '<em>日内更新</em>' if item.get('kind')=='update' else '')
    return (f'<details class="brief-item" {attrs} data-relevant="{h(" ".join(sorted(targets)))}"'
            + (' open' if first else '') + '><summary>'
            + f'<span class="brief-tag">{h(item["label"])}{note}</span>'
            + f'<strong>{h(item["question"])}</strong>'
              f'{marker}{teaser}</summary>'
              f'<div class="brief-copy"><p>{h(item["read"])}</p>'
              f'<div class="brief-relevance" hidden></div>{updates.research_status(item)}<p class="brief-check"><b>下一步</b><span>{h(item["check"])}</span></p>'
              '<div class="brief-actions"><button type="button" data-track>跟踪这个问题</button>'
              f'<div class="brief-links">{links}{discovery}</div></div></div></details>')


def daily_rows(issue, reports, days, root):
    """Use dated research as authored. Links to live financing are an optional, exact join."""
    check_daily(issue, reports)
    rows = []
    deals = {v['id']:dict(v,day=d) for d,batch in days.items() for v in batch
             if v['kind']=='融资' and v.get('sources') and d<=issue['date']}
    for row in issue['items']:
        rid = row['report']
        r = reports[rid]
        prev = next(e for e in r['events'] if e['title']==row['evidence'])
        topic = row['topic']
        name = TOPICS[topic]
        target = 'sector:topic-'+topic
        href = 'answer-work.html?type=sector&id=topic-'+topic
        events = []
        old = event_url(rid,prev)
        earlier = ['research:'+rid]
        digest = sha256(old.encode()).hexdigest()[:24]
        path = root/f'report-evidence-{digest[:2]}.json'
        snapshot = json.loads(path.read_bytes()).get(digest,{}) if path.is_file() else {}
        if snapshot.get('href')==old:
            earlier.extend(t['type']+':'+t['id'] for t in snapshot['targets'])
        links = [(stamp(r['week'])+' 周报',old),('判断追踪',updates.ref(rid,updates.identity(row)))]
        links.extend(updates.lead_links(row,reports))
        related = [*earlier]
        for extra in updates.impacted(row):
            related.extend(('research:'+extra['report'],'sector:topic-'+reports[extra['report']]['topic']))
            if extra['report']!=rid:
                earlier.extend(('research:'+extra['report'],'sector:topic-'+reports[extra['report']]['topic']))
        # Preserve editor-curated historical IDs, still checked against company, round and date
        # below. Incoming Dots briefs and inferred connections must match the original as well.
        trusted = row.get('deal') if not issue.get('dotsComment') and not row.get('kind') else None
        ref = trusted or updates.exact_deal(row,deals)
        event = deals.get(ref.get('id'))
        if event and event['href']=='deal.html?id='+ref['id'] and event['title']==ref['name'] and (
                event['objectHref']=='company.html?id='+ref['company']) and event['day']>r['end']:
            name = event['title']
            target = 'company:'+ref['company']
            href = event['objectHref']
            events.append(event)
            links.append((stamp(event['day'])+' 融资档案',event['href']))
        links.extend((stamp(s['date'])+' '+s['title'],s['url']) for s in row['sources'])
        rows.append(dict(row, label=TOPICS[topic],key=target,actor=href,name=name,day=issue['date'],
                         links=links,events=events,related=related,case=earlier))
    return rows


def recent_hot_research(timeline, now, stories):
    """Only our dated, previously published analysis when the personal reader is off or unavailable."""
    seen = {s.get('discovery') for s in stories}
    rows = []
    for row in timeline:
        origin = row.get('discovery')
        if not origin or origin in seen or not 0 <= (now-date.fromisoformat(row['edition'])).days < 3:
            continue
        seen.add(origin)
        url = updates.ref(row['report'],updates.identity(row))
        rows.append(f'<details><summary><small>{stamp(row["edition"])}　观势研判</small>'
                    f'<strong>{h(row["question"])}</strong></summary><p>{h(row["read"])}</p>'
                    f'<p>下一步　{h(row["check"])}</p><a href="{h(url)}">判断追踪</a></details>')
    return '<div id="ai-reviewed">'+''.join(rows)+'</div>'


def financing_preview(days, through):
    """Ship only the same three dated links as the hydrated view."""
    start = (date.fromisoformat(through) - timedelta(days=6)).isoformat()
    rows = []
    for day in sorted(days, reverse=True):
        if start <= day <= through:
            for obj in days[day]:
                if obj['kind'] != '融资':
                    continue
                terms = ' · '.join(filter(None,[obj.get('stage'),obj.get('amount')])) or '事件详情'
                rows.append(f'<div><a href="{h(obj["objectHref"])}"><strong>{h(obj["title"])}</strong></a>'
                            f'<small><a href="{h(obj["href"])}">{h(terms)}</a></small>'
                            f'<time datetime="{day}">{day[5:].replace("-", ".")}</time></div>')
                if len(rows) == 3:
                    return ''.join(rows)
    return ''.join(rows) or '<p>近 7 天暂无已收录的融资披露。</p>'


def home(out):
    reports = json.loads(Path('research-index.json').read_bytes())
    root = out/'records'
    today = json.loads((root/'today.json').read_bytes())
    through = today['through']
    first = (date.fromisoformat(through) - timedelta(days=13)).isoformat()
    days = {d: today['week'][d] if d in today['week'] else json.loads((root/f'today-{d}.json').read_bytes())
            for d in today['days'] if first <= d <= through}
    issue = json.loads(Path('research-daily.json').read_bytes())
    (root/'research-daily.json').write_text(json.dumps(issue, ensure_ascii=False,separators=(',',':')))
    timeline=updates.load(reports,issue)
    (root/updates.FILE).write_text(json.dumps(timeline,ensure_ascii=False,separators=(',',':')))
    updates.write_relations(root,timeline,days)
    now=shanghai_today()
    age = (now-date.fromisoformat(issue['date'])).days
    if 0<=age<=6:
        stories = daily_rows(issue,reports,days,root)
        extra=[row for row in timeline if row['kind']=='update' and row['edition']==issue['date']]
        if extra:
            news=daily_rows(dict(date=issue['date'],items=extra),reports,days,root)
            stories=news[:1]+stories[:3]+news[1:]+stories[3:]
        edition = issue['date']
        fallback = h(issue.get('notice',''))
    else:
        # Keep the rest of the site usable during a missed cycle, without redating old analysis.
        evidence = (p for shard in sorted(root.glob('report-evidence-??.json'))
                    for p in json.loads(shard.read_bytes()).values())
        stories = candidates(reports, days, min(through,str(shanghai_today())), evidence)
        edition = ''
        fallback = '本期没有可交叉核对的披露。'
    rows=[lead(s,i==0,root) for i,s in enumerate(stories)]
    if len(rows)>5:
        rows.insert(4,'<h2 id="brief-more">值得关注的新变化</h2>')
    html=''.join(rows)
    if not html:
        html = f'<p>{fallback} <a href="reports.html">回看周报</a></p>'
    return (Path('investor-workbench.html').read_text()
            .replace('__BRIEF_DATE__',edition)
            .replace('__THROUGH__',through)
            .replace('<!--funding-preview-->',financing_preview(days,through))
            .replace('<!--research-leads-->',html)
            .replace('<!--recent-hot-research-->',recent_hot_research(timeline,now,stories))
            .replace('<!--watch-topics-data-->',watch_topics(reports)))
