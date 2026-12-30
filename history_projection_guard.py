"""Recheck exact new financing links against a fresh build and the public copy."""
from collections import defaultdict
from pathlib import Path
import hashlib,json

def digest(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def backlinks(record,links):
    if not isinstance(record,dict) or record.get('redirect') or not record.get('name'):return None
    subset=[row for row in record['events'] if row[0] in links]
    if not subset or len(subset)!=len({row[0] for row in subset}):return None
    return digest([record['name'],sorted(subset,key=lambda row:row[0])])

def registry_fields(record,kind,country):
    if kind=='deal' and record.get('country')==record.get('location')==country:
        return dict(record,country='',location='')
    if kind=='company' and record.get('location')==country:
        return dict(record,location='')
    if kind=='search' and record[10]==country:
        return record[:10]+['']+record[11:]

def selected_records(root, targets):
    """Read each requested shard once, retaining only records in this local projection."""
    groups = defaultdict(set)
    for ref in targets:
        name, ident = ref.split(':')
        groups[name].add(ident)
    loaded = {}
    def records(name):
        if name not in loaded:
            data = json.loads((root/name).read_bytes())
            wanted = groups[name]
            if isinstance(data, list):
                loaded[name] = {row[0]:row for row in data if row[0] in wanted}
            else:
                loaded[name] = {k:data[k] for k in wanted if k in data}
        return loaded[name]
    return records



# Four approved short names introduced after snapshots 2077 and 2148.
# Reverting only name, legal aliases and corresponding investor labels restored
# every original full record digest and all sixteen pinned backlink digests.
# Bind the exact queue version and both full records. No field is ignored.
_REVIEWED_DISPLAY = {'records/company-12.json:126b2b42ea02e8190a49ffda': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'ea7bfdff6a54da7c23cb58dff94e4ba7f4650cd2eedcbb792ef8f88d522c13b7', '3be0b4e9d117aa32f7558b59fa346cce7212c265094966f4dd2f4913358be3e7'],
    'records/company-3a.json:3af0ef81658f4a8472aa2645': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'a293f2ec0e08c829197f182d73211af4761e1f32b68e088475e83edcaff2e8ba', 'f12cd7a873fda6c44a61249ce9e29e5d793d5e28b6026cc7df04a53603111191'],
    'records/company-f9.json:f97196d4fdc2a75c13b9e28b': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'd961d81d3afc1876f290c9fb8bc7012306d38e0a69f27b151b7512fd5ec00f6d', '5f6deff0a8ce458bdad8148b201bb77bc74adcf31a0d869ba7c9e2fe8f3582b9'],
    'records/deal-2b.json:2bebdc38442a2d90e541ee43': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '3600c8555ad2ea0fa42b294c9de4c6cebaa7370fdb43f7a778de72cfbc53782c', '50a4e692fbbbca14c7b0fe99ba6c875994d98de28b7d9922ce52c9fe71e4c30c'],
    'records/deal-53.json:53e7839a32ce2b4df153cc66': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'c7bdae4d67abae32a76b1e4b7255c64d5bd717b91e09c62b4a7d3bf3af966601', '3d0b531f492acc8a31bf6caa5d57d03d71556aa2fac5af228d43c27d34687f1a'],
    'records/deal-af.json:afa8c708e60fd387bc348d40': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '7cebf1a722f036652efa5b6a74a01c283bd13c84a6cd3c45ddb283de2c6ca155', '839e29d753450039a1fc5d6481be14a66882c84c7acc1127d023c716f43f3bff'],
    'records/institution-11.json:11d38a72a4d3f82770f03c9d': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'd8d684c7899da5ff6092c5f50bbd4c1f1bbff06842904205816ba78eca908b5c', '444c197759790c3d70df5d8d63756809bb2c2ffcbe0d92e21118394f56c28fb4'],
    'records/institution-1c.json:1c017a0d64c81c7e94421973': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'a4a47423272290bae2eba7e0743662a059a2d86d59a495e9f43f96cb5796343c', 'cc3cd1ad45416958e70d7c7238adb2ae2d21d4f63b57939bfd73c7c8c46e91d4'],
    'records/institution-2f.json:2f905538048b9ccea83e91a3': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '5f07a285a7897a9076acdc8ae4872b51da6d7cc1f08e8e9cfd2d9a34644f25e3', '8968214776642ce5144d8eadf7895f97d700c730bb255f8213ac73ccf7335d27'],
    'records/institution-33.json:33892188ecedac51386952b3': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '390d19edd96d2e0ed411ede10a5fcb3a75e2271630adf576fc76ad8c814cf261', '7f1e01b488a8ad2456b8ace085fc57c99c45eac8ccf2999c7881645b106c9705'],
    'records/institution-4e.json:4e7df3a3645ffc5fc4f643fa': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '87f6367af1f5e4686358af85a88e359510363514c7d6b93961ad8f1e73a80771', '3786805ba7b982dc87400f135462115d775bd2c0c475f1da1fbbd0f240e177d3'],
    'records/institution-5d.json:5da9cd481b0364fbff453caf': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'f1046b6abf54074592c9b8689eba492df432818ab2b66a09840265888f30fc8d', '138a8532eb7d723ce8bf07ea354984cc53f4811b5e0017be4feb9dae525c965d'],
    'records/institution-92.json:92d6b858a4428a23457aa113': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '65a0bd9ff0c2fcb4511b9b31bba447a3d4fc1667bde6f2018a359649f0c8ec3a', 'e0b2a344c2c5a91f75bb69a1fc75d4575fa79fe20c54d739453d9b35cf47f4c6'],
    'records/institution-a3.json:a3cff4b75872ac935ca0b5a0': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '947cfb33e857700476e48ed1e5929f0d336e2ab36bd970582ff7ed8e8996d60b', '7e40d42429602f0be7d7e8e47b27ec9ff741463bb297e2eaa4bb0a57fe0047fa'],
    'records/institution-c0.json:c01a8bbc51b792cd302c0da7': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'e830778d2899b2e97eedb15e2b5a0da40bcf5e4985c6cc9597a230ff0698f226', '90110a239ecac0c0e0f868f4a881068a2ad54b601f0a4bb6896a1827599cad49'],
    'records/institution-d6.json:d6a1cd9cb6670d7017e4e110': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '7db2a50d9498774543e244ca346dd09a2c3662bd64a163a5b0e252344434bd2c', 'c836e3b38f682a02211df074fba9ed7a12a98df2ae2f3fbe97006ceef96457a7'],
    'records/search-2026.json:2bebdc38442a2d90e541ee43': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', 'c717dd74d402c42622729587548d22a153ca628ebd92ec925795468533148ca3', '9b1e70ae7652cd13e308ac73c3672688c7afa367c981698af126d85cf8e836a2'],
    'records/search-2026.json:53e7839a32ce2b4df153cc66': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '7cf9c7070824eb035823478b847a1c81409264f101e0d8d770f5174f5a9db041', '8c0bbf1838eccdb464bed3e7b11835945a016efd07b05172b28bf8bb23f5757b'],
    'records/search-2026.json:afa8c708e60fd387bc348d40': ['5dc201955eafee30e45455e2f151d8f36bfac6f05cdc55d6a06499232cc2acc2', '864580031b5026b6ffb3f964e62093599e1075cfde87df95277e1bdc23f12c47', '44c535fa564e94768c65f00eda2d9d2188bb6d3ea85b933455de66f4be5e6fe3'],
    'records/search-2026.json:cd83b61274c4c117adfd2a1f': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '57a30383c7fb998fa7ca1a9321380cc17678176e5dd100d433bf4538db88d5bb', '345188a1fc4a34423ae8fd2d67e60fde1891bfd57a1de58f0b3ef8dced0f4ede'],
    'records/company-6a.json:6a1356bb1ad23834b88afe94': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '5a27a73d09f2bb1f8f86474b2ab58a2082b398c79257b4f86aaa852b7bb2baf0', '3380efd1a1d2d9f5bf7d1048ed7460516b3e83bcd29cdd90f560009044997a65'],
    'records/deal-cd.json:cd83b61274c4c117adfd2a1f': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '138e972f8894f705ace2e3b16ebbea4c7980b42505afe98afc8da9e4592a0e4e', '0d507e232716b1bb0bf381f220b97b8d9d69219bffbc9b00eca5f4d9a02b5486'],
    'records/institution-2b.json:2be2145f669229b225dba541': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', 'adec5034e33cb21fbf327d8ed3a57388b889fef8b6a6d29c2953941dd197c709', 'e839cf36eda84f9321972f10aac93867f2ab9d9ff43d0e9c0aafcfdb8bf1e4e4'],
    'records/institution-3d.json:3d27878cca0f26956ceeabe5': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '13007d2506c44af0c74499be6ec51cbcd93acc36427a6abea52e7156221b2e8a', '79b12f16e358a731e31a9194e9faf38125aa8b957f95481190ecd59c9c720fbe'],
    'records/institution-49.json:497b36ff5d41e53b19d503b6': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '72dd87ff8b1c7dc8e5916bc6a4cde0b0974a63647287d09849ad3f40822c1600', '815783ce165ca12c5cf87ac848f1839ccc20bc708598afe04cace5dc97443711'],
    'records/institution-5a.json:5a8addb811d4cfd4a53641dc': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', 'cd2893716b158ef8ae985bba608d2595ad4378dbf6cd2ad7561e2a1c688ad988', '04a2b689c297cd9d6ab7c5f8a3164bbc4200b358d1d6480c4a91e24a5d9411b7'],
    'records/institution-a5.json:a5ccfd0ce848ecebf74ae6b8': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '88b99f2b8921af295c6254593a072d925f73a1866543bddc8ee1134f7acdf956', 'de6f73d28dccda1f50c29f4467aaca447bd9d4e9e33ebfc5ef546297cc835e5f'],
    'records/institution-ac.json:ac723b61ced994ec42185052': ['3d632ea31c6afe8a96a29233f9f50c9870cc60fb6959d8f0f9d238f8c499563e', '0ef95bf941e661603b6ceabf511d17b6326ee067828f7cb4a90bc562d9104abd', 'df32954bcff0a37f3c021a66ffc17d9320423ba59899ea0614ccfb370fd72422']}

