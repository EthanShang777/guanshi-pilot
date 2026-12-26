"""One automatic attempt per Beijing morning, including delayed schedule runs."""
from datetime import datetime,timedelta,timezone
import json,os,subprocess,sys

ZONE=timezone(timedelta(hours=8))
LABEL='Guanshi automatic daily'

def allowed(now,runs,own,mode,requested=''):
    today=now.date().isoformat()
    if now.hour<8 or requested and requested!=today:return False
    if mode=='wake' and (now.hour>=14 or now.hour==8 and now.minute<10):return False
    for r in runs:
        if str(r['id'])==own:continue
        if r['event']!='schedule' and not (r['event']=='workflow_dispatch' and r['display_title']==LABEL):continue
        created=datetime.fromisoformat(r['created_at']).astimezone(ZONE)
        if created.date()!=now.date() or created.hour<8:continue
        if r['status']=='completed' and r['conclusion'] not in ('skipped','cancelled'):return False
        if mode=='wake' and r['status']!='completed':return False
    return True

def main(mode):
    repo=os.environ['GITHUB_REPOSITORY']
    now=datetime.now(ZONE)
    day=now.date().isoformat()
    args=(now,[],os.environ['GITHUB_RUN_ID'],mode,os.getenv('REQUESTED_DAY',''))
    ok=allowed(*args)
    if ok:
        for event in ['schedule','workflow_dispatch']:
            path=f'repos/{repo}/actions/workflows/daily.yml/runs?event={event}&branch=main&created={day}&per_page=100'
            data=json.loads(subprocess.check_output(['gh','api',path]))
            if data['total_count']!=len(data['workflow_runs']):raise ValueError('Incomplete daily run history')
            args[1].extend(data['workflow_runs'])
        ok=allowed(*args)
    print('Automatic daily',day,mode,ok)
    if mode=='wake':
        if ok:subprocess.run(['gh','workflow','run','daily.yml','-R',repo,'--ref','main','-f','automatic_day='+day],check=True)
    else:
        with open(os.environ['GITHUB_OUTPUT'],'a') as out:print('proceed='+str(ok).lower(),file=out)
if __name__=='__main__':main(sys.argv[1])
