"""Product-based classification for the embodied intelligence topic only."""
import json

VERSION = 'embodied-products-2-2026-12-13'
REVIEWED = '2026-12-02'
MODEL, DATA, ROBOT, HARDWARE, DELIVERY = GROUPS = (
    '具身模型与控制软件', '数据与开发工具', '机器人整机', '核心硬件与部件', '应用方案与系统交付')
PENDING = '业务待确认'

# Exact product descriptors, independent of the legacy industry root. Compound or
# generic entries must have separate evidence identifying a primary deliverable.
PRODUCTS = [
    (MODEL, '具身基础模型', '具身智能模型|具身智能基础模型|具身智能基座模型|具身智能模型与机器人控制'),
    (MODEL, '世界与动作模型', '具身世界模型|具身智能世界模型|具身世界动作模型|空间世界模型与具身控制'),
    (MODEL, '机器人运行系统', '具身智能操作系统|人形机器人通用软件'),
    (MODEL, '动作与控制软件', '机器人控制软件|具身决策软件'),
    (DATA, '数据采集与管理', '具身智能数据|具身智能数据采集与训练|自动驾驶和具身数据服务'),
    (DATA, '仿真与合成数据', '具身仿真训练数据'),
    (DATA, '训练评测与开发平台', '具身智能开发平台|具身机器人开发平台'),
    (ROBOT, '人形机器人', '人形机器人|仿生人形机器人|桌面人形机器人|通用人形机器人|消费级人形机器人|开源人形机器人'),
    (ROBOT, '四足机器人', '消费四足/具身本体'),
    (ROBOT, '机器人本体', '机器人本体|具身智能机器人|具身智能机器人整机|具身智能机器人研发|多形态具身机器人|通用具身智能机器人|机器人本体与系统研发|本体/具身全栈|家庭具身机器人|具身工业机器人|室外具身智能机器人|物流具身机器人|通用具身服务机器人'),
    (HARDWARE, '关节与执行器', '具身智能机器人关节与执行器'),
    (HARDWARE, '末端执行器', '灵巧手|机器人灵巧手|机器人灵巧手与执行器'),
    (HARDWARE, '计算与控制硬件', '具身计算芯片'),
    (DELIVERY, '工作站与产线交付', '具身智能产线工作站'),
    (DELIVERY, '系统集成', '具身智能系统集成'),
]
EXACT = {raw:(group, sub) for group, sub, labels in PRODUCTS for raw in labels.split('|')}

