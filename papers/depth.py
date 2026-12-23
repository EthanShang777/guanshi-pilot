"""Data-only deep readings. Raw evidence stays in the private review artifact."""
from hashlib import sha256
import json
import re
from urllib.parse import quote
from .edition import require, text, sequence

CHECKS=('valuable','accurate','deep','interactive','authors','sources','counterargument','calculations')
VERSION='workspace-1'
SPECS={'linear','ratio','power','logistic','inverse','remaining'}
FIELDS={'sections','tables','lab','comparison','pointers'}


def digest(row):
    return sha256(json.dumps(row,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def canonical(s):
    return re.sub(r'[\W_]+','',s.casefold())


def verify(d,body):
    """Check excerpts against full extracted text, tolerating PDF line breaks and hyphenation."""
    cleaned=canonical(body)
    found=set()
    missing=[]
    for i,pointer in enumerate(d['pointers']):
        term=canonical(pointer['quote'])
        if not (15<=len(term)<=300 and term in cleaned):
            missing.append(i+1)
        found.add(term)
    require(not missing,'unmatched excerpts at sections '+str(missing))
    require(len(found)>=8,'need eight distinct source passages')


def validate(d, private=False):
    require(set(d)==FIELDS,'deep fields')
    n=len(d['sections'])
    require(12<=n<=15,'need 12 to 15 sections')
    titles=set()
    paragraphs=set()
    for i,section in enumerate(d['sections']):
        require(isinstance(section,list) and 3<=len(section)<=7,'section paragraphs '+str(i+1))
        titles.add(text(section[0],50))
        for p in section[1:]:
            text(p,580,6)
            key=canonical(p)
            require(key and key not in paragraphs,'repeated paragraph')
            paragraphs.add(key)
    require(all(sum(len(canonical(p)) for p in s[1:])>=150 for s in d['sections']),'underdeveloped section')
    require(len(titles)==n,'duplicate sections')
    size=sum(map(len,paragraphs))
    require(4650<=size<=10800,'analysis length '+str(size)+' excluding punctuation, target 6000')
    for p in sequence(d['pointers'],n):
        require(set(p)==({'label','quote'} if private else {'label','page','anchor'}),'source pointer')
        text(p['label'],60)
        if private:
            require(isinstance(p['quote'],str),'source quote')
        else:
            require(type(p['page']) is int and 0<=p['page']<=2000,'page')
            require(isinstance(p['anchor'],str) and re.fullmatch(r'[A-Za-z0-9 .%×-]{0,72}',p['anchor']),'anchor')
    placed=set()
    for block in [*sequence(d['tables'],2),d['lab'],d['comparison']]:
        index=block['after']
        require(type(index) is int and 0<=index<n and index not in placed,'four distinct zero-based placements')
        placed.add(index)
        text(block['title'],64)
        text(block['source'],240,8)
    common={'after','title','source'}
    for t in d['tables']:
        require(set(t)==common|{'head','rows'} and 3<=len(t['head'])<=4 and 3<=len(t['rows'])<=8,'table structure')
        for col in t['head']:
            text(col,22)
        for row in t['rows']:
            for value in sequence(row,len(t['head'])):
                text(value,78)
    m=d['lab']
    require(set(m)==common|{'kind','x','y','a','b','min','max','step','start','unit','out','lesson'},'lab fields')
    require(m['kind'] in SPECS,'lab formula')
    for k in ['a','b','min','max','step','start']:
        require(type(m[k]) in (float,int) and abs(m[k])<=1e8,'lab number')
    require(m['min']<=m['start']<=m['max'] and m['step']>0 and 2<=(m['max']-m['min'])/m['step']<=2000,'lab range')
    require(m['a']!=0 and (m['kind']!='power' or (0<m['a']<1 and m['min']>=0 and m['b']>0))
            and (m['kind']!='inverse' or m['min']>0)
            and (m['kind']!='ratio' or m['min']>=0 and m['a']>0 and m['b']>0)
            and (m['kind']!='remaining' or 0<=m['min']<m['max']<=100),'lab domain')
    import math
    def endpoint(x):
        a,b=m['a'],m['b']
        return {'linear':lambda:a*x+b,'ratio':lambda:b*x/(a+x),
                'power':lambda:b*a**x,'inverse':lambda:a/x+b,
                'logistic':lambda:1/(1+math.exp(min(700,-(a*x+b)))),
                'remaining':lambda:a*(1-x/100)+b}[m['kind']]()
    require(format(endpoint(m['min']),'.6g')!=format(endpoint(m['max']),'.6g'),'flat lab range')
    for bound in ('start','max'):
        steps=(m[bound]-m['min'])/m['step']
        require(abs(steps-round(steps))<1e-6,'misaligned slider')
    for k in ['x','y','unit','out']:
        text(m[k],24,0 if k in ('unit','out') else 1)
    text(m['lesson'],260,15)
    c=d['comparison']
    require(set(c)==common|{'rows','labels','unit'} and 2<=len(c['rows'])<=5,'comparison fields')
    for k in sequence(c['labels'],2):
        text(k,22)
    require(c['labels'][0]!=c['labels'][1],'comparison labels')
    text(c['unit'],16,0)
    for row in c['rows']:
        name,a,b,comment=sequence(row,4)
        text(name,20)
        text(comment,240,10)
        require(all(type(x) in (int,float) and 0<=x<=1e10 for x in [a,b]),'comparable nonnegative data')
    require(len({r[0] for r in c['rows']})==len(c['rows']) and len({tuple(r[1:3]) for r in c['rows']})>1,'repeated contrast')


def publishable(d,body,pages):
    validate(d,True)
    verify(d,body)
    clean=dict(d,pointers=[])
    normalized=[canonical(page) for page in pages]
    for p in d['pointers']:
        term=canonical(p['quote'])
        page=next((i for i,v in enumerate(normalized,1) if term in v),0)
        # Don't truncate a text fragment in the middle of a numeric result.
        words=re.findall(r'[A-Za-z][A-Za-z -]{12,67}[A-Za-z]',p['quote'])
        anchor=next((s for s in words if body.count(s)==1 and len(s.split())>=3),'')
        clean['pointers'].append(dict(label=p['label'],page=page,anchor='' if pages else anchor))
    validate(clean)
    return clean


def render(w,d):
    validate(d)
    url=w.get('preprint',{}).get('url',w['source'])
    w.update({k:v for k,v in d.items() if k!='pointers'})
    refs=[]
    for p in d['pointers']:
        dest=url
        if p['page'] and url.startswith('https://arxiv.org/abs/'):
            dest=url.replace('/abs/','/pdf/')+'#page='+str(p['page'])
        elif p['anchor']:
            dest=url+'#:~:text='+quote(p['anchor'])
        refs.append([[p['label'],dest]])
    w['references']=refs
