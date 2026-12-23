"""Deterministic candidate generation. Search prominence alone never verifies ownership."""
import re,json,sys
from collections import defaultdict,Counter
from pathlib import Path
from urllib.parse import urlsplit
from site_probe import norm,short
from website_index import host
DENY=re.compile(r'(^|\.)(gov\.(cn|uk|hk)|com\.gov|bing\.com|shuidi(dp)?\.cn|qcc\.(com|cn)|qichacha\.\w+|qichamao\.com|tianyancha\.com|liepin\.com|zhipin\.com|qixin\.com|qibook\.com|qiyeku\.com|investing\.com|c114\.com\.cn|51job\.com|baidu\.com|douyin\.com|pitchbook\.com|youtube\.com|linkedin\.com|facebook\.com|ipqwery\.com|crunchbase\.com|sina\.(com\.cn|cn)|zhaopin\.com|itjuzi\.com|pedaily\.cn|36kr\.com|qq\.com|sohu\.com|163\.com|thepaper\.cn|zhihu\.com|eastmoney\.com|stockstar\.com|stcn\.com|cninfo\.com\.cn|chinaventure\.com\.cn|xueqiu\.com|bilibili\.com|x\.com|prnewswire\.com|wikipedia\.org|bizprofile\.net|globenewswire\.com|dnb\.com|bloomberg\.com|reuters\.com|zoominfo\.com|dealroom\.co|patents\.google\.com|yahoo\.com|innohere\.com|zhang[t]?ongshe\.com|tracxn\.com|jiemian\.com|chinamoney\.com\.cn|vbdata\.cn|nbd\.com\.cn|techcrunch\.com|caixin\.com|chinastarmarket\.cn|p5w\.net|cls\.cn|hkexnews\.hk|ifeng\.com|prnasia\.com|businesswire\.com|google\.com|cnyes\.com|10jqka\.com\.cn|qccdata\.com|11467\.com|bosszhipin\.com|indeed\.com|xinpianchang\.com|lagou\.com|koocool\.cn|mofcom\.gov\.cn|ic\.net\.cn)$|(^|\.)(360\.com|360\.cn|leshanvc\.(com|net)|jobui\.com|jobs\.com|leshanvc\.cn|qiyecha\.com|wanzhi\.com|pitchhub\.cn|qichamao\.com|github\.io|wechat\.com|so\.com|chinaz\.com|investor\.com|aastocks\.com|ycombinator\.com|businessinsider\.com|taibo\.cn|yiou\.com|huxiu\.com|leju\.com|ailookme\.com|itjuzi\.cn|youtube\.com|tmtpost\.com|drugtimes\.cn|marketwatch\.com|sse\.com\.cn|jusfoun\.com|sec\.gov|trellis\.law|gov\.cn|edu\.cn|justia\.com|gov\.uk|shuidi\.cn|x-mol\.com|pedaily\.cn|36kr\.com|tracxn\.com|theorg\.com|qccdata\.com|deallab\.info|linkedin\.cn|encyclopedia\.com|techweb\.com\.cn|finance\.com|opencorporates\.com|rocketreach\.co|signalhire\.com|cbinsights\.com|glassdoor\.com|wallstreetcn\.com|dzen\.ru|wikipedia\.com|facebook\.com|instagram\.com|reddit\.com|pharnexcloud\.com|qixin\.com|investor\.org\.cn|cnblogs\.com|tiktok\.com|xiaohongshu\.com|kanzhun\.com|aiqicha\.com|techcrunch\.com|jiqizhixin\.com|jusbrasil\.com\.br|newswire\.com|bloomberg\.com|prtimes\.jp|prnewswire\.com|jiemian\.com|pharmcube\.com|startupstash\.com|zoominfo\.com|indiatimes\.com|youtube\.com|amazon\.com|wipo\.int|indeed\.com|dealroom\.co|leadiq\.com|c114\.com\.cn|ai-bot\.cn|pdf\.dfcfw\.com|justraised\.io|cruiter\.com|researchgate\.net|yourstory\.com|bloomberg\.com|liepin\.com|medium\.com|crunchbase\.com|qimingpian\.cn|qcc\.com|github\.com|trustpilot\.com|techinasia\.com|employbridge\.com|hoovers\.com|crunchbase\.com|southcn\.com|caixin\.com|sznews\.com|qianzhan\.com|36kr\.jp|news\.cn|people\.com\.cn|naukri\.com|makepolo\.com|wikipedia\.org|crunchbase\.cn|aijichang\.com|chinabrands\.com|upjianli\.com)$')
def domain(url):
    try:
        h=urlsplit(url).hostname or ''
        if not host('https://'+h+'/') or DENY.search(h) or h.startswith(('jobs.','finance.','news.','ir.','investor.','support.','docs.','blog.','stock.','mail.','search.','ipo.','companies.','m.','data.','app.','pdf.','api.')):return ''
        return h
    except ValueError:return ''
def sources(root):
    for f in sorted(root.glob('*.jsonl')):
        if f.stem.startswith('web'):tag=f.stem
        else:tag=f.stem
        yield tag,{x['id']:x for x in map(json.loads,f.read_text().splitlines())}
