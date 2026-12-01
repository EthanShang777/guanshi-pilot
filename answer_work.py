"""Public search projections. Read only published entity shards and the editorial report index."""
from collections import defaultdict
from hashlib import sha256
import json
import unicodedata
from pathlib import Path
from shutil import copyfile

from sector_taxonomy import ROOTS, CHILDREN, DIRECTION_ALIASES


# Exact synonyms for display inside a single root. Compound directions retain their boundaries.
FACET_EQUIVALENTS = {'robotics-automation': {'机器人灵巧手': '灵巧手'}}


def publish(out):
    out = Path(out)
    records = out / 'records'
    digest = sha256()

    def save(stem, content):
        data = json.dumps(content, ensure_ascii=False, separators=(',', ':')).encode()
        (records / ('answer-' + stem + '.json')).write_bytes(data)
        digest.update(data)

    def read(stem):
        return json.loads((records / (stem + '.json')).read_bytes())

    briefs = json.loads(Path('investor-company-briefs.json').read_bytes())
    save('briefs', briefs)
    lookup = read('company-lookup')
    companies = []
    profiles = []
    players = defaultdict(list)
    facets = defaultdict(dict)
    memberships = {}
    event_groups = defaultdict(list)
    for i in range(0, len(lookup), 30):
        for row, lookup_row in zip(read('company-summary-' + str(i // 30)), lookup[i:i+30], strict=True):
            key, name, location, direction, day, stage = row[:6]
            memberships[key] = lookup_row[3]
            label = briefs.get(key, {}).get('name', name)
            aliases = sorted(set([name, *lookup_row[1]]) - {label})
            companies.append([key, label, aliases, location, direction])
    for path in sorted(records.glob('company-??.json')):
        for key, row in json.loads(path.read_bytes()).items():
            if row.get('redirect'):
                continue
            if research := row.get('research'):
                for document in research.get('documents', []):
                    profiles.append({'companyId':key, 'company':row['name'], 'domain':row.get('sub') or row.get('primary',''),
                        'name':document['name'], 'href':document['href'], 'date':document.get('date',''),
                        'question':document.get('question',''), 'claims':document.get('claims',[])})
            root = row.get('primaryId', 'unknown')
            direction = row.get('sub') or ''
            branches = sorted({b for sector, sub, bs in memberships.get(key, []) if sector == row.get('primary') and sub == direction for b in bs})
            players[root].append([key, briefs.get(key, {}).get('name', row['name']), direction, row.get('location', ''), branches])
            if direction:
                facet = FACET_EQUIVALENTS.get(root, {}).get(direction, direction)
                facets[root][facet] = facets[root].get(facet, 0) + 1
    root_ids = {v:k for k,v in ROOTS.items()}
    years = set(read('manifest')['years'])
    for path in sorted(records.glob('search-*.json')):
        if path.stem[7:] not in years:
            continue
        for item in json.loads(path.read_bytes()):
            key, name, _, day, sector, stage, amount, investors, _, sub = item[:10]
            if stage not in {'股权转让','拟增资','介绍上市'}:
                event_groups[root_ids.get(sector,'unknown')].append([key,name,day,stage,amount,sub,item[12],investors])
    save('companies', companies)
    for root in ROOTS:
        save('events-' + root, sorted(event_groups[root], key=lambda e:(e[2],e[0]), reverse=True))
        save('players-' + root, sorted(players[root], key=lambda p: (p[2], p[1], p[0])))
    save('taxonomy', {'roots':ROOTS, 'branches':CHILDREN, 'aliases':DIRECTION_ALIASES, 'facets':facets, 'equivalents':FACET_EQUIVALENTS})
    reports = json.loads(Path('research-index.json').read_bytes())
    save('research', reports)
    save('profiles', profiles)
    suggestions = defaultdict(list)
    def suggest(name, aliases, kind, identity, context, href):
        spellings = {unicodedata.normalize('NFKC', v).strip().lower() for v in [name, *aliases] if v}
        for bucket in sorted({ord(v[0]) % 128 for v in spellings if v}):
            suggestions[bucket].append([name, aliases, kind, identity, context, href])
    for key, name, aliases, area, direction in companies:
        suggest(name, aliases, 'company',key,' · '.join(filter(None,[area,direction])), '')
    directory = read('institution-directory')
    for name, key, typ, _, aliases, _, domain, _ in directory['rows']:
        suggest(name, aliases, 'institution',key,directory['types'][typ]+' · '+domain,'')
    for item in (read('capital-index') if (records/'capital-index.json').is_file() else []):
        suggest(item['name'],item['aliases'],item['kind'],item['id'],item['context'],item['href'])
    for key, name in ROOTS.items():
        suggest(name, [key], 'sector',key,'主赛道','')
    from urllib.parse import urlencode
    for key,(parent,label) in CHILDREN.items():
        suggest(label, [key], 'sector',parent,ROOTS[parent], 'answer-work.html?' + urlencode({'type':'sector','id':parent,'sub':key,'scope':'branch'}))
    for root, directions in facets.items():
        for direction in directions:
            if direction not in [label for parent,label in CHILDREN.values() if parent == root]:
                aliases = [raw for raw, canonical in FACET_EQUIVALENTS.get(root, {}).items() if canonical == direction]
                suggest(direction, aliases, 'sector',root,ROOTS[root], 'answer-work.html?' + urlencode({'type':'sector','id':root,'sub':direction}))
    for key, report in reports.items():
        suggest(report['title'],[], 'research',key,report.get('published') or report.get('week',''),'')
    for bucket in range(128):
        save('suggest-'+str(bucket),suggestions[bucket])
    for path in [records/'capital-index.json', records/'institution-directory.json', records/'manifest.json']:
        if path.exists():
            digest.update(path.read_bytes())
    save('version', {'version': 'facet2-' + digest.hexdigest()})
    for ext in ('js','html','css'):
        copyfile('answer-work.' + ext, out / ('answer-work.' + ext))
