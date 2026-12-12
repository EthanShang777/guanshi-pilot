"""Compare frozen first-pass candidate sets with separately saved historical outcomes."""
import json
import sys
from collections import Counter
from pathlib import Path
from triage import route, key

root, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True, parents=True)
samples = [('成都技转创投','*215*首轮*','*215*逐行*',215),('西高投','*119*首配*','第802*固定ID.json',119),
           ('中科创星','*937*首轮*','*937条*全表*',937)]
summary = {}
for name, first, last, size in samples:
    def read(pattern):
        path, = (root/name).glob(pattern)
        return json.loads(path.read_bytes())
    source = read(first)
    rows = source['rows']
    predicted = route(rows)
    truth = {r['row']:r for r in read(last)['rows']}
    assert len(rows) == len(truth) == len({r['row'] for r in rows}) == size
    totals = Counter()
    tasks = []
    results = []
    for row, (action, reason) in zip(rows, predicted, strict=True):
        t = truth[row['row']]
        assert key(row) == (t.get('company') or t['rawCompany'],t.get('date') or t['rawDate'],t.get('round') or t['rawRound'])
        ids = t.get('formalDisposition', {}).get('eventIds') or t.get('eventIds') or t.get('resolvedEventIds') or [t.get('eventId')]
        ok = True
        if action == 'match' and reason not in ids:
            ok = False
            totals['idMismatch'] += 1
        if action == 'candidate':
            if name == '成都技转创投':
                ok = t['formalDisposition']['category']=='已核原事件或同一观察' and len(ids)==1
            else:
                ok = t.get('decision',t.get('status')) in {'补可明确的来源事件','补独立来源事件','按原表保留独立来源事件','原来源独立事件'}
            if not ok:
                totals['candidateDisagreement'] += 1
        totals[action] += 1
        results.append(dict(row=row['row'],action=action,detail=reason,referenceIds=ids,disagrees=not ok))
        if action=='review' or not ok:
            tasks.append(dict(action=action, reason=reason if ok else '历史结果与自动候选不一致', source=source.get('source'), row=row, historicalOutcome=t))
    summary[name] = dict(totals, total=size, reviewWithDifferences=len(tasks))
    (out/(name+'-逐行结果.json')).write_text(json.dumps(results,ensure_ascii=False,indent=2))
    (out/(name+'.json')).write_text(json.dumps(tasks,ensure_ascii=False,indent=2))
print(summary)
(out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
