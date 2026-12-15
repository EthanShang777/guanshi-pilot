"""Public research inbox. This parser accepts data only, and never fetches submitted URLs."""
from datetime import date, datetime, timedelta
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
from ipaddress import ip_address
from research_updates import STATES, check_update, original, source_key

from reader import TOPICS
from research_cycle import FIRST, WEEK, check_daily, check_week, missing, require

REPO = 'EthanShang777/guanshi-pilot'
ISSUE = 47
AUTHOR = 110958536
SCHEMA = 'guanshi.research.v1'
SHANGHAI = ZoneInfo('Asia/Shanghai')


def fields(obj, required, optional=()):
    require(type(obj) is dict and set(required.split()) <= obj.keys() <=
            set(required.split()) | set(optional), 'invalid research fields')


def clean(value, limit=240, minimum=1):
    require(isinstance(value,str) and minimum<=len(value.strip())<=limit
            and not re.search(r'[\x00-\x1f<>]|__BRIEF_DATE__',value),'invalid research text')
    return value.strip()


def day_key(value):
    require(re.fullmatch(r'\d{4}-\d{2}-\d{2}',clean(value,10)), 'use YYYY-MM-DD')
    return date.fromisoformat(value)


def link(value):
    u = clean(value,1800)
    p = urlsplit(u)
    require(p.scheme=='https' and p.hostname and '.' in p.hostname and not p.username
            and not p.password and not re.search(r'[\s\\]',u)
            and not re.search(r'(?i)[?&](signature|token|access_token|x-amz-signature|key|sig|auth)=',u),
            'expected a public HTTPS source')
    require(original(u), 'cite the primary material, not a discovery service')
    host=p.hostname.rstrip('.').lower()
    require(not host.endswith(('.local','.localhost','.internal')), 'public link required')
    try:
        address=ip_address(host)
    except ValueError:
        require(not host.split('.')[-1].isdigit(),'invalid hostname')
    else:
        require(address.is_global,'public link required')
    return u


def unique(pairs):
    result = dict(pairs)
    require(len(result)==len(pairs),'duplicate JSON fields')
    return result


def envelope(comment, day):
    require(comment['issue_url']==f'https://api.github.com/repos/{REPO}/issues/{ISSUE}'
            and comment['user']['id']==AUTHOR and type(comment['id']) is int
            and comment['created_at']==comment['updated_at'], 'unexpected or edited comment')
    stamp = datetime.fromisoformat(comment['created_at'].replace('Z','+00:00'))
    require(stamp.astimezone(SHANGHAI).date()==day,'not a current delivery')
    m = re.fullmatch(r'\s*```json[ \t]*\r?\n(.*?)\r?\n```\s*',comment['body'],re.S)
    require(m and len(comment['body'])<=65000,'expected one JSON block')
    data = json.loads(m[1],object_pairs_hook=unique)
    fields(data,'schema date daily weekly',('notice','updates'))
    require(data['schema']==SCHEMA and day_key(data['date'])==day,'wrong schema or delivery day')
    require(type(data['daily']) is list and len(data['daily'])<=6 and
            type(data['weekly']) is list and len(data['weekly'])<=6, 'invalid item count')
    if 'updates' in data:
        require(type(data['updates']) is list and 1<=len(data['updates'])<=4 and
                not data['daily'] and not data['weekly'] and 'notice' not in data,
                'updates must be an independent packet')
    require((data['daily'] or data['weekly'] or data.get('notice') or data.get('updates')) and
            not (data['daily'] and data.get('notice')), 'empty or contradictory submission')
    return data


def weekly(raw, day, comment_id):
    fields(raw,'week topic question lead check events')
    topic = raw['topic']
    week = day_key(raw['week'])
    require(topic in TOPICS and FIRST<=week<=day and week.weekday()==0, 'invalid week or topic')
    require(type(raw['events']) is list and 2<=len(raw['events'])<=14, 'need two weekly sources')
    events = []
    for e in raw['events']:
        fields(e,'date title summary attribute source url')
        d=day_key(e['date'])
        require(week-WEEK<=d<week,'outside coverage')
        events.append(dict(title=clean(e['title'],105),summary=clean(e['summary'],1100,24),
            date=str(d),attribute=clean(e['attribute'],55),company='',sub='本周证据',
            sources=[dict(title=d.strftime('%m.%d ')+clean(e['source'],100),url=link(e['url']))]))
    title=clean(raw['question'],82)
    lead=clean(raw['lead'],950,40)
    check=clean(raw['check'],400,12)
    rid=f'{week}-{topic}'
    row=dict(title=TOPICS[topic]+'｜'+title,question=title,topic=topic,week=str(week),
             start=str(week-WEEK),end=str(week-timedelta(days=1)),published=str(day),
             reading_lead=lead,summary=lead+' '+check,check=check,events=events,
             lead_evidence=events[0]['title'],sources=[e['sources'][0] for e in events],
             dotsComment=comment_id)
    if week<day:
        row['backfilled']=str(day)
    check_week(rid,row,day)
    return rid,row


