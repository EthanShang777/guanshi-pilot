"""Offline triage of a fixed one-gap cohort and all unclassified portfolio IDs.

Use only the index for the exact same Pages run. Keep this report local.
Neither project membership, a URL nor a cached digest qualifies as a business
statement. No output of this report is imported as a publication approval.
"""
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sqlite3

from portfolio_audit import read
from portfolio_review import token
from profile_evidence import read_archive, normalized_name
from profile_subsectors import verified, public_path


def write_rows(path, header, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as fp:
        writer = csv.writer(fp)
        writer.writerow(header)
        for row in rows:
            writer.writerow(["'"+v if isinstance(v,str) and re.match(r'^\s*[=+@-]',v) else v for v in row])


def diagnose(root, checkpoint, database, archive, output):
    data = root/'records'
    folder = checkpoint/'company-classification'
    receipt = read(folder/'efficiency-after.json')
    run = receipt['run']
    audit = read(root/'audit.json')
    grades = receipt['rows']
    cohort = {k for k,v in grades.items() if v.count(3)==2}
    unknown = set(audit['unknown'])
    selected = cohort | unknown
    investors = defaultdict(list)
    for investor,(name,ids) in audit['investors'].items():
        for k in selected.intersection(ids):
            investors[k].append((investor,name))
    with sqlite3.connect(database.resolve().as_uri()+'?mode=ro',uri=True) as db:
        if (db.execute('select run from receipt').fetchall()!=[(run,)]
                or run!=audit['run'] or run!=read(data/'company-coverage.json')['run']):
            raise ValueError('Mismatched release')
        index = {k:json.loads(raw) for k,raw in db.execute('select id,result from inventory') if k in selected}
    if index.keys()!=selected or not all(investors[k] and grades[k][1]==0 for k in unknown):
        raise ValueError('Incomplete inventory or portfolio')
    state = read(checkpoint/'company-classification-state/classification-state.json')
    ledger = read(folder/'publication-value.json')
    backlog = read(folder/'subsector-backlog.json')
    tax = read(data/'industry-taxonomy.json')
    labels = {k:r for path in data.glob('industry-company-?.json') for k,r in read(path).items() if k in selected}
    names = {k:r['legal'] or r['name'] for k,r in index.items()}
    records,owners = read_archive(archive,names,{})
    projects = defaultdict(set)
    edges = set()
    for k,rows in records.items():
        for r in rows:
            if r['provider']!='pedaily' or owners[r['url']]!={normalized_name(names[k])}:
                continue
            projects[k].add(r['url'])
            edges.add((k,r['brand'],r['source'],r['row'],r['url'],token(r),int(r['brand']==index[k]['name'])))
    cache = defaultdict(dict)
    checked = set()
    for field in ('profileChecks','subsectorChecks'):
        for url,row in state.get(field,{}).items():
            checked.add(url)
            k=row.get('id')
            f=row.get('fact') or {}
            if (k in selected and row.get('legal')==names[k] and f.get('url')==f.get('source')==url
                    and f.get('provider')=='direct' and f.get('brand')==index[k]['name']
                    and re.fullmatch('[0-9a-f]{64}', f.get('row') or '')):
                cache[k][url,f['row']] = f.get('headline','')
    held = set(state.get('deferredPublication',{}))|set(ledger.get('publicationScope',{}).get('heldCompanies',()))
    web = set(receipt.get('websites',[]))
    financed = read(data/'financing-profiles.json')
    rows = []
    ranks = defaultdict(Counter)
    reasons = Counter()
    for k in sorted(selected):
        item=index[k]
        i,c,b=grades[k]
        raw=labels[k]
        paths=verified(tax.get('companyClassifications',{}).get(k,{}))
        path = max(paths,key=lambda x:sum(bool(a) for a in x)) if paths else public_path(tax,k,*raw[:2])
        signals=item['facts']
        pages={f['url'] for f in signals}
        external={f['url'] for f in signals if not f['directory']}
        extra=projects[k]-pages
        task=state['companies'][k]
        issuer=state.get('issuerChecks',{}).get(k,{}).get('fact') or {}
        direct=cache[k]
        product=(task.get('result') or {}).get('diagnostics',{}).get('counts',{})
        warnings=list(item['warnings'])
        if len(direct)>1:
            warnings.append('multipleRevisionsOrSources')
        if k in held or task.get('quarantinedClassifications') or task.get('profileHolds'):
            reason='发布隔离或依赖保护'
        elif warnings:
            reason='核对主体或来源冲突'
        elif b<3 and i==c==3:
            if issuer.get('terms'):reason='核对发行人主营完整原句'
            elif direct:reason='复核原题与当前主体'
            elif projects[k]-checked:reason='读取机构项目指向的企业页面'
            elif external:reason='从独立来源提取主营原句'
            elif pages:reason='补充项目原文或独立来源'
            else:reason='查找原件并核对所属法人'
        elif len(set(paths))>1:
            reason='核对多产品的主业归属'
        elif c<3:
            if paths:reason='核对已验证产品与企业主业'
            elif ledger.get('subsectorDecisions',{}).get(k,{}).get('url'):reason='核对原件中的产品与角色'
            elif raw[1]:reason='复核档案方向与主分类映射'
            else:reason='补充主营及主分类依据'
        elif i==0:reason='核实原行业大类'
        elif k in financed and financed[k].get('business'):reason='核验融资主体及产品方向'
        elif direct:reason='核对标题与原行业是否相符'
        else:reason='补充行业细分原件'
        field='、'.join(n for n,l in zip(('行业','企业分类','主营'),(i,c,b)) if l<3)
        if k in cohort:reasons[field,reason]+=1
        for holder,n in investors[k]:
            ranks[holder,n].update(single=int(k in cohort),unknown=int(k in unknown),project=int(bool(projects[k])),
                                   fresh=int(bool(extra) and not warnings),risk=int(bool(warnings)))
        source,pin=next(iter(direct),('','')) if len(direct)==1 else ('','')
        rows.append([k,item['name'],item['legal'],''.join(map(str,grades[k])),field,reason,','.join(warnings),
                     task.get('status'),backlog.get(k,[0,''])[1],*raw[:2],*path[1:],len(investors[k]),int(k in web),
                     len(external),len({f['url'] for f in signals if f['fingerprint']}),len(direct),
                     direct.get((source,pin),''),source,pin,issuer.get('url',''),int(bool(issuer.get('businessCandidate'))),
                     product.get('readablePages',0),product.get('boundPages',0),product.get('productStatements',0),
                     len(set(paths)),len(projects[k]),len(projects[k]-checked),' '.join(sorted(extra)),
                     ' '.join(sorted(external))])
    output.mkdir(parents=True,exist_ok=True)
    header='企业ID 企业 法定名称 原等级 缺项 优先核验项 风险 任务状态 行业待办 行业大类 原始方向 二级 细分 机构数 已核官网 独立网址数 留指纹页数 同主体同品牌直接档案数 原题 原题URL 原题指纹 发行人资料 发行人整句候选 上次产品扫描可读页 绑定页 产品原句 不同已核产品路径 机构企业页数 两类档案缓存未见页数 索引外项目页 独立网址线索'.split()
    for label,keys in [('单缺口诊断',cohort),('机构待归类',unknown)]:
        write_rows(output/(label+'-'+run+'.csv'),header,(r for r in rows if r[0] in keys))
    write_rows(output/('机构项目原始定位-'+run+'.csv'),'企业ID 项目名 机构目录页 原始行 项目页 记录摘要指纹 品牌一致'.split(),sorted(edges))
    write_rows(output/('机构反查优先级-'+run+'.csv'),'机构ID 机构 单缺口 待归类 有项目页 无警示索引外线索 需复核'.split(),
               ([k,n,v['single'],v['unknown'],v['project'],v['fresh'],v['risk']]
                for (k,n),v in sorted(ranks.items(),key=lambda z:(-z[1]['fresh'],-z[1]['single'],z[0][0]))))
    write_rows(output/('单缺口分流-'+run+'.csv'),['缺项','优先核验项','数量'],([*r,c] for r,c in reasons.most_common()))
    return dict(run=run,single=len(cohort),unknown=len(unknown),institutions=len(ranks),records=len(edges))


if __name__=='__main__':
    import sys
    print(diagnose(*map(Path,sys.argv[1:])))
