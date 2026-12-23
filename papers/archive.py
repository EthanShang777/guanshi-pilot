"""A compact Chinese catalogue with links to the publisher. No copies of third-party PDFs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from urllib.parse import urlsplit
from pathlib import Path
import json,re,sys
from .edition import ROOT,text,require
from .report_sources import collect,safe,HOST,SENSITIVE
from .weekly import ask,write_json,LOG,TODAY

DEST=ROOT/'archive.json'
TOPICS=('经济与就业','教育与社会','企业与产品','模型与评测','安全与治理','科学与工程','可解释性','具身智能','系统卡')
TASK="""为研究目录编写简体中文题名和原创阅读导引。按每条资料中的 i 返回 {"rows":[{"i":0,"zh":"完整准确的中文标题","topic":"经济与就业","kind":"研究报告","guide":"两至三句中文，交代对象与问题、公开信息支持的观察、读者应该核对的范围或限制。"}]}。不得遗漏或调整 i。只依据该条英文题名和片段，不使用外部事实，不复制原句，不添加数字或想象结论。没有片段时只描述标题研究范围与读者应核对的问题。禁止输出危险操作。题名至多70字，保留模型名、年份、系列等限定。guide 约65至130字，具体简洁，不以本报告、本文开头。不引导外部操作，不写套话或网址。不要使用冒号和分号。topic 仅取经济与就业、教育与社会、企业与产品、模型与评测、安全与治理、科学与工程、可解释性、具身智能。kind 仅取研究报告、技术文章、研究论文、数据发布。原文为工作论文或学术论文时选研究论文，通告和产品技术说明选技术文章。"""


def validate(r):
    require(set(r)=={'company','url','title','date','modified','updated','pdf','zh','topic','kind','guide'},'archive fields')
    require(safe(r['url']) and urlsplit(r['url']).netloc in HOST[r['company']],'source')
    require(not r['pdf'] or (safe(r['pdf']) and urlsplit(r['pdf']).netloc in {'www-cdn.anthropic.com','assets.claude.com','cdn.openai.com','arxiv.org','www.anthropic.com','openai.com','deepmind.google','research.nvidia.com','www.figure.ai'}),'document')
    require(r['topic'] in TOPICS and r['kind'] in ('研究报告','技术文章','研究论文','数据发布','系统卡'),'classification')
    require(type(r['updated'])==bool,'date kind')
    date.fromisoformat(r['date']+('-01' if len(r['date'])==7 else ''))
    if r['modified']:date.fromisoformat(r['modified'])
    for k,size in [('zh',125),('guide',290),('title',305)]:
        text(r[k],size)
    require(re.search('[一-龥]',r['zh']) and re.search('[一-龥]',r['guide']),'missing translation')


def read_archive(path=DEST):
    rows=json.loads(path.read_bytes()) if path.exists() else []
    for r in rows:validate(r)
    require(len(rows)==len({r['url'] for r in rows}),'duplicate archive entry')
    return rows


def record(r,details):
    d={k:r[k] for k in ('company','title','url','date','modified','pdf')}
    if d['pdf'] and urlsplit(d['pdf']).netloc in {'storage.googleapis.com','cdn.sanity.io','anthropic.com'}:d['pdf']=''
    d.update(updated=r.get('updated',False),**{k:details[k] for k in ('topic','zh','kind','guide')})
    if r['company']=='OpenAI' and 'system card' in r['title'].lower():
        d.update(kind='系统卡',topic='系统卡')
    validate(d)
    return d


def translate(rows):
    raw=ask(TASK,[dict(i=i,title=r['title'],context=r['context'],publisher=r['company']) for i,r in enumerate(rows)],6400)
    result={}
    for obj in raw['rows']:
        i=obj['i']
        if type(i)==int and 0<=i<len(rows):
            try:result[i]=record(rows[i],obj)
            except (KeyError,TypeError,ValueError):pass
    return list(result.values())


def run(folder,inbox,backfill):
    existing={r['url']:r for r in read_archive()}
    incoming,stats=collect(existing,inbox,288 if backfill else 24)
    result=[]
    todo=[]
    for r in incoming:
        if r.get('card'):
            result.append(record(r,dict(topic='系统卡',kind='系统卡',zh=r['title'].replace(' and ',' 与 ')+' 系统卡',
                guide='核对模型能力、风险评估与部署条件时，先确认版本和发布日期，再与上一代同口径的评测结果比较。系统卡记录发布时的评估，后续更新可能影响表现。')))
        else:todo.append(r)
    missed=[]
    def process(batch):
        try:
            return translate(batch)
        except (ValueError,KeyError,TypeError,RuntimeError,OSError) as exc:
            print('Batch held',type(exc).__name__,str(exc)[:110],flush=True)
            return []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for batch in pool.map(process,[todo[i:i+12] for i in range(0,len(todo),12)]):
            result.extend(batch)
    known={r['url'] for r in result}
    missed=[r for r in todo if r['url'] not in known]
    for i in range(0,len(missed),8):
        if len(LOG['usage'])>=24:break
        result.extend(process(missed[i:i+8]))
    stats.update(added=len(result),usage=LOG['usage'],held=sorted({r['url'] for r in todo}-{r['url'] for r in result}))
    write_json(folder/'checks.json',stats)
    print('Reports',stats['expected'],'read',stats['read'],'ready',len(result),'failures',len(stats['failures']),'held',len(stats['held']),flush=True)
    if stats['missing']:print('::warning::One or more supplementary feeds unavailable')
    if stats['pending'] and not result:raise RuntimeError('no verified entries')
    if not result:return
    existing.update({r['url']:r for r in result})
    write_json(folder/'archive.json',sorted(existing.values(),key=lambda r:(r['date'],r['url']),reverse=True))
    if stats['failures'] or stats['held']:print('::warning::Some sources will retry next time')


if __name__=='__main__':
    run(Path(sys.argv[1]),json.loads(Path(sys.argv[2]).read_bytes()),sys.argv[3]=='backfill')