# Batch 2184. Reverting only the reviewed 群元共振 short name and legal
# alias fields reproduced all six full records and all seven backlink pins.
_REVIEWED_DISPLAY.update({
    "records/search-2026.json:096448e9620f3ec3c5da1028": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "ed9d9e7a9a79a027afc5622ba155467dd73b171c8be3f45cb685bfc2b8d084f7",
        "baf30d50b8431b6520a4cad07fff9e95a4d10be81cc8a35bad037d1ca3adade1"
    ],
    "records/company-47.json:4777de5d2ab01101c1a4d5d0": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "62460e6e33013efa7dc8a6ef85589b6ef9b17536fa1f4b62dc3742f58c0ceede",
        "9d528f23ccae9ab1ed2f6e4c0923c2fc50ff8902724bc126ee460af9c89d3162"
    ],
    "records/deal-09.json:096448e9620f3ec3c5da1028": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "a57dc844913355b9a003f6837674ebceee6ba318d0acdd9ca17a5d509a218cf0",
        "abb163a510e8dfbcbf8278c12a13c7f33a03177f9fab388aba71220cfdea2c7f"
    ],
    "records/institution-0a.json:0af0d35e0a91ab34f3c67675": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "36bc5654ef68b7cdcae5f24c6593ce81664ff739acae245da317c035250ba6f8",
        "3b659ecc187b74eb1de1e4cd2be9de203b031ff02a08d6a4d72e51293c2f758b"
    ],
    "records/institution-91.json:91aa947ffefff3f70ccd6c43": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "c68fcda02b01062050fbc19cae0b945fe92ad3d1f98c2be29e2a4d03c4699e2f",
        "4a690e4a56cc37f85ddc4462e3569920b109d321f72e374e3c574a3d5801f6ee"
    ],
    "records/institution-ed.json:ed188730f8b27c0f114749ff": [
        "41475b3045a7ee73a804c96735f5f5f38df49e620bead612347493d04fca6f5f",
        "427da15b7080ec5643408fad0a474f266535357c9172b9cd69fefd6375ce61d2",
        "6b0da8b27c30765bc22142d41348c21ae40904a3c69fe4de5861dd7e9a2ccf09"
    ]
})


