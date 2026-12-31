"""Offline only. Project reviewed JSONL originals into proposed public pins.

Call review_delta first, then check each unique proposal. Never publish, edit
the review ledger, fetch a URL or accept a cache path outside the review root.
"""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import re
from urllib.parse import urlsplit

from profile_increment import review_delta


def require(value, reason):
    if not value:
        raise ValueError(reason)


def digest(data):
    return sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def original(item, root, owners, tickers):
    from company_enrichment import LEGAL, clean
    proof, = [p for p in item['evidence'] if p['role']!='identity']
    identity = [p for p in item['evidence'] if p['role']=='identity']
    require(len(identity)<=1 and (not identity or proof['role']=='disclosure'), 'scope')
    legal = item['legal']
    key = item['id']
    title, url = proof['quote'], proof['url']
    parsed = urlsplit(url)
    require(LEGAL.fullmatch(legal) and item['proposal'] == dict(title=title, url=url)
            and clean(title, True) and parsed.scheme == 'https' and parsed.hostname
            and not parsed.username and not parsed.password and parsed.port in (None,443)
            and not parsed.fragment and not re.search(r'[\\\s]',url), 'proposal')
    path = Path(proof['cache']).resolve(strict=True)
    require(path.is_relative_to(Path(root).resolve(strict=True)) and path.is_file()
            and path.name == digest(url) and path.stat().st_size <= 80000000, 'cache')
    data = path.read_bytes()
    role = proof['role']
    if role == 'filing':
        import pypdf
        require(parsed.netloc == 'disc.static.szse.cn' and digest(data) == proof['sha256']
                and proof.get('rawHash',proof['sha256']) == proof['sha256']
                and proof['issuer'] == legal and type(proof['page']) is int
                and proof['page'] > 0, 'filing')
        pdf = pypdf.PdfReader(path)
        def text(i):
            return ''.join(pdf.pages[i].extract_text().split())
        header = ''.join(text(i) for i in range(min(12,len(pdf.pages))))
        page = text(proof['page']-1)
        code = proof['symbol']
        require(legal in header and re.search(r'20\d\d年年度报告全文',header)
                and set(re.findall(r'(?:股票代码|证券代码)[:：]?([03]\d{5})(?!\d)',header)) == {code}
                and tickers.get(key,code) == code
                and not any(v == code and k != key for k,v in tickers.items())
                and digest(page) == proof['textSha256'] and title in page, 'issuer')
        extra = dict(originalPage=proof['page'], originalTicker=code)
    else:
        from bs4 import BeautifulSoup
        require(digest(data) == proof['rawHash'], 'raw')
        if proof.get('encoding'):
            require(proof['encoding'].lower() in ('utf-8','gb18030'), 'encoding')
            decoded = data.decode(proof['encoding'])
            require(decoded.encode(proof['encoding']) == data, 'encoding')
            data = decoded
        body = BeautifulSoup(data,'html.parser').get_text(' ',strip=True)
        pos = proof['offset']
        require(digest(body)==proof['sha256'] and type(pos) is int and pos >= 0
                and body.startswith(title,pos), 'literal')
        if role == 'disclosure':
            require(parsed.netloc=='paper.cnstock.com' and parsed.path.startswith('/html/')
                    and proof['issuer']==legal and proof['heading'] in ''.join(body.split())
                    and re.fullmatch(re.escape(legal)+r'20\d\d年年度报告摘要',proof['heading']), 'heading')
        else:
            require(role=='official' and owners.get(key)==url and list(owners.values()).count(url)==1
                    and legal in body, 'owner')
        extra = dict(originalOffset=pos, rawHash=proof['rawHash'])
        if identity:
            check = identity[0]
            require(all(check.get(k)==proof[k] for k in ('url','cache','rawHash','sha256'))
                    and type(check['offset']) is int and check['offset']>=0
                    and check['quote']==legal and body.startswith(legal,check['offset']), 'identity')
            extra = dict(support=[{k:p[k] for k in ('role','url','sha256')} for p in (proof,check)])
    return dict(legal=legal,title=title,url=url,hash=digest(title),originalHash=proof['sha256'],**extra)


