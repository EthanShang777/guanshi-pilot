from unittest import TestCase
from unittest.mock import patch
from institution_views import confirmed_types, reviewed_sources


class InvestorTypes(TestCase):
    def test_bound_name_and_id(self):
        key = '461e7e3b0d355076a54b7e05'
        self.assertEqual(confirmed_types({key: {'name': '嘉程资本'}}), {key: 0})
        for name in ('嘉程资本一期', '嘉程资本 ', '嘉程'):
            self.assertFalse(confirmed_types({key: {'name': name}}))
            self.assertFalse(reviewed_sources(key, name))
        self.assertFalse(reviewed_sources('other', '嘉程资本'))
        for flag in ('redirect', 'evidenceOnly'):
            self.assertFalse(confirmed_types({key: {'name': '嘉程资本', flag: True}}))
        with patch('investor_directory.catalogue', return_value={key: [('state', '异议', 'https://example.org')]}):
            self.assertFalse(confirmed_types({key: {'name': '嘉程资本'}}))

    def test_unrelated_or_no_type(self):
        self.assertFalse(confirmed_types({'other': {'name': '嘉程资本'}}))
        key = '7ac8122825de39c8ad5dc56b'
        with patch('investor_directory.catalogue', return_value={}):
            self.assertFalse(confirmed_types({key: {'name': '钟鼎资本'}}))
