"""Manual, read-only refresh of the eight pre-workspace articles. Never promotes."""
from concurrent.futures import ThreadPoolExecutor
from .weekly import FOLDER, LOG, ask, write_json
from . import prompts
from .publish import catalog
from .depth import CHECKS, VERSION, digest, publishable
from .sources import full_source
from .edition import require, ROOT
import os,json
from hashlib import sha256

CLASSICS={'rt2':'2307.15818','transformer':'1706.03762','diffusion-policy':'2303.04137'}
FOCUS={
'oversight':'披露、察觉、异议、理解四个分母，选择偏差与猜测基线，设计有成本约束的监督实验。',
'helix':'从训练起点到入户盲评，任务内相关性、失败恢复、分布外和预算公平性。不能反推每户分布。',
'claude-rct':'随机分组、依从与交叉、回访、观测组偏差、启动和发表之间的时间窗，以及能区分机制的追踪。',
'moe':'组合容量、路由平衡、替代和屏蔽的反事实差别，等参数与等计算对照，计算和通信。',
'rt2':'动作词元、闭环、泛化类别、不同分母、附录 H 对照和限制，语义转移和动作技能分开。',
'diffusion-policy':'噪声预测为何不平均、滚动执行、架构、推理成本、不同成功定义及最佳检查点偏差。',
'transformer':'维度、缩放、掩码、位置编码、训练解码、路径长度与算量交叉、消融和训练代价，区分原文与后来的实现。',
'paper-6f16340ca6b081b4':'擦除和写入解耦，矩阵数值演算、可并行训练与状态容量、实际速度、消融与不确定性。'}
def one(w):
    key=w['id']
    log={'id':key,'version':VERSION,'reviews':[],'status':'held'}
    try:
        primary=w.get('preprint',{}).get('url')
        if key in CLASSICS:
            primary='https://arxiv.org/abs/'+CLASSICS[key]
            require(w['source']==primary,'classic source changed')
        body,pages=full_source(dict(url=w['source'],company=w['company']),primary)
        require(2400<len(body)<139000,'paper length '+str(len(body)))
        log.update(source_sha256=sha256(body.encode()).hexdigest(),length=len(body))
        data=dict(source=body,focus=FOCUS[key],original={k:v for k,v in w.items() if k not in ('references','pointers','lab','comparison','tables')})
        scene=(ROOT/'scenes.js').read_text()
        start="scenes['"+key+"']="
        data.update(existing=True,scene=(start+scene.split(start,1)[1].split("\n};",1)[0]+"\n};" if start in scene else "original.frames"))
        if os.environ.get('REVIEW_MODE')=='audit':
            clean=json.loads((ROOT/'revisions'/(key+'.json')).read_bytes())
            data['original'].pop('sections')
            if pages:
                data['source']='\n'.join(f'[PDF page {i}] '+t for i,t in enumerate(pages,1))
            audit=ask(prompts.REVIEW,dict(data,deep=clean),4200)
            log['reviews'].append(audit)
            if all(audit.get(k) is True for k in CHECKS) and audit.get('issues')==[]:
                log.update(status='passed',sha256=digest(clean))
            write_json(FOLDER/(key+'-review.json'),log)
            print(key,log['status'],flush=True)
            return log['status']=='passed'
        feedback=[]
        for turn in range(2):
            draft=ask(prompts.REBUILD,dict(data,fix=feedback),21000)['deep']
            write_json(FOLDER/(key+'-draft.json'),draft)
            try:
                clean=publishable(draft,body,pages)
            except (ValueError,KeyError,TypeError,AttributeError) as err:
                feedback=['结构或证据需要重做 '+str(err)[:160]]
                log.setdefault('repairs',[]).append(feedback)
                continue
            audit=ask(prompts.REVIEW,dict(data,deep=draft),3800)
            log['reviews'].append(audit)
            if all(audit.get(k) is True for k in CHECKS) and audit.get('issues')==[]:
                write_json(FOLDER/(key+'.json'),clean)
                log.update(status='passed',sha256=digest(clean))
                break
            feedback=audit.get('issues',[])
    except Exception as err:
        log.update(error=type(err).__name__+' '+str(err)[:140])
    print(key,log['status'],log.get('error',''),log.get('repairs',[]),flush=True)
    write_json(FOLDER/(key+'-review.json'),log)
    return log['status']=='passed'


if __name__=='__main__':
    FOLDER.mkdir(parents=True,exist_ok=True)
    keys=set(FOCUS) if os.environ.get('REBUILD_ID','all')=='all' else set(os.environ['REBUILD_ID'].split(','))
    require(keys<=FOCUS.keys(),'unknown article')
    todo=[w for w in catalog()['works'] if w['id'] in keys]
    require(len(todo)==len(keys),'work missing')
    with ThreadPoolExecutor(max_workers=3) as pool:
        results=list(pool.map(one,todo))
    write_json(FOLDER/'cost.json',LOG['usage'])
    print('Reviewed',sum(results),'of',len(todo))
    require(all(results),'some revisions held for editorial review')
