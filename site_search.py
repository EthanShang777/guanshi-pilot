"""Name-only public search. The batch interface never reads website labels or published profiles."""
import json,re,time,subprocess,sys,html
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,quote
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from hashlib import sha256

ENGINES={'ddg':'https://html.duckduckgo.com/html/?q=','so':'https://www.so.com/s?q=','sogou':'https://www.sogou.com/web?query='}
class Results(HTMLParser):
    def __init__(self,engine):
        super().__init__()
        self.engine=engine
        self.rows=[]
    def handle_starttag(self,t,a):
        a=dict(a)
        link=''
        if self.engine=='ddg' and t=='a' and 'result__a' in (a.get('class') or '').split():
            try:
                s=urlsplit(a.get('href') or '')
                if s.hostname in ('duckduckgo.com','www.duckduckgo.com') and s.path=='/l/':
                    link=parse_qs(s.query).get('uddg',[''])[0]
                else:link=s.geturl()
            except ValueError:return
        if self.engine=='so' and t=='a' and a.get('data-mdurl') and 'data-home' not in a:
            link=a.get('data-mdurl')
        if self.engine=='sogou':
            link=a.get('linkurl') or (a.get('data-url') if a.get('data-rank') else None) or (a.get('href') if 'titleLink' in (a.get('class') or '') else None)
        if link and link.startswith(('http://','https://')) and not re.search('qcc[.]|qichacha|tianyancha',link,re.I):
            if not any(x[1]==link for x in self.rows):
                self.rows.append(['',link,'',[]])
    def handle_data(self,s):
        if self.rows and s.strip() and len(self.rows[-1][2])<550 and len(s)<900:
            r=self.rows[-1]
            if not r[0]:r[0]=s.strip()[:120]
            r[2]+=s.strip()[:480]
def query(row,engine):
    name=row['name']
    legal=row['legal'] or name
    if engine=='so-legal':
        return (legal.removesuffix('连续')+' 官方网站' if re.search('[一-龥]',legal) else '"'+legal+'"')
    if re.search('[一-龥]',legal):
        return (name if engine=='so' else legal.removesuffix('连续'))+' 官网'
    return re.sub(r'(?i)[, ]+(inc\.?|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab)$','',name).strip()+' official website'
def search(name,engine):
    q=query(name,engine)
    engine=engine.split('-')[0]
    u=ENGINES[engine]+quote(q)
    r=subprocess.run(['curl','-q','--silent','--show-error','--proto','=https','-A','Guanshi-ProductResearch/1.0','--max-time','10','--max-filesize','1500000','--compressed','-w','\n%{http_code}',u],capture_output=True,timeout=14)
    b,_,status=r.stdout.rpartition(b'\n')
    if status!=b'200':return dict(query=q,status=status.decode(),pages=[])
    parser=Results(engine)
    s=b.decode('utf-8','replace')
    if 'anomaly-modal' not in s:parser.feed(s)
    return dict(query=q,status='ok' if parser.rows else 'empty',pages=parser.rows[:12])
def collect(names,folder,engines=None):
    folder.mkdir(exist_ok=True,parents=True)
    def lane(engine):
        path=folder/(engine+'.jsonl')
        done={json.loads(line)['id'] for line in path.read_text().splitlines()} if path.exists() else set()
        failures=0
        with path.open('a') as fp:
            for k,row in names.items():
                if k in done:continue
                start=time.monotonic()
                try:result=search(row,engine)
                except (subprocess.TimeoutExpired,OSError,ValueError):result=dict(status='error',pages=[])
                print(json.dumps(dict(result,id=k),ensure_ascii=False),file=fp,flush=True)
                failures=failures+1 if not result['pages'] else 0
                if failures>=5 or result['status'] in ('403','429','202'):break
                time.sleep(max(0,1.2-(time.monotonic()-start)))
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lane,engines or ENGINES))
if __name__=='__main__':
    collect(json.loads(Path(sys.argv[1]).read_bytes()),Path(sys.argv[2]),sys.argv[3:] or None)
