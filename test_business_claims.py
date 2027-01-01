from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

import business_claims as claims
import classification_continue as continuation


class BusinessReviews(TestCase):
    def test_document_actor_and_passage(self):
        key = 'a'*24
        url = 'https://example.org/reference'
        parts = [dict(page=4, context='甲公司投资乙机器人。乙机器人研发工业搬运设备。')]
        doc = dict(companies=[key], reviews={key:parts}, digest='b'*64)
        probe = dict(requested=[key], documents={url:doc})
        item = dict(url=url, subject='乙机器人', witness='研发工业搬运设备', rows=[0],
                    page=4, context=claims.digest(parts), digest=doc['digest'])
        claims.audit(probe, key, item)
        for change in (dict(subject='丙机器人'), dict(witness='研发汽车'), dict(page=6),
                       dict(digest='c'*64), dict(context='d'*64)):
            with self.assertRaises(ValueError):
                claims.audit(probe,key,item | change)

    def test_release_binds_review_event_and_subject(self):
        for key,item in claims.reviews().items():
            self.assertEqual(claims.pin(key,item), item['pin'])
        key,item = next((k,v) for k,v in claims.reviews().items()
                        if v['binding'][0]=='event' and v['kind']=='financing')
        name, legal, root, raw = item['identity']
        result = dict(status='fetch_error', companyId=key, name=name, rootId=root,
                      reason='unavailable', inputFingerprint='f'*64, checkedAt='today')
        event = [*item['binding'][1:], '', [], [item['url']]]
        row = dict(name=name, registeredName=legal, primaryId=root, sub=raw,
                   classification=deepcopy(result), events=[event])
        task = dict(company=dict(result,id=key), active=True, status='fetch_error', result=result)
        def accepted(r=row,t=task,i=item):
            return claims.statement(key,r,t,{},i)
        self.assertEqual(accepted()['title'], item['title'])
        for change in (dict(registeredName='别家公司'), dict(legalCandidates=['乙']),
                       dict(events=[]), dict(events=[['different',*event[1:]]]),
                       dict(classification=dict(result, products=['设备']))):
            self.assertIsNone(accepted(r=row | change))
        self.assertIsNone(accepted(i=dict(item,title='生产其他企业的产品')))
        self.assertIsNone(accepted(t=dict(task,active=False)))

    def test_return_collection_to_same_released_owner_once(self):
        owner = '12345678'
        marker = 'Checkpoint reviewed history and source cursor for classifier '+owner
        lock = f'{continuation.FREE} {owner}/1/classify [skip ci]'
        recent = dict(status='completed',conclusion='success')
        posted = []
        def calls(url, data=None):
            if data:
                posted.append((url,data))
            elif '/commits/' in url:
                return dict(commit=dict(message=lock if url.endswith('lock') else marker))
            return dict(workflow_runs=[recent])
        with patch.object(continuation,'api',calls):
            self.assertFalse(continuation.resume_sources('org/repo','88888888'))
            with patch.dict(recent,status='in_progress'):
                self.assertFalse(continuation.resume_sources('org/repo',owner))
            with patch.dict(recent,conclusion='failure'):
                self.assertFalse(continuation.resume_sources('org/repo',owner))
            self.assertTrue(continuation.resume_sources('org/repo',owner))
        self.assertEqual(posted,[('repos/org/repo/actions/workflows/history-source-worker.yml/dispatches',
                                  dict(ref='main'))])

    def test_pending_transition_cannot_publish_an_unseen_title(self):
        import company_enrichment as ce
        key = next(iter(ce.RETAINED_PROFILE_PINS))
        base = dict(companyId=key, name='甲科技', rootId='ai')
        row = dict(name='甲科技', registeredName='甲科技有限公司', primaryId='ai',
                   classification=dict(base,status='queued'))
        task = dict(status='evidence_gap',active=True,company=dict(base,id=key),
                    result=dict(base,status='evidence_gap'))
        url = 'https://m.pedaily.cn/vc/company/36886.html'
        saved = dict(title='机器人控制系统研发商',url=url)
        sources = {url:(saved['title'],[],'a'*64)}
        recheck = set()
        def run(before):
            return ce.retained_profile_transition(key,row,task,{},sources,{key:before},recheck)
        self.assertIsNone(run(saved))
        with patch.object(ce,'reviewed_introduction',return_value=saved):
            self.assertIsNone(run(None))
            self.assertEqual(recheck,{key})
            self.assertIsNone(run(dict(saved,url=url+'?a')))
            self.assertEqual(run(saved),saved)
            task['result']['identityWarning']=True
            self.assertIsNone(run(saved))

    def test_explicit_pronoun_link_never_crosses_parties_or_predicates(self):
        from business_queue import statement
        url='https://example.org/financing'
        k='0'*24
        co=dict(companyId=k,name='星云智能',registeredName='杭州星云智能有限公司',sourceUrls=[url])
        head='杭州星云智能有限公司（以下简称“星云智能”）宣布完成A轮融资。'
        def extract(s, company=co):
            return statement(company,dict(finalUrl=url,text=s,
                             sourceOwnership=dict(kind='third_party',companyId=k)),url)
        tail='该公司主要从事光学传感器的研发与生产。'
        self.assertEqual(extract(head+tail),'主要从事光学传感器的研发与生产')
        self.assertEqual(extract(head+'星云智能自主研发仓储机器人。'),'自主研发仓储机器人')
        for text in (head+'甲资本领投。'+tail,head+'该公司主要从事子公司的光学传感器的研发。',
                     head+'其供应商自主研发仓储机器人。',head+'该公司拟研发仓储机器人。',
                     head+'该公司自主研发仓储机器人，但未量产。',head+tail[:-1],
                     head+'该公司主要从事人工智能。',head+head+tail):
            self.assertIsNone(extract(text),text)
        self.assertIsNone(extract(head+tail,dict(co,sourceUrls=[])))
