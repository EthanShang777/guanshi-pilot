"""Generate the public Pages artifact from the synchronized D1 financing master."""
from collections import defaultdict, Counter
from dataclasses import replace
from hashlib import sha256
from html import escape as esc
from itertools import chain
from pathlib import Path
from urllib.parse import urlencode, urlsplit
import json
import re
import shutil

from fa_publication import SCRIPTS as FA_SCRIPTS, publish_assets as publish_fa_assets, write_fund_index, write_search_indexes
from fund_master import clean_partner_identity, contribution, coverage_facts, https, prepare_cloud, register_coverage, replace_derived, snapshot
from institution_evidence import prepare_cloud as prepare_institution_evidence, project as project_institution_evidence
from reader import build_library
from institution_identity import REVIEWED_ALIASES, public_participant
from financing_review import OUT_OF_FINANCING, project_reviews
from record_identity import flatten, normalize_rows, reconcile_archives, reconcile_disclosures, normalized_name, reviewed_rules, source_urls, stable_id
from sector_taxonomy import BRANCHES, classify_sector, has_fine_direction, public_filter
from update import filename, event_url, link

OUT = Path('public')
NAV = [('index.html','融资事件'),('companies.html','公司档案'),('institutions.html','机构档案'),
       ('reports.html','周报'),
       ('projects.html','我的项目')]
DECKS = {}
SECTOR_SCRIPT = '<script src="sector-filter.js?v=1"></script>'
CSS = Path('site.css').read_text()
BAR = Path('index.html').read_text().split('<div id="local-find"',1)[1].split('</div>',1)[0]
BAR = '<div id="local-find"'+BAR+'</div>'

def dump(path, value):
    path.write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')))

def token(value):
    return stable_id("", value)

def reviewed_company_registrations():
    path = Path('historical-financing/reviewed-company-registrations.json')
    records = json.loads(path.read_text()) if path.is_file() else {}
    codes = set()
    alphabet = '0123456789ABCDEFGHJKLMNPQRTUWXY'
    weights = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
    for company_id, registration in records.items():
        code = registration['creditCode']
        if not re.fullmatch(f'[{alphabet}]{{18}}', code):
            raise ValueError(f'Invalid company credit code: {company_id}')
        checksum = -sum(alphabet.index(char) * weight for char, weight in zip(code, weights)) % len(alphabet)
        if code[-1] != alphabet[checksum] or code in codes or not https(registration['source']):
            raise ValueError(f'Invalid reviewed company registration: {company_id}')
        codes.add(code)
    return records

def page(path,title,section,content,*,meta='',cover=False,with_find=True):
    nav=''.join('<a href="'+u+'"'+(' aria-current="location"' if label==section else '')+'>'+label+'</a>' for u,label in NAV)
    journal = 'data-weekly-reader' in content
    if path in ('deal.html','search.html'):with_find=False
    search=BAR if not journal and with_find and path not in ('companies.html','projects.html') else ''
    if not journal and path not in ('companies.html','company.html') and 'class="arc-track"' not in content:
        component=DECKS.get(section,'')
        # A shared fragment for secondary pages keeps the publication compact.
        if component:content+='<div data-shelf="'+component+'"></div>'

    heading = '' if journal else ('<header class="hero"><h1>'+esc(title)+'</h1>'+
                                  ('<p>'+esc(meta)+'</p>' if meta else '')+'</header>')
    (OUT/path).write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>'+esc(title)+' · 观势</title><style>'+CSS+'</style><header class="top"><a class="brand" href="index.html">观势</a>'
        '<nav aria-label="栏目">'+nav+'</nav></header><main>'+heading+search+('<script src="company-history.js"></script>' if path in ('companies.html','company.html') else '')+content+'</main>'+
        ('<script src="within-page.js"></script>' if search else '')+('<script src="load-shelf.js"></script>' if 'data-shelf=' in content else '<script src="shelf.js"></script>')+'</html>')

def redirect(path,url):
    target = json.dumps(url).replace('<', chr(92)+'u003c')
    (OUT/path).write_text('<!doctype html><meta charset="utf-8"><script>'
        'const target=new URL('+target+',location.href);'
        'for(const [key,value] of new URL(location.href).searchParams)'
        'if(!target.searchParams.has(key))target.searchParams.append(key,value);'
        'if(!target.hash)target.hash=location.hash;location.replace(target.href);'
        '</script><noscript><meta http-equiv="refresh" content="0;url='+esc(url,quote=True)+'"></noscript>'+
        link(url,'打开档案 →'))

def cloud_rows(db):
    from d1 import query
    total=query(db,'SELECT count(*) AS n FROM financing_events')[0]['n']
    last=''
    rows=[]
    while True:
        chunk=query(db,'SELECT * FROM financing_events WHERE event_id>? ORDER BY event_id LIMIT 1000',[last])
        if not chunk:break
        rows.extend(chunk);last=chunk[-1]['event_id']
    if not total or len(rows)!=total:raise ValueError('Incomplete cloud snapshot')
    return rows

def deck(section,counts):
    cards=[]; destinations=[]
    for sector,n in counts.most_common():
        url=sector_url(section,sector)
        cards.append('<div class="arc-slot"><button class="arc-card"><strong>'+esc(sector)+'</strong><b>'+str(n)+
                     {'公司档案':' 家公司','机构档案':' 家机构'}.get(section,' 笔融资')+'</b></button></div>')
        destinations.append('<article class="arc-record" hidden><h2>'+link(url,sector+' →')+'</h2></article>')
    return ('<section class="arc"><div class="arc-track" tabindex="0" aria-label="行业赛道">'+''.join(cards)+
            '</div><div class="arc-bottom"><div>'+''.join(destinations)+'</div><div class="arc-controls"><button aria-label="上一赛道">‹</button>'
            '<output></output><button aria-label="下一赛道">›</button></div></div></section>')

def sector_url(section,sector):
    if section=='融资事件':return filename('sector',sector)
    return filename('companies' if section=='公司档案' else 'institutions',sector)

def financing_table(rows, body_id=''):
    columns=('公司','地区 / 国家','公告日期','轮次 / 类型','融资金额','投资方','估值','所属赛道')
    return ('<div class="finance-scroll" tabindex="0" role="region" aria-label="融资事件表"><table class="finance-grid">'
            '<thead><tr>'+''.join('<th scope="col">'+name+'</th>' for name in columns)+'</tr></thead><tbody'+
            (' id="'+body_id+'"' if body_id else '')+'>'+rows+'</tbody></table></div>')

