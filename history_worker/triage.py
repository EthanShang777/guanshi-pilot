"""Route first-pass source evidence, without consulting later dispositions."""
from collections import Counter
from datetime import date
import re


def key(row):
    return row.get("company") or row.get("rawCompany"), row["date"], row["round"]


def classify(row, occurrences):
    company, day, stage = key(row)
    ids = row.get("companyIds", row.get("candidateCompanyIds", []))
    if occurrences[key(row)] != 1:
        return "review", "同表同公司同日同轮多行"
    if len(set(ids)) > 1:
        return "review", "多个公司ID"
    if not company or not stage or stage in {"-", "未披露", "股权转让", "并购"}:
        return "review", "主体或轮次不明确"
    try:
        date.fromisoformat(day)
    except (ValueError, TypeError):
        return "review", "日期不完整"
    if row.get("reviewReasons"):
        return "review", "首轮存在字段差异"
    candidates = row.get("candidates", [])
    if len(candidates) == 1:
        match = candidates[0]
        if match["date"] == day and match["round"] == stage and ids == [match["companyId"]]:
            return "match", match["eventId"]
    if row.get("exactExistingId") and row["candidateEventIds"] == [row["exactExistingId"]] and len(ids)==1:
        return "match", row["exactExistingId"]
    if candidates or row.get("candidateEventIds"):
        return "review", "近邻事件或多笔候选"
    links = {a["url"] for a in row.get("companyLinks", []) if a["text"] == company and
             re.fullmatch(r"https://www\.qcc\.com/firm/[0-9a-f]{32}\.html", a.get("url") or "")}
    if len(links) != 1 or not row.get("sourceActors"):
        return "review", "缺唯一主体链接或具名出资方"
    return "candidate", "来源明确，待全库防重"


def route(rows):
    occurrences = Counter(map(key, rows))
    return [classify(row, occurrences) for row in rows]