def screen(items, receipt, rows, prior, state, profiles, root, rules, approved=(), receipts=None, held=()):
    """All rows are from one checked release. Return local proposals only."""
    import company_enrichment as ce
    from history_queue import digest as token
    run = receipt['run']
    require(run.isdigit() and rows.keys()==receipt['rows'].keys() and rules, 'snapshot')
    counts = Counter(ce.normalized_name(r.get('registeredName') or r['name']) for r in rows.values())
    tasks = state['companies']
    blocked = set(held) | set(state.get('primaryReviewPending',())) | set(state.get('deferredPublication',{}))
    contexts = {}
    for item in items:
        k = item['id']
        row, task = rows[k], tasks[k]
        legal = row.get('registeredName') or row['name']
        if (str(item.get('baseline',run)) != run or item.get('name',row['name']) != row['name']
                or counts[ce.normalized_name(legal)] != 1 or task.get('profileHolds')
                or task.get('quarantinedClassifications') or profiles.get(k,{}).get('legal',legal)!=legal
                or any(obj.get(f) for obj in (row,task,task['company'],task.get('result') or {},
                          row.get('classification') or {}) for f in
                          ('identityWarning','redirect','legalCandidates','identityCandidates','namesakes'))):
            blocked.add(k)
        contexts[k] = dict(legal=legal,rules=rules,dependencies=token([task,profiles.get(k)]),
                           published=token([row,prior.get(k),receipt['websites'].get(k)]))
    report = review_delta(items,receipt['rows'],contexts,receipts or {},blocked)
    pins = {}
    for review,item in report.pop('review',[]):
        k = item['id']
        if item['field']!='business' or prior.get(k) or k in ce.public_statements() or receipt['rows'][k][2]==3:
            report.setdefault('separate',[]).append((k,item['field']))
            continue
        try:
            pin = original(item,root,receipt['websites'],state['sourceDirectory']['tickers'])
            pin['name'] = rows[k]['name']
            require(ce._check_statement(k,rows[k],tasks[k],profiles.get(k),pin), 'binding')
        except (KeyError,TypeError,ValueError,OSError,IndexError) as exc:
            report.setdefault('recheck',[]).append((k,type(exc).__name__))
            continue
        if review in approved:
            pins[k] = pin
        else:
            report.setdefault('pending',[]).append((k,review))
    return report,pins


def render_delta(pins, paths):
    """Return an additive review diff. No writes, no workflow dispatch."""
    import difflib
    import json
    import company_enrichment as ce
    import directory_paths as dp
    import profile_subsectors as ps
    from unittest.mock import patch

    def diff(name, new):
        path = Path(__file__).with_name(name)
        old = path.read_text()
        return ''.join(difflib.unified_diff(old.splitlines(True), new.splitlines(True),
                                            'a/'+name,'b/'+name))

    result = ''
    if paths:
        name = 'directory-path-reviews.json'
        table = json.loads(Path(__file__).with_name(name).read_bytes())
        require(not dp.reviews().keys() & paths.keys(), 'path overwrite')
        for k,(record,d) in paths.items():
            brand, group, leaf, code, proof = record
            require((group,leaf)==(d['group'],d['direction']) and leaf in d['headline']
                    and proof==dp.binding(k,brand,d['root'],d['raw'],d['legal'],d['url'],
                                          d['hash'],d['headline'],group,leaf,code),'path')
            table[k]=record
        with patch.object(dp,'reviews',return_value=dp.reviews()|table):
            for k,(_,d) in paths.items():
                ps.validate(d,k)
        result += diff(name,json.dumps(table,ensure_ascii=False,indent=1,sort_keys=True)+'\n')
    if pins:
        name = 'issuer-business-reviews.json'
        src = 'company_enrichment.py'
        old = ce.public_statements()
        require(not old.keys() & pins.keys(), 'statement overwrite')
        for key,pin in pins.items():
            require(re.fullmatch('[a-f0-9]{24}',key) and digest(pin['title'])==pin['hash']
                    and set(pin) <= {'title','url','name','legal','hash','originalHash','rawHash',
                                     'originalPage','originalTicker','originalOffset','support'}
                    and all(set(x)=={'role','url','sha256'} for x in pin.get('support',[])), 'pin')
        def checksum(t):
            return digest(json.dumps(t,sort_keys=True,ensure_ascii=False))
        head, tail = Path(__file__).with_name(name).read_text().split('\n',1)
        body = ''.join(f'  "{k}": '+json.dumps(pin,ensure_ascii=False)+',\n'
                       for k,pin in sorted(pins.items()))
        amended = head+'\n'+body+tail
        require(json.loads(amended)['publicStatements']==old|pins, 'table')
        source = Path(__file__).with_name(src).read_text()
        require(source.count(checksum(old))==1,'checksum')
        result += diff(name,amended)+diff(src,source.replace(checksum(old),checksum(old|pins)))
    return result
