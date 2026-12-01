"""Build public fund and LP lookup from reviewed disclosures. Never read browser state."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil

from fund_master import token, seed_facts

BASE = Path(__file__).resolve().parent


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def publish_portfolio_classes(records):
    # Use the company archive's classification independently of historical deal labels.
    classifications = {}
    for file in records.glob('company-??.json'):
        for key, company in json.loads(file.read_bytes()).items():
            if not company.get('redirect'):
                classifications['company.html?id='+key] = [company.get('primary') or '待归类',company.get('sub') or '']
    for file in records.glob('institution-??.json'):
        shard = {}
        for key, institution in json.loads(file.read_bytes()).items():
            hrefs = {event[7] for event in institution.get('events',[]) if event[3] not in {'股权转让','介绍上市','拟增资'}}
            if hrefs:
                shard[key] = {href:classifications[href] for href in sorted(hrefs) if href in classifications}
        (records/file.name.replace('institution-', 'portfolio-class-')).write_text(encode(shard))


def publish(out):
    rows = json.loads((BASE/'institution-fund-lps.json').read_text())
    rows.extend(json.loads((BASE/'capital-work-disclosures.json').read_text()))
    terms = json.loads((BASE/'capital-work-terms.json').read_text())
    seed_facts(rows)
    records = out/'records'
    records.mkdir(parents=True, exist_ok=True)
    publish_portfolio_classes(records)
    funds, lps = {}, {}
    for row in sorted(rows, key=lambda r: (r['source']['date'], r['source']['url'])):
        fid = row['fundId']
        fund = funds.setdefault(fid, {'name':row['fundName'], 'versions':[], 'terms':[]})
        partners = []
        for partner in row['partners']:
            lid = token('institution'+partner['name'])
            lp = lps.setdefault(lid, {'name':partner['name'], 'versions':[], 'terms':[]})
            partners.append(dict(partner, id=lid))
            source = row['source']
            lp['versions'].append({'fundId':fid,'fundName':row['fundName'],'managerId':row['managerId'],
                'managerName':row['managerName'],'basis':row['capitalBasis'], 'partner':partner,
                'source':{k:source[k] for k in ('url','date','dateKind','issuer','lpScope') if k in source}})
        fund['versions'].append(dict(row, partners=partners))
    for term in terms:
        fid, lid = term['fundId'], term['lpId']
        assert any(v['fundId']==fid for v in lps[lid]['versions'])
        assert term['source'].startswith('https://') and term['asOf'] and term['version']
        funds[fid]['terms'].append(term)
        lps[lid]['terms'].append(term)
    index = []
    for kind, entities in [('fund',funds),('lp',lps)]:
        shards = defaultdict(dict)
        for key, record in sorted(entities.items()):
            latest = record['versions'][-1]
            dates = [v['source']['date'] for v in record['versions']] + [t['asOf'] for t in record['terms']]
            fields = {}
            if kind=='fund':
                dates.extend(s['asOf'] for v in record['versions'] for s in v.get('publishedStatistics',[]))
                fields.update(managerId=latest['managerId'],managerName=latest['managerName'])
                currencies = {code for v in record['versions'] for col,code in [('sizeUsd','USD'),('sizeCny','CNY')] if v.get(col) is not None}
                fields['currency'] = next(iter(currencies)) if len(currencies)==1 else ''
                sales = [s['firstSaleOn'] for v in record['versions'] for s in v.get('publishedStatistics',[]) if s.get('firstSaleOn')]
                sales.extend(s['asOf'] for v in record['versions'] for s in v.get('publishedStatistics',[]) if s.get('scope')=='首次募集实缴完成')
                if sales:
                    fields['raisingDate']=max(sales)
                aliases = {s for v in record['versions'] for s in v['source'].get('aliases',[]) if isinstance(s,str)}
                context = latest['managerName']
            else:
                aliases = {s for v in record['versions'] for s in v['partner'].get('aliases',[]) if isinstance(s,str)}
                context = latest['fundName']
            href = f'capital.html?kind={kind}&id={key}'
            index.append(dict(kind=kind,id=key,name=record['name'],aliases=sorted(aliases),context=context,
                href=href,evidenceVersion=hashlib.sha256(encode(record).encode()).hexdigest()[:16],disclosedOn=max(dates),**fields))
            shards[key[:2]][key]=record
        for prefix, shard in shards.items():
            (records/f'capital-{kind}-{prefix}.json').write_text(encode(shard))
    (records/'capital-index.json').write_text(encode(index))
    for filename in ['capital.html','capital-work.js','capital-work.css','institution-views.js','institution-views.css',
                     'fa-navigation.js','fa-match.js','fa-projects.js','fa-store.js']:
        shutil.copyfile(BASE/filename,out/filename)
    return index