# Canonical IDs, explicit product descriptions, publication URLs and separately
# supported dimensions. Product strategy is not a claim about the revenue mix.
REVIEWS = {
 'dbf4fb26b9ffb93aaae084eb':(MODEL,'世界与动作模型','General Intuition 研究用于空间与时间推理的基础模型。',['https://www.generalintuition.com/','https://www.weforum.org/organizations/general-intuition/'],{'technology':['时空推理','基础模型']}),
 '8e1f77e563072f0e26b07230':(MODEL,'具身基础模型','千寻智能将通用机器人大脑定位为研发核心，发布 Spirit AI VLA 及配套本体。',['https://www.spirit-ai.com/about','https://www.spirit-ai.com/product'],{'technology':['视觉语言动作模型']}),
 'f839a2d1ed972ecbfb761b84':(MODEL,'具身基础模型','原力灵机发布适配多本体的 DM0 系列具身原生模型。',['https://www.dexmal.com/'],{'technology':['基础模型']}),
 '52b7832012b2738bb9250f17':(MODEL,'具身基础模型','智平方将具身大模型定义为核心，并对外开放 AlphaBrain 模型，同时配套交付机器人硬件。',['https://ai2robotics.com/about/'],{'technology':['基础模型']}),
 '6e00b5dc44265db87d07f71f':(ROBOT,'机器人本体','逐际动力自述为具身智能机器人主机厂，发布 Luna、Oli、TRON 等不同本体。',['https://www.limxdynamics.com/zh/faq'],{'forms':['人形','双臂'],'scenarios':['商业演艺','科研']}),
 '46f7b33b01ce79883ba19fbd':(ROBOT,'机器人本体','魔法原子提供 MagicBot 人形和 MagicDog 四足系列机器人。',['https://www.magiclab.top/','https://www.jushenji.com/manufacturers/magiclab'],{'forms':['人形','四足']}),
 '8b8b57d7e87997934f2440f6':(HARDWARE,'计算与控制硬件','星源智已推出 T5 具身大脑算力平台并搭载于机器人，仍在研具身模型；按已发布的具体交付物归类。',['https://xyz-eai.com/about.html','https://static.cninfo.com.cn/finalpage/2026-05-22/1225323353.PDF'],{'technology':['具身计算','世界模型']}),
 'cbeb2058caca7d3871fc9372':(DELIVERY,'工作站与产线交付','前沿汇创向制造客户提供软硬一体的柔性工业工作站，实现质检和分拣。',['https://www.jfdaily.com/sgh/detail?id=1720215','https://vc.pedaily.cn/company/882621.html'],{'scenarios':['工业','质检','分拣'],'technology':['多模态感知']}),
 'e57574ab5170a9866e8718f3':(DELIVERY,'场景运营与交付','擎天智连在西安运营机器人租赁与场景交付，平台二次开发由合作方承担。',['https://imgs-b2b.100ec.cn/Home/detail--6664795.html','https://chejiahao.m.autohome.com.cn/info/26656709'],{'scenarios':['文旅','政企接待'],'models':['设备租赁']}),
 'cf7320ad89ff33bec2a59177':(MODEL,'具身基础模型','原力无限将 AtomBrain 具身大脑列为研发核心，并基于该系统提供配套机器人。',['https://infiforce.cn/aboutus'],{'technology':['世界模型'],'forms':['轮式','双足']}),
 '054301664619216863cf1bd4':(ROBOT,'人形机器人','智元公开产品目录列远征 A2、灵犀 X1 与 X2 等人形机器人。',['https://www.agibot.com.cn/products'],{'forms':['人形'],'scenarios':['工业']}),
 '74152dd5f44719321ce24c8c':(ROBOT,'人形机器人','优理奇在世界机器人大会展商资料中披露 Wanda 整机产品、交付与酒店服务示范。',['https://wrc.cie.org.cn/expo/company/445.html'],{'forms':['人形'],'scenarios':['酒店服务']}),
 '220aba6fe02640540bbd85e8':(ROBOT,'机器人本体','星海图销售 R1 Lite 双臂机器人，并提供模型部署与运动控制支持。',['https://www.galaxea-ai.com/cn/products/R1-Lite','https://wrc.cie.org.cn/expo/company/446.html'],{'forms':['双臂'],'technology':['数据采集']}),
 '39f911c5b9cf2e0e322fc649':(MODEL,'具身基础模型','穹彻提供 Noe 基础模型、技能和开发工具，官网将通用具身智能大脑列为研发重点。',['https://www.noematrix.ai/','https://www.noematrix.ai/noematrix-toolchain'],{'technology':['基础模型','数据采集','部署工具']}),
 'e2bda879064fa53f1924ec74':(DATA,'数据采集与管理','Mecka 对外提供训练机器人的第一视角人类活动数据。',['https://www.mecka.ai/','https://www.mecka.ai/news'],{'technology':['数据采集'],'models':['数据服务']}),
 'b44c83a7f952866a4e8dbbf5':(ROBOT,'人形机器人','产品文档列出 L7 双足整机和 Q5 轮式整机及使用手册。',['https://docs.cloud.robotera.com/products/'],{'forms':['人形','双足','轮式']}),
 '5d0f0c12ceec1d0c92a1d9e1':(MODEL,'动作与控制软件','上海主体的展商介绍及 AMAS 用户手册共同指向沉浸式遥操作系统。',['https://www.mwcshanghai.cn/exhibitors/37276-uk-extendrobotics-ltd-co','https://extend-robotics.gitbook.io/user-guide'],{'technology':['遥操作']}),
}
BRIEF_PRODUCTS = {
 '7e501f9e8c63d61b14478ebf':(ROBOT,'机器人本体',{'scenarios':['汽车制造']}),
 '19693746bea26e640c90e05c':(DATA,'数据采集与管理',{'technology':['训练数据','基础模型']}),
}
def build(records, players, briefs):
    from company_classification import load_public_index
    company_classifications = load_public_index(records)
    prefixes = {p[0][:2] for p in players}
    profiles = {key:row for prefix in prefixes for key,row in json.loads((records/f'company-{prefix}.json').read_bytes()).items()}
    identities=json.loads((records/'identity.json').read_bytes()).get('company',{}) if (records/'identity.json').exists() else {}
    reviews={identities.get(k,k):v for k,v in REVIEWS.items()}
    result={}
    for key, name, raw, _, _, root, *_ in players:
        profile=profiles[key]
        tags={k:[] for k in ('scenarios','forms','technology','models')}
        original=[e for e in profile.get('events',[]) if len(e)>7 and e[7]==raw and e[5]]
        original.sort(key=lambda e:e[1],reverse=True)
        sources=list(dict.fromkeys(url for e in original[:1] for url in e[5] if isinstance(url,str) and url.startswith(('https://','http://'))))
        asof=original[0][1] if original else ''
        record_event=next((e for e in profile.get('events',[]) if len(e)>7 and raw and e[7]==raw),None)
        group, direction = PENDING,''
        basis='现有材料未明确主要对外交付的产品。'
        status='待核'
        if key in reviews:
            group,direction,basis,sources,extra=reviews[key]
            tags.update(extra);asof=REVIEWED;status='产品资料已核'
        elif key in BRIEF_PRODUCTS and briefs.get(key,{}).get('source'):
            group,direction,extra=BRIEF_PRODUCTS[key];tags.update(extra)
            brief=briefs[key];basis=brief['business'];sources=[brief['source']];asof=brief['asOf'];status='产品资料已核'
        elif raw in EXACT and (sources or record_event):
            group,direction=EXACT[raw];status='原产品记录映射'
            basis='当前档案与融资记录均列产品方向「'+raw+'」。'
            if not sources:
                sources=[record_event[0]]
                asof=record_event[1]
                status='融资档案产品映射'
                basis+='该记录未列外部来源。'
            if direction in ('人形机器人','四足机器人'):tags['forms']=[direction.replace('机器人','')]
            if direction=='具身基础模型':tags['technology']=['基础模型']
            if raw=='自动驾驶和具身数据服务':tags['models']=['数据服务']
            for term in ('家庭','物流','工业','室外'):
                if term in raw:tags['scenarios'].append(term)
        original_sources=list(sources)
        automatic=company_classifications.get(key,{})
        products=[product for product in automatic.get('products',[]) if isinstance(product,dict)
                  and product.get('topicGroup') and product.get('topicDirection')
                  and (product.get('topicVerified') or automatic.get('status') in ('verified','multi_business')
                       or automatic.get('usingLastVerified'))]
        if products:
            group=products[0]['topicGroup'] if len(products)==1 else '多项业务'
            direction=products[0]['topicDirection'] if len(products)==1 else ''
            tags={facet:list(dict.fromkeys(value for product in products for value in product.get(facet,[])))
                  for facet in ('technology','scenarios','forms','models')}
            basis='；'.join(dict.fromkeys(p['description'] for p in products if p.get('description')))
            refs={ref for product in products for ref in product.get('evidenceRefs',[])}
            sources=list(dict.fromkeys(e['url'] for e in automatic.get('evidence',[]) if e.get('id') in refs))
            asof=automatic.get('verifiedAt','')[:10]
            status='多项产品资料已核' if len(products)>1 else '产品资料已核'
            if automatic.get('usingLastVerified'):
                status+=' · 最近复核未完成'
        result[key]=dict(group=group,direction=direction,tags=tags,basis=basis,sources=sources,asOf=asof or None,
                         version=VERSION,reviewedOn=automatic.get('verifiedAt','')[:10] if products else REVIEWED,
                         status=status,originalRoot=root,originalDirection=raw,products=products,
                         originalSources=original_sources,
                         classificationStatus=automatic.get('status',''),classificationReason=automatic.get('reason',''),
                         checkedAt=automatic.get('checkedAt',''),nextCheckAt=automatic.get('nextCheckAt',''),
                         usingLastVerified=automatic.get('usingLastVerified',False))
    return result


