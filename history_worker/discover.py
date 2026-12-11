"""Find institution source profiles in co-investor disclosures."""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit


def profile(url):
    if not isinstance(url, str):
        return None
    u = urlsplit(url)
    if u.scheme != "https":
        return None
    if u.hostname in {"m.pedaily.cn", "www.pedaily.cn"}:
        match = re.fullmatch(r"/vc/(?:vc/(\d+)\.html|invest/v(\d+))/?", u.path)
        if match:
            return "pedaily:" + (match[1] or match[2])
    if u.hostname == "www.qcc.com":
        match = re.fullmatch(r"/investor/([a-f0-9]{32})\.html", u.path)
        if match:
            return "qcc:" + match[1]
    return None


def discover(root):
    links = defaultdict(set)
    captured = set()
    for path in sorted(root.rglob("*原表.json")):
        table = json.loads(path.read_bytes())
        if not isinstance(table, dict) or not isinstance(table.get("pages"), list):
            continue
        for page in table["pages"]:
            if not isinstance(page, dict):
                continue
            source = page.get("url") or page.get("rangeSource") or page.get("source") or table.get("source")
            own = profile(source)
            if not own:
                continue
            captured.add(own)
            for n, row in enumerate(page.get("rows", []), 1):
                actors = []
                if isinstance(row, dict):
                    actors = row.get("investors") or row.get("actors") or []
                elif isinstance(row, list) and "合投方" in page.get("headers", []):
                    column = page["headers"].index("合投方")
                    actors = row[column].get("links", []) if column < len(row) else []
                for actor in actors:
                    if not isinstance(actor, dict):
                        continue
                    url = actor.get("source") or actor.get("url")
                    identity = profile(url)
                    if identity and identity != own:
                        links[identity].add((actor.get("name") or actor.get("text") or "", url, str(path.relative_to(root)), page.get("page") or page.get("position") or 0, n))
    return {key: sorted(value) for key, value in sorted(links.items()) if key not in captured}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(discover(args.root), ensure_ascii=False, sort_keys=True))
