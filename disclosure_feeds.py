"""Collect public headlines without credentials. Only validated fields enter the daily ledger."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import html, json, re, subprocess
from urllib.parse import urlsplit

ZONE = timezone(timedelta(hours=8))
FEEDS = {
    'pedaily': 'https://m.pedaily.cn/first',
    'jiemian': 'https://www.jiemian.com/lists/65.html',
    '36kr': 'https://www.36kr.com/newsflashes',
    'cls': 'https://www.cls.cn/subject/10317',
    'qbitai': 'https://www.qbitai.com/feed',
    'ithome': 'https://www.ithome.com/rss/',
}
LINK = {
    'qbitai': r'https://www\.qbitai\.com/\d{4}/\d{2}/\d+\.html',
    'ithome': r'https://www\.ithome\.com/\d+/\d+/\d+\.htm',
    'pedaily': r'https://m\.pedaily\.cn/first/\d+\.shtml',
    'jiemian': r'https://www\.jiemian\.com/article/\d+\.html',
    '36kr': r'https://www\.36kr\.com/newsflashes/\d+',
    'cls': r'https://www\.cls\.cn/detail/\d+',
}
MULTI = re.compile(r'(?:两|二|三|四|多|[2-9])轮融资|[A-H]\d*[+＋]*轮?[、和及/][A-H]\d*[+＋]*轮|系列融资')
STAGE = re.compile(r'(?:Pre-?)?[A-H][0-9+＋]*轮|(?:种子|天使)[+＋]*轮|战略轮?(?=融资)',re.I)

def get(url):
    return subprocess.check_output(['curl','-fsS','--max-filesize','5000000','--max-time','12',url]).decode()

def text(value):
    return html.unescape(re.sub('<[^>]*>', '', value)).strip()

def day(stamp):
    return datetime.fromtimestamp(int(stamp),ZONE).date().isoformat()

def parse(key, data):
    if key in ('qbitai','ithome'):
        import xml.etree.ElementTree as ET
        from email.utils import parsedate_to_datetime
        if '<!DOCTYPE' in data.upper() or '<!ENTITY' in data.upper():
            raise ValueError('Untrusted XML declarations')
        for item in ET.fromstring(data).findall('./channel/item')[:100]:
            url=(item.findtext('link') or '').strip()
            if not re.fullmatch(LINK[key],url):
                continue
            try:
                stamp=parsedate_to_datetime(item.findtext('pubDate') or '')
                if stamp.tzinfo is None:
                    continue
            except (TypeError,ValueError,OverflowError):
                continue
            raw=item.findtext('{http://purl.org/rss/1.0/modules/content/}encoded') or item.findtext('description') or ''
            yield stamp.astimezone(ZONE).date().isoformat(),url,text(item.findtext('title') or ''),text(raw)
        return
    if key=='pedaily':
        for link,title,when,body in re.findall(r'<li data-url="(/first/\d+.shtml)"[^>]*data-title="([^"]+)"[^>]*data-time="([0-9-]+) [^"]+"[^>]*>.*?<div class="txt">(.*?)</div>',data,re.S):
            yield when,'https://m.pedaily.cn'+link,text(title),text(body)
    if key=='36kr':
        for match in re.finditer('"templateMaterial":',data):
            item=json.JSONDecoder().raw_decode(data,match.end())[0]
            if item.get('widgetTitle') and item.get('publishTime') and item.get('itemId'):
                yield day(item['publishTime']//1000),'https://www.36kr.com/newsflashes/'+str(item['itemId']),item['widgetTitle'],text(item.get('widgetContent') or '')
    if key=='cls':
        for when,path,title in re.findall(r'(\d{4}-\d\d-\d\d) \d\d:\d\d.{0,900}?<a class="f-w-b c-222" href="(/detail/\d+)"[^>]*>([^<]+)',data,re.S):
            yield when,'https://www.cls.cn'+path,text(title),''
    if key=='jiemian':
        links=re.findall(r'href="(https://www\.jiemian\.com/article/\d+.html)"[^>]*><span class="newsflash-carousel__title">([^<]+)',data)
        if not links:raise ValueError('missing carousel')
        for link,title in [(u,t) for u,t in links if '融资' in t][:6]:
            if not re.fullmatch(LINK[key],link):continue
            page=get(link)
            stamp=re.search(r'data-article-publish-time="(\d+)"',page)
            body=re.search(r'class="article-content"><p>(.*?)</p>',page,re.S)
            if not stamp or not body:raise ValueError('missing article')
            yield day(stamp[1]),link,text(title),text(body[1])

def observation(key,when,url,title,body):
    from update import COMPANY
    from disclosure_terms import roles, financing_amount, mixed
    if not re.fullmatch(LINK[key],url) or '融资' not in title:return
    date.fromisoformat(when)
    title=title.strip('“”「」 ')
    match=COMPANY.search(title)
    if not match:return
    name=match[1].strip('“”「」 ')
    from disclosure_scope import STAGE as scoped_stage, canonical, MULTIPLE
    stage=scoped_stage.search(title) or STAGE.search(title) or scoped_stage.search(body[:100]) or STAGE.search(body[:65])
    stage=canonical(stage[0]) if stage else ''
    if stage.startswith('战略'):stage='战略轮'
    if key=='jiemian' and (full:=re.search(r'^(?:\d+月\d+日，)?([\w·]{2,25})宣布完成',body)):
        if full[1].startswith(name):name=full[1]
    # RSS may syndicate an existing story. It cannot serve as an independent vote.
    review=bool(key in ('qbitai','ithome') or MULTIPLE.search(body.split('。')[0]) or MULTI.search(title) or re.search(r'拟|计划|寻求|传闻|或将|累计|基金设立|周报|半年内',title.split('，')[0]))
    names,explicit=roles(body)
    actors=[x for x in names if not re.search('某|旗下|投资方|本轮|财务顾问',x)]
    from daily_profile import extract
    row = dict(day=when,url=url,company=name,stage=stage,amount=financing_amount(title.split('，')[0],body),
                investors=actors,review=review,source=key)
    # Reuse only explicit participation in the current report. Old artifacts
    # without this proof are still eligible for source linking, never enrichment.
    if (not review and stage and STAGE.search(title) and name in body and row['amount']
            and not mixed(body) and not MULTI.search(body) and not re.search(r'此前|上一轮|累计|曾经|财务顾问.*追加',body)):
        row['currentInvestors']=[x for x in explicit if x in actors]
    if not review and (hint := extract(name,'',body)):
        row['profileHint']=hint
    return row

def collect(key):
    rows=[]
    count=0
    try:
        for item in parse(key,get(FEEDS[key])):
            count+=1
            row=observation(key,*item)
            if row:rows.append(row)
        if not count and key!='jiemian':raise ValueError('empty list')
        status='ok'
    except Exception as exc:
        status=type(exc).__name__
    return dict(status=status,scanned=count,rows=rows)

def scan():
    with ThreadPoolExecutor(max_workers=4) as pool:
        report=dict(zip(FEEDS,pool.map(collect,FEEDS)))
    for key,part in report.items():
        print(key,part['status'],part['scanned'],len(part['rows']))
    return report

if __name__=='__main__':
    report=scan()
    Path('feed.json').write_text(json.dumps(report,ensure_ascii=False))
    if not any(part['status']=='ok' for part in report.values()):raise SystemExit(1)
