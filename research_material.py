"""Index published titles and explicit sources. No inferred ownership or automatic classification."""
import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlencode
from innovation.publish import ROOT, link
from papers.publish import catalog
from papers.archive import read_archive


def publish(records, companies, save, suggest, commercial):
    notes = json.loads(Path('company-source-notes.json').read_bytes())
    names = {row[0]:row[1] for row in companies}
    links = defaultdict(dict)
    for cid, note in notes.items():
        if names.get(cid) == note['name']:
            links[cid]['note'] = note
    # Retain existing field-level evidence, including limits and source attribution.
    for cid, claim in commercial.items():
        if cid in names:
            links[cid]['commercial'] = claim
    materials = defaultdict(dict)

    def source(kind, key, name, href, date, excerpt, sources, targets=()):
        identity = sha256((kind + ':' + key).encode()).hexdigest()[:24]
        materials[identity[0]][identity] = dict(id=identity, title=name, href=href, date=date,
            excerpt=excerpt, sources=sources, targets=targets, attribute='论文解读' if kind=='paper' else '产品收录')

    # Do not bloat every title shard with original URLs or fetch article bodies.
    urls = []
    def title(name, aliases, kind, key, context, href):
        local = []
        for alias in aliases:
            if alias.startswith(('https://','http://')):
                urls.append([name, [alias], kind, key, context, href])
            else:
                local.append(alias)
        suggest(name, local, kind, key, context, href)

    library = catalog()
    titles = {}
    for work in library['works']:
        key, name = work['id'], work['name']
        href = 'papers.html?id='+key
        titles[key] = name
        title(name, [work['title'],work['source']], 'paper', key, work['company'], href)
        source('paper', key, name, href, work['date'], work['intro'], [dict(title=work['title'],url=work['source'])])
    for p in library['people']:
        key = urlencode(dict(work=p['work'], person=p['name']))
        suggest(p['name'], [p['zh']] if p.get('zh') else [], 'author', key, titles[p['work']], 'talent.html?'+key)
    for row in read_archive():
        key = sha256(row['url'].encode()).hexdigest()[:14]
        title(row['title'], [v for v in [row.get('zh'),row['url']] if v], 'briefing', key, row['company'], 'briefings.html?id='+key)
    data = json.loads((ROOT/'catalog.json').read_bytes())
    link(data, records)
    for p in data['products']:
        key, name, first = p['id'], p['name'], p['signals'][0]
        href = 'innovation.html#'+key
        aliases = [s['url'] for s in p['signals'] if s.get('url')]
        if first['source']=='GitHub':
            aliases.append(name.split('/')[-1])
        title(name, aliases, 'product', key, p['company'] or first['source'], href)
        targets = []
        if archive := p.get('archive'):
            cid = archive['id']
            if names.get(cid) == archive['name']:
                targets.append(dict(type='company', id=cid, name=archive['name']))
                links[cid].setdefault('products', []).append(dict(name=name, href=href, source=first['source'], day=first.get('published') or first.get('seen',''), dateKind='发布' if first.get('published') else '收录'))
        source('product', key, name, href, first.get('published') or first.get('seen',''),
               first.get('summary') or ' · '.join(filter(None,[p.get('company'),p.get('track'),first['source']])),
               [dict(title=s['source'],url=s['url']) for s in p['signals'] if s.get('url')], targets)
    save('source-links', urls)
    save('evidence-links', links)
    for shard, content in sorted(materials.items()):
        save('material-'+shard, content)
