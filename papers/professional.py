"""Weekly public-source checks. A role or a move is never evidence of intent."""
from datetime import date, timedelta
import json
from urllib.parse import urlsplit
import re
from .edition import ROOT, require, text

FILE=ROOT/'signals.json'


def public_link(url):
    p=urlsplit(url)
    require(p.scheme=='https' and len(url)<320 and not p.fragment and not p.query
            and re.fullmatch(r'/[a-zA-Z0-9.~_/-]+',p.path) and '..' not in p.path,'profile URL')
    host=p.netloc
    require(re.fullmatch(r'[a-z0-9-]+(?:\.[a-z0-9-]+)+',host),'profile host')
    if host in ('linkedin.com','www.linkedin.com'):
        require(re.fullmatch('/(in|posts)/[A-Za-z0-9_-]+/?',p.path),'LinkedIn public profile or post only')
    elif host in ('x.com','twitter.com'):
        require(re.fullmatch(r'/\w+/status/\d+',p.path),'original post required')
    elif host=='github.com':
        require(re.fullmatch('/[a-zA-Z0-9-]+/?',p.path),'personal GitHub only')
    else:
        require(host in {'openai.com','www.anthropic.com','deepmind.google','research.nvidia.com',
                         'research.google','www.figure.ai','www.pi.website','www.deepseek.com'}
                or host.endswith(('.github.io','.edu','.edu.cn','.ac.uk','.ac.jp','.edu.sg','.ethz.ch')),'unsupported profile host')
    return host


def validate(r):
    require(set(r)=={'work','name','status','org','fact','title','url','checked','announced'},'profile fields')
    require(r['status'] in ('background','founded','intent'),'profile status')
    public_link(r['url'])
    for field,n in [('org',55),('fact',140),('title',22),('name',90),('work',80)]:
        text(r[field],n)
    require(not re.search(r'\d{7}|@|私信|手机|电话|微信|邮箱|国籍|族裔|概率|可能创业|疑似',r['fact']+r['org']),'speculation or personal contact')
    checked=date.fromisoformat(r['checked'])
    if r['status']=='intent':
        require(0<=(checked-date.fromisoformat(r['announced'])).days<=90 and
                re.search('筹备|找.*联合创始人|寻找合伙人|筹建',r['fact']),'no dated statement')
    else:
        require(not r['announced'],'unexpected announcement')
        if r['status']=='background':
            require(not re.search('创业|创始|创办|筹备|意向|离职|合伙人',r['fact']),'background only')
        else:
            require(re.search('创办|创始人',r['fact']),'no founding evidence')


def apply(people, today):
    if not FILE.exists():
        return
    by_key={(p['work'],p['name']):p for p in people}
    seen=set()
    for r in json.loads(FILE.read_text()):
        validate(r)
        key=(r['work'],r['name'])
        require(key not in seen and key in by_key,'unknown or duplicate person')
        seen.add(key)
        p=by_key[key]
        if r['status']=='intent' and (today-date.fromisoformat(r['announced'])).days>90:
            continue
        prev=p.get('profile')
        if prev and prev['status']=='founded' and r['status']=='background':
            continue
        if prev and prev['url']!=r['url']:
            p['prior']=prev
        p['profile']=r
