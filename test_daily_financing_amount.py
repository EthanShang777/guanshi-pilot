import unittest
from unittest.mock import patch

from update import apply, financing_amount, scan


class FinancingAmountTest(unittest.TestCase):
    def test_body_and_replay(self):
        article = '<div class="fastinfo_slice_pc clearfix">公司完成9.9亿元B轮融资。此前A轮增资8亿元。</div>'
        listing = '<h1><a href="/flash/20261201-99.html">样本公司完成B轮融资</a></h1><p>概要未列金额<span'
        with patch('update.fetch', side_effect=[listing, article]):
            state = {'events': []}
            rows = scan(state)
            apply(state, rows)
            apply(state, rows)
        self.assertEqual([e['amount_display'] for e in state['events']], ['9.9亿元'])

    def test_scope(self):
        for title, body, expected in [
            ('完成C轮融资', '公司已完成数亿元的C轮融资。', '数亿元'),
            ('完成一轮融资', '本次融资金额为3.5亿元人民币，投前估值为55亿元。', '3.5亿元人民币'),
            ('完成融资', '公司完成B轮融资，累计融资规模超20亿元。', ''),
            ('完成融资', '公司完成新一轮融资，估值超70亿。', ''),
            ('完成B轮融资', '此前公司完成2亿元A轮融资。', ''),
            ('完成数千万元融资', '完成两轮融资，合计数千万元。', ''),
            ('完成约5000万元Pre-A轮融资', '完成约5000万元Pre-A轮融资首批交割。', ''),
        ]:
            with self.subTest(body=body):
                self.assertEqual(financing_amount(title, body), expected)
