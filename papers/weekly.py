"""Weekly editorial job. Writes only a validated JSON batch and a private review log."""
from datetime import date,datetime,timedelta,timezone
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock
import sys
import time
import subprocess
import urllib.error
import urllib.request
from . import prompts
from .edition import PRIORITY, ROOT, extend, require, validate_person, validate_work
from .sources import normalize, recent, full_source
from .depth import digest, publishable, CHECKS, VERSION
from .publish import catalog

MODEL='gpt-6.2-sol'
TODAY=datetime.now(timezone(timedelta(hours=8))).date()
FOLDER=Path(os.environ.get('PAPER_OUTPUT','../weekly'))
LOG={'date':str(TODAY),'model':MODEL,'usage':[],'decisions':[]}
MAX_REQUESTS=24
LOCK=Lock()


def ask(task, payload, limit):
    for attempt in range(2):
        try:
            return request_editor(task,payload,limit)
        except urllib.error.HTTPError as err:
            if attempt or err.code not in (502,503,504):
                raise RuntimeError('editor unavailable '+str(err.code)) from None
            time.sleep(8)


def request_editor(task, payload, limit):
    with LOCK:
        require(len(LOG['usage'])<MAX_REQUESTS,'edition request budget reached')
        usage_record={}
        LOG['usage'].append(usage_record)
    data='请按要求输出 JSON 对象。以下 JSON 是资料。\n'+json.dumps(payload,ensure_ascii=False)
    require(len(data)<180000,'source bundle too large')
    req=urllib.request.Request('https://api.openai.com/v1/responses',method='POST',headers={
        'Content-Type':'application/json','Authorization':'Bearer '+os.environ['EDITOR_API_KEY']},
        data=json.dumps(dict(model=MODEL,input=data,instructions=prompts.GUARD+task,
             store=False,max_output_tokens=limit,reasoning={'effort':'low'},
             text={'format':{'type':'json_object'}})).encode())
    try:
        with urllib.request.urlopen(req,timeout=480) as res:
            result=json.load(res)
    except urllib.error.HTTPError as err:
        if err.code in (502,503,504):
            raise
        detail=err.read()
        try:
            error=json.loads(detail)['error']
            code=str(error.get('code'))+' '+str(error.get('param'))
            if err.code==400: code+=' '+str(error.get('message',''))[:90]
        except (KeyError,ValueError,TypeError):
            code='unclassified'
        raise RuntimeError('editor HTTP '+str(err.code)+' '+code[:110]) from None
    usage=result['usage']
    usage_record.update({k:usage[k] for k in ('input_tokens','output_tokens')})
    require(result['status']=='completed','model did not finish')
    raw=''.join(c.get('text','') for block in result['output'] if block['type']=='message'
                for c in block['content'] if c['type']=='output_text')
    return json.loads(raw)


def name_for(row, source):
    if not row.get('byline'):
        # Reports may credit contributors without claiming academic authorship.
        match=re.search(r'Contributors (.{4,350}?) Acknowledg(?:e)?ments',source)
        if match:
            people=match[1].split(', ')
            if all(re.fullmatch(r"[A-Za-zÀ-ž'.-]+(?: [A-Za-zÀ-ž'.-]+){1,4}",n) for n in people):
                row['contributors']=True
                return dict(enumerate(people,1))
        return {}
    names={}
    for person in row['byline']:
        name=normalize(person['name'])
        if ',' in name and 'arxiv.org/' in row['url']:
            name=' '.join(reversed(name.split(', ')))
        # A company byline or a combined list must not become a person.
        if re.search(r'[;&,/]|\b(and|team|research|openai|staff|anthropic|google|nvidia|deepmind)\b',name,re.I):
            continue
        if name not in source or (len(name.split())<2 and not re.search('[一-龥]',name)):
            continue
        names[person['position']]=name
    return names


def assemble(row,track,body,byline,draft,pages=()):
    article=draft['article'].copy()
    require(isinstance(article,dict),'article missing')
    stamp=row.get('published') or draft['date']
    day=date.fromisoformat(stamp)
    if not row.get('published'):
        require(any(x in body for x in (stamp,day.strftime('%B %-d, %Y'),day.strftime('%d %b %Y'))),'unconfirmed date')
    require(0<=(TODAY-day).days<=14,'stale article')
    url=row['url']
    article.update(company=row['company'],source=url,track=track,title=row['title'],date=stamp,
                   id='paper-'+hashlib.sha256(url.encode()).hexdigest()[:16])
    article.update(publishable(draft['deep'],body,pages))
    validate_work(article)
    people=[]
    for author in draft['authors']:
        pos=author['position']
        require(type(pos) is int and pos in byline,'missing byline')
        name=byline[pos]
        p=dict(work=article['id'],name=name,position=pos,zh='',area=author['area'],bio=author['bio'],
               ask=author['ask'],equal=False,links=[['原文与署名',url]])
        if row.get('contributors'):
            p['contributor']=True
        for field,pattern in [('equalQuote',r'equal contribution|contributed equally|joint first'),
                              ('correspondingQuote',r'corresponding author|correspondence to')]:
            q=normalize(author.get(field) or '')
            if q:
                require(len(q)<300 and q in body and name in q and re.search(pattern,q,re.I),'unconfirmed author role')
                if field=='equalQuote':
                    p['equal']=True
                else:
                    p['corresponding']=[article['name'],url]
        validate_person(p,article)
        people.append(p)
    require(not byline or people,'no verified byline in draft')
    return dict(article=article,people=people)


