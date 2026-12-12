"""Keep dated disclosures separate from confirmed financing records."""
from datetime import date, timedelta
from record_identity import stable_id
from hashlib import sha256
import json
import re
from institution_identity import participant
from update import ROUND, financing_amount


def capture(queue, profile, listing, name, company_url, brand, company, day, text, anchors, index):
    date.fromisoformat(day)
    stages = sorted(set(ROUND.findall(text)))
    parties = {}
    for kind, number, label, url in anchors:
        if kind == "vc" and label:
            party = participant(label)
            if party.status == "具名":
                parties[number] = dict(raw=label, name=party.name, source=url)
    reasons = []
    if not company:
        reasons.append("公司固定ID待核")
    if len(stages) != 1:
        reasons.append("轮次缺失或有多轮")
    if re.search("转让|并购|老股|转增|退出", text):
        reasons.append("交易性质待核")
    matches = set()
    nearby = set()
    if company:
        for (_, when, stage), entries in index.items():
            for cid, event in entries:
                if stable_id("company", cid) != company:
                    continue
                if when == day and stages == [stage]:
                    matches.add(event)
                elif when and (day.startswith(when) or
                               (len(when) == 10 and abs(date.fromisoformat(day) - date.fromisoformat(when)) <= timedelta(days=14))):
                    nearby.add(event)
    if len(matches) > 1 or nearby:
        reasons.append("邻近事件需要防重")
    action = "review" if reasons else ("match" if matches else "candidate")
    item = dict(action=action, eventIds=sorted(matches), nearby=sorted(nearby),profile=profile, institution=name, source=listing, companyUrl=company_url,
                companyId=company, brand=brand, day=day, rounds=stages, raw=text,
                investors=parties, amount=financing_amount("", text), reasons=reasons)
    key = sha256(json.dumps([profile, company_url, day, text],ensure_ascii=False).encode()).hexdigest()
    root = queue / "preparation" / "disclosures"
    root.mkdir(parents=True, exist_ok=True)
    target = root / (key + ".json")
    data = json.dumps(item, ensure_ascii=False, sort_keys=True, indent=2).encode()
    if not target.exists() or target.read_bytes() != data:
        target.write_bytes(data)
    return item
