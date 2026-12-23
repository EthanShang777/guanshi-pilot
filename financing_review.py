"""Pinned public projection and read-only screening for transaction scope."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
import json
import re
from urllib.parse import urlsplit

from investor_scope import OUT_OF_FINANCING
from fund_master import contribution
from institution_identity import public_participant
from record_identity import source_urls, stable_id


def check_transfer_context(review, prior, names, prices):
    """Resolve a directionless archive only when every unit of consideration is accounted for."""
    pin, = review['reports']
    archived = prior.get('participants', {})
    buyers = review.get('add', [])
    if (set(prior) != {'id','members','companyId','sources','participants','sourceGroup','reason'}
            or prior['members'] or prior['sourceGroup'] != '机构投资事件原表股权转让列名'
            or stable_id('event',prior['id']) != pin['id']
            or stable_id('company',prior['companyId']) != review['owner']
            or not archived or not prior['sources'] or review.get('aliases')
            or any(v.get('name') != n or not v.get('archiveProfile')
                   or v.get('source') not in prior['sources'] for n,v in archived.items())
            or names - set(review.get('evidenceOnly', {})) != set(archived)
            or review['fields'].get('round') != '股权转让'
            or not prices or set(prices) != set(buyers) or buyers != review['verifiedInvestors']
            or any(p.get('basis') != '转让对价' or 'amountFen' not in p or p.get('amountIsApproximate')
                   for p in prices.values())
            or money(review['fields'].get('amount')) != ('CNY',sum(p['amountFen'] for p in prices.values()))):
        raise ValueError('Incomplete archived transfer evidence: '+pin['id'])


def check_issuer_correction(review, originals):
    """Keep the second source's provenance without adding the deal to its issuer."""
    pins = review['reports']
    issuers = review.get('issuers')
    if (len(pins) != 2 or 'misfiledOwner' in pins[0]
            or not pins[1].get('misfiledOwner') or pins[1]['misfiledOwner'] == review['owner']
            or issuers != [row.get('company_name') for row in originals]
            or not all(issuers) or len(set(issuers)) != 2
            or len({urlsplit(s).hostname for s in review['sources'] if urlsplit(s).hostname}) < 2
            or set(review['fields']) - {'round'}
            or any(review.get(k) for k in ('allocations','extendAllocation','add','resolveTransfer','evidenceOnly'))
            or any(p.get('amount') or p.get('contribution') or p.get('side')
                   for r in originals for p in json.loads(r['investors_json']))
            or not set(pins[0]['investors']).intersection(pins[1]['investors'])):
        raise ValueError('Unverified issuer correction: '+pins[0]['id'])
    a,b = [p['signature'] for p in pins]
    aliases = review.get('aliases', {})
    if (abs((date.fromisoformat(a[0])-date.fromisoformat(b[0])).days) > 1
            or not a[2] or (b[2] and a[2].replace('人民币','元') != b[2].replace('人民币','元'))
            or not set(aliases) <= set(pins[1]['investors']) - set(pins[0]['investors'])
            or any(aliases.get(n,n) not in pins[0]['investors'] for n in pins[1]['investors'])):
        raise ValueError('Conflicting issuer evidence: '+pins[1]['id'])


