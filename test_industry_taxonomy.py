import unittest

from industry_taxonomy import classify


class IndustryTaxonomyTests(unittest.TestCase):
    def test_synonyms_share_three_level_path(self):
        for raw in ['灵巧手','机器人灵巧手']:
            path=classify('robotics-automation',raw)
            self.assertEqual((path['root'],path['group'],path['direction']),('机器人与自动化','核心零部件','灵巧手'))

    def test_tags_can_exist_without_a_business_assignment(self):
        path=classify('ai','临床多模态与其他方向')
        self.assertEqual(path['group'],'待细分')
        self.assertEqual(path['direction'],'')
        self.assertIn('多模态',path['technology'])
        self.assertIn('临床',path['scenarios'])

    def test_historical_unknown_independent_of_current_product(self):
        self.assertEqual(classify('robotics-automation','')['group'],'待细分')
        self.assertEqual(classify('robotics-automation','具身智能模型')['group'],'模型与数据系统')

    def test_disclosure_labels_have_supported_groups(self):
        for root,label in [('aerospace','航空发动机'),('chips-computing','高速互联芯片'),('industrial','能源管理软件'),('ai','端侧模型部署平台'),('ai','自主实验室系统')]:
            self.assertNotEqual(classify(root,label)['group'],'待细分')

    def test_legacy_root_still_resolves(self):
        self.assertEqual(classify('consumer-services','生活服务')['root'],classify('consumer-retail','生活服务')['root'])
