"""Consume authenticated public Dots research, publish via a compatible Pages artifact."""
from datetime import datetime, time as clock, timedelta, timezone
import json
import os
from pathlib import Path
import time

from classification_publish import api, command, dispatch_payload
import research_updates as updates
from dots_research import AUTHOR, ISSUE, REPO, SHANGHAI, integrate
from research_cycle import live_reader, missing, publication_base, read, require, today, verify

INDEX, DAILY = 'research-index.json', 'research-daily.json'
ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError)
INBOX = 'repos/'+REPO+'/issues/'


def collect(day, comment_id='', get=api):
    if comment_id:
        require(comment_id.isdecimal(),'invalid comment identifier')
        return [get(INBOX+'comments/'+comment_id)]
    start=datetime.combine(day,clock(),SHANGHAI).astimezone(timezone.utc)
    key=start.strftime('%Y-%m-%dT%H:%M:%SZ')
    batch=get(f'{INBOX}{ISSUE}/comments?since={key}&per_page=100')
    require(len(batch)<100,'inspect unusually large inbox')
    return [c for c in batch if c.get('user',{}).get('id')==AUTHOR]


def receive(old, prior, comments, day, strict=False, *, archive=None):
    reports, issue=old, prior
    for c in sorted(comments,key=lambda item:item['id']):
        try:
            reports,issue=integrate(reports,issue,c,day,archive=archive)
        except ERRORS as error:
            # Do not log content from malformed or unrelated public comments.
            print('Rejected research comment',c['id'],type(error).__name__)
            if strict:
                raise ValueError('Invalid research submission. Check RESEARCH.md and submit a new comment.') from None
    return reports,issue


def persist(old, prior, reports, issue, history, archive):
    changed=[]
    require(archive[:len(history)]==history,'cannot rewrite previously accepted research updates')
    require(all(reports.get(k)==v for k,v in old.items()),'a published issue changed')
    if prior['date']!=issue['date']:
        # Save yesterday on rollover, never replace a previously published research note.
        known={updates.identity(item) for item in archive}
        archive=archive+[v for v in updates.combined([],prior) if updates.identity(v) not in known]
    # Validate the entire proposed edition before writing to the checkout.
    for row in updates.combined(archive,issue):
        updates.check_update(row,reports)
    for file,before,after,indent in ((INDEX,old,reports,1),(DAILY,prior,issue,2),(updates.FILE,history,archive,2)):
        if before!=after:
            Path(file).write_text(json.dumps(after,ensure_ascii=False,indent=indent)+'\n')
            changed.append(file)
    if not changed:
        return False
    command('git','add','--',*changed)
    require(set(command('git','diff','--cached','--name-only').stdout.splitlines())==set(changed),
            'only research data may be committed')
    command('git','diff','--cached','--check')
    command('git','-c','user.name=github-actions[bot]','-c',
            'user.email=41898282+github-actions[bot]@users.noreply.github.com',
            'commit','-m','Update dated Dots research [skip ci]')
    command('python3','main_publish.py','research')
    print('Saved',command('git','rev-parse','HEAD').stdout.strip())
    return True


def live(reports,issue):
    try:
        verify(live_reader(),reports,issue)
        return True
    except (OSError, ValueError) as error:
        print('Waiting for public match:',type(error).__name__)
        return False


FIRST_AUDIT=clock(11,5)
WAIT_IDENTITY='identity version differs, wait for a verified full snapshot'


def audit_day(event,stamp):
    # The previous evening's scheduled audit can start after Shanghai midnight.
    if event=='schedule' and stamp.time()<FIRST_AUDIT:
        return stamp.date()-timedelta(days=1)
    return stamp.date()


def publish(reports,issue,expected_day,*,saved_comment=False):
    # A failed dispatch does not lose a submitted edition. The next audit reads main first.
    if live(reports,issue):
        return
    deadline=time.monotonic()+480
    while True:
        try:
            run=publication_base()
            break
        except ValueError as error:
            if saved_comment and str(error)==WAIT_IDENTITY:
                stamp=datetime.now(SHANGHAI)
                if stamp.date()==expected_day and stamp.time()<FIRST_AUDIT:
                    # A persisted morning edition is safe. Never refresh an incompatible snapshot.
                    # Scheduled audits still require the actual online edition.
                    print('::warning::Research saved, awaiting compatible snapshot. Not verified on Pages.')
                    return 'saved_pending_snapshot'
            if str(error)!='daily publication in progress' or time.monotonic()>=deadline:
                raise
            time.sleep(24)
            if live(reports,issue):
                return
    require(today()==expected_day,'midnight rollover, recheck on the next cycle')
    from main_scope import compatible
    remote = command('git','ls-remote','origin','refs/heads/main').stdout.split()[0]
    checked = command('git','rev-parse','HEAD').stdout.strip()
    require(compatible(Path('.'),checked,remote,'research'),'research inputs advanced, review latest checkout')
    if live(reports,issue):
        return
    print('Requesting serial refresh from',run,flush=True)
    api(f'repos/{REPO}/actions/workflows/daily.yml/dispatches', dispatch_payload(run))
    deadline=time.monotonic()+720
    time.sleep(60)
    while time.monotonic()<deadline:
        if live(reports,issue):
            return
        time.sleep(24)
    raise RuntimeError('Pages readback failed. Research is saved on main. Retry from the current snapshot.')


def main():
    require(os.getenv('GITHUB_REPOSITORY')==REPO and os.getenv('GITHUB_REF')=='refs/heads/main'
            and os.getenv('GITHUB_ACTIONS')=='true','run only in the main repository')
    stamp=datetime.now(SHANGHAI)
    day=stamp.date()
    due=audit_day(os.environ['GITHUB_EVENT_NAME'],stamp)
    comment_id=os.getenv('COMMENT_ID','')
    require(bool(comment_id)==(os.environ['GITHUB_EVENT_NAME']=='issue_comment'),
            'incorrect trigger')
    old,prior=read(INDEX),read(DAILY)
    history=read(updates.FILE)
    archive=history.copy()
    reports,issue=receive(old,prior,collect(day,comment_id),day,strict=bool(comment_id),archive=archive)
    from aihot_candidates import attach_discovery
    incoming=archive[len(history):]+[row for row in issue['items'] if row not in prior['items']]
    print('AIHOT source matches on new research',attach_discovery(incoming))
    require(today()==day,'day changed during validation')
    changed=persist(old,prior,reports,issue,history,archive)
    print('Saved new data' if changed else 'No new data', 'daily',issue['date'],'reports',len(reports))
    gaps=missing(reports,due)
    delivery='not_checked'
    # A Monday weekly packet may arrive before the new daily and vice versa.
    if changed or comment_id or issue['date']==str(day) or any(
            r.get('published')==str(day) for r in reports.values()):
        delivery=publish(reports,issue,day,saved_comment=bool(changed and comment_id)) or 'verified'
    elif due<day and issue['date']==str(due):
        # An overdue audit must verify yesterday's edition without publishing stale content.
        require(live(reports,issue),'previous edition not verified on Pages')
        delivery='verified'
    summary=f"Shanghai {day} · due {due} · daily {issue['date']} · {len(reports)} reports · gaps {gaps} · {delivery}"
    with open(os.environ['GITHUB_STEP_SUMMARY'],'a') as out:
        print(summary,file=out)
    if not comment_id:
        require(issue['date'] in {str(day),str(due)} and not gaps,'missing daily or weekly edition: '+summary)


if __name__=='__main__':
    main()
