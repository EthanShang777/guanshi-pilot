"""Persist observations by platform day. Feed order is never a leaderboard."""
import re
from datetime import timedelta
from urllib.parse import urlsplit

PH='https://www.producthunt.com/leaderboard/daily/'
MIRROR='https://raw.githubusercontent.com/ViggoZ/producthunt-daily-hot/main/data/producthunt-daily-'
WEEK='https://github.com/trending?since=weekly'

def due(rule,status,now):
    day=now.date()
    slot='pm' if now.hour>=16 else 'am'
    if status.get('attempt')==str(day):
        if 'retryAfterHour' in rule:
            # Allow one catch-up after UTC midnight, even if both runs are in the am slot.
            return (day.weekday() in rule['weekdays']
                    and not status.get('retried') and now.hour>=rule['retryAfterHour']
                    and (status.get('ok') is False or status.get('asOf')!=str(day)))
        return rule.get('twice',False) and slot=='pm' and status.get('slot')=='am'
    if day.month in rule.get('dailyMonths',[]):return True
    if 'weekdays' in rule:return day.weekday() in rule['weekdays']
    if 'weekday' in rule:return day.weekday()==rule['weekday']
    return True

def store(data,kind,day,link,rows,stamp):
    if len(rows)<5 or len({r['url'] for r in rows})!=len(rows):
        raise ValueError('Incomplete or duplicate ranking')
    if any(not isinstance(r['score'],int) or r['score']<0 or not r['name'] for r in rows):
        raise ValueError('Invalid metric')
    records=data.setdefault('boards',{}).setdefault(kind,[])
    record=dict(date=str(day),url=link,rows=rows,captured=stamp)
    records[:]=sorted([record]+[x for x in records if x['date']!=str(day)],key=lambda r:r['date'],reverse=True)[:(8 if kind=='week' else 14)]

def github(doc,week=False):
    period='this week' if week else 'today'
    if not doc.title or period not in doc.title.text:raise ValueError('Wrong GitHub period')
    for a in doc.select('article.Box-row'):
        href=a.h2.a['href']
        stars=re.search(r'([\d,]+) stars? '+period,' '.join(a.stripped_strings))
        if not stars or not re.fullmatch(r'/[\w.-]+/[\w.-]+',href):raise ValueError('Invalid GitHub row')
        lang=a.select_one('[itemprop=programmingLanguage]')
        total=a.select_one('a[href$="/stargazers"]')
        yield dict(url='https://github.com'+href,name=href[1:],score=int(stars[1].replace(',','')),
                   language=lang.get_text(strip=True) if lang else '',
                   total=int(total.get_text(strip=True).replace(',','')) if total else None,
                   summary=a.p.get_text(' ',strip=True)[:170] if a.p else '')

def product_url(url):
    u=urlsplit(url)
    if u.netloc not in ('','www.producthunt.com') or not re.fullmatch(r'/(products|posts)/[\w.-]+/?',u.path):
        raise ValueError('Invalid Product Hunt link')
    return 'https://www.producthunt.com'+u.path.rstrip('/')

def official(doc,day):
    title=day.strftime('%B %d, %Y').replace(' 0',' ')
    if not doc.h1 or title not in doc.h1.get_text(' ',strip=True):raise ValueError('Wrong Product Hunt day')
    rows=[]
    for a in doc.select('a[href*="/products/"],a[href*="/posts/"]'):
        m=re.match(r'^(\d+)\.\s*(.+)$',a.get_text(' ',strip=True))
        if not m:continue
        if int(m[1])!=len(rows)+1:raise ValueError('Rank gap')
        values=[]
        for box in list(a.parents)[:7]:
            if len(box.select('a[href*="/products/"]'))>3:raise ValueError('Ambiguous card')
            values=[s.strip() for s in box.stripped_strings if re.fullmatch(r'[\d,]+',s.strip())]
            if len(values)==1:break
        else:raise ValueError('No points')
        if len(values)!=1:raise ValueError('Ambiguous points')
        rows.append(dict(name=m[2][:120],url=product_url(a['href']),score=int(values[0].replace(',',''))))
        if len(rows)==10:break
    if len(rows)!=10:raise ValueError('Incomplete official top 10')
    return rows

def community(text,day):
    # This is a separate list ordered by votes, dated by publication, not the file name.
    pairs=[]
    for section in re.split(r'^## ',text,flags=re.M)[1:]:
        head=re.match(r'\[(\d+)\. (.+?)\]\((https://www.producthunt.com/[^ )]+)\)',section)
        votes=re.search(r'\*\*票数\*\*[^\d\n]*([\d,]+)',section)
        date=re.search(r'发布时间\*\*.(\d+)年(\d+)月(\d+)日',section)
        if not (head and votes and date):continue
        if tuple(map(int,date.groups()))!=(day.year,day.month,day.day):continue
        pairs.append(dict(name=head[2][:120],url=product_url(head[3]),score=int(votes[1].replace(',',''))))
    return sorted(pairs,key=lambda r:-r['score'])[:10]

def hunt(data,fetch,soup,now):
    from zoneinfo import ZoneInfo
    day=now.astimezone(ZoneInfo('America/Los_Angeles')).date()-timedelta(days=1)
    if any(r['date']==str(day) for r in data.get('boards',{}).get('ph',[])):
        return 'ph',data['boards']['ph'][0]['date']
    link=PH+f'{day.year}/{day.month}/{day.day}'
    try:
        rows=official(soup(fetch(link)),day)
        store(data,'ph',day,link,rows,now.isoformat())
        return 'ph',str(day)
    except Exception as exc:
        print('Official day unavailable',type(exc).__name__)
    link=MIRROR+str(day+timedelta(days=1))+'.md'
    rows=community(fetch(link),day)
    store(data,'votes',day,link,rows,now.isoformat())
    return 'votes',str(day)
