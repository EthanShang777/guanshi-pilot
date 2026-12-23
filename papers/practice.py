"""Public contribution evidence, always scoped to a verified byline. No contact lists."""
from datetime import date
from urllib.parse import urlsplit
import json
import re
from .edition import ROOT,require,text
from .professional import public_link

BASE=ROOT/'practice.json'
UPDATES=ROOT/'practice-updates.json'
KINDS={'项目关联','公开动态','项目组织','项目发布','代码贡献','研究成果','研究经历'}
SOCIAL={'www.linkedin.com','linkedin.com','twitter.com','x.com'}


def source(url):
    p=urlsplit(url)
    if p.netloc in {'github.com','arxiv.org','aclanthology.org'}:
        pat={'github.com':r'/[\w.-]+/[\w.-]+(?:/(?:pull/\d+|commit/[0-9a-f]{40}|releases/tag/[\w.-]+))?/?',
             'arxiv.org':r'/abs/\d{4}\.\d{4,5}(?:v\d+)?',
             'aclanthology.org':r'/[\w.-]+/?'}[p.netloc]
        require(p.scheme=='https' and len(url)<260 and '?' not in url and '#' not in url
                and '..' not in url and re.fullmatch(pat,p.path,re.ASCII),'invalid project link')
    else:
        public_link(url)
    return p.netloc


def validate(r,today,automatic=False):
    require(set(r)=={'work','name','url','date','kind','project','fact'},'unexpected practice fields')
    for k,n in [('name',90),('work',80),('project',40),('fact',155)]:
        text(r[k],n)
    require(r['kind'] in KINDS,'unknown evidence type')
    host=source(r['url'])
    if automatic or r['date']:
        stamp=date.fromisoformat(r['date'])
        require(stamp<=today,'future activity')
    if r['kind']=='公开动态':
        require(host in SOCIAL and '/in/' not in r['url'],'original social post required')
    if host in SOCIAL:
        require(r['kind'] in ('公开动态','研究经历'),'social post is not a contribution record')
    if r['kind'] in ('代码贡献','项目发布'):
        require(host=='github.com','code provenance')
    require(not re.search(r'\d{7}|@|私信|手机|电话|微信|邮箱|国籍|族裔|创业|融资|离职|跳槽|接触|创始人|创办|合伙人|概率|意向|家庭住址|founder|founding|startup',r['project']+r['fact'],re.I),'not a public work fact')


def attach(people,today):
    roster={(p['work'],p['name']):p for p in people}
    seen=set()
    for f in (BASE,UPDATES):
        if f==UPDATES and not f.exists():
            continue
        for r in json.loads(f.read_text()):
            validate(r,today,f==UPDATES)
            key=r['work'],r['name']
            item=(*key,r['url'].rstrip('/'))
            require(key in roster and item not in seen,'duplicate or unknown contributor')
            seen.add(item)
            roster[key].setdefault('practice',[]).append(r)
    for p in people:
        if p.get('practice'):
            p['practice'].sort(key=lambda r:r['date'],reverse=True)