def reviewed_display(ref, owner, frozen, item):
    pin=_REVIEWED_DISPLAY.get(ref)
    if pin and owner and pin[:2]==[owner.get('version'),frozen] and digest(item)==pin[2]:
        return pin[2]


def reviewable(web,entries,root=Path('public')):
    """Return full new fingerprints only for reviewed representation changes."""
    from record_identity import stable_id
    import csv
    records = selected_records(root, web)
    result=dict(web)
    owners={ref:entry for entry in entries for ref in entry['web']}
    insertions = defaultdict(set)
    for index, entry in enumerate(entries):
        if len(entry['files'])!=1 or not entry['replay'].get('eventInserts'):continue
        path=next(iter(entry['files']))
        if not path.startswith('historical-financing/') or not path.endswith('.csv'):continue
        if '-verified-' not in path:continue
        payload=Path(path).read_bytes()
        if hashlib.sha256(payload).hexdigest()!=entry['files'][path][1]:raise ValueError('Changed queue CSV')
        countries=defaultdict(set)
        links=set()
        for row in csv.DictReader(payload.decode('utf-8-sig').splitlines()):
            eid=stable_id('event',row['event_id'])
            links.add('deal.html?id='+eid)
            if not any(entry['replay'].get(k) for k in ('eventCorrections', 'institutionEvidenceWrites', 'fundEvidenceWrites')):
                cid = stable_id('company', row['company_id'])
                deal = f'records/deal-{eid[:2]}.json:{eid}'
                if entry['web'].get(deal) and owners.get(deal) is entry:
                    insertions[index, cid].add('deal.html?id='+eid)
            if row['company_id'].startswith('co:cn_uscc:'):
                cid=stable_id('company',row['company_id'])
                countries['company'].add(cid)
                countries['deal'].add(eid)
                countries['search'].add(eid)
        for ref,old in entry['web'].items():
            if owners[ref] is not entry or not old:continue
            name,ident=ref.split(':')
            kind=name.split('/')[1].split('-')[0]
            pin=entry.get('pinnedBacklinks',{}).get(ref)
            if not (kind=='institution' and pin or ident in countries[kind]):continue
            item=records(name).get(ident)
            if not item or digest(item)==old:continue
            if kind=='institution':
                if backlinks(item,links)!=pin:continue
            else:
                original=registry_fields(item,kind,'中国')
                if not original or digest(original)!=old:continue
            result[ref]=digest(item)
    source = None
    for ref, old in web.items():
        if not old or not ref.startswith('records/company-') or result[ref] != old:
            continue
        name, ident = ref.split(':')
        item = records(name).get(ident)
        if not item or digest(item) == old or 'classification' not in item:
            continue
        if source is None:
            source = json.loads(Path('company-classifications.json').read_bytes())['companies']
        if classification_delta(item, ident, old, source):
            result[ref] = digest(item)
    source_targets = {}
    for ref, old in web.items():
        owner = owners.get(ref)
        if not owner or not old or not ref.startswith('records/company-') or result[ref] != old:
            continue
        replay = owner['replay']
        if (replay.get('institutionEvidenceWrites') != 1
                or any(replay.get(key) for key in ('eventInserts', 'eventCorrections', 'fundEvidenceWrites'))):
            continue
        name, ident = ref.split(':')
        item = records(name).get(ident)
        if item and digest(item) != old:
            source_targets[ref] = (ident, item, old)
    if source_targets:
        result.update(company_source_deltas(source_targets, entries))
    # The company page uses a brand, but a portfolio link may use its legal name.
    # Prove both records against the frozen pair, changing exactly one label.
    for ref, old in web.items():
        owner = owners.get(ref)
        if not owner or not old or not ref.startswith('records/institution-') or result[ref] != old:
            continue
        replay = owner['replay']
        if (len(owner['web']) != 2 or replay.get('institutionEvidenceWrites') != 1
                or any(replay.get(k) for k in ('eventInserts','eventCorrections','fundEvidenceWrites'))):
            continue
        name, iid = ref.split(':')
        item = records(name).get(iid)
        if not item or digest(item) == old:
            continue
        for other, pin in owner['web'].items():
            if not other.startswith('records/company-') or not pin:
                continue
            shard, cid = other.split(':')
            company = records(shard).get(cid)
            if not company or digest(company) != web.get(other):
                continue
            if owners.get(other) is not owner:
                if not prove_company_inserts(company, other, owner, entries, insertions):
                    continue
            elif digest(company) != pin:
                continue
            if portfolio_label_delta(item, iid, company, cid, old):
                result[ref] = digest(item)
    # Only a specifically pinned empty participant list can be filled. All
    # other company fields, including the incoming batch, must hash identically.
    from record_identity import reviewed_rules
    for spec in reviewed_rules().get('scopeReviews', []):
        if not (pin := spec.get('frozenCompany')):
            continue
        cid = spec['owner']
        name = 'records/company-' + cid[:2] + '.json'
        ref = name + ':' + cid
        if web.get(ref) == result.get(ref) == pin:
            company = records(name).get(cid)
            if participant_delta(company, spec, pin):
                result[ref] = digest(company)
    for ref in _REVIEWED_DISPLAY.keys() & web.keys():
        name,ident=ref.split(':')
        matched=reviewed_display(ref,owners.get(ref),web[ref],records(name).get(ident))
        if matched:
            result[ref]=matched
    return result


