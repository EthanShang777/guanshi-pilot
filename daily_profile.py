"""Evidence for current company profiles, separate from dated disclosure/ledger fields."""
from collections import defaultdict
from datetime import date, timedelta, timezone, datetime
import json
from pathlib import Path
import re

HERE = Path(__file__).parent
CITIES = {
    '广东':'深圳 广州 珠海 东莞 佛山 中山 惠州', '江苏':'苏州 南京 无锡 南通 昆山 常州 徐州 连云港',
    '浙江':'杭州 宁波 温州 绍兴 湖州 嘉兴', '安徽':'合肥 芜湖', '山东':'青岛 济南 烟台',
    '四川':'成都 绵阳', '福建':'厦门 福州 泉州', '陕西':'西安', '湖北':'武汉',
    '湖南':'长沙', '辽宁':'沈阳 大连', '江西':'南昌', '河南':'郑州', '吉林':'长春',
    '山西':'太原', '河北':'石家庄', '黑龙江':'哈尔滨', '海南':'海口 三亚', '云南':'昆明',
    '贵州':'贵阳', '甘肃':'兰州', '青海':'西宁', '广西':'南宁', '内蒙古':'呼和浩特',
    '宁夏':'银川', '新疆':'乌鲁木齐', '西藏':'拉萨',
}
PROVINCES = {c:p for p, names in CITIES.items() for c in names.split()}
PROVINCES.update({s:s for s in ('北京','天津','重庆','上海')})
REGIONS = sorted(set(CITIES)|set(PROVINCES),key=len,reverse=True)
LEGAL = re.compile(r'[^\s,，。]{4,60}(?:有限公司|有限责任公司|股份公司)')
RULES = (
    ('13.01','创新药|抗体药物|核酸药物|细胞治疗药物'), ('13.02','医疗器械|介入器械'),
    ('01.03','半导体设备|晶圆检测设备'), ('01.01','射频芯片|芯片设计|模拟芯片'),
    ('10.02','运载火箭|卫星平台'), ('10.01','无人机整机'),
    ('07.01','人形机器人|具身机器人|工业机器人整机'), ('07.02','灵巧手|精密减速器'),
    ('06.02','网络安全|应用安全软件'), ('06.01','分布式数据库'),
    ('02.01','量子计算机'), ('05.01','基础大模型|多模态大模型'),
    ('11.02','储能电池|固态电池'), ('11.01','核聚变'), ('15.01','连锁咖啡'),
)
# Allow precise disclosed products. Generic class names only establish a parent.
PRODUCTS = {
    '01.01':'射频芯片 模拟芯片 显示驱动芯片 量子芯片 高速互联芯片 光电互联芯片',
    '01.02':'先进封装 晶圆代工', '01.03':'晶圆检测设备 薄膜沉积设备',
    '02.01':'量子计算机 中性原子量子计算机 离子阱量子计算机 离子阱量子计算', '03.03':'光学传感器 光模块',
    '04.01':'智能眼镜 智能戒指', '05.01':'多模态大模型 世界模型',
    '05.03':'训练数据处理平台', '06.01':'分布式数据库',
    '06.02':'应用安全软件', '07.01':'人形机器人 工业机器人整机 清洁机器人 仓储机器人 养老陪伴机器人',
    '07.02':'灵巧手 精密减速器 机器人关节', '07.03':'视触觉传感器 机器人控制软件',
    '08.02':'光谱仪', '10.02':'可回收火箭 运载火箭 卫星平台',
    '10.01':'无人机整机', '08.03':'精密执行机构 微型特种电机', '10.03':'航天被动热控材料',
    '11.02':'全钒液流电池 储能电池 固态电池 钠离子电池',
    '13.01':'抗体药物 核酸药物 细胞治疗药物 小分子靶向药物',
    '13.02':'手术机器人 超声脑机接口 介入器械', '13.03':'细胞冻存液',
}
PRODUCT_PATHS = {term:key for key,terms in PRODUCTS.items() for term in terms.split()}
# Only the direct object can refine a path, never a customer, planned use or component.
DIRECT = re.compile(r'(?:研发生产|研发和生产|研发|生产|制造|开发|自研|一家|一家专注于|专注于)?'
                    r'('+'|'.join(sorted(PRODUCT_PATHS,key=len,reverse=True))+r')'
                    r'(?:的)?(?:研发与生产|研发及生产|研发制造|研发|制造|开发|生产)?(?:企业|公司|厂商)?$')
