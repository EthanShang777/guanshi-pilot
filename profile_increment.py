"""Offline review intake. No fetch, write, publication or implicit approval."""
from collections import defaultdict
import re
from urllib.parse import urlsplit
from history_queue import digest


def review_delta(rows, baseline, contexts, receipts, blocked):
    """Only final prior reviews may suppress a repeat. Include dependency versions."""
    groups=defaultdict(dict)
    for item in rows:
        key,field=item['id'],item['field']
        if (not re.fullmatch('[0-9a-f]{24}',key) or key not in baseline or key not in contexts
                or field not in ('industry','company','business','website','product')
                or not item['legal'].strip() or not isinstance(item['proposal'],dict)
                or not item['proposal'] or not item['evidence']):
            raise ValueError('Invalid review input')
        sources={}
        for proof in item['evidence']:
            url=urlsplit(proof['url'])
            if (url.scheme!='https' or not url.hostname or url.username or url.password
                    or not re.fullmatch('[a-f0-9]{64}',proof['sha256']) or not proof['quote'].strip()):
                raise ValueError('Missing public original')
            sources[digest(proof)]=proof
        context=contexts[key]
        if not all(context.get(x) for x in ('legal','rules','dependencies','published')):
            raise ValueError('Missing review context')
        normalized=dict(item,evidence=[sources[h] for h in sorted(sources)])
        token=digest([normalized,context,baseline[key]])
        groups[key,field][token]=normalized
    result=defaultdict(list)
    for (key,field),options in sorted(groups.items()):
        if (key in blocked or len(options)!=1
                or any(v['legal']!=contexts[key]['legal'] for v in options.values())):
            result['isolated'].append((key,field))
            continue
        token,item=next(iter(options.items()))
        if baseline[key]==[3,3,3]:
            result['complete'].append((key,field))
        elif receipts.get(token) in ('published','rejected'):
            result['unchanged'].append((key,field))
        else:
            result['review'].append((token,item))
    return dict(result)
