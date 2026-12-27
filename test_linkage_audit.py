import json
import os
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from recent_company import linkage_differences
from history_worker.linkage_audit import qcc_replay


class LinkageAuditTest(unittest.TestCase):
    def test_diagnostic_preserves_every_link(self):
        parties=[['A','institution.html?id='+'a'*24]]
        row=['a','name',[],'2026-12-26','sector','Seed','250万美元',['A'],'','','','company']
        deal=dict(companyHref='company',parties=parties,investors=['A'],day=row[3],
                  stage=row[5],amount=row[6],sources=['source'])
        event=['url',row[3],row[5],row[6],parties,['source']]
        def errors(d=deal,events=None,overview=True):
            return linkage_differences(row,d,[event] if events is None else events,False,False,
                                       {'events':['a'] if overview else []})
        self.assertEqual(errors(),[])
        for key,tag in [('companyHref','companyHref'),('investors','investors'),('parties','partyNames'),
                        ('amount','indexAmount'),('stage','dayStage'),('day','dayStage')]:
            self.assertIn(tag,errors(deal|{key:[]}))
        for i,tag in [(1,'companyTerms'),(2,'companyTerms'),(3,'companyTerms'),
                      (4,'companyParties'),(5,'companySources')]:
            altered=list(event)
            altered[i]=None
            self.assertEqual(errors(events=[altered]),[tag])
        self.assertEqual(errors(events=[event,event]),['eventCount'])
        self.assertEqual(errors(events=[]),['eventCount'])
        self.assertEqual(errors(overview=False),['overview'])

    def test_replay_is_local_and_refuses_known_or_disputed_events(self):
        with patch.dict(os.environ,ACCOUNT='offline'),patch.object(sys,'path',['history_worker',*sys.path]):
            import qcc_packet as q
            name='Verified Holdings, Inc.'
            day='2020-01-01'
            c,e=q.identity(name,day,'B轮')
            x=dict(company=name,brand='Verified Holdings',cid=c,eid=e,day=day,stage='B轮',amount='',
                   actors=['启明创投'],source='https://www.qcc.com/investor/'+'b'*32+'.html',firm='',page=1,row=1)
            with TemporaryDirectory() as tmp:
                root=Path(tmp)
                dst=root/'preparation/qcc-candidates'/('b'*32+'.json')
                dst.parent.mkdir(parents=True)
                dst.write_text(json.dumps([x,x]))
                self.assertEqual(qcc_replay([],root),{e})
                self.assertFalse(qcc_replay([q.record(x)],root))
                dst.write_text(json.dumps([x,dict(x,amount='100万元')]))
                self.assertFalse(qcc_replay([],root))
                self.assertEqual(list(root.rglob('*.json')),[dst])

    def test_linkage_dispatch_cannot_stage_or_publish(self):
        flow=Path('.github/workflows/history-finance-preflight.yml').read_text()
        probe,other=flow.split('  links:\n')[1].split('\n  verify:\n')
        self.assertIn('inputs.linkage_only && !inputs.enqueue',probe)
        self.assertIn('!inputs.linkage_only',other.splitlines()[0])
        for forbidden in ('contents: write','git push','publish_master.py','sync_financing.py','enqueue.py'):
            self.assertNotIn(forbidden,probe)
