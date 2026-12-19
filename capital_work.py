"""Build public fund and LP lookup from reviewed disclosures. Never read browser state."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import shutil

from investor_scope import OUT_OF_FINANCING
from capital_cash import capital_status, fund_budget
from fund_master import token, seed_facts, clean_partner_identity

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
            hrefs = {event[7] for event in institution.get('events',[]) if event[3] not in OUT_OF_FINANCING}
            if hrefs:
                shard[key] = {href:classifications[href] for href in sorted(hrefs) if href in classifications}
        (records/file.name.replace('institution-', 'portfolio-class-')).write_text(encode(shard))


def publish_institution_roles(records, funds, lps, index):
    """Project exact verified roles; raw LP and fund IDs remain valid for saved records."""
    roles = {}
    def role(key, name):
        return roles.setdefault(key, {'name': name, 'managed': [], 'related': [], 'lpKeys': []})
    by_fund = {r['id']: r for r in index if r['kind']=='fund'}
    def summary(key, relation, source):
        versions=funds[key]['versions']
        latest=versions[-1]
        status=funds[key]['statusFacts']
        head=status[0] if status else {}
        stage=' · '.join(filter(None,[head.get('label'),head.get('paidStatus')]))
        return {'id':key,'name':latest['fundName'],'currency':by_fund[key]['currency'],
                'basis':latest['capitalBasis'],'sizeCny':latest.get('sizeCny'),'sizeUsd':latest.get('sizeUsd'),
                **({'sizeJpy':latest['sizeJpy']} if 'sizeJpy' in latest else {}),
                'stage':stage,'statusFacts':status,'stageDate':head.get('date'),'stageAsOf':head.get('asOf'),'stageSource':head.get('source'),
                'date':latest['source']['date'],'relation':relation,'source':source}
    for row in index:
        key=row['id']
        if row['kind']=='lp':
            matches={v['partner']['existingInstitution'] for v in lps[key]['versions'] if v['partner'].get('existingInstitution')}
            canonical=next(iter(matches)) if len(matches)==1 else key
            row['institutionId']=canonical
            row['href']=f'institution.html?id={canonical}&view=capital&role=lp'
            role(canonical,row['name'])['lpKeys'].append(key)
            if canonical!=key:
                role(key,row['name'])['redirect']=canonical
        else:
            manager=row.get('managerId') or key
            role(key,row['name'])['fund']=key
            if manager!=key:
                role(manager,row['managerName'])['managed'].append(summary(key,'管理基金',funds[key]['versions'][-1]['source']['url']))
            row['href']=f'institution.html?id={manager}&view=capital&fund={key}'
    pending_candidates={}
    for fund_id, record in funds.items():
        for v in record['versions']:
            for p in v['partners']:
                if p.get('role')!='合伙人类别待核':
                    continue
                key=p.get('existingInstitution') or p['id']
                entry=role(key,p['name'])
                entry.setdefault('pending',[]).append({'fundId':fund_id,'fundName':v['fundName'],'partner':p,
                    'basis':v['capitalBasis'],'date':p.get('registeredInterest', {}).get('observedOn', v['source']['date']),
                    'source':p.get('source') or v['source']['url']})
                pending_candidates[key]={'kind':'institution','id':key,'name':p['name'],'aliases':p.get('aliases') or [],
                    'href':f'institution.html?id={key}&view=capital&role=partner','context':'基金合伙人 · 类别待核'}
    (records/'capital-partner-candidates.json').write_text(encode(list(pending_candidates.values())))
    # The public archive distinguishes a brand affiliation, GP and registered manager.
    for path in records.glob('institution-??.json'):
        for key, obj in json.loads(path.read_bytes()).items():
            relations=[(href.removeprefix('institution.html?id='),src,label)
                       for _,href,src,label in obj.get('relatedInstitutions',[])]
            relations.extend((gp['fundId'],gp['source'],gp.get('role') or '普通合伙人')
                             for gp in obj.get('gpFundRelations',[]))
            relations.extend((item['fundId'],item['source'],'申报投资顾问') for item in obj.get('advisedFundRelations',[]))
            for fund_key,src,relation in relations:
                if fund_key not in funds or fund_key==key:
                    continue
                entry=role(key,obj['name'])
                if any(item['id']==fund_key for item in entry['managed']+entry['related']):
                    continue
                entry['related'].append(summary(fund_key,relation,src))
    shards=defaultdict(dict)
    for key, entry in roles.items():
        shards[key[:2]][key]=entry
    for prefix in range(256):
        bucket=f'{prefix:02x}'
        (records/f'institution-roles-{bucket}.json').write_text(encode(shards[bucket]))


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
            # Keep the original disclosure key for terms and existing LP links.
            lid = token('institution'+partner['name'])
            partner = clean_partner_identity(partner)
            partners.append(dict(partner, id=lid))
            if partner.get('role')=='合伙人类别待核':
                continue
            lp = lps.setdefault(lid, {'name':partner['name'], 'versions':[], 'terms':[]})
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
    cash_rows=json.loads((BASE/'capital-cash-sources.json').read_text())
    cash={r['id']:r for r in sorted(cash_rows,key=lambda row:row['asOf']) if r['kind']=='fund'}
    for fid, fund in funds.items():
        fund['statusFacts']=capital_status(fund)
        fund['budget']=fund_budget(fid,fund,cash.get(fid))
    from collections import Counter
    coverage=dict(funds=len(funds),status=dict(Counter(f['budget']['status'] for f in funds.values())),
                  withMonetaryFacts=sum(bool(f['budget']['facts'] or f['budget'].get('cash')) for f in funds.values()))
    (records/'capital-budget-coverage.json').write_text(encode(coverage))
    index = []
    for kind, entities in [('fund',funds),('lp',lps)]:
        shards = defaultdict(dict)
        for key, record in sorted(entities.items()):
            latest = record['versions'][-1]
            dates = [v['source']['date'] for v in record['versions']] + [t['asOf'] for t in record['terms']]
            fields = {}
            if kind=='fund':
                dates.extend(s['asOf'] for v in record['versions'] for s in v.get('publishedStatistics',[]))
                dates.extend(f['asOf'] for f in record['statusFacts'])
                fields.update(managerId=latest['managerId'],managerName=latest['managerName'])
                currencies = {code for v in record['versions']
                              for col,code in [('sizeUsd','USD'),('sizeCny','CNY'),('sizeJpy','JPY')]
                              if v.get(col) is not None}
                fields['currency'] = next(iter(currencies)) if len(currencies)==1 else ''
                sales = [s['firstSaleOn'] for v in record['versions'] for s in v.get('publishedStatistics',[]) if s.get('firstSaleOn')]
                sales.extend(s['asOf'] for v in record['versions'] for s in v.get('publishedStatistics',[]) if s.get('scope')=='首次募集实缴完成')
                if sales:
                    fields['raisingDate']=max(sales)
                aliases = {s for v in record['versions'] for s in v['source'].get('aliases',[]) if isinstance(s,str)}
                context = latest['managerName']
            else:
                dates.extend(v['partner']['commitmentReview']['date'] for v in record['versions'] if v['partner'].get('commitmentReview'))
                aliases = {s for v in record['versions'] for s in v['partner'].get('aliases',[]) if isinstance(s,str)}
                context = latest['fundName']
            href = f'capital.html?kind={kind}&id={key}'
            index.append(dict(kind=kind,id=key,name=record['name'],aliases=sorted(aliases),context=context,
                href=href,evidenceVersion=hashlib.sha256(encode(record).encode()).hexdigest()[:16],disclosedOn=max(dates),**fields))
            shards[key[:2]][key]=record
        for prefix, shard in shards.items():
            (records/f'capital-{kind}-{prefix}.json').write_text(encode(shard))
    publish_institution_roles(records, funds, lps, index)
    (records/'capital-index.json').write_text(encode(index))
    for filename in ['capital.html','capital-work.js','institution-work.js','institution-portfolio.js','capital-work.css','institution-views.js','institution-views.css',
                     'fa-navigation.js','fa-match.js','fa-projects.js','fa-store.js']:
        shutil.copyfile(BASE/filename,out/filename)
    institution = out/'institution.html'
    if institution.exists():
        html = institution.read_text()
        anchor = '<script defer src="institution-views.js'
        if 'src="institution-work.js' not in html:
            html = html.replace(anchor,'<link rel="stylesheet" href="capital-work.css"><script defer src="watch-work.js"></script><script defer src="capital-cash.js"></script><script defer src="capital-work.js"></script><script defer src="institution-work.js"></script>'+anchor)
        if 'src="institution-portfolio.js' not in html:
            html=html.replace('<script defer src="institution-work.js','<script defer src="institution-portfolio.js"></script><script defer src="institution-work.js')
        # The new object header owns its actions; the directory keeps its existing controller.
        html = html.replace('id="inst-app" data-mode="profile"','id="inst-app" data-mode="institution"')
        institution.write_text(html)
    from capital_cash import publish_cash
    publish_cash(BASE,out)
    return index
