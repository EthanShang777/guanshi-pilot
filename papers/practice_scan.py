"""Append attributable work, never opinions about the person or their plans."""
from .weekly import TODAY,write_json
from .lookup import search,LOG
from .publish import catalog
from .practice import UPDATES,validate,source
from .edition import require
from pathlib import Path
from datetime import timedelta,date
import json,sys,os,subprocess,re

LOOK="""寻找该署名作者过去180天可核对的一项新技术工作，优先具体代码贡献、主持项目、本人发布的研究进展或开放试用。核对同一作者、论文或机构和研究主题，不凭姓名匹配。只用清单外的一手来源，须有准确事件日。允许 github.com 的项目或合并请求、arxiv.org/abs/、学校、机构、个人学术主页、LinkedIn 或 X 的本人原帖。禁止职业推断、私人信息、创业判断和未经证实的个人归功。仅列团队成果时用项目关联。代码贡献必须有具体代码归属。公开动态仅原帖，不收录点赞、评论、转发。输出 {"kind":"代码贡献 或 项目组织 或 项目发布 或 研究成果 或 公开动态 或 项目关联","project":"短项目名","fact":"一句中文事实，含具体贡献及边界，80字内","date":"YYYY-MM-DD","url":"不含参数的原始来源"}。找不到返回 {}。"""
CHECK="""另行检索并实际核实 claim.url。仅当同一作者、事件日期、类别、具体贡献在该页有直接依据，且未将团队工作归给个人时才通过。社媒必须为本人原帖。不能排除同名必拒。输出 {"verified":true,"url":"查实的原始出处","date":"原事件日","kind":"原类别"}，否则 {}。"""


def investigate(p,w):
    prev=p.get('practice',[])
    context=dict(name=p['name'],paper=w['title'],company=w['company'],topic=p['area'],
                 professional=p.get('profile',{}).get('url'),today=str(TODAY),known=[v['url'] for v in prev])
    row=search(LOOK,context,source)
    if not row:
        return
    row.update(work=p['work'],name=p['name'])
    validate(row,TODAY,True)
    require((TODAY-date.fromisoformat(row['date'])).days<=180,'stale')
    require(row['url'] not in context['known'] and row['url']!=w['source'],'already known')
    verify=search(CHECK,dict(context,claim=row),source)
    require(verify.get('verified') is True and all(row[k]==verify.get(k) for k in ('url','date','kind')),'not confirmed')
    return row


def merged(p,repo,login):
    require(re.fullmatch(r'[a-zA-Z0-9-]+',login) and re.fullmatch(r'[\w.-]+/[\w.-]+',repo,re.ASCII),'invalid origin')
    data=subprocess.check_output(['gh','search','prs','--repo',repo,'--author',login,'--merged',
        '--sort','created','--limit','6','--json','url,author,createdAt'],timeout=45,
        env={'PATH':os.environ['PATH'],'GH_TOKEN':os.environ['GH_TOKEN']})
    for pr in json.loads(data):
        stamp=pr['createdAt'][:10]
        if pr['author']['login']!=login or (TODAY-date.fromisoformat(stamp)).days>90:
            continue
        url=pr['url']
        require(re.fullmatch('https://github.com/'+re.escape(repo)+r'/pull/\d+',url),'different project')
        yield dict(name=p['name'],work=p['work'],url=url,project=repo.split('/')[1],kind='项目发布',date=stamp,
                   fact=f"{login} 在该日提交的改动已合并，具体内容与共同贡献者见项目原始记录。")


def run(folder,preview):
    cat=catalog()
    works={w['id']:w for w in cat['works']}
    roster=[p for p in cat['people'] if not any((p.get(k) or {}).get('status')=='founded' for k in ('profile','prior'))]
    known={(p['work'],p['name'],r['url'].rstrip('/')) for p in roster for r in p.get('practice',[])}
    old=json.loads(UPDATES.read_text()) if UPDATES.exists() else []
    additions=[]
    report=[]
    def add(r):
        validate(r,TODAY,True)
        key=r['work'],r['name'],r['url'].rstrip('/')
        if key not in known:
            additions.append(r)
            known.add(key)
    # Only verified user/project links. Search output is never handed to the GitHub CLI.
    for p in roster:
        for account,repo in {('moe','Chenggang Zhao'):[('LyricZhao','deepseek-ai/DeepGEMM'),('LyricZhao','deepseek-ai/DeepEP')],
                             ('moe','Chengqi Deng'):[('KinglittleQ','facebookresearch/faiss')]}.get((p['work'],p['name']),[]):
            try:
                rows=list(merged(p,repo,account))
                for r in rows:add(r)
                report.append(dict(project=repo,matched=len(rows)))
            except (OSError,ValueError,TypeError,KeyError,subprocess.SubprocessError) as exc:
                report.append(dict(project=repo,held=type(exc).__name__))
    # Rotate even if a source is consistently unavailable. New bylines get one reserved slot.
    group=sorted(roster,key=lambda p:(p['work'],p['position']))
    offset=(TODAY.toordinal()//7*3)%max(1,len(group))
    group=group[offset:]+group[:offset]
    new=[p for p in roster if not p.get('practice') and works[p['work']].get('frames')
         and (TODAY-date.fromisoformat(works[p['work']]['date'])).days<=14]
    if new:
        group.remove(new[0])
        group.insert(0,new[0])
    for p in group[:2 if preview else 4]:
        result=dict(work=p['work'],name=p['name'])
        report.append(result)
        try:
            row=investigate(p,works[p['work']])
            if row:add(row)
            result['state']='verified' if row else 'no verified update'
        except (ValueError,KeyError,TypeError,IndexError,AttributeError,OSError) as exc:
            result['state']='held'
            result['reason']=str(exc)[:60] if type(exc)==ValueError else type(exc).__name__
    write_json(folder/'checks.json',dict(checks=report,added=len(additions),usage=LOG))
    if additions:
        write_json(folder/'practice-updates.json',old+additions)
    print('Checks',len(report),'new evidence',len(additions),'model calls',len(LOG))
    if roster and not LOG:
        raise RuntimeError('search unavailable')


if __name__=='__main__':
    run(Path(sys.argv[1]),sys.argv[2]=='preview')
