import unittest
from history_projection_guard import backlinks,registry_fields
class ProjectionTests(unittest.TestCase):
    def test_participant_delta_is_local_to_one_previously_empty_row(self):
        from history_projection_guard import digest, participant_delta
        from record_identity import stable_id
        sig=['2024-01-01','B轮','2亿']
        proof=['https://example.org/b']
        spec=dict(reports=[dict(id='x',signature=sig)],sources=proof,
                  fields={},add=['甲'],verifiedInvestors=['甲'])
        base=['deal.html?id=x',*sig,[],proof,'行业']
        other=['deal.html?id=y',*sig,[],proof,'行业']
        after=base[:4]+[[['甲','institution.html?id='+stable_id('institution','甲')]]]+base[5:]
        frozen=digest(dict(events=[base,other]))
        candidate=dict(events=[after,other])
        self.assertTrue(participant_delta(candidate,spec,frozen))
        for rows in ([after], [after,after], [after,other+['x']], [after[:-1],other],
                     [after[:4]+[[['甲','wrong']]]+after[5:],other]):
            self.assertFalse(participant_delta(dict(events=rows),spec,frozen))
        self.assertFalse(participant_delta(candidate,spec,digest(candidate)))

    def test_backlinks(self):
        links={'deal.html?id=one','deal.html?id=two'}
        a=['deal.html?id=one','公司','2024-01-01','B轮','2亿']
        b=['deal.html?id=other','公司','2019-01-01','A轮','1亿']
        base=dict(name='某资本',events=[a,b])
        pin=backlinks(base,links)
        self.assertTrue(pin)
        self.assertEqual(pin,backlinks(dict(base,events=[a]),links))
        for changes in [dict(name='另一家'),dict(redirect=True),dict(events=[b]),dict(events=[a,a]),dict(events=[a[:-1]+['3亿']])]:
            self.assertNotEqual(pin,backlinks(base|changes,links))
    def test_registry(self):
        r=dict(country='中国',location='中国',amount='3亿')
        self.assertEqual(registry_fields(r,'deal','中国'),dict(country='',location='',amount='3亿'))
        self.assertFalse(registry_fields(r|dict(location='苏州'),'deal','中国'))
        self.assertFalse(registry_fields(r|dict(country='美国'),'deal','中国'))

    def test_classification_requires_exact_source_and_unchanged_base(self):
        from history_projection_guard import classification_delta, digest
        base = dict(name='甲', events=[['deal', 'A轮']], portfolioDisclosures=[])
        status = dict(companyId='a', name='甲', status='identity_conflict', products=[], evidence=[])
        row = dict(base, classification=status)
        check = lambda item, source: classification_delta(item,'a',digest(base),{'a':source})
        self.assertTrue(check(row,status))
        self.assertFalse(check(row,dict(status,attempts=2)))
        for fields in [dict(events=[]), dict(portfolioDisclosures=['new']),dict(name='乙'),dict(redirect='b')]:
            self.assertFalse(check(row|fields,status))
        for fields in [dict(companyId='b'),dict(verifiedAt='today'),dict(products=['x']),
                       dict(evidence=['x']),dict(status='verified'),dict(usingLastVerified=True)]:
            self.assertFalse(check(dict(row,classification=status|fields),status|fields))

    def test_company_provenance_delta_requires_exact_frozen_record_and_reviewed_source(self):
        import hashlib
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from history_projection_guard import digest, reviewable
        from record_identity import stable_id

        company_key = 'co:full_legal_name:' + 'a' * 32
        ident = stable_id('company', company_key)
        name = '甲科技有限公司'
        filed = 'https://example.com/filing.pdf'
        base_links = ['https://example.com/register']
        original = dict(name='甲科技', registeredName=name, nameSources=base_links,
                        events=[['deal', 'A轮']], portfolioDisclosures=[{'name': '甲基金'}])
        evidence = dict(kind='portfolio', companyId=ident, companyKey=company_key, companyName=name,
                        institution='甲基金', asOf='2025-03-27', observedOn='2025-03-28', source=filed)
        with TemporaryDirectory() as scratch:
            root = Path(scratch)
            shard = f'records/company-{ident[:2]}.json'
            (root / shard).parent.mkdir()
            seed = root / 'evidence.json'
            ref = f'{shard}:{ident}'
            frozen = {ref: digest(original)}
            owner = dict(web=frozen, files={}, replay={'institutionEvidenceWrites': 1})
            sources = {ident: dict(name='甲科技', registeredName=name, sources=base_links)}
            current = original | {'nameSources': [*base_links, filed]}

            def pin(row):
                seed.write_text(json.dumps([row]))
                owner['files'][str(seed)] = [None, hashlib.sha256(seed.read_bytes()).hexdigest()]

            def compare(row):
                (root / shard).write_text(json.dumps({ident: row}))
                return reviewable(frozen, [owner], root)

            with patch('institution_evidence.SEED', seed), patch('company_names.reviewed_names', return_value=sources):
                pin(evidence)
                self.assertEqual(compare(current), {ref: digest(current)})
                self.assertEqual(compare(current | {'events': []}), frozen)
                self.assertEqual(compare(current | {'portfolioDisclosures': []}), frozen)
                self.assertEqual(compare(current | {'nameSources': [filed]}), frozen)
                self.assertEqual(compare(current | {'nameSources': [*base_links, filed, 'https://example.com/unreviewed']}), frozen)
                pin(evidence | {'companyName': '另一家公司'})
                self.assertEqual(compare(current), frozen)
                seed.write_text('[]')
                with self.assertRaisesRegex(ValueError, 'Changed reviewed institution evidence seed'):
                    compare(current)
