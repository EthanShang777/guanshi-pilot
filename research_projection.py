"""Attach existing, sourced research archives to the company directory."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
from unicodedata import normalize


def name_key(value):
    return re.sub(r'\s+', ' ', normalize('NFKC', value).casefold().strip())


def study_fields(sample, profile):
    modules = {entry['section']: entry for entry in sample['modules']}
    tech = modules['核心技术/产品']
    peer = modules['友商对比']
    dated = {'date': sample['asOf']}
    return {
        'business': [profile['claims'][0] | dated | {'kind': '企业自述'}],
        'technology': [
            tech['facts'][0] | dated | {'kind': '企业自述及公开报道', 'limits': [tech['gap']]},
            tech['facts'][1] | dated | {'kind': '公开案例所载自述', 'limits': [tech['gap']]},
        ],
        'commercial': [{'kind': '待验证', 'status': '待核实', 'text': tech['gap'],
                        'sources': tech['facts'][1]['sources']} | dated,
                       {'kind': '未披露 · 公开产品说明', 'status':'未披露', 'text':profile['claims'][0]['limits'][0],
                        'sources':profile['claims'][0]['sources'], 'date':profile['asof']}],
        'difference': [
            peer['facts'][0] | dated | {'kind': '资料对照', 'limits': [peer['gap']]},
            {'text': peer['assessment'], 'kind': '研究分析', 'sources': peer['facts'][0]['sources'],
             'limits': [peer['gap']]} | dated,
        ],
    }


def typed_claims(profile, selections):
    claims = {sha256(claim['text'].encode()).hexdigest(): claim for claim in profile['claims'] if claim['sources']}
    fields = {}
    for key, classifications in selections.items():
        entries = [claims[item['claim']] | {'date': profile['asof'], 'kind':item['kind']}
                   for item in classifications if item['claim'] in claims]
        if entries:
            fields[key] = entries
    return fields


def project_profiles(companies, profiles, reviewed_names, archive_url, stable_id, sample=None, review=None):
    review = review or {}
    by_name = defaultdict(set)
    for key, company in companies.items():
        label = reviewed_names.get(key, {})
        names = [company['name'], label.get('registeredName', ''), *label.get('aliases', ())]
        names.extend(alias for event in company['events'] for alias in event.get('aliases', ()))
        for name in filter(None, names):
            by_name[name_key(name)].add(key)

    # Partial legal-name hits are review candidates. They never establish identity.
    aliases_by_trigram = defaultdict(list)
    for alias in by_name:
        for trigram in {alias[index:index + 3] for index in range(len(alias) - 2)}:
            aliases_by_trigram[trigram].append(alias)
    mapped = {}
    audit = {'items': [], 'redirects': {}}
    for profile in profiles:
        name = profile['name']
        href = archive_url(name)
        research_id = stable_id('research-company', name)
        names = [name, *re.split(r'\s*/\s*|[（(]|[）)]', name)]
        keys = [name_key(value) for value in filter(None, names)]
        choices = set().union(*(by_name.get(key, ()) for key in keys))
        possible = set()
        if not choices:
            for key in keys:
                minimum = 3 if re.search(r'[\u4e00-\u9fff]', key) else 5
                if len(key) < minimum:
                    continue
                for alias in aliases_by_trigram.get(key[:3], ()):
                    if key in alias:
                        possible.update(by_name[alias])
                # Equal-length hits were checked above. The shorter valid aliases
                # must occur among the two lengths considered here.
                for length in (len(key) - 2, len(key) - 1):
                    for start in range(len(key) - length + 1):
                        possible.update(by_name.get(key[start:start + length], ()))
        if confirmed := review.get('confirmed',{}).get(name):
            if confirmed in companies:
                choices = {confirmed}
        if pending := review.get('pending',{}).get(name):
            choices.update(key for key in pending if key in companies)
        if sample and sample['company'] in companies and name == sample['profileName']:
            choices = {sample['company']}
        document = {'name': name, 'href': href, 'date': profile['asof'], 'question': profile['question'],
                    'claims': [claim for claim in profile['claims'] if claim['text'] and claim['sources']]}
        record = {'name': name, 'archive': href, 'date': document['date'], 'companyId': None}
        # A published standalone archive keeps its stable URL until its financing
        # identity has been explicitly confirmed. Similar names remain audit clues.
        if review.get('independent', {}).get(name) == research_id and confirmed not in companies:
            record['candidates'] = sorted((choices | possible) - {research_id})
            choices.clear()
            possible.clear()
        if len(choices) > 1 or (not choices and possible) or not document['claims']:
            candidates = choices or possible
            record.update(mapping='待核' if candidates else '原文', candidates=sorted(candidates),
                          reason=('现有名称证据不足以确认对应主体' if candidates else '档案缺少可追溯的结构化陈述'))
        else:
            key = next(iter(choices), research_id)
            if choices and research_id != key and research_id not in companies:
                audit['redirects'][research_id] = key
            if not choices:
                companies.setdefault(key, {'key': key, 'name': name, 'href': 'company.html?id='+key,
                                           'events': [], 'researchOnly': True})
            record.update(companyId=key, mapping='既有主体' if choices else '独立研究主体',
                          reason='原文陈述尚未逐项按依据和口径复核')
            target = mapped.setdefault(key, {'documents': [], 'fields': {}})
            target['documents'].append(document)
            for field, claims in typed_claims(profile,review.get('profiles',{}).get(name,{})).items():
                target['fields'].setdefault(field,[]).extend(claims)
                record['reason'] = '已整理部分可追溯维度，原文其余内容仍可查看'
            if sample and key == sample['company'] and name == sample['profileName']:
                target['fields'].update(study_fields(sample, profile))
                record['reason'] = ''
        audit['items'].append(record)

    for key, coverage in mapped.items():
        coverage['asOf'] = max([doc['date'] for doc in coverage['documents']] +
                               [entry.get('date','') for claims in coverage['fields'].values() for entry in claims], default='')
        coverage['coverage'] = '已整理结构化研究' if {'business','technology','commercial','difference'} <= coverage['fields'].keys() else '部分研究资料'
        if companies[key].get('researchOnly'):
            coverage['researchOnly'] = True
    audit['counts'] = dict(Counter(record['mapping'] for record in audit['items']))
    audit['counts'].update(archives=len(profiles), mappedCompanies=len(mapped),
                           structuredCompanies=sum(bool(item['fields']) for item in mapped.values()))
    return mapped, audit


def load_projection(companies, labels, filename, stable_id):
    profiles = json.loads(Path('research-library.json').read_text())['profiles']
    sample = json.loads(Path('research-api-sample.json').read_text())
    review = json.loads(Path('research-projection-review.json').read_text())
    return project_profiles(companies, profiles, labels, lambda name: filename('research-profile', name), stable_id, sample, review)
