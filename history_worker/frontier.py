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


def profile_label(html, url, number):
    # Some pages attach multiple unrelated names to the same profile link.
    title=html.title.get_text(strip=True).split('_',1)[0].strip() if html.title else ''
    own={label for node in html.select('dl[data-id] .vc')
         for kind,num,label,_ in links(node,url) if kind=='vc' and num==number and label}
    return title if title and own=={title} else None


def next_observation(number, name, listing, disclosure):
    """Only follow the next explicit public link of a verified investor.
    A listing is never evidence of an official product or an investment by itself.
    """
    base=f'https://m.pedaily.cn/vc/invest/v{number}'
    m=re.fullmatch(re.escape(base)+r'(?:-p([1-9][0-9]{0,3}))?/?',listing)
    if not m or not number.isdigit():
        return
    if not any({label for kind,num,label,_ in links(node,listing)
                if kind=='vc' and num==number}=={name} for node in disclosure.select('dl[data-id] .vc')):
        return
    wanted=base+'-p'+str(int(m[1] or '1')+1)
    for anchor in disclosure.select('a[href]'):
        target=urljoin(listing,anchor['href'])
        if target in (wanted,wanted+'/'):
            return target


def advance(queue, sources, prepare, live, cohort=None, repeat=None, intake=None):
    state_path=queue/"preparation"/"investor-profiles.json"
    state=json.loads(state_path.read_bytes()) if state_path.exists() else {}
    for key,refs in discover(sources).items():
        if key.startswith("pedaily:"):
            state.setdefault(key,{"name":refs[0][0]})
    today=date.today()
    due=sorted((k for k,v in state.items() if v.get("next","")<=today.isoformat()),
               key=lambda k:(state[k].get("next",""),k))
    directory=live("records/institution-directory.json")["rows"]
    if repeat:
        due=[repeat["profile"]]
    elif cohort:
        visible={label for r in directory for label in [r[0],*r[4]]}
        rank=state_path.with_name('priority.json')
        priority=json.loads(rank.read_bytes()) if rank.exists() else {}
        urgent=set(priority.get('urgent',[]))
        counts=priority.get('mentions',{})
        due=sorted((k for k in due if k in cohort),key=lambda k:(k not in urgent,
            bool(state[k].get("status")),state[k]["name"] in visible,-counts.get(k,0),
            state[k].get("generation",0),state[k].get("next",""),k))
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
    selection=None
    queued=0
    for key in due[:4]:
        item=state[key]; name=item["name"]; number=key.split(":")[1]
        profile_url=f"https://m.pedaily.cn/vc/vc/{number}.html"
        try:
            html=page(profile_url)
            listing=item.get("pageUrl",profile_url)
            disclosure=html if listing==profile_url else page(listing)
            verified=profile_label(html,profile_url,number)
            if verified and verified!=name and not item.get("managed") and not item.get("coInvestment") and not repeat:
                item.setdefault("sourceLabel",name)
                name=item["name"]=verified
            # A secondary mention cannot rename a profile or expand the
            # frontier from a mismatched investor. Review the owner first.
            if verified!=name:
                if repeat:
                    raise RuntimeError("Profile identity changed")
                item.update(status="identity-review",next=(today+timedelta(days=7)).isoformat())
                continue
            # Record only names actually listed in investment rows, never sidebar links.
            for node in disclosure.select("dl[data-id] .vc"):
                for kind,num,label,_ in links(node,listing):
                    if kind=="vc" and label and num!=number:
                        state.setdefault("pedaily:"+num,{"name":label,"generation":item.get("generation",0)+1})
            observed=None
            if intake and not repeat:
                observed=(listing,disclosure)
                intake.capture(key,name,listing,disclosure)
                target=f'https://m.pedaily.cn/vc/invest/v{number}'
                if listing==profile_url and any(urljoin(listing,a['href']).rstrip('/')==target for a in disclosure.select('a[href]')):
                    observed=(target,page(target))
                    intake.capture(key,name,*observed)
            aliases=legal_names(key,name)
            item["next"]=(today+timedelta(days=7)).isoformat()
            if not repeat and not item.get("managed") and existing(name,aliases,entries,queue,directory):
                item["status"]="already-listed"
                # An existing institution does not imply its archive is complete.
                # Keep this branch observation-only, and spend at most one page
                # per profile per slice. Never construct a request for an unlinked page.
                if observed:
                    next_url=next_observation(number,name,*observed)
                    if next_url:
                        item.update(pageUrl=next_url,next=today.isoformat())
                    else:
                        item.pop('pageUrl',None)
                    item.pop('visited',None)
                continue
            if not aliases:
                item["status"]="legal-name-unresolved"
                continue
            item["status"]="no-eligible-row"
            for block in disclosure.select("dl[data-id]"):
                text=" ".join(block.stripped_strings)
                dates=re.findall(r"\b\d{4}-\d{2}-\d{2}\b",text)
                anchors=list(links(block,listing))
                companies={url:label for kind,_,label,url in anchors if kind in {"company","stock"} and label}
                if len(text)>1100 or len(dates)!=1 or len(companies)!=1 or {label for kind,num,label,_ in anchors if kind=="vc" and num==number}!={name}:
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
                fact=dict(kind="portfolio",institution=name,companyId=company,asOf=dates[0],observedOn=today.isoformat(),source=listing)
                if repeat and (fact["institution"],fact["companyId"],fact["asOf"],fact["source"]) != tuple(repeat["fact"][k] for k in ("institution","companyId","asOf","source")):
                    continue
                if repeat:
                    fact["observedOn"]=repeat["fact"]["observedOn"]
                result=prepare(queue,key,fact,allow_new=True)
                print(json.dumps(result,ensure_ascii=False),flush=True)
                if repeat:
                    if result["queueWrites"] or result.get("fixedId")!=repeat["fixedId"]:
                        raise RuntimeError("Selected fact did not replay without writes")
                    return result
                if result["queueWrites"]:
                    selection=dict(profile=key,fact=fact,aliases=sorted(aliases),**result)
                    item.update(status="queued",batch=result["batch"],managed=True,next=today.isoformat())
                    queued+=1
                    break
            if not queued:
                for anchor in disclosure.select("a[href]"):
                    target=urljoin(listing,anchor["href"])
                    if not re.fullmatch(rf"https://m\.pedaily\.cn/vc/invest/v{number}(?:-p[0-9]+)?/?",target):
                        continue
                    if target in item.get("visited",[]) or target==listing:
                        continue
                    item.setdefault("visited",[]).append(listing)
                    item.update(pageUrl=target,next=today.isoformat())
                    break
                else:
                    item.pop("pageUrl",None)
                    item.pop("visited",None)
        except (OSError, KeyError, ValueError) as error:
            if isinstance(error,HTTPError) and error.code in (403,429):
                raise

            item.update(status="deferred",reason=str(error)[:200],next=(today+timedelta(days=1)).isoformat())
        if queued:
            break
    if repeat:
        raise RuntimeError("Selected disclosure was not re-read")
    state_path.parent.mkdir(exist_ok=True)
    data=json.dumps(state,ensure_ascii=False,sort_keys=True,indent=2).encode()
    if not state_path.exists() or state_path.read_bytes()!=data:
        state_path.write_bytes(data)
    print(json.dumps(dict(knownProfiles=len(state),eligible=len(due),queued=queued)),flush=True)
    return selection
