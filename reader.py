"""Static public reading views for the archived research library."""
from collections import defaultdict
from hashlib import sha256
from html import escape as esc
import json
import re
import shutil
from pathlib import Path
from unicodedata import normalize
from urllib.parse import urlencode

TOPICS = {'ai4s':'科学智能','rsi':'递归自我改进','ai-applications':'AI 应用',
          'ai-infra':'AI 基础设施','embodied-intelligence':'具身智能','world-model':'世界模型'}

SUBJECTS = {
    'ai-infra': [('芯片与计算架构','GPU|芯片|机架|硅片|存算|光互连'),('推理与部署','推理|部署|计算服务|迁移'),('评测与运维','评测|运维|工具|故障')],
    'world-model': [('动作与规划','动作|规划|控制'),('仿真与验证','仿真|测试|评测|验证'),('交互与生成','交互|生成|视频')],
    'ai-applications': [('办公与企业交付','办公|工作|企业|采购'),('付费与分发','付费|支付|收费|留存|分发')],
    'embodied-intelligence': [('部署与交付','客户|部署|试运行|量产'),('感知与控制','触觉|控制|关节|动作'),('机器人本体','本体|整机|人形')],
    'ai4s': [('实验与数据','实验|数据|评测'),('临床与监管','临床|监管|药物')],
    'rsi': [('评估与泛化','评估|验证|基准|泛化'),('学习与迭代','学习|更新|改进|迭代')],
}
LABELS = {'brain':'具身决策','body':'机器人本体','cerebellum':'运动控制','control':'运动控制','dexterous-hand':'灵巧手',
          'strategic_cooperation':'产业合作','engineering_disclosure':'工程进展','benchmark_milestone':'评测进展',
          'research_infrastructure':'研究设施','commercial_case_study':'商业案例','clinical_financial_update':'临床与融资',
          'financing_and_product_announcement':'融资与产品','institutional_resource_commitment':'机构资源投入',
          'pipeline_regulatory_submission':'管线与监管申报','government_research_award':'科研资助','registry_disclosure':'登记披露'}

def subject(topic,event):
    raw=event['sub']
    if raw in LABELS: return LABELS[raw]
    if raw and not raw.isascii(): return raw
    title=event['title']
    if re.search('融资|认购|配售|种子轮|A轮|B轮|并购',title) or raw=='financing_announcement':return '融资与交易'
    for name,pattern in SUBJECTS[topic]:
        if re.search(pattern,title):return name
    return '产品与研究进展'

def event_url(rid, event):
    key = sha256(event['title'].encode()).hexdigest()[:14]
    return f'report-{rid}.html#evidence-{key}'


def judgment_link(link, archive='', source='', evidence_id=''):
    params = {}
    match = re.fullmatch(r'(company|institution)\.html\?id=([a-f0-9]{24})', archive)
    if match:
        params.update(type=match[1], id=match[2])
    if evidence_id:
        params['evidence'] = evidence_id
    elif source:
        params['source'] = source
    return link('judgments.html?'+urlencode(params), '引用并写判断' if evidence_id else '记录判断') if params else ''


def archive_lookup(index_rows, live, profiles, filename, fund_ids):
    routes = defaultdict(set)
    profile_routes = defaultdict(set)

    def key(name):
        return normalize('NFKC', name).strip().casefold()

    for row in index_rows:
        if href := row.get('companyHref'):
            for name in (row['company'], *row.get('aliases', ())):
                routes[key(name)].add(('公司', href))
        for name, href in row.get('parties', ()):
            role = '基金' if href.removeprefix('institution.html?id=') in fund_ids else '机构'
            routes[key(name)].add((role, href))
    for row in live:
        company = row['company']
        routes[key(company)].add(('公司', filename('company',company)))
        for name in row['investors']:
            routes[key(name)].add(('机构', filename('institution',name)))
    for name in profiles:
        profile_routes[key(name)].add(('公司', filename('research-profile',name)))

    def resolve(names):
        if not names:
            return []
        if key(names) in routes or key(names) in profile_routes:
            entries = [names]
        else:
            entries = re.split(r'\s*[/、；;]\s*', names)
        matches = []
        for name in dict.fromkeys(filter(None, entries)):
            choices = routes.get(key(name)) or profile_routes.get(key(name)) or ()
            matches.append((name, next(iter(choices)) if len(choices) == 1 else None))
        return matches

    return resolve