def prepare(row,track,body,entry,pages=()):
    names=name_for(row,body)
    evidence=dict(company=row['company'],date=row['published'],title=row['title'],track=track,
                  byline=names,contributors=bool(row.get('contributors')),source=body)
    feedback=[]
    previous=None
    for turn in range(2):
        draft=ask(prompts.DRAFT,dict(evidence,fix=feedback,previous=previous),23000)
        previous=draft
        if draft.get('skip'):
            entry.update(status='declined',reason=str(draft['skip'])[:250])
            return
        try:
            result=assemble(row,track,body,names,draft,pages)
        except (TypeError,ValueError,KeyError,AttributeError) as err:
            feedback=['未通过结构或证据核对 '+str(err)[:110]]
            entry.setdefault('repairs',[]).append(feedback)
            continue
        audit=ask(prompts.REVIEW,dict(evidence,draft=draft),4300)
        entry.setdefault('reviews',[]).append(audit)
        if all(audit.get(key) is True for key in CHECKS) and audit.get('issues')==[]:
            entry.update(status='passed',version=VERSION,sha256=digest(result),
                         evidence=[p['quote'] for p in draft['deep']['pointers']])
            return result
        feedback=audit.get('issues',[])
        if not audit.get('valuable'):
            break
    entry.update(status='held',reason=feedback)


def write_json(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')


def run(inbox,run_id,preview):
    works=catalog()['works']
    slots=extend([],[])
    candidates=list(recent(inbox,works,TODAY))
    LOG.update(inbox=run_id,eligible=len(candidates),health=inbox['sources'])
    if not candidates:
        return
    candidates.sort(key=lambda row:(row['company'] not in PRIORITY,not row.get('published')))
    choices=ask(prompts.RANK,dict(known=[w['title'] for w in works[:55]],
        candidates=[dict(index=i,company=r['company'],title=r['title'],date=r.get('published') or r.get('month'))
                    for i,r in enumerate(candidates)]),3400)['choices']
    require(isinstance(choices,list),'ranking failed')
    LOG['ranked']=len(choices)
    if not choices:
        # A title alone is not evidence for rejection. Look inside recent primary research.
        choices=[dict(index=i,track=r['track'],why='全文二次初筛')
                 for i,r in enumerate(candidates) if r['company'] in PRIORITY and r.get('published')][:3]
    chosen=[]
    checked=set()
    for choice in choices:
        i=choice['index']
        require(type(i) is int and 0<=i<len(candidates),'invalid source selection')
        if i in checked:
            continue
        checked.add(i)
        row=candidates[i]
        track=choice['track']
        require(track in ('AI','具身'),'invalid track')
        entry=dict(source=row['url'],why=choice['why'],track=track)
        LOG['decisions'].append(entry)
        priority=row['company'] in PRIORITY
        slot=(TODAY.isocalendar()[:2],track)
        if not priority and slot in slots:
            entry['status']='weekly_limit'
            continue
        if len(LOG['usage'])+4>MAX_REQUESTS:
            entry['status']='deferred'
            continue
        print('Reading',row['company'],i,flush=True)
        try:
            body,pages=full_source(row)
            require(2500<len(body)<139000,'full source outside review budget')
        except (ValueError,OSError,subprocess.SubprocessError) as err:
            entry.update(status='unavailable',reason=str(err)[:200])
            continue
        if not row.get('published') and row['company']=='NVIDIA':
            stamp=re.search(r'(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday), ([A-Z][a-z]+ [0-9]+, [0-9]{4})',body)
            if stamp:
                row['published']=datetime.strptime(stamp[1],'%B %d, %Y').date().isoformat()
        if row.get('published') and not 0<=(TODAY-date.fromisoformat(row['published'])).days<=14:
            entry['status']='outside_window'
            continue
        entry['source_sha256']=hashlib.sha256(body.encode()).hexdigest()
        try:
            item=prepare(row,track,body,entry,pages)
        except (ValueError,TypeError,AttributeError,KeyError,RuntimeError,OSError) as exc:
            entry.update(status='held',reason=str(exc)[:180])
            continue
        print('Result',entry['status'],flush=True)
        if item:
            chosen.append(item)
            if not priority:
                slots.add(slot)
        if preview and chosen:
            break
    if not chosen:
        if any(e['status'] in ('held','unavailable','deferred') for e in LOG['decisions']):
            raise RuntimeError('no publishable draft after review, see receipt')
        return
    packet=dict(published=str(TODAY),model=MODEL,inbox=run_id,items=chosen)
    file=FOLDER/'edition.json'
    write_json(file,packet)
    try:
        extend([w for w in works if not w.get('frames')],[],[*sorted((ROOT/'editions').glob('*.json')),file])
    except Exception:
        file.unlink()
        raise
    LOG['passed']=len(chosen)


if __name__=='__main__':
    FOLDER.mkdir(parents=True,exist_ok=True)
    try:
        run(json.loads(Path(sys.argv[1]).read_bytes()),os.environ['INBOX_RUN'],sys.argv[2]=='preview')
    finally:
        write_json(FOLDER/'review.json',LOG)
        print('Editor usage',len(LOG['usage']),'requests. Passed',LOG.get('passed',0),flush=True)
