"""Discover disclosure leads only. No credentials, publication or production SQL."""
from collections import defaultdict,Counter
from datetime import datetime,timezone,timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
import io,json,re,sys,subprocess
from bs4 import BeautifulSoup
from history_queue import save,load
from frontier import links

PE='https://m.pedaily.cn'
CN='https://www.cninfo.com.cn/new/fulltextSearch/full?'
PDF='https://static.cninfo.com.cn/'
LEGAL=r'[\u4e00-\u9fffA-Za-z0-9（）·]{3,65}(?:公司|合伙企业（有限合伙）|中心（有限合伙）)'
FUND=r'[\u4e00-\u9fffA-Za-z0-9（）·]{2,58}(?:合伙企业|中心)（有限合伙）'

def get(url):
    with urlopen(url,timeout=12) as r:
        if not r.url.startswith(url.split('/',3)[0]+'//'+url.split('/')[2]+'/'):raise ValueError('redirect')
        data=r.read(10000001)
        if len(data)>10000000:raise ValueError('size')
        return data

def exact_index(funds):
    index=defaultdict(set)
    reverse=defaultdict(set)
    for f in funds:
        index[f['fundName']].add(f['fundId'])
        index[f['managerName']].add(f['managerId'])
        for lp in f['partners']:
            name=lp['name']
            if lp.get('existingInstitution'):index[name].add(lp['existingInstitution'])
            if re.fullmatch(LEGAL,name):reverse[name].add(f['fundId'])
    return index,reverse

def flash(html):
    rows={}
    for li in BeautifulSoup(html,'html.parser').select('li[data-time][data-url][data-id]'):
        key=li['data-id']
        if not key.isdigit() or li['data-url']!='/first/'+key+'.shtml':continue
        title=li.get('data-title','')
        text=li.select_one('.desc .txt')
        if not title or not text:continue
        body=text.get_text(strip=True)
        if not re.search('融资|创投|出资|投资|基金|增资|合伙人|领投',title+body):continue
        rows[key]=dict(date=li['data-time'],title=title,source=PE+li['data-url'],excerpt=body,
                       companies=[u for k,_,_,u in links(li,PE) if k=='company' and u.startswith(PE+'/vc/company/')])
    return rows

def parse(text):
    lines=[re.sub(r'\s+','',l).replace('(','（').replace(')','）') for l in text.splitlines() if l.strip()]
    def pick(label,pat):
        return sorted({m[1] for l in lines if (m:=re.match(label+'[：:]?('+pat+')',l))})
    funds=pick('(?:企业名称|合伙企业名称|私募基金名称|基金名称|合伙企业的名称)',FUND)
    managers=pick('(?:私募基金管理人名称|基金管理人名称|基金管理人：|管理人名称)',LEGAL)
    gps=pick('执行事务合伙人',LEGAL)
    base=dict(funds=funds,managers=managers,gps=gps,partners=[],status='review')
    if len(funds)!=1:return base
    if re.search('暂定名|拟设立|尚未完成备案|拟参与设立',''.join(lines)):
        return base|dict(status='proposed-or-unclear')
    heads=[i for i,l in enumerate(lines) if '合伙人名称' in l and '认缴出资额' in l and '认缴出资比例' in l]
    if len(heads)!=1:return base
    i=heads[0]+1
    header=lines[i-1]
    if i<len(lines) and lines[i] in ('（万元）（%）','（万元）（％）'):i+=1
    elif not re.search('认缴出资额（万元）认缴出资比例（[%％]）$',header):return base
    participants=[]
    while i<len(lines):
        l=lines[i].removesuffix('%').removesuffix('％')
        total=re.fullmatch(r'合计([\d,.]+?)100(?:\.0+)?',l)
        if total:break
        raw=re.fullmatch(r'(.+?)(普通合伙人|有限合伙人)([\d,]+)([0-9]{1,2}\.\d{2})',l)
        if not raw:return base
        name=raw[1]
        if name.endswith('（有限') and i+1<len(lines) and lines[i+1]=='合伙）':
            name+='合伙）'
            i+=1
        # Numeric columns can touch. Reconstruct only against a unique total below.
        participants.append((name,raw[2],l.split(raw[2])[-1]))
        i+=1
    else:return base
    if not participants or len(set(x[0] for x in participants))!=len(participants):return base
    amount=Decimal(total[1].replace(',',''))
    if amount<=0:return base
    rows=[]
    for name,role,number in participants:
        options=[]
        for n in (4,5):
            a,b=number[:-n],number[-n:]
            if not re.fullmatch(r'(?:[1-9]\d{0,2}(?:,\d{3})+|[1-9]\d*)',a) or not re.fullmatch(r'(?:0|[1-9]\d?)\.\d\d',b):continue
            value=int(a.replace(',',''))
            if abs(value*100/amount-Decimal(b))<Decimal('0.01'):options.append((value,b))
        if len(options)!=1:return base
        value,b=options[0]
        rows.append(dict(name=name,role=role,committedCny=value*10000,percent=b,roundingDifference=abs(value*100/amount-Decimal(b))>Decimal('0.005')))
    if sum(r['committedCny'] for r in rows)!=amount*10000:return base
    return base|dict(status='balanced-table',currentTable=any('截至本公告披露日' in l and '合伙人出资比例' in l for l in lines[max(0,heads[0]-3):heads[0]]) and any('已完成工商' in l for l in lines),partners=[r for r in rows if re.fullmatch(LEGAL,r['name'])],
                     roundingRows=sum(r['roundingDifference'] for r in rows),otherRows=sum(not re.fullmatch(LEGAL,r['name']) for r in rows))

