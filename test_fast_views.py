"""Contract tests for the optional views of the public archive."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import fast_views as views


class PublicViews(unittest.TestCase):
    def test_event_context_preserves_the_intro_review_marker(self):
        intro = {'title': '你好,我无法给到相关内容。', 'url': 'https://example.org/'}
        entry = dict(row={}, primary=[], overview={'intro': intro, 'introUnderReview': True})
        self.assertEqual(views.deal_context(entry)['overview'], entry['overview'])
        entry['overview'].pop('introUnderReview')
        self.assertEqual(views.deal_context(entry)['overview'], {'intro': intro})

    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.out = self.root / 'delivery'
        self.out.mkdir()

    def save(self, name, data):
        (self.root / (name + '.json')).write_bytes(views.encode(data))

    def test_shared_prefix_never_overwrites_a_row_and_changed_files_get_new_versions(self):
        a, b = 'abcdef'+'0'*18, 'abcdef'+'1'*18
        rows = {a:dict(x=1), b:dict(x=2)}
        hints = views.pack(self.out,'company',rows)
        self.assertEqual(hints['keys'],'.abcdef.')
        entry = views.read(self.out,'open-company-ab')
        self.assertEqual(entry['data'],rows)
        self.assertEqual(entry['revision'],hints['chunks']['ab'])
        rows[b]['x'] = 3
        self.assertNotEqual(hints['chunks'],views.pack(self.out,'company',rows)['chunks'])

    def test_directory_keeps_substring_and_alias_search_in_original_order(self):
        self.save('company-lookup',[['ABC',['原名名','ＡＢＣ']],['公司',['曾用名']]])
        versions = views.directory(self.root,self.out)
        for text,indexes in [('名',[0,1]), ('bc',[0]), ('曾用名',[1])]:
            slot = str(ord(text[0])%256)
            data = views.read(self.out,'directory-'+slot)
            self.assertEqual(data['revision'],versions[slot])
            self.assertEqual([i for i,terms in data['data'] if any(text in t for t in terms)],indexes)

    def test_suggestions_use_only_the_relevant_parent_and_retain_aliases(self):
        items = [['A',['Ａ','乙'],'company'],['A2',[],'company']]
        self.save('answer-suggest-97',items)
        self.save('answer-suggest-'+str(ord('乙')%128),items[:1])
        version = views.names(self.root,self.out)
        self.assertEqual(views.read(self.out,'pick-97'),dict(revision=version,rows=items))
        self.assertEqual(views.read(self.out,'pick-'+str(ord('乙')%1024))['rows'],items[:1])

    def test_incomplete_week_falls_back_and_year_boundary_includes_seven_days(self):
        days = ['2026-12-25','2026-12-26','2027-01-01']
        data = dict(days=days,through=days[-1],week={})
        self.save('today',data)
        self.assertIsNone(views.week(self.root))
        data['week'] = {d:[dict(kind='融资',title=d,targets=[d],href='x'),dict(kind='报告')] for d in days}
        self.save('today',data)
        seed = views.week(self.root)
        self.assertEqual([r['day'] for r in seed['rows']],days[:0:-1])
        self.assertEqual(seed['first'][0]['href'],'x')
        self.assertNotIn('href',seed['rows'][0])

    def test_institution_preserves_historical_and_current_labels(self):
        fid, cid = 'abc'+'0'*21, 'f'*24
        event=['deal.html?id=d','','','','','root','', 'company.html?id='+cid]
        self.save('institution-ab',{fid:dict(events=[event])})
        self.save('institution-roles-ab',{fid:dict(managed=[1])})
        self.save('investor-facts-ab',{})
        (self.out/'classification.json').write_bytes(views.encode(
            dict(revision='r',eventDirections={'d':'过去'},rows={'root':{'过去':[1],'现在':[2],'无关':[3]}})))
        (self.out/'portfolio-ab.json').write_bytes(views.encode(
            dict(revision='r',companies={cid:['root','现在']},primary={cid:['path']})))
        spec = views.institution_views(self.root,self.out,{fid},'r')
        payload = views.read(self.out,'open-institution-ab0')
        self.assertEqual(spec['chunks']['ab0'],payload['revision'])
        row = payload['data']['entries'][fid]
        self.assertEqual(row['roles'],dict(managed=[1]))
        self.assertIsNone(row['facts'])
        self.assertEqual(payload['data']['projection']['map']['rows']['root'],{'过去':[1],'现在':[2]})