def prove_company_inserts(company, ref, owner, entries, insertions):
    """Walk later frozen company versions backwards, allowing only CSV-backed additions."""
    cid = ref.split(':')[1]
    start = next(i for i, entry in enumerate(entries) if entry is owner)
    current = company
    for i in range(len(entries)-1, start, -1):
        entry = entries[i]
        if ref not in entry['web']:
            continue
        links = insertions.get((i, cid))
        if not links or digest(current) != entry['web'][ref]:
            return False
        rows = current.get('events', [])
        if any(not isinstance(row, list) or not row for row in rows):
            return False
        removed = [row[0] for row in rows if row[0] in links]
        if len(removed) != len(links) or set(removed) != links:
            return False
        current = current | dict(events=[row for row in rows if row[0] not in links])
    return digest(current) == owner['web'][ref]


def participant_delta(company, spec, frozen):
    from record_identity import stable_id
    if (not company or company.get('redirect') or len(spec['reports']) != 1
            or spec['fields'] or not spec.get('add') or spec['add'] != spec['verifiedInvestors']):
        return False
    report, = spec['reports']
    href = 'deal.html?id=' + report['id']
    parties = [[n, 'institution.html?id='+stable_id('institution', n)] for n in spec['add']]
    events = company['events']
    matches = [i for i, row in enumerate(events) if row[0] == href]
    if len(matches) != 1:
        return False
    i, = matches
    row = events[i]
    if (row[1:4] != report['signature'] or row[4] != parties
            or not spec['sources'] or not set(spec['sources']) <= set(row[5])):
        return False
    original = events[:i]+[row[:4]+[[]]+row[5:]]+events[i+1:]
    return digest(company | dict(events=original)) == frozen


