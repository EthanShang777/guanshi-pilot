"""Public feeds only. Run from repository root. No access to the finance database."""
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import re, json, hashlib, unicodedata, time
import requests
from bs4 import BeautifulSoup

BASE = Path(__file__).parent
CAT = BASE / 'catalog.json'
DAY = datetime.now(timezone(timedelta(hours=8))).date()
CES = 'https://www.ces.tech/ces-innovation-awards/2027/'
URLS = {'CES': CES, 'Kickstarter':'https://www.kickstarter.com/discover/advanced.json?category_id=16&sort=popularity',
        'Indiegogo':'https://www.indiegogo.com/explore/tech-innovation',
        'Product Hunt':'https://www.producthunt.com/feed', 'GitHub':'https://github.com/trending',
        'Red Dot':'https://www.red-dot.org/search','iF':'https://ifdesign.com/en/winner-ranking/project/search'}
FEATURES = {
 'Relay Q': ('按住说话，用近距离麦克风低声输入，按应用上下文整理文字。','https://relay.tech/'),
 'Aina Ring': ('带屏的智能戒指，用语音触发任务，结合日常习惯预测需求。',''),
 'Galbot ET1': ('银河通用的具身机器人，面向真实环境中的操作任务。',''),
 'Melt Mouse': ('将鼠标、触控板和数字键盘整合在一个压力感应表面上。',''),
 'WiCi One': ('通过无线连接，在多台终端间共享本地 GPU 算力。',''),
}
RULES=[
 ('语音交互',r'voice input|whisper|voicebud|speech recognition|dictation|relay q|voice.input|voice interface'),
 ('具身智能',r'robot|humanoid|exoskeleton|autonomous mobile|galbot|agibot'),
 ('智能穿戴',r'wearable|smart ring|aina ring|smart glasses|memory glasses|wristband|headphone|earbud|footwear'),
 ('算力与存储',r'gpu|\bcpu\b|semiconductor|interposer|\bssd\b|\bnas\b|chipset|computer hardware|embedded technologies|\bhbm\b'),
 ('数字健康',r'health|medical|longevity|surgical|patient|accessibility|therapy'),
 ('空间计算',r'spatial computing|\bxr\b|\bvr\b|\bar glasses'),
 ('智能出行',r'vehicle|mobility|automotive|drone|autonomous driving'),
 ('能源与环境',r'energy|sustainab|battery|solar|recycling'),
 ('工业与制造',r'industrial|construction|3d print|factory|manufacturing|supply & logistics'),
 ('智能家居',r'smart home|home appliances|kitchen|pet & animal'),
 ('AI 应用',r'\bai\b|artificial intelligence|machine learning|agentic|\bllm\b|generative'),
 ('企业软件',r'enterprise tech|cybersecurity|fintech|software|developer'),
 ('消费电子',r'audio|imaging|peripherals|mobile devices|gaming|display|camera')]
def clean(s):
    return ' '.join(str(s or '').split())
def key(s):
    return clean(unicodedata.normalize('NFKC',s)).casefold()
def uid(s):
    return hashlib.sha256(s.encode()).hexdigest()[:20]
def get(url):
    r=requests.get(url,timeout=(8,25))
    r.raise_for_status()
    return r.content.decode('utf-8-sig')
def soup(s):
    return BeautifulSoup(s,'html.parser')
def row(src,name,url,company='',image='',summary='',tags=(),awards=(),metric='',**extra):
    name,company=clean(name),clean(company)
    url=urljoin(URLS[src],url).split('?')[0]
    host=urlsplit(url).hostname or ''
    if not name or urlsplit(url).scheme!='https' or host!=urlsplit(URLS[src]).hostname:
        raise ValueError('unexpected product link or empty title')
    if image:
        image=urljoin(url,image)
        if not image.startswith('https://'):image=''
    return dict(source=src,name=name,url=url,company=company,image=image,summary=clean(summary)[:170],
                tags=list(tags),awards=list(awards),metric=metric,**extra)

def ces_page(html):
    doc=soup(html)
    first,last,total=map(int,re.search(r'(\d+)\s*-\s*(\d+) of (\d+) items',clean(doc.text)).groups())
    pages=int(doc.select_one('[data-pagination-pages]')['data-pagination-pages'])
    batch=[]
    for a in doc.select('a[aria-label][href*="/ces-innovation-awards/2027/"]'):
        card=a.parent
        if not card.h3:continue
        badges=[i['alt'][5:-6] for i in card.select('img[alt^="2027 "][alt$=" Award"]')]
        tags=[clean(t.text) for t in card.select('a[href*="category="]')]
        if not tags or not badges or set(badges)-{'Best of Innovation','Honoree'}:raise ValueError('award markup changed')
        batch.append(row('CES',card.p.text,a['href'],card.h3.text,card.img['src'],tags=tags,awards=badges))
    if len(batch)!=last-first+1:raise ValueError('missing cards')
    return first,last,total,pages,batch

def ces(fetch,old):
    rows=[]
    p=1
    while True:
        a,b,n,pages,batch=ces_page(fetch(CES if p==1 else CES+'?page='+str(p)))
        if p==1:expected=n,pages
        if (n,pages)!=expected or a!=len(rows)+1:raise ValueError('inconsistent page boundary')
        rows.extend(batch)
        if p==pages:break
        p+=1
    if len(rows)!=n or len(set(x['url'] for x in rows))!=n:raise ValueError('incomplete or repeated CES page')
    def enrich(x):
        prev=old.get(x['url'],{})
        if prev.get('summary') and prev['name']==x['name']:
            x['summary']=prev['summary']
        elif x['url'].startswith(CES):
            try:
                d=soup(fetch(x['url']))
                s=clean(d.select_one('main .rich-text').get_text(' ',strip=True))
                s=re.sub('^Product Description[: ]*','',s,flags=re.I)
                x['summary']=s if len(s)<=150 else s[:149].rsplit(' ',1)[0]+'…'
            except Exception:pass
            time.sleep(.35)
        for label,(desc,link) in FEATURES.items():
            if key(label)==key(x['name']):
                x.update(summary=desc,website=link)
    with ThreadPoolExecutor(4) as pool:list(pool.map(enrich,rows))
    return rows,dict(pages=pages,total=n)

