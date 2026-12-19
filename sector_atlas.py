"""Sector explorer built from the same dated files as company profiles and funding search."""
from collections import defaultdict
from datetime import date
from hashlib import sha256
from pathlib import Path
import json
import re
import shutil

from investor_scope import OUT_OF_FINANCING, placement
from profile_subsectors import public_path, verified

THEME='embodied'
PARTS={'brain':'大脑','control':'小脑','world':'世界模型','body':'机器人本体','arm':'机械臂',
       'hand':'灵巧手','sensors':'感知与传感','parts':'零部件','compute':'计算平台','data':'数据与仿真','service':'部署与运营'}
PENDING='待细分'
# A functional layer is a projection onto products. It does not change the primary industry.
# Only product labels are used, never name substrings or the names of a portfolio's investors.
RULES={
 'brain':{
  '具身基础模型':'具身基础模型|具身智能模型|具身智能基础模型|具身智能基座模型|机器人控制基础模型|具身智能模型与机器人控制|仿人机器人及具身模型',
  '决策与规划':'具身决策|具身决策软件|机器人决策规划模型|机器人大脑|具身大脑|机器人任务规划',
  '机器人操作系统':'机器人运行系统|具身智能操作系统|人形机器人通用软件|机器人操作系统'},
 'world':{'世界与动作模型':'世界与动作模型|具身世界模型|具身智能世界模型|具身世界动作模型|空间世界模型与具身控制|机器人世界模型|物理世界模型'},
 'control':{
  '运动控制':'机器人运动控制|动作与控制软件|机器人小脑|运动控制算法|机器人运控|机器人全身控制|工业机器人与运动控制|机器人控制软件|低代码机器人控制软件',
  '控制系统':'机器人控制器|具身智能控制系统|小型机器人控制系统|机器人运动控制器|具身智能机器人控制系统|工业机器人智能控制|工业机器人与运动控制器|机器人关节与控制器|机器人驱动与控制',
  '移动与导航':'机器人空间感知与导航|移动机器人定位导航|机器人自主导航'},
 'body':{
  '工业工作站':'具身智能产线工作站|工业具身工作站',
  '人形机器人':'人形机器人|人形本体|仿生人形机器人|桌面人形机器人|通用人形机器人|消费级人形机器人|开源人形机器人|人形与商用服务机器人|人形与四足机器人|人形机器人与灵巧手|机器人灵巧手与人形机器人|机器人触觉传感与人形本体|仿人机器人及具身模型|康复与人形机器人|具身人形机器人',
  '足式与轮足':'四足机器人|足式机器人|轮足机器人|巡检四足机器人|人形与四足机器人|消费四足/具身本体|双足机器人',
  '移动操作':'移动操作机器人|移动协作机器人|移动作业机器人|双臂移动机器人',
  '通用及专用本体':'机器人本体|具身智能机器人|具身机器人|通用机器人|具身智能机器人整机|具身智能机器人研发|多形态具身机器人|通用具身智能机器人|机器人本体与系统研发|本体/具身全栈|家庭具身机器人|具身工业机器人|室外具身智能机器人|物流具身机器人|通用具身服务机器人|通用具身机器人|具身机器人与力传感器'},
 'arm':{'力控机械臂':'力控机械臂|自适应机械臂|机器人力控双臂','模块化机械臂':'个人机器人与模块化机械臂|模块化机械臂','协作机械臂':'协作机械臂|机器人协作臂|轻型协作机械臂',
        '工业与通用机械臂':'工业机械臂|六轴机械臂|机器人机械臂|机械臂|机械手臂|机器人手臂|工业机器人机械臂'},
 'hand':{'多指灵巧手':'灵巧手|机器人灵巧手|机器人灵巧手与执行器|机器人灵巧手与人形机器人|人形机器人与灵巧手|仿生灵巧手|多指灵巧手',
         '夹爪与末端工具':'末端执行器|机器人末端执行器|末端执行器与关节|机器人夹爪|机器人末端工具|食品工业机器人末端工具'},
 'sensors':{
  '触觉与力觉':'机器人触觉传感器|机器人力传感器|机器人触觉传感与人形本体|机器人柔性触觉传感器|机器人触觉传感|机器人触觉传感与灵巧操作|具身机器人与力传感器|机器人六维力传感器|机器人电子皮肤',
  '视觉与空间感知':'机器人视觉传感器|机器人视觉感知|机器人空间感知与导航|具身感知|机器人三维视觉|机器人视觉|工业视觉与具身智能'},
 'parts':{
  '关节与执行器':'机器人关节模组|具身智能机器人关节与执行器|关节与执行器|机器人关节|机器人执行器|工业机器人与关节模组|末端执行器与关节|电机/机器人执行器|机器人运动控制部件|机器人线性执行器|机器人电驱动关节执行器|机器人关节与控制器|机器人灵巧手与执行器|机器人减速器与关节模组|可变形机器人与机器人执行部件',
  '电机与传动':'机器人伺服驱动|机器人减速器与关节模组|机器人精密减速器|机器人减速器|机器人电机|机器人驱动与控制|机器人丝杠',
  '结构件与底盘':'机器人自动化设备与机械零部件|特种移动机器人底盘|机器人底盘|协作机器人组件|机器人结构件'},
 'compute':{'芯片与计算模组':'计算与控制硬件|具身计算芯片|机器人主控芯片|机器人芯片|具身智能芯片|机器人算力平台|智能驾驶与具身计算平台|机器人开源硬件'},
 'service':{'部署与租赁':'机器人部署与租赁|机器人运营与租赁|机器人资产运营平台'},
 'data':{'数据采集与管理':'数据采集与管理|机器人训练数据|具身智能数据|具身智能数据采集与训练|自动驾驶和具身数据服务|机器人数据采集|机器人遥操作与训练数据|具身数据|机器人数据平台',
         '仿真与合成数据':'仿真与合成数据|具身仿真训练数据|机器人仿真|工业机器人仿真调试|具身仿真',
         '训练与评测平台':'训练评测与开发平台|具身智能开发平台|具身机器人开发平台'},
}
LABELS=defaultdict(list)
for part,groups in RULES.items():
    for product,labels in groups.items():
        for raw in labels.split('|'):
            LABELS[raw].append((part,product))