def project_reviews(active, reviews):
    """Apply only reviewed IDs. Never equate institutions or issuers across events."""
    if not reviews:
        return {}
    lookup = {stable_id('event',key):key for key in active}
    used, changes, redirects = set(), {}, {}
    for review in reviews:
        ids = [p['id'] for p in review['reports']]
        first = ids[0]
        owner = review['owner']
        sources = review['sources']
        if (not sources or not all(s.startswith('https://') for s in sources)
                or not review['reason'] or used.intersection(ids) or len(ids) != len(set(ids))
                or set(review['fields']) - {'round','amount'}):
            raise ValueError('Malformed financing review: '+first)
        used.update(ids)
        if not any(i in lookup for i in ids):
            continue
        if not all(i in lookup for i in ids):
            raise ValueError('Missing financing disclosure: '+first)
        primary = active[lookup[first]]
        prior = primary.get('identityDecision', {})
        transfer = review.get('resolveTransfer')
        if transfer:
            if not prior or len(ids) != 1 or review.get('extendAllocation'):
                raise ValueError('Missing single transfer archive: '+first)
        elif bool(prior) != bool(review.get('extendAllocation')) or (prior and not prior.get('allocation')):
            raise ValueError('Overlapping financing decision: '+first)
        originals, names = [], set()
        for pin in review['reports']:
            row = active[lookup[pin['id']]]
            if row is primary and prior:
                row, = primary['observations']
            actors = json.loads(row['investors_json'] or '[]')
            raw_names = [p['name'] for p in actors]
            if (row.get('identityDecision') or row.get('observations')
                    or stable_id('company',row['company_id'] or row['event_id']) != pin.get('misfiledOwner',owner)
                    or [row[k] or '' for k in ('date','round','amount')] != pin['signature']
                    or sorted(raw_names) != sorted(pin['investors'])):
                raise ValueError('Financing review input changed: '+pin['id'])
            names.update(raw_names)
            originals.append(row)
        if 'issuers' in review or any('misfiledOwner' in pin for pin in review['reports']):
            check_issuer_correction(review, originals)
        excluded = review.get('evidenceOnly', {})
        aliases = review.get('aliases', {})
        if (not set(excluded) <= names or not set(aliases) <= names
                or set(excluded).intersection(aliases)
                or not set(aliases.values()) <= {public_participant({'name':n}).name for n in names}
                or any(v['name'] in excluded and v.get('contribution')
                       for r in originals for v in json.loads(r['investors_json'] or '[]'))):
            raise ValueError('Unsupported participant decision: '+first)
        urls = list(dict.fromkeys([*sources, *source_urls(primary),
                                   *(u for r in originals for u in source_urls(r))]))
        prices = dict(prior.get('allocation', {}))
        added = review.get('add', [])
        if set(added) & names or len(set(added)) != len(added) or prior and added and not transfer:
            raise ValueError('Duplicate reviewed participant: '+first)
        for n, price in review.get('allocations', {}).items():
            if n not in names.union(added) or n in prices or contribution(price,sources) != price:
                raise ValueError('Unverified participant amount: '+first)
            prices[n] = price
        if transfer:
            check_transfer_context(review, prior, names, prices)
        if 'secondaryFen' in review:
            # Both reports quote the gross deal. Only the primary tranche raises capital.
            secondary = review['secondaryFen']
            primary_price = money(review['fields'].get('amount'))
            if (type(secondary) is not int or secondary <= 0 or not primary_price
                    or primary_price[0] != 'CNY' or prior or len(set(sources)) < 2
                    or any(money(pin['signature'][2]) != ('CNY', primary_price[1] + secondary)
                           for pin in review['reports'])
                    or set(prices) - set(review['verifiedInvestors'])
                    or any('amountFen' not in p or p.get('amountIsApproximate')
                           or p['basis'] != '认购金额' for p in prices.values())
                    or sum(p['amountFen'] for p in prices.values()) > primary_price[1]):
                raise ValueError('Inconsistent primary and secondary consideration: '+first)
        # A complete buyer list can contain both names in the archive and newly
        # identified parties. Partial disclosures never authorize a round total.
        if 'reconciledBasis' in review:
            stage = review['fields'].get('round', review['reports'][0]['signature'][1])
            total = review['fields'].get('amount', review['reports'][0]['signature'][2])
            basis = review['reconciledBasis']
            verified = review['verifiedInvestors']
            if (prior or not prices or review.get('secondaryFen') or review.get('fullAllocation')
                    or (stage in OUT_OF_FINANCING and stage != '股权转让')
                    or basis != ('转让对价' if stage == '股权转让' else '认购金额')
                    or len(verified) != len(prices) or set(verified) != set(prices)
                    or any(p['basis'] != basis or p.get('amountIsApproximate') or 'amountFen' not in p
                           for p in prices.values())
                    or money(total) != ('CNY', sum(p['amountFen'] for p in prices.values()))):
                raise ValueError('Unreconciled transaction amount: '+first)
        if review.get('fullAllocation'):
            total = review['fields'].get('amount', review['reports'][0]['signature'][2])
            if (prior or not prices or set(prices) != set(added)
                    or not set(prices) <= set(review['verifiedInvestors'])
                    or len({p['basis'] for p in prices.values()}) != 1
                    or any('amountFen' not in p or p.get('amountIsApproximate')
                           or p['basis'] not in ('认购金额','实际出资') for p in prices.values())
                    or money(total) != ('CNY',sum(p['amountFen'] for p in prices.values()))):
                raise ValueError('Inconsistent full subscription amount: '+first)
        rule = {**prior, 'scopeReviewed':True, 'reason':review['reason'], 'sources':sources,
                'fields':{**prior.get('fields',{}), **review['fields']},
                'archiveOwners':{p['id']:p.get('misfiledOwner',owner) for p in review['reports']},
                'localAliases':aliases,
                'allocation':prices, 'contextOnly':excluded}
        if review.get('add'):
            rule['additionalParticipants'] = [dict(name=n,source=sources[0]) for n in review['add']]
        changes[lookup[first]] = dict(primary,identityDecision=rule,observations=originals,
                                      sources_json=json.dumps(urls,ensure_ascii=False))
        redirects.update({k:first for k in ids[1:]})
    for k in redirects:
        del active[lookup[k]]
    active.update(changes)
    return redirects