BLOCK = re.compile('拟建|供应链|零部件|配套|工厂|原材料|物流|面向|代理|经销|合作|解决方案商|投资|股东|领投|跟投|创始人|竞争|此前|客户|供应商|计划|将于|拟|曾任|母公司|子公司|合作方|面向|为.+提供|用于')

def read(path):
    return json.loads(path.read_bytes())

def write(path, obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')))

def legal_area(name):
    """A legal name gives a jurisdiction hint, never a headquarters claim."""
    if not LEGAL.fullmatch(name or ''):
        return ''
    for region in REGIONS:
        if name.startswith(region) or '（'+region+'）' in name or '('+region+')' in name:
            if region in PROVINCES:
                return region+'市'
            return region+('省' if region not in ('西藏','内蒙古','宁夏','广西','新疆') else '')
    return ''

def location(area, basis):
    if not area:
        return {}
    city=area.removesuffix('市')
    if city in PROVINCES:
        return dict(country='中国',province=PROVINCES[city],city=area,area=area,basis=basis)
    if area.removesuffix('省') in CITIES:
        return dict(country='中国',province=area,area=area,basis=basis)
    return dict(country=area,area=area,basis=basis)

def extract(name, legal, text):
    """Use subject-bound clauses only. Never infer from financing currency or investor addresses."""
    names={n for n in (name,legal) if n and len(n)>=3}
    if not names:
        return {}
    subject='(?:'+'|'.join(map(re.escape,sorted(names,key=len,reverse=True)))+')'
    # Company descriptors before the subject and a tightly bound follow-up
    # clause. A customer, investor or application does not establish a path.
    term = '('+'|'.join(map(re.escape,sorted(PRODUCT_PATHS,key=len,reverse=True)))+')'
    extra = set()
    opening = re.sub(r'^(?:近日|日前)[，, ]*','',text.strip())
    head = re.match(r'^(?:国内)?'+term+r'(?:领军)?(?:企业|厂商|研发商)('+subject+
                    r'|[一-龥（）()]{2,38}有限公司)(?=宣布|完成|获得|[（(])',opening)
    if head:
        owner=head[2]
        if owner in names or (not legal and LEGAL.fullmatch(owner) and re.match(
                r'[（(](?:以下)?简称[“"]'+re.escape(name)+r'[”"][）)]',opening[head.end():])):
            extra.add(head[1])
    following = re.match(r'^('+subject+r'|[一-龥]{2,30}有限公司)(?:[0-9年月日 ]+)?(?:宣布)?完成[^。]{0,75}融资(?:，由[^。]{1,70}投资)?。该公司(?:[0-9年月日]+成立，)?主营'+term+r'(?=[，。]|$)',opening)
    if following and (following[1] in names or (not legal and following[1].endswith(name+'科技有限公司'))):
        extra.add(following[2])
    classes={PRODUCT_PATHS[leaf] for leaf in extra}
    products=set(extra)
    areas=set()
    for line in re.split('[。！？;；\n]',text):
        s=line.strip()
        match=re.match(r'^(?:据悉，|据了解，|近日，)?'+subject+r'(?:公司)?(?:是(?:一家)?|主营|专注于?|聚焦|从事|主要研发|研发生产|研发|开发|制造|生产|致力于)(.{2,80})',s)
        if match and not BLOCK.search(s):
            obj=match[1].strip()
            product=DIRECT.fullmatch(obj)
            if product:
                products.add(product[1])
                classes.add(PRODUCT_PATHS[product[1]])
            elif not re.search('组件|配件|模组|耗材|用材料|电池设备|设备用|所需|应用于|服务于|拟|未来|计划|布局|将|不从事|并非|不再|不做',obj):
                classes.update(code for code,pat in RULES if re.fullmatch(
                    r'(?:研发|生产|开发)?(?:'+pat+r')(?:的)?(?:研发|生产|制造)?(?:企业|公司|厂商)?',obj))
        match=re.match('^'+subject+r'(?:的)?总部(?:位于|设在|设于)(?:中国)?('+'|'.join(REGIONS)+r')(?:市|[，、 ]|$)',s)
        if match and match[1] in PROVINCES:
            areas.add(match[1]+'市')
        if (re.match('^'+subject+'设计芯片',s) and not BLOCK.search(s)
                and re.search('电互联与光互联连接.{0,45}交换芯片',s)):
            classes.add('01.01')
            products.add('光电互联芯片')
    hint={}
    if len(areas)==1:
        hint.update(area=areas.pop(),basis='披露总部')
    if len(classes)==1:
        hint['code']=classes.pop()
        if len(products)==1:
            hint['leaf']=products.pop()
    return hint

def allowed_source(url):
    return isinstance(url,str) and bool(re.fullmatch(r'https://[\w.-]+(?:/[^\s]*)?',url))

def today():
    return datetime.now(timezone(timedelta(hours=8))).date()

def identity_conflict(company):
    product=company.get('classification') or {}
    return product.get('status')=='identity_conflict' and product.get('reason') not in (
        '当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。',
        '已读取来源，但尚不能将其可靠绑定为该公司的官方产品资料。')

def linked(review, urls):
    from hashlib import sha256
    if review.get('linkedSourceHash'):
        return any(sha256(url.encode()).hexdigest()==review['linkedSourceHash'] for url in urls)
    return review.get('linkedSource') in urls

def review_hint(row, company, review, cues):
    eid,name,_,day=row[:4]
    key=row[11].partition('=')[2]
    names={company['name'],company.get('registeredName'),*company.get('aliases',[])}
    event=next((e for e in company['events'] if e[0]=='deal.html?id='+eid),None)
    if not event or event[1]!=day:
        raise ValueError('Profile event mismatch '+eid)
    if review and (review['company']!=key or review['name'] not in names or review.get('day')!=day):
        return {'pending':'主体绑定变化'}
    if (review.get('linkedSource') or review.get('linkedSourceHash')) and not linked(review,event[5]):
        return {'pending':'融资来源变化'}
    if review.get('hold'):
        return {'pending':review['reason']}
    # A product-source rejection is not evidence that the event belongs to a
    # different company. Require the reviewed event, date, ID and name in this case.
    if identity_conflict(company):
        return {'pending':'主体冲突'}
    item={k:v for k,v in review.items() if k not in ('company','name','day','reason')}
    if item.get('website') and (item['website'] not in item.get('sources',[])
            or not re.fullmatch(r'https://[a-zA-Z0-9.-]+/(?:[\w./-]*)',item['website'])):
        raise ValueError('Unverified website '+eid)
    if item.get('reviewedRoot'):
        urls=item.get('sectorSources') or []
        if (len(set(urls))<2 or not set(urls)<=set(item.get('sources',[])) or not item.get('leaf')):
            raise ValueError('Incomplete root review '+eid)
    if item.get('introReview') and item['introReview']['url'] not in item.get('sources',[]):
        raise ValueError('Missing intro source '+eid)
    if item and (not item.get('sources') or not all(map(allowed_source,item['sources']))):
        raise ValueError('Unverified review '+eid)
    item['basis']=item.get('basis','公开披露')
    ambiguous=company.get('namesakes') or company.get('legalCandidates')
    if not ambiguous:
        signals=set()
        evidence={}
        for url in event[5]:
            signal=cues.get(url)
            if not signal or signal['company'] not in names or not allowed_source(url):
                continue
            legal=signal.get('registered_name')
            if legal and company.get('registeredName') not in (None,'',legal):
                continue
            cue=signal.get('profileHints',{}).get(url,{})
            if cue.get('code'):
                leaf=cue.get('leaf','')
                if PRODUCT_PATHS.get(leaf)==cue['code']:
                    evidence[leaf]=url
                signals.add((cue['code'],leaf if PRODUCT_PATHS.get(leaf)==cue['code'] else ''))
            if not item.get('area') and cue.get('area'):
                item.update(area=cue['area'],basis=cue['basis'])
            if not item.get('area') and legal and signal['company'] in legal and legal_area(legal):
                item.update(area=legal_area(legal),basis='披露主体名称')
            if cue or legal_area(legal):
                item.setdefault('sources',[]).append(url)
        codes={code for code,_ in signals}
        if len(codes)==1:
            code=codes.pop()
            item.setdefault('code',code)
            leaves={leaf for _,leaf in signals if leaf}
            if item['code']==code and len(leaves)==1:
                leaf=leaves.pop()
                item.setdefault('leaf',leaf)
                if (not review or review.get('event')==eid and not review.get('business')) and leaf in evidence:
                    item['business']='主营方向为'+leaf+'。'
                    item['sources']=[evidence[leaf],*item.get('sources',[])]
    if not item.get('area') and not company.get('legalCandidates'):
        legal=company.get('registeredName') or name
        if area:=legal_area(legal):
            item.update(area=area,basis='主体名称属地',legal=legal)
    if 'sources' in item:
        item['sources']=list(dict.fromkeys(item['sources']))
    return item

def project(records):
    from fa_publication import write_search_indexes
    from recent_company import recent_rows
    review=read(HERE/'daily-profile-review.json')
    from daily_source_profiles import prepare
    checks={}
    renamed=prepare(records,review,checks)
    ledger=read(HERE/'ledger.json')['events']
    cues={url:e for e in ledger for url in e.get('sources',[]) if e.get('profileHints') or e.get('registered_name')}
    manifest=read(records/'manifest.json')
    # Retain the same projection when a release rolls past day 30.
    start=min(v['day'] for v in review.values())
    target={r[0] for r in recent_rows(records,today())}|set(review)
    by_company=defaultdict(list)
    years={}
    for year in manifest['years']:
        entries=read(records/f'search-{year}.json')
        years[year]=entries
        for r in entries:
            if r[0] in target or (r[3] and r[3]>=start):
                by_company[r[11].partition('=')[2]].append(r)
    profiles={}
    changes={}
    for file in sorted(records.glob('company-??.json')):
        if not any(key.startswith(file.stem[-2:]) for key in by_company):
            continue
        companies=read(file)
        dirty=False
        for key,company in companies.items():
            if key not in by_company:
                continue
            rows=by_company[key]
            items=[(r,review_hint(r,company,review.get(r[0],{}),cues)) for r in rows]
            areas={p['area'] for _,p in items if p.get('area')}
            codes={p['code'] for _,p in items if p.get('code')}
            leaves={p['leaf'] for _,p in items if p.get('leaf')}
            existing=company.get('location') or ''
            if any(p.get('pending') for _,p in items) or len(areas)>1 or len(codes)>1:
                profiles[key]={'pending':next((p['pending'] for _,p in items if p.get('pending')),'主体或资料冲突')}
                continue
            chosen={}
            for r in rows:
                if reason:=review.get(r[0],{}).get('reason'):
                    chosen['reason']=reason
            for row,p in items:
                if p.get('code') and leaves and not p.get('leaf'):
                    p={k:v for k,v in p.items() if k!='code'}
                for field in ('area','business','code'):
                    if p.get(field) and field not in chosen:
                        chosen[field]=p[field]
                        if field=='business':
                            chosen['businessSource']=p['sources'][0]
                        if field=='area':
                            chosen.update(location(p[field],p['basis']))
                            if p.get('legal'):chosen['legal']=p['legal']
                        if field=='code':
                            if len(leaves)==1:
                                chosen['leaf']=next(iter(leaves))
                            for name in ('reviewedRoot','sectorSources','introReview'):
                                if name in p:
                                    chosen[name]=p[name]
                        chosen.setdefault('sources',[]).extend(p.get('sources',[]))
                        chosen[field+'Event']=row[0]
            for field in ('website','disclosedLegal'):
                values={h[field] for _,h in items if h.get(field)}
                if len(values)==1:
                    chosen[field]=values.pop()
                    for _,h in items:
                        if h.get(field):
                            chosen.setdefault('sources',[]).extend(h.get('sources',[]))
            if chosen or any(h.get('displayName') for _,h in items):
                for event, hint in items:
                    if hint.get('event')==event[0] and (not hint.get('business') or hint['business']==chosen.get('business')):
                        chosen['sourceCard']=review[event[0]]
                        break
                chosen['sources']=list(dict.fromkeys(chosen.get('sources',[])))
                for event,hint in items:
                    if hint.get('displayName')==company['name']:
                        chosen['displayName']=company['name']
                profiles[key]=chosen
            area=existing or chosen.get('area')
            if not area:
                continue
            if not existing:
                company['location']=area
                dirty=True
            for row in rows:
                if not row[10]:
                    changes[row[0]]=(key,area,chosen.get('country',''))
                    row[10]=area
        if dirty:write(file,companies)
    for key,check in checks.items():
        profiles.setdefault(key,{})['officialCheck']=check
    write(records/'financing-profiles.json',profiles)
    if not changes and not renamed:
        return
    for prefix in {eid[:2] for eid in changes}:
        file=records/f'deal-{prefix}.json'
        deals=read(file)
        for eid,deal in deals.items():
            if eid not in changes:continue
            key,area,country=changes[eid]
            if deal['companyHref']!='company.html?id='+key or deal.get('location') not in (None,'',area):
                raise ValueError('Conflicting event location '+eid)
            deal['location']=area
            if not deal.get('country') and country:deal['country']=country
        write(file,deals)
    areas={key:area for key,area,_ in changes.values()}
    for file in records.glob('company-summary-*.json'):
        entries=read(file)
        dirty=False
        for row in entries:
            if row[0] in areas and not row[2]:
                row[2]=areas[row[0]]
                dirty=True
        if dirty:write(file,entries)
    for year,entries in years.items():
        if any(r[0] in changes for r in entries):
            write(records/f'search-{year}.json',entries)
    manifest.update(write_search_indexes(records,(r for entries in years.values() for r in entries)))
    write(records/'manifest.json',manifest)

def audit(root, rows, load, profiles, companies):
    """Check the final public indexes, including the separate first-screen cache."""
    from profile_subsectors import depth
    from industry_v2 import LABELS
    directory={r[0]:r for r in read(root/'answer-companies.json')}
    views={}
    industry=read(root/'primary-index.json')
    preview=read(root/'answer-primary.json')['preview']
    checks={}
    for r in rows:
        eid=r[0]
        cid=r[11].partition('=')[2]
        company=load('company',cid)
        deal=load('deal',eid)
        current=load('primary',cid,1)
        fact=profiles.get(cid,{})
        if fact.get('displayName') and not (fact['displayName']==company['name']==deal['company']==r[1]==directory[cid][1]):
            raise ValueError('Inconsistent financing company name '+eid)
        if eid in checks or current[:5]!=industry['paths'][industry['lookup'][cid]] or preview.get(cid,current[:5])!=current[:5]:
            raise ValueError('Inconsistent current industry '+eid)
        if (company.get('location','')!=directory[cid][3] or (deal.get('location') or '')!=r[10]
                or (not r[10] and (company.get('location') or fact.get('area')) and not fact.get('pending'))):
            raise ValueError('Inconsistent location '+eid)
        if current[0]=='unknown' and fact.get('code') and current[4]!='多业务待核':
            raise ValueError('Known sector not published '+eid)
        level=depth(current[0],current[2],current[3],labels=LABELS)
        if level:
            slug=current[0]
            if slug not in views:
                views[slug]={x[0]:x for x in read(root/f'sector-view-{slug}.json')}
            card=views[slug].get(cid)
            if not card or current[2:4] not in card[2]:
                raise ValueError('Sector view mismatch '+eid)
            if eid in load('company-overview',cid)['events'] and not any(e[3]==eid for e in card[3]):
                raise ValueError('Missing sector event '+eid)
        missing=[]
        if level<2:missing.append('secondary')
        if level<3:missing.append('tertiary')
        if not r[10]:missing.append('area')
        if current[0]=='unknown':missing.append('industry')
        if cid in companies and companies[cid]['status'] not in ('verified','existing'):missing.append('business')
        if fact.get('businessEvent')==eid and fact.get('business') and 'business' in missing:
            raise ValueError('Verified introduction not published '+eid)
        checks[eid]=dict(company=cid,area=r[10],industry=current[0],missing=missing,
                         levels=[current[0],current[2],current[3]][:level],
                         amount=bool(r[6]),round=bool(r[5]),valuation=bool(r[8]),investorCount=len(r[7]),
                         sourceCount=len(deal.get('sources',[])),
                         reason=fact.get('pending') or fact.get('reason','待公开资料核准') if missing else '')
    return dict(events=len(checks),companies=len({v['company'] for v in checks.values()}),
                missing={k:sum(k in item['missing'] for item in checks.values()) for k in ('area','industry','secondary','tertiary','business')},
                queue=sorted({v['company'] for v in checks.values() if v['missing']}),items=checks)