def list_pages(base,title,section,items,make_row,first=''):
    size=60
    def url(i):return base if i==0 else base[:-5]+'-'+str(i+1)+'.html'
    pages=max(1,(len(items)+size-1)//size)
    for i in range(pages):
        nav='<nav>'+ (link(url(i-1),'上一页') if i else '')+f'　{i+1} / {pages}　'+(link(url(i+1),'下一页') if i+1<pages else '')+'</nav>'
        rows=''.join(make_row(r) for r in items[i*size:(i+1)*size])
        body=(first if i==0 else '')+nav+(financing_table(rows) if section=='融资事件' else rows)+nav
        page(url(i),title,section,body)

def search_page():
    shell=Path('search.html').read_text()
    form=shell.split('<form id="archive-form">',1)[1].split('</form>',1)[0]
    form=re.sub(r'(<select name="(sector|year)"><option value="">[^<]+</option>).*?</select>',r'\1</select>',form)
    form += ('<label>细分方向<select name="sub"><option value="">全部方向</option></select></label>'
             '<label>轮次匹配<select name="mode"><option value="">关键词</option><option value="exact">精确轮次</option>'
             '<option value="family">含相邻轮次</option></select></label>'
             '<label>查看<select name="view"><option value="">融资事件</option><option value="companies">公司名单</option>'
             '<option value="institutions">机构名单</option></select></label>')
    page('search.html','融资检索','融资事件','<form id="archive-form">'+form+'</form><p id="match-count" role="status"></p>'+financing_table('', 'matches')+SECTOR_SCRIPT+'<nav><button id="prev">上一页</button><button id="next">下一页</button></nav><script defer src="master-search.js?v=fa-projects1"></script>')

def research_pages(deals):
    publish_fa_assets(OUT)
    page('projects.html', '我的项目', '我的项目', FA_SCRIPTS + Path('projects-body.html').read_text())
    entry = Path('research-entry.html').read_text()
    for asset in ('workspace.css', 'workspace.js'):
        shutil.copyfile(asset, OUT/asset)
    home = OUT/'index.html'
    html = home.read_text()
    if '<main class="home-research">' in html:
        html = html.replace('<main class="home-research"><link rel="stylesheet" href="workspace.css">'+entry, '<main>', 1)
        html = html.replace('<h2>融资时间线</h2><p class="search-entry">','<p class="search-entry">',1)
        html = re.sub(r'<details><summary>按赛道浏览</summary>(<section class="arc">.*?</section>)</details>',r'\1',html,count=1,flags=re.S)
        home.write_text(re.sub(r'<small class="row-actions">.*?</small>', '', html))
    entry_script = ('<script>const workspaceParams=new URLSearchParams(location.search);'
                    'if(!workspaceParams.size)location.replace("company-research.html");'
                    'if(/^[a-f0-9]{24}$/.test(workspaceParams.get("client")||""))'
                    'document.currentScript.parentElement.classList.add("workspace-project")</script>')
    workspace_main = '<main class="workspace">'+entry_script+'<link rel="stylesheet" href="workspace.css?v=fa-projects1">'
    shell = (OUT/'search.html').read_text().replace('融资交叉检索 · 观势','研究工作区 · 观势').replace('<main>',workspace_main)
    shell = shell.replace('<h1>融资交叉检索</h1>', '<p class="work-kicker">研究工作区 · 服务项目</p><h1 id="work-title">研究工作区</h1>').replace(BAR, '').replace('<script src="within-page.js"></script>', '')
    reset = '<button type="reset">清除条件</button>'
    shell = shell.replace(reset, '', 1).replace('</form><p id="match-count"',
        '<div class="work-filter-actions">'+reset+'</div></form><p id="match-count"', 1)
    shell = shell.replace('<form id="archive-form">', entry + '<section id="fa-match-project" hidden></section>'
                          '<p id="work-context"></p><form id="archive-form">')
    shortlist = ('<details id="shortlist"><summary id="shortlist-summary">查看清单 '
                 '<span id="shortlist-count" role="status">已选 0 项</span></summary>'
                 '<p id="shortlist-empty">暂无已选对象</p><ul id="shortlist-items" hidden></ul></details>')
    shell = shell.replace('<p id="match-count" role="status"></p>',
        '<div class="work-results-bar"><p id="match-count" role="status">正在读取检索索引…</p>'+shortlist+'</div>')
    shell = shell.replace('<div class="finance-scroll" tabindex="0" role="region" aria-label="融资事件表">',
        '<div class="finance-scroll" tabindex="0" role="region" aria-label="检索结果" hidden>')
    shell = shell.replace('<script defer src="master-search.js?v=fa-projects1">',
        FA_SCRIPTS + '<script src="workspace.js?v=identity1"></script>'
        '<script src="fa-match.js?v=identity1"></script><script defer src="master-search.js?v=fa-projects1">')
    (OUT/'workspace.html').write_text(shell)
    from company_research import publish
    publish(OUT,deals)

def link_namesakes(parts):
    groups = defaultdict(list)
    for shard in parts.values():
        for key, row in shard.items():
            if row.get('name') and not row.get('redirect'):
                groups[row['name']].append((key, row))
    for entries in groups.values():
        if len(entries) < 2:
            continue
        options = []
        for key, row in entries:
            latest = next(iter(row.get('events', [])), ['', '', ''])
            options.append([key, row.get('registeredName', ''), latest[1], latest[2],
                            row.get('location', ''), row.get('sub', '')])
        options.sort(key=lambda item:item[2] or '', reverse=True)
        for key, row in entries:
            row['namesakes'] = [item for item in options if item[0] != key]


from financing_history import reconcile_history


def build(rows, fund_facts=(), *, identity_rules=None, institution_facts=()):
    from investor_today import roles_for
    from copy import deepcopy
    from record_identity import snapshot_revision
    rules = reviewed_rules() if identity_rules is None else identity_rules
    revision = snapshot_revision(rules)
    institution_facts = tuple(institution_facts)
    observations = [json.loads(row[-1]) for row in institution_facts]
    issuer_basis = {}
    sourced_company_keys = {}
    for evidence in observations:
        if 'companyKey' in evidence:
            name = normalized_name(evidence['companyName'])
            key = evidence['companyKey']
            if sourced_company_keys.setdefault(name, key) != key:
                raise ValueError(f'Conflicting sourced company keys: {name}')
    live=json.loads(Path('ledger.json').read_text())['events']
    rows, history_redirects = reconcile_history(rows, live) if identity_rules is None else (rows, {})
    active_rows, company_merges, event_merges = normalize_rows(rows, rules, sourced_company_keys=sourced_company_keys)
    company_merges.update(history_redirects)
    funds, reviewed_allocations = snapshot(fund_facts)
    OUT.mkdir(exist_ok=True)
    data=OUT/'records';data.mkdir(exist_ok=True)
    partner_redirects = {}
    for fund in funds:
        for i, raw in enumerate(fund['partners']):
            partner = clean_partner_identity(raw)
            if partner is not raw:
                partner_redirects[raw['existingInstitution']] = partner['existingInstitution']
                fund['partners'][i] = partner
    write_fund_index(OUT, funds)
    for asset in ('within-page.js','shelf.js','master-detail.js','master-search.js','load-shelf.js','company-browser.js','company-history.js'):
        shutil.copyfile(asset,OUT/asset)
    locations=json.loads(Path('country-locations.json').read_text())
    fund_managers=json.loads(Path('institution-fund-managers.json').read_text())
    reviewed_names_path = Path('company-display-names.json')
    reviewed_names = json.loads(reviewed_names_path.read_text()) if reviewed_names_path.is_file() else {}
    company_registrations = reviewed_company_registrations()
    # Archive names are derived labels. Never append them to the cached source rules.
    reviewed_names.update({stable_id('company', rule['id']): deepcopy(rule) for rule in rules['companies']})
    if identity_rules is None:
        archive_groups = json.loads(Path('company-archive-groups.json').read_text())
        active_rows, archive_redirects = reconcile_archives(active_rows, archive_groups, reviewed_names)
        company_merges.update(archive_redirects)
        for group in archive_groups:
            if group.get('reviewedPairs') and group['canonical'] in reviewed_names:
                label = reviewed_names[group['canonical']]
                label['aliases'] = list(dict.fromkeys([*label.get('aliases', []),
                                                        *group.get('archiveNames', {}).values()]))
        for old, target in archive_redirects.items():
            if old in reviewed_names and target in reviewed_names:
                label = reviewed_names[target]
                previous = reviewed_names[old].get('registeredName')
                if previous and previous != label.get('registeredName'):
                    label['aliases'] = list(dict.fromkeys([*label.get('aliases', []), previous]))
                for field in ('sources', 'aliases', 'formerNames'):
                    label[field] = list(dict.fromkeys(label.get(field, []) + reviewed_names[old].get(field, [])))
        import os
        review_path = os.environ.get('DISCLOSURE_REVIEW_PATH')
        review = [] if review_path else None
        event_merges.update(reconcile_disclosures(active_rows, archive_groups, review=review))
        from record_identity import shared_reports, review_allocations
        event_merges.update(shared_reports(active_rows, rules.get('sharedDisclosures', [])))
        review_allocations(active_rows, rules.get('allocationReviews', []))
        event_merges.update(project_reviews(active_rows, rules.get('scopeReviews', [])))
        from issuer_review import project, reviews, sector_basis
        issuer_basis = {g["canonical"]:g["pathBasis"] for g in reviews() if "pathBasis" in g}
        issuer_links, deal_links = project(active_rows, reviewed_names, reviews())
        company_merges.update(issuer_links)
        event_merges.update(deal_links)
        if review:
            Path(review_path).write_text(json.dumps(review, ensure_ascii=False, indent=2))
            print(f'::warning::{len(review)} disclosure groups retained separately for review')
    merged_company_ids = set(company_merges.values())
    redirect_path = Path('historical-financing/reviewed-redirects.json')
    redirects = json.loads(redirect_path.read_text()) if redirect_path.is_file() else {}
    active_deals = {token('event'+key) for key,row in active_rows.items() if row['round'] != '已合并披露'}
    deal_redirects = flatten(redirects.get('deal', {}) | event_merges, active_deals)
    company_redirects = redirects.get('company', {}) | company_merges
    old_by_source=defaultdict(list)
    for event in live:
        for url in event['sources']:
            old_by_source[url].append(event)
    history=json.loads(Path('history-public.json').read_text())
    old_history=defaultdict(list)
    for h in history:old_history[h['source']].append(h)
    profiles = {p["name"]: p for p in json.loads(Path("research-library.json").read_text())["profiles"]}
    companies={}; institutions={}; deals=[]; legacy={}; refs=defaultdict(list)
    institution_redirects = partner_redirects.copy()
    institution_aliases = defaultdict(set)
    legacy_sectors = defaultdict(set)
    legacy_parties = set()
    legacy_institution_sectors = defaultdict(set)
    direction_names = {}
    protected_names = {name for f in funds for name in (f['fundName'], f['managerName'])}
    protected_names.update(partner['name'] for f in funds for partner in f['partners']
                           if partner.get('existingInstitution') == token('institution' + partner['name']))
    protected_names.update(fund_managers)
    protected_names.update(v['brand'] for v in fund_managers.values())
    protected_names.update(n for v in fund_managers.values() for n in v.get('coManagers', ()))
    groups=defaultdict(list); buckets=defaultdict(dict); names=defaultdict(set)
    manager_sales = []
    def entity(groups,kind,key,name):
        k=token(kind+key)
        return groups.setdefault(k,dict(key=k,name=name,href=kind+'.html?id='+k,events=[]))
    for old in event_merges:
        buckets['deal-'+old[:2]][old] = {'redirect': deal_redirects[old], 'observation': True}
    for row in sorted(active_rows.values(),key=lambda r:(r['date_key'],r['event_id']),reverse=True):
        key=token('event'+row['event_id'])
        if row['round'] == '已合并披露':
            buckets['deal-'+key[:2]][key] = {'redirect': deal_redirects[key]}
            continue
        if key in deal_redirects:
            raise ValueError(f'Reviewed deal redirect before merge correction: {key}')
        def public_urls(original):
            return [u for u in source_urls(original) if isinstance(u,str) and urlsplit(u).scheme in ('http','https')]

        urls=public_urls(row)
        decision=row.get('identityDecision', {})
        originals=row.get('observations', [row])
        if decision:
            row = {**row, **decision.get('fields', {})}
        c=entity(companies,'company',row['company_id'] or row['event_id'],row['company_name'])
        area,city=locations.get(row['company_id'] or row['event_id'],('',''))
        country=row.get('country') or area
        display=country
        if country=='中国' and area=='中国' and city:
            display=city
        elif country in ('中国香港','中国澳门','中国台湾'):
            display=country[2:]
        category = classify_sector(row['primary_sector'], row['secondary_sector'])
        raw_primary = row['primary_sector'] or '待归类'
        legacy_sectors[raw_primary].add(category.name)
        if category.direction_id:
            direction_names[category.direction_id] = category.direction
        d=dict(key=key,href='deal.html?id='+key,company=row['company_name'],companyHref=c['href'],day=row['date'],
               sector=category.name, sub=category.direction, sectorId=category.id, subId=category.direction_id,
               sectorBranches=category.branches,
               sectorEvidence={'primary': row['primary_sector'], 'secondary': row['secondary_sector'],
                               'label': row.get('sector'), 'source': row.get('sector_source')},
               stage=row['round'],amount=row['amount'],
               country=country,location=display,valuation=row['valuation'],dateKind=row['date_kind'],sources=urls,investors=[],parties=[],aliases=[],reports=[])
        if decision or c['key'] in merged_company_ids:
            d['identityAdjusted'] = True
        if decision:
            supporting = set(decision.get('supportingSources', ()))
            def observation(original):
                event = stable_id('event', original['event_id'])
                if owner := decision.get('archiveOwners', {}).get(event):
                    # Only public fields belong in a cross-archive disclosure.
                    fields = ('company_name', 'date', 'date_kind', 'round', 'amount', 'sources_json')
                    return dict(id=event, companyId=owner, raw={f:original[f] for f in fields})
                return dict(id=event, raw=original)
            d.update(sources=[url for url in urls if url not in supporting],
                     identityDecision={field: decision[field] for field in ('reason', 'sources', 'sourceGroup', 'scopeReviewed') if field in decision},
                     observations=[observation(original) for original in originals])
        names[d['company']].add(c['href'])
        deal_institutions = {}
        disclosed_allocations = defaultdict(list)
        reviewed_ids = defaultdict(set)
        disclosures = ((item, original) for original in originals
                       for item in json.loads(original['investors_json'] or '[]'))
        supplements = ((item, row) for item in decision.get('additionalParticipants', ()))
        for item, original in chain(disclosures, supplements):
            identity = public_participant(item, protected_names)
            aliases = decision.get('participantAliases', row.get('archiveParticipantAliases', {}))
            n, raw = aliases.get(identity.name, identity.name), identity.raw_name
            local = decision.get('localAliases', {}).get(raw)
            if local:
                n = local
            correction = decision.get('investorCorrection')
            if correction:
                if raw != correction['reported'] or n != raw:
                    raise ValueError('Unexpected investor identity: ' + key)
                n = correction['verified']
            if raw and (n != raw or identity.status == '非投资参与方'):
                d['identityAdjusted'] = True
            verified_role = decision.get('participationRoles', {}).get(n)
            if verified_role:
                identity = replace(identity, roles=(verified_role,))
                item = {**(item if isinstance(item, dict) else {}), 'source': decision['primarySources'][0]}
            attributed = decision.get('participants', {}).get(raw)
            context = decision.get('contextOnly', {}).get(raw)
            if context:
                attributed = dict(name='',role=context,source=decision['sources'][0])
                entity(institutions, 'institution', raw, raw)
            observation_sources = public_urls(original)
            source = item.get('source', '') if isinstance(item, dict) else ''
            side = item.get('side') if isinstance(item, dict) else None
            manager_exit = (isinstance(item, dict) and not side and item.get('role') == '出让方'
                            and row['round'] == '股权转让'
                            and row['event_id'].startswith('public:historical-disclosure:')
                            and source in observation_sources
                            and re.fullmatch(r'https://www\.qcc\.com/privatefund_manager/[0-9a-f]{32}\.html#exitprojects', source))
            if side == 'seller' or manager_exit:
                reviewed_transfer = (row['event_id'].startswith('public:historical-disclosure:')
                                     or source in decision.get('primarySources', ()))
                if not (row['round'] == '股权转让' and reviewed_transfer
                        and n and identity.roles and source in urls and https(source)):
                    raise ValueError(f'Reviewed seller lacks verified transfer context: {key}')
                seller = {'name': n, 'roles': identity.roles, 'source': source,
                          'href': 'institution.html?id='+token('institution'+n), 'amount': item.get('amount')}
                d.setdefault('sellers', []).append(seller)
                if side == 'seller':
                    institution = entity(institutions, 'institution', n, n)
                    institution.setdefault('sales', []).append((d, seller))
                    continue
                manager_sales.append((d, seller))
            detail = item.get('contribution') if isinstance(item, dict) else None
            if raw:
                legacy_parties.add(raw)
                legacy_institution_sectors[raw_primary].add(raw)
                if old_relationship := fund_managers.get(raw):
                    managers = (old_relationship['brand'], *old_relationship.get('coManagers', ()))
                    legacy_parties.update(managers)
                    legacy_institution_sectors[raw_primary].update(managers)
            if raw and (decision or n != raw or identity.roles or detail or
                        (isinstance(item, dict) and (item.get('amount') or item.get('source')))):
                observation = {'rawName': raw, 'name': n, 'roles': identity.roles, 'status': identity.status}
                if correction:
                    observation.update(status='原档误列', source=correction['sources'][0])
                if isinstance(item, dict):
                    for field in ('amount', 'contribution', 'source'):
                        if item.get(field) is not None:
                            observation[field] = item[field]
                if attributed:
                    observation.update(name=attributed['name'], status=attributed['role'], source=attributed['source'])
                    if attributed.get('archiveProfile'):
                        adviser = entity(institutions, 'institution', raw, raw)
                        observation['institutionHref'] = adviser['href']
                        adviser.setdefault('advisoryEvents', {})[key] = {
                            'href': d['href'], 'company': d['company'], 'companyHref': d['companyHref'], 'day': d['day'],
                            'role': attributed['role'], 'source': attributed['source'],
                        }
                if observation_sources:
                    observation['sources'] = observation_sources
                if (decision.get('allocation') or decision.get('scopeReviewed')) and original is row:
                    observation['status'] = '公告补充'
                elif decision:
                    observation['observationId'] = stable_id('event', original['event_id'])
                if observation not in d.setdefault('participation', []):
                    d['participation'].append(observation)
            if attributed or identity.status == '非投资参与方':
                continue
            if not n:
                if raw:
                    archive = entity(institutions, 'institution', raw, raw)
                    archive['evidenceOnly'] = identity.status
                    if not archive['events'] or archive['events'][-1] is not d:
                        archive['events'].append(d)
                continue
            inst = entity(institutions, 'institution', n, n)
            if raw != n and not correction and not local:
                old_key = token('institution' + raw)
                institution_redirects[old_key] = inst['key']
                institution_aliases[n].add(raw)
                reviewed_ids[inst['key']].add(old_key)
                legacy[filename('institution', raw)] = inst['href']
            if inst['key'] not in deal_institutions:
                deal_institutions[inst['key']] = inst
                d['investors'].append(n)
                d['parties'].append([n, inst['href']])
            if value := contribution(decision.get('allocation', {}).get(n, detail), urls):
                disclosed_allocations[inst['key']].append(value)
            if fund_manager := fund_managers.get(n):
                for manager in (fund_manager['brand'], *fund_manager.get('coManagers', ())):
                    brand = entity(institutions, 'institution', manager, manager)
                    relationships = brand.setdefault('relatedInstitutions', {})
                    relationships[inst['key']] = (n, inst['href'], fund_manager['source'], '关联投资主体')
                    inst.setdefault('relatedInstitutions', {})[brand['key']] = (
                        manager, brand['href'], fund_manager['source'], '管理或品牌关系')
        for inst_id, institution in deal_institutions.items():
            institution['events'].append(d)
            values = disclosed_allocations[inst_id]
            if not values:
                reviewed = reviewed_allocations.get(key, {})
                for related_id in sorted(reviewed_ids[inst_id] | {inst_id}):
                    if value := contribution(reviewed.get(related_id), urls):
                        values.append(value)
            if len({(v.get('amountFen'), v.get('amountUsdCents'), v['basis']) for v in values}) > 1:
                d.setdefault('allocationConflicts', []).append(inst_id)
            elif values:
                amount = min(values, key=lambda value: value.get('amountIsApproximate', False))
                d.setdefault('partyAllocations', []).append({'institutionId': inst_id, **amount})
        observed_ids = {original['event_id'] for original in originals}
        for u in urls:
            for e in old_by_source[u]:
                if 'cv:flash:'+str(e['id']) not in observed_ids and (d['company'] != e['company']
                        or row['round'] != e['round'] or row['date_key'] != e['day']):
                    continue
                legacy[event_url(e)] = d['href']
                legacy[filename('company',e['company'])] = c['href']
                if e['company'] != d['company'] and e['company'] not in d['aliases']:
                    d['aliases'].append(e['company'])
            for h in old_history[u]:
                if h['company'] not in (d['company'],*d['aliases']) and h['company'] not in d['company']:continue
                legacy['historical-'+h['key']+'.html']=d['href']
                for rid in h.get('reports',[]):
                    if rid not in d['reports']:d['reports'].append(rid)
                if h.get('reports'):refs[h['company']].append(h)
        if row['event_id'].startswith('public:historical-disclosure:'):
            # Reviewed imports store verified company names as semicolon-separated aliases.
            aliases = (row.get('raw_company_key') or '').replace('；', ';').split(';')
            for alias in map(str.strip, aliases):
                if alias and alias != d['company'] and alias not in d['aliases']:
                    d['aliases'].append(alias)
        shared = decision.get('sharedBrand')
        # A correction of the reporting party is not a company alias.
        corrected_owner = decision.get('scopeReviewed') and len(set(decision['archiveOwners'].values())) > 1
        for original in (originals[:1] if shared or corrected_owner else originals):
            old_name = original['company_name']
            if old_name != d['company'] and old_name not in d['aliases']:
                d['aliases'].append(old_name)
        if label := reviewed_names.get(c['key']):
            display_name = label['name']
            d['aliases'] = list(dict.fromkeys(
                name for name in (d['company'], label['registeredName'], *label['aliases'], *d['aliases'])
                if name and name != display_name
            ))
            d['company'] = display_name
            c['name'] = display_name
            for known_name in (display_name, *d['aliases']):
                names[known_name].add(c['href'])
        if shared:
            # Keep each company's own names, geography and category. Only the deal,
            # its sources and its investor list are shared between the timelines.
            other = originals[1]
            other_id = other['company_id'] or other['event_id']
            other_key = token('company'+other_id)
            label = reviewed_names.get(other_key, {})
            other_name = label.get('name') or other['company_name']
            peer = entity(companies,'company',other_id,other_name)
            names[other_name].add(peer['href'])
            category = classify_sector(other['primary_sector'], other['secondary_sector'])
            aliases = list(dict.fromkeys(n for n in (other['company_name'], label.get('registeredName'),
                                                     *label.get('aliases', [])) if n and n != other_name))
            area, city = locations.get(other_id, ('',''))
            place = other.get('country') or area
            if place == area == '中国' and city:
                place = city
            if place in ('中国香港','中国澳门','中国台湾'):
                place = place[2:]
            d['sharedBrand'] = shared
            d['sharedProfiles'] = [[profile['href'], reviewed_names.get(profile['key'], {}).get('registeredName') or profile['name']]
                                   for profile in (c, peer)]
            for company in (c, peer):
                company.setdefault('sharedEvents', []).append(key)
            c['events'].append(d.copy())
            peer['events'].append(dict(d, company=other_name, companyHref=peer['href'], aliases=aliases,
                                       location=place, sector=category.name, sub=category.direction,
                                       sectorId=category.id, subId=category.direction_id,
                                       sectorBranches=category.branches))
            d['aliases'] = list(dict.fromkeys(n for n in (*d['aliases'], shared, other_name, *aliases)
                                               if n != d['company']))
        else:
            c['events'].append(d)
        if d['stage'] not in OUT_OF_FINANCING:
            groups[d['sector']].append(d)
            deals.append(d)
        buckets['deal-'+key[:2]][key]=d
    for old, current in deal_redirects.items():
        if old not in buckets.get('deal-'+old[:2], {}) or current not in buckets.get('deal-'+current[:2], {}):
            raise ValueError(f'Reviewed deal redirect references a missing record: {old}')
    entity_names = defaultdict(set)
    for group_name, links in names.items():
        entity_names[normalized_name(group_name)].update(links)
    for key, label in reviewed_names.items():
        if key in companies:
            for label_name in filter(None,(label['name'], label['registeredName'], *label['aliases'])):
                entity_names[normalized_name(label_name)].add(companies[key]['href'])
    for evidence in observations:
        name = evidence['institution']
        entity(institutions, 'institution', name, name)
        if 'companyKey' in evidence:
            company_id = evidence['companyId']
            company_name = evidence['companyName']
            if company_id not in companies and company_id not in company_redirects:
                if entity_names[normalized_name(company_name)]:
                    raise ValueError(f'Reviewed investment company already has another profile: {company_name}')
                record = entity(companies, 'company', evidence['companyKey'], company_name)
                entity_names[normalized_name(company_name)].add(record['href'])
                names[company_name].add(record['href'])
            if company_id in companies:
                label = reviewed_names.setdefault(company_id, {'name': company_name, 'registeredName': company_name,
                                                                'aliases': [], 'sources': []})
                reviewed_names[company_id] = label | {'sources': list(dict.fromkeys([*label['sources'], evidence['source']]))}
    for company_id, registration in company_registrations.items():
        if registration.get('archiveOnly') is not True:
            continue
        company_name = registration['registeredName']
        name_key = normalized_name(company_name)
        registration_key = 'co:cn_uscc:' + registration['creditCode']
        legacy_key = 'co:full_legal_name:' + sha256(name_key.encode()).hexdigest()[:32]
        company_key = next((key for key in (registration_key, legacy_key)
                            if stable_id('company', key) == company_id), None)
        if not company_key or not name_key:
            raise ValueError(f'Invalid standalone company registration: {company_id}')
        if company_id in companies:
            continue
        if company_id in company_redirects or entity_names[name_key]:
            raise ValueError(f'Reviewed standalone registration conflicts with a company profile: {company_id}')
        archive = entity(companies, 'company', company_key, company_name)
        entity_names[name_key].add(archive['href'])
        names[company_name].add(archive['href'])
    for relationship in rules.get('relationships', ()):
        participant_id = token('institution' + relationship['participant'])
        if participant_id not in institutions:
            continue
        participant_record = institutions[participant_id]
        affiliate = entity(institutions, 'institution', relationship['affiliate'], relationship['affiliate'])
        source = relationship['source']
        participant_record.setdefault('relatedInstitutions', {})[affiliate['key']] = (
            affiliate['name'], affiliate['href'], source, relationship['role'])
        affiliate.setdefault('relatedInstitutions', {})[participant_id] = (
            participant_record['name'], participant_record['href'], source,
            relationship.get('reverseRole', '旗下披露参与方'))
    from research_projection import load_projection
    research_coverage, research_mapping = load_projection(companies, reviewed_names, filename, stable_id)
    company_redirects = flatten(research_mapping.pop('redirects') | company_redirects, companies.keys())
    dump(data/'research-company-mapping.json', research_mapping)
    if missing := company_registrations.keys() - companies.keys():
        raise ValueError(f'Reviewed registrations refer to missing company profiles: {sorted(missing)}')
    evidence_companies = {key: row | {'name': reviewed_names.get(key, {}).get('name', row['name'])}
                          for key, row in companies.items() if institution_facts}
    registrations, holdings, shareholders = project_institution_evidence(
        institution_facts, evidence_companies, institutions, company_redirects)
    for key,records in buckets.items():dump(data/(key+'.json'),records)
    def event_row(d):
        cells=[d['location'],d['day'],d['stage'],d['amount'],'、'.join(d['investors']),d['valuation'],' / '.join(filter(None,[d['sector'],d['sub']]))]
        return ('<tr><th scope="row">'+link(d['companyHref'],d['company'])+'</th>'+
                ''.join('<td>'+(link(d['href'],v or '事件详情') if i==2 else esc(v or '未记录'))+'</td>'
                        for i,v in enumerate(cells))+'</tr>')
    counts=Counter({s:len(items) for s,items in groups.items()})
    for section,stat,slug in [('融资事件',counts,'financing'),('公司档案',Counter({k:len({d['companyHref'] for d in v}) for k,v in groups.items()}),'company'),
                              ('机构档案',Counter({k:len({i for d in v for i in d['investors']}) for k,v in groups.items()}),'institution')]:
        DECKS[section]='records/shelf-'+slug+'.html'
        (OUT/DECKS[section]).write_text(deck(section,stat))
    list_pages('index.html','融资时间线','融资事件',deals,event_row,
        '<p class="search-entry">'+link('search.html',f'检索全部 {len(deals):,} 笔融资 →')+'</p>'+deck('融资事件',counts))
    for sector,items in groups.items():list_pages(filename('sector',sector),sector,'融资事件',items,event_row)
    lp_disclosures = defaultdict(list)
    lp_fund_relations = defaultdict(list)
    pending_partner_fund_relations = defaultdict(list)
    gp_fund_relations = defaultdict(list)
    adviser_fund_relations = defaultdict(list)
    for fund in funds:
        entity(institutions, 'institution', fund['fundName'], fund['fundName'])
        if fund['managerId']:
            if fund['managerId'] != token('institution'+fund['managerName']) or not fund['managerName']:
                raise ValueError(f'Fund manager refers to an unknown profile: {fund["fundId"]}')
            entity(institutions, 'institution', fund['managerName'], fund['managerName'])
        source = fund['source']
        for adviser in fund.get('advisers', ()):
            name = adviser['name']
            entity(institutions, 'institution', name, name)
            adviser_fund_relations[adviser['id']].append(adviser | {
                'fundId': fund['fundId'], 'fundName': fund['fundName'],
            })
        for relation in source.get('entityRelationships', ()):
            name, related_name = relation['name'], relation['relatedName']
            first = entity(institutions, 'institution', name, name)
            second = entity(institutions, 'institution', related_name, related_name)
            first_key = (second['key'], relation['source'], relation['role'])
            first.setdefault('relatedInstitutions', {})[first_key] = (
                second['name'], second['href'], relation['source'], relation['role'])
            second_key = (first['key'], relation['source'], relation['reverseRole'])
            second.setdefault('relatedInstitutions', {})[second_key] = (
                first['name'], first['href'], relation['source'], relation['reverseRole'])
        for partner in source.get('generalPartners') or source.get('gpList', ()):
            name = partner.get('name', '')
            partner_id = partner.get('existingInstitution')
            citation = partner.get('source')
            if not (isinstance(name, str) and name and partner_id == token('institution' + name)
                    and isinstance(citation, str) and https(citation)):
                continue
            entity(institutions, 'institution', name, name)
            relation = {field: partner.get(field) for field in
                        ('name', 'existingInstitution', 'role', 'source', 'disclosedContributionCny', 'disclosedPercent')}
            if 'disclosedPaidCny' in partner:
                relation.update({field:partner[field] for field in ('disclosedPaidCny','paidKnownBy','paidEvidence')})
            if partner.get('establishedOn'):
                relation['establishedOn'] = partner['establishedOn']
            if https(partner.get('contributionSource', '')):
                relation['contributionSource'] = partner['contributionSource']
            if registered_interest := partner.get('registeredInterest'):
                relation['registeredInterest'] = registered_interest
            fund.setdefault('gpPartners', []).append(relation)
            gp_fund_relations[partner_id].append(relation | {
                'fundId': fund['fundId'], 'fundName': fund['fundName'],
                'date': partner.get('registeredInterest', {}).get('observedOn', source['date']),
                'capitalBasis': fund['capitalBasis'],
            } | ({'jurisdiction':source['jurisdiction']} if source.get('jurisdiction') else {}))
        for partner in fund['partners']:
            name = partner['name']
            if partner.get('existingInstitution') == token('institution' + name):
                entity(institutions, 'institution', name, name)
                if partner.get('aliases'):
                    institution_aliases[name].update(partner['aliases'])
    coverage = register_coverage(funds, institutions)
    for fund in funds:
        fund_id, manager_id = fund['fundId'], fund['managerId']
        if any(key in institutions and institutions[key]['name'] != label for key, label in (
            (fund_id, fund['fundName']), (manager_id, fund['managerName']),
        )):
            raise ValueError(f'Fund LP disclosure refers to an unknown profile: {fund_id}')
        if urlsplit(fund['source']['url']).scheme != 'https':
            raise ValueError(f'Fund LP disclosure requires an HTTPS source: {fund_id}')
        for partner in fund['partners']:
            partner_id = partner.get('existingInstitution')
            if partner_id not in institutions:
                partner['existingInstitution'] = None
            else:
                value = {'fundId': fund_id, 'fundName': fund['fundName'], 'disclosedPercent': partner['disclosedPercent'],
                         'source': fund['source']}
                if 'disclosedCommitmentUsd' in partner:
                    value.update(disclosedCommitmentUsd=partner['disclosedCommitmentUsd'], signedOn=partner['signedOn'],
                                 commitmentSource=partner['source'])
                if 'disclosedPaidCny' in partner:
                    value.update(disclosedCommitmentCny=partner['disclosedContributionCny'],
                                 disclosedPaidCny=partner['disclosedPaidCny'], paidKnownBy=partner['paidKnownBy'],
                                 commitmentSource=partner.get('source', fund['source']['url']), paidEvidence=partner['paidEvidence'])
                for evidence_key in ('registeredInterest', 'partnerIdentity'):
                    if evidence := partner.get(evidence_key):
                        value[evidence_key] = evidence
                if partner.get('role') == '合伙人类别待核':
                    pending_partner_fund_relations[partner_id].append(value | {
                        'disclosedCommitmentCny': partner['disclosedContributionCny'],
                        'commitmentSource': partner.get('source', fund['source']['url']),
                    })
                else:
                    lp_fund_relations[partner_id].append(value)
        for key in {fund_id, manager_id} & institutions.keys():
            lp_disclosures[key].append(fund)
    for deal, seller in manager_sales:
        name = seller['name']
        institution = entity(institutions, 'institution', name, name)
        institution.setdefault('sales', []).append((deal, seller))
    active_institution_evidence = (
        registrations, holdings, coverage, lp_disclosures, lp_fund_relations, pending_partner_fund_relations,
        gp_fund_relations, adviser_fund_relations,
    )
    for key, institution in institutions.items():
        if (institution.get('advisoryEvents') and not institution['events']
                and not any(key in evidence for evidence in active_institution_evidence)):
            roles = (event['role'] for event in institution['advisoryEvents'].values())
            institution['evidenceOnly'] = '财务顾问' if all('顾问' in role for role in roles) else '历史披露'

    # A verified legal/fund name that is still active takes precedence over role decoration.
    inferred_redirects = {old: current for old, current in institution_redirects.items()
                          if old not in institutions}
    institution_redirects = flatten(inferred_redirects | redirects.get('institution', {}), institutions.keys())
    if snapshot_revision(rules) != revision:
        raise ValueError('Reviewed identity rules changed during projection')
    dump(data/'identity.json', {**revision, 'company': company_redirects,
        'institution': institution_redirects, 'deal': deal_redirects,
        'names': {
            'company': {key: companies[key]['name'] for key in sorted(set(company_redirects.values()))},
            'institution': {key: institutions[key]['name'] for key in sorted(set(institution_redirects.values()))},
        }})

    def add_investment_evidence(record, observations):
        holdings = [row for row in observations if row.get('kind') != 'portfolio']
        cases = [row for row in observations if row.get('kind') == 'portfolio']
        if holdings:
            record['shareholdingDisclosures'] = holdings
        if cases:
            record['portfolioDisclosures'] = cases

    peer_shards = defaultdict(dict)
    for kind,entities,index,section in [('company',companies,'companies.html','公司档案'),('institution',institutions,'institutions.html','机构档案')]:
        by_sector=defaultdict(list);parts=defaultdict(dict)
        for k,entity_row in entities.items():
            items=entity_row['events']
            visible = [d for d in items if d['stage'] not in OUT_OF_FINANCING and not entity_row.get('evidenceOnly')]
            for sector in dict.fromkeys(d['sector'] for d in visible):by_sector[sector].append(entity_row)
            parts[k[:2]][k]={'name':entity_row['name'],'events':[
                [d['href'],d['company'],d['day'],d['stage'],d['amount'],d['sector'],d['sub'],d['companyHref'],d['sectorBranches']]
                for d in items]}

            if kind=='company':
                if entity_row.get('sharedEvents'):
                    parts[k[:2]][k]['sharedEvents'] = entity_row['sharedEvents']
                add_investment_evidence(parts[k[:2]][k], shareholders.get(k, ()))
                research = research_coverage.get(k)
                if research:
                    entity_row['researchCoverage'] = research['coverage']
                roles_by_event = {d['href']: roles for d in items if (roles := roles_for(d))}
                if roles_by_event:
                    parts[k[:2]][k]['eventRoles'] = roles_by_event
                profile = profiles.get(entity_row['name']) if len(names[entity_row['name']]) == 1 else None
                latest = (visible or items or [None])[0]
                preferred = next((d for d in visible if d['sectorId'] != 'unknown'), latest)
                if k in issuer_basis:
                    preferred = sector_basis(preferred, visible, issuer_basis[k])
                from industry_disclosures import reviewed_company_basis, biotechnology_profile_basis
                preferred = reviewed_company_basis(k, entity_row['name'], reviewed_names.get(k, {}), preferred, visible)
                preferred = biotechnology_profile_basis(k, entity_row['name'], preferred, visible)
                if k == 'ae68a5530d90b229bfaad7f3' and Path('company-classifications.json').exists():
                    from industry_disclosures import agricultural_profile_basis
                    approved = json.loads(Path('company-classifications.json').read_bytes()).get('profileDecisions', {})
                    preferred = agricultural_profile_basis(k, entity_row['name'], preferred, visible, approved.get(k, {}))
                parts[k[:2]][k].update(profile=profile, research=research, researchOnly=entity_row.get('researchOnly',False),
                    primary=preferred['sector'] if preferred else '', sub=preferred['sub'] if preferred else '',
                    primaryId=preferred['sectorId'] if preferred else 'unknown', subId=preferred['subId'] if preferred else '',
                    location=latest['location'] if latest else '',
                    hasFineDirection=has_fine_direction(preferred['sector'], preferred['sub']) if preferred else False,
                    sector=(preferred['sub'] or preferred['sector']) if preferred else '',
                    events=[[d['href'],d['day'],d['stage'],d['amount'],d['parties'],d['sources'],d['sector'],d['sub']] for d in items])
            else:
                if any(len(d['parties']) > 1 for d in visible):
                    parts[k[:2]][k]['hasCoInvestors'] = True
                    for d in visible:
                        if len(d['parties']) > 1:
                            peer_shards[k[:2]][d['href']] = d['parties']
                if k in registrations:
                    parts[k[:2]][k]['registrationDisclosures'] = registrations[k]
                add_investment_evidence(parts[k[:2]][k], holdings.get(k, ()))
                if sales := entity_row.get('sales'):
                    parts[k[:2]][k]['saleEvents'] = [
                        {field: deal[field] for field in ('href', 'day', 'company', 'companyHref')}
                        | {field: seller[field] for field in ('amount', 'roles', 'source')}
                        for deal, seller in sales]
                if entity_row.get('evidenceOnly'):
                    parts[k[:2]][k]['evidenceOnly'] = entity_row['evidenceOnly']
                if advisory := entity_row.get('advisoryEvents'):
                    parts[k[:2]][k]['advisoryEvents'] = sorted(advisory.values(), key=lambda item: (item['day'], item['href']), reverse=True)
                if relations := entity_row.get('relatedInstitutions'):
                    parts[k[:2]][k]['relatedInstitutions'] = sorted(set(relations.values()))
                if aliases := institution_aliases.get(entity_row['name']):
                    parts[k[:2]][k]['aliases'] = sorted(aliases)
                if k in lp_disclosures:
                    parts[k[:2]][k]['fundDisclosures'] = lp_disclosures[k]
                if k in coverage:
                    parts[k[:2]][k]['fundCoverage'] = {field: value for field,value in coverage[k].items()
                                                        if field != 'missingEventIds'}
                if k in lp_fund_relations:
                    parts[k[:2]][k]['lpFundRelations'] = lp_fund_relations[k]
                if k in pending_partner_fund_relations:
                    parts[k[:2]][k]['fundPartnerRelations'] = pending_partner_fund_relations[k]
                if k in gp_fund_relations:
                    parts[k[:2]][k]['gpFundRelations'] = gp_fund_relations[k]
                if k in adviser_fund_relations:
                    parts[k[:2]][k]['advisedFundRelations'] = adviser_fund_relations[k]
            old=filename(kind,entity_row['name'])
            if Path(old).exists() and (kind=='institution' or len(names[entity_row['name']])==1):legacy[old]=entity_row['href']
            if kind == 'company' and (label := reviewed_names.get(k)):
                entity_row['name'] = label['name']
                parts[k[:2]][k].update(
                    name=label['name'], registeredName=label['registeredName'],
                    aliases=label['aliases'], nameSources=label['sources'],
                    formerNames=label.get('formerNames', []),
                    **{field:label[field] for field in ('nameReviewedOn','legalCandidates','archiveEvidence') if label.get(field)},
                )
            if kind == 'company' and (registration := company_registrations.get(k)):
                public_company = parts[k[:2]][k]
                legal_name = public_company.get('registeredName') or public_company['name']
                if normalized_name(legal_name) != normalized_name(registration['registeredName']):
                    raise ValueError(f'Reviewed registration company name mismatch: {k}')
                public_company['registration'] = registration
        if kind == 'company':
            link_namesakes(parts)
            for old, current in company_redirects.items():
                parts[old[:2]][old] = {'redirect': current}
            for key, label in reviewed_names.items():
                if key in companies:
                    for name in (label['name'], label['registeredName'], *label['aliases']):
                        if names[name] == {companies[key]['href']}:
                            old_path = filename('company', name)
                            if Path(old_path).exists():
                                legacy[old_path] = companies[key]['href']
        if kind=='institution':
            for prefix, peers in peer_shards.items():
                dump(data / f'co-investors-{prefix}.json', peers)
            for old, current in institution_redirects.items():
                if old not in entities:
                    parts[old[:2]][old] = {'redirect': current}
        for prefix,part in parts.items():dump(data/(kind+'-'+prefix+'.json'),part)
        if kind=='company':
            from company_directory import build_directory
            build_directory(entities,by_sector,data,OUT,page,dump,link,redirect,sector_url,OUT_OF_FINANCING)
            continue
        def entry(e):return '<div class="directory-row">'+link(e['href'],e['name'])+f'<small>{len(e["events"])} 笔投资记录</small></div>'
        directory=sorted((e for e in entities.values() if not e.get('evidenceOnly')),key=lambda e:(-len(e['events']),e['name']))
        list_pages(index,section,section,directory,entry,(link('research-companies.html','公司研究库与同行对照 →') if kind=='company' else '')+link('search.html','检索全部融资 →')+deck(section,Counter({s:len(v) for s,v in by_sector.items()})))
        for s,items in by_sector.items():list_pages(sector_url(section,s),s,section,items,entry)
        old_names = legacy_parties | {row['name'] for row in entities.values() if not row['events']}
        for page_number in range(2, (len(old_names) + 59) // 60 + 1):
            path = f'institutions-{page_number}.html'
            if not (OUT / path).exists():
                redirect(path, 'institutions.html')
        for label, members in legacy_institution_sectors.items():
            base = sector_url(section, label)
            for page_number in range(1, (len(members) + 59) // 60 + 1):
                path = base if page_number == 1 else base[:-5]+f'-{page_number}.html'
                if not (OUT / path).exists():
                    redirect(path, 'institutions.html?'+urlencode({'sector': label}))
    raw_sector_counts = Counter(d['sectorEvidence']['primary'] or '待归类' for d in deals)
    for raw, normalized in legacy_sectors.items():
        if normalized == {raw}:
            continue
        count = raw_sector_counts[raw]
        for section in ('融资事件', '公司档案', '机构档案'):
            for i in range(max(1, (count + 59) // 60)):
                base = sector_url(section, raw)
                old = base if not i else base[:-5] + f'-{i+1}.html'
                if not (OUT / old).exists():
                    route = {'融资事件': 'search.html', '公司档案': 'companies.html', '机构档案': 'institutions.html'}[section]
                    redirect(old, route+'?'+urlencode({'sector': raw}))

    detail_version = sha256(Path('master-detail.js').read_bytes()).hexdigest()[:12]
    for kind,title,section in [('company','公司档案','公司档案'),('institution','机构档案','机构档案'),('deal','融资详情','融资事件')]:
        default=legacy.pop(kind+'.html','')
        page(kind+'.html',title,section,'<section id="record" data-kind="'+kind+'" data-default="'+esc(default)+'"></section><script defer src="master-detail.js?v='+detail_version+'"></script>')
    for path,url in legacy.items():redirect(path,url)
    for h in history:
        old='historical-'+h['key']+'.html'
        if old not in legacy:redirect(old,'search.html?'+urlencode({'company':h['company']}))
    research=json.loads(Path('research-index.json').read_text())
    for n in refs:
        page(filename('research-company',n),n,'公司档案',link('search.html?'+urlencode({'company':n}),'查看融资记录')+''.join(
            '<p>'+link('report-'+rid+'.html',research[rid]['title'])+'</p>' for rid in dict.fromkeys(r for h in refs[n] for r in h['reports'])))
    build_library(page,link,filename,research,refs,deals,[], out=OUT, research_mapping=research_mapping)
    by_year=defaultdict(list)
    for d in deals:by_year[d['day'][:4] or '未列明'].append([d[k] for k in ('key','company','aliases','day','sector','stage','amount','investors','valuation','sub','location')]+[d['companyHref'], d['sectorBranches']])
    for year,items in by_year.items():dump(data/('search-'+year+'.json'),items)
    subs = {}
    for sector, items in groups.items():
        sub_names = {d['sub'] for d in items if d['sub']}
        sub_names.update(BRANCHES[branch] for d in items for branch in d['sectorBranches'])
        subs[sector] = sorted(sub_names)
    aliases = {
        name: sorted(values | {alias for alias in REVIEWED_ALIASES.get(name, {}).get('aliases', ())
                              if alias not in protected_names})
        for name, values in institution_aliases.items()
    }
    for name, evidence in REVIEWED_ALIASES.items():
        if token('institution'+name) in institutions:
            aliases.setdefault(name, [n for n in evidence['aliases'] if n not in protected_names])
    manifest={'events':len(deals),'companies':len(companies),
              'institutions':sum(not row.get('evidenceOnly') for row in institutions.values()),
              'years':list(by_year),'sectors':list(groups),'subs':subs, 'institutionAliases':aliases,
              'historicalAffiliations': {rule['participant']: [rule['affiliate']] for rule in rules.get('relationships', ())},
              **write_search_indexes(data, chain.from_iterable(by_year.values())),
              'taxonomyVersion': 1}
    dump(data/'manifest.json',manifest)
    public_filter(OUT, direction_names)
    search_page()
    research_pages(deals)
    from investor_evidence import publish as publish_evidence
    from investor_publication import publish_workspace
    published_deals = (deal for bucket in buckets.values() for deal in bucket.values() if 'key' in deal)
    publish_evidence(OUT,published_deals,rows=rows,identity_version=rules['version'],deal_redirects=deal_redirects)
    publish_workspace(OUT,page)
    from innovation.subpage import build as build_discovery
    build_discovery(OUT)
    for p in Path('.').glob('research-company-*.html'):
        if not (OUT/p.name).exists():
            title=re.search(r'<h1>(.*?)</h1>',p.read_text()).group(1)
            redirect(p.name,'search.html?'+urlencode({'company':title}))
    redirect('find.html','search.html')
    assert sum(len(v) for v in groups.values())==len({d['key'] for d in deals})
    assert sum(len(bucket) for bucket in buckets.values())==len(rows)
    print(manifest['events'], 'published events;',len(companies),'company groups;',len(institutions),'institution names')

    return coverage

if __name__ == '__main__':
    from d1 import database, query
    db = database()
    facts = prepare_cloud(db, query)
    institution_facts = prepare_institution_evidence(db, query)
    coverage = build(cloud_rows(db), facts, institution_facts=institution_facts)
    statuses = coverage_facts(coverage)
    changed, obsolete = replace_derived(db, query, statuses, facts)
    print(f'Fund coverage verified for {len(coverage)} funds, {len(statuses)} coverage and deal relationships, '
          f'{changed} writes, {obsolete} obsolete derived records removed')