def feed(src,s):
    if src=='Kickstarter':
        for r in json.loads(s)['projects']:
            yield row(src,r['name'],r['urls']['web']['project'],r['creator']['name'],r['photo']['full'],r['blurb'],
                      [r['category']['name']],metric=f"{r['currency']} {r['pledged']:,.0f} · {r['backers_count']:,} 人支持",state=r['state'],area=r['country'])
    elif src=='Indiegogo':
        obj=json.JSONDecoder().raw_decode(s.split('App.Components.Search.SearchProjectsResults, ')[1])[0]
        for r in obj['props']['result']['projects']['pagedItems']:
            yield row(src,r['name'],r['relativeUrl'],r['creator']['name'],r['imageUrl'],r['shortDescription'],
                      [(r.get('catalogCategory') or {}).get('name') or '科技众筹'],metric=f"{r['currencySymbol']}{r['fundsGathered']:,.0f} · {r['backersCount']:,} 人支持",state=r['phaseLabel'])
    elif src=='Product Hunt':
        for e in ElementTree.fromstring(s).findall('{*}entry'):
            body=soup(e.findtext('{*}content'))
            url=e.find('{*}link').get('href')
            org='Aina Computers, Inc.' if url=='https://www.producthunt.com/products/dune-4' and e.findtext('{*}title')=='Aina Ring' else ''
            yield row(src,e.findtext('{*}title'),url,company=org,summary=body.p.get_text(' ',strip=True) if body.p else '',tags=['产品发布'])
    elif src=='GitHub':
        for a in soup(s).select('article.Box-row'):
            href=a.h2.a['href']
            stars=re.search(r'([\d,]+) stars? today',clean(a.text))
            yield row(src,href.strip('/'),href,summary=a.p.text if a.p else '',tags=['开源项目'],metric='当日新增 '+stars[1]+' 星' if stars else '')
    else:
        sel='article a[href*="/project/"]' if src=='Red Dot' else 'a[href*="/winner-ranking/project/"]'
        for a in soup(s).select(sel):
            if src=='iF' and not re.search(r'/\d+/?$',a['href']):continue
            img=a.parent.img
            name=(img and img.get('alt')) or a.get_text(' ',strip=True)
            if name:yield row(src,name,a['href'],image=img.get('src','') if img else '',tags=['设计作品'])

def merge(rows,previous):
    byurl={s['url']:p['id'] for p in previous for s in p['signals']}
    groups={}
    known={}
    for r in rows:
        org=key(r['company'])
        identity=org+'|'+key(r['name']) if org else r['url']
        k=byurl.get(r['url'],uid(identity))
        k=known.setdefault(identity,k)
        p=groups.setdefault(k,dict(id=k,name=r['name'],company=r['company'],companyId=uid('org:'+org) if org else '',signals=[]))
        if not any(s['url']==r['url'] for s in p['signals']):p['signals'].append(r)
    for p in groups.values():
        s=p['signals'][0]
        phrase=' '.join([p['name'],*s['tags']])
        p['track']=next((t for t,pat in RULES if re.search(pat,phrase,re.I)), '开发工具' if s['source']=='GitHub' else '其他创新')
    return list(groups.values())

def run(fetch=get,output=CAT,force=False):
    data=json.loads(output.read_text()) if output.exists() else {'products':[],'sources':{}}
    old={s['url']:s for p in data['products'] for s in p['signals']}
    allrows=[]
    for src,url in URLS.items():
        prior=[x for x in old.values() if x['source']==src]
        status=data['sources'].get(src,{})
        if src in ('Red Dot','iF') and DAY.weekday()!=0 and status.get('ok') and not force:
            allrows.extend(prior)
            continue
        try:
            rows,stats=ces(fetch,old) if src=='CES' else (list(feed(src,fetch(url))),{})
            if not rows:raise ValueError('empty feed')
            for x in rows:
                prev=old.get(x['url'],{})
                x.update(firstSeen=prev.get('firstSeen',str(DAY)),seen=str(DAY))
            current={x['url']:x for x in rows}
            if src!='CES':
                for x in prior:current.setdefault(x['url'],x)
            elif len(current)<len(prior)*.9:raise ValueError('unusual decline')
            allrows.extend(current.values())
            status=dict(ok=True,asOf=str(DAY),count=len(current),**stats)
        except Exception as e:
            print(src,type(e).__name__,str(e)[:100])
            allrows.extend(prior)
            status=dict(status,ok=False,count=len(prior))
        data['sources'][src]=status
        print(src,status,flush=True)
    if not any(r['url'].endswith('/agile-one/763555') for r in allrows):
        allrows.append(row('iF','Agile ONE','https://ifdesign.com/en/winner-ranking/project/agile-one/763555','Agile Robots SE',summary='面向高负荷、重复性工作的协作人形机器人。',tags=['Robot','产品设计'],firstSeen='2026-12-18',seen='2026-12-18'))
        data['sources']['iF']['count']+=1
    data.update(version=1,checked=str(DAY),products=merge(allrows,data['products']))
    if not data['sources']['CES']['count']:raise ValueError('no verified CES baseline')
    tmp=output.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n')
    tmp.replace(output)
if __name__=='__main__':run()
