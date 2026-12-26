"""Read-only accounting for the source workflow's one-time classification decision."""
import datetime as dt
import recovery_receipts as recovery
import re
import subprocess

BATCH = 'Discover all companies and verify the next due batch'
PUBLISH = 'Publish classifications through the current Pages snapshot'
BOOTSTRAP = 'Bootstrap company business evidence'
FLOW = 'Prepare disclosed historical investments'
SOURCE = '.github/workflows/history-source-worker.yml'
CLASS = '.github/workflows/company-classification.yml'
CLOUD_COOLDOWN = dt.timedelta(minutes=55)
# Preserve the original time to allow a normal job and its receipt to arrive.
RECEIPT_GRACE = dt.timedelta(minutes=60)
STALE = dt.timedelta(hours=4)


def ordinary(result, steps=None):
    """A read-only pass, a business scan or a deferred release is not a normal batch."""
    return (result == 'success' and steps is not None and steps.get(BATCH) == 'success'
            and steps.get(PUBLISH) == 'success' and steps.get(BOOTSTRAP) != 'success')


def parse_gate(log):
    """Keep only the parent ID and verdict, never an Actions log or environment."""
    def field(pattern):
        values = re.findall(pattern, log, re.MULTILINE)
        if len(values) != 1:
            raise ValueError('missing or ambiguous source eligibility output')
        return values[0]
    parent = int(field(r'^[^\n]*?\sSOURCE_RUN: +([0-9]+)[ \t\r]*$'))
    flow = field(r'^[^\n]*?\sSOURCE_FLOW: +([^\r\n]+?)[ \t\r]*$')
    due = None
    if flow == FLOW:
        due = field(r'^[^\n]*?\sSource follow-up due: (True|False)[ \t\r]*$') == 'True'
    return {'parent':parent,'due':due}


def activity(now, runs, jobs, repaired=()):
    """Report elapsed time separately from an individual workflow_run verdict."""
    rows = sorted((x for x in runs if x.get('head_branch')=='main' and x['path']==CLASS),
                  key=lambda x:x['updated_at'],reverse=True)
    regular = next((x for x in rows if x['id'] in repaired or (x['conclusion']=='success'
                    and ordinary(*jobs(x).get('classify',[None,{}])))),None)
    natural = next((x for x in rows if x['event']=='schedule'),None)
    def describe(row):
        return {k:row[k] for k in ('id','event','created_at','updated_at','conclusion')} if row else None
    return {'checkedAt':now.isoformat(),'lastRegular':describe(regular),'lastSchedule':describe(natural),
            'inactiveMinutes':int((now-dt.datetime.fromisoformat(regular['updated_at'])).total_seconds()//60) if regular else None,
            'inFlight':[x['id'] for x in rows if x['status']!='completed']}


def evaluate(now, runs, jobs, gate, checkpoint, repaired=()):
    """Match each eligible parent independently. No use of monitor time for the 55 min gate."""
    def stamp(row,key):
        return dt.datetime.fromisoformat(row[key])
    rows = [r for r in runs if r.get('head_branch') == 'main']
    sources = [r for r in rows if r['path']==SOURCE and r['event'] in ('schedule','workflow_dispatch')
               and r['conclusion']=='success' and RECEIPT_GRACE <= now-stamp(r,'updated_at') < STALE]
    classes = sorted((r for r in rows if r['path']==CLASS), key=lambda r:r['created_at'],reverse=True)

    def assess(parent, evidence):
        finished = stamp(parent,'updated_at')
        later = [r for r in classes if stamp(r,'created_at')>=finished]
        for run in later:
            if run['id'] in repaired or (run['conclusion']=='success' and ordinary(*jobs(run).get('classify',[None,{}]))):
                evidence['classification'] = run['id']
                return 'ran'
        if any(r['status']!='completed' for r in classes):
            return 'waiting'
        if any(r['conclusion'] in ('failure','timed_out')
               and not recovery.delivery_only(jobs(r)) for r in later):
            return 'failed'  # the normal run-failure alarm owns this incident
        unknown = False
        for run in later:
            if run['event']!='workflow_run' or run['conclusion']!='success':
                continue
            result = jobs(run)
            if result.get('eligibility',[None])[0]!='success':
                continue
            try:
                proof = gate(run)
            except (KeyError,ValueError,TypeError,OSError,subprocess.SubprocessError):
                unknown = True
                continue
            if proof['parent']!=parent['id'] or proof['due'] is None:
                continue
            evidence.update(gate=run['id'], due=proof['due'])
            if not proof['due']:
                return 'not_due'
            if result.get('classify',[None])[0] is None:
                return 'unconfirmed'
            return 'missing'

        if unknown:
            return 'unconfirmed'

        # No matching workflow_run. Replay profile_batch.after_source at the
        # source completion, never against today's tip or a later unrelated run.
        cutoff = finished-CLOUD_COOLDOWN
        if any(r['conclusion']=='failure' and cutoff<stamp(r,'created_at')
               and stamp(r,'updated_at')<=finished for r in classes):
            return 'failure_cooldown'
        saved = checkpoint(parent)
        if saved>finished:
            raise ValueError('checkpoint newer than source')
        evidence['checkpoint'] = saved.isoformat()
        return 'recent_checkpoint' if saved>cutoff else 'missing'

    output = []
    for parent in sorted(sources,key=lambda r:r['updated_at'],reverse=True):
        evidence = {'source':parent['id'],'finished':parent['updated_at']}
        try:
            evidence['state'] = assess(parent,evidence)
        except (KeyError,ValueError,TypeError,OSError,subprocess.SubprocessError):
            evidence['state'] = 'unconfirmed'
        output.append(evidence)
    return output


def issues(rows):
    for state, name in [('missing','来源整理后分类未续跑'),('unconfirmed','来源分类联动回执待核')]:
        for row in rows:
            if row['state']==state:
                return {name:row['source']}
    return {}
