"""Product taxonomy. Preserve dated source classes and company identity as separate inputs."""
from collections import defaultdict,Counter
from pathlib import Path
from hashlib import sha256
import json,os,re
HERE=Path(__file__).parent
VERSION='products-22.1'
SLUGS='chips-computing cloud-infra communications-electronics devices ai software-enterprise robotics-automation industrial auto-mobility aerospace energy-environment materials health agriculture-food consumer-retail media finance professional-services education-talent property-construction logistics tourism-hospitality'.split()
LABELS={}
TERMS={}
PATHS={}
def load(path):
    return json.loads(path.read_bytes())
def dump(path,v):
    data=json.dumps(v,ensure_ascii=False,separators=(',',':')).encode()
    path.write_bytes(data)
    return sha256(data).hexdigest()[:12]
for line in (HERE/'industry-v2.txt').read_text().splitlines():
    head,*lines,boundary=line.split('｜')
    n,name=head.split()
    slug=SLUGS[int(n)-1]
    LABELS[slug]=name
    PATHS[n]=(slug,'待细分','')
    for i,line in enumerate(lines,1):
        group,examples=line.split('=')
        path=n+'.%02d'%i
        PATHS[path]=(slug,group,'')
        for term in examples.split('、'):
            if term in TERMS:raise ValueError(term)
            TERMS[term]=(slug,group,term)
LABELS['unknown']='待归类'
for word,key in load(HERE/'industry-terms.json').items():
    root,group,_=PATHS[key]
    if word in TERMS and TERMS[word][:2]!=(root,group):
        raise ValueError(word)
    TERMS[word]=(root,group,word if '.' in key else '')
NONE=('unknown','待细分','')
ALIASES={'consumer':'consumer-retail','consumer-services':'consumer-retail','consumer-lifestyle':'consumer-retail','transport':'auto-mobility'}
# An unambiguous existing industry can carry over. Never use a parent alone for splits.
SPLIT={'communications-electronics','software-enterprise','chips-computing','education-talent','ai'}
GROUPS={
 '芯片设计':'01.01','制造与封测':'01.02','算力系统':'02',
 '消费与智能终端':'04','电子器件':'03','通信设备与网络':'03.01',
 '基础与专用模型':'05.01','数据与评测':'05.03','模型工程与运行':'05.02',
 '应用软件与智能体':'06','智能终端':'04','技术与开发服务':'06.06',
 '企业运营服务':'18','管理与行业软件':'06','网络与信息安全':'06.02','供应链软件':'06.04',
 '人才服务':'18.04','教育产品与服务':'19','机器人整机':'07.01','自动化设备与集成':'07.04',
 '感知与控制系统':'07.03','机器人运营服务':'07.05','药品与生物制品':'13.01','医疗器械与诊断':'13.02',
 '诊疗与健康服务':'13.04','生产装备':'08.01','车辆流通与服务':'09.04','智能驾驶系统':'09.03',
 '储能与电池':'11.02','发电与能源开发':'11.01','供能与公用设施':'11.03','零售与交易平台':'15.03',
 '餐饮与食品':'15.01','功能材料':'12.03','支付与清算':'17.02','保险与风险服务':'17.03',
 '物业与交易服务':'20.03','种植与养殖':'14.01','农资与装备':'14.02','运输与履约':'21.01',
 '住宿与接待':'22.01','旅行产品与预订':'22.02','动力与航空部件':'10.03','航天运营与在轨服务':'10.04',
 '半导体':'01','新材料':'12','新能源':'11','轻工制造':'08','环境保护':'11.04',
 '开发工具与基础设施':'06.01','生物技术':'13','证券与交易服务':'17.04','工业自动化':'07.04'}
# Reviewed company-specific product evidence in sector_atlas.PROOFS. Match both ID and identity.
REVIEW={
 'd2d61d982935e7c0ff19f757':('宇树科技','07.01','人形机器人'),
 'acb9f616effb2ffd908a93b2':('源升智能机器人（深圳）有限公司','07.02','灵巧手'),
 'e57574ab5170a9866e8718f3':('擎天智连','07.05','机器人运维'),
 '47250aee9f2c3ccce614189b':('LatentWorlds AI B.V.','05.03','训练数据'),
 '0043154267d0b9469e96f8c3':('极目天舒GEMTRIX','07.03','机器人导航控制'),
 '4618316df8709dcc8a0c3168':('若愚科技','07.03','机器人控制软件')}
SOURCES={
 '56008bf570c2c5f0e4f3ece0':('北京众鸣世纪科技有限公司','16.03','母婴社区','https://ir.babytree.com/web/cn/about_intro'),
 # Both product lines are medical rehabilitation devices for the same issuer.
 '1b0e76cb21cdcecacd81e4c6':('迈步机器人','13.02','医疗器械','https://www.milebot.com.cn/zh-cn/news/4378/'),
 'f201b3f0ba10a4161dd3efa2':('鹿客科技（北京）股份有限公司','04.02','智能门锁','https://rent.lockin.com/pc/scenes/gongzu.html'),
 '3663fd4780086fc588c436f3':('哈啰出行','09.04','共享出行','https://hellobike.com/'),
 '588009851dfd0b68154e2351':('Databricks','06.06','数据与分析平台','https://www.databricks.com/company/about-us'),
 '5dccd46f95faa86f7024743c':('佰才邦','03.01','无线接入设备','https://www.baicells.com/about-baicells'),
 '868d25735b234442a27dd5ed':('九章云极','02.03','智算云','https://datacanvas.com/products/cci/'),
 '9348fc47b7494a58f31e2d8c':('硅基流动','05.02','模型推理服务','https://www.siliconflow.cn/about'),
 'e69ca49fb6dd40e7afe2c40f':('长扬科技','06.02','工业网络安全','https://www.cy-tech.net/'),
 '52b7832012b2738bb9250f17':('智平方','07.01','通用智能机器人','https://docs.ai2robotics.com/start/product-introduction/'),
 '054301664619216863cf1bd4':('智元机器人','07.01','人形机器人','https://www.agibot.com/file/ueditor/php/upload/file/20260918/1789725798615894.pdf'),
 'f5fec91189854cd8ecb54f10':('优必选','07.01','人形机器人','https://www.ubtrobot.com/cn/humanoid/solutions/industry')}
