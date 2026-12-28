"""Private discovery for the editor. No automatic publishing or fetching submitted links."""
import argparse
import gzip
import json
from pathlib import Path
import re
import sys
from time import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from dots_research import link
from research_cycle import read
from research_updates import FILE, discovery_url, source_key

FEEDS = {
    'hot': 'https://aihot.news/api/v1/hot-topics',
    'selected': 'https://aihot.news/api/v1/items?mode=selected&window=24h&limit=20',
}
CLUES = {
    'ai4s': r'蛋白|抗体|生物|药物|制药|实验室|分子|科学发现|protein|antibod|biolog|drug discovery',
    'rsi': r'自我改进|自进化|递归|自我优化|自举|自主研究|强化学习|self.improv|autoresearch',
    'world-model': r'世界模型|物理仿真|空间智能|world model|physical ai',
    'embodied-intelligence': r'机器人|机械臂|具身|自动驾驶|灵巧手|robot|humanoid|embodied',
    'ai-hardware': r'智能眼镜|智能耳机|智能穿戴|端侧设备|ai\s*(硬件|眼镜|耳机|hardware)|smart glasses',
    'ai-infra': r'推理|芯片|算力|数据中心|服务器|英伟达|训练成本|并行|gpu|tpu|nvidia|inference|datacenter',
    'ai-applications': r'智能体|应用|工具调用|编程|办公|语音|助手|浏览器|手机|千问|agent|copilot|skydive|iphone|coding',
}


def collect(name, cache=None, get=urlopen):
    """One GET per endpoint. Optional private conditional cache for repeated editor runs."""
    dest=cache/(name+'.json') if cache else None
    old=read(dest) if dest and dest.is_file() else {}
    if old and time()-old['time']<300:
        return old['items']
    headers={'Accept':'application/json','Accept-Encoding':'gzip','User-Agent':'Guanshi-Research/1.0 (private reader)'}
    if old.get('etag'):
        headers['If-None-Match']=old['etag']
    try:
        with get(Request(FEEDS[name],headers=headers),timeout=14) as response:
            reader=gzip.GzipFile(fileobj=response) if response.headers.get('Content-Encoding')=='gzip' else response
            data=reader.read(2_000_001)
            if len(data)>2_000_000:
                raise ValueError('oversized feed')
            payload=json.loads(data)
            if type(payload.get('items')) is not list:
                raise ValueError('unexpected feed')
            entry=dict(items=payload['items'],etag=response.headers.get('ETag'))
    except HTTPError as e:
        if e.code!=304 or not old:
            raise
        entry=old
    if dest:
        entry['time']=time()
        dest.write_text(json.dumps(entry,ensure_ascii=False))
    return entry['items']


def shortlist(feeds, reports, published):
    """Routing suggestions only. Attention, discovery time and event date stay separate."""
    latest={}
    for rid,report in reports.items():
        topic=report['topic']
        if topic not in latest or report['week']>reports[latest[topic]]['week']:
            latest[topic]=rid
    covered={source_key(s['url']) for story in [*published,*reports.values()] for s in story['sources']}
    seen=set()
    rows=[]
    stats=dict(received=0,duplicate=0,covered=0,invalid=0)
    for feed,items in feeds.items():
        for row in items:
            stats['received']+=1
            try:
                url=link(row['links']['original'])
                title=' '.join(row['title'].split())[:240]
                if not title:
                    raise ValueError('no title')
            except (ValueError,TypeError,AttributeError,KeyError):
                stats['invalid']+=1
                continue
            key=source_key(url)
            ids={('url',key)}
            ids.update((k,str(row[k])) for k in ('storyPublicId','id') if row.get(k))
            duplicate=bool(seen & ids)
            seen.update(ids)
            if duplicate or key in covered:
                stats['duplicate' if duplicate else 'covered']+=1
                continue
            terms=title+' '+str(row.get('originalTitle') or '')[:240]
            suggestions=[]
            for topic,pattern in CLUES.items():
                if topic in latest and re.search(pattern,terms,re.I):
                    rid=latest[topic]
                    suggestions.append(dict(report=rid,question=reports[rid]['question'],check=reports[rid]['check']))
            rows.append(dict(feed=feed,title=title,original=url,publishedAt=row.get('publishedAt'),
                             latestAt=row.get('latestAt'),compare=suggestions))
    stats.update(candidates=len(rows),withWeeklyQuestion=sum(bool(x['compare']) for x in rows))
    return stats,rows


def attach_discovery(new_rows, fetch=collect):
    """Add a public attribution link only to independently written, source-checked research.

    Feed text, rankings and participants never enter the repository. Only incoming, already
    accepted material is annotated. API errors must not block the editor or an existing issue.
    """
    if not new_rows:
        return 0
    index={}
    for name in FEEDS:
        try:
            items=fetch(name)
        except HTTPError as e:
            print('AIHOT',name,e.code,'Retry-After',e.headers.get('Retry-After','unspecified'))
            if e.code in (429,503):
                break
            continue
        except (OSError,EOFError,ValueError,TypeError,AttributeError,KeyError) as e:
            print('AIHOT',name,type(e).__name__)
            continue
        for item in items:
            try:
                refs=item['links']
                url=link(refs['original'])
                canonical=refs['aihot']
                if discovery_url(canonical):
                    index.setdefault(source_key(url),canonical)
            except (ValueError,KeyError,TypeError,AttributeError):
                continue
    count=0
    for row in new_rows:
        for source in row['sources']:
            target=index.get(source_key(source['url']))
            if target and not row.get('discovery'):
                row['discovery']=target
                count+=1
                break
    return count


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--private',action='store_true',help='Include private, unverified leads in terminal output only.')
    parser.add_argument('--cache-dir',type=Path,help='Optional dedicated private cache outside the site and repository.')
    args=parser.parse_args()
    cache=args.cache_dir
    if cache:
        if cache.resolve().is_relative_to(Path(__file__).resolve().parent):
            parser.error('keep cache outside the repository')
        cache.mkdir(parents=True,exist_ok=True,mode=0o700)
    feeds={}
    for name in FEEDS:
        try:
            feeds[name]=collect(name,cache)
        except HTTPError as e:
            print(name,e.code,'Retry-After',e.headers.get('Retry-After','unspecified'),file=sys.stderr)
            if e.code in (429,503):
                break
        except (OSError,EOFError,ValueError,AttributeError,KeyError,TypeError) as e:
            print(name,type(e).__name__,file=sys.stderr)
    if not feeds:
        raise SystemExit('Discovery unavailable. Keep the last verified issue unchanged.')
    published=read('research-daily.json')['items']+read(FILE)
    stats,items=shortlist(feeds,read('research-index.json'),published)
    result=dict(feeds={k:len(v) for k,v in feeds.items()},partial=len(feeds)!=len(FEEDS),**stats)
    if args.private:
        result['unverified']=items
    print(json.dumps(result,ensure_ascii=False,indent=2))
    if result['partial']:
        raise SystemExit(2)


if __name__=='__main__':
    main()
