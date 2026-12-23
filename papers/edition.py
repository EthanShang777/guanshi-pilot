"""Validation shared by the editor, website builder and release job. No generated code."""
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).parent
PRIORITY = {'OpenAI', 'DeepSeek', 'Anthropic'}
HOSTS = {'OpenAI': {'openai.com'}, 'DeepSeek': {'arxiv.org','github.com','huggingface.co'},
         'Anthropic': {'www.anthropic.com'}, 'Figure': {'www.figure.ai'},
         'Google DeepMind': {'deepmind.google'}, 'NVIDIA': {'research.nvidia.com'}}
KINDS = {'pipeline','fork','loop','merge','scale','timeline'}
SAFE = re.compile(r'^[^<>\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]+$')
FIELDS = ('name','topic','type','ref','question','intro','control','note','quiz','sections','steps','options','frames')


def require(ok, label):
    if not ok:
        raise ValueError(label)


def text(s, n=260, minimum=1):
    require(isinstance(s, str) and minimum <= len(s.strip()) <= n and SAFE.fullmatch(s)
            and not re.search(r'://|www\.|[\w.-]+@[\w.-]+\.|\]\(',s), 'invalid text length/content, bound '+str(n))
    return s


def valid_source(company, url):
    if not isinstance(url,str) or len(url)>480:
        return False
    p = urlsplit(url)
    if p.scheme!='https' or p.netloc not in HOSTS.get(company,()) or p.query or p.fragment:
        return False
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+',p.path) or '..' in p.path:
        return False
    if company=='DeepSeek':
        if p.netloc=='arxiv.org':
            return bool(re.fullmatch(r'/abs/\d{4}\.\d{4,5}',p.path))
        return p.path.startswith('/deepseek-ai/')
    return True


def sequence(items, size):
    require(isinstance(items,list) and len(items)==size,'expected '+str(size)+' entries')
    return items


def validate_work(w,legacy=False):
    from .depth import FIELDS as DEEP_FIELDS, validate
    fields=set(FIELDS) if legacy else set(FIELDS)|DEEP_FIELDS
    require(set(w)==fields|{'id','date','company','track','title','source'},'unexpected article fields')
    require(re.fullmatch(r'paper-[a-f0-9]{16}',w['id']) and valid_source(w['company'],w['source']), 'article id or origin')
    date.fromisoformat(w['date'])
    require(w['track'] in ('AI','具身'), 'track')
    for field, cap in dict(name=34,topic=14,type=12,ref=120,question=58,intro=250,control=14,note=180,title=300).items():
        text(w[field],cap)
    for s in sequence(w['quiz'],2):
        text(s,320)
    for step in sequence(w['steps'],3):
        title,body=sequence(step,2)
        text(title,6)
        text(body,260,26)
    if legacy:
        n=0
        for section in sequence(w['sections'],8):
            title,*paragraphs=sequence(section,4)
            text(title,36)
            for p in paragraphs:
                n+=len(text(p,360,35))
        require(n>=1800,'incomplete analysis')
    else:
        validate({k:w[k] for k in DEEP_FIELDS})
    require(len(set(sequence(w['options'],2)))==2,'duplicate choices')
    for choice in w['options']:
        text(choice,9)
    for frame in sequence(w['frames'],3):
        require(frame['kind'] in KINDS and set(frame)=={'kind','labels','cases'},'diagram type')
        for title in sequence(frame['labels'],4):
            text(title,6)
        a,b=sequence(frame['cases'],2)
        for c in (a,b):
            require(set(c)=={'values','caption','result'},'diagram fields')
            for value in sequence(c['values'],4):
                require(type(value) is int and 0<=value<=100,'diagram weight')
            text(c['caption'],23)
            text(c['result'],60)
        require(a['result']!=b['result'] and a['values']!=b['values'],'unresponsive interaction')
    require(len({tuple(f['labels']) for f in w['frames']})>=2,'repeated panels')


def validate_person(p, w):
    require(set(p)-{'contributor'}=={'name','zh','position','area','bio','ask','work','links','equal'}|({'corresponding'} if 'corresponding' in p else set()),'author fields')
    require(p['work']==w['id'] and type(p['position']) is int and p['position'] in range(1,501),'byline position')
    require(type(p.get('contributor',False)) is bool,'contribution type')
    require(type(p['equal']) is bool,'contribution')
    for k,n in dict(name=90,area=30,bio=320,ask=150).items():
        text(p[k],n)
    if p['zh']:
        text(p['zh'],24)
    require(p['links']==[['原文与署名',w['source']]],'profile provenance')
    if 'corresponding' in p:
        require(p['corresponding']==[w['name'],w['source']],'correspondence source')


def extend(works,people, files=None):
    ids={w['id'] for w in works}
    seen={w['source'].rstrip('/') for w in works}
    titles={w['title'].casefold() for w in works}
    limits=set()
    for file in sorted((ROOT/'editions').glob('*.json') if files is None else files):
        packet=json.loads(file.read_text())
        require(set(packet)=={'published','items','inbox','model'},'packet keys')
        stamp=date.fromisoformat(packet['published'])
        require(packet['items'] and str(packet['inbox']).isdigit(),'missing receipt')
        for row in packet['items']:
            require(set(row)=={'article','people'},'row')
            w=row['article']
            # Grandfather the original edition on disk only. Its public view has a reviewed revision.
            legacy=file.name=='2026-12-23-51268304398.json' and file.parent==ROOT/'editions'
            validate_work(w,legacy=legacy)
            require(w['id'] not in ids and w['source'].rstrip('/') not in seen and w['title'].casefold() not in titles,'duplicate')
            require(date.fromisoformat(w['date'])<=stamp,'future date')
            if w['company'] not in PRIORITY:
                slot=(stamp.isocalendar()[:2],w['track'])
                require(slot not in limits,'ordinary weekly limit')
                limits.add(slot)
            require(len({p['position'] for p in row['people']})==len(row['people']),'duplicate author position')
            for p in row['people']:
                validate_person(p,w)
            people[:0]=row['people']
            works.append(w)
            ids.add(w['id'])
            seen.add(w['source'].rstrip('/'))
            titles.add(w['title'].casefold())
    return limits
