import json
import tempfile
import unittest
from pathlib import Path

from capital_work import publish
from fund_master import seed_facts, snapshot, token, validate_partner_identity, validate_registered_interest


class CapitalPublicationTest(unittest.TestCase):
    def test_registered_interest_preserves_role_source_and_registered_region(self):
        fund_id = 'f213a60a0f2dbbb9960332e5'
        partner_id = '8bff6c85236f737070d772f1'
        rows = json.loads(Path('institution-fund-lps.json').read_text())
        raw, = [row for row in rows if row['fundId'] == fund_id]
        funds, _ = snapshot(seed_facts([raw]))
        funds, = funds
        partner = next(row for row in funds['partners'] if row.get('existingInstitution') == partner_id)
        registered = partner['registeredInterest']
        self.assertEqual(registered['region'], '广东省深圳市')
        self.assertEqual(registered['percent'], '29.0206')
        self.assertIsNone(partner['disclosedContributionCny'])
        self.assertIsNone(partner['disclosedPercent'])
        with self.assertRaises(ValueError):
            validate_registered_interest(registered | {'regionSource': ''})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / 'records'
            publish(Path(tmp))
            roles = json.loads((folder / f'institution-roles-{partner_id[:2]}.json').read_text())
            reverse = next(row for row in roles[partner_id]['pending'] if row['fundId'] == fund_id)
            self.assertEqual(reverse['date'], registered['observedOn'])
            self.assertEqual(reverse['partner']['registeredInterest'], registered)
            self.assertEqual(roles[partner_id]['lpKeys'], [])

    def test_partner_identity_does_not_change_the_committed_interest(self):
        rows = json.loads(Path('institution-fund-lps.json').read_text())
        fund_id = '096240f9ad05091c9bf48fac'
        lp_id = '533348867c4e0f72e8f6240f'
        vintages = [row for row in rows if row['fundId'] == fund_id]
        older, newer = sorted(vintages, key=lambda row: row['source']['date'])
        _, partner = [next(p for p in row['partners'] if p['existingInstitution'] == lp_id) for row in (older, newer)]
        profile = partner['partnerIdentity']
        self.assertEqual(profile['region'], '浙江省杭州市')
        self.assertIn('国家级引导基金', profile['stateCapital'])
        self.assertEqual(partner['disclosedContributionCny'], 66460000)
        self.assertNotIn('registeredInterest', partner)
        with self.assertRaises(ValueError):
            validate_partner_identity(profile | {'stateCapitalSource': ''})
        funds, _ = snapshot(seed_facts(vintages))
        published = next(p for p in funds[0]['partners'] if p['existingInstitution'] == lp_id)
        self.assertEqual(published['partnerIdentity'], profile)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            publish(out)
            result = json.loads((out / 'records' / f'capital-lp-{lp_id[:2]}.json').read_text())[lp_id]
            same_fund = [v for v in result['versions'] if v['fundId'] == fund_id]
            self.assertEqual(len(same_fund), 2)
            self.assertNotIn('partnerIdentity', same_fund[0]['partner'])
            self.assertEqual(same_fund[1]['partner']['partnerIdentity'], profile)

    def test_reviewed_terms_link_the_disclosed_lp_and_preserve_the_amount_basis(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            index = publish(out)
            self.assertEqual(len(index),len({(row['kind'],row['id']) for row in index}))
            folder = out/'records'
            def read(kind, name):
                key = token('institution'+name)
                shard = json.loads((folder/f'capital-{kind}-{key[:2]}.json').read_text())
                return key, shard[key]
            fid, fund = read('fund','潜江产业并购股权投资合伙企业（有限合伙）')
            lid, lp = read('lp','潜江市高新技术产业投资开发有限公司')
            term, = fund['terms']
            self.assertEqual((term['fundId'],term['lpId'],term['multiple']),(fid,lid,0.8))
            self.assertEqual(lp['terms'],[term])
            self.assertIsNone(term['progress'])
            contribution = next(v for v in lp['versions'] if v['fundId']==fid)
            self.assertEqual(contribution['partner']['disclosedContributionCny'],790000000)
            self.assertNotIn('paidCny',contribution['partner'])
            self.assertNotIn('raisingDate',next(r for r in index if r['kind']=='fund' and r['id']==fid))
            lp_row=next(r for r in index if r['kind']=='lp' and r['id']==lid)
            self.assertEqual(lp_row['href'],f'institution.html?id={lid}&view=capital&role=lp')
            old='8fce89f32bb7f5ccd377c412'
            institution='63dda3b27458216172a34e72'
            def roles(key):
                return json.loads((folder/f'institution-roles-{key[:2]}.json').read_text())[key]
            self.assertEqual(roles(old)['redirect'],institution)
            self.assertIn(old,roles(institution)['lpKeys'])
            self.assertTrue(roles('0608860da9946084fa63506a')['managed'])
            self.assertTrue(roles('0608860da9946084fa63506a')['lpKeys'])
            before = (folder/'capital-index.json').read_bytes()
            publish(out)
            self.assertEqual(before,(folder/'capital-index.json').read_bytes())