# No company name substring, investor, report or website keyword votes.
def product_root(root, group):
    # This archive family splits from communications only on the terminal branch.
    if (root, group)==('communications-electronics','消费与智能终端'):
        return 'devices'
    return root


def documented_product(root, group, leaf):
    """Translate a single established product into the parallel product index."""
    if (root,group,leaf)==('industrial','生产装备','电机'):
        return root,'通用零部件',leaf
    if not re.fullmatch(r'[A-Za-z0-9一-龥-]{3,21}',leaf or ''):
        return
    if leaf.count('芯片')>1 or leaf in ('高性能高速芯片','全国产AI算力芯片'):
        return
    if re.search('与|及|方案|客户|服务于|用于|专注|从事|涵盖|代工|封装芯片|制造芯片|研发芯片|相关|面向|平台商|供应商|^于',leaf):
        return
    root=product_root(root,group)
    for parent,code,pattern in PRODUCT_EQUIVALENTS.get(root,()):
        if group==parent and re.fullmatch(pattern,leaf):
            slug,family,_=PATHS[code]
            if slug==root and family!=leaf:
                return slug,family,leaf


# Each pair requires the existing industry family AND a concrete output.
# Preserve the original leaf verbatim. A client industry, process, channel
# or generic technology is insufficient to choose a specific product.
PRODUCT_EQUIVALENTS={
    'devices':(
        ('消费与智能终端','04.04',r'(?:电脑游戏机周边外设)'),
        ('消费与智能终端','04.04',r'(?:纯激光显示产品)'),
        ('消费与智能终端','04.02',r'(?:家用电器)'),
        ('消费与智能终端','04.01',r'(?:手机产品|智能可穿戴手腕投影设备|磁吸式电子纸阅读器)'),
    ),
    'agriculture-food':(
        ('农业科技','14.02',r'(?:农作物种子选育|农林业自动化设备)'),
    ),
    'energy-environment':(
        ('新能源','11.02',r'(?:柔性电池|高效储能技术产品)'),
        ('新能源','11.01',r'(?:太阳能光伏电站)'),
        ('新能源','11.02',r'(?:新兴能源电池|新能源电池)'),
        ('新能源','11.05',r'(?:光伏硅片电池组件|太阳能光伏电站设备|太阳能光伏跟踪支架|氢燃料电池双极板|燃料电池核心组件|风电塔筒)'),
        ('新能源','11.05',r'(?:风电混凝土塔筒|风电设备)'),
        ('新能源','11.02',r'(?:全固态钠离子电池|动力蓄电池|动力锂离子电池|固态锂离子电池|大圆柱电池|极速动力电池)'),
        ('新能源','11.02',r'(?:水系有机液流电池|超充固态电池|超级电容器|车用超级电容器)'),
        ('新能源','11.03',r'(?:锂离子电池充换电柜)'),
        ('新能源','11.04',r'(?:废旧锂电池回收利用|电池一体化循环利用)'),
        ('新能源','11.05',r'(?:制氢装备|氢燃料电池电堆系统|氢燃料电池系统装备|燃料电池|燃料电池电堆系统|生物质气化装备)'),
        ('新能源','11.05',r'(?:电解海水制氢装备|碲化镉太阳能薄膜电池|管状固体氧化物燃料电池|绿色甲醇制氢发电系统|车用氢燃料电池|钙钛矿太阳能电池组件)'),
        ('新能源','11.05',r'(?:钙钛矿组件|高温质子交换膜燃料电池)'),
    ),
    'chips-computing':(
        ('半导体','01.04',r'(?:RISC-V处理器核IP)'),
        ('半导体','01.03',r'(?:高端薄膜沉积设备平台)'),
        ('半导体','01.01',r'(?:MEMS传感器|MEMS智能传感器|半导体功率器件|工业汽车级MEMS传感器|微电子集成电路|毫米波射频电路|汽车半导体器件|芯粒架构高性能CPU|高性能CMOS图像传感器|高性能MEMS传感器|高性能模拟集成电路)'),
        ('半导体','01.01',r'半导体存储器'),
        ('设备与材料','01.03',r'半导体射频电源'),
        ('半导体','01.01',r'(?:宽光谱CMOS图像传感器)'),
        ('半导体','01.03',r'(?:半导体仪器设备|半导体光学仪器|半导体技术设备|半导体智能装备|半导体静电卡盘|晶圆测试MEMS探针)'),
        ('半导体','01.03',r'(?:高端半导体设备)'),
        ('半导体','01.01',r'(?:AI智算CPU|RISC-V架构CPU|SiC功率半导体产品|半导体电源IC|模拟混合信号集成电路|碳化硅MOS模块)'),
        ('半导体','01.03',r'(?:半导体12英寸晶圆环切设备|半导体AOI设备|半导体器件专用设备|半导体封测后段设备|半导体湿制程设备|半导体真空泵系统)'),
        ('半导体','01.03',r'(?:半导体自动化测试系统|电子束曝光机|芯片专用炉|芯片制造高精密量测设备|芯片检测装备|集成电路量检测装备)'),
        ('半导体','01.03',r'(?:高端芯片分析检测平台)'),
        ('半导体','01.04',r'(?:先进工艺高速互连IP|半导体EDA软件|板级EDA软件|集成电路EDA工具|集成电路设计软件)'),
        ('半导体','01.01',r'(?:IGBT模块|射频微波集成电路|碳化硅功率器件|第三代半导体功率器件)'),
        ('设备与材料','01.03',r'(?:IC载板湿制程设备|半导体封装测试设备|半导体缺陷检测设备)'),
        ('半导体','01.01',r'(?!半导体芯片|智能芯片|通用芯片|电子芯片|集成电路芯片|IP芯片|专用芯片)(?:[A-Za-z0-9一-龥-]{2,16}(?:芯片|微处理器|处理器|微控制器)|(?:射频|电源管理|模拟|数字|光通信|驱动|数模混合)集成电路)'),
        ('设备与材料','01.03',r'(?:半导体|集成电路|晶圆|存储产品|内存存储产品|芯片)(?:光学)?(?:量检测|检测|测试|工艺检测|刻蚀|薄膜沉积|晶圆刻蚀清洗|封装|清洗|量测|先进封装|光刻|等离子)设备'),
    ),
    'materials':(
        ('基础材料与化工','12.04',r'(?:NPK复合肥|化工产品甜味剂|食品饲料添加剂)'),
        ('基础材料与化工','12.02',r'(?:PE管材管件|橡塑制品)'),
        ('新材料','12.03',r'(?:光伏组件复合材料边框|新型玻璃材料|气凝胶新材料|汽车内饰新材料|稀土永磁钕铁硼|纳米晶带材磁芯制品|聚醚醚酮产品|调光膜原膜|连续纤维增强热塑复合材料|高精度零缺陷匀胶铬版)'),
        ('新材料','12.02',r'(?:FDCA)'),
        ('基础材料与化工','12.04',r'(?:化学试剂产品|半导体用电子特种气体|涂料油墨化工产品|锂电池水性粘合剂)'),
        ('基础材料与化工','12.03',r'(?:可擦写墙面纳米覆膜)'),
        ('基础材料与化工','12.02',r'(?:高纯磷化工产品)'),
        ('基础材料与化工','12.01',r'(?:钛工业中间合金)'),
        ('基础材料与化工','12.02',r'(?:基础化学原料)'),
        ('基础材料与化工','12.03',r'(?:新材料纤维素纤维|氟硅材料产品|活性炭|针状焦产品)'),
        ('基础材料与化工','12.04',r'(?:工业酶制剂|钛白粉|高氯酸铵)'),
        ('新材料','12.01',r'(?:合金材料|特种金属|稀土产品|金属新材料产品|金属材料|锡基新材料)'),
        ('新材料','12.02',r'(?:锂化工产品|高性能聚烯烃材料)'),
        ('新材料','12.03',r'(?:3C数码石墨烯产品|PSPI材料|先进无机非金属粉体材料|光伏辅助材料|分子薄膜材料|半导体领域氟塑料产品)'),
        ('新材料','12.03',r'(?:合成生物基分子材料|多元纳米粉体材料|新兴能源电子材料|新型复合材料|新型膜材料|新型防护涂装材料)'),
        ('新材料','12.03',r'(?:新能源基膜材料|柔性显示领域的新材料|橡胶新材料|生物基呋喃类新材料|生物基材料|电子专用材料)'),
        ('新材料','12.03',r'(?:电子材料|石墨烯产品|碳化硅产品|纤维材料|纳米材料|羟基磷灰石微球)'),
        ('新材料','12.03',r'(?:锂电池新材料|预焙阳极材料|颗粒硅|高分子改性材料|高性能电子材料|高性能纤维制品)'),
        ('新材料','12.03',r'(?:高端电子专用材料|高端聚合物新材料)'),
        ('新材料','12.04',r'(?:半导体清洁材料)'),
        ('基础材料与化工','12.02',r'(?:工业气体|氰胺产品|甲苯二异氰酸酯)'),
        ('基础材料与化工','12.04',r'(?:动力电池环保溶剂|吡啶杂环氟化产品|吡啶衍生物化工产品|大分子着色剂|应急消防水系灭火剂|消泡剂)'),
        ('基础材料与化工','12.04',r'(?:电子气体|电子电器胶粘密封材料)'),
        ('新材料','12.01',r'(?:再生铝合金液态金属|差厚板|微纳米银铜合金粉体|汽车轧制差厚板|膨润土产品|超细煅烧高岭土)'),
        ('新材料','12.01',r'(?:金属粉末材料|金属粉材|钛金属制品|高性能金属球形粉末|高档电解铜箔|高熵合金新材料)'),
        ('新材料','12.01',r'(?:高端金属粉体|高端钛合金棒材板材|高端铝合金铸锭|高精密金属异型材)'),
        ('新材料','12.02',r'(?:PVB高分子材料|可熔性聚四氟乙烯|有机硅产品|橡胶混炼胶预混胶|生物基低压注塑聚酰胺材料|聚硅氧烷微球衍生二氧化硅)'),
        ('新材料','12.02',r'(?:高纯锰盐)'),
        ('新材料','12.03',r'(?:4MTM聚四氟乙烯微多孔膜|MLCC介质瓷粉|MOF材料|OLED产品材料|SOI硅片|TAC膜)'),
        ('新材料','12.03',r'(?:信息显示功能性材料|光伏晶圆|光电晶体薄膜材料|光电行业高性能薄膜|光致变色材料|六氟磷酸锂电解质)'),
        ('新材料','12.03',r'(?:冷链相变材料|功能性纤维材料|功能性聚合物新材料|功能性聚烯烃材料|半导体FFKM密封材料|半导体光电材料)'),
        ('新材料','12.03',r'(?:半导体激光器外延片|半导体集成电路基材|单壁碳纳米管粉体浆料|单层石墨烯材料|反渗透膜|固态电池核心材料)'),
        ('新材料','12.03',r'(?:固态电池硅碳负极材料|大尺寸高性能石英晶体|挠性覆铜箔板|新一代导电聚合物|新型软磁材料|新能源多孔炭材料)'),
        ('新材料','12.03',r'(?:新能源锂电池铝塑膜|新能源高端碳材料|无机光学镀膜材料|无钴锂电正极材料|有机光电材料|核聚变高性能超导线材)'),
        ('新材料','12.03',r'(?:橡胶密封减震制品|气凝胶技术产品|氮化硅陶瓷基板|氮化铝陶瓷基板|液晶玻璃基板|激光熔覆涂层材料)'),
        ('新材料','12.03',r'(?:特种光纤材料|特种功能涂层超材料|特种工程塑料型材制品|特种膜材料|生物基二氧化硅|生物基降解材料)'),
        ('新材料','12.03',r'(?:电子封装材料|电致变色材料技术|石墨烯纳米材料|硅基负极材料|硼同位素新材料|碳纤维新材料)'),
        ('新材料','12.03',r'(?:碳陶复合材料产品|磁性材料|磁控溅射靶材材料|稀土永磁产品|空心玻璃微珠新材料|第三代半导体衬底)'),
        ('新材料','12.03',r'(?:等静压石墨产品|粉体石墨烯|精密陶瓷材料|纳米智能吸能材料|纳米涂层|纳米硅基负极材料)'),
        ('新材料','12.03',r'(?:细颗粒特种石墨|绝热节能新材料|耐火材料|超薄金属导电膜材料|超高分子量聚乙烯纤维|车载智能调光膜)'),
        ('新材料','12.03',r'(?:金刚石复合片|钕铁硼辐射环|钠离子电池硬碳负极材料|铁基纳米晶软磁合金带材|铁氧体磁性材料|铜基高温超导材料)'),
        ('新材料','12.03',r'(?:铝幕墙保温材料|铝质耐材制品|锂电池新型负极材料|锂电池正极材料前驱体|锂电池硅基负极材料|锂离子天然石墨负极材料)'),
        ('新材料','12.03',r'(?:锂离子电池湿法隔膜|锂离子电池隔膜|锰基新能源电池前驱体|镍钛记忆合金材料|隔热隔音材料|高性能反渗透纳滤膜材料)'),
        ('新材料','12.03',r'(?:高性能环保微孔材料|高性能硅基负极材料|高性能纤维材料|高性能轻量化发泡材料|高性能镀膜靶材|高端PET光学膜)'),
        ('新材料','12.03',r'(?:高端氟化物光学晶体|高纯OLED新材料)'),
        ('新材料','12.04',r'(?:pcb感光干膜|光刻胶新材料|光学胶产品|有机颜料|氯化法钛白粉|电池级纤维素醚)'),
        ('新材料','12.04',r'(?:精细化工中间体产品|纳米银膏墨水|羟乙基纤维素醚|聚氨酯新型助剂材料|锂电池添加剂|锂电池电解液添加剂)'),
        ('新材料','12.04',r'(?:锂电电解液添加剂|高性能电子粘接材料|高端氧化铝抛光液磨料)'),
        ('基础材料与化工','12.03',r'(?:OLED载板玻璃|特种玻璃纤维|电致变色智能玻璃)'),
        ('基础材料与化工','12.04',r'半导体湿电子化学品'),
        ('基础材料与化工','12.02',r'改性塑料'),
        ('基础材料与化工','12.01',r'(?:[一-龥]{0,9}(?:钛合金|铝合金|有色金属合金|高温合金|钢板|合金钢|铜箔|合金母合金))'),
        ('基础材料与化工','12.02',r'(?:[A-Za-z一-龥]{1,8}树脂|聚氯乙烯|聚丙烯|聚乙烯)'),
        ('基础材料与化工','12.04',r'(?:[一-龥]{0,9}(?:涂料|催化剂|精细化学品|纺织化学品|胶粘剂))'),
    ),
    'auto-mobility':(
        ('整车与零部件','09.01',r'智联新能源汽车'),
        ('整车与零部件','09.02',r'(?:汽车|新能源重卡|新能源汽车)(?:智能)?(?:底盘|减振器|电控系统|动力系统|轮毂|变速器|零部件|电池管理系统)'),
    ),
    'communications-electronics':(
        ('电子器件','03.03',r'(?:温度|激光)传感器'),
    ),
    'consumer-retail':(
        ('生活商品与服务','15.02',r'声波牙刷'),
    ),
    'health':(
        ('医疗软件与研发服务','13.04',r'(?:医院影像科信息化产品)'),
        ('生物技术','13.03',r'(?:DNA合成定制产品|三代DNA合成技术|靶点蛋白抗体)'),
        ('生物技术','13.02',r'(?:数字PCR诊断系统)'),
        ('生物技术','13.03',r'生物芯片'),
        ('生物技术','13.01',r'(?:临床阶段生物医药|创新型生物医药|生物制剂|生物医药产品|生物技术药物|生物药品)'),
        ('生物技术','13.01',r'(?:生物药物|菌肠脑轴微生态制剂)'),
        ('生物技术','13.02',r'(?:体外检测产品|生物医用修复填充材料|肿瘤分子诊疗产品)'),
        ('生物技术','13.03',r'(?:工具病毒载体|生命科学机器人|生命科学试剂定制合成|蛋白芯片)'),
        ('生物技术','13.01',r'(?:CAR-T细胞注射液|iPSC细胞药物|mRNA技术新药|创新型细胞免疫治疗产品|创新肿瘤靶向药物|动物生物制品)'),
        ('生物技术','13.01',r'(?:动物用生物制品|基因工程蛋白药物|基因治疗创新药物|基因药物|寡核酸药物|干细胞药物)'),
        ('生物技术','13.01',r'(?:抗体AI辅助药物|抗体创新药物|新一代蛋白降解剂药物|治疗性疫苗药物|消化领域微生态药物|特发性肺纤维化药物)'),
        ('生物技术','13.01',r'(?:环状mRNA免疫治疗新药|皮肤病药物|眼科创新药物|细胞因子蛋白药物|细胞药物|细菌载体基因治疗的新药)'),
        ('生物技术','13.01',r'(?:耐药性肿瘤药物|肿瘤免疫创新生物药|肿瘤免疫联合疗法药物|肿瘤标记靶向药物|长效蛋白质药物|非病毒基因编辑药物)'),
        ('生物技术','13.02',r'(?:人造角膜|体外诊断器械|医学诊断产品|精准医疗体外诊断产品|诊断检测仪器试剂)'),
        ('生物技术','13.03',r'(?:三维基因组空间转录组试剂盒|大分子生物试剂仪器|生物分析仪器|细胞培养产品)'),
        ('生物技术','13.03',r'(?:生物制药无血清)?细胞培养基'),
    ),
    'industrial':(
        ('生产装备','08.04',r'(?:模具产品注塑装配)'),
        ('生产装备','08.02',r'(?:嵌入式机器视觉产品)'),
        ('生产装备','08.03',r'(?:3D打印传动元件|压电驱动精密智能机械器件|各类轴承|工厂自动化设备标准件|晶圆制造超纯管路|纳米级精密部件|船用电力驱动系统|高端液压伺服元件|高精密减速机产品|高精度人形机器人编码器)'),
        ('生产装备','08.02',r'(?:光学测量设备|工业视觉检测装备|激光干涉仪|激光超声检测装备|高效液相色谱产品)'),
        ('零部件与材料加工','08.03',r'电线电缆'),
        ('先进制造','08.03',r'(?:电机组件)'),
        ('先进制造','08.04',r'(?:精密铸造)'),
        ('轻工制造','08.03',r'(?:A级锅炉部件)'),
        ('先进制造','08.01',r'(?:显示喷印制造装备|金属3D打印机)'),
        ('零部件与材料加工','08.03',r'电梯零部件'),
    ),
    'media':(
        ('内容制作与发行','16.02',r'(?:手机网络|手机|移动|网页|网络|主机)游戏(?:研发|开发|发行|制作)?'),
        ('内容制作与发行','16.01',r'(?:广播电视节目制作|图书出版|原创儿童动画制作|影视动画制作|电视剧制作|影视制作)'),
    ),
    'robotics-automation':(
        ('核心零部件','07.02',r'(?:机器人精密减速器电动关节)'),
        ('核心零部件','07.02',r'(?:机器人)?(?:精密减速器|电驱动关节执行器|智能末端执行器|关节执行器)'),
        ('核心零部件','07.03',r'(?:机器人|六维|三维智能|机器人柔性)(?:力|触觉|力矩)传感器'),
    ),
    'software-enterprise':(
        ('管理与行业软件','06.03',r'(?:智能财税SaaS平台)'),
        ('管理与行业软件','06.04',r'(?:CAE软件集成开发平台|卫星应用软件|工业制造仿真软件|工程建筑应用软件|智能制造供应链优化平台|系统仿真软件)'),
        ('管理与行业软件','06.04',r'(?:能源数字孪生平台)'),
        ('管理与行业软件','06.03',r'(?:CRM|ERP|(?:协同办公|客户服务|销售运营|移动销售管理|人力资源管理|财务管理)软件)'),
        ('管理与行业软件','06.04',r'(?:健身场馆管理|工程设计|医院管理|物流管理|建筑设计|工业设计|酒店管理|能源管理|药物研发)软件'),
    ),
    'aerospace':(
        ('飞行器与整机','10.01',r'(?:消费级航拍无人机|低空载人飞行器|载人民用飞行器|工业级无人机)'),
        ('飞行器与整机','10.02',r'(?:(?:SAR|软件定义|商业航天|商业微小|高光谱遥感|高分辨率遥感|商业)卫星|中大型液体运载火箭)'),
    ),
}


