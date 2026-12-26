"""Run the offline recovery suite or pass one synthetic sealed snapshot between two hosts."""
import argparse
from contextlib import chdir, redirect_stdout
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
SUITE = """
test_research_delivery test_dots_research.AuditBoundary test_daily_status test_synced_recovery
test_issuer_quarantine test_company_enrichment test_business_retention test_publication_guard
test_history_recovery test_main_publish.SynchronizedBoundary test_main_publish.Resume
test_main_concurrency.Contract
test_issuer_review.IssuerChecks.test_legal_and_credit
test_issuer_review.IssuerChecks.test_shared_name_is_not_an_identifier
test_issuer_review.IssuerChecks.test_disclosed_legal_name_checked_even_when_short_name_differs
test_safe_batch test_issuer_recovery test_issuer_snapshot
test_classification_recovery.Recovery.test_preflight_detects_individual_and_total_regressions
test_issuer_publication test_release_order test_recovery_drill
""".split()


def isolate(scratch):
    """Fail on outbound I/O, child processes, DB connections or non-fixture data reads."""
    def block(event, args):
        if event.startswith(('socket.', 'subprocess.', 'sqlite3.')) or event in (
                'os.system','os.posix_spawn','os.exec','os.fork'):
            raise RuntimeError('External operation in recovery drill')
        if event == 'open' and str(args[0]).endswith(('.json','.jsonl','.db','.sqlite','.csv')):
            if not Path(args[0]).resolve().is_relative_to(scratch):
                raise RuntimeError('Non-fixture data access in recovery drill')
    sys.addaudithook(block)
    tempfile.tempdir = str(scratch)
    os.environ.clear()
    os.environ['TMPDIR'] = str(scratch)


def suite():
    tests = unittest.defaultTestLoader.loadTestsFromNames(SUITE)
    with redirect_stdout(io.StringIO()):
        result = unittest.TextTestRunner().run(tests)
    if not result.wasSuccessful() or result.skipped or result.testsRun < 196:
        raise SystemExit('Incomplete recovery regression suite')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('phase', choices=['suite','seal','resume'])
    parser.add_argument('artifact', nargs='?', type=Path)
    args = parser.parse_args()
    if (args.phase == 'suite') != (args.artifact is None):
        parser.error('Only seal and resume require an artifact path')
    artifact = args.artifact.absolute() if args.artifact else None
    with tempfile.TemporaryDirectory() as tmp, chdir(ROOT):
        scratch = Path(tmp).resolve()
        isolate(scratch)
        read = Path.read_bytes
        def fixtures(path):
            if path.name in ('industry-terms.json','issuer-reviews.json','business-reviewed.json') \
                    and not path.resolve().is_relative_to(scratch):
                return b'{}'
            return read(path)
        with patch.object(Path,'read_bytes',fixtures):
            if args.phase == 'suite':
                suite()
                return
            from test_recovery_drill import Handoff
            case = Handoff()
            try:
                case.setUp()
                if args.phase == 'seal':
                    sealed = case.failed_gate()
                    with artifact.open('xb') as out:
                        out.write(sealed)
                    print('Synthetic blocked daily sealed')
                else:
                    if (not artifact.is_file() or artifact.is_symlink()
                            or not 28 < artifact.stat().st_size < 2**20):
                        raise SystemExit('Missing or invalid drill input')
                    case.resume_snapshot(artifact.read_bytes())
                    print('Synthetic handoff verified, updated=1 held=2, review pending, daily incomplete')
            finally:
                case.doCleanups()


if __name__ == '__main__':
    main()
