"""Conservative extraction of the current financing, shared by the primary and supplemental feeds."""
import re
from functools import lru_cache

MIXED = re.compile(
    r'(?:融资|增资|募资|新股认购)(?:与|和|及|加|、|并|以及|同时|包含|包括|含|暨|[+＋（(])'
    r'(?:部分|完成|涉及|原股东|存量|新增|少量|本次|同步|老股东)?(?:股权交易|老股(?!东)|股权转让|股份转让|股权收购|存量股)'
    r'|(?:老股(?:转让|交易|出售)?|股权交易|股权转让|股份转让|存量股转让)(?:与|和|及|、|暨|[+＋])(?:新股|增资|融资)'
    r'|(?:含|包括|其中|包含|涉及|含有)[^。；]{0,16}(?:老股(?!东)|股权转让|股份转让|股权交易|存量股)')
POOLED = re.compile(r'(?:(?<![A-Za-z0-9])[两二三四五六七八九十多2-9]轮融资|系列融资|轮(?:与|和|及|、|/)[^，。；]{0,12}轮|[A-H][+＋\d]*/[A-H])',re.I)
FIRST = re.compile(r'首批交割|首次交割|首关')
STAGE = r'(?:(?:Pre-?)?[A-H][0-9+＋]*轮|种子[+＋]*轮|天使[+＋]*轮)'
MONEY = (r'(?:人民币)?(?:超过|突破|近|约|超|逾)?'
         r'(?:\d+(?:,\d{3})*(?:\.\d+)?|数千|数百|数十|数|千|百)?'
         r'(?:亿|万)(?:(?:美元|港元|欧元|元人民币|元)级?|级(?:美元|港元|欧元))')
ROUND = rf'(?:{STAGE}|战略轮?|新一轮|Pre-?IPO轮|股权(?=融资))'
PATTERNS = [
    rf'(?:完成了?|获得|再获|获)(?:总金额)?(?:{ROUND}的?)?(?P<amount>{MONEY})的?(?:{ROUND})?(?:融资|投资)',
    rf'(?:本轮融资(?:金额|规模)?|融资金额|融资规模|本次交割)(?:约为|为|达)?(?P<amount>{MONEY})',
    rf'完成了?{ROUND}融资(?P<amount>{MONEY})资金交割',
]
# Only the sum directly inside one named round, never the sum of separate transactions.
ROUND_TOTAL = re.compile(rf'完成了?(?P<stage>{STAGE})合计(?P<amount>{MONEY})(?:战略)?融资', re.I)
RISK = re.compile(r'累计|合计|估值|系列融资|两轮|三轮|多轮|轮及|轮和|分别|首关|首批交割|首次交割|拟融资|计划|意向|目标|预计|拟募|不超过|单独出资|认购金额|出资额|投资额|转让款|老股')
HISTORY = re.compile(r'此前|早前|过往|曾于|曾获|去年|上一轮|上轮|历轮|历史上|计划融资|拟融资|拟完成|目标融资|寻求融资')
ROLE = re.compile(
    r'(?:作为(?:联合)?领投方|独家直投|独家投资|联合领投|共同领投|联合投资|联合跟投|共同投资|共同注资|共同出资|共同参投|'
    r'共同参与投资|参与投资|共同参与|共同跟投|(?:共同|持续|继续|超额|再次|第[一二三四五六七八九十\d]+次)?(?:追加投资|追加投入|追加|加注|追投|加码|跟投)|领投|参投|投资)$')
NAMED = re.compile(r'(?:投资方|投资机构|参投方)(?:包括|包含|为|有)\s*[：:]?\s*(.+)')
SUFFIX = r'(?:资本|基金|创投|投资|金投|控股|公司|集团|产融|科创|战投|先导|合伙企业|（有限合伙）)'
UNSAFE = re.compile(r'财务顾问|未披露|未透露|未公布|不便透露|暂未|^FA$|多家|本轮|本次|宣布|包括|等|担任|天使轮|分别由|其中|参与|共同|跟投|领投|加注|追加|超额|旗下|管理的|所管|知名|^某|产业方|合作伙伴|投资方|^[由及与]|[与及]$|投资机构|通过|出资|转让|此前|募集|融资|超额|完成|本次|计划|拟投|来自|已投|作为|持续|联合$')