# Exact amounts only. Do not compare estimates, valuations or currencies by magnitude.
def money(value):
    if not isinstance(value,str):
        return None
    text = (value or '').replace(',', '').replace('，','').replace(' ','')
    m = re.fullmatch(r'(人民币|USD|\$|CNY|RMB)?(\d+(?:\.\d+)?)(亿|万)?(元人民币|人民币|元|美元|美金|USD|CNY|RMB)?',text)
    if not m or not (m[1] or m[4]):
        return None
    def currency(unit):
        return 'USD' if unit in ('USD','$','美元','美金') else 'CNY'
    if m[1] and m[4] and currency(m[1])!=currency(m[4]):
        return None
    cents = Decimal(m[2])*{None:100,'万':10**6,'亿':10**10}[m[3]]
    if cents > 0 and cents == int(cents):
        return currency(m[1] or m[4]),int(cents)


def signals(deal):
    """Screen, never merge. Multiple names may identify one manager and fund."""
    price = money(deal.get('amount'))
    alloc = deal.get('partyAllocations', [])
    if deal.get('allocationConflicts'):
        yield 'conflicting_price'
    if any(p['basis']=='转让对价' for p in alloc):
        yield 'transfer_price'
    label = deal['stage'] or ''
    note = deal.get('dateKind') or ''
    if re.search('股份减持|出售股份|老股转让|股份转让|股权转让',label):
        yield 'secondary_sale'
    if re.search('老股(?!东)|受让|股权转让|股份转让',note+label) and price:
        yield 'possible_secondary'
    if price and re.search('单户|单家|单方|整轮.{0,15}未列|累计|多轮合计',note):
        yield 'amount_scope'
    if price and len(deal['investors'])>1:
        field = 'amountFen' if price[0]=='CNY' else 'amountUsdCents'
        values = [a[field] for a in alloc if field in a and not a.get('amountIsApproximate')]
        if price[1] in values or any(money(x.get('amount'))==price for x in deal.get('participation', [])):
            yield 'single_party_total'
        if sum(values)>price[1]:
            yield 'allocations_exceed_total'
    if any(x.get('name') is None and x.get('rawName') for x in deal.get('participation', [])) and not deal['investors']:
        yield 'unresolved_participant'


