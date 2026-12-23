"""Name-only public search. The batch interface never reads website labels or published profiles."""
import json,re,time,subprocess,sys,html
from pathlib import Path
from urllib.parse import urlsplit,parse_qs,quote
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from hashlib import sha256

ENGINES={'ddg':'https://html.duckduckgo.com/html/?q=','so':'https://www.so.com/s?q=','sogou':'https://www.sogou.com/web?query='}
ENGINES.update(clearbit='https://autocomplete.clearbit.com/v1/companies/suggest?query=',
               yahoo='https://search.yahoo.com/search?p=',bing='https://www.bing.com/search?q=',
               baidu='https://www.baidu.com/s?wd=',brave='https://search.brave.com/search?q=',
               naver='https://search.naver.com/search.naver?query=',
               google='https://www.google.com/search?q=',
               japan='https://search.yahoo.co.jp/search?p=',
               yandex='https://yandex.com/search/?text=',
               toutiao='https://so.toutiao.com/search?keyword=',
               mojeek='https://www.mojeek.com/search?q=')

def outbound(engine,attrs):
    from urllib.parse import unquote
    import base64
    link=attrs.get('href') or ''
    if engine in ('naver','japan','google','yandex','toutiao'):
        try:
            if engine=='google' and link.startswith('/url?'):
                link=parse_qs(urlsplit(link).query).get('q',[''])[0]
            if engine=='toutiao':
                link=attrs.get('data-url') or link
                if 'url=' in link:
                    link=parse_qs(urlsplit(link).query).get('url',[''])[0]
            if link.startswith(('https://','http://')) and not re.search(r'naver|yahoo|google|yandex|toutiao|bytedance|gstatic|line\.me|lycorp|daum\.net|nid\.cc',urlsplit(link).hostname or ''):
                return link
        except ValueError:pass
        return ''
    if engine=='baidu':
        return attrs.get('mu') or ''
    if engine=='yahoo':
        m=re.search('/RU=([^/]+)/RK=',link)
        return unquote(m[1]) if m else ''
    if engine=='bing' and '/ck/a?' in link:
        try:
            u=parse_qs(urlsplit(link).query)['u'][0]
            if u.startswith('a1'):
                return base64.urlsafe_b64decode(u[2:]+'===').decode()
        except (ValueError,KeyError,IndexError):pass
    if engine in ('mojeek','bing','brave') and link.startswith('https://'):
        try:
            if (urlsplit(link).hostname or '').split('.')[-2:] not in (['bing','com'],['brave','com'],['mojeek','com'],['microsoft','com'],['msn','com']):
                return link
        except ValueError:pass
    return ''

class Results(HTMLParser):
    def __init__(self,engine):
        super().__init__()
        self.engine=engine
        self.rows=[]
    def handle_starttag(self,t,a):
        a=dict(a)
        link=outbound(self.engine,a) if t=='a' or self.engine=='baidu' else ''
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
    if engine=='japan-legal':return '"'+legal.removesuffix('连续')+'"'
    if engine in ('naver','google','japan','bing','yandex','toutiao'):
        return '"'+query(row,'clearbit')+'"'
    if engine=='clearbit':
        return re.sub(r'(?i)[, ]+(inc\.?|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab|b\.v\.)$','',name).strip()
    if engine=='so-legal':
        return (legal.removesuffix('连续')+' 官方网站' if re.search('[一-龥]',legal) else '"'+legal+'"')
    if re.search('[一-龥]',legal):
        return (name if engine=='so' else legal.removesuffix('连续'))+' 官网'
    return re.sub(r'(?i)[, ]+(inc\.?|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab)$','',name).strip()+' official website'
def search(name,engine):
    q=query(name,engine)
    engine=engine.split('-')[0]
    u=ENGINES[engine]+quote(q)
    return fetch(q,engine,u)

def fetch(q,engine,u,redirected=False):
    r=subprocess.run(['curl','-q','--silent','--show-error','--proto','=https','-A','Guanshi-ProductResearch/1.0','--max-time','10','--max-filesize','1500000','--compressed','-w','\n%header{retry-after}\n%{redirect_url}\n%{http_code}',u],capture_output=True,timeout=14)
    b,_,status=r.stdout.rpartition(b'\n')
    b,_,redirect=b.rpartition(b'\n')
    b,_,retry=b.rpartition(b'\n')
    if status!=b'200':
        detail=''
        if redirect:
            try:
                u=urlsplit(redirect.decode('utf8','replace'))
                if (not redirected and engine=='so' and u.scheme=='https' and u.netloc=='www.so.com'
                        and u.path=='/s' and parse_qs(u.query).get('q')==[q] and not re.search('captcha|verify|challenge',u.query,re.I)):
                    return fetch(q,engine,u.geturl(),True)
                detail=(u.hostname or '')+re.sub('[^a-zA-Z/._-]','',u.path)[:35]
            except ValueError:pass
        return dict(query=q,status=status.decode(),pages=[],redirect=detail,retry=retry.decode('ascii','replace').strip())
    parser=Results(engine)
    s=b.decode('utf-8','replace')
    if re.search('anomaly-modal|<title>[^<]*(captcha|人机验证|安全验证|访问验证|unusual traffic)',s,re.I):
        return dict(query=q,status='challenge',pages=[])
    if engine=='clearbit':
        for v in json.loads(s):
            if isinstance(v,dict) and re.fullmatch('[a-z0-9.-]+',v.get('domain') or ''):
                parser.rows.append([v.get('name') or '', 'https://'+v['domain']+'/', '', []])
    else:parser.feed(s)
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
                if failures>=5 or result['status'] in ('403','429','202','challenge','302'):break
                time.sleep(max(0,1.2-(time.monotonic()-start)))
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(lane,engines or ('japan','naver','so')))
if __name__=='__main__':
    collect(json.loads(Path(sys.argv[1]).read_bytes()),Path(sys.argv[2]),sys.argv[3:] or None)
