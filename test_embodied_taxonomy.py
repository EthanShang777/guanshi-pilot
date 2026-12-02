import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from embodied_taxonomy import build, MODEL, PENDING, VERSION


class EmbodiedProducts(unittest.TestCase):
    def test_product_is_independent_of_industry_and_broad_labels_remain_pending(self):
        ids=['a1'+str(i).zfill(22) for i in range(4)]
        data={}
        players=[]
        for key,root,raw in zip(ids,['ai','robotics-automation','robotics-automation','ai'],
                                ['具身智能模型','具身智能模型','具身智能','人形机器人与灵巧手']):
            data[key]={'events':[['deal.html?id='+key,'2026-10-01','','',[],['https://example.test/report'],root,raw]]}
            players.append([key,'同名',raw,'',[],root])
        with TemporaryDirectory() as directory:
            records=Path(directory)
            (records/'company-a1.json').write_text(json.dumps(data))
            result=build(records,players,{})
        self.assertEqual([result[key]['group'] for key in ids],[MODEL,MODEL,PENDING,PENDING])
        self.assertEqual(len(result),len(players))
        for key in ids:
            self.assertEqual(result[key]['version'],VERSION)
            self.assertEqual(result[key]['asOf'],'2026-10-01')
            self.assertEqual(result[key]['sources'],['https://example.test/report'])