def paths(u):
    try:return urlsplit(u).path.lower()
    except ValueError:return ''
def mentions(body):
    return re.findall(r'(?:网址|网站|官网|官方网址|官网地址|website|visit|homepage|official site)[:：\s]*(?:https?://)?([a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)*\.[a-zA-Z]{2,20})(?![.a-zA-Z0-9-])',body,re.I)
def events(row,pages):
    for i,(title,url,body,refs) in enumerate(pages):
        for h in dict.fromkeys([*refs,*mentions(body)]):
            if h:=domain('https://'+h+'/'):
                yield h,i,'field',title,body
        h=domain(url)
        p=paths(url)
        if h:
            typ='home' if p in ('','/') or re.fullmatch('/(zh|en|index|cn|home|zh-cn|index\\.html)/?',p) else 'about' if re.search('about|contact|privacy|terms|legal|intro|company|our-team',p) else 'page'
            yield h,i,typ,title,body
def independent_issuers(name,results,target):
    """Corroborate a short Chinese name using independent public publications.
    Return only a digest for comparison with the publisher's declared identity.
    """
    from hashlib import sha256
    from unicodedata import normalize
    if not re.fullmatch('[一-龥]{4,12}',name):return []
    sources=defaultdict(set)
    for url,text in results:
        try:h=(urlsplit(url).hostname or '').removeprefix('www.')
        except ValueError:continue
        if (not h or '.' not in h or h==target or h.endswith('.'+target) or target.endswith('.'+h)
                or re.search(r'qcc\.|qichacha|tianyancha|github\.io|^localhost',h)):continue
        # Do not count mirrors on the same site as separate publishers.
        pub='.'.join(h.split('.')[-(3 if h.endswith(('.com.cn','.gov.cn','.org.cn','.net.cn')) else 2):])
        text=normalize('NFKC',text)
        for match in re.finditer(r'(?<![一-龥])([一-龥()]{0,6}'+name+r'[一-龥()]{0,14}?(?:有限公司|股份公司|有限责任公司))',text):
            sources[norm(match[1])].add(pub)
    strong=[v for v,refs in sources.items() if len(refs)>=2]
    return [sha256(strong[0].encode()).hexdigest()] if len(strong)==1 else []

def rank(names,channels):
    evidence=defaultdict(list)
    refs=defaultdict(set)
    seen=defaultdict(lambda:defaultdict(list))
    for tag,records in channels:
        for k,v in records.items():
            if k not in names:continue
            if names[k]['legal'].removesuffix('连续')==names[k]['name']:
                evidence[k].extend((url,title+' '+body) for title,url,body,_ in v['pages'])
            for h,i,typ,title,body in events(names[k],v['pages']):
                d=h.removeprefix('www.')
                refs[d].add(k);seen[k][d].append((h,i,typ,title,body,tag))
    result={}
    for k,row in names.items():
        n,a=norm(short(row['name'])),norm(row['legal'])
        scores=[]
        for d,hits in seen[k].items():
            if len(refs[d])>=4:continue
            label=norm(d.split('.')[0])
            lex=bool(len(n)>=3 and n.isascii() and (n==label or (len(n)>=5 and (n in label or (len(label)>=4 and n.startswith(label))))))
            brand=any(n in norm(x[3]) for x in hits)
            full=any(a in norm(x[3]+x[4]) for x in hits)
            field=any(x[2]=='field' for x in hits)
            root=any(x[2]=='home' for x in hits)
            about=any(x[2]=='about' for x in hits)
            votes=len(set(x[5] for x in hits))
            best=min(x[1] for x in hits)
            conf=5*lex+3*brand+3*full+6*field+6*root+2*about+2*(votes-1)+max(0,4-best)
            if not (root or about or field or lex):conf-=6
            if not root and not about and not field and not lex and re.search('新闻|融资|投资|招聘|百科|工商|简介|完成|轮次|raises|funding',hits[0][3],re.I):conf-=6
            h=Counter([x[0] for x in hits]).most_common(1)[0][0]
            scores.append(dict(host=h,score=conf,brand=brand,full=full,lex=lex,root=root,about=about,field=field,votes=votes))
            if evidence[k]:
                join=independent_issuers(row['name'],evidence[k],d)
                if join:scores[-1]['corroborated']=join
        result[k]=sorted(scores,key=lambda x:(-x['score'],x['host']))[:5]
    return result

if __name__=='__main__':
    d=Path(sys.argv[1])
    tag=sys.argv[2]
    n=json.loads((d/'names.json').read_bytes())
    channels=[(t,c) for t,c in sources(d/'local') if len(sys.argv)<4 or re.fullmatch(sys.argv[3],t)]
    result=rank(n,channels)
    hosts={k:[a['host'] for a in r[:3] if a['score']>=6] for k,r in result.items()}
    print(tag,len(n),sum(bool(r) for r in hosts.values()),sum(map(len,hosts.values())))
    (d/(tag+'-rank.json')).write_text(json.dumps(result))
    (d/(tag+'-hosts.json')).write_text(json.dumps(hosts))
