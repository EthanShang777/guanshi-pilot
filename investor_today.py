"""Build the public daily reading list from the same snapshot as the object pages."""
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import urlencode
from industry_taxonomy import classify
from industry_disclosures import event_direction
import json
import gzip
from pathlib import Path


def roles_for(row):
    roles = defaultdict(list)
    for obs in row.get('participation', []):
        if obs.get('status') == '具名':
            for role in obs.get('roles', []):
                if role and role not in roles[obs['name']]:
                    roles[obs['name']].append(role)
    return dict(roles)


def publish(out):
    records = out / 'records'
    load = lambda path: json.loads(path.read_text())
    from industry_v2 import published
    primary=published(records)
    coverage = load(records / 'investor-evidence.json')['coverage']
    last = date.fromisoformat(coverage['through'])
    first = (last - timedelta(days=36)).isoformat()
    briefs = load(Path('investor-company-briefs.json'))
    (records / 'company-briefs.json').write_text(json.dumps(briefs,ensure_ascii=False))
    days = defaultdict(list)
    for shard in sorted(records.glob('deal-??.json')):
        for key, row in load(shard).items():
            day = row.get('day', '')
            if len(day) != 10 or not first <= day <= last.isoformat():
                continue
            cid = row.get('companyHref','').split('=')[-1]
            brief = briefs.get(cid,{})
            industry = classify(row.get('sectorId') or row.get('sector'), event_direction(key, row.get('sub')))
            params = {'type':'sector','id':row.get('sectorId') or 'unknown','basis':'historical'}
            if cid in primary:
                slug,title,g,d,_=primary[cid]
                industry.update(root=title,group=g,direction=d)
                params={'type':'sector','id':'v2-'+slug}
            if industry['group']:
                params['group'] = industry['group']
            if industry['direction']:
                params['dir'] = industry['direction']
            days[day].append(dict(industry=industry, industryHref='answer-work.html?'+urlencode(params)+'#financing', kind='融资', id=key, title=row['company'], stage=row.get('stage'), amount=row.get('amount'), parties=row.get('parties', []),
                                  pending=[p['rawName'] for p in row.get('participation', [])
                                           if p.get('rawName') and p.get('status') in {'未具名','身份待核'}],
                                  roles=roles_for(row), investors=row.get('investors', []), sectorId=row.get('sectorId'),
                                  business=brief.get('business'), objectHref='company.html?id='+cid, section=industry['root'],
                                  sub=row.get('sub'), detail=' · '.join(filter(None, [
                                      row.get('stage'), row.get('amount') or '金额未披露',
                                      '、'.join(row.get('investors', []))])), dateKind=row.get('dateKind'),
                                  href=row['href'], sources=list(dict.fromkeys(row.get('sources', []) + ([brief['source']] if brief else []))),
                                  targets=[row.get('companyHref','').split('=')[-1], row.get('sectorId'), *(['v2-'+primary[cid][0]] if cid in primary else []),
                                           *[u.split('=')[-1] for _, u in row.get('parties', [])]]))
    for key, report in load(Path('research-index.json')).items():
        if report.get('backfilled'):
            continue
        day = report.get('published') or report.get('week','')
        if first <= day <= last.isoformat():
            material = next(iter(report.get('events',[])),{})
            references = material.get('sources') or report.get('sources',[])
            days[day].append(dict(kind='研究', id=key, title=material.get('title') or report['title'],
                                  section=report['title'].split('｜')[0],
                                  dateKind='发布', detail=material.get('summary') or report.get('summary',''), href=f'answer-work.html?type=research&id={key}',
                                  sources=[s['url'] for s in references if s.get('url')],sourceLabels={s['url']:s.get('title','') for s in references if s.get('url')}, targets=[key,report.get('topic')]))
    # Fund and LP disclosures remain in capital/institution projections, not the home edition.
    for day, rows in days.items():
        (records / f'today-{day}.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    # Match the default seven-day view across Mondays. Keep the calendar
    # week when the wider window exceeds the existing transfer budget.
    week = {}
    for back in dict.fromkeys((6, last.weekday())):
        start = (last - timedelta(days=back)).isoformat()
        bundle = {day: rows for day, rows in days.items() if day >= start}
        payload = json.dumps(bundle, ensure_ascii=False, separators=(',', ':')).encode()
        if len(payload) <= 800_000 and len(gzip.compress(payload, compresslevel=4)) <= 120_000:
            week = bundle
            break
    (records / 'today.json').write_text(json.dumps(dict(week=week, days=sorted(days,reverse=True),
        through=coverage['through'], at=coverage.get('snapshotAt'), first=first),ensure_ascii=False,separators=(',',':')))