# Public evidence for missing product fields. Bind only the specific known company ID.
# The stored public ledger and the names on its dated releases remain immutable.
PROOFS={
 '3017677164910702fa8573d0':('https://www.xa-elecopt.com/about_us/4.html','西安中科光电的立体视觉识别技术用于工业机器人。',[('sensors','视觉与空间感知')]),
 '30ac7db515ce4bc356ca973e':('https://www.leaderobot.com/news/10612','机器人大讲堂报道数智鲲鹏研发具身智能通用操作系统。',[('brain','机器人操作系统')]),
 '5eed62612846bf63885c9455':('https://vc.pedaily.cn/company/865669.html','投资界的企业档案列出嘉蕴兴的柔性协作机器人与工业机器人。',[('body','通用及专用本体')]),
 'a33d68c4ae216a94dc713359':('https://xgsynbot.tech/','星工聚将展示了 XG Z1 轮式机器人和机械臂产品。',[('body','移动操作'),('arm','工业与通用机械臂')]),
 'a5372034b85ff14b2f5c0104':('https://www.pedaily.cn/first/190608.shtml','投资界报道安徽擎天智能研发装卸机器人。',[('body','通用及专用本体')]),
 'e57574ab5170a9866e8718f3':('https://auto.gasgoo.com/news/202610/15I70474863C601.shtml','盖世汽车报道擎天智连负责机器人部署、租赁和运维。',[('service','部署与租赁')]),
 '75c36734b42d3a3792d974c6':('https://gcrdynamics.com/','禾芯动力在官网列出农业机器人与智能农机。',[('body','通用及专用本体')]),
 '97fb72699a91cbf4150d32bc':('https://www.knowinai.com/','诺因智能的产品包括 GLOW 模型及折叠双臂机器人 KNOWIN-X1。',[('brain','具身基础模型'),('body','通用及专用本体')]),
 '98a2708bc7079bc61708a436':('https://www.knowinai.com/','诺因智能的产品包括 GLOW 模型及折叠双臂机器人 KNOWIN-X1。',[('brain','具身基础模型'),('body','通用及专用本体')]),
 'd90cdb1ab4a9066f4b5799ec':('https://casbot.tech/about','中科慧灵发布全尺寸双足人形机器人 CASBOT 01。',[('body','人形机器人')]),
 '4bf0e7c32a0be12a1aa09fb0':('https://www.eir.com.cn/','四川具身科技的天行者系列是人形机器人。',[('body','人形机器人')]),
 'c3f32bedb6edb4fbf261c600':('https://www.agile-robots.com/en/products/diana-7/','思灵的 Diana 7 是七轴力控机械臂。',[('arm','力控机械臂')]),
 'aeda9933260f1c2bef943448':('https://www.yitadynamics.com/cn/about/','伊塔动力研发拟人力控双臂和一体化关节。',[('arm','力控机械臂'),('parts','关节与执行器')]),
 '7a1f34f792aafe429a0bcda0':('https://static.cninfo.com.cn/finalpage/2026-09-29/1225586456.PDF#page=69','天奇股份募集说明书披露与具脑磐石合作开发脑启发具身大脑方案。',[('brain','决策与规划')]),
 '3d01523dcbbe1c230e152d92':('https://m.gasgoo.com/news/70468417.html','盖世汽车报道破壳机器人的操作基础模型及真机训练。',[('brain','具身基础模型')]),
 '4a0252d1460e8143daa8043c':('https://ekarobotics.com/','Eka Robotics 开发结合力觉的视觉动作模型 VFA。',[('brain','具身基础模型')]),
 '4618316df8709dcc8a0c3168':('https://www.ruoyutech.com/','若愚科技的九天系统包含机器人大脑与小脑。',[('brain','决策与规划'),('control','运动控制')]),
 '4396eafe086018d810984f39':('https://ad.36kr.com/p/4016850710351752','36氪报道景立构将真实三维场景转换为可交互的仿真环境。',[('data','仿真与合成数据')]),
 'b788030a5b79906136cd5d69':('https://news.qcc.com/postnews/0463ecde764b483aea3b4c963a19094d.html','企查查报道鹰瞰智翼的仿生扑翼机器人。',[('body','通用及专用本体')]),
 '3fb0213196ce6ca166251764':('https://ai.futuringrobot.com/news','未来不远披露家用通用机器人产品。',[('body','通用及专用本体')]),
 'cbeb2058caca7d3871fc9372':('https://www.jfdaily.com/sgh/detail?id=1720215','上观新闻刊载的前沿智能企业介绍披露自研工业具身工作站。',[('body','工业工作站')]),
 'f90fcf4d286d2832166feb43':('https://www.cnstock.com/commonDetail/757606','上证报报道诺因智能的 GLOW 生成式具身大模型及家庭机器人 KNOWIN-X1。',[('brain','具身基础模型'),('body','通用及专用本体')]),
 '220aba6fe02640540bbd85e8':('https://www.galaxea-ai.com/zh/company','星海图列出了 G0 Plus、轮式双臂机器人 R1 及六轴机械臂 A1XY。',[('brain','具身基础模型'),('arm','工业与通用机械臂'),('body','移动操作')]),
 'd2d61d982935e7c0ff19f757':('https://www.unitree.com/cn/','宇树的产品目录列有通用人形、四足机器人及机械臂。',[('body','人形机器人'),('body','足式与轮足'),('arm','工业与通用机械臂')]),
 '6e00b5dc44265db87d07f71f':('https://www.limxdynamics.com/zh','逐际动力发布了 Oli、TRON 系列及 COSA 人形大脑。',[('body','人形机器人'),('body','足式与轮足'),('brain','决策与规划')]),
 '0867a87c6137f6ebaf7ffea3':('https://www.livsynrobotics.com/','灵生披露了 RUDA 统一具身模型架构和 PhiAgent 具身数据引擎。',[('brain','具身基础模型'),('data','数据采集与管理')]),
 'acb9f616effb2ffd908a93b2':('https://rysenbot.com/zh/company','源升将机器人灵巧手列为主营产品。',[('hand','多指灵巧手')]),
 '17251f9ef033de00fc3f4daa':('https://www.dmrobot.com/news/267.html','戴盟披露视触觉传感器与视触觉夹爪。',[('sensors','触觉与力觉'),('hand','夹爪与末端工具')]),
 '5a0e67ef513dd0c073c01073':('https://pitchhub.36kr.com/project/3076756822814345','36氪项目资料列出鹿明的人形整机、关节组及视触觉模组。',[('body','人形机器人'),('parts','关节与执行器'),('sensors','触觉与力觉')]),
 '47250aee9f2c3ccce614189b':('https://www.northzone.com/insights/partnering-with-latentworlds-to-build-the-data-infrastructure-for-physical-ai','投资方 Northzone 介绍了 LatentWorlds 的物理 AI 数据基础设施。',[('data','数据采集与管理')]),
 '0043154267d0b9469e96f8c3':('https://news.pedaily.cn/202612/572968.shtml','极目天舒研发机器人视觉端侧大脑，首项能力为导航。',[('brain','决策与规划'),('control','移动与导航')]),
 'ddec9d1f1dfd925b92ef4846':('https://www.elibot.com/product/collaborative/ec','艾利特 EC 系列协作机械臂。',[('arm','协作机械臂')]),
 '6f431056877c95d140f6909b':('https://www.dobot.cn/products/cr-series/dobot-cr-series.html','越疆 CR 系列柔性协作机械臂。',[('arm','协作机械臂')]),
 '558b492a54caecb52a95fb1d':('https://www.fairino.com/FR/10.html','法奥 FR 系列协作机械臂。',[('arm','协作机械臂')]),
 'fcab98a50e9c5406b9e466b8':('https://www.flexiv.com/product/robot-system','非夕 Rizon 自适应机器人系统。',[('arm','协作机械臂')]),
 '04a3bf47220a0937cf62af84':('https://www.gibsonengineering.com/products/rethink-robotics','Rethink Robotics 的 Sawyer 协作机器人。',[('arm','协作机械臂')]),
}
# A report comparing another industry's use case is not evidence of a robotics product.
CONTEXT_ONLY={'d287d88561ee909e4733701f'}  # PANCKOO medical simulation, https://news.pedaily.cn/202612/573074.shtml

