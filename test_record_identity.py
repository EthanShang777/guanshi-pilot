import json
import unittest

from institution_identity import participant
from record_identity import flatten, normalize_rows, stable_id


class RecordIdentityTests(unittest.TestCase):
    def test_roles_and_unidentified_participants(self):
        p = participant("红杉中国（老股东跟投）")
        self.assertEqual((p.name, p.roles), ("红杉中国", ("老股东跟投",)))
        self.assertEqual(participant("云启资本(投资方)").name, "云启资本")
        self.assertIsNone(participant("某具身智能领域头部产业战略投资方").name)
        self.assertEqual(participant("甲资本（财务顾问）").status, "非投资参与方")
        self.assertEqual(participant("甲基金（有限合伙）").name, "甲基金（有限合伙）")

    def test_typed_redirects_flatten_and_validate(self):
        a,b,c = [stable_id("company", s) for s in "abc"]
        self.assertEqual(flatten({a:b,b:c}, {c}), {a:c,b:c})
        for invalid in ({a:b,b:a}, {a:b}, {c:b}):
            with self.assertRaises(ValueError):
                flatten(invalid, {c})

    def test_reviewed_groups_preserve_raw_and_do_not_merge_other_scopes(self):
        def row(e, co, name, stage, amount="", urls=()):
            return dict(event_id=e, company_id=co, company_name=name, raw_company_key=name,
                        round=stage, date="2026-10", date_key="2026-10-01",
                        amount=amount, valuation="", date_kind="月",
                        sources_json=json.dumps(urls), investors_json="[]")
        source = "https://example.org/disclosure"
        rows = [row("a", "parent", "甲", "A轮", "亿元", [source]),
                row("b", "alias", "甲科技", "A轮", "亿级", [source]),
                row("child", "child", "甲", "A轮", urls=[source]),
                row("follow", "parent", "甲", "A轮追加", urls=[source]),
                row("sale", "parent", "甲", "股权转让", urls=[source]),
                row("combined", "parent", "甲", "A轮及B轮", urls=[source]),
                row("closing", "parent", "甲", "A轮", "亿元", [source])]
        rules = {"companies":[{"id":"parent", "name":"甲", "registeredName":"甲有限公司",
                               "aliases":["甲科技"], "sources":[source], "memberIds":["alias"]}],
                 "events":[{"id":"a","members":["b"],"sources":[source],"reason":"同一协议"}]}
        result = normalize_rows(rows, rules)
        self.assertEqual(result, normalize_rows(list(reversed(rows)), rules))
        active, company, deal = result
        self.assertEqual(set(active), {"a","child","follow","sale","combined","closing"})
        self.assertEqual(active["a"]["date"], "2026-10")
        self.assertEqual(active["a"]["observations"], rows[:2])
        self.assertEqual(active["child"]["company_id"], "child")
        self.assertEqual(deal[stable_id("event", "b")],stable_id("event", "a"))

    def test_first_name_only_financing_reuses_a_reviewed_company_and_keeps_explicit_ids(self):
        name = '火光摇曳教育科技（深圳）有限公司'
        key = 'co:full_legal_name:c4bda193c892d2a7b8dc860731c2c7b9'
        events = [
            dict(event_id='first', company_id='', company_name='火光摇曳教育科技(深圳)有限公司'),
            dict(event_id='other', company_id='co:explicit', company_name=name),
            dict(event_id='unmatched', company_id='', company_name='火光摇曳教育'),
        ]
        rules = {'companies': [], 'events': []}
        active, company_redirects, deal_redirects = normalize_rows(
            events, rules, sourced_company_keys={name: key})
        self.assertEqual(active['first']['company_id'], key)
        self.assertEqual(active['other']['company_id'], 'co:explicit')
        self.assertEqual(active['unmatched']['company_id'], '')
        self.assertEqual(company_redirects, {stable_id('company', 'first'): stable_id('company', key)})
        self.assertFalse(deal_redirects)
        self.assertEqual(events[0]['company_id'], '')
