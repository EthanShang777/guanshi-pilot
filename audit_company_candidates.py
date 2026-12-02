"""List active namesakes for evidence review after a publication or import."""
from collections import defaultdict
import argparse
import csv
import json
from pathlib import Path

from record_identity import normalized_name


def scan(records, output):
    topic = json.loads((records / 'answer-concept-embodied-intelligence.json').read_bytes())
    topic_ids = {row[0] for row in topic['players']}
    groups = defaultdict(list)
    for shard in sorted(records.glob('company-??.json')):
        for key, company in json.loads(shard.read_bytes()).items():
            if company.get('name') and not company.get('redirect'):
                groups[''.join(normalized_name(company['name']).split())].append((key, company))
    total_groups = topic_groups = total_ids = 0
    with output.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(['惯用名', '规范ID', '注册名称', '具身专题内同名', '事件与日期及轮次', '档案来源'])
        for key in sorted(groups):
            entries = sorted(groups[key])
            if len(entries) < 2:
                continue
            total_groups += 1
            total_ids += len(entries)
            in_topic = sum(company_id in topic_ids for company_id, _ in entries) > 1
            topic_groups += in_topic
            for company_id, record in entries:
                events = record.get('events', [])
                links = dict.fromkeys(source for event in events for source in event[5])
                writer.writerow([record['name'], company_id, record.get('registeredName', ''), int(in_topic),
                                 ' | '.join(' '.join(event[:3]) for event in events), ' | '.join(links)])
    return {'全站同名候选组': total_groups, '候选活动档案': total_ids, '专题同名候选组': topic_groups}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('records', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    print(json.dumps(scan(args.records, args.output), ensure_ascii=False))
