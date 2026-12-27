"""Public search projections. Read only published entity shards and the editorial report index."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import unicodedata
from pathlib import Path
from shutil import copyfile

from reader import TOPICS
from investor_scope import OUT_OF_FINANCING, role_only
from industry_disclosures import company_direction, event_direction
from industry_taxonomy import publish as publish_industry
from answer_catalog import build_relations
from sector_taxonomy import ROOTS, CHILDREN, DIRECTION_ALIASES


# Exact synonyms for display inside a single root. Compound directions retain their boundaries.
FACET_EQUIVALENTS = {'robotics-automation': {'机器人灵巧手': '灵巧手'}}


def peer_rows(players, events):
    # Enrich only this projection, leaving the shared taxonomy tuples untouched.
    latest = {}
    for event in events:
        if event[2] and event[2] > latest.get(event[8], ('', ''))[0]:
            latest[event[8]] = (event[2], event[3])
    ordered = sorted(players, key=lambda p: (p[2], p[1], p[0]))
    return [[*p[:6], p[6] if len(p)>6 else '', *latest[p[0]]] if p[0] in latest else p
            for p in ordered]


def company_suggestions(companies, latest, registered):
    def normalized(name):
        return unicodedata.normalize('NFKC', name).strip().casefold()

    counts = Counter(normalized(row[1]) for row in companies)
    for key, name, aliases, area, direction in companies:
        fields = [area, direction]
        if counts[normalized(name)] > 1:
            day, stage = latest.get(key, ('', ''))
            fields = [registered.get(key), day, stage, area, direction]
        yield name, aliases, 'company', key, ' · '.join(filter(None, fields)), ''


def company_terms(companies, archive):
    """Route any two adjacent characters to a small set of possible companies and years.

    A substring is only a search hint, never a new identity or verified alias.
    Keep historical spellings tied to the years in which they actually appear.
    """
    buckets = [[] for _ in range(256)]
    for key, name, aliases, *_ in companies:
        spellings = archive.get(key, {})
        for value in dict.fromkeys([name, *aliases, *sorted(spellings)]):
            term = ''.join(unicodedata.normalize('NFKC', value).lower().split())
            row = [key, name, value if value != name else '', sorted(spellings.get(value, ()))]
            for bucket in {(ord(a)*31 + ord(b)) % 256 for a, b in zip(term, term[1:])}:
                buckets[bucket].append(row)
    return buckets


def classification_input_fingerprint(row):
    """Detect new evidence without feeding generated classifications into themselves."""
    research = dict(row.get('research') or {})
    research['fields'] = {key: [fact for fact in values if not (
        isinstance(fact, dict) and fact.get('classificationProductId'))]
        for key, values in (research.get('fields') or {}).items() if isinstance(values, list)}
    research['fields'] = {key: values for key, values in research['fields'].items() if values}
    payload = {key: row.get(key) for key in ('name', 'registeredName', 'aliases', 'formerNames',
        'nameSources', 'namesakes', 'primaryId', 'sub', 'officialWebsite', 'website', 'websiteUrl')}
    payload.update(research=research, eventSources=[event[5] for event in row.get('events', []) if len(event)>5])
    return sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def recent_examples(records, directory_rows):
    # Only enrich names at risk of being confused. No per-keystroke requests.
    names = defaultdict(set)
    for name, key, *_ in directory_rows:
        stem = unicodedata.normalize('NFKC', name).strip().lower().removesuffix('基金')
        if len(stem) >= 3:
            names[stem].add(key)
    buckets = defaultdict(set)
    for group in names.values():
        if len(group)>1:
            for key in group:
                buckets[key[:2]].add(key)
    examples = {}
    for prefix, keys in buckets.items():
        shard = json.loads((records / f'institution-{prefix}.json').read_bytes())
        for key in keys:
            cases = [e for e in shard.get(key, {}).get('events', [])
                     if e[2] and e[3] not in OUT_OF_FINANCING]
            if cases:
                latest = max(cases, key=lambda e:(e[2],e[0]))
                examples[key] = f'{latest[2]} · {latest[1]}'
    return examples


def topic_map(taxonomy, concept):
    """Use the same rules and source IDs, excluding unrelated companies' evidence."""
    ids = {p[0] for p in concept['players']}
    result = {k:taxonomy[k] for k in ('roots','sourceRoots','legacyGroups','primaryVersion') if k in taxonomy}
    levels = taxonomy.get('companyLevels', {})
    result['companyLevels'] = {cid:levels[cid] for cid in sorted(ids) if cid in levels}
    result['levelPaths'] = {i:taxonomy['levelPaths'][i] for i in sorted(set(result['companyLevels'].values()))}
    evidence = taxonomy.get('companyClassifications', {})
    result['companyClassifications'] = {cid:evidence[cid] for cid in sorted(ids) if cid in evidence}
    labels = {p[2] or '' for p in concept['players']}
    for key in ('events','currentEvents'):
        labels.update(e[5] or '' for e in concept[key])
    result['rows'] = {root:{name:v for name,v in rules.items() if name in labels}
                      for root,rules in taxonomy['rows'].items()}
    return result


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
    latest_records = {}
    profiles = []
    players = defaultdict(list)
    facets = defaultdict(dict)
    memberships = {}
    event_groups = defaultdict(list)
    shared_profiles = defaultdict(set)
    for i in range(0, len(lookup), 30):
        for row, lookup_row in zip(read('company-summary-' + str(i // 30)), lookup[i:i+30], strict=True):
            key, name, location, direction, day, stage = row[:6]
            latest_records[key] = (day, stage)
            memberships[key] = lookup_row[3]
            label = name
            aliases = sorted(set([name, *lookup_row[1]]) - {label})
            companies.append([key, label, aliases, location, direction])
    commercial = {}
    registered, classification_inputs, details = {}, {}, {}
    for path in sorted(records.glob('company-??.json')):
        for key, row in json.loads(path.read_bytes()).items():
            if row.get('redirect'):
                continue
            for event in row.get('sharedEvents', ()):
                shared_profiles[event].add(key)
            classification_inputs[key] = classification_input_fingerprint(row)
            if row.get('subsector'):
                details[key]=row['subsector']
            if research := row.get('research'):
                for item in (research.get('fields') or {}).get('commercial', []):
                    if item.get('sources') and item.get('text'):
                        commercial[key] = item
                        break
                for document in research.get('documents', []):
                    profiles.append({'companyId':key, 'company':row['name'], 'domain':row.get('sub') or row.get('primary',''),
                        'name':document['name'], 'href':document['href'], 'date':document.get('date',''),
                        'question':document.get('question',''), 'claims':document.get('claims',[])})
            if row.get('registeredName') and row['registeredName'] != row['name']:
                registered[key] = row['registeredName']
            root = row.get('primaryId', 'unknown')
            direction = company_direction(key,row.get('sub') or '')
            branches = sorted({b for sector, sub, bs in memberships.get(key, []) if sector == row.get('primary') and sub == direction for b in bs})
            players[root].append([key, row['name'], direction, row.get('location', ''), branches, root])
            if direction:
                facet = FACET_EQUIVALENTS.get(root, {}).get(direction, direction)
                facets[root][facet] = facets[root].get(facet, 0) + 1
    save('classification-inputs', classification_inputs)
    counts = Counter(unicodedata.normalize('NFKC', p[1]).strip().lower() for group in players.values() for p in group)
    for group in players.values():
        for p in group:
            if counts[unicodedata.normalize('NFKC', p[1]).strip().lower()] > 1:
                p.append(registered.get(p[0], ''))
    names = {r[0]:r[1] for r in companies}
    root_ids = {v:k for k,v in ROOTS.items()}
    years = set(read('manifest')['years'])
    archive = defaultdict(lambda: defaultdict(set))
    for path in sorted(records.glob('search-*.json')):
        if path.stem[7:] not in years:
            continue
        for item in json.loads(path.read_bytes()):
            key, name, _, day, sector, stage, amount, investors, _, sub = item[:10]
            company_id = item[11].partition('?id=')[2]
            for spelling in [name, *item[2]]:
                archive[company_id][spelling].add(path.stem[7:])
            for profile in shared_profiles.get(key, ()):
                archive[profile][names[profile]].add(path.stem[7:])
            if stage not in OUT_OF_FINANCING:
                sub = event_direction(key,sub)
                event_groups[root_ids.get(sector,'unknown')].append([key,names.get(company_id,name),day,stage,amount,sub,item[12],investors,company_id,root_ids.get(sector,'unknown')])
    if archive.keys() - names.keys():
        raise ValueError('Financing archive references companies outside the search directory')
    for bucket, rows in enumerate(company_terms(companies, archive)):
        save('terms-'+str(bucket), rows)
    del archive
    # Only dated operating disclosures explicitly tied to a reviewed company are eligible.
    # Taxonomy migrations, identity corrections and research publication dates are excluded.
    business_changes = json.loads(Path('industry-business-changes.json').read_bytes())
    reports_for_changes = json.loads(Path('research-index.json').read_bytes())
    active = {p[0] for group in players.values() for p in group}
    current_changes = defaultdict(list)
    for cid, changes in business_changes.items():
        if cid not in active:
            shard = records/('company-'+cid[:2]+'.json')
            cid = json.loads(shard.read_bytes()).get(cid,{}).get('redirect') if shard.exists() else None
        if cid not in active:
            continue
        for change in changes:
            report = reports_for_changes[change['report']]
            sources = {s['url'] for event in report['events'] for s in event.get('sources', []) if s.get('url')}
            if change['href'] not in sources:
                raise ValueError('Business update source missing from published research: '+change['href'])
        current_changes[cid].extend(changes)
    (records/'industry-business-changes.json').write_text(json.dumps(current_changes,ensure_ascii=False,separators=(',',':')))
    industry = publish_industry(records, players, event_groups, details, shared_profiles=shared_profiles)
    import industry_v2 as v2
    primary,categories=v2.publish(records,players,save)
    save('companies', companies)
    for root in ROOTS:
        save('events-' + root, sorted(event_groups[root], key=lambda e:(e[2],e[0]), reverse=True))
        save('players-' + root, peer_rows(players[root], event_groups[root]))
    for slug,pairs in categories.items():
        facets['v2-'+slug]={v:1 for pair in sorted(pairs) for v in pair if v}
    reports = json.loads(Path('research-index.json').read_bytes())
    activity = build_relations(records, companies, players, event_groups, reports, briefs, save)
    classification_map = read('industry-taxonomy')
    for topic in TOPICS:
        save('topic-map-'+topic,topic_map(classification_map, read('answer-concept-'+topic)))
    del classification_map
    save('taxonomy', {'activity':activity, 'primary':{'v2-'+s:n for s,n in v2.LABELS.items()},'roots':ROOTS, 'branches':CHILDREN, 'aliases':DIRECTION_ALIASES, 'facets':facets, 'equivalents':FACET_EQUIVALENTS})
    save('research', reports)
    save('profiles', profiles)
    suggestions = defaultdict(list)
    def suggest(name, aliases, kind, identity, context, href):
        if kind=='institution' and role_only(name):
            return
        spellings = {unicodedata.normalize('NFKC', v).strip().lower() for v in [name, *aliases] if v}
        for bucket in sorted({ord(v[0]) % 128 for v in spellings if v}):
            suggestions[bucket].append([name, aliases, kind, identity, context, href])
    from research_material import publish as publish_material
    publish_material(records, companies, save, suggest, commercial)
    for suggestion in company_suggestions(companies, latest_records, registered):
        suggest(*suggestion)
    directory = read('institution-directory')
    examples = recent_examples(records, directory['rows'])
    for name, key, typ, _, aliases, _, domain, _ in directory['rows']:
        context = ' · '.join(filter(None, [directory['types'][typ], examples.get(key) or domain]))
        suggest(name, aliases, 'institution',key,context,'')
    for topic, label in TOPICS.items():
        suggest(label, [topic], 'sector', 'topic-'+topic, '研究赛道', '')
    for item in (read('capital-index') if (records/'capital-index.json').is_file() else []):
        is_lp = item['kind'] == 'lp'
        identity = item.get('institutionId', item['id']) if is_lp else item['id']
        href = 'institution.html?id='+identity+'&view=capital&role=lp' if is_lp else item['href']
        suggest(item['name'],item['aliases'],'institution' if is_lp else item['kind'],identity,
                '基金出资方 · '+item['context'] if is_lp else item['context'],href)
    if (records/'capital-partner-candidates.json').is_file():
        for item in read('capital-partner-candidates'):
            suggest(item['name'], item['aliases'], 'institution', item['id'], item['context'], item['href'])
    from urllib.parse import urlencode
    for slug,label in v2.LABELS.items():
        key='v2-'+slug
        suggest(label, [slug,ROOTS.get(slug,'')], 'sector',key,'主赛道','')
        paths=categories[slug]|{(g,'') for g,d in categories[slug]}
        for group,leaf in sorted(paths):
            params={'type':'sector','id':key,'group':group}
            if leaf:params['dir']=leaf
            suggest(leaf or group,[],'sector',key,label+' · '+group,'answer-work.html?'+urlencode(params))
    for key, report in reports.items():
        suggest(report['title'],[], 'research',key,report.get('published') or report.get('week',''),'')
    for doc in profiles:
        if doc['question']:
            suggest(doc['question'], [], 'company',doc['companyId'],doc['name']+' · 公司研究',
                    'answer-work.html?type=company&id='+doc['companyId']+'#business')
    for bucket in range(128):
        save('suggest-'+str(bucket),suggestions[bucket])
    for path in [records/'capital-index.json', records/'capital-partner-candidates.json', records/'institution-directory.json', records/'manifest.json']:
        if path.exists():
            digest.update(path.read_bytes())
    save('version', {'version': 'facet2-' + digest.hexdigest()})
    for ext in ('js','html','css'):
        copyfile('answer-work.' + ext, out / ('answer-work.' + ext))
    for ext in ('js','css'):
        copyfile('industry-layout.' + ext, out / ('industry-layout.' + ext))
