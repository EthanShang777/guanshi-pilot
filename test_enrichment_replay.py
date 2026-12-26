import unittest

import enrichment_replay as replay
import publication_guard as guard


class EnrichmentReplay(unittest.TestCase):
    def test_unique_gains_never_offset_losses(self):
        old = {'rows': {'a': [2, 3, 3], 'b': [0, 0, 0], 'c': [0, 1, 2]}}
        new = {'rows': {'a': [3, 1, 3], 'b': [2, 2, 3], 'c': [0, 1, 3], 'd': [3, 3, 3]}}
        self.assertEqual(replay.changes(old, new),
                         dict(improved=3, industry=2, company=1, business=2, newBusiness=1, newCompanies=1))
        context = dict(window=[], recent=[], run='1', introduced=2, cohort=2)
        losses = guard.compare(dict(old, **context), dict(new, **context), {})['losses']
        self.assertEqual([(loss['id'], loss['fields']) for loss in losses], [('a', ['company'])])

    def test_denies_network_processes_and_databases(self):
        for event in ('socket.__new__', 'socket.getaddrinfo', 'sqlite3.connect', 'subprocess.Popen',
                      'os.system', 'os.posix_spawn', 'os.exec'):
            with self.subTest(event=event), self.assertRaises(RuntimeError):
                replay.offline(event, ())
        replay.offline('open', ())
        replay.offline('subprocess.Popen', ('uconv', ['uconv', '-x', 'Han-Latin; Latin-ASCII; Upper'], None, None))
        with self.assertRaises(RuntimeError):
            replay.offline('subprocess.Popen', ('uconv', ['uconv', '-o', 'file'], None, None))

    def test_disallows_ambient_actions_environment(self):
        from unittest.mock import patch
        with patch.dict('os.environ', ACCOUNT='offline', GITHUB_ACTIONS='true'):
            with self.assertRaisesRegex(ValueError, 'offline'):
                replay.replay(None, None, '1', None, {})
