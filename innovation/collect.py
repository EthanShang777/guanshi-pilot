"""Public feeds only. Run from repository root. No access to the finance database."""
from pathlib import Path
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree
from datetime import datetime, timezone, timedelta
from concurrent.futures import ThreadPoolExecutor
import re, json, hashlib, unicodedata, time
import boards
import requests
from bs4 import BeautifulSoup

BASE = Path(__file__).parent
CAT = BASE / 'catalog.json'
LOCAL = timezone(timedelta(hours=8))
SCHEDULE=json.loads((BASE/'schedule.json').read_text())
CES = 'https://www.ces.tech/ces-innovation-awards/2027/'
URLS = {'CES': CES, 'Kickstarter':'https://www.kickstarter.com/discover/advanced.json?category_id=16&sort=popularity',
        'Indiegogo':'https://www.indiegogo.com/api/public/projects/getActiveCrowdfundingProjects',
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
                      [r['category']['name']],metric=f"{r['currency']} {r['pledged']:,.0f} · {r['backers_count']:,} 人支持",state=r['state'],area=r['country'],currency=r['currency'],amount=r['pledged'],backers=r['backers_count'],goal=r.get('goal'),deadline=datetime.fromtimestamp(r['deadline'],timezone.utc).isoformat() if r.get('deadline') else '')
    elif src=='Indiegogo':
        for r in json.loads(s):
            title=r['projectName']
            money=r['fundsGathered']
            cur=r['currencyShortName']
            n=r['backerCount']
            url=r['projectHomeUrl'].replace('.com/projects/', '.com/en/projects/')
            yield row(src,title,url,r['creatorName'],r.get('projectImageUrl'),r['shortDescription'],
                      ['科技众筹'],metric=f"{cur} {money:,.0f} · {n:,} 人支持",state='众筹中',
                      amount=money,currency=cur,backers=n,goal=r.get('campaignGoal'),
                      started=r.get('campaignStartDate'),deadline=r.get('campaignEndDate'))
    elif src=='Product Hunt':
        for e in ElementTree.fromstring(s).findall('{*}entry'):
            body=soup(e.findtext('{*}content'))
            url=e.find('{*}link').get('href')
            org='Aina Computers, Inc.' if url=='https://www.producthunt.com/products/dune-4' and e.findtext('{*}title')=='Aina Ring' else ''
            yield row(src,e.findtext('{*}title'),url,company=org,summary=body.p.get_text(' ',strip=True) if body.p else '',tags=['产品发布'],published=e.findtext('{*}published'),post=e.findtext('{*}id'))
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
        # Replacing the CES batch moves it to the end of the source map. Preserve
        # the primary identity, artwork and editorial URL across refreshes.
        p['signals'].sort(key=lambda s: s['source']!='CES')
        s=p['signals'][0]
        phrase=' '.join([p['name'],*s['tags']])
        p['track']=next((t for t,pat in RULES if re.search(pat,phrase,re.I)), '开发工具' if s['source']=='GitHub' else '其他创新')
    return list(groups.values())

TECH=re.compile(r'\b(?:robot\w*|smart\w*|wireless|power bank|wearable|portable|camera|ai|drone|solar|gadget|keyboard|3d print\w*|audio|headphones?|charger|battery|bluetooth|electronic\w*|headset|monitor|earbuds?|home automation|tracking|laptop|gaming|thermal|raspberry pi|sensor\w*|handheld|gps|projector|oled|mechanical|privacy|usb|ssd|nas)\b',re.I)

EXCLUDE=re.compile(r'\b(?:album|live concert|studio recording|short film|feature film|film series|photo book|fund my film|horror film)\b',re.I)
TRACKER='https://kicksonar.com/projects'

