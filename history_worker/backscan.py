"""Bounded pagination and public-index reconciliation. A search miss is never an insert."""
from datetime import date
import re
from bs4 import BeautifulSoup
from record_identity import normalized_name

def pages(state,get,flash,base,errors,limit=6):
    cursor=state.setdefault('history',dict(next=2))
    known=set(state['news'])
    seen=set()
    # Revisit recent pages until the previous hourly boundary is reached.
    last=set(cursor.get('recent',[]))
    recent=[]
    caught=False
    start=cursor['next']
    for page in range(2,start+limit):
        if page>10000:break
        if page<start and (caught or page>7):continue
        try:
            raw=get(base+'/first/p'+str(page))
            ids=tuple(n['data-id'] for n in BeautifulSoup(raw,'html.parser').select('li[data-time][data-id][data-url]'))
            if not ids or ids in seen or not all(x.isdigit() for x in ids):raise ValueError('invalid page')
            seen.add(ids)
            if page<=7:
                recent.extend(ids)
                if last.intersection(ids):caught=True
            batch=flash(raw)
            if page==cursor['next'] and cursor.get('ids')==list(ids):raise ValueError('repeated page')
            state['news'].update(batch)
            if page==cursor['next']:
                cursor.update(next=page+1,ids=list(ids))
        except (OSError,ValueError,KeyError) as exc:
            errors['first/p'+str(page)]=str(type(exc).__name__)
            break
    if recent:
        if last and not caught:errors['recent']='previous boundary not reached'
        cursor['recent']=recent
    print('Archive next',cursor['next'],'new source IDs',len(set(state['news'])-known),flush=True)

def reconcile(state,fetch,errors):
    import update
    leads={k:v for k,v in state['news'].items() if re.search('融资|领投|跟投',v['title'])}
    leads.update({u:dict(title=d['title'],date=d['day'],source=u) for u,d in state['cvCheck'].items()})
    matches=state.setdefault('matches',{})
    groups={}
    for key,item in leads.items():
        try:day=date.fromisoformat(item['date'][:10])
        except ValueError:continue
        groups.setdefault(day.year,[]).append((key,item,day))
    for key in set(matches)-set(leads):del matches[key]
    years=sorted(groups,reverse=True)
    if len(years)>2:
        slot=state.get('yearSlot',0)%(len(years)-1)
        state['yearSlot']=slot+1
        years=[years[0],years[slot+1],years[-1]]
    for year in dict.fromkeys(years):
        try:
            rows=fetch('records/search-'+str(year)+'.json')
            if not isinstance(rows,list) or not rows:raise ValueError()
            index={}
            for r in rows:
                if not isinstance(r,list) or len(r)<7:raise ValueError()
                for name in [r[1],*(r[2] if isinstance(r[2],list) else [])]:
                    if isinstance(name,str) and name:index.setdefault(normalized_name(name),[]).append(r)
        except (ValueError,OSError,KeyError,TypeError):
            errors[str(year)]='index unavailable'
            continue
        for key,item,day in groups[year]:
            m=update.COMPANY.search(item['title'])
            name=m[1].strip(' ，：“”') if m else ''
            candidates=[r[0] for r in index.get(normalized_name(name),[]) if re.fullmatch(r'\d{4}-\d\d-\d\d',r[3]) and abs((date.fromisoformat(r[3])-day).days)<=14]
            matches[key]=dict(label=name,nearby=sorted(set(candidates)),status='check-match' if candidates else 'check-gap' if name else 'check-title')
    print('Supplemental leads',len(matches),'without a nearby exact label',sum(x['status']=='check-gap' for x in matches.values()),flush=True)
