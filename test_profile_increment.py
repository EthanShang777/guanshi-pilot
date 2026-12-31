from pathlib import Path
from tempfile import TemporaryDirectory
import json
import subprocess
import unittest
from classification_preflight import checked_increment
from profile_increment import review_delta


class Increment(unittest.TestCase):
    def test_same_evidence_different_dependencies(self):
        key='1'*24
        row=dict(id=key,field='business',legal='测试有限公司',proposal={'title':'主营'},
                 evidence=[dict(quote='主营',sha256='a'*64,url='https://example.org/')])
        ctx=dict(legal=row['legal'],rules='v1',dependencies='a',published='b')
        def evaluate(rows,receipts=None,context=ctx,blocked=(),grade=None):
            return review_delta(rows,{key:grade or [3,3,0]},{key:context},receipts or {},blocked)
        token,= [k for k,_ in evaluate([row,row])['review']]
        receipt={token:'published'}
        self.assertIn('unchanged',evaluate([row],receipt))
        self.assertIn('review',evaluate([row],{token:'pending'}))
        for field in ('dependencies','published','rules'):
            self.assertIn('review',evaluate([row],receipt,dict(ctx,**{field:'changed'})))
        self.assertIn('isolated',evaluate([row],receipt,blocked={key}))
        self.assertIn('isolated',evaluate([row,dict(row,proposal={'title':'其他'})]))
        self.assertIn('isolated',evaluate([row],context=dict(ctx,legal='其他')))
        self.assertIn('complete',evaluate([row],grade=[3,3,3]))

    def test_two_distinct_local_failures(self):
        a,b,c=['%024x'%i for i in range(3)]
        companies={k:dict(companyId=k,status='queued',name=k)for k in (a,b,c)}
        old=dict(companies=companies,profileDecisions={a:1,b:1,c:1})
        new=dict(companies=companies,profileDecisions={a:2,b:2,c:2})
        with TemporaryDirectory() as tmp:
            def run(errors,reserved=()):
                def check(value,path):
                    if errors:
                        path.write_text(json.dumps(dict(baseline='1',run='2',conflicts=[errors.pop(0)])))
                        raise subprocess.CalledProcessError(1,'preview')
                return checked_increment(check,old,new,Path(tmp)/'out','1','2',reserved)
            v,held=run([a,b])
            self.assertEqual(held,[a,b])
            self.assertEqual(v['profileDecisions'],{a:1,b:1,c:2})
            self.assertNotIn('publicationScope',v)
            self.assertEqual(new['profileDecisions'][a],2)
            for errors,locked in [([a,a],()),([a,b],{b}),([a,b,c],())]:
                with self.assertRaises(ValueError):
                    run(errors,locked)