def tracked_projects(html,day,old):
    """Read only the dated public table. Never infer original currency from rounded values."""
    doc=soup(html)
    date_match=re.search(r'Updated ([A-Z][a-z]{2} \d{1,2}, \d{4})',doc.get_text(' ',strip=True))
    if not date_match:raise ValueError('Missing project date')
    observed=datetime.strptime(date_match[1],'%b %d, %Y').date()
    if not 0<=(day-observed).days<=7:
        raise ValueError(f'Out-of-window project date {observed}')
    table=doc.select_one('table')
    if not table:raise ValueError('Missing project table')
    headers=[c.get_text(strip=True) for c in table.select('thead th')]
    rows=table.select('tbody tr')
    if len(rows)!=20 or headers[3:7]!=['Project','Creator','Status','Category'] or headers[9:12]!=['Pledged','Funded','Backers']:
        raise ValueError(f'Incomplete project list ({len(rows)} rows, {len(headers)} columns)')
    notes=json.loads((BASE/'tracked-briefs.json').read_text())
    result={}
    for tr in rows:
        cells=tr.select('td')
        if len(cells)!=len(headers):raise ValueError('Incomplete project row')
        if not cells[6].get_text(strip=True).startswith('Technology') or not cells[5].get_text(strip=True).startswith('Live'):continue
        url=tr.select_one('a[href^="https://www.kickstarter.com/projects/"]')['href'].split('?')[0]
        if not re.fullmatch(r'https://www\.kickstarter\.com/projects/[\w.-]+/[\w.-]+/?',url) or url in result:
            raise ValueError('Invalid or duplicate campaign')
        title,*desc=cells[3].a.stripped_strings
        creator=cells[4].get_text(' ',strip=True)
        prev=old.get(url,{})
        if prev and (key(prev['company'])!=key(creator) or key(prev['name'])!=key(title)):continue
        n=int(cells[11].get_text(strip=True).replace(',',''))
        raw=cells[9].get_text(' ',strip=True).split()[0]
        if not re.fullmatch(r'\$[\d.,]+[MK]?',raw):raise ValueError('Unknown amount format')
        brief=notes.get(url,{}).get('summary') if notes.get(url,{}).get('name')==title else ''
        summary=prev.get('summary') or brief or ' '.join(desc)
        result[url]=row('Kickstarter',title,url,creator,prev.get('image',''),summary,
                        ['科技众筹'],metric=f'Kicksonar 选集（约 {raw}） · {n:,} 人支持',
                        state='众筹中',backers=n,reportedPledged=raw,observedFrom=TRACKER)
    if not result:raise ValueError('No eligible projects')
    return str(observed),list(result.values())

def update_row(item,prev,day):
    item.update(firstSeen=prev.get('firstSeen',day),seen=day)
    if prev.get('name')==item['name'] and prev.get('summary')==item['summary'] and prev.get('zh'):
        item['zh']=prev['zh']
    if 'backers' in item:
        points=dict(prev.get('history',{}))
        if not points and prev.get('seen'):
            match=re.search(r'([\d,]+) 人支持',prev.get('metric',''))
            if match:points[prev['seen']]=int(match[1].replace(',',''))
        points[day]=int(item['backers'])
        item['history']={d:points[d] for d in sorted(points)[-16:]}
    return item

def github_rows(data,fetch,now,week):
    url=boards.WEEK if week else URLS['GitHub']
    entries=list(boards.github(soup(fetch(url)),week))
    rows=[row('GitHub',r['name'],r['url'],summary=r['summary'],tags=['开源项目'],
              metric=('本周新增 ' if week else '当日新增 ')+f"{r['score']:,} 星") for r in entries]
    boards.store(data,'week' if week else 'gh',now.date(),url,entries,now.isoformat())
    return rows