def compact(text):
    return re.sub(r'\s+', '', text)


def mixed(text):
    return bool(MIXED.search(compact(text)))


def valid_amount(value):
    return not re.fullmatch(r'(?:人民币)?(?:万|亿)(?:美元|港元|欧元|元人民币|元)',value)


def financing_amount(title, body):
    title,body = compact(title),compact(body)
    if mixed(title) or mixed(body) or FIRST.search(title+body):
        return ''
    if re.search(r'拟融资|拟完成|拟获|计划|预计|意向|目标融资|寻求融资',title):
        return ''
    if POOLED.search(title):
        return ''
    if re.search(r'累计|连续',title) and '完成新一轮' not in body:
        return ''
    title_stage=re.search(STAGE,title,re.I)
    lead_stage=re.search(rf'(?:完成了?|获得|再获|获)(?:{MONEY}的?)?({STAGE})融资',body.split('。')[0],re.I)
    if title_stage and lead_stage and title_stage[0].replace('＋','+').upper()!=lead_stage[1].replace('＋','+').upper():
        return ''
    if any(POOLED.search(s) and re.search('合计|连续完成|累计|系列融资|轮[与和及、]',s)
           and not HISTORY.search(s) and not re.search('包括本轮|至此|已累计|以来',s)
           for s in re.split('[。！？；]',body)):
        return ''
    from disclosure_scope import scoped_total
    total=scoped_total(title,body)
    if total:
        return total
    primary=''
    for source,text in [('body',body),('title',title)]:
        results=set()
        for sentence in re.split('[。！？；]',text):
            if HISTORY.search(sentence):
                continue
            for clause in re.split('[，；]',sentence):
                total=ROUND_TOTAL.search(clause)
                if total and not RISK.search(clause.replace('合计','',1)) and not POOLED.search(sentence):
                    stage=re.search(STAGE,title,re.I)
                    if stage and stage[0].upper()==total['stage'].upper() and valid_amount(total['amount']):
                        results.add(total['amount'])
                if RISK.search(clause):
                    continue
                for pattern in PATTERNS:
                    for match in re.finditer(pattern,clause,re.I):
                        if valid_amount(match['amount']):
                            results.add(match['amount'])
        if len(results)>1:
            return ''
        if results:
            value=next(iter(results))
            if primary:
                # Ignore currency placement only. Never equate a range with an exact number.
                normalize=lambda v:v.replace('人民币','').replace(',','')
                if normalize(value)!=normalize(primary):
                    return ''
            else:
                primary=value
        if source=='body' and not primary and re.search(r'合计|两轮融资|三轮融资|系列融资|(?:单家|单独|一家|单笔|其中|分别)(?:出资|认购|投资)|(?:领投方|跟投方|创投|基金|资本)[^。；]{0,18}(?:出资|投资|认购)[近约超人民币\d]',body):
            return ''
    return primary


def names_in_group(group):
    group=re.sub(r'（简称[“"].*?[”"]）','',group)
    group=re.sub(r'^(?:以及|本轮新增|新增|老股东|原股东|现有股东|国家级基金|产业合作伙伴)','',group)
    group=group.split('等')[0]
    for part in re.split(r'、|以及',group):
        # Keep conjunctions inside legal names, e.g. 和合, and parenthesized aliases.
        for name in re.split(r'(?<=）)[和与及](?=[\w]{2,})|(?<=\w)联合(?=[\w]{2,}(?:创投|基金|资本)$)',part):
            for token in split_names(name.strip()):
                if token:
                    yield token