def search(term,page=1):
    data=json.loads(get(CN+urlencode(dict(searchkey=term,pageNum=page,pageSize=20))))
    if data.get('totalAnnouncement')==0:return
    if not isinstance(data.get('announcements'),list):raise ValueError('search response')
    for a in data['announcements']:
        path=a.get('adjunctUrl') or ''
        if not re.fullmatch(r'finalpage/\d{4}-\d\d-\d\d/\d+\.pdf',path,re.I):continue
        title=re.sub('<[^>]+>','',a['announcementTitle'])
        if not re.search('ETF|REIT|证券投资基金|公募基金',title,re.I) and re.search('合伙企业|创投基金|投资基金|产业基金|投资机构|合伙人',title):
            yield path,dict(title=title,source=PDF+path,date=path.split('/')[1])

def pdf(data):
    if not data.startswith(b'%PDF'):raise ValueError('PDF')
    script="""import io,sys,resource
resource.setrlimit(resource.RLIMIT_CPU,(12,12))
from pypdf import PdfReader
r=PdfReader(io.BytesIO(sys.stdin.buffer.read()))
if len(r.pages)>35:raise ValueError('long document')
for p in r.pages:print(p.extract_text(extraction_mode='layout'))
"""
    result=subprocess.run([sys.executable,'-I','-c',script],input=data,capture_output=True,timeout=18,check=True)
    return parse(result.stdout.decode())