def resolve(key,name,root,raw,paths=(),proofs=None,*,translate=False):
    current=ALIASES.get(root,root)
    if key in SOURCES and name==SOURCES[key][0]:
        _,code,leaf,_=SOURCES[key]
        return (*PATHS[code][:2],leaf,'产品依据')
    if key in REVIEW and key in (proofs or {}) and name==REVIEW[key][0]:
        _,code,leaf=REVIEW[key]
        return (*PATHS[code][:2],leaf,'产品依据')
    if (root=='agriculture-food' and '复合调味品' in raw
            and list(paths)==[('食品加工与检测','复合调味品')]):
        return (*PATHS['14.03'][:2],'复合调味品','档案产品线')
    hits=set()
    for group,leaf in paths:
        match=term_path(leaf) if leaf else None
        if match:hits.add(match)
        elif group in GROUPS:
            root2,group2,_=PATHS[GROUPS[group]]
            hits.add((root2,group2,leaf if group2!='待细分' and leaf not in (group,group2) else ''))
    exact=term_path(raw)
    if translate and len(paths)==1:
        group,leaf=paths[0]
        target=product_root(current,group)
        mapped=documented_product(current,group,leaf)
        # A reviewed instrument or component is more specific than the
        # generic equipment fallback. Never displace a classified term.
        generic=(current=='industrial' and group=='生产装备' and not exact
                 and not term_path(leaf) and hits=={('industrial','生产设备',leaf)})
        if (mapped and (not exact or exact==(target,'待细分',''))
                and (generic or not any(other[0]!=target or other[2] for other in hits))):
            return *mapped,'档案产品线'
    if exact and len(paths)<=1:
        if (len(hits)==1 and next(iter(hits))[0]==exact[0] and not exact[2]
                and (exact[1]=='待细分' or next(iter(hits))[1]==exact[1])):
            return (*next(iter(hits)),'档案产品线')
        return (*exact,'档案业务')
    if len(hits)==1 and len(paths)==1:
        return (*next(iter(hits)),'档案产品线')
    # These product descriptions corroborate the archive's broader pharmaceutical
    # sector. Neither product by itself establishes a new primary business.
    if (current=='health' and exact==('health','药物与生物制品','生物医药')
            and {(group,leaf) for group,leaf in paths}=={('药品与生物制品','中药'),('药品与生物制品','医药')}
            and all(hit[:2]==exact[:2] for hit in hits)):
        return (*exact,'档案业务')
    # Multiple labels can corroborate the existing business. Each must
    # resolve independently to the same parent, including the product group.
    if (len(paths)>1 and exact and exact[2] and exact[0]==current and exact in hits
            and all(term_path(leaf) and term_path(leaf)[:2]==exact[:2]
                    and PATHS.get(GROUPS.get(group), ())[:2]==exact[:2]
                    for group,leaf in paths)):
        return (*exact,'档案业务')
    # Both verified data products support the existing software root.
    # Neither determines which product line is the primary business.
    if (key=='158eb1dee154ba6eb0957123' and name=='宝兰德'
            and root=='software-enterprise' and raw=='行业信息化'
            and len(paths)==2 and set(map(tuple,paths))=={
                ('数据与云服务','数据库'),('数据与云服务','数据治理')}
            and hits and all(hit[0]==current for hit in hits)):
        return current,'待细分','','原行业保留'
    if len(hits)>1 or len(paths)>1:
        return (current if current in LABELS and current not in SPLIT else 'unknown','待细分','','多业务待核')
    if current in LABELS and current not in SPLIT and current!='unknown':
        return current,'待细分','','原行业保留'
    return *NONE,'主业待核'

