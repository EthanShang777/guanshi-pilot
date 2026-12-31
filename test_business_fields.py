from hashlib import sha256
import json
from unittest import TestCase
from unittest.mock import patch
import company_enrichment as ce
from profile_business import objects
from profile_sources import identity


class CompleteFieldTests(TestCase):
    def setUp(self):
        name, legal, code = '星河示例', '北京星河示例设备股份有限公司', '300005'
        key = self.key = '7' * 24
        url = ce.ISSUER.format(code)
        self.row = dict(name=name, registeredName=legal, subsector=dict(url=url),
                        nameSources=['https://www.szse.cn/market/product/stock/list/index.html'])
        # A full statement containing both products and related services.
        line = '电梯、自动扶梯和自动人行道的研发、制造和销售,并提供相关安装和调试服务,以及电梯维修保养、配件销售、更新改造等后市场服务'
        self.fact = dict(url=url, hash='a'*64, terms=objects(line, True))
        self.entry = dict(reason='review', text=line, code=code, hash=self.fact['hash'],
                          stamp=sha256(json.dumps([key, legal, code, self.fact],sort_keys=True).encode()).hexdigest())
        self.pin = ce.issuer_field_pin(key, self.row, code, self.fact, self.entry)
        company = dict(name=name,companyId=key,id=key)
        self.task = dict(company=company, status='queued', result=dict(companyId=key), active=True)
        self.state = dict(companies={key:self.task}, sourceDirectory=dict(tickers={key:code}),
                          businessQueue=dict(issuerFieldReviews={key:self.entry}),
                          issuerChecks={key:dict(identity=identity(legal), code=code, fact=self.fact)},
                          subsectorChecks={}, profileChecks={}, primaryReviewPending=[])

    def project(self, prior=None):
        with patch.object(ce, 'approved_issuer_fields', return_value={self.key:self.pin}):
            return {k:v['title'] for k,t,v in ce.evidence(self.state, {self.key:self.row}, prior, isolated=set())
                    if t=='headline'}

    def test_same_revision_only(self):
        self.assertFalse(ce.clean(self.entry['text'],True))
        self.assertEqual(self.project(), {self.key:self.entry['text']})
        for record, field, new in [(self.entry, 'text', self.entry['text'][:-3]),
                                   (self.entry, 'stamp', 'c'*64), (self.fact, 'hash', 'b'*64),
                                   (self.fact, 'terms', []), (self.row, 'nameSources', []),
                                   (self.row, 'identityWarning', True), (self.row, 'registeredName', '上海示例有限公司'),
                                   (self.row, 'subsector', dict(url='https://example.org')),
                                   (self.task, 'status', 'source_conflict'), (self.task,'quarantinedClassifications',[1]),
                                   (self.state, 'deferredPublication', {self.key:1}),
                                   (self.state, 'primaryReviewPending',[self.key])]:
            with self.subTest(field=field), patch.dict(record, {field:new}):
                self.assertFalse(self.project())
        self.assertFalse(self.project({self.key:dict(title='已有原件')}))
        self.state['sourceDirectory']['tickers']['other'] = self.entry['code']
        self.assertFalse(self.project())

    def test_warning_name_even_if_reviewed(self):
        self.row['name'] = self.task['company']['name'] = '*ST星河'
        self.pin = ce.issuer_field_pin(self.key, self.row, self.entry['code'], self.fact, self.entry)
        self.assertFalse(self.project())