def brief(raw, reports):
    fields(raw,'topic prior question read check terms lens sources',('anchor','deal','impacts'))
    topic=raw['topic']
    rid=f'{day_key(raw["prior"])}-{topic}'
    require(topic in TOPICS and rid in reports,'unknown weekly reference')
    report=reports[rid]
    anchor=raw.get('anchor') or report.get('lead_evidence') or report['events'][0]['title']
    require(type(raw['terms']) is list and 1<=len(raw['terms'])<=15 and
            type(raw['sources']) is list and 1<=len(raw['sources'])<=6,'invalid lens or source count')
    refs=[]
    for s in raw['sources']:
        fields(s,'date title url')
        refs.append(dict(title=clean(s['title'],80),date=str(day_key(s['date'])),url=link(s['url'])))
    latest=max(s['date'] for s in refs)
    require(latest>=report['week'],'need new evidence after the weekly period')
    require(any(s['date']==latest and source_key(s['url']) not in {source_key(z['url']) for z in report['sources']}
                for s in refs),'do not redate the weekly evidence')
    row=dict(topic=topic,report=rid,evidence=clean(anchor),question=clean(raw['question'],92),
             read=clean(raw['read'],800,45),check=clean(raw['check'],360,12),sources=refs,
             lenses=[dict(terms=[clean(t,24,2) for t in raw['terms']],text=clean(raw['lens'],360,12))])
    if 'deal' in raw:
        fields(raw['deal'],'id company name')
        row['deal']={k:clean(v,120) for k,v in raw['deal'].items()}
    if 'impacts' in raw:
        require(type(raw['impacts']) is list and 1<=len(raw['impacts'])<=3,'one to three weekly comparisons')
        effects=[]
        for x in raw['impacts']:
            fields(x,'report state why')
            require(x['state'] in STATES and x['state']!='follow','invalid assessment')
            effects.append(dict(report=clean(x['report'],64),state=x['state'],why=clean(x['why'],68,6)))
        row['impacts']=effects
    return row


def fingerprint(row):
    return sha256(json.dumps(row,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def append_updates(archive, issue, reports, packet, day, cid):
    from research_updates import identity, combined
    require(issue['date']==str(day), 'deliver the morning issue before a supplement')
    existing=combined(archive,issue)
    known={identity(item):item for item in existing}
    covered={source_key(s['url']) for item in existing for s in item['sources']}
    titles={item['question'] for item in existing}
    pending=[]
    for raw in packet['updates']:
        # Use the regular briefing validator; never accept private profile data, arbitrary
        # paths, markup, or actor/financing links supplied by a news feed.
        fields(raw,'topic prior question read check terms lens sources impacts',('anchor',))
        row=dict(brief(raw,reports),edition=str(day),kind='update',dotsComment=cid)
        check_update(row,reports)
        key=identity(row)
        if key in known:
            prior=known[key]
            require(prior.get('kind')=='update' and dict(row,dotsComment=None,discovery=None)==dict(prior,dotsComment=None,discovery=None),
                    'already covered or conflicting event')
            continue
        require(row['question'] not in titles,'duplicate research question')
        require(key not in covered,'already covered original')
        covered.update(source_key(s['url']) for s in row['sources'])
        known[key]=row
        titles.add(row['question'])
        pending.append(row)
    require(len(pending)+sum(x.get('kind')=='update' and x['edition']==str(day) for x in archive)<=6,
            'too many updates for one day')
    archive.extend(pending)


def integrate(reports, issue, comment, day, *, archive=None):
    """One atomic packet. Never overwrite a published week or a Dots daily edition."""
    packet=envelope(comment,day)
    cid=comment['id']
    if packet.get('updates'):
        require(archive is not None, 'no history store')
        append_updates(archive,issue,reports,packet,day,cid)
        return reports,issue
    changed=dict(reports)
    if packet['weekly']:
        periods={w['week'] for w in packet['weekly']}
        topics={w['topic'] for w in packet['weekly']}
        require(len(periods)==1 and len(topics)==len(packet['weekly']), 'one issue, distinct topics')
        period=next(iter(periods))
        due=set(missing(reports,day).get(period,[]))
        if due:
            require(due==topics,'send every missing topic for this week together')
        for raw in packet['weekly']:
            rid,row=weekly(raw,day,cid)
            saved=reports.get(rid)
            if saved is not None:
                require(saved.get('dotsComment') and dict(row,dotsComment=saved['dotsComment'])==saved,
                        'cannot replace a published weekly report')
            else:
                changed[rid]=row
        changed=dict(sorted(changed.items(),key=lambda pair:pair[1]['week'],reverse=True))
    new=issue
    if packet['daily'] or packet.get('notice'):
        items=[brief(b,changed) for b in packet['daily']]
        require(len({b['topic'] for b in items})==len(items),'duplicate daily topic')
        require(issue['date']<=str(day),'cannot roll back a newer edition')
        key=fingerprint(dict(items=items,notice=packet.get('notice')))
        if issue['date']==str(day) and issue.get('dotsComment'):
            require(issue.get('dotsFingerprint')==key,'cannot replace an accepted daily packet')
            return changed,issue
        # Do not reissue yesterday's news with a new headline or a tracking query.
        covered={source_key(s['url']) for v in archive or [] for s in v['sources']}
        # The hand-edited migration issue may already cite the same release in a different topic.
        kept_topics={v['topic'] for v in items}
        for previous in issue['items']:
            if issue['date']!=str(day) or previous['topic'] in kept_topics:
                covered.update(source_key(s['url']) for s in previous['sources'])
        leads=[source_key(b['sources'][0]['url']) for b in items]
        require(len(set(leads))==len(leads) and covered.isdisjoint(leads),'reused daily source')
        require(not any(r['read']==b['read'] or r['question']==b['question']
                        for r in issue['items'] for b in items),'do not recycle a prior judgment')
        new=dict(date=str(day),items=items,dotsComment=cid,dotsFingerprint=key)
        if issue['date']==str(day) and issue['items']:
            # Preserve a same-day, pre-migration hand edition on the first cloud delivery.
            require(items,'cannot replace existing articles with a notice')
            new['items']=items+issue['items']
        elif not items:
            new['notice']=clean(packet['notice'],360,18)
        check_daily(new,changed)
        for item in items:
            check_update(dict(item,edition=str(day),kind='daily'),changed)
    return changed,new