def term_path(raw):
    if not raw:return
    raw=re.sub(r'(?<=[A-Za-z]) +(?=[一-龥])','',raw)
    if raw in TERMS:
        root,group,leaf=TERMS[raw]
        return root,group,'' if leaf==group else leaf
    if re.fullmatch(r'[\u4e00-\u9fff]{1,10}手术机器人',raw):
        return 'health','医疗器械与诊断',raw
    if re.fullmatch(r'[A-Za-z0-9\u4e00-\u9fff]{1,14}软件',raw) and not re.search('与|和|及|机器人|控制|诊断|嵌入|医疗器械|治疗|仿真|模型|算法|智能驾驶|操作系统|设计自动化',raw):
        return PATHS['06']
    return {'软件':PATHS['06'],'移动操作系统软件':PATHS['06.01'],'国产操作系统软件':PATHS['06.01'],
        '智能操作系统软件':PATHS['06.01'],'建筑信息模型软件':PATHS['06.04'],
        '企业 AI 软件':PATHS['06.03'],'企业 AI软件':PATHS['06.03'],'AI训练软件':PATHS['05.02'],
        '客户关系管理(CRM)':PATHS['06.03'],'大数据服务':PATHS['06.06'],'智能门锁':('devices','家庭终端','智能门锁'),
        '芯片半导体':PATHS['01'],'半导体':PATHS['01'],'集成电路':PATHS['01'],
        '新材料':PATHS['12'],'信息安全服务':PATHS['06.02'],'教育':PATHS['19'],
        '软件和信息技术服务':PATHS['06'],'智慧养殖':None,'机器人':PATHS['07'],
        '工业自动化':PATHS['07.04'],'新能源':PATHS['11'],'3C电子':PATHS['04']}.get(raw)

