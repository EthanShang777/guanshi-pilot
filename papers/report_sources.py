"""Fetch only publisher metadata and short editorial context. Never store report bodies."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from email.utils import parsedate_to_datetime
from html import unescape
import os,re,json,subprocess,time
from urllib.parse import urlsplit,urljoin
from xml.etree import ElementTree as ET
from .edition import require
from .sources import normalize
from .weekly import TODAY

ANTH='https://www.anthropic.com'
DOMAINS={'www.anthropic.com','anthropic.com','assets.claude.com','www-cdn.anthropic.com','cdn.sanity.io',
         'openai.com','cdn.openai.com','deepmind.google','storage.googleapis.com','arxiv.org','research.nvidia.com','www.figure.ai'}
HOST={'Anthropic':{'www.anthropic.com','anthropic.com','assets.claude.com','www-cdn.anthropic.com'},
      'OpenAI':{'openai.com'},'Google DeepMind':{'deepmind.google'},'DeepSeek':{'arxiv.org'},
      'NVIDIA':{'research.nvidia.com'},'Figure':{'www.figure.ai'}}
SENSITIVE=re.compile(r'cyber|malware|exploit|vulnerabilit|espionage|biosecurity|biorisk|pathogen|virus|cryptograph|biolog|attack|bioweapon|zero.day|red.team|offensive|threat.intell|genom',re.I)


def safe(url):
    p=urlsplit(url)
    return (p.scheme=='https' and p.netloc in DOMAINS and len(url)<500 and not p.query and not p.fragment
            and '..' not in p.path and bool(re.fullmatch(r'/[A-Za-z0-9_%./+~-]+',p.path)))


def fetch(url,head=False):
    require(safe(url),'unapproved link')
    # Handle redirects one at a time, checking the host before each request.
    for _ in range(5):
        raw=subprocess.check_output(['curl','-fsS','--compressed','--proto','=https','--retry','1',
                '--max-filesize','1000000000' if head else '24000000','--max-time','23',*(['-I'] if head else []),
                '-w','\n%{redirect_url}',url],timeout=55,env={'PATH':os.environ['PATH']})
        body,link=raw.rsplit(b'\n',1)
        if not link:
            return body.decode(errors='replace'),url
        url=link.decode()
        require(safe(url),'external redirect')
    raise ValueError('too many redirects')


def clean(s):
    return normalize(unescape(re.sub('<[^>]+>',' ',s)))


def match(pat,s):
    m=re.search(pat,s,re.I|re.S)
    return clean(m[1]) if m else ''


def pdf_url(link):
    if not safe(link):
        return ''
    try:
        headers,url=fetch(link,True)
        if re.search('content-type: *application/pdf',headers,re.I) and not re.search('x-frame-options|frame-ancestors|content-disposition: *attachment',headers,re.I):
            return url
    except (ValueError,OSError,subprocess.SubprocessError):
        pass
    return ''


def candidates():
    tree=ET.fromstring(fetch(ANTH+'/sitemap.xml')[0])
    for node in tree:
        url=node.findtext('{*}loc','')
        path=urlsplit(url).path
        if not safe(url) or not url.startswith(ANTH+'/'):
            continue
        if ((path.startswith('/research/') and '/team/' not in path)
                or re.search(r'^/news/.*(disrupting-|detecting-countering-|risk-report|threat-intelligence-report|societal.impacts.report|economic.index.report|testing-and-mitigating-elections|ai-enabled-cyber-threats)',path,re.I)
                or path.startswith(('/threat-intelligence-report','/news/risk-report-updates'))):
            yield dict(company='Anthropic',url=url,modified=node.findtext('{*}lastmod','')[:10])
    cards=fetch(ANTH+'/system-cards')[0].split('</main>')[0]
    for tr in cards.split('role="row"'):
        fields=[clean(f) for f in re.findall(r'<p[^>]*>(.*?)</p>',tr,re.S)]
        link=match(r'href="([^"]+)"[^>]*>Read system card',tr).replace('http://','https://')
        if not link or len(fields)<2 or not safe(link):
            continue
        yield dict(company='Anthropic',url=link,title=fields[0],date=datetime.strptime(fields[1],'%B %Y').strftime('%Y-%m'),card=True,modified='')


def openai_feed(raw):
    for item in ET.fromstring(raw).findall('.//item'):
        title=clean(item.findtext('title',''))
        url=item.findtext('link','').rstrip('/')
        if not (safe(url) and url.startswith('https://openai.com/index/') and
                re.search(r'\breport\b|system card|model card|whitepaper',title,re.I)):
            continue
        if re.search(r'^Report from |commission report|sast report|abusive reporting',title,re.I):
            continue
        stamp=parsedate_to_datetime(item.findtext('pubDate')).date().isoformat()
        yield dict(company='OpenAI',title=title,url=url,date=stamp,modified='',pdf='',
                   context=clean(item.findtext('description') or '')[:1300])


def other(inbox):
    for row in inbox.get('candidates',[]):
        comp,url=row['company'],row['url']
        if comp=='Anthropic' or urlsplit(url).netloc not in HOST.get(comp,set()) or not safe(url):
            continue
        if row['kind'] not in ('research','report-link') or not re.search(r'\breport\b|system card|model card|index report|technical overview|technical whitepaper|safety evaluation',row['title'],re.I):
            continue
        if comp=='DeepSeek' and (row['kind']!='report-link' or not re.fullmatch(r'https://arxiv.org/abs/\d{4}\.\d{4,5}',url)):
            continue
        yield dict(company=comp,url=url,title=row['title'],date=row.get('published') or '',modified='')


def read(row):
    time.sleep(.22)
    url=row['url']
    if 'context' in row:
        if SENSITIVE.search(row['title']):row['context']=''
        return row
    if row.get('card'):
        row.update(pdf=pdf_url(url),context='')
        return row
    s,final=fetch(url)
    require(urlsplit(final).netloc in HOST[row['company']],'external article')
    def meta(prop):return match(r'<meta (?:property|name)="'+prop+r'" content="([^"]*)"',s)
    if row['company']=='DeepSeek':
        require('deepseek' in (meta('og:title')+' '+meta('description')).lower(),'unconfirmed DeepSeek')
        row['date']=meta('citation_date').replace('/','-') or row.get('date')
    title=match('<h1[^>]*>(.*?)</h1>',s) or meta('og:title') or row.get('title','')
    stamp=meta('article:published_time')[:10] or match('<time[^>]*datetime="([^"]+)"',s)[:10] or row.get('date','')
    if not stamp:
        stamp=match(r'"publishedOn":"(\d{4}-\d\d-\d\d)"',s.replace('\\"','"'))
    if not re.fullmatch(r'20\d\d-\d\d-\d\d',stamp):
        stamp=row.get('modified','')
        row['updated']=True
    require(title and stamp and stamp<=str(TODAY) and 'just a moment' not in title.lower(),'missing metadata')
    short=s[s.find('<h1'):].split('</main>')[0]
    pdf=''
    for link,body in re.findall('<a [^>]*?href="([^"]+)"[^>]*>(.*?)</a>',short[:22000],re.S):
        if re.search(r'^(read|download|view|full|see|pdf|paper|technical report|system card)',clean(body),re.I) and re.search('pdf|document/|system-card',link,re.I):
            pdf=pdf_url(urljoin(url,link))
            if pdf:break
    sensitive=bool(SENSITIVE.search(title+' '+url))
    snippets=[meta('description') or meta('og:description')]
    if not sensitive:
        snippets.extend(clean(p)[:540] for p in re.findall('<p(?: [^>]*)?>(.*?)</p>',short,re.S) if len(clean(p))>=100)
    row.update(title=title[:300],date=stamp,context=' '.join(snippets)[:1500] if not sensitive else '',pdf=pdf,sensitive=sensitive)
    return row


def collect(known,inbox,limit):
    rows={r['url']:r for r in [*candidates(),*other(inbox)]}
    missing=[]
    try:
        feed=list(openai_feed(fetch('https://openai.com/news/rss.xml')[0]))
        if not feed:raise ValueError('missing OpenAI feed')
        rows.update({r['url']:r for r in feed})
    except (OSError,subprocess.SubprocessError,ValueError,ET.ParseError,TypeError):
        missing.append('OpenAI')
    require(len(rows)>210 and sum(bool(r.get('card')) for r in rows.values())>=20,'source directory incomplete')
    pending=[r for r in rows.values() if r['url'] not in known or r.get('modified','')>known[r['url']].get('modified','')]
    pending.sort(key=lambda r:r.get('modified') or r.get('date',''),reverse=True)
    failures=[]
    def one(r):
        try:return read(r)
        except (OSError,ValueError,subprocess.SubprocessError,TypeError) as e:
            failures.append((r['url'],type(e).__name__))
    with ThreadPoolExecutor(max_workers=3) as pool:
        items=[r for r in pool.map(one,pending[:limit]) if r]
    return items,dict(expected=len(rows),missing=missing,pending=len(pending),failures=failures,read=len(items))