def atlas_output_directory():
    import atlas
    directory = atlas.OUTPUT.parent / 'records'
    directory.mkdir(exist_ok=True)
    return directory


def build_library(page,link,filename,reports,companies,index_rows,live,*,research_mapping=None):
    library = json.loads(Path('research-library.json').read_text())
    profiles = {p['name']: p for p in library['profiles']}
    fund_ids = {f['fundId'] for f in json.loads(Path('institution-fund-lps.json').read_text())}
    all_routes = list(index_rows)
    if research_mapping:
        all_routes.extend({'companyHref':'company.html?id='+item['companyId'], 'company':item['name']}
                          for item in research_mapping['items'] if item.get('companyId'))
    archives = archive_lookup(all_routes, live, profiles, filename, fund_ids)
    from weekly_reader import Journal
    journal = Journal(reports, TOPICS, atlas_output_directory().parent)
    from research_updates import load as load_updates, impact_list, render_article
    follow_ups = impact_list(load_updates(reports))
    sheet = '<link rel="stylesheet" href="report-reader.css?v=workbench1">'

    def sources(refs):
        return '<ul class="source-list">'+''.join('<li>'+link(s['url'],s['title'])+'</li>' for s in refs)+'</ul>' if refs else ''

    def card(title, body, ident=''):
        anchor = f' id="{esc(ident, quote=True)}"' if ident else ''
        return f'<article class="report-card"{anchor}><h3>{title}</h3>{body}</article>'

    def directory(entries):
        return '<ul class="report-links">'+''.join('<li>'+a+'</li>' for a in entries)+'</ul>' if entries else ''

    def reportlink(rid):
        label = reports[rid]['title']
        return link('report-'+rid+'.html', label) + ('　<small>补编</small>' if reports[rid].get('backfilled') else '')

    def subsection(title, content, style='report-section'):
        return f'<section class="{style}"><h2>{title}</h2>{content}</section>' if content else ''

    def reading(content):
        return sheet + '<div class="report-reader">' + content + '</div>'

    def named_links(event):
        return [link(spec[1], name) if spec else esc(name) for name,spec in archives(event['company'])]

    evidence_index = defaultdict(dict)

    def evidence_card(rid, evidence):
        report = reports[rid]
        reviewed = evidence['title'] == '灵初进入李宁物流中心试运行'
        subject_name = evidence['company'] or ('灵初智能 / PsiBot' if reviewed else '')
        matches = archives(subject_name)
        named = named_links(evidence)
        linked = [spec[1] for _,spec in matches if spec and re.fullmatch(r'(company|institution)\.html\?id=[a-f0-9]{24}', spec[1])]
        route = linked[0] if len(linked) == 1 else ''
        record = event_url(rid, evidence)
        evidence_id = sha256(record.encode()).hexdigest()[:24]
        confirmed = []
        candidates = []
        for name, spec in matches:
            if spec and (match := re.fullmatch(r'(company|institution)\.html\?id=([a-f0-9]{24})', spec[1])):
                confirmed.append({'type':match[1], 'id':match[2], 'name':name})
            else:
                candidates.append(name)
        evidence_index[evidence_id[:2]][evidence_id] = {
            'id': evidence_id, 'href': record, 'title': evidence['title'], 'excerpt': evidence['summary'],
            'sources': evidence['sources'], 'date': '2026-11-03' if reviewed else (evidence.get('date') or ''),
            'dateSource': 'https://www.psibot.ai/category/news_zh/' if reviewed else '',
            'period': ' 至 '.join([report['start'],report['end']]), 'report': report['title'],
            'topic': TOPICS.get(report['topic'], ''),
            'attribute': '企业自述（周报摘录）' if reviewed else evidence.get('attribute','周报摘录 · 证据属性依原件'),
            'targets': confirmed, 'candidateNames': candidates,
        }
        meta = ' · '.join(filter(None,[evidence.get('date'),evidence.get('attribute')]))
        objects = '<span class="wr-objects">'+'、'.join(named)+'</span>' if named else ''
        action = judgment_link(link, route, evidence_id=evidence_id)
        refs = ''.join(f'<a href="{esc(s["url"])}" title="{esc(meta)}">{esc(s["title"])}{journal.icon("ArrowUpRight")}</a>'
                       for s in evidence['sources'])
        return (f'<article id="{record.split("#",1)[1]}" class="report-card wr-entry" tabindex="-1">'
                f'<h3>{esc(evidence["title"])}</h3><p>{esc(evidence["summary"])}</p>'+
                '<div class="wr-cite"><div class="wr-sources">'+objects+refs+'</div>'
                f'<div class="wr-save">{journal.icon("Bookmark")}{action}</div></div>'
                + ('<small>'+esc(meta)+'</small>' if meta and not refs else '')+'</article>')

    by_topic = defaultdict(list)
    linked_deals = defaultdict(dict)
    for row in index_rows:
        for rid in row.get('reports', ()):
            if row.get('companyHref'):
                linked_deals[rid].setdefault(row['companyHref'], row['company'])
    for rid,r in sorted(reports.items(), reverse=True):
        by_topic[r['topic']].append(rid)
        related = linked_deals[rid].copy()
        for name, items in companies.items():
            if any(rid in item.get('reports', ()) for item in items):
                for _, spec in archives(name):
                    if spec and spec[0] == '公司':
                        related.setdefault(spec[1], name)
                        break
                else:
                    related.setdefault(filename('research-company',name),name)
        linked = subsection('关联融资公司', directory([link(url,name) for url,name in related.items()]))
        grouped = defaultdict(list)
        for e in r['events']:
            grouped[subject(r['topic'],e)].append(e)
        toc = []
        grouped_content = []
        for i, (label, events) in enumerate(grouped.items(),1):
            ident = f'report-section-{i}'
            toc.append(link('#'+ident,label))
            grouped_content.append(f'<section class="report-section" id="{ident}"><h2>{esc(label)}</h2>'+
                                   ''.join(evidence_card(rid,e) for e in events)+'</section>')
        extra = (linked+'<details class="wr-info"><summary>完整摘要与本期来源</summary>'
                 '<p>'+esc(r['title'])+'</p><p>'+esc(r['summary'])+'</p>'+sources(r['sources'])+'</details>')
        changes = follow_ups.get(rid, [])
        postscript = render_article(rid, changes, reports)
        body = journal.article(rid, ''.join(grouped_content), directory(toc) if len(toc)>1 else '',extra,
                               postscript=postscript, change_count=len(changes))
        page('report-'+rid+'.html',r['title'],'研究周报',journal.page(rid,body))
        if rid==journal.first:
            page('reports.html','研究周报','研究周报',journal.page(rid,body,directory=True))

    records_dir=atlas_output_directory()
    for prefix,items in evidence_index.items():
        (records_dir / f'report-evidence-{prefix}.json').write_text(json.dumps(items,ensure_ascii=False,separators=(',',':')))

    if not journal.first:
        page('reports.html','研究周报','研究周报',reading('<p>暂无已发布的周报。</p>'))

    # Backlinks are keyed by resolved object IDs. Text mentions never establish identity.
    by_company = defaultdict(list)
    for shard in evidence_index.values():
        for item in shard.values():
            rid = item['href'].split('#',1)[0][7:-5]
            entry = reports[rid]
            for company_id in {t['id'] for t in item['targets'] if t['type']=='company'}:
                by_company[company_id].append(dict(week=entry['week'], question=entry.get('question') or entry['title'],
                    title=item['title'], excerpt=item['excerpt'], href=item['href'], check=entry.get('check',''), topic=item['topic']))
    for items in by_company.values():
        items.sort(key=lambda t:t['week'], reverse=True)
    (records_dir/'weekly-companies.json').write_text(json.dumps(by_company,ensure_ascii=False,separators=(',',':')))

    from atlas import build_atlas
    page('landscape.html','赛道画布','赛道画布',build_atlas(index_rows,reports,live,filename,TOPICS,subject,archives,event_url,fund_ids))
    for topic, ids in by_topic.items():
        nodes = defaultdict(dict)
        for rid in ids:
            for e in reports[rid]['events']:
                nodes[subject(topic,e)].setdefault(e['title'],(e,rid))
        sections = ''
        for sub, items in nodes.items():
            details = ''
            for e,rid in items.values():
                named = '、'.join(named_links(e))
                details += card(esc(e['title']), ('<p class="report-objects">'+named+'</p>' if named else '')+
                                link(event_url(rid,e),'查看报告证据'))
            sections += f'<details class="research-node"><summary>{esc(sub)} · {len(items)} 项</summary>{details}</details>'
        opens = ('<div class="report-actions">'+link('landscape.html?'+urlencode({'scope':topic}),'查看关系图')+
                 link('landscape.html?'+urlencode({'scope':topic,'view':'list'}),'查看关系列表')+'</div>')
        page('landscape-'+topic+'.html',TOPICS[topic],'赛道画布',reading(opens+subsection('细分方向与证据',sections)+
             subsection('历期研究',directory([reportlink(rid) for rid in ids]))))

    for name, profile in profiles.items():
        facts = ''.join(card('档案判断','<p>'+esc(c['text'])+'</p>'+
                        ''.join('<p class="hint">'+esc(v)+'</p>' for v in c['limits'])+sources(c['sources'])) for c in profile['claims'])
        archive = next((spec[1] for _,spec in archives(name) if spec and spec[0] == '公司'), '')
        actions = '<div class="report-actions">'+link('research-companies.html','公司研究库')
        if archive and archive != filename('research-profile',name):
            actions += link(archive,'融资档案')+judgment_link(link, archive)
        actions += '</div>'
        body = actions+subsection('研究问题','<p>'+esc(profile['question'])+'</p>' if profile['question'] else '')+facts
        page(filename('research-profile',name),name,'公司档案',reading(body),meta='研究档案　'+profile['asof'])
    entries = sorted(profiles)
    page('research-companies.html','公司研究库','公司档案',reading('<div class="report-actions">'+link('compare.html','公司比较')+'</div>'+
         directory([link(filename('research-profile',n),n) for n in entries])))

    reviews = sorted(library['reviews'], key=lambda r:r['day'], reverse=True)
    changes = ''
    month = None
    for r in reviews:
        if month != r['day'][:7]:
            month = r['day'][:7]
            changes += f'<h2 id="review-{month}" class="report-month">{month}</h2>'
        fields = ''.join('<dt>'+label+'</dt><dd>'+esc(r[k])+'</dd>' for k,label in [
            ('question','跟踪问题'),('original','复核前的判断'),('reason','完整复核说明'),('next','下次验证')]
            if r[k] and (k!='question' or r[k]!=r['title']))
        ref = r['sources'][0]
        changes += card(esc(r['title']),'<p class="report-objects">'+esc(r['day'])+' 复核</p><p>'+esc(r.get('reading_result') or r['reason'])+'</p>'+
                        link(ref['url'],ref['title']+' ↗')+'<details class="research-node"><summary>原问题与验证条件</summary><dl>'+fields+'</dl>'+sources(r['sources'])+'</details>')
    page('changes.html','变化追踪','变化追踪',reading(changes))


def refresh_library(out, page, link, filename, deals):
    """Regenerate discovery assets from public deals already present in the Pages snapshot."""
    import atlas
    atlas.OUTPUT = out/'atlas'
    for name in ('atlas.js', 'atlas.css', 'report-reader.css'):
        shutil.copyfile(name, out/name)
    reports = json.loads(Path('research-index.json').read_text())
    saved_mapping = out / 'records' / 'research-company-mapping.json'
    mapping = json.loads(saved_mapping.read_text()) if saved_mapping.exists() else None
    build_library(page, link, filename, reports, {}, list(deals), [], research_mapping=mapping)