def approved_product_index():
    path=HERE/'profile-path-reviews.json'
    return load(path)['companies'] if path.is_file() else {}


def _paired_chip_title(key, decision, review):
    # An intro term alone identifies no role. Require the independently
    # reviewed full title from that exact page revision and the same path
    # from both the disclosure and title classifiers.
    from profile_subsectors import title_binding, headline_path
    if (not isinstance(review,list) or len(review)!=8
            or set(decision)!={'root','raw','legal','url','hash','group','direction','method','term'}
            or decision['method']!='intro' or decision['root']!='chips-computing'
            or decision['raw']!='芯片半导体' or decision['group']!='半导体'
            or decision['term']!=decision['direction'] or not isinstance(decision['term'],str)
            or not decision['term'].endswith('芯片') or review[4]!='芯片设计'):
        return
    title,pin=review[6:]
    if (title not in (decision['term']+'设计商',decision['term']+'研发商',decision['term']+'设计研发商')
            or headline_path(decision['root'],title)!=(decision['group'],decision['direction'])
            or pin!=title_binding(key,decision['root'],decision['raw'],decision['legal'],
                                  decision['url'],decision['hash'],title,decision['group'],decision['direction'])):
        return
    return title


def approved_product(key, name, root, raw, paths, decision, approvals):
    """Require an exact, still valid source binding and a reviewed output."""
    expected=approvals.get(key)
    if not expected or len(paths)!=1 or not decision:
        return False
    group,leaf=paths[0]
    if decision.get('method'):
        header=_paired_chip_title(key,decision,expected)
        if not header:
            return False
        expected=expected[:6]
    else:
        header=decision.get('headline') or ''
    # The conjunction joins two activities on one product. Keep the
    # full literal sentence, source digest and per-company approval checks.
    role_title=header
    if (leaf,header) in {('增材制造设备','增材制造设备研发与技术研发商'),
                         ('精细化学品','精细化学品研发与生产商')}:
        role_title=header.replace('与','')
    if ((root,raw,group,leaf)!=(decision.get('root'),decision.get('raw'),decision.get('group'),decision.get('direction'))
            or not decision.get('url') or not leaf or leaf not in header
            or re.search(r'代工|代理|经销|外包|客户|用于|投资|创投|产业园|方案|配套|服务|与|及|、|和',role_title)
            or not re.search(r'研发|设计|开发|研制|研产|制作|生产|制造',header)):
        return False
    if root=='chips-computing' and group=='半导体' and not re.search(r'设计|研发|开发|研制|研产',header):
        return False
    mapped=documented_product(root,group,leaf)
    if not mapped or expected!=[name,decision.get('hash'),decision['url'],*mapped]:
        return False
    from profile_subsectors import validate
    validate(decision,key)
    return True


