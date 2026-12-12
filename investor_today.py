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
            if industry['group']:
                params['group'] = industry['group']
            if industry['direction']:
                params['dir'] = industry['direction']
            days[day].append(dict(industry=industry, industryHref='answer-work.html?'+urlencode(params)+'#financing', kind='融资', id=key, title=row['company'], stage=row.get('stage'), amount=row.get('amount'), parties=row.get('parties', []),
                                  pending=[p['rawName'] for p in row.get('participation', [])
                                           if p.get('rawName') and p.get('status') in {'未具名','身份待核'}],
                                  roles=roles_for(row), investors=row.get('investors', []), sectorId=row.get('sectorId'),
                                  business=brief.get('business'), objectHref='company.html?id='+cid, section=row.get('sector'),
                                  sub=row.get('sub'), detail=' · '.join(filter(None, [
                                      row.get('stage'), row.get('amount') or '金额未披露',
                                      '、'.join(row.get('investors', []))])), dateKind=row.get('dateKind'),
                                  href=row['href'], sources=list(dict.fromkeys(row.get('sources', []) + ([brief['source']] if brief else []))),
                                  targets=[row.get('companyHref','').split('=')[-1], row.get('sectorId'),
                                           *[u.split('=')[-1] for _, u in row.get('parties', [])]]))
    for key, report in load(Path('research-index.json')).items():
        day = report.get('published') or report.get('week','')
        if first <= day <= last.isoformat():
            material = next(iter(report.get('events',[])),{})
            references = material.get('sources') or report.get('sources',[])
            days[day].append(dict(kind='研究', id=key, title=material.get('title') or report['title'],
                                  section=report['title'].split('｜')[0],
                                  dateKind='发布', detail=material.get('summary') or report.get('summary',''), href=f'answer-work.html?type=research&id={key}',
                                  sources=[s['url'] for s in references if s.get('url')],sourceLabels={s['url']:s.get('title','') for s in references if s.get('url')}, targets=[key,report.get('topic')]))
    for fund in load(Path('institution-fund-lps.json')) + load(Path('capital-work-disclosures.json')):
        source = fund['source']
        day = source['date']
        if first <= day <= last.isoformat():
            days[day].append(dict(kind='资金', id=fund['fundId'], title=fund['fundName'],
                                  section='基金出资披露', detail=source['issuer'], dateKind=source.get('dateKind','披露'),
                                  href='capital.html?kind=fund&id='+fund['fundId'],
                                  sources=[source['url']], targets=[fund['fundId'],fund.get('managerId')]))
    for day, rows in days.items():
        (records / f'today-{day}.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))
    # Bundle the current week only when small. Keep daily shards for longer windows.
    monday = (last - timedelta(days=last.weekday())).isoformat()
    week = {day: rows for day, rows in days.items() if day >= monday}
    payload = json.dumps(week, ensure_ascii=False, separators=(',', ':')).encode()
    if len(payload) > 800_000 or len(gzip.compress(payload, compresslevel=4)) > 120_000:
        week = {}
    (records / 'today.json').write_text(json.dumps(dict(week=week, days=sorted(days,reverse=True),
        through=coverage['through'], at=coverage.get('snapshotAt'), first=first),ensure_ascii=False,separators=(',',':')))
