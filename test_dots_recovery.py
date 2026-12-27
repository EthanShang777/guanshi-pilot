import json
from pathlib import Path
import unittest

from investor_evidence import recovered_dots,dots_receipts
from record_identity import stable_id
from sector_atlas import eligible


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        recovery=json.loads(Path('investor-dots-recovery.json').read_bytes())
        self.batch=recovery['receipt']
        self.rows=[]
        for c in self.batch['candidates']:
            name,stage,amount=recovery['claims'][c['event_id']]
            self.rows.append(dict(event_id=c['event_id'],company_name=name,round=stage,
                                  company_id=name,amount=amount,date=c['announced_on'],
                                  date_key=c['announced_on'],sources_json=json.dumps(c['sources'])))
        self.now='2026-12-27T02:00:00+00:00'

    def test_original_scan_restores_eligible_seed_and_materials_links(self):
        receipts,scanned=dots_receipts(recovered_dots(self.rows,'2026-12-25',now=self.now))
        self.assertEqual(scanned,'2026-12-27T08:55:11+08:00')
        self.assertEqual(len(receipts),4)
        tradomate=next(r for r in self.rows if r['company_name']=='Tradomate One Private Limited')
        self.assertTrue(eligible(tradomate['round']))
        self.assertTrue('2026-12-25'<tradomate['date']<=scanned[:10])
        self.assertEqual(stable_id('event',tradomate['event_id']),'6a6a91fc901c3e340090f181')
        self.assertIn('6a6a91fc901c3e340090f181',receipts)
        self.assertIn('c0854e0d1ad932e7051c767c',receipts)

    def test_no_future_duplicate_partial_or_replaced_evidence(self):
        def recover(rows):
            return recovered_dots(rows,None,now=self.now)
        for rows in ([],self.rows[:2],self.rows+self.rows[:1]):
            self.assertFalse(recover(rows))
        for k in self.rows[0]:
            with self.subTest(k=k):
                self.assertFalse(recover([dict(self.rows[0],**{k:''})]+self.rows[1:]))
        self.assertFalse(recovered_dots(self.rows,None,now='2026-12-27T00:20:00+00:00'))
        for day in ('2026-12-27','2026-12-28'):
            self.assertFalse(recovered_dots(self.rows,day,now=self.now))
