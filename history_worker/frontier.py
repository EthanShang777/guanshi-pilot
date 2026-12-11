"""Advance a bounded set of investor profiles per run and retain newly disclosed co-investors."""
import json
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urljoin, urlsplit
from remote_source import page, legal_names
from discover import discover
from qcc import historical_index
from record_identity import stable_id
from history_queue import pending
from identity_check import existing


def links(node, base):
    for anchor in node.select("a[href]"):
        url=urljoin(base,anchor["href"])
        if urlsplit(url).hostname not in {"m.pedaily.cn","vc.pedaily.cn"}:
            continue
        match=re.fullmatch(r"/(?:vc/)?(vc|company|stock)/(\d+)\.html",urlsplit(url).path)
        if match:
            yield match[1],match[2],anchor.get_text(strip=True),url


def advance(queue, sources, prepare, live):
    state_path=queue/"preparation"/"investor-profiles.json"
    state=json.loads(state_path.read_bytes()) if state_path.exists() else {}
    for key,refs in discover(sources).items():
        if key.startswith("pedaily:"):
            state.setdefault(key,{"name":refs[0][0]})
    today=date.today()
    due=sorted((k for k,v in state.items() if v.get("next","")<=today.isoformat()),
               key=lambda k:(state[k].get("next",""),k))
    directory=live("records/institution-directory.json")["rows"]
    names={s for row in directory for s in [row[0],*row[4]]}
    index=historical_index(Path("historical-financing"))
    published={}
    def company_identity(company_page, brand):
        if company_page not in published:
            html=page(company_page)
            labels={t.strip() for t in html.stripped_strings}
            ids={stable_id("company",company_id) for (name,_,_),matches in index.items()
                 if name in labels and ("公司" in name or "合伙" in name)
                 for company_id,_ in matches}
            # A title/status sidebar can mention other issuers. Ambiguous pages stay pending.
            if len(ids)==1 and any(brand in label for label in labels):
                identifier=ids.pop()
                record=live("records/company-"+identifier[:2]+".json").get(identifier,{})
                if record.get("name") in labels or record.get("registeredName") in labels:
                    published[company_page]=identifier
        return published.get(company_page)

    entries=pending(queue)
    queued=0
    for key in due[:4]:
        item=state[key]; name=item["name"]; number=key.split(":")[1]
        profile_url=f"https://m.pedaily.cn/vc/vc/{number}.html"
        try:
            html=page(profile_url)
            for kind,num,label,_ in links(html,profile_url):
                if kind=="vc" and label:
                    state.setdefault("pedaily:"+num,{"name":label})
            aliases=legal_names(key,name)
            item["next"]=(today+timedelta(days=7)).isoformat()
            if existing(name,aliases,entries,queue,directory):
                item["status"]="already-listed"
                continue
            if not aliases:
                item["status"]="legal-name-unresolved"
                continue
            item["status"]="no-eligible-row"
            for block in html.select("dl[data-id],li,tr"):
                text=" ".join(block.stripped_strings)
                dates=re.findall(r"\b\d{4}-\d{2}-\d{2}\b",text)
                anchors=list(links(block,profile_url))
                companies={url:label for kind,_,label,url in anchors if kind in {"company","stock"} and label}
                if len(text)>1100 or len(dates)!=1 or len(companies)!=1 or not any(kind=="vc" and num==number and label==name for kind,num,label,_ in anchors):
                    continue
                company_url,brand=next(iter(companies.items()))
                company=None
                full=block.select_one(".txt .block")
                if full:
                    company_ids={stable_id("company",cid) for (n,_,_),matches in index.items() if n==full.get_text(strip=True) for cid,_ in matches}
                    if len(company_ids)==1:
                        company=company_ids.pop()
                if not company:
                    company=company_identity(company_url,brand)
                if not company:
                    continue
                fact=dict(kind="portfolio",institution=name,companyId=company,asOf=dates[0],observedOn=today.isoformat(),source=profile_url)
                result=prepare(queue,key,fact,allow_new=True)
                print(json.dumps(result,ensure_ascii=False),flush=True)
                if result["queueWrites"]:
                    item.update(status="queued",batch=result["batch"])
                    queued+=1
                    break
        except (OSError, KeyError, ValueError) as error:
            item.update(status="deferred",reason=str(error)[:200],next=(today+timedelta(days=1)).isoformat())
        if queued:
            break
    state_path.parent.mkdir(exist_ok=True)
    data=json.dumps(state,ensure_ascii=False,sort_keys=True,indent=2).encode()
    if not state_path.exists() or state_path.read_bytes()!=data:
        state_path.write_bytes(data)
    print(json.dumps(dict(knownProfiles=len(state),eligible=len(due),queued=queued)))
