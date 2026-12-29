"""One manually reviewed source can support both industry and company paths."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from profile_evidence import LEGAL, PE, KR


@lru_cache(maxsize=1)
def reviews():
    path = Path(__file__).with_name("directory-path-reviews.json")
    return json.loads(path.read_bytes()) if path.is_file() else {}


def binding(key, name, root, raw, legal, url, digest, headline, group, leaf, code):
    fields = [key, name, root, raw, legal, url, digest, headline, group, leaf, code]
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def literal(key, root, raw, legal, url, digest, headline):
    """No partial matches, generated product names or inferred labels for unseen IDs."""
    entry = reviews().get(key)
    if not isinstance(entry, list) or len(entry) != 5:
        return
    name, group, leaf, code, pin = entry
    if (not all(isinstance(v, str) and v for v in entry)
            or not LEGAL.fullmatch(legal or '') or not (PE.fullmatch(url or '') or KR.fullmatch(url or ''))
            or not re.fullmatch('[a-f0-9]{64}', digest or '')
            or not re.fullmatch(r'[一-龥A-Za-z0-9-]{3,24}', leaf)
            or not (headline or '').startswith(leaf)
            or not re.fullmatch(r'(?:(?:研发|制造|生产|设计|销售|开发|研制|运营|产销|经营|制作){1,3}(?:服务)?商?|厂商|服务商|服务提供商|供应商|提供商|开发服务|运营服务商)', headline[len(leaf):])
            or binding(key, name, root, raw, legal, url, digest, headline, group, leaf, code) != pin):
        return
    return group, leaf


def refine(result, key, name, root, raw, paths, decision, families):
    """Use only an independently approved destination for this projected detail."""
    row = reviews().get(key)
    if (not row or len(paths) != 1 or not decision or decision.get('method')
            or (root, raw) != (decision.get('root'), decision.get('raw'))
            or result[3] not in ('档案产品线', '主业待核', '原行业保留')
            or result[2] or result[1] != '待细分'):
        return result
    pair = literal(key, root, raw, decision.get('legal'), decision.get('url'),
                   decision.get('hash'), decision.get('headline'))
    if (not pair or row[0] != name or tuple(paths[0]) != pair
            or (decision.get('group'), decision.get('direction')) != pair):
        return result
    from profile_subsectors import validate
    validate(decision, key)
    target = families.get(row[3])
    if (not target or target[1] == '待细分' or pair[1] == target[1]
            or result[0] not in ('unknown', target[0])):
        return result
    return target[0], target[1], pair[1], '档案产品线'
