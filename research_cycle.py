"""Inputs, publication guards and readback for the scheduled research editor (Shanghai)."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from reader import TOPICS, event_url, body_sections

HARDWARE = date(2026, 12, 28)
FIRST = date(2026, 10, 5)
WEEK = timedelta(days=7)
EDITOR = date(2026, 12, 15)
def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def read(path):
    return json.loads(Path(path).read_bytes())


def missing(reports, day):
    week = FIRST
    due = {}
    while week <= day:
        absent = [topic for topic in TOPICS if (week>=HARDWARE or topic!='ai-hardware')
                  and f"{week}-{topic}" not in reports]
        if absent:
            due[str(week)] = absent
        week += WEEK
    return due


def require(ok, error):
    if not ok:
        raise ValueError(error)


def sources(entries):
    urls = set()
    for item in entries:
        u = item["url"]
        s = urlsplit(u)
        require(item["title"].strip() and s.scheme == 'https' and s.hostname and not s.username
                and not s.password and not re.search(r'[\s\\]',u), "invalid source: "+u)
        urls.add(u)
    require(urls, "missing sources")
    return urls


def check_week(rid, r, day):
    w = date.fromisoformat(r["week"])
    pub = date.fromisoformat(r["published"])
    require(w.weekday()==0 and w <= pub <= day and rid == f'{w}-{r["topic"]}'
            and r['topic'] in TOPICS and (r['topic']!='ai-hardware' or w>=HARDWARE), "invalid issue: "+rid)
    require((r["start"],r["end"]) == (str(w-WEEK),str(w-timedelta(days=1))), "coverage: "+rid)
    require((r.get("backfilled") == str(pub) if pub>w else not r.get("backfilled")), "backfill: "+rid)
    for key in ("check","question","summary","reading_lead","title"):
        require(r[key].strip(),rid+" "+key)
    titles, urls = set(), set()
    for e in r["events"]:
        require(r["start"] <= e["date"] <= r["end"] and date.fromisoformat(e["date"]) < w,
                "outside period: "+rid+" "+e["title"])
        require(e["summary"].strip() and e["title"] not in titles and e["attribute"] and
                'company' in e and e["sub"], "event: "+rid)
        titles.add(e["title"])
        urls.update(sources(e["sources"]))
    require(len(titles)>=2 and len(urls)>=2 and urls == sources(r["sources"])
            and r["lead_evidence"] in titles, "evidence: "+rid)


def check_daily(issue, reports):
    stamp = date.fromisoformat(issue["date"])
    seen = set()
    require(issue["items"] or issue.get('notice','').strip(), "explain a day without evidence")
    for item in issue['items']:
        topic = item['topic']
        r = reports[item["report"]]
        require(topic in TOPICS and topic==r['topic'] and r['week']<=issue["date"]
                and (r.get('published') or r['week'])<=issue["date"], "wrong issue: "+topic)
        require(len([e for e in r['events'] if e['title']==item['evidence'] and e.get('sources')])==1,
                "missing weekly anchor: "+topic)
        require(item['question'] not in seen and all(item[k].strip() for k in ('question','read','check')),
                "missing or repeated judgment: "+topic)
        seen.add(item['question'])
        sources(item['sources'])
        newest = max(date.fromisoformat(s['date']) for s in item['sources'])
        require(0 <= (stamp-newest).days <= 2 and str(newest)>r['end'], "stale or future source: "+topic)
        require(item['lenses'] and all(a["text"].strip() and a['terms'] and
            all(isinstance(t,str) and len(t.strip())>=2 for t in a['terms']) for a in item['lenses']),
            "missing watch interpretation: "+topic)
        if deal := item.get('deal'):
            require(deal['name'] and all(re.fullmatch('[a-f0-9]{24}',deal[k]) for k in ('company','id')),
                    "bad deal identity: "+topic)


def validate(reports, issue, day):
    due = missing(reports,day)
    require(not due,"missing issues "+str(due))
    for rid,r in reports.items():
        if r.get('backfilled') or r['week']>=str(EDITOR):
            check_week(rid,r,day)
    require(issue['date']==str(day),"daily issue due "+str(day))
    check_daily(issue,reports)


def verify(read_file, reports, issue):
    home = read_file("index.html").decode()
    require(json.loads(read_file("records/answer-research.json")) == reports,"public index mismatch")
    require(json.loads(read_file("records/research-daily.json")) == issue,"public daily mismatch")
    require('data-edition="'+issue["date"]+'"' in home,'stale homepage')
    for item in issue['items']:
        r = reports[item["report"]]
        e = next(e for e in r['events'] if e['title']==item['evidence'])
        require(escape(item["question"]) in home and event_url(item["report"],e) in home,
                "missing daily evidence "+item["topic"])
        require(all(escape(s['url']) in home for s in item['sources']),"missing daily source")
        if deal := item.get('deal'):
            require("deal.html?id="+deal['id'] in home and "company:"+deal['company'] in home,
                    "wrong financing link "+deal['name'])
    from research_updates import load as followups, impact_list, identity
    updates=followups(reports,issue)
    require(json.loads(read_file('records/research-updates.json'))==updates,'updates mismatch')
    groups=impact_list(updates)
    related=json.loads(read_file('records/research-relations.json'))
    targets={'report-'+rid+'.html#update-'+identity(row)
             for rid,pairs in groups.items() for row,_ in pairs}
    require(all(item['href'] in targets for refs in related.values() for item in refs),
            'stale link from company or investment')
    for item in issue['items']:
        if deal:=item.get('deal'):
            for key in ['deal:'+deal['id'],'company:'+deal['company']]:
                require(any(x['href'].endswith('#update-'+identity(item)) for x in related.get(key,[])),
                        'missing direct research link '+key)
    for extra in updates:
        if extra['edition']==issue['date']:
            require('report-'+extra['report']+'.html#update-'+identity(extra) in home,
                    'missing direct follow-up link')
            require(escape(extra['question']) in home and all(escape(s['url']) in home for s in extra['sources']),
                    'missing same-day research update')
    directory = read_file("reports.html").decode()
    latest = max(r['week'] for r in reports.values())
    def article(pair):
        rid,r = pair
        url = 'report-'+rid+'.html'
        require(url in directory,"missing directory item "+rid)
        recent={issue['date'],str(today())}
        if (r.get('bodyPublished') in recent or r.get('published') in recent or r['week']==latest
                or any(x['edition']==issue['date'] for x,_ in groups[rid])):
            html = read_file(url).decode()
            require(all(section in html for _,_,section in body_sections(rid,r)),
                    "missing article or anchor "+rid)
            for row,impact in groups[rid]:
                require('id="update-'+identity(row)+'"' in html and escape(impact['why']) in html,
                        'missing follow-up for '+rid)
            require(escape(r['reading_lead']) in html and all(event_url(rid,e).split('#')[1] in html
                    for e in r['events']),"missing article or anchor "+rid)
            require(all(escape(s['url']) in html for s in r['sources']),"missing source "+rid)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(article,reports.items()))
    print("Verified",issue["date"],len(issue["items"]),"judgments,",
          sum(x['kind']=='update' and x['edition']==issue['date'] for x in updates),"supplements,",
          len(reports),"reports,",len(related),"linked objects")


def live_reader():
    from urllib.request import urlopen
    from time import time_ns, sleep
    base = "https://ethanshang777.github.io/guanshi-pilot/"
    def fetch(path):
        for attempt in range(3):
            try:
                with urlopen(base+path+"?research="+str(time_ns()),timeout=22) as response:
                    return response.read()
            except OSError:
                if attempt == 2:
                    raise
                sleep(2**attempt)
    return fetch


def publication_base():
    """Read-only. Do not trigger the rebuild branch or interfere with another deployment."""
    from classification_publish import accepted_snapshot, api
    from record_identity import compatible_snapshot, reviewed_rules
    repo = "EthanShang777/guanshi-pilot"
    rows = api(f"repos/{repo}/actions/workflows/daily.yml/runs?branch=main&per_page=30")
    require(not any(r['status']!='completed' for r in rows['workflow_runs']),"daily publication in progress")
    live = live_reader()
    require(compatible_snapshot(json.loads(live("records/identity.json")), reviewed_rules()),
            "identity version differs, wait for a verified full snapshot")
    return accepted_snapshot(repo)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode",choices=["plan","check","preview","base","live"])
    args=p.parse_args()
    reports=read("research-index.json")
    issue=read("research-daily.json")
    day=today()
    if args.mode=="plan":
        print("Shanghai",day,"last daily",issue["date"],"weekly gaps",missing(reports,day))
        for topic in TOPICS:
            r = max((r for r in reports.values() if r["topic"]==topic),key=lambda r:r['week'],default=None)
            if not r:
                continue
            print(topic,r['week'],r['title'],r.get("check") or r["summary"][:150])
        data=Path('public/records')
        if (data/'today.json').exists():
            feed=read(data/'today.json')
            print('Financing snapshot through',feed['through'])
            for d,rows in feed['week'].items():
                if 0<=(day-date.fromisoformat(d)).days<=2:
                    for row in rows:
                        if row['kind']=='融资':
                            print(d,row['title'],row['id'],row.get('objectHref'),row['sources'][:2])
        return
    validate(reports,issue,day)
    if args.mode=="preview":
        verify(lambda f:(Path("public")/f).read_bytes(),reports,issue)
    if args.mode=="base":
        print(publication_base())
    if args.mode=="live":
        verify(live_reader(),reports,issue)


if __name__ == '__main__':
    main()