def nearby(items):
    groups = defaultdict(list)
    for key,company,day,stage,amount,actors,issuer,listed in items:
        try:
            ordinal = date.fromisoformat(day).toordinal()
        except (ValueError,TypeError):
            continue
        item = (ordinal,key,stage,amount,set(actors),issuer,listed)
        groups['id:'+issuer].append(item)
        if company and len(company)>1:
            groups['name:'+company.casefold().strip()].append(item)
    for group in groups.values():
        group.sort()
        for end,b in enumerate(group):
            for i in range(end-1,-1,-1):
                a = group[i]
                gap = b[0]-a[0]
                if gap>90:
                    break
                if not (a[6] or b[6]):
                    continue
                common = a[4] & b[4]
                equal = (a[3] and a[3]==b[3] and re.search(r'\d|千万|百万|数亿',a[3]))
                if not equal and a[3] and b[3]:
                    equal = money(a[3]) and money(a[3])==money(b[3])
                if a[5]!=b[5] and not common:
                    continue
                if a[6]!=b[6]:
                    if '股权转让' in (a[2],b[2]) and (equal or gap<=7 and common):
                        yield 'overlapping_sale',a[1],b[1]
                elif equal and (common or gap<=7):
                    yield ('round_conflict' if a[2]!=b[2] else 'repeat_amount'),a[1],b[1]
                elif gap<=7 and common:
                    yield ('round_conflict' if a[2]!=b[2] else 'repeat_investor'),a[1],b[1]
                elif not gap and a[2]==b[2] and a[4] and b[4]:
                    yield 'investor_conflict',a[1],b[1]


