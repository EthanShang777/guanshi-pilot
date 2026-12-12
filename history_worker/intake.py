"""Stage visible disclosure rows for review. Never publish financing candidates."""
from datetime import date
from pathlib import Path
import json
from urllib.parse import urljoin
from history_queue import save
from knowledge import Knowledge
from reuse import Decisions, company_url, source_round, normalized_name, flag_mixed


class Intake:
    def __init__(self,queue):
        self.queue=queue
        master=queue/'preparation/financing-master.csv'
        self.history=Decisions(Path('historical-financing'),master=master if master.exists() else None)
        self.knowledge=Knowledge(self.history,Path('.'))
        self.count=0

    def capture(self,profile,manager,listing,soup):
        rows=[]
        for block in soup.select('dl[data-id]'):
            fields=[i.get_text(strip=True) for i in block.select('.info-list i')]
            link=block.select_one('a[href*="/company/"],a[href*="/stock/"]')
            full=block.select_one('.txt .block')
            if len(fields)<3 or not link or not full:
                continue
            day,stage,amount=fields[:3]
            try:
                date.fromisoformat(day)
            except ValueError:
                continue
            issuer=full.get_text(strip=True)
            url=company_url(urljoin(listing,link['href']))
            brand=block.select_one('.txt')
            parties=[dict(text=b.get_text(strip=True),url=urljoin(listing,b.select_one('a[href]')['href']) if b.select_one('a[href]') else '') for b in block.select('.vc b')]
            raw=block.get_text(' ',strip=True)
            stage=source_round('投资界',stage)
            self.knowledge.registry.observe(issuer,url,day,stage,block['data-id'])
            rows.append(dict(company=issuer,date=day,round=stage,amount=amount,provider='投资界',
                source=listing,sourceBrand=next(brand.stripped_strings,'') if brand else '',
                companyLinks=[dict(text=issuer,url=url)],sourceActors=parties,
                raw=dict(sourceRow=block['data-id'],text=raw,round=fields[1])))
        if not rows:return
        flag_mixed(rows)
        for r in rows:
            ids=set(self.history.names.get(normalized_name(r['company']),()))
            ids.update(self.history.links.get(r['companyLinks'][0]['url'],()))
            r['companyIds']=sorted(ids)
            r['candidates']=[]
            for cid in sorted(ids):
                for day,stage,eid in self.history.timeline.get(cid,()):
                    gap=abs((date.fromisoformat(r['date'])-day).days)
                    if gap<=90:
                        r['candidates'].append(dict(companyId=cid,eventId=eid,date=day.isoformat(),
                            daysApart=gap,round=stage,amount=self.history.rows[eid]['amount'],
                            managerOverlap=manager in self.knowledge.labels[eid],sourceOverlap=[]))
            action,cid,value=self.knowledge.resolve(r)
            number=profile.split(':')[1]
            own={a['text'] for a in r['sourceActors'] if a['url'] in {
                f'https://{host}{prefix}/vc/{number}.html' for host in ('m.pedaily.cn','vc.pedaily.cn') for prefix in ('','/vc')}}
            if own!={manager}:
                action,value='review','来源未明确列出该投资方'
            r.update(action=action,companyId=cid,result=value,needsFullPreflight=True)
        from hashlib import sha256
        key=sha256((profile+'|'+listing).encode()).hexdigest()
        path=self.queue/'preparation'/'observations'/(key+'.json')
        data=dict(profile=profile,institution=manager,source=listing,scope='visible rows only',rows=rows)
        if not path.exists() or json.loads(path.read_bytes())!=data:
            save(path,data)
            self.count+=len(rows)