def portfolio_label_delta(item, iid, company, cid, frozen):
    if item.get('redirect') or company.get('redirect') or not item.get('name'):
        return False
    brand, legal = company.get('name'), company.get('registeredName')
    if not brand or not legal or brand == legal:
        return False
    from institution_evidence import disclosure_order
    rows = item.get('portfolioDisclosures', [])
    if rows != sorted(rows, key=disclosure_order, reverse=True):
        return False
    for i, row in enumerate(rows):
        if (row.get('href') != 'company.html?id='+cid or row.get('kind') != 'portfolio'
                or row.get('name') != legal or not row.get('source')):
            continue
        mirror = row | dict(name=item['name'], href='institution.html?id='+iid)
        if mirror not in company.get('portfolioDisclosures', []):
            continue
        proposed = rows[:i]+[row | dict(name=brand)]+rows[i+1:]
        # An alias changes the second sort key even when dates are equal.
        # Reproduce the exact queue projection. Never compare unordered rows.
        proposed.sort(key=disclosure_order, reverse=True)
        if digest(item | dict(portfolioDisclosures=proposed)) == frozen:
            return True
    return False


def company_source_deltas(targets, entries):
    """Rebuild append-only identity provenance from the exact reviewed evidence seed."""
    from company_names import reviewed_names
    from institution_evidence import SEED, compile_evidence

    seed_versions = [entry['files'][str(SEED)][1] for entry in entries if str(SEED) in entry['files']]
    if not seed_versions:
        return {}
    payload = SEED.read_bytes()
    if hashlib.sha256(payload).hexdigest() != seed_versions[-1]:
        raise ValueError('Changed reviewed institution evidence seed')

    labels = reviewed_names()
    sources = defaultdict(list)
    for _, _, _, company, _, url, raw in compile_evidence(json.loads(payload)):
        label = labels.get(company)
        observation = json.loads(raw)
        if label and observation.get('companyKey') and observation['companyName'] == label['registeredName']:
            sources[company].append(url)

    result = {}
    for ref, (ident, item, frozen) in targets.items():
        label = labels.get(ident)
        if (not label or not sources[ident] or item.get('redirect')
                or (item.get('name'), item.get('registeredName')) != (label['name'], label['registeredName'])):
            continue
        base = label['sources']
        if (item.get('nameSources') == list(dict.fromkeys([*base, *sources[ident]]))
                and digest(item | {'nameSources': base}) == frozen):
            result[ref] = digest(item)
    return result


def classification_delta(item, ident, frozen, source):
    """Accept a new non-product status only, with two independent exact fingerprints."""
    if not isinstance(item, dict) or item.get('redirect') or not item.get('name'):
        return False
    status = item.get('classification')
    if not isinstance(status, dict) or status.get('status') not in {'queued', 'identity_conflict'}:
        return False
    if (status.get('companyId') != ident or status.get('name') != item['name']
            or status.get('products') != [] or status.get('evidence') != []
            or status.get('usingLastVerified') or status.get('verifiedAt')
            or digest(source.get(ident)) != digest(status)):
        return False
    return digest({k:v for k,v in item.items() if k != 'classification'}) == frozen
