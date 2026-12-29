"""Source-scoped financing observations. Never assign a cumulative amount to a closing."""
import hashlib
import re
from datetime import date
from daily_profile import legal_area
from disclosure_terms import MONEY, FIRST, mixed, valid_amount, compact

STAGE = re.compile(r'(?<![A-Za-z])(?:Pre[-－ ]?IPO|(?:Pre[-－ ]?)?[A-H][＋+\d-]*|种子[＋+]*|天使[＋+]*)\s*轮|战略融资',re.I)
MULTIPLE = re.compile(r'(?:两|二|三|四|多|[2-9])轮(?:早期|股权|战略)?融资|轮[与和及、/]([^，。；]{1,12})轮|系列融资')
UNCERTAIN = re.compile(r'拟融资|拟完成|拟获|计划融资|预计融资|意向|目标融资|寻求融资|传闻|估值|未完成|否认|终止融资')
CVA='https://www.chinaventure.com.cn'
DIRECTORY = re.compile(r'(?:本轮融资|本次融资)(?:汇聚了[^。；：]{1,45}投资机构，)包括[：:]([^，；。]+)')
SCOPE = re.compile(r'(?:顺利|正式)?完成(?:了)?('+STAGE.pattern+r')融资[，,](?:本轮)?合计募集资金('+MONEY+r')(?=[，。；]|$)',re.I)


def canonical(stage):
    return re.sub(r'PRE[-－ ]?', 'PRE-',stage.upper().replace('＋','+').replace(' ',''))


def list_names(group):
    group=re.sub(r'(?<=投资)与(?=[一-龥]{2,20}(?:创投|投资|资本)$)','、',group)
    parts=re.sub(r'等(?:产业投资方及头部投资机构|机构|投资机构)?$','',group).split('、')
    if (not 1<=len(parts)<=40 or len(set(parts))!=len(parts)
            or any(not re.fullmatch(r'[一-龥A-Za-z0-9·]{2,32}',x)
                   or re.search(r'顾问|融资|未披露|旗下|管理的|参与|某|领投|跟投|机构|投资方|等|出资|本轮|金额|股东|万元|亿元|及其他',x)
                   for x in parts)):
        return []
    return parts


def scoped_total(title,body):
    text=compact(body)
    if (UNCERTAIN.search(title+text) or FIRST.search(text+title) or mixed(text+title)
            or MULTIPLE.search(title+text) or re.search('累计|分别|此前|上轮|历史|含老股|转让|计划|意向|不超过',text)):
        return ''
    m=SCOPE.search(text.split('。')[0])
    if not m or not valid_amount(m[2]):
        return ''
    stages={canonical(x[0]) for x in STAGE.finditer(title+'。'+text)}
    amounts={v.replace('人民币','') for v in re.findall(MONEY,title+'。'+text)}
    if len(stages)==1 and len(amounts)==1 and next(iter(stages))==canonical(m[1]):
        return m[2]
    return ''


def exclusive_parties(body):
    if MULTIPLE.search(body) or UNCERTAIN.search(body) or mixed(body) or FIRST.search(body):
        return []
    if '投资机构，包括' not in body or re.search('资金用途|融资用途|将用于|本轮融资包括[：:]',body):
        return []
    parts=DIRECTORY.findall(body)
    if len(parts)==1 and not re.search('此前|历史|前轮|上轮|计划|拟投',body):
        return list_names(parts[0])
    return []


def subject(company,body):
    """Subject prefixes and explicit legal-name appositions only. Never infer HQ."""
    lead=body.split('。')[0].strip()
    legal=r'([一-龥A-Za-z0-9（）]{3,55}(?:有限公司|有限责任公司))'
    alias=r'（(?:下称|以下简称|简称)[“「"]?'+re.escape(company)+r'[”」"]?）'
    prefix=r'^(?:(?:近日|日前|\d{4}年\d{1,2}月\d{1,2}日)，)?'
    match=re.match(prefix+legal+r'(?=(?:顺利|正式|已|宣布)?完成)',lead)
    if not match:
        match=re.search(r'(?:^|的|企业)'+legal+alias+r'(?=(?:已|宣布)?完成)',lead)
    if (match and company in match[1] and legal_area(match[1])
            and match[1].count('（')==match[1].count('）')):
        return match[1]
    return ''


