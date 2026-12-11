"""Confirm a candidate against a freshly fetched investment row."""
import re
import json
from functools import lru_cache
from urllib.parse import urlparse
from urllib.request import urlopen
from bs4 import BeautifulSoup

from discover import discover


@lru_cache(maxsize=64)
def page(url):
    if urlparse(url).hostname not in {"vc.pedaily.cn", "m.pedaily.cn"}:
        raise ValueError("Unsupported source domain")
    with urlopen(url, timeout=15) as response:
        data=response.read(3000001)
    if len(data)>3000000:
        raise ValueError("Source exceeds parser size limit")
    return BeautifulSoup(data, "html.parser")


def acquire(root, profile, fact):
    import json
    for actor, _, filename, pos, index in discover(root)[profile]:
        table=json.loads((root/filename).read_bytes())
        section=next(p for p in table["pages"] if p["position"]==pos)
        row=section["rows"][index-1]
        if row["date"]!=fact["asOf"] or actor!=fact["institution"]:
            continue
        company_id=row["companyUrl"].split("/")[-1]
        urls=[actor_url for actor_name,actor_url in [(a.get("name"),a.get("source")) for a in row.get("investors",[])] if actor_name==actor and actor_url]+[fact["source"].replace("m.pedaily.cn/vc/invest", "vc.pedaily.cn/invest"),
              "https://vc.pedaily.cn/invest/v"+profile.split(":")[1],
              "https://vc.pedaily.cn/company/"+company_id]

        for url in urls:
            try:
                soup=page(url)
            except (OSError, ValueError) as e:
                print("Source deferred",url,str(e),flush=True)
                continue
            for item in soup.select("tr, li, dl[data-id]"):
                text=" ".join(item.stripped_strings)
                if len(text)>1100 or not all(x in text for x in (actor,row["date"],row["round"])):
                    continue
                anchor=bool(company_id) and any(company_id in a.get("href","") for a in item.select("a[href]"))
                exact_row=item.get("data-id")==row.get("sourceRow") and row["company"] in set(item.stripped_strings)
                if not (exact_row or anchor or (company_id and url.endswith("/"+company_id) and row["brand"] in soup.get_text())):
                    continue
                print("Fetched disclosure",url, row["brand"],actor,row["date"],flush=True)
                return fact|{"source":url}
    return None

def legal_names(profile, brand):
    known = {
        "东品游戏": {"东品西尚网络科技（北京）有限公司", "西安西品网络科技有限公司"},
        "格灵深瞳": {"北京格灵深瞳信息技术有限公司", "北京格灵深瞳信息技术股份有限公司"},
    }
    names=set(known.get(brand, ()))
    number=profile.split(":")[1]
    for url in (f"https://m.pedaily.cn/vc/vc/{number}.html", f"https://vc.pedaily.cn/vc/{number}.html"):
        try:
            soup=page(url)
        except (OSError,ValueError):
            continue
        title=soup.title.get_text(strip=True) if soup.title else ""
        if brand not in title:
            continue
        for script in soup.select('script[type="application/ld+json"]'):
            try:
                graph=json.loads(script.get_text()).get("@graph",[])
            except (ValueError,AttributeError):
                continue
            for org in graph:
                if org.get("@type")=="Organization" and org.get("name")==brand and org.get("url","").rstrip("/")==url.rstrip("/") and org.get("legalName"):
                    names.add(org["legalName"])
        tokens=re.findall(r"[一-龥（）()]{4,50}(?:有限公司|有限合伙）)",title)
        names.update(tokens)
        # Accept the institution's own description, before the investment examples.
        for tag in soup.select("p"):
            match=re.match(r"^([一-龥（）()]{3,48}?(?:有限公司|有限合伙）))是一家",tag.get_text(strip=True))
            if match and brand in match[1]:
                names.add(match[1])
        break
    return names