def eligible(stage):
    return stage not in OUT_OF_FINANCING and not (placement(stage) or re.search(r'^(?:IPO|上市|挂牌|股权转让|收购|并购|私有化|员工持股|基石投资|二次上市|公开增发|配股)',stage or '',re.I))


def embodied_paths(key,raw,topic,entry,event_labels,details=None):
    """Return unique, evidence-backed paths, or keep a candidate explicitly unresolved."""
    hits={}
    def add(group,sub,note,link=''):
        if group not in PARTS or not sub:
            return
        if link and not re.fullmatch(r'(https://[^\s<>]+|deal\.html\?id=[0-9a-f]{24})',link):
            link=''
        hits.setdefault((group,sub),[group,sub,note,link])
    if key in PROOFS:
        url,summary,mappings=PROOFS[key]
        for group,leaf in mappings:
            add(group,leaf,summary,url)
    def match(label,why,link=''):
        for group,sub in LABELS.get(label,()):
            add(group,sub,why,link)
    for p in entry.get('products',[]):
        if not (p.get('topicVerified') or p.get('pathVerified') or entry.get('usingLastVerified')):
            continue
        link=next((e['url'] for e in entry.get('evidence',[]) if e.get('id') in p.get('evidenceRefs',[]) and e.get('url')),'')
        label=p.get('topicDirection') or p.get('direction') or ''
        why='已核产品 · '+(p.get('description') or label)[:118]
        if label=='末端执行器' and '灵巧手' in raw:
            label='灵巧手'
        match(label,why,link)
    if topic and topic.get('direction'):
        label=topic['direction']
        if label=='末端执行器' and '灵巧手' in raw:
            label='灵巧手'
        if label=='动作与控制软件' and raw=='具身决策软件':
            label=raw
        why=topic['status']+' · '+(topic.get('basis') or label)[:124]
        match(label,why,next(iter(topic.get('sources') or []),''))
    if details:
        for label in details:
            if label and label not in {'末端执行器','机器人本体','世界与动作模型','具身基础模型'}:
                match(label,'行业产品分类 · '+label)
    # Current explicit descriptors supplement the topic with parts outside its vocabulary.
    # A generic "embodied" tag, a name, or a report mention cannot assign a part.
    if raw and (not hits or raw in LABELS and len(LABELS[raw])>1):
        match(raw,'公司档案的产品方向 · '+raw,next((f'deal.html?id={eid}' for eid,v in event_labels if raw==v),''))
    if not hits and (not raw or raw in {'具身智能','机器人','工业机器人','工业具身智能'}):
        for eid,label in event_labels:
            if label and label in LABELS:
                match(label,'融资记录的产品方向 · '+label,'deal.html?id='+eid)
                break
    if not hits and (topic or '具身' in raw or (not raw and any('具身' in value for _,value in event_labels))) and key not in CONTEXT_ONLY:
        return [['pending',PENDING,'现有资料还不能确定产品对应的部位。','']]
    if any(g=='body' and sub!='通用及专用本体' for g,sub in hits):
        hits.pop(('body','通用及专用本体'),None)
    return list(hits.values())


