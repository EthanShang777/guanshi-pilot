"""Build from a completed D1 synchronization. Reject any SQL mutation and verify derived facts."""
import json
import os
import subprocess
from pathlib import Path
import re


def check_request(inputs, env, revision):
    """The independent link refresh can never be combined with ledger intake or recovery."""
    if (env.get('GITHUB_EVENT_NAME')!='workflow_dispatch' or env.get('GITHUB_REF')!='refs/heads/main'
            or env.get('GITHUB_RUN_ATTEMPT')!='1' or not re.fullmatch('[0-9a-f]{40}',revision)
            or env.get('GITHUB_SHA')!=revision or not re.fullmatch('[1-9][0-9]*',inputs.get('published_run',''))
            or not re.fullmatch('[0-9a-f]{64}',inputs.get('synced_links_scope',''))
            or any(value not in ('',False,None) for key,value in inputs.items()
                   if key not in ('published_run','synced_links_scope'))):
        raise ValueError('Expected a fresh, scoped, read-only company links request on main')


def require_refresh():
    from classification_publish import accepted_snapshot
    inputs=json.loads(os.environ['INPUTS'])
    check_request(inputs,os.environ,subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip())
    if accepted_snapshot(os.environ['GITHUB_REPOSITORY']) != inputs['published_run']:
        raise ValueError('Published artifact changed, refresh the original links baseline')


def check_baseline():
    from publication_guard import live
    previous=json.loads(Path('public/records/company-coverage.json').read_bytes())
    if (previous.get('run')!=os.environ['PUBLISHED_RUN'] or previous.get('publicationGuard')!=1
            or previous!=live('company-coverage.json',os.environ['GITHUB_RUN_ID'])):
        raise ValueError('Inconsistent read-only company links baseline')


def only_select(sql):
    if not re.match(r'^SELECT\s',sql.strip(),re.I) or ';' in sql:
        raise ValueError('Only single SELECTs allowed during snapshot recovery')


def verify_facts(current, required):
    rows = {row[0]:row for row in current}
    if any(rows.get(row[0])!=row for row in required):
        raise ValueError('Cloud facts differ from the prepared snapshot')


def main(*, inspect_rows=None):
    import d1
    import fund_master as funds
    import institution_evidence as institutions
    from publish_master import build, cloud_rows
    db=d1.database()
    api=d1.api
    def readonly(path,body):
        if path!=db+'/query' or set(body)!={'sql','params'}:
            raise ValueError('Unexpected D1 request')
        only_select(body['sql'])
        result=api(path,body)
        meta=result[0]['meta']
        if meta['rows_written']!=0 or meta['changed_db'] is not False:
            raise ValueError('Missing zero-write evidence')
        return result
    d1.api=readonly
    facts=funds.read_facts(db,d1.query)
    verify_facts(facts,funds.seed_facts(json.loads(funds.SEED.read_text())))
    evidence=institutions.read_facts(db,d1.query)
    verify_facts(evidence,institutions.compile_evidence(json.loads(institutions.SEED.read_text())))
    rows=cloud_rows(db)
    if inspect_rows is not None:
        inspect_rows(rows)
    coverage=build(rows,facts,institution_facts=evidence)
    existing={row[0]:row for row in facts if row[1] in ('coverage','deal_link')}
    expected={row[0]:row for row in funds.coverage_facts(coverage)}
    if existing!=expected:
        raise ValueError('Fund relationships differ from the prior synchronized build')
    print('Read-only full snapshot, verified fund relationships:',len(existing))


if __name__=='__main__':
    main()