# Issuer descriptions supplement, never replace, the verified product paths.
_ISSUER_FOCUS = {
    "158eb1dee154ba6eb0957123": [
        "宝兰德",
        "06.01",
        "中间件",
        "https://www.bessystem.com/about/info?p=106",
        "d80452331ec795c06b4cb83dbbc4ba2e76ede29440f8d0b90049d6f59a6fd7ba"
    ],
    "2bfc9bf1b32660765c83b0f8": [
        "芯源微",
        "01.03",
        "涂胶显影设备",
        "https://www.kingsemi.com/index.php/About/index",
        "dfbdd2ab3249c6146f4f35bd042dc45be6ae9c93bc62b44d693e220cf41866ee"
    ],
    "3191a36856702fcf092ff9c9": [
        "正元智慧",
        "06.04",
        "智慧校园软件",
        "https://www.hzsun.com/about",
        "7c0d9e8f1414e2982b066d703ad15b5cbdf2783d75b5dec2fee938789a7690e5"
    ],
    "1e808f48c3abddcb1cf7083c": [
        "图南股份",
        "12.01",
        "高温合金",
        "https://static.cninfo.com.cn/finalpage/2026-04-18/1225117116.PDF#page=2",
        "2844ddf4df6ac070f2fba1c1bf9771bc5742227fca3fcaee7f2916374e9583c2"
    ]
}


