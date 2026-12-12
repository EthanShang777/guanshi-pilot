"""Reconcile unchanged observations against archived judgments, separately from prediction."""
from pathlib import Path
from collections import Counter
import json
import sys

from review_memory import Reviews, observation
from replay_investments import samples, table
from reuse import Decisions, raw_table
from history_queue import save


def reconcile(root, out):
    current=Decisions(Path('historical-financing'), master=root.parents[1]/'观势V2融资上线总表_20261124.csv')
    reviews=Reviews()
    summary={}
    for name,_,last,size,batch in samples[:10]:
        outcome=table(root/name,last)
        for t in outcome['rows']:
            reviews.learn(t,t.get('source') or t.get('url'),t.get('batch') or
                          t.get('formalDisposition',{}).get('acceptedThrough') or batch)
    target=out/'reviewed-observations.json'
    save(target,reviews.export())
    reviews=Reviews.read(target)
    for name,_,last,size,batch in samples[:10]:
        raw=raw_table(table(root/name,'*企查查*投资事件*原表.json'),current)
        results=[]
        for row in raw['rows']:
            resolution=reviews.resolve(row,current.rows)
            if resolution is None:
                resolution=('unseen','','来源字段变化')
            results.append(dict(row=row['row'],company=row['company'],action=resolution[0],
                                companyId=resolution[1],result=resolution[2],
                                batches=sorted(reviews.batches.get(observation(row,row['source']),()))))
        assert len(results)==size
        summary[name]=dict(Counter(t['action'] for t in results))
        save(out/(name+'-历史复用.json'),results)
    save(out/'reuse-summary.json',summary)
    print(summary)


if __name__=='__main__':
    reconcile(*map(Path,sys.argv[1:]))
