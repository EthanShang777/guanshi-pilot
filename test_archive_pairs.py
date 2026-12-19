import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from disclosure_linkage import candidates, check_archive_links
from record_identity import reconcile_archives, reconcile_disclosures, stable_id


class ArchivePairs(unittest.TestCase):
    def setUp(self):
        self.a, self.b = [stable_id('company',k) for k in ('a','b')]
        self.x, self.y = [stable_id('event',k) for k in ('x','y')]
        self.url = 'https://example.org/round'
        self.sig = ['2023-01-01','B轮','近亿元']
        self.rows = {e:dict(event_id=e,company_id=c,company_name='甲乙',
                            date=self.sig[0],round=self.sig[1],amount=self.sig[2],
                            investors_json='[{"name":"甲基金"}]', sources_json='[]')
                     for e,c in zip('xy','ab')}
        self.pair = dict(primary=self.x,other=self.y,signature=self.sig,otherSignature=self.sig,
                         owners=[self.a,self.b],reason='同轮',reviewSources=[self.url],
                         participantCounts=[1,1],investorCount=1)
        self.group = dict(canonical=self.a,archives={self.a:self.x,self.b:self.y},
                          name='甲乙',reviewedPairs=True,sources=[self.url],matchingRecords=[self.pair])
        self.row = [self.x,'甲乙',[],self.sig[0],'',*self.sig[1:],['甲基金'],'','','','company.html?id='+self.a]

    def test_same_day_single_investor_requires_stage_and_is_only_a_candidate(self):
        other = list(self.row)
        other[0],other[7],other[11] = self.y,['甲 基金'],'company.html?id='+self.b
        self.assertEqual(candidates([other,self.row])[0]['shared'],1)
        for i,value in [(3,'2023-01-02'),(5,''),(5,'A轮'),(7,['未披露']),(11,self.row[11])]:
            changed = list(other)
            changed[i] = value
            self.assertFalse(candidates([self.row,changed]))
        self.assertEqual(reconcile_archives(self.rows,[]),(self.rows,{}))

    def test_premerge_owner_and_sources_checked_independently_of_anchor(self):
        for change in [dict(owners=[self.b,self.a]),dict(reviewSources=['https://example.org/other']),
                       dict(participants={'甲基金':dict(name='甲基金',source='unreviewed',role='财务顾问')})]:
            group = dict(self.group,matchingRecords=[dict(self.pair,**change)])
            with self.assertRaises(ValueError):
                reconcile_archives(self.rows,[group])

    def test_drift_blocks_even_when_review_artifact_enabled(self):
        active,links = reconcile_archives(self.rows,[self.group])
        for change in [dict(amount='亿元'),dict(round='A轮'),dict(investors_json='[]')]:
            rows = dict(active,y=dict(active['y'],**change))
            with self.assertRaises(ValueError):
                reconcile_disclosures(rows,[self.group],review=[])
            self.assertEqual(len(rows),2)
        self.assertEqual(links,{self.b:self.a})
        self.assertEqual(reconcile_disclosures(active,[self.group]),{self.y:self.x})
        self.assertEqual(active['x']['identityDecision']['archiveOwners'],{self.x:self.a,self.y:self.b})
        self.assertEqual(self.rows['y']['company_id'],'b')

    def test_final_gate_rejects_lost_backlink_or_duplicate_search_row(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            def save(stem,value):
                (root/(stem+'.json')).write_text(json.dumps(value))
            def save_record(kind,key,obj):
                save(kind+'-'+key[:2],{key:obj})
            a,b,x,y = self.a,self.b,self.x,self.y
            save('identity',dict(company={b:a},deal={y:x}))
            save('manifest',dict(years=['2023']))
            save('search-2023',[self.row])
            href = 'deal.html?id='+x
            parties = [['甲基金','institution.html?id=ab']]
            save_record('company',a,dict(name='甲乙',events=[[href,*self.sig,parties,[self.url]]]))
            save_record('company',b,dict(redirect=a))
            save_record('deal',y,dict(redirect=x))
            original = dict(zip(('date','round','amount'),self.sig))
            save_record('deal',x,dict(href=href,company='甲乙',companyHref=self.row[11],
                        day=self.sig[0],stage=self.sig[1],amount=self.sig[2],parties=parties,
                        investors=self.row[7],sources=[self.url],observations=[
                            dict(id=x,companyId=a,raw=original),dict(id=y,companyId=b,raw=original)]))
            save_record('institution','ab',dict(events=[[href,'甲乙',*self.sig,'','',self.row[11]]]))
            self.assertEqual(check_archive_links(root,[self.group]),1)
            save_record('institution','ab',dict(events=[]))
            with self.assertRaisesRegex(ValueError,'backlink'):
                check_archive_links(root,[self.group])
            save('search-2023',[self.row,self.row])
            with self.assertRaisesRegex(ValueError,'Duplicate'):
                check_archive_links(root,[self.group])