def observe(company,title,body,url):
    text=compact(body)
    facts=dict(url=url,sha256=hashlib.sha256(text.encode()).hexdigest())
    legal=subject(company,body)
    if legal:
        facts.update(registeredName=legal,area=legal_area(legal),areaBasis='披露主体名称')
    if mixed(title+text) or UNCERTAIN.search(title+text) or FIRST.search(title+text):
        return dict(facts,review='scope')
    if not MULTIPLE.search(title+'。'+text):
        return facts
    facts['review']='multiple_rounds'
    # A single report may disclose two equal ranges or only a pooled sum.
    m=re.search(r'(种子轮|天使轮)与(天使轮|[A-H]轮)两轮(?:早期)?融资，两轮金额均为(数(?:千|百)万(?:元)?人民币)。',text)
    if m and m[1]!=m[2] and company in text:
        rounds=[]
        for stage in (m[1],m[2]):
            clauses=re.findall(r'(?:^|[。；])'+stage+r'由([^；。]+)',text)
            if len(clauses)!=1:
                return facts
            clause=clauses[0].split('，')
            lead=re.fullmatch(r'(.+?)(?:联合)?领投',clause[0])
            if not lead or not (leaders:=list_names(lead[1])):
                return facts
            others=[]
            for part in clause[1:]:
                if re.fullmatch(r'[^，]+担任(?:本轮)?财务顾问',part):
                    continue
                party=re.fullmatch(r'(?:天使投资人)?(.+?)(?:跟投|参与投资)',part)
                if not party or not (names:=list_names(party[1])):
                    return facts
                others+=names
            if set(others)&set(leaders):
                return facts
            rounds.append(dict(stage=stage,amount=m[3],lead=leaders,participants=others))
        facts['rounds']=rounds
    total=re.search(r'累计融资('+MONEY+r')。',text)
    latest=re.search(r'最新一轮('+STAGE.pattern+r')融资，新增股东包括([^。；]+)',text)
    if total and valid_amount(total[1]):
        facts['cumulativeAmount']=total[1]
    if latest and (actors:=list_names(latest[2])):
        facts['latest']=dict(stage=canonical(latest[1]),newShareholders=actors)
    return facts


def review_multiple(state,rows):
    """Keep separate evidence for review instead of silently dropping or merging a round."""
    for path,day,title,body in rows:
        from update import COMPANY
        company=COMPANY.search(title)
        if not company or not re.fullmatch(r'/flash/\d{8}-\d+\.html',path):
            continue
        name=company[1].removesuffix('连续')
        fact=observe(name,title,body,CVA+path)
        if fact.get('review'):
            state.setdefault('roundReviews',{})[CVA+path]=dict(fact,company=name,day=date.fromisoformat(day).isoformat())


def reported_stage(title, body):
    """Ignore historical rounds in background paragraphs and ambiguous headlines."""
    lead=re.split(r'[。；！？\n]',body.strip(),1)[0]
    if (UNCERTAIN.search(title) or MULTIPLE.search(title+'。'+lead)
            or re.search('此前|曾于|上一轮|上轮|历史|累计',title)):
        return ''
    stages={canonical(m[0]) for m in STAGE.finditer(title)}
    if not UNCERTAIN.search(lead) and not re.search('此前|曾于|上一轮|上轮|历史|累计',lead):
        stages.update(canonical(m[0]) for m in STAGE.finditer(lead))
    return next(iter(stages)) if len(stages)==1 else ''