def split_names(name):
    if len(name)>120:
        return
    for m in re.finditer(r'[和与及]',name):
        left,right=name[:m.start()],name[m.end():]
        if not left or len(right)<2 or right.startswith('合') or left.count('（')!=left.count('）'):
            continue
        if re.search(SUFFIX+r'$',left) or (m[0]=='与' and len(left)>=4 and len(right)>=4):
            yield from split_names(left)
            yield from split_names(right)
            return
    name=re.sub(r'^(老股东|原股东|现有股东|国家级基金|产业合作伙伴)','',name).strip()
    name=re.sub(r'^.{2,24}?(?:管理的|旗下|所管基金|创立的)(?=.{3,}$)','',name)
    name=re.sub(r'（[^（）]*管理）$','',name)
    name=re.sub(r'(?<=[一-龥])（[A-Za-z][A-Za-z .-]+）$','',name)
    if (name in {'产业资本','产业投资方','机构投资者','老股东','新股东','战略投资者','机构','投资人','投资者','创投基金','产业基金','战略投资方','国资平台','投资基金'}
            or not (re.fullmatch(r'[\w·（）/－-]{2,45}',name) or re.fullmatch(r'[A-Za-z0-9]+(?: [A-Za-z0-9]+){1,3}',name))
            or UNSAFE.search(name) or re.search(r'头部|合伙伙伴|^全球|^能源及|^全国社保子基金$|基金管理人|国资平台和|多方机构|产业资本和|^中介|[0-9]亿元|融资方|^[一二三四五六七八九十数]家',name)
            or name.count('（')!=name.count('）')):
        return
    yield name


def roles(body):
    """Return names plus the subset backed by an explicit current participation verb."""
    if POOLED.search(compact(body.split('。')[0])):
        return [],[]
    # Counted participants are a partial list. Keep only literal named members.
    listed=re.fullmatch(r'[^。；]{1,90}完成[^。；]{1,25}轮融资，\d+余家产业和财务投资机构参投，包括：'
                        r'([\w、·]{2,180})等产业资本，以及([\w、·]{2,220})等财务投资者，'
                        r'([\w·]{2,20})持续参投。(?:\(投中网\))?',compact(body))
    if listed:
        names=listed[1].split('、')+listed[2].split('、')+[listed[3]]
        if all(2<=len(n)<=33 and (n=='西子联合' or not UNSAFE.search(n)) for n in names) and len(names)==len(set(names)):
            return names,names.copy()
    body=body.replace('，及包括','、')
    body=re.sub(r'[（(](?:排名|顺序|排序)不分先后[）)]','',body)
    body=re.sub(r'(?:领投|跟投)、',lambda m:m[0][:-1]+'，',body)
    from disclosure_scope import exclusive_parties
    names,explicit=exclusive_parties(body),[]
    for sentence in re.split(r'[。！？\n]',body):
        sentence=sentence.strip()
        if not sentence:
            continue
        if HISTORY.search(sentence):
            current=re.search(r'本(?:轮|次)(?:融资)?(?:由|投资方|参投方)',sentence)
            sentence=sentence[current.start():] if current and current.start()>HISTORY.search(sentence).start() else HISTORY.split(sentence)[0]
        if POOLED.search(sentence) or mixed(sentence):
            continue
        for clause in re.split('[，；]',sentence):
            clause=clause.strip()
            if not clause or re.search('并未|没有|尚未|不再|未曾|未追加|未跟投|未出资|未参投|未加注|宣布退出|放弃|不跟投|财务顾问|持股比例|拟参与|拟投资|拟出资|计划投资|股权转让|出售|减持|未参与|不参与',clause):
                continue
            # Inverted form: the syndicate precedes the price and stage.
            inverted=re.search(rf'完成由([^，。；]{{2,200}}?)(?:共同|联合)投资的\s*{MONEY}\s*(?:{ROUND})?\s*融资',clause,re.I)
            if inverted:
                found=list(names_in_group(inverted[1]))
                names.extend(found)
                explicit.extend(found)
                continue
            named=NAMED.search(clause)
            if named:
                names.extend(names_in_group(named[1]))
                continue
            role=ROLE.search(clause)
            if not role:
                continue
            group=clause[:role.start()].strip()
            if role[0]=='投资' and not re.match(r'^(?:本轮|本次)?(?:融资)?由',group) and '领投' not in sentence:
                continue
            if re.search(r'完成|宣布|获得|融资额|期望|计划|赛道|用于|项目建设|战略合作|项目方|负责|业务|致力|生产|研发',group):
                continue
            if role[0]=='共同参与' and not ('由' in group or '领投' in sentence):
                continue
            if '多轮' in clause:
                continue
            group=re.sub(r'^(?:本轮|本次)(?:融资|交割|投资)?(?:由)?','',group)
            group=group.removeprefix('由').strip()
            if not group or re.search('轮融资|上轮|过往|此前|历史|拟|将由|^(?:[A-H]|天使|种子).*轮由',group):
                continue

            group=re.sub(r'(?<=集团)及下属(?=.{2,28}公司$)','及',group)
            if role[0] in ('追加投资','追加投入','追投','加注'):
                group=re.sub(r'连续[一二三四五六七八九十0-9]+轮$','',group)
            found=list(names_in_group(group))
            names.extend(found)
            if role[0] not in ('投资','追加','持续加码','加码'):
                explicit.extend(found)
    return list(dict.fromkeys(names)),list(dict.fromkeys(explicit))


