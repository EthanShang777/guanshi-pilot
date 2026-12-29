import unittest
from unittest.mock import patch
import profile_subsectors as sub

class HeldTitle(unittest.TestCase):
    def test_only_exact_declined_input(self):
        key='a'*24
        legal='示例科技有限公司'
        fact=dict(provider='direct',source='u',url='u',row='b'*64,headline='储能设备生产商')
        r,label='auto-mobility','汽车制造'
        group=sub.source_path(r,label)[0]
        pin=sub.title_binding(key,r,label,legal,'u',fact['row'],fact['headline'],group,'scope')
        with patch.object(sub,'heading_holds',return_value={key:['scope',pin]}):
            args=(key,r,label,legal)
            self.assertEqual(sub.heading_hold(*args,fact),'scope')
            for i in range(4):
                self.assertIsNone(sub.heading_hold(*args[:i],'other',*args[i+1:],fact))
            for field in fact:
                self.assertIsNone(sub.heading_hold(*args,dict(fact,**{field:'other'})))
            self.assertIsNone(sub.reviewed_title(*args,'u',fact['row'],fact['headline']))

    def test_no_double_decision(self):
        self.assertFalse(sub.title_reviews().keys() & sub.heading_holds().keys())
