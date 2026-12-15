"""One readable issue at a time, with permanent article and evidence URLs."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from html import escape as h
import json
from pathlib import Path
import re
import shutil

ORDER = ('embodied-intelligence','world-model','ai-applications','ai-infra','ai4s','rsi')
ARCHIVE_TITLES = json.loads(Path(__file__).with_name('weekly-headlines.json').read_bytes())
ASSETS = ('weekly.css','weekly.js','weekly-plates.webp')


def day(s, year=True):
    d = date.fromisoformat(s)
    return (f'{d.year} 年 ' if year else '') + f'{d.month} 月 {d.day} 日'


def period(r):
    a,b = map(date.fromisoformat,(r['start'],r['end']))
    start = day(r['start'])
    end = f'{b.day} 日' if (a.year,a.month)==(b.year,b.month) else day(r['end'],a.year!=b.year)
    return start+' – '+end


def headline(r):
    if r.get('question'):
        return r['question']
    key = r['week']+'-'+r['topic']
    if key in ARCHIVE_TITLES:
        return ARCHIVE_TITLES[key]
    title = re.split('[｜：]',r['title'],maxsplit=1)[-1].strip()
    if not re.search(r'周报|^\d{4}[-年]|^\d{1,2}\s*月',title):
        return title
    # Early issues only had a date. Use a complete sentence from that edition.
    lead = r.get('reading_lead') or r['summary']
    sentence = lead.split('。',1)[0].strip()
    return sentence if 6<=len(sentence)<=46 else (r.get('lead_evidence') or r['title'])


def url(rid):
    return 'report-'+rid+'.html'


class Journal:
    def __init__(self,reports,topics,out):
        self.reports=reports
        self.names=topics
        self.weeks=defaultdict(dict)
        self.archive=defaultdict(list)
        for key,r in sorted(reports.items(),reverse=True):
            self.weeks[r['week']][r['topic']]=key
            self.archive[r['topic']].append(key)
        self.order=[k for k in dict.fromkeys((*ORDER,*topics)) if self.archive.get(k)]
        self.dates=sorted(self.weeks,reverse=True)
        self.icons=json.loads(Path('weekly-icons.json').read_bytes())
        self.bundles={}
        for asset in ASSETS:
            path=Path(asset)
            if path.resolve()!=(out/asset).resolve():
                shutil.copyfile(path,out/asset)
            self.bundles[asset]=asset+'?v='+sha256(path.read_bytes()).hexdigest()[:12]
        self.first=self.by_week(self.dates[0])[0] if self.dates else None

    def by_week(self,week):
        return [self.weeks[week][k] for k in self.order if k in self.weeks[week]]

    def icon(self,name):
        return ('<svg class="wr-icon" aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" '
                'fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">'
                +self.icons['icons'][name]+'</svg>')

    def rows(self,rid,ids,historical=False):
        links=[]
        for key in ids:
            r=self.reports[key]
            href=url(key)
            label=self.names[r['topic']]
            if historical:
                href+='?topic='+r['topic']
                label=day(r['week'])
            current=' aria-current="page"' if key==rid else ''
            links.append(f'<li><a href="{h(href)}"{current}><span>{h(label)}</span>'
                         f'<strong>{h(headline(r))}</strong></a></li>')
        return '<ol class="wr-list">'+''.join(links)+'</ol>'

    def picker(self,rid,topic_mode):
        r=self.reports[rid]
        t,w=r['topic'],r['week']
        choices=[]
        if topic_mode:
            for k in self.order:
                ref=self.weeks[w].get(k,self.archive[k][0])
                choices.append((k,self.names[k],url(ref)+'?topic='+k))
            label='切换主题'
            key=t
        else:
            for when in self.dates:
                ref=self.weeks[when].get(t,self.by_week(when)[0])
                choices.append((when,day(when),url(ref)))
            label='切换周报期次'
            key=w
        active=next(i for i,v in enumerate(choices) if v[0]==key)
        opts=''.join(f'<option value="{h(href)}"'+(' selected' if k==key else '')+'>'+h(name)+'</option>'
                     for k,name,href in choices)
        box=(f'<div class="wr-picker"><label>{self.icon("History" if topic_mode else "CalendarDays")}'
             f'<select aria-label="{label}">{opts}</select>{self.icon("ChevronDown")}</label>')
        if topic_mode:
            box+=f'<span>{len(self.archive[t])} 期</span>'
        else:
            for i,txt,ic in [(active+1,'上一期','ChevronLeft'),(active-1,'下一期','ChevronRight')]:
                if 0<=i<len(choices):
                    box+=f'<a href="{h(choices[i][2])}" aria-label="{txt}" title="{txt}">{self.icon(ic)}</a>'
                else:
                    box+=f'<span class="wr-end" aria-hidden="true">{self.icon(ic)}</span>'
        return box+'</div>'

    def rail(self,rid,directory):
        r=self.reports[rid]
        t,w=r['topic'],r['week']
        archive='#archive' if directory else 'reports.html?read='+rid+'#archive'
        return (f'<aside class="wr-rail" aria-label="选择周报"><div class="wr-mast">'
                f'<a class="wr-name" href="reports.html">研究周报</a>'
                f'<a class="wr-browse" href="{archive}" aria-label="搜索全部 {len(self.reports)} 篇周报">'
                f'{self.icon("Search")}全部 {len(self.reports)} 篇</a></div>'
                '<div class="wr-modes" aria-label="浏览方式">'
                f'<a class="wr-by-date" href="{url(rid)}" aria-current="true">按期阅读</a>'
                f'<a class="wr-by-topic" href="{url(rid)}?topic={t}">按主题</a></div>'
                f'<div class="wr-issue">{self.picker(rid,False)}{self.rows(rid,self.by_week(w))}</div>'
                f'<div class="wr-timeline" hidden>{self.picker(rid,True)}{self.rows(rid,self.archive[t],True)}</div>'
                '<div class="wr-related"><a href="landscape.html">赛道画布</a><a href="changes.html">历史复核</a></div></aside>')

    def archive_html(self):
        panels=[]
        for w in self.dates:
            ids=self.by_week(w)
            links=[]
            for key in ids:
                report=self.reports[key]
                href=url(key)
                topic=report['topic']
                title=h(headline(report))
                links.append(f'<li data-topic="{topic}"><a href="{href}"><span>{h(self.names[topic])}</span>'
                             f'<strong>{title}</strong>{self.icon("ArrowRight")}</a></li>')
            panels.append(f'<section class="wr-week" data-week="{w}"><h3>{day(w)}</h3><ul>{"".join(links)}</ul></section>')
        topics=''.join(f'<option value="{k}">{h(self.names[k])}</option>' for k in self.order)
        return ('<section class="wr-archive" id="archive" tabindex="-1">'
                '<div class="wr-mast"><h2>全部周报</h2><a href="#weekly" aria-label="返回阅读">'+self.icon('X')+'</a></div>'
                '<div class="wr-search"><label>'+self.icon('Search')+'<input type="search" placeholder="搜索公司、标题或正文" aria-label="搜索周报"></label>'
                f'<select aria-label="筛选研究方向"><option value="">全部主题</option>{topics}</select></div>'
                f'<p role="status">{len(self.dates)} 期 · {len(self.reports)} 篇</p>'
                +''.join(panels)+'</section>')

    def article(self,rid,sections,contents,more, postscript='', change_count=0):
        r=self.reports[rid]
        k,w=r['topic'],r['week']
        topic=self.names[k]
        lead=h(r.get('reading_lead') or r['summary'])
        title=h(headline(r))
        data=[day(w)+' 期']
        if r.get('backfilled'):
            data.append(day(r['backfilled'])+' 补编')
        elif r.get('published') and w!=r['published']:
            data.append(day(r['published'])+' 发布')
        if r.get('updated'):
            data.append(r['updated']+' 更新')
        notes='　·　'.join(data)
        check=('<section class="wr-check"><h2>下一步核验</h2><p>'+h(r['check'])+'</p></section>') if r.get('check') else ''
        latest=(f'<a class="proof-jump" href="#updates">本期判断追踪 · {change_count} 条进展 ↓</a>'
                if change_count else '')
        toc=('<details class="wr-toc"><summary>本篇目录</summary>'+contents+'</details>') if contents else ''
        # Keep the supplied text intact, including titles consisting only of a topic and date.
        return (f'<article class="wr-paper" data-subject="{k}" data-period="{w}" id="story">'
                '<header class="wr-cover">'
                f'<div class="wr-plate" aria-hidden="true"></div>'
                f'<div class="wr-kicker"><a href="{url(rid)}?topic={k}">{h(topic)}</a>'
                f'<span>{period(r)}</span></div><h1>{title}</h1>'
                f'<p class="wr-lead">{lead}</p></header>'
                +check+latest+toc+sections+postscript+
                f'<footer class="wr-endmatter"><p>{h(notes)}</p>'+more+
                f'<div class="wr-tools"><a href="landscape-{k}.html">{h(topic)}研究档案</a>'
                '<a href="landscape.html">赛道探索</a><a href="compare.html">公司比较</a>'
                '<a href="changes.html">历史复核</a></div></footer></article>')

    def page(self,rid,body,directory=False):
        css,js,plate=(self.bundles[k] for k in ASSETS)
        # The directory carries actual links to every edition even without scripting.
        archive=self.archive_html() if directory else ''
        rail=self.rail(rid,directory)
        return (f'<!-- {self.icons["license"]} -->'
                f'<link rel="stylesheet" href="{css}"><script defer src="{js}"></script>'
                f'<div id="weekly" data-weekly-reader style="--wr-plate:url({plate})">'
                f'{rail}{body}</div>'+archive)