def issuer_focus(key, name, root, raw, rows, entry):
    record = _ISSUER_FOCUS.get(key)
    if not record:
        return
    expected, code, leaf, url, binding = record
    if (name != expected or entry.get('companyId') != key or entry.get('name') != name
            or entry.get('rootId') != root or entry.get('usingLastVerified')
            or PATHS[code][0] != root or not rows or any(r[0] != root for r in rows)
            or any(not p.get('factsVerified') or not p.get('pathVerified') for p in entry.get('products', []))):
        return
    identity = [name, root, raw, entry.get('status'), entry.get('inputFingerprint'),
                sorted([list(r) for r in rows])]
    if sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest() == binding:
        return (*PATHS[code][:2], leaf, '产品依据')


def classify_population(companies,tax,*,details=None,exclude=()):
    from sector_atlas import PROOFS
    from profile_subsectors import public_path,verified
    result={}
    from directory_paths import refine as refine_directory
    approvals=approved_product_index()
    for key,(root,raw,name,*_) in companies.items():
        products=verified(tax.get('companyClassifications',{}).get(key,{}))
        rows=products or [public_path(tax,key,root,raw)]
        paths=list(dict.fromkeys((g,d) for _,g,d in rows if g and g!='待细分'))
        decision=(details or {}).get(key,{})
        # Only an already projected, identity-bound source may supply the
        # crosswalk. Do not reinterpret an event review or an unrelated SKU.
        ready=(key not in exclude and not products and key in tax.get('companyLevels',{})
               and tax.get('companyClassifications',{}).get(key,{}).get('status')!='identity_conflict'
               and approved_product(key,name,root,raw,paths,decision,approvals))
        result[key]=resolve(key,name,root,raw,paths,PROOFS,translate=bool(ready))
        if (key not in exclude and not products and key in tax.get('companyLevels',{})
                and tax.get('companyClassifications',{}).get(key,{}).get('status')!='identity_conflict'):
            result[key]=refine_directory(result[key],key,name,root,raw,paths,decision,PATHS)
        if key in _ISSUER_FOCUS and key not in exclude:
            focus = issuer_focus(key, name, root, raw, rows, tax.get('companyClassifications', {}).get(key, {}))
            if focus:
                result[key] = focus
    return result

def level_receipt(companies,tax,primary):
    """Keep both taxonomies in one small audit index, outside the page load."""
    from profile_subsectors import public_path,depth
    paths={}
    lookup={}
    if companies.keys()!=primary.keys():
        raise ValueError('Incomplete primary index')
    for key,row in companies.items():
        industry=public_path(tax,key,*row[:2])
        visible=tuple(primary[key][:3])
        pair=((*industry,depth(*industry)),(*visible,depth(*visible,labels=LABELS)))
        lookup[key]=paths.setdefault(pair,len(paths))
    return dict(run=os.getenv('GITHUB_RUN_ID','local'),paths=list(paths),lookup=lookup)


# A broad directory label can appear when a legal name first gains an alias.
# Keep these event-bound paths only while the exact, reviewed source still applies.
EVENT_PATHS = {
    '1ef5587af386ec44388bbde2': (
        'fb76c96784cae8b73380c524', '辽宁希泰科技有限公司', '希泰科技',
        ('industrial','生产设备',''), '08.03', '焊接波纹管', 'https://www.weldedbellows.cn/'),
    '13ec52a1714c9842a2b4aca5': (
        '0827bfcadf6928bec77e8ab0', '华科冷芯（上海）动力科技有限公司', '华科冷芯',
        ('industrial','生产设备',''), '08.03', '液冷微型泵', 'https://www.sxvca.org.cn/newsinfo/11222011.html'),
    '3b79c6a056f4034f35efd5fb': (
        '1ef7940d2e9dddd0e9a1685f', '沂普光电（福建）有限公司', '沂普光电',
        ('devices','待细分',''), '08.02', '光学仪器', 'https://m.pedaily.cn/vc/company/33415.html'),
    'bc19e096d1eb8681b0242169': (
        '39e1f2bb15682a1d4e6dd1e0', '深圳市克洛诺斯科技股份有限公司', '克洛诺斯',
        ('industrial','生产设备',''), '07.02', '直线电机运动平台', 'https://m.pedaily.cn/vc/company/196964.html'),
}


from issuer_review import reviews as issuer_reviews
ISSUER_PATHS = {g['canonical']:(g['name'],g['pathReview']) for g in issuer_reviews() if 'pathReview' in g}