def run(fetch=get,output=CAT,now=None,force=False,only=None):
    now=now or datetime.now(LOCAL).replace(microsecond=0)
    day=str(now.date())
    data=json.loads(output.read_text())
    old={s['url']:s for p in data['products'] for s in p['signals']}
    current=dict(old)
    events=data.setdefault('jobs',{})
    changed=False
    for job,rule in SCHEDULE.items():
        if only and job not in only:continue
        prev=events.get(job,{})
        if not force and not boards.due(rule,prev,now):continue
        changed=True
        event=dict(attempt=day,slot='pm' if now.hour>=16 else 'am',asOf=prev.get('asOf'),frequency=rule['frequency'])
        if 'retryAfterHour' in rule and prev.get('attempt')==day:event['retried']=True
        events[job]=event
        observed=day
        try:
            if job=='PH Rank':
                kind,observed=boards.hunt(data,fetch,soup,now)
                event.update(ok=True,kind=kind,asOf=observed)
                print(job, event,flush=True)
                continue
            src='GitHub' if job=='GitHub Weekly' else job
            prior={u:s for u,s in old.items() if s['source']==src}
            stats={}
            if job=='CES':
                rows,stats=ces(fetch,old)
                if len(rows)<.9*len(prior):raise ValueError('Unusual CES decline')
            elif src=='Kickstarter':
                try:
                    rows=list(feed(src,fetch(URLS[src])))
                    if not rows:raise ValueError('Empty project list')
                except Exception as exc:
                    event.update(primaryError=type(exc).__name__)
                    try:
                        observed,rows=tracked_projects(fetch(TRACKER),now.date(),old)
                        if observed<(data['sources'][src].get('asOf') or ''):
                            raise ValueError('Project date would roll back the snapshot')
                    except ValueError as error:
                        print('Kicksonar validation:',clean(error)[:120],flush=True)
                        raise
                    event.update(kind='Kicksonar')
                    if observed==data['sources'][src].get('asOf') and observed<day:
                        # An unchanged dated table cannot add a second observation.
                        data['sources'][src]['ok']=True
                        event.update(ok=True,asOf=observed,observations=0)
                        print(job,event,flush=True)
                        continue
                    stats.update(provider='Kicksonar',direct=False)
            elif src=='GitHub':
                rows=github_rows(data,fetch,now,job=='GitHub Weekly')
            else:
                rows=list(feed(src,fetch(URLS[src])))
            if src=='Indiegogo':
                rows=[r for r in rows if r['url'] in old or (TECH.search(r['name']+' '+r['summary']) and not EXCLUDE.search(r['name']+' '+r['summary']))]
            if not rows:raise ValueError('Empty feed')
            batch={}
            for r in rows:
                u=r['url']
                if u in batch:continue
                if src=='Product Hunt' and u in old and old[u]['name']!=r['name'] and old[u].get('post')!=r.get('post'):
                    # Product pages can host many launches. Do not overwrite old favorites.
                    post=(r.get('post') or '').split('/')[-1]
                    if post.isdigit():
                        u=r['url']=u+'#launch-'+post
                if job=='GitHub Weekly' and u in current:continue
                if src in ('Kickstarter','Indiegogo') and (r['backers']<0 or r.get('amount',0)<0):raise ValueError('Invalid campaign value')
                batch[u]=update_row(r,old.get(u,{}),observed)
            if src=='CES':
                current={u:s for u,s in current.items() if s['source']!='CES'}
            current.update(batch)
            event.update(ok=True,asOf=observed,observations=len(rows))
            if job in URLS:
                data['sources'][src]=dict(ok=True,asOf=observed,**stats)
        except Exception as exc:
            event.update(ok=False,error=type(exc).__name__)
            if job in URLS:
                data['sources'][job]['ok']=False
                event['asOf']=data['sources'][job].get('asOf')
            print('::warning::'+job+' unavailable, preserving last successful data ('+type(exc).__name__+')')
        print(job,event,flush=True)
    if not changed:
        print('No sources due')
        return
    for src in URLS:
        data['sources'][src]['count']=sum(s['source']==src for s in current.values())
    data.update(version=1,checked=day,updated=now.isoformat(),products=merge(list(current.values()),data['products']))
    if not data['sources']['CES']['count']:raise ValueError('No verified CES baseline')
    tmp=output.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':'))+'\n')
    tmp.replace(output)
if __name__=='__main__':run()