def coverage(records, destination):
    from collections import Counter
    import csv
    from industry_taxonomy import classify
    concept=json.loads((records/'answer-concept-embodied-intelligence.json').read_bytes())
    players=concept['players']
    projected=concept['classifications']
    assert len(players)==len(projected)==len({p[0] for p in players})
    previous=Counter()
    after=Counter()
    outcomes=Counter()
    detailed=[]
    for p in players:
        key,name,raw,_,_,root,*_=p
        old=classify(root,raw)['group']
        row=projected[key]
        previous[old]+=1;after[row['group']]+=1;outcomes[row['status']]+=1
        detailed.append([key,name,root,raw,old,row['group'],row['direction'],row['status'],row['basis'],
                         row['asOf'],row['reviewedOn'],row['version'],' | '.join(row['sources'])])
    destination.mkdir(parents=True,exist_ok=True)
    with (destination/'具身分类逐家公司核验.csv').open('w',encoding='utf-8-sig',newline='') as handle:
        w=csv.writer(handle);w.writerow(['公司ID','惯用名','原始大类','原始细分','旧映射','专题主组','产品方向','审核状态','依据','依据日期','复核日','版本','来源'])
        w.writerows(detailed)
    summary={'说明':'对相同的本期归并后专题公司分别应用旧全站分类和专题产品分类。原交易来源只支持原标签映射；公司产品页复核单列。多能力或产品边界不明保留待确认。','版本':VERSION,'规范公司':len(players),'原大类数':len({p[5] for p in players}),
             '原细分数（含空）':len({p[2] for p in players}),'旧分类':dict(previous),'新分类':{k:after[k] for k in (*GROUPS,PENDING)},
             '审核状态':dict(outcomes),'旧待细分转为明确产品':sum(r[4]=='待细分' and r[5]!=PENDING for r in detailed),
             '旧有分类转为业务待确认':sum(r[4]!='待细分' and r[5]==PENDING for r in detailed)}
    (destination/'具身分类覆盖.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    return summary


if __name__=='__main__':
    from pathlib import Path
    import sys
    print(json.dumps(coverage(Path(sys.argv[1]),Path(sys.argv[2])),ensure_ascii=False))
