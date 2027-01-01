"""Investor listings confirm identity. Only an approved full page supplies the path."""
from copy import deepcopy
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

import directory_paths as paths
import industry_v2
from profile_evidence import resolve, PROJECT_SECTORS, SECTORS
from profile_projection import validate


def digest(values):
    return sha256(json.dumps(values, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


class DirectoryReviews(unittest.TestCase):
    def setUp(self):
        self.key = key = '1' * 24
        self.name = name = '星帆学堂'
        self.legal = legal = '北京星帆学堂教育有限公司'
        self.root = root = 'education-talent'
        self.label = label = '教育与培训服务'
        source = 'https://m.pedaily.cn/vc/invest/v101'
        url = 'https://m.pedaily.cn/vc/company/201.html'
        heading = '职业考试培训服务商'
        group, leaf = '教育产品与服务', '职业考试培训'
        self.fact = dict(provider='direct', brand=name, label='职业教育', source=url,
                         url=url, row='a' * 64, headline=heading)
        self.listing = dict(provider='pedaily', brand=name, label='职业教育', source=source,
                            url=url, row='301')
        phrase = paths.binding(key, name, root, label, legal, url, self.fact['row'], heading, group, leaf, '19.02')
        record = [name, group, leaf, '19.02', phrase]
        pin = digest([key, name, legal, name, '职业教育', heading, url, self.fact['row'], label, record])
        anchor = digest([key, name, legal, root, label, url, self.fact['row'], source, '301', record, pin])
        for table, value in [(paths.OWNER_TITLES, [label, record, pin]),
                             (paths.PROJECT_TITLES, [label, record, pin]), (paths.PROJECT_ANCHORS, anchor)]:
            ctx = patch.dict(table, {key: value})
            ctx.start()
            self.addCleanup(ctx.stop)
        # The cached mapping includes OWNER_TITLES. Each fixture needs its
        # own view even when an earlier test already loaded the live table.
        paths.reviews.cache_clear()
        self.addCleanup(paths.reviews.cache_clear)
        self.inventory = {key: dict(name=name, registeredName=legal, rootId='unknown', originalDirection='')}
        self.prior = {key: dict(name=name, legal=legal, proof=deepcopy([self.fact, self.listing]))}

    def proposed(self):
        rows = {self.key: [self.fact, self.listing]}
        result, _ = resolve(self.inventory, {}, {}, set(), rows, {}, {}, self.prior)
        return result.get(self.key, {})

    def test_both_captures_and_prior_must_agree(self):
        result = self.proposed()
        self.assertEqual(result['root'], self.root)
        validate(self.key, result)
        for record, field, new in [(self.fact, 'headline', '职业考试报名平台'),
                                   (self.fact, 'row', 'c' * 64), (self.listing, 'row', '302'),
                                   (self.listing, 'brand', '同名企业'), (self.listing, 'label', '金融服务'),
                                   (self.prior[self.key]['proof'][1], 'row', '999')]:
            with self.subTest(field=field, new=new), patch.dict(record, {field:new}):
                self.assertNotIn('root', self.proposed())
        result['proof'][1]['row'] = '302'
        with self.assertRaises(ValueError):
            validate(self.key, result)

    def test_no_global_mapping_or_new_owner(self):
        self.assertTrue(PROJECT_SECTORS.keys().isdisjoint(SECTORS))
        result = self.proposed()
        with self.assertRaises(ValueError):
            validate('2' * 24, result)
        with self.assertRaises(ValueError):
            validate(self.key, dict(result, legal='上海星帆学堂有限公司'))
        for label in (self.label, '金融服务'):
            self.fact['label'] = self.listing['label'] = label
            self.assertNotIn('root', self.proposed())

    def test_real_approvals_use_known_paths(self):
        for key, (label, record, _) in paths.PROJECT_TITLES.items():
            self.assertIn(label, SECTORS.keys() | PROJECT_SECTORS.keys())
            self.assertIn(record[3], industry_v2.PATHS)
            self.assertEqual(paths.reviews()[key], record)
