"""One short-lived run. Only the coordinator can reserve a dispatch."""
import base64,datetime as dt,hashlib,json,os,re,sys,tempfile,zlib
from pathlib import Path
import urllib.request
import watch,guard_pause,routine as monitor,thread_alert,support

def remote(action,**values):
    host=os.environ['WATCH_URL']
    if host!='https://guanshi-watch-coordinator.guanshi-pilot.workers.dev':
        raise ValueError('unexpected coordinator')
    body=dict(slot=os.environ['WATCH_SLOT'],run=os.environ['GITHUB_RUN_ID'],**values)
    req=urllib.request.Request(host+'/'+action,json.dumps(body).encode(),
        headers={'User-Agent':'Guanshi-Watch-Observer/1.0','Content-Type':'application/json','Authorization':'Bearer '+os.environ['WATCH_JOB_KEY']})
    class Direct(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):return None
    with urllib.request.build_opener(Direct()).open(req,timeout=30) as response:
        return json.load(response)

def encode(root):
    data={}
    for f in [root/'events.jsonl',*root.glob('*.lock'),*monitor.A.glob('*.json')]:
        if not f.is_file() or f.name=='process.lock':continue
        if f.name=='events.jsonl':
            value=f.read_text().splitlines()[-100:]
        elif re.fullmatch(r'repair-[a-f0-9]{64}[.]json',f.name):
            raw=f.read_bytes()
            if f.name!='repair-'+hashlib.sha256(raw).hexdigest()+'.json':
                raise ValueError('invalid proof')
            value=base64.b64encode(raw).decode()
        elif f.suffix=='.lock':
            value=f.read_text()
        else:
            value=json.loads(f.read_bytes())
        data[str(f.relative_to(root))]=value
    return base64.b64encode(zlib.compress(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode())).decode()

def restore(root,encoded):
    if encoded:
        values=json.loads(zlib.decompress(base64.b64decode(encoded)))
        for name,value in values.items():
            if name=='events.jsonl':
                (root/name).write_text(''.join(line+'\n' for line in value))
            elif re.fullmatch('[a-z0-9.-]+[.]lock',name):
                (root/name).write_text(value)
            elif re.fullmatch(r'alerts/repair-[a-f0-9]{64}[.]json',name):
                raw=base64.b64decode(value,validate=True)
                if name!='alerts/repair-'+hashlib.sha256(raw).hexdigest()+'.json':
                    raise ValueError('corrupt proof')
                (root/name).write_bytes(raw)
            elif re.fullmatch('alerts/[a-z0-9.-]+[.]json',name):
                monitor.save(root/name,value)
            else:raise ValueError('invalid receipt path')
    (root/'events.jsonl').touch(exist_ok=True)

def reserve(gh,post,enabled):
    def dispatch(*args):
        if args[0]=='api':return gh(*args)
        today=dt.datetime.now(watch.ZONE).date().isoformat()
        expected={'daily.yml':('-f','automatic_day='+today),support.PRE:('-f','enqueue=true'),
                  support.CLASS:(),support.SOURCE:()}
        name=args[2]
        if not enabled or args!=('workflow','run',name,'-R',watch.REPO,'--ref','main',*expected[name]):
            raise ValueError('blocked request')
        # The local ticket is already created by the original guard. Persist before POST.
        lease=post('reserve-run',workflow=name,data=encode(watch.ROOT))
        if not lease.get('allowed') or not lease.get('reservation'):raise ValueError('no permit')
        return gh(*args)
    return dispatch

def inspect(root,claim,post):
    watch.ROOT=monitor.R=root
    monitor.A=root/'alerts'
    monitor.A.mkdir()
    (root/'financing_check.py').write_bytes(Path(__file__).with_name('financing_check.py').read_bytes())
    restore(root,claim.get('data'))
    enabled=claim['mode']=='active' and os.getenv('WATCH_ARMED')=='true'
    guard_pause.permit=lambda:enabled
    watch.gh=reserve(watch.gh,post,enabled)
    state_path=monitor.A/'state.json'
    state=monitor.read(state_path) if state_path.exists() else {}
    state['guardMode']='active' if enabled else 'shadow'
    guard_failed=False
    now=monitor.now()
    if claim['guard']:
        try:watch.main(enabled)
        except SystemExit as status:
            if status.code!=1:raise
            guard_failed=True
    if claim['inspect']:
        try:
            state['health']=monitor.monitor(now,state)
            print(json.dumps({'dailyStatus':state.get('dailyStatus')},sort_keys=True))
            state['errors']=0
        except Exception as err:
            import traceback
            frames=[(Path(f.filename).name,f.lineno) for f in traceback.extract_tb(err.__traceback__)
                    if Path(f.filename).parent==Path(__file__).parent]
            print(json.dumps(dict(errorType=type(err).__name__,frames=frames[-4:])),flush=True)
            state['errors']=state.get('errors',0)+1
            if state['errors']>=2:
                state.setdefault('health',{})['巡检连续失败']=monitor.check_failure(err)
    if claim['inspect'] and state.get('health') is not None:
        monitor.notify(state,state['health'].copy())
    monitor.save(state_path,state)
    encoded=encode(root)
    result=post('finish',data=encoded,errors=state.get('errors',0),
                new=thread_alert.outbox,current=state.get('health',{}))
    if claim.get('slot','').startswith('verify-'):
        check=post('verify')
        if enabled or check.get('mode')!='shadow' or check.get('data')!=encoded or not result.get('ok'):
            raise ValueError('unconfirmed shadow checkpoint')
        print(json.dumps(dict(mode='shadow',run=os.getenv('GITHUB_RUN_ID'),latest=state.get('latest'),
            queueSize=(state.get('queue') or [None,None])[1],restore=bool(claim.get('data')),
            guardFailed=guard_failed,levelsRun=state.get('levelsRun'),
            financingRun=state.get('financingAudit',{}).get('run'),
            deferredRun=state.get('deferredRelease',{}).get('run'),
            notices=len(thread_alert.outbox),checkpointBytes=len(encoded),readback=True,
            error=state.get('errors',0)),sort_keys=True))
        if guard_failed or state.get('errors') or not state.get('latest'):raise RuntimeError('incomplete shadow read')
    return result
if __name__=='__main__':
    if os.environ.get('GITHUB_REPOSITORY')!=watch.REPO or os.environ.get('GITHUB_REF')!='refs/heads/main' or os.environ.get('GITHUB_RUN_ATTEMPT')!='1':
        sys.exit('invalid runner')
    claim=remote('claim')
    if not claim.get('allowed'):sys.exit('denied')
    if os.environ['WATCH_SLOT'].startswith('verify-') and claim.get('mode')!='shadow':sys.exit('not shadow')
    if claim.get('allowed'):
        with tempfile.TemporaryDirectory() as folder:
            inspect(Path(folder),claim,remote)
