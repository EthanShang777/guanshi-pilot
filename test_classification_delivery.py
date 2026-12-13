"""Delivery-role regressions derived from the first live rules batch.

These fictional descriptions test general grammar, never company-specific
classification overrides. A target, input, part or aspiration is not a product.
"""
import unittest

from classification_rules import propose
from company_classification import validate_proposal


def classify(text):
    company = {'companyId': 'f' * 24, 'name': 'Example Robotics',
               'rootId': 'robotics-automation', 'officialDomains': ['example.com']}
    pages = {'https://example.com/products': {'text': text,
             'finalUrl': 'https://example.com/products'}}
    return validate_proposal(company, propose(company, pages), pages, '2026-12-13T14:00:00Z')


class DeliveryRoles(unittest.TestCase):
    def test_target_inputs_parts_and_aspirations_are_not_delivered_products(self):
        cases = (
            ('我们推出SenseGlove，面向灵巧手的数据采集手套。', {'灵巧手', '末端执行器'}),
            ('我们发布双灵巧手通用模型和全栈系统 MotionCore。', {'灵巧手', '末端执行器'}),
            ('我们研发灵巧手通用操作策略。', {'灵巧手', '末端执行器'}),
            ('我们持续扩大数据规模，完善“采集—训练—部署”的循环。', {'大数据'}),
            ('我们的人形机器人从核心关节模组到整机全自研。', {'机器人关节模组', '关节模组'}),
            ('我们发布R2人形机器人，核心关节模组由内部团队自研。', {'机器人关节模组', '关节模组'}),
            ('We hope to build world models for robots in the future.', {'世界模型', '具身世界模型'}),
            ('我们将与合作伙伴联合研发灵巧手，计划用于下一代机器人。', {'灵巧手', '末端执行器'}),
        )
        for text, forbidden in cases:
            with self.subTest(text=text):
                result = classify(text)
                self.assertFalse(forbidden & {p['direction'] for p in result['products']}, result)
                self.assertFalse(any('训练—部署' in p.get('productName', '') for p in result['products']))

    def test_clear_current_products_remain_recognizable(self):
        result = classify('我们正式推出G0 Plus——一款人形机器人，面向工业场景。')
        self.assertIn(result['status'], {'verified', 'multi_business'}, result)
        self.assertTrue(any(p['productName'] == 'G0 Plus' and p['direction'] == '人形机器人'
                            for p in result['products']), result)
        result = classify('我们向客户销售机器人关节模组。')
        self.assertTrue(any(p['direction'] == '机器人关节模组' for p in result['products']), result)


if __name__ == '__main__':
    unittest.main()
