import unittest
from history_queue import digest
from classification_repeat import repeated


class PreviousLoss(unittest.TestCase):
    def test_previous_failure_is_never_approval(self):
        key='a'*24
        old=dict(companies={key:1},profileDecisions={},subsectorDecisions={})
        new=dict(old,companies={key:2})
        receipt=dict(isolatedCompanies=[key],heldCompanies=[],status='published',historyScope='history',
                     snapshotRun='11',expectedSourceHash=digest(old),confirmedSourceHash=digest(old),
                     candidateSourceHash=digest(new))
        loss=dict(id=key,target=key,before=[3,2,3],after=[3,1,3],fields=['company'])
        clean=dict(baseline='11',run='12',checked=1,losses=[],financingErrors=[],reducedTotals={})
        after=dict(run='13',rows={key:loss['before']},sourceHash=digest(old))
        args=dict(old=old,candidate=new,snapshot='13',history='history',reserved=set(),receipt=receipt,
                  raw=new,failed=dict(clean,losses=[loss]),clean=clean,after=after,run='12')
        self.assertEqual(repeated(**args),[loss])
        for change in [dict(snapshot='14'),dict(run='10'),dict(history='different'),dict(reserved={key}),
                       dict(candidate=dict(new,profileDecisions={key:None})),dict(raw=old),
                       dict(receipt=dict(receipt,repeatedLosses=1)),dict(receipt=dict(receipt,heldCompanies=[key])),
                       dict(clean=dict(clean,losses=[loss])),dict(after=dict(after,rows={key:[3,3,3]})),
                       dict(clean=dict(clean,financingErrors=['bad'])),dict(clean=dict(clean,conflicts=['bad']))]:
            self.assertEqual(repeated(**(args|change)),[])

    def test_recursive_holds_require_immediate_clean_release_and_expire(self):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from classification_repeat import projection_version, save_holds, validate_carry
        version=projection_version()
        key='a'*24
        old=dict(companies={key:1},profileDecisions={},subsectorDecisions={})
        new=dict(old,companies={key:2})
        receipt=dict(repeatedLosses=1,isolatedCompanies=[key],heldCompanies=[],status='published',
                     historyScope='history',snapshotRun='11',expectedSourceHash=digest(old),
                     confirmedSourceHash=digest(old),candidateSourceHash=digest(new))
        loss=dict(id=key,target=key,before=[3,2,3],after=[3,1,3],fields=['company'])
        clean=dict(baseline='11',run='12',checked=1,losses=[],financingErrors=[],reducedTotals={})
        after=dict(run='13',rows={key:loss['before']},sourceHash=digest(old))
        args=dict(old=old,candidate=new,snapshot='13',history='history',reserved=set(),receipt=receipt,
                  raw=new,failed=clean,clean=clean,after=after,run='12')
        with TemporaryDirectory() as folder:
            path=Path(folder)/'preflight-holds.json'
            cached=dict(projectionVersion=version,losses=[loss],carryAge=2)
            save_holds(path,cached,[key],'12',receipt)
            self.assertFalse(path.exists())
            save_holds(path,dict(cached,carryAge=1),[key],'12',receipt)
            record=json.loads(path.read_bytes())
        carried=validate_carry(record,receipt,'12',version)
        self.assertEqual(repeated(**args,carried=carried),[loss])
        for bad in [dict(age=3),dict(run='11'),dict(projectionVersion='stale'),
                    dict(losses=[]),dict(historyScope='changed'),dict(candidateSourceHash='other')]:
            with self.assertRaises(ValueError):
                validate_carry(record|bad,receipt,'12',version)
        for change in [dict(candidate=old),dict(after=dict(after,rows={key:[3,3,3]})),
                       dict(reserved={key}),dict(clean=dict(clean,financingErrors=['bad']))]:
            self.assertEqual(repeated(**(args|change),carried=carried),[])
