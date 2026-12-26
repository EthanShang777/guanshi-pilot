import json
from pathlib import Path
from unittest import TestCase

from issuer_review import conflicts, project, reviews, sector_basis
from record_identity import stable_id


class IssuerChecks(TestCase):
    def test_legal_and_credit(self):
        a = {'name':'甲', 'registration':{'creditCode':'91511521MACB0XRM0U'}}
        b = {'name':'乙', 'registration':{'creditCode':'91511521MACB0XRM0U'}}
        self.assertEqual(conflicts({'1':a,'2':b}, {})[0], {('issuer_credit_split','1','2')})
        co = {'1':{'name':'例子（北京）科技有限公司'},'2':{'name':'例子'}}
        self.assertEqual(conflicts(co, {'2':['例子(北京)科技有限公司']})[0],
                         {('issuer_legal_split','1','2')})

    def test_shared_name_is_not_an_identifier(self):
        co = {'1':{'name':'同名','aliases':['上海同名科技有限公司']},
              '2':{'name':'同名','registeredName':'上海同名科技有限公司'}}
        self.assertEqual(conflicts(co,{}), (set(),set()))
        co['1']['registeredName']=co['2']['registeredName']='Example Limited'
        errors,pending=conflicts(co,{})
        self.assertFalse(errors)
        self.assertEqual(len(pending),1)

    def test_review_scope(self):
        old, target = set(), set()
        labels = json.loads(Path('company-display-names.json').read_bytes())
        for g in reviews():
            self.assertFalse(old.intersection(g['archives']))
            old.update(g['archives'])
            target.add(g['canonical'])
            self.assertTrue(all(s.startswith('https://') for s in g['sources']))
            self.assertEqual(len(set(g['financings'])),len(g['financings']))
            if not g.get('portfolioName'):
                self.assertEqual(labels[g['canonical']]['registeredName'],g['registeredName'])
            if pair:=g.get('duplicate'):
                self.assertIn(pair['primary'],g['financings'])
                self.assertNotIn(pair['other'],g['financings'])
                self.assertGreaterEqual(len(pair['investors']), 2)
        self.assertFalse(old & target)

    def test_separate_rounds_and_fail_closed(self):
        old, k = [stable_id('company',x) for x in ('a','b')]
        event = stable_id('event','one')
        label = dict(name='公司',registeredName='例子科技有限公司', aliases=[])
        g = dict(label,canonical=k,archives={old:[event]},sources=['https://example.org'])
        def data():
            return {e:dict(company_id=c,company_name='公司',round=r,event_id=e)
                    for c,e,r in [('a','one','A轮'),('b','two','B轮')]}
        original = data()
        active = dict(original)
        self.assertEqual(project(active,{k:label},[g]),({old:k},{}))
        self.assertEqual(original,data())
        self.assertEqual([v['round'] for v in active.values()],['A轮','B轮'])
        self.assertEqual(active['one']['company_id'],'b')
        extra = data()
        extra['unknown']=dict(extra['one'],event_id='unknown')
        with self.assertRaisesRegex(ValueError,'Unexpected issuer'):
            project(extra,{k:label},[g])
        stale = data()
        stale['one']['company_name']='另一家公司'
        with self.assertRaisesRegex(ValueError,'Unreviewed issuer'):
            project(stale,{k:label},[g])

    def test_basis_does_not_supersede_new_information(self):
        a = dict(key='a', sectorId='ai',sub='')
        b = dict(key='b', sectorId='ai',sub='分类')
        pin = [['a','ai',''],['b','ai','分类']]
        self.assertEqual(sector_basis(a,[a,b],pin),b)
        self.assertEqual(sector_basis(a,[a,dict(b,sub='不同')],pin),a)
        self.assertEqual(sector_basis(b,[a,b],pin),b)

    def test_pinned_pair_and_signature_drift(self):
        old, k = [stable_id('company',x) for x in ('a','b')]
        other, primary = [stable_id('event',x) for x in ('one','two')]
        label = dict(name='企业',registeredName='例子科技有限公司', aliases=[])
        pair = dict(primary=primary,other=other,signature=['2026-01-02','天使轮','数千万元'],
                    otherSignature=['2026-01-01','天使轮','未披露'])
        g = dict(label,canonical=k,archives={old:[other]},sources=['https://example.org'],
                 duplicate=pair,reason='同轮披露')
        def data():
            return {e:dict(company_id=c,company_name='企业',round='天使轮',event_id=e,
                           date=day,amount=amount,sources_json='[]')
                    for c,e,day,amount in [('a','one','2026-01-01','未披露'),('b','two','2026-01-02','数千万元')]}
        active = data()
        self.assertEqual(project(active,{k:label},[g]),({old:k},{other:primary}))
        self.assertEqual(list(active),['two'])
        self.assertEqual(len(active['two']['observations']),2)
        changed = data()
        changed['one']['round']='B轮'
        with self.assertRaisesRegex(ValueError,'Recheck disclosure pairs'):
            project(changed,{k:label},[g])

    def test_new_disclosures_link_only_reviewed_issuers(self):
        labels = json.loads(Path('company-display-names.json').read_bytes())
        for key, flash, name, count in (
            ('5d824b2e6b3eb042732aaea4', '90395', '澜昆微', 4),
            ('388c87e166ad19fde9514974', '90402', '融为科技', 2),
            ('92322100bac1bf63c133b35f', '90389', '迈科科技', 2),
            ('46c178c68bd0f415748e41cf', '90386', '赛炜科技', 9),
        ):
            group, = [g for g in reviews() if g['canonical']==key]
            raw = 'cv:flash:'+flash
            self.assertEqual(group['archives'], {stable_id('company',raw):[stable_id('event',raw)]})
            self.assertEqual(len(group['financings']),count)
            self.assertNotIn('duplicate',group)
            self.assertIn(name,[labels[key]['name'], *labels[key]['aliases']])
            self.assertIn(stable_id('event',raw),group['financings'])

    def test_similar_names_are_hints_and_only_counted_events_participate(self):
        from issuer_review import namesake_review
        companies = {'a':dict(name='甲科技'), 'b':dict(name='甲科技(Alpha)'),
                     'c':dict(redirect='a',name='甲科技')}
        def event(key, owner, day, stage, actor):
            return [key,'甲科技',[],day,'',stage,'5000万美元',[actor],0,0,0,'company.html?id='+owner]
        rows = {'x':event('x','a','','B+轮','Granite Asia'),
                'y':event('y','b','2026-05-18','B+轮','GraniteAsia'),
                'z':event('z','a','2026-05-18','天使轮','乙')}
        pair, = namesake_review(companies,rows)
        self.assertEqual(pair['owners'], ['a','b'])
        self.assertEqual(pair['signals'], [['x','y',False,True,True,1],['z','y',True,False,True,0]])
        del rows['y']
        self.assertEqual(namesake_review(companies,rows)[0]['signals'], [])

    def test_disclosed_legal_name_checked_even_when_short_name_differs(self):
        from collections import defaultdict
        from issuer_review import disclosed_claims
        companies = {'a':dict(name='甲'), 'b':dict(name='甲科技（广东）有限公司')}
        profile = dict(disclosedLegal='甲科技(广东)有限公司')
        claims = defaultdict(set)
        disclosed_claims(companies, {'a':dict(profile,pending=True)}, claims)
        self.assertFalse(claims)
        disclosed_claims(companies, {'a':profile}, claims)
        self.assertEqual(conflicts(companies,claims)[0],{('issuer_legal_split','a','b')})

    def test_early_rounds_are_independent_of_issuer_redirect(self):
        from record_identity import reviewed_rules
        from financing_review import project_reviews
        from sync_financing import daily_row
        entries = json.loads(Path('ledger.json').read_bytes())['events']
        row = daily_row(next(e for e in entries if e['id']=='90394'))
        key = row['event_id']
        raw = {key:row}
        rules = reviewed_rules()['scopeReviews']
        self.assertFalse(project_reviews(raw,rules))
        self.assertEqual(raw[key]['identityDecision']['fields'], {'round':'天使轮'})
        self.assertEqual(raw[key]['identityDecision']['additionalParticipants'][0]['name'],'蚂蚁集团')
        self.assertEqual(row['round'], '种子轮')
        group, = [g for g in reviews() if g['name']=='燃元科技']
        self.assertEqual(len(group['financings']),2)
        self.assertNotIn('duplicate',group)
        seed, = [v for v in rules if v['reports'][0]['id']==group['financings'][1]]
        self.assertEqual(seed['fields'], {'round':'种子轮'})
        self.assertEqual(seed['add'],['瑞博宇颢'])
        with self.assertRaisesRegex(ValueError,'input changed'):
            project_reviews({key:dict(row,round='A轮')},rules)
