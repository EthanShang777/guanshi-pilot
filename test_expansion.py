import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import sys

import history_queue
import update
from history_worker.expansion import capture
from record_identity import stable_id


class ExpansionTests(unittest.TestCase):
    def test_increment_and_replay(self):
        state = {"events":[]}
        rows = [("/flash/20261212-90001.html","2026-12-12","甲科技成功完成天使轮融资","由甲资本领投。")]
        update.apply(state,rows)
        snapshot = json.dumps(state)
        update.apply(state,rows)
        self.assertEqual(snapshot,json.dumps(state))
        self.assertEqual(state["events"][0]["company"],"甲科技")
        self.assertIsNone(update.issuer("甲科技计划成功完成天使轮融资"))
        state["events"].append(dict(state["events"][0],id="other"))
        review=[]
        update.apply(state,[(rows[0][0].replace("90001","90002"),*rows[0][1:])],review)
        self.assertEqual(len(review),1)
        self.assertEqual(len(state["events"]),2)

    def test_route(self):
        with TemporaryDirectory() as tmp:
            args = (Path(tmp),"pedaily:1","https://m.pedaily.cn/vc/vc/1.html","甲资本",
                    "company","甲科技",stable_id("company","x"),"2026-12-12","天使轮融资",
                    [("vc","1","甲资本","source")])
            self.assertEqual(capture(*args,{})["action"],"candidate")
            index={("甲","2026-12-12","天使轮"):{("x","event")}}
            self.assertEqual(capture(*args,index)["eventIds"],["event"])
            index[("甲","2026-12-11","A轮")]={("x","event2")}
            self.assertEqual(capture(*args,index)["action"],"review")
            self.assertEqual(len(list(Path(tmp).rglob("*.json"))),1)

    def test_predeploy_rejects_drift(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            snapshot=root/"snapshot.json"
            history_queue.save(snapshot,{"web":{"records/deal-aa.json:abc":history_queue.digest({"a":1})}})
            with patch.object(sys,"argv",["history_queue.py","build-check",tmp,tmp]):
                with patch.object(Path,"read_bytes",autospec=True,side_effect=lambda p: snapshot.read_text().encode() if p==snapshot else b'{"abc":{"a":2}}'):
                    with self.assertRaisesRegex(ValueError,"before deployment"):
                        history_queue.main()
            self.assertEqual(json.loads((root/"build-differences.json").read_text())[0]["id"],"abc")