def investors(body):
    return roles(body)[0]


@lru_cache(maxsize=1)
def reviewed_ids():
    from record_identity import reviewed_rules
    return {p['id'] for rule in reviewed_rules().get('scopeReviews',[]) for p in rule['reports']}


def pinned(event):
    from record_identity import stable_id
    key=str(event['id'])
    return stable_id('event',key if key.startswith('multi-') else 'cv:flash:'+key) in reviewed_ids()


def check_intake(events, rows, fresh):
    """Check the final projection after merging, before ledger save or DB sync."""
    sources={path.rsplit('-',1)[-1].split('.')[0]:(title,body) for path,_,title,body in rows}
    seen=set()
    for event in events:
        key=event['id']
        if key not in fresh:
            continue
        if key in seen or key not in sources:
            raise ValueError('Missing or repeated primary disclosure: '+key)
        seen.add(key)
        title,body=sources[key]
        amount=financing_amount(title,body)
        base=investors(body)
        # Two primary URLs may have been deduplicated as one event by apply().
        for path,_,other_title,other_body in rows:
            if (path.endswith('-'+key+'.html') or 'https://www.chinaventure.com.cn'+path not in event['sources']):
                continue
            base.extend(n for n in investors(other_body) if n not in base)
            amount=amount or financing_amount(other_title,other_body)
        extra=event.get('investorSources',{})
        if (event.get('amount_display','')!=amount or set(event['investors'])!=set(base).union(extra)
                or (amount and (mixed(title) or mixed(body) or FIRST.search(body)))
                or not set(extra.values()).issubset(event['sources'])
                or len(set(event['investors']))!=len(event['investors'])):
            raise ValueError('Unverified financing fields after merge: '+key)
        flags=[]
        if mixed(title) or mixed(body):
            flags.append('mixed_transaction')
        elif not amount and re.search(MONEY,compact(title+body)):
            flags.append('amount_scope')
        if not base and re.search(r'领投|跟投|共同注资|投资方|参与投资',body):
            flags.append('investor_scope')
        if flags:
            print('::warning::Financing review',key,','.join(flags))
        print('Financing intake',key,'amount',bool(amount),'primary',len(base),'supplemental',len(extra))
    if seen!=fresh:
        raise ValueError('Missing financing after merge')
