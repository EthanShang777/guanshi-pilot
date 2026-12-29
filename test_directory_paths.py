import unittest
from unittest.mock import patch

import directory_paths as dp
import industry_v2 as iv
import profile_subsectors as sub
from primary_review import audit


class DirectoryTests(unittest.TestCase):
    def setUp(self):
        self.key = 'a' * 24
        self.name = '样例信息'
        self.legal = '深圳市样例信息科技有限公司'
        self.url = 'https://m.pedaily.cn/vc/company/773521.html'
        self.digest = 'b' * 64
        self.title = '海洋水声大数据产品服务商'
        self.root = 'software-enterprise'
        self.raw = '大数据'
        self.group = '数据与云服务'
        self.leaf = '海洋水声大数据产品'
        self.code = '06.06'
        self.detail = dict(root=self.root,raw=self.raw,group=self.group,direction=self.leaf,
                           legal=self.legal,url=self.url,hash=self.digest,headline=self.title)
        self.pin = dp.binding(self.key,self.name,self.root,self.raw,self.legal,self.url,
                              self.digest,self.title,self.group,self.leaf,self.code)
        self.record = [self.name,self.group,self.leaf,self.code,self.pin]
        self.mapping = {self.key:self.record}
        self.row = dict(name=self.name,rootId=self.root,originalDirection=self.raw,registeredName=self.legal)
        self.fact = dict(provider='direct',brand=self.name,url=self.url,source=self.url,
                         row=self.digest,headline=self.title)
        self.tax = dict(rows={self.root:{self.raw:['','数据与云服务','']}})
        patcher = patch.object(dp,'reviews',return_value=self.mapping)
        patcher.start()
        self.addCleanup(patcher.stop)

    def decide(self, *, row=None, fact=None, conflicts=(), frozen=(), status=''):
        return sub.decide({self.key:row or self.row},self.tax,{},
                          {self.key:dict(status=status)},{self.key:(self.legal,self.url)},
                          {self.key:fact or self.fact},frozen,{},conflicts=conflicts)[0].get(self.key)

    def projected(self, name=None, exclude=(), detail=None):
        tax=dict(self.tax,companyLevels={self.key:0},
                 levelPaths=[(self.root,self.raw,self.group,self.leaf)])
        return iv.classify_population({self.key:(self.root,self.raw,name or self.name)},tax,
                details={self.key:detail or self.detail},exclude=exclude)[self.key]

    def test_audit_agrees_with_projected_path(self):
        self.assertEqual(self.decide(),self.detail)
        audit_rows,_=audit({self.key:self.row},{'subsectorDecisions':{self.key:self.detail}},{},{})
        path = self.projected()
        self.assertEqual(path[:3],(self.root,'数据与技术服务',self.leaf))
        self.assertEqual(audit_rows[self.key][:4],[*path[:3],'source_supported'])

    def test_no_fallback_to_a_different_entity(self):
        for opts in [dict(row=dict(self.row,name='另一企业')),dict(row=dict(self.row,namesakes=['x'])),
                     dict(row=dict(self.row,registeredName='另一个主体有限公司')),
                     dict(fact=dict(self.fact,source=self.url+'1')),dict(fact=dict(self.fact,brand='其他')),
                     dict(fact=dict(self.fact,row='f'*64)),dict(fact=dict(self.fact,headline=self.title+'商')),
                     dict(conflicts={self.key}),dict(frozen={self.key}),dict(status='identity_conflict')]:
            with self.subTest(opts=opts):
                self.assertFalse((self.decide(**opts) or {}).get('url'))

    def test_pin_detects_mapping_change(self):
        for idx,other in enumerate(['新主体','其他分组','海洋水声','06.01','a'*64]):
            self.mapping[self.key] = self.record.copy()
            self.mapping[self.key][idx] = other
            with self.assertRaises(ValueError):
                sub.validate(self.detail,self.key)

    def test_no_independent_override(self):
        for opts in [dict(name='其他'),dict(exclude={self.key}),dict(detail=dict(self.detail,hash='f'*64))]:
            self.assertNotEqual(self.projected(**opts)[2],self.leaf)
        for prior in [('health','待细分','','原行业保留'), ('software-enterprise','企业应用','旧方向','档案产品线')]:
            self.assertEqual(dp.refine(prior,self.key,self.name,self.root,self.raw,
                              [(self.group,self.leaf)],self.detail,iv.PATHS),prior)

class ArchiveRevisionTests(unittest.TestCase):
    def test_label_cannot_move_to_changed_source_or_legal_name(self):
        key='d'*24
        url='https://m.pedaily.cn/vc/company/218.html'
        legal='杭州云谷微控科技有限公司'
        fact=dict(brand='云谷微控',label='B2B',headline='半导体B2B平台服务商',
                  provider='direct',row='a'*64,source=url,url=url)
        fields=[key,legal,legal,fact['brand'],fact['label'],fact['headline'],url,fact['row'],'电子商务',[legal]]
        pin=dp.sha256(dp.json.dumps(fields,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
        with patch.object(dp,'OWNER_TITLES',{key:['电子商务',[legal],pin]}):
            self.assertEqual(dp.header_label(key,legal,legal,fact),'电子商务')
            for field in fact:
                self.assertIsNone(dp.header_label(key,legal,legal,fact|{field:'其他'}))
            self.assertIsNone(dp.header_label(key,legal,'北京云谷微控科技有限公司',fact))

    def test_statement_needs_exact_original_decision(self):
        for key,(name,detail,code,pin) in dp.STATEMENTS.items():
            sub.validate(detail,key)
            self.assertIsNone(dp.statement_path(key,dict(name=name),dict(name=name,legal=detail['legal']),{}))
            self.assertIsNone(dp.statement_path(key,dict(name=name),{},dict(status='identity_conflict')))