def refine(current, profile, entry, *, key=None, name=None):
    """Narrow an unresolved path without replacing independently verified products."""
    from profile_subsectors import depth, verified
    code=profile.get('code')
    if not code or profile.get('pending'):
        return current
    root,group,_=PATHS[code]
    leaf=profile.get('leaf','')
    if not profile.get('sources') or (leaf and depth(root,group,leaf,labels=LABELS)!=3):
        raise ValueError('Missing financing profile evidence or invalid parent')
    old,second,third,reason=current
    if reason=='多业务待核':
        # Independent product lines can support only their common path.
        products=verified(entry)
        mapped=[term_path(d) or PATHS.get(GROUPS.get(g)) for _,g,d in products]
        if not mapped or not all(m and m[0]==root for m in mapped):
            return current
        if any(m[1]!=group for m in mapped):
            group='待细分'
        leaf=''
    known=depth(old,second,third,labels=LABELS)
    if key in ISSUER_PATHS and not entry.get('products'):
        alias, pin = ISSUER_PATHS[key]
        if (name == alias and list(current) == pin['prior']
                and not (entry.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                and profile.get('codeEvent') == profile.get('businessEvent') == pin['event']
                and (code,leaf) == (pin['code'],pin['leaf']) and pin['url'] in profile['sources']):
            return root,group,leaf,'融资公司资料'
    # Preserve the reviewed December path across the legal-identity redirect.
    # The older directory term is generic. A product or another path takes precedence.
    if (key=='389ac181c964e07e52fe4021' and name=='拓领博泰' and not entry
            and current==('health','药物与生物制品','生物医药','档案业务')
            and profile.get('codeEvent')==profile.get('businessEvent')=='464452a9aac0c264af417759'
            and (code,leaf)==('13.01','自身免疫疾病药物')
            and 'https://m.pedaily.cn/first/201157.shtml' in profile['sources']):
        return root,group,leaf,'融资公司资料'
    if key in EVENT_PATHS and reason=='档案产品线' and not entry.get('products'):
        eid, legal, alias, broad, reviewed, detail, url = EVENT_PATHS[key]
        if (current[:3]==broad and name==alias and entry.get('companyId')==key
                and entry.get('name') in (legal,alias)
                and not (entry.get('diagnostics') or {}).get('counts',{}).get('ambiguousMatches')
                and profile.get('codeEvent')==profile.get('businessEvent')==eid
                and (code,leaf)==(reviewed,detail) and url in profile['sources']):
            return root,group,leaf,'融资公司资料'
    if known and old!=root:
        # Only an exact event-bound review may supersede an unrefined legacy root.
        if (known!=1 or profile.get('reviewedRoot')!=old or verified(entry)
                or reason not in ('原行业保留','档案产品线','档案业务')
                or len(set(profile.get('sectorSources',[])))<2):
            return current
    if known>=2 and second!=group:
        return current
    if known>=depth(root,group,leaf,labels=LABELS):
        return current
    return root,group,leaf,'融资公司资料'


def profile_exclusions(profiles,ledger):
    """A search miss or a same-issuer location cannot supersede a signed product path."""
    excluded=set(ledger.get('publicationScope',{}).get('heldCompanies',[]))
    allowed={'area','areaEvent','basis','city','province','country','legal','sources'}
    for key,profile in profiles.items():
        proof=ledger.get('subsectorDecisions',{}).get(key,{})
        # A full run can add search diagnostics even when no source was
        # found. Ignore only that metadata. Any new claim still excludes.
        check=profile.get('officialCheck')
        if (isinstance(check,dict) and check.get('result')=='unresolved'
                and check.keys()<={'event','day','result','search','pages','providers'}
                and re.fullmatch('[a-f0-9]{24}',check.get('event','') or '')
                and re.fullmatch(r'\d{4}-\d{2}-\d{2}',check.get('day','') or '')
                and proof.get('hash') and proof.get('url')):
            profile={k:v for k,v in profile.items() if k!='officialCheck'}
            if not profile:
                continue
        if (profile.keys()<=allowed and profile.get('basis')=='主体名称属地'
                and profile.get('area') and profile.get('legal')
                and profile['legal']==proof.get('legal') and profile.get('sources')==[]
                and re.fullmatch('[a-f0-9]{24}',profile.get('areaEvent',''))):
            # classify_population still requires an exact reviewed name, hash,
            # profile URL, unchanged taxonomy decision and no product conflict.
            continue
        excluded.add(key)
    return excluded


def publish(records,players,save):
    """Only build derived indexes. No changes to identity, event or classifier input shards."""
    tax=load(records/'industry-taxonomy.json')
    companies={k:v for p in records.glob('industry-company-?.json') for k,v in load(p).items()}
    reviews=records/'financing-profiles.json'
    profiles=load(reviews) if reviews.exists() else {}
    source=HERE/'company-classifications.json'
    ledger=load(source) if source.exists() else {}
    excluded=profile_exclusions(profiles,ledger)
    result=classify_population(companies,tax,details=ledger.get('subsectorDecisions'),exclude=excluded)
    if profiles:
        for key,profile in profiles.items():
            if key in result:
                result[key]=refine(result[key],profile,tax.get('companyClassifications',{}).get(key,{}),
                                   key=key,name=companies[key][2])
    byroot=defaultdict(list)
    slots={}
    shards=defaultdict(dict)
    choices=defaultdict(set)
    for group in players.values():
        for p in group:
            k=p[0]
            slug,g,d,status=result[k]
            item=[*p, *([''] if len(p)==6 else []), g,d,status]
            byroot[slug].append(item)
            # Use the full canonical ID to index search and profile views.
            slot=slots.setdefault((slug,LABELS[slug],g,d,status),len(slots))
            shards[k[0]][k]=slot
            if g!='待细分':choices[slug].add((g,d))
    refs={}
    paths=list(slots)
    from sector_atlas import PROOFS
    for prefix in '0123456789abcdef':
        shard=shards[prefix]
        rows={}
        for k,i in shard.items():
            row=paths[i]
            if row[4]=='产品依据':
                url = _ISSUER_FOCUS[k][3] if k in _ISSUER_FOCUS else (SOURCES[k][3] if k in SOURCES else PROOFS[k][0])
                row=(*row,url)
            rows[k]=row
        refs[prefix]=dump(records/f'primary-{prefix}.json',rows)
    # Same IDs as the company directory. No extra full company payload on initial page load.
    lookup={k:i for shard in shards.values() for k,i in shard.items()}
    for slug in LABELS:
        save('players-v2-'+slug,byroot[slug])
    search={title:sorted({g for g,d in choices[s]}) for s,title in LABELS.items()}
    rev=dump(records/'primary-index.json',dict(paths=paths,lookup=lookup))
    displayed={k:(paths[i][0],*paths[i][2:4]) for k,i in lookup.items()}
    dump(records/'classification-levels.json',level_receipt(companies,tax,displayed))
    manifest=records/'manifest.json'
    preview={}
    if manifest.exists():
        years=load(manifest).get('years',[])
        if years:
            for item in load(records/('search-'+str(years[0])+'.json'))[:24]:
                cid=item[11].partition('?id=')[2]
                preview[cid]=paths[lookup[cid]]
    info=dict(version=VERSION,roots=LABELS,subs=search,revision=rev,refs=refs,preview=preview)
    save('primary',info)
    return result,choices

def published(records):
    p=records/'primary-index.json'
    if not p.exists():return {}
    data=load(p)
    return {k:data['paths'][i] for k,i in data['lookup'].items()}