def run(queue,now):
    root=queue/'preparation'
    target=root/'capital-scan.json'
    state=load(target) if target.exists() else dict(news={},docs={},queries={},companies={},errors={})
    if state.get('hour')==now:return
    profiles=root/'investor-profiles.json'
    actors=load(profiles) if profiles.exists() else {}
    index,reverse=exact_index(load(Path('institution-fund-lps.json')))
    errors={}
    def attempt(label,fn):
        try:return fn()
        except (ValueError,KeyError,OSError,subprocess.SubprocessError,ArithmeticError) as e:
            errors[label]=type(e).__name__
    import update
    ledger=load(Path('ledger.json'))
    known={url for e in ledger['events'] for url in e['sources']}
    cv=attempt('chinaventure',lambda:update.ROW.findall(get(update.BASE+'/flash/list.html').decode()))
    if not cv:errors['chinaventure']='empty or unavailable'
    gaps=state.setdefault('cvCheck',{})
    for path,day,title,desc in cv or []:
        url=update.BASE+path
        if url not in known:
            gaps[url]=dict(day=day,title=update.clean(title),excerpt=update.clean(desc),
                           reason='awaiting ledger or review' if update.COMPANY.search(title) and re.search('融资|投资',title) else 'title filter')
    state['cvCheck']={k:v for k,v in gaps.items() if k not in known}
    print('ChinaVenture front page',len(cv or []),'unmatched links including backlog',len(state['cvCheck']),flush=True)
    news=attempt('pedaily',lambda:flash(get(PE+'/first')))
    if not news:errors['pedaily']='empty or unavailable'
    old=len(state['news'])
    state['news'].update(news or {})
    from backscan import pages,reconcile
    from cloud_prepare import live
    if news:pages(state,get,flash,PE,errors)
    reconcile(state,live,errors)
    docs=state['docs']
    names=set(reverse)
    names.update(f['managerName'] for f in load(Path('institution-fund-lps.json')) if re.fullmatch(LEGAL,f['managerName']))
    for d in docs.values():
        for name in [*d.get('funds',[]),*d.get('managers',[]),*d.get('gps',[]),*[x['name'] for x in d.get('partners',[])]]:
            if re.fullmatch(LEGAL,name):names.add(name)
    new_names=names-set(reverse)
    fresh={x['name'] for d in docs.values() for x in d.get('partners',[])}
    order=sorted(names,key=lambda n:(state['queries'].get(n,''),n not in fresh,n not in reverse,-len(reverse.get(n,())),n))
    order=order[:3]+sorted(new_names,key=lambda n:(state['queries'].get(n,''),n))[:1]
    cursors=state.setdefault('announcementPages',{})
    terms=['合伙企业','创业投资基金']
    for term in dict.fromkeys([*terms,*order]):
        results=attempt(term,lambda:list(search(term)))
        if results is None:
            state['queries'][term]=now
            continue
        if term in terms:
            p=cursors.get(term,2)
            older=attempt(term+' archive',lambda:list(search(term,p)))
            if older is not None:
                results+=older
                cursors[term]=p+1
        for path,meta in results:
            d=docs.setdefault(path,meta|dict(terms=[]))
            if term not in d['terms']:d['terms'].append(term)
        state['queries'][term]=now
    waiting=sorted((k for k,d in docs.items() if 'status' not in d and d.get('tries',0)<3),
                   key=lambda k:(docs[k].get('tries',0),-int(k.split('/')[1].replace('-','')),-int(k.split('/')[-1].split('.')[0])))
    from concurrent.futures import ThreadPoolExecutor
    def parse_document(path):
        d=docs[path]
        data=attempt(path,lambda:get(PDF+path))
        result=attempt(path,lambda:pdf(data)) if data else None
        if result is None:
            d['tries']=d.get('tries',0)+1
            if d['tries']==3:d['status']='manual-pdf'
            return
        d.update(result,sha256=sha256(data).hexdigest())
        labels=set(d['funds']+d['managers']+d['gps']+[p['name'] for p in d['partners']])
        d['priorIds']={n:sorted(index[n]) for n in labels if index.get(n)}
    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(parse_document,dict.fromkeys(waiting[:12]+waiting[-6:])))
    before=len(actors)
    companies={u for row in state['news'].values() for u in row['companies'] if re.fullmatch(r'https://m\.pedaily\.cn/vc/company/\d+\.html',u)}
    attempts=state.setdefault('companyChecks',{})
    latest={u:k for k in sorted(state['news'],key=int) for u in state['news'][k]['companies']}
    for url in sorted(companies-state['companies'].keys(),key=lambda u:(attempts.get(u,''),-int(latest[u])))[:14]:
        attempts[url]=now
        soup=attempt(url,lambda:BeautifulSoup(get(url),'html.parser'))
        if not soup:continue
        if '403 Forbidden' in soup.get_text():
            errors[url]='access denied'
            continue
        found={}
        for block in soup.select('dl[data-id] .vc, .financing-history .introduce .group'):
            for k,num,name,_ in links(block,url):
                if k=='vc' and name:found['pedaily:'+num]=name
        for key,name in found.items():
            actors.setdefault(key,dict(name=name,generation=1))
            if (actors[key]['name']==name and actors[key].get('status')!='identity-review'
                    and state.get('matches',{}).get(latest[url],{}).get('status')=='check-gap'):
                actors[key]['next']=''
        if found:state['companies'][url]=sorted(found)
        else:errors[url]='no investor links'
    graph={}
    for path,d in docs.items():
        if not d.get('funds'):continue
        for label in d['funds']+d['managers']+d['gps']+[x['name'] for x in d['partners']]:
            node=graph.setdefault(label,dict(priorFunds=sorted(reverse.get(label,())),documents=[],profiles=[]))
            if path not in node['documents']:node['documents'].append(path)
    for key,item in actors.items():
        if item['name'] in graph:graph[item['name']]['profiles'].append(key)
    state.update(hour=now,errors=errors,byName=graph)
    save(target,state)
    if len(actors)>before:save(profiles,actors)
    print('Capital scan',len(reverse),'indexed LP names',len(state['news'])-old,'new flashes',len(actors)-before,'new profiles',len(docs),'documents',Counter(d.get('status','pending') for d in docs.values()),len(errors),'errors',flush=True)
    if errors:print('::warning::Partial source coverage. See preparation/capital-scan.json')

if __name__=='__main__':
    run(Path(sys.argv[1]),datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m-%dT%H'))