def audit(root, rules):
    """Stream the final Pages shards. Keep ambiguous pairs out of the blocking checks."""
    from functools import lru_cache
    def read(name):
        return json.loads((root/(name+'.json')).read_bytes())
    @lru_cache(maxsize=12)
    def shard(name):
        return read(name)
    def record(kind,key):
        return shard(kind+'-'+key[:2]).get(key,{})
    index, findings, errors, items = {},set(),set(),[]
    def problem(code,*ids):
        errors.add((code,*ids))
    for year in read('manifest')['years']:
        for r in read('search-'+year):
            if r[0] in index:
                problem('duplicate_index',r[0])
            index[r[0]]=r
    reviews = rules.get('scopeReviews',[])
    expected = {r['reports'][0]['id'] for r in reviews}
    seen, pending, checked = set(),set(),0
    for path in sorted(root.glob('deal-??.json')):
        for key,d in json.loads(path.read_bytes()).items():
            if d.get('redirect'):
                if key in index:
                    problem('redirect_indexed',key)
                continue
            if d['key']!=key or key[:2]!=path.stem[-2:]:
                problem('misplaced_deal',key)
            listed = key in index
            if listed == (d['stage'] in OUT_OF_FINANCING):
                problem('wrong_scope',key)
            items.append((key,d['company'],d['day'],d['stage'],d['amount'],d['investors'],d['companyHref'],listed))
            if key in expected:
                seen.add(key)
            if not listed:
                continue
            checked+=1
            r=index[key]
            combined = not r[6] and re.search(r'合计|累计|首批交割|首次交割|首关',d['amount'] or '')
            if ([r[3],r[5],r[7],r[11]]!=[d['day'],d['stage'],d['investors'],d['companyHref']]
                    or [v[0] for v in d['parties']]!=r[7]
                    or (r[6] or '')!=(d['amount'] or '') and not combined):
                problem('index_fields',key)
            if key not in expected:
                for code in signals(d):
                    findings.add((code,key))
                if d['stage'] in ('股份减持','老股转让','股份转让','出售股份'):
                    problem('secondary_indexed',key)
                allocations=d.get('partyAllocations', [])
                if (allocations and all(p['basis']=='转让对价' and not p.get('amountIsApproximate')
                                        and 'amountFen' in p for p in allocations)
                        and money(d['amount'])==('CNY',sum(p['amountFen'] for p in allocations))
                        and not re.search('混合|新老股|含老股|新股与老股',d['stage'] or '')):
                    problem('transfer_as_funding',key)
    if checked!=len(index):
        problem('incomplete_index')
    for code,a,b in nearby(items):
        if not (a in expected and b in expected):
            findings.add((code,*sorted((a,b))))
    identity=read('identity')
    for spec in reviews:
        key = spec['reports'][0]['id']
        if key not in seen:
            problem('review_missing',key)
            continue
        deal=record('deal',key)
        original_owner=spec['owner']
        owner=spec.get('publishedOwner',original_owner)
        if owner!=original_owner and (
                identity.get('company',{}).get(original_owner)!=owner
                or record('company',original_owner).get('redirect')!=owner):
            problem('review_issuer_redirect',key,original_owner)
        targets=['deal.html?id='+p['id'] for p in spec['reports']]
        co='company.html?id='+owner
        expected_fields=list(spec['reports'][0]['signature'])
        for i,field in [(1,'round'),(2,'amount')]:
            if field in spec['fields']:
                expected_fields[i]=spec['fields'][field]
        names=spec['verifiedInvestors']
        if ((not spec.get('extendAllocation') and [deal['day'],deal['stage'],deal['amount']]!=expected_fields)
                or deal['companyHref']!=co or deal['href']!=targets[0] or deal['investors']!=names
                or deal['parties']!=[[n,'institution.html?id='+stable_id('institution',n)] for n in names]
                or not set(spec['sources'])<=set(deal['sources'])
                or len(deal.get('observations',[]))!=len(targets)
                or deal.get('identityDecision',{}).get('reason')!=spec['reason']):
            problem('review_fields',key)
        for i,(rep,pin) in enumerate(zip(deal.get('observations',[]),spec['reports'])):
            old=pin['id']
            raw=rep['raw']
            actors=[p['rawName'] for p in deal.get('participation', []) if p.get('observationId')==old]
            if (rep.get('companyId')!=pin.get('misfiledOwner',original_owner) or rep['id']!=old or sorted(actors)!=sorted(pin['investors'])
                    or [raw.get(f) or '' for f in ('date','round','amount')]!=pin['signature']
                    or i and (old in index or identity['deal'].get(old)!=key or record('deal',old).get('redirect')!=key)):
                problem('original_disclosure',old)
            if 'issuers' in spec and raw.get('company_name')!=spec['issuers'][i]:
                problem('original_issuer',old)
            if other := pin.get('misfiledOwner'):
                entity=record('company',other)
                if (not entity.get('events') or entity.get('redirect') or other in identity['company']
                        or any(e[0] in targets for e in entity['events'])
                        or entity.get('name') in [deal['company'],*deal.get('aliases',[])]
                        or spec['issuers'][i] in deal.get('aliases',[])):
                    problem('misfiled_issuer',old)
        signature=[deal['day'],deal['stage'],deal['amount']]
        if [e[:6] for e in record('company',owner)['events'] if e[0] in targets]!=[
                [targets[0],*signature,deal['parties'],deal['sources']]]:
            problem('company_timeline',key)
        for n in set(names)|set(spec.get('evidenceOnly',{})):
            inst=stable_id('institution',n)
            back=[e for e in record('institution',inst).get('events',[]) if e[0] in targets]
            if ([[e[0],*e[2:5],e[7]] for e in back] != ([[targets[0],*signature,co]] if n in names else [])):
                problem('institution_timeline',key,inst)
        if sorted((v['institutionId'],v['basis'],v.get('amountFen')) for v in deal.get('partyAllocations',[]))!=sorted(
                tuple(v) for v in spec.get('prices',[])):
            problem('price_assignment',key)
    issuer_report = {}
    if rules.get('version', 0) >= 20:
        import issuer_review
        issuer_report, problems = issuer_review.audit(root, index, identity, record, issuer_review.reviews())
        errors.update(problems)
    for finding in findings:
        pending.update(finding[1:])
    return dict(issuerAudit=issuer_report,indexed=len(index),deals=len(items),reviewed=len(seen),errors=sorted(errors),
                candidates=sorted(findings),candidateEvents=len(pending),
                counts=dict(sorted(Counter(f[0] for f in findings).items())))
