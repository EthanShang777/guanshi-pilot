from html import escape
from collections import defaultdict

from sector_taxonomy import BRANCHES
from urllib.parse import urlencode


def directory_url(**filters):
    return 'companies.html?'+urlencode(filters)


def build_directory(entities, by_sector, data, out, page, dump, link, redirect, sector_url, excluded_stages):
    ordered=sorted(entities.values(),key=lambda e:e['events'][0]['day'] if e['events'] else '',reverse=True)
    index=[]
    summaries=[]
    directions=defaultdict(set)
    for company in ordered:
        events=company['events']
        latest=events[0] if events else dict(location='',sub='',sector='',day='',stage='',amount='',parties=[],href='')
        aliases=sorted({n for event in events for n in event['aliases']})
        eligible = [event for event in events if event['stage'] not in excluded_stages]
        sectors = list(dict.fromkeys(event['sector'] for event in eligible))
        filters = sorted({(event['sector'], event['sub'], tuple(event['sectorBranches'])) for event in eligible})
        for sector, sub, branches in filters:
            if sub:
                directions[sector].add(sub)
            directions[sector].update(BRANCHES[branch] for branch in branches)
        index.append([company['name'], aliases, sectors, filters])
        summaries.append([company['key'],company['name'],latest['location'],latest['sub'] or latest['sector'],
                          latest['day'],latest['stage'],latest['amount'],latest['parties'],len(events),latest['href'],
                          company.get('researchCoverage','目前主要覆盖融资' if events else '研究资料待补')])
    dump(data/'company-lookup.json',index)
    dump(data/'company-directions.json',{sector: sorted(names) for sector, names in directions.items()})
    size=30
    for i in range(0,len(summaries),size):
        dump(data/f'company-summary-{i//size}.json',summaries[i:i+size])
    def card(r):
        key,name,location,sector,day,stage,amount,parties,count,url,coverage=r
        info=' · '.join(filter(None,[location,sector,coverage]))
        facts=' · '.join(filter(None,[day,stage,amount])) or '档案暂无已收录融资'
        investors='、'.join(link(u,n) for n,u in parties)
        transaction='<a class="company-deal" href="'+escape(url)+'">'+escape(facts)+'</a>' if url else '<p>'+escape(facts)+'</p>'
        return ('<article class="company-entry"><header><h2>'+link('company.html?id='+key,name)+'</h2><small>'+escape(info)+'</small></header>'
                '<div>'+transaction+
                ('<p>投资方　'+investors+'</p>' if investors else '')+'</div>'+
                '<details data-company="'+key+'"><summary>交易记录 · '+str(count)+' 笔</summary></details></article>')
    options=''.join('<option>'+escape(s)+'</option>' for s in sorted(by_sector))
    controls=('<section class="company-catalog" data-total="'+str(len(index))+'"><div class="company-tools">'
              '<input type="search" aria-label="搜索全部公司" placeholder="搜索公司全称或简称"><select aria-label="行业赛道">'
              '<option value="">全部赛道</option>'+options+'</select><select aria-label="细分方向">'
              '<option value="">全部方向</option></select></div><p role="status" class="company-count">'+
              f'{len(index):,} 份档案 · 最近交易优先</p><div id="company-results">'+''.join(map(card,summaries[:size]))+
              '</div><nav class="company-pager"><button disabled>上一页</button><button>下一页</button></nav></section>'+
              link('research-companies.html','公司研究与同行对照 →')+'<script src="sector-filter.js?v=1"></script><script defer src="company-browser.js?v=foundation1"></script>')
    page('companies.html','公司档案','公司档案',controls)
    for i in range(1,(len(index)+59)//60):
        redirect(f'companies-{i+1}.html',directory_url(page=i*2+1))
    for s,items in by_sector.items():
        base=sector_url('公司档案',s)
        for i in range((len(items)+59)//60):
            redirect(base if i==0 else base[:-5]+f'-{i+1}.html',directory_url(sector=s,page=i*2+1))


def publish_current(out, page):
    """Join by stable ID after primary classification. Leave the source snapshot untouched."""
    from industry_v2 import published
    from hashlib import sha256
    import json
    data = out / 'records'
    def load(name):
        return json.loads((data / (name + '.json')).read_bytes())
    def emit(name, value):
        content = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
        (data / (name + '.json')).write_bytes(content)
        return sha256(content).hexdigest()[:12]
    index = load('company-lookup')
    current = published(data)
    names, paths, codes, lookup = defaultdict(set), [], {}, []
    first = load('company-summary-0')
    for start in range(0, len(index), 30):
        rows = first if not start else load('company-summary-' + str(start // 30))
        for row, info in zip(rows, index[start:start+30], strict=True):
            key, name = row[:2]
            if name != info[0]:
                raise ValueError('Directory alignment failed for ' + key)
            p = current.get(key)
            if not p:
                raise ValueError('Missing primary industry for ' + key)
            labels = tuple(dict.fromkeys(v for v in p[1:4] if v and v != '待细分'))
            names[labels[0]].update(labels[1:])
            if labels not in codes:
                codes[labels] = len(paths)
                paths.append(labels)
            lookup.append(codes[labels])
    if len(lookup) != len(index):
        raise ValueError('Incomplete directory')
    # Render the initial page with the same paths as a paged query.
    def card(i, row):
        key, name, area, _, day, stage, amount, parties, count, href, coverage = row
        label = ' / '.join(paths[lookup[i]])
        info = ' · '.join(filter(None, [area, label, coverage]))
        facts = ' · '.join(filter(None, [day,stage,amount])) or '档案暂无已收录融资'
        deal = f'<a class="company-deal" href="{escape(href)}">{escape(facts)}</a>' if href else f'<p>{escape(facts)}</p>'
        investors = '、'.join(f'<a href="{escape(u)}">{escape(n)}</a>' for n,u in parties)
        return (f'<article class="company-entry"><header><h2><a href="company.html?id={escape(key)}">{escape(name)}</a></h2>'
                f'<small>{escape(info)}</small></header><div>{deal}' +
                ('<p>投资方　'+investors+'</p>' if investors else '') +
                f'</div><details data-company="{escape(key)}"><summary>交易记录 · {count} 笔</summary></details></article>')
    rev = emit('directory-current', dict(paths=paths, lookup=lookup))
    directions = {k:sorted(v) for k,v in names.items()}
    rev = emit('directory-choices',dict(current=directions,historical=load('company-directions'),revision=rev))
    options = ''.join('<option>'+escape(s)+'</option>' for s in sorted(names))
    body = (f'<section class="company-catalog" data-total="{len(index)}" data-revision="{rev}"><div class="company-tools">'
            '<input type="search" aria-label="搜索全部公司" placeholder="公司全称或简称">'
            '<select aria-label="行业赛道"><option value="">全部赛道</option>'+options+'</select>'
            '<input type="search" list="business-list" aria-label="细分方向" placeholder="输入或选择细分方向"><datalist id="business-list"></datalist>'
            '</div><div class="directory-basis"><select aria-label="分类依据"><option value="current">当前主业</option>'
            '<option value="historical">披露时分类</option></select><span role="status" class="company-count">'
            f'{len(index):,} 份档案 · 最近交易优先</span><a href="research-companies.html">公司研究库与同行对照 →</a></div>'
            '<div id="company-results">'+''.join(card(i,r) for i,r in enumerate(first))+'</div>'
            '<nav class="company-pager"><button disabled>上一页</button><button>下一页</button></nav></section>'
            '<script src="sector-filter.js?v=1"></script><script defer src="company-browser.js"></script>')
    page('companies.html','公司档案','公司档案',body)
