"""Resolve public first-party evidence before providing any text to the editor."""
from datetime import date,timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit
import json
import re
import subprocess
from .edition import valid_source, require


class Article(HTMLParser):
    def __init__(self):
        super().__init__()
        self.skip=0
        self.paragraphs=[]
        self.titles=[]
        self.urls=[]

    def handle_starttag(self, tag, attrs):
        if tag in ('script','style','nav','footer','svg','noscript'):
            self.skip+=1
        if not self.skip and tag=='a':
            self.urls.append(dict(attrs).get('href') or '')
        if tag in ('h1','h2','h3','p','li','tr'):
            self.paragraphs.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script','style','nav','footer','svg','noscript'):
            self.skip=max(self.skip-1,0)

    def handle_data(self, value):
        if not self.skip and value.strip():
            self.paragraphs.append(value.strip())


def fetch(url):
    # Never follow a link found in article text outside the approved public hosts.
    return subprocess.check_output(['curl','--compressed','--fail','--silent','--show-error',
           '--proto','=https','--retry','1','--max-time','40','--max-filesize','24000000',url],
           env={'PATH':'/usr/local/bin:/usr/bin:/bin'},timeout=100)


def extract(url):
    raw=fetch(url)
    if raw.startswith(b'%PDF-'):
        s=subprocess.run(['pdftotext','-','-'],input=raw,stdout=subprocess.PIPE,check=True,
                         timeout=25,env={'PATH':'/usr/bin:/bin'}).stdout.decode(errors='replace')
        return s,[]
    doc=Article()
    doc.feed(raw.decode(errors='replace'))
    return ' '.join(doc.paragraphs),doc.urls


def normalize(s):
    return ' '.join(s.split())


def read_paper(row):
    url=row['url']
    require(valid_source(row['company'],url),'source not approved')
    if url.startswith('https://arxiv.org/abs/'):
        number=url.split('/')[-1]
        body,_=extract('https://arxiv.org/pdf/'+number)
        require('deepseek' in body[:2200].lower(),'unconfirmed DeepSeek affiliation')
    else:
        body,links=extract(url.rstrip('/')+'/' if row['company'] in ('OpenAI','Google DeepMind') else url)
        # Match the title before attaching an arXiv link from an official publication page.
        if row['company']=='NVIDIA':
            linked=next((u for u in links if re.fullmatch(r'https://arxiv.org/(?:abs|pdf)/\d{4}\.\d{4,5}',u)),None)
            if linked:
                pdf,_=extract(linked.replace('/abs/','/pdf/'))
                key=lambda t: re.sub('[^a-z0-9]','',t.lower())
                if key(row['title']) in key(pdf[:2300]):
                    body+='\n'+pdf
    body=normalize(body)
    require(len(body)>2500 and len(body.split())>300,'source too short')
    require(not re.search(r'Just a moment|Verify you are human',body[:170],re.I),'interstitial')
    require(len(body)<139000,'full source outside review budget')
    return body


def recent(inbox, known, today):
    require(0<=(today-date.fromisoformat(inbox['day'])).days<=2,'daily inbox is stale')
    healthy={k for k,v in inbox['sources'].items() if v['count'] and not v.get('error')}
    require({'OpenAI','Anthropic'}<=healthy and bool(healthy & {'DeepSeek','DeepSeek GitHub'})
            and bool(healthy & {'Figure','Google DeepMind','NVIDIA'}),'missing key sources')
    seen={w['source'].rstrip('/') for w in known}
    titles={normalize(w['title']).casefold() for w in known}
    for row in inbox['candidates']:
        url=row['url']
        if not valid_source(row['company'],url) or url.rstrip('/') in seen or normalize(row['title']).casefold() in titles:
            continue
        if row['kind'] not in ('research','report-link'):
            continue
        published=row.get('published')
        if not published and row.get('month'):
            if row['month'] not in (today.isoformat()[:7],(today-timedelta(days=14)).isoformat()[:7]):
                continue
        elif not published and row['kind']!='report-link':
            continue
        if published and not 0<=(today-date.fromisoformat(published)).days<=14:
            continue
        if re.search(r'cyber|malware|attack|exploit|pathogen|virus|genomic|cryptograph|biosecurity',row['title'],re.I):
            continue
        seen.add(url.rstrip('/'))
        yield row


def full_source(row,preprint=None):
    require(preprint or valid_source(row['company'],row['url']),'source not approved')
    url=preprint or row['url']
    if re.fullmatch(r'https://arxiv.org/abs/\d{4}\.\d{4,5}(?:v\d+)?',url):
        raw,_=extract(url.replace('/abs/','/pdf/'))
        if row['company']=='DeepSeek':
            require('deepseek' in raw[:2200].lower(),'unconfirmed DeepSeek affiliation')
        return normalize(raw),raw.split('\f')
    return read_paper(row),[]
