import json
from pathlib import Path
import unittest
from snapshot_readonly import only_select,verify_facts
from research_projection import load_projection
from record_identity import stable_id


class SnapshotReadOnly(unittest.TestCase):
    def test_mutation_blocked(self):
        only_select('SELECT * FROM financing_events WHERE event_id > ?')
        for sql in ('CREATE INDEX x ON t(a)', 'UPDATE a SET b=1', 'SELECT 1; DELETE FROM t',
                    'REPLACE INTO t VALUES(1)', 'INSERT INTO t VALUES(1)'):
            with self.assertRaises(ValueError):
                only_select(sql)

    def test_missing_facts_blocked(self):
        verify_facts([('k','live')],[('k','live')])
        for rows in ([],[('k','something else')]):
            with self.assertRaises(ValueError):
                verify_facts(rows,[('k','live')])

    def test_standalone_research_survives_legal_name_candidate(self):
        name='睿尔曼 / RealMan'
        legal='77ca6ec4c73057ab182eaa0a'
        companies={legal:dict(name='睿尔曼智能科技（北京）股份有限公司',events=[])}
        archive,review=load_projection(companies,{},lambda kind,n:n,stable_id)
        item=next(r for r in review['items'] if r['name']==name)
        old=stable_id('research-company',name)
        self.assertEqual(item['companyId'],old)
        self.assertEqual(item['candidates'],[legal])
        self.assertTrue(archive[old]['documents'])
        self.assertNotIn(legal,archive)
        self.assertNotIn(old,review['redirects'])
        for n,k in json.loads(Path('research-projection-review.json').read_bytes())['independent'].items():
            self.assertEqual(stable_id('research-company',n),k)
            self.assertIn(k,archive)

    def test_page_mode_cannot_sync(self):
        y=Path('.github/workflows/daily.yml').read_text()
        step=y.split('- name: Sync reviewed historical financing batches\n')[1].splitlines()[0]
        self.assertIn("inputs.resume_pages_run == ''", step)
        self.assertIn('python ledger_resume.py verify-synced',y)
        self.assertIn('python snapshot_readonly.py',y)