def dump(path,value):
    data=json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()[:12]


def publish_data(records):
    def read(name):
        return json.loads((records/(name+'.json')).read_bytes())
    concept=read('answer-concept-embodied-intelligence')['classifications']
    tax=read('industry-taxonomy')
    date_limit=read('today')['through']
    date.fromisoformat(date_limit)
    companies={k:v for path in sorted(records.glob('industry-company-?.json'))
               for k,v in json.loads(path.read_bytes()).items()}
    companies_by_root=defaultdict(dict)
    all_events=defaultdict(dict)
    descriptors=defaultdict(list)
    owned={}
    for path in sorted(records.glob('industry-current-events-*.json')):
        for eid,name,day,stage,amount,raw,_,__,cid,*_ in json.loads(path.read_bytes()):
            if cid not in companies or not eligible(stage):
                continue
            if len(day or '')==10 and day>date_limit:
                continue
            if owned.setdefault(eid,cid)!=cid:
                raise ValueError('ambiguous company for event '+eid)
            all_events[cid][eid]=[day,stage,amount,eid]
            if raw:
                descriptors[cid].append((eid,raw))
    # Reuse the actual public deal links, not a classification citation, for source counts.
    for path in sorted(records.glob('deal-??.json')):
        for eid,deal in json.loads(path.read_bytes()).items():
            cid=owned.get(eid)
            if cid is not None:
                all_events[cid][eid].append(len(deal.get('sources') or []))
    labels=tax['roots']
    slugs={}
    for slug in tax['sourceRoots']:
        slugs.setdefault(labels[slug],slug)
    all_names={slug:label for label,slug in slugs.items()}
    all_names[THEME]='具身智能'
    for key,v in sorted(companies.items()):
        root,raw,name=v[:3]
        primary=slugs[labels[root]]
        entry=tax.get('companyClassifications',{}).get(key,{})
        paths=verified(entry) or [public_path(tax,key,root,raw)]
        groups=sorted({(g or PENDING,d or '') for r,g,d in paths if r==root})
        if not groups:
            groups=[(PENDING,'')]
        events=sorted(all_events[key].values(),key=lambda e:(e[0] or '',e[3]),reverse=True)
        # The primary-sector browser and the robotics overlay share the same transaction IDs.
        companies_by_root[primary][key]=[key,name,groups,events]
        event_labels=sorted(descriptors[key],key=lambda z:all_events[key][z[0]][0] or '',reverse=True)
        mapped=embodied_paths(key,raw or '',concept.get(key),entry,event_labels,[d for g,d in groups])
        if mapped:
            companies_by_root[THEME][key]=[key,name,mapped,events,raw or '']
    from industry_v2 import published,LABELS
    canonical=published(records)
    if canonical:
        if set(canonical)!=set(companies):
            raise ValueError('Inconsistent primary industry snapshot')
        topics=companies_by_root[THEME]
        companies_by_root={k:{} for k in LABELS}
        all_names={**LABELS,THEME:'具身智能'}
        for key,(slug,title,group,direction,status) in canonical.items():
            if LABELS[slug]!=title:raise ValueError('Industry version mismatch')
            _,raw,name=companies[key][:3]
            events=sorted(all_events[key].values(),key=lambda e:(e[0] or '',e[3]),reverse=True)
            row=[key,name,[[group,direction]],events,raw]
            if slug=='unknown' and labels[companies[key][0]]!='待归类':
                row.append('原归属 · '+labels[companies[key][0]])
            companies_by_root[slug][key]=row
        companies_by_root[THEME]=topics
        for slug in LABELS:
            players=read('answer-players-v2-'+slug)
            index={row[0]:row[7:9] for row in players}
            if len(players)!=len(index) or index!={k:v[2][0] for k,v in companies_by_root[slug].items()}:
                raise ValueError('Inconsistent atlas membership '+slug)
    catalog=[]
    for slug,rows in companies_by_root.items():
        if slug=='unknown' and not canonical:
            continue
        data=list(rows.values())
        # Only add disambiguation text for names shared by distinct company IDs.
        by_name=defaultdict(list)
        for row in data:
            by_name[row[1].strip().casefold()].append(row)
        for matches in by_name.values():
            if len(matches)<2:
                continue
            for row in matches:
                if len(row)==4:
                    row.append('')
                note=' · '.join(s for s in companies[row[0]][3:5] if s) or '同名档案 · 主体待核'
                if len(row)==6:row[5]+=' · '+note
                else:row.append(note)
        digest=dump(records/f'sector-view-{slug}.json',data)
        catalog.append([slug,all_names[slug],len(data),digest])
    prior=['embodied','ai','robotics-automation','chips-computing','health','software-enterprise','industrial','auto-mobility','energy-environment']
    catalog.sort(key=lambda x:(prior.index(x[0]) if x[0] in prior else 100,-x[2],x[1]))
    if canonical:
        order=[THEME,*LABELS]
        catalog.sort(key=lambda row:order.index(row[0]))
    return {'through':date_limit,'roots':catalog,'parts':PARTS,'unified':bool(canonical)}


def publish(out,page):
    catalog=publish_data(out/'records')
    for name in ('sector-map.js','sector-map.css','sector-assembly.js','sector-exploded.png'):
        shutil.copyfile(name,out/name)
    def rev(name):
        return name+'?v='+sha256((out/name).read_bytes()).hexdigest()[:12]
    catalog.update(plate=rev('sector-exploded.png'), explorer=rev('sector-assembly.js'))
    data=json.dumps(catalog,ensure_ascii=False,separators=(',',':')).replace('<','\\u003c')
    body=(Path('sector-map.html').read_text().replace('<!--sector-data-->',data)
          .replace('__CSS__',rev('sector-map.css'))
          .replace('__SCRIPT__',rev('sector-map.js')))
    page('sectors.html','赛道','赛道图谱',body,with_find=False)
