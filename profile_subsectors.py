"""Evidence-backed paths for CURRENT companies only. Never rewrite dated events or product facts."""
from collections import Counter, defaultdict
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import time

from industry_taxonomy import classify, ROOT_DISPLAY, INDEX, ALIASES
from profile_evidence import LEGAL, PE, KR, direct_page, normalized_name
from sector_taxonomy import classify_sector

from profile_business import product, archive_object, concrete, disclosure_product
from profile_sources import valid as valid_proof
import directory_paths

VERSION = '2026-12-15.4'
# Broad source labels can narrow a primary sector, never imply a product.
GROUPS = {
    'chips-computing': {'半导体':'芯片半导体 半导体 集成电路 第三代半导体', '芯片设计':'芯片设计 集成电路设计',
                        '算力系统':'数据中心基础设施', '设备与材料':'半导体设备与材料'},
    'health': {'生物技术':'生物技术', '药品与生物制品':'医药研发 创新药研发',
               '数字医疗':'数字医疗', '医疗软件与研发服务':'医疗软件'},
    'industrial': {'轻工制造':'轻工制造', '先进制造':'先进制造', '工业自动化':'工业4.0 工业自动化',
                   '生产装备':'智能制造装备 工程机械 高端装备', '航空制造':'航空制造'},
    'materials': {'新材料':'新材料', '基础材料与化工':'金属材料 农业化工', '功能材料':'电子材料'},
    'energy-environment': {'新能源':'新能源', '环境保护':'环保 环境保护', '储能与电池':'电池材料 储能 新型储能'},
    'communications-electronics': {'物联网':'物联网','电子器件':'光电子器件','通信设备与网络':'5G'},
    'software-enterprise': {'管理与行业软件':'企业软件 企业AI软件', '开发工具与基础设施':'开发者工具 软件基础设施 开发工具',
                            '网络与信息安全':'信息安全', '企业运营服务':'营销科技'},
    'education-talent': {'教育产品与服务':'教育 教育综合 阅读写作','人才服务':'人力资源科技'},
    'finance': {'金融科技':'金融科技 互联网金融','银行服务':'商业银行 银行与货币金融服务',
                '证券与交易服务':'综合证券服务 资本市场服务', '金融基础设施':'金融基础设施'},
    'consumer-retail': {'生活商品与服务':'母婴行业 本地生活服务 消费电子 智能家电',
                        '零售与交易平台':'新兴电商 零售','餐饮与食品':'食品饮料'},
    'internet-it': {'区块链':'区块链'},
    'aerospace': {'商业航天':'商业航天','动力与航空部件':'航空电子系统'},
    'agriculture-food': {'农业科技':'农业科技 农业技术 农业生物技术 数字农业','种植与养殖':'农牧业'},
    'auto-mobility': {'智能驾驶系统':'智能驾驶'},
    'logistics': {'运输与履约':'物流'},
    'tourism-hospitality': {'旅游与户外活动':'旅游户外 旅游出行','旅行产品与预订':'在线旅行 在线旅游',
                            '住宿与接待':'住宿服务 酒店运营'},
    'media': {'活动与互动平台':'体育运动','内容制作与发行':'新闻与出版 影视与广播电视 文学 影视制作'},
    'robotics-automation': {'自动化设备与集成':'工业机器人系统集成 工厂物流自动化', '模型与数据系统':'机器人训练数据'},
}
# Comparable subcategories explicitly supported by company-level labels. Generic
# 医药/医疗器械/游戏/建筑/机械设备 and pending AI delivery types deliberately stop early.
DETAILS = {
    'chips-computing': {
        '芯片设计':'AI计算芯片 AI训练推理芯片 传感器芯片 射频芯片 车规芯片 车载雷达芯片 AI芯片 GPU芯片 高速互联芯片 光互连芯片 AI语音芯片 微波及毫米波芯片 射频前端芯片 电源管理芯片 模拟集成电路 数模混合芯片 存储控制芯片 通信芯片 物联网芯片 图像传感器芯片 碳化硅功率半导体',
        '制造与封测':'晶圆制造 芯片封装测试 半导体封测',
        '设备与材料':'光刻胶 硅片 半导体硅片 半导体检测设备 半导体制程设备 刻蚀设备 CMP抛光材料 光刻机',
        '算力系统':'高性能计算平台 量子计算软件 数据中心基础设施'},
    'health': {
        '医疗器械与诊断':'医学影像 诊断试剂 植入式医疗器械 医疗级智能可穿戴设备 基因测序 分子诊断 体外诊断试剂 医学影像设备 介入医疗器械 心血管介入器械 内窥镜 手术器械 口腔医疗器械 血糖监测设备 骨科植入物',
        '药品与生物制品':'细胞治疗 基因治疗 小分子药物 仿制药 中药 核酸药物 中成药制剂 多肽药物 单克隆抗体药物 双特异性抗体 抗肿瘤药物 细胞治疗药物 抗体偶联药物 靶向药物',
        '诊疗与健康服务':'口腔医疗 互联网医疗 在线心理咨询 眼科医疗 专科医院',
        '医疗软件与研发服务':'临床研究服务 临床试验服务 医院管理软件 医疗信息系统 医学影像AI',
        '生物技术':'基因编辑平台'},
    'industrial': {'生产装备':'数控机床 机床 激光设备 激光加工设备 工业打印机 高端显微仪器 工业机器人 增材制造 工业检测设备 纺织机械 包装机械 注塑机 激光切割设备',
                   '工业软件与集成':'工业互联网 自动化产线 能源管理软件 工业自动化系统',
                   '零部件与材料加工':'精密传动 工业陶瓷 精密铸件 工业轴承'},
    'energy-environment': {'发电与能源开发':'风电 核能 地热能 水力发电 工业余热发电 钙钛矿光伏 光伏电池 光伏组件',
                           '储能与电池':'动力电池 电池电解液 储能系统 储能电池 锂电池 锂离子电池 钠离子电池 锂电池正极材料 户用储能 电池管理系统 锂电池负极材料 液流电池',
                           '燃料与资源循环':'可持续航空燃料 电池回收 污水处理 再生资源回收 固废处理 工业水处理 废水处理 动力电池回收',
                           '供能与公用设施':'电网设备 充电基础设施 充电桩'},
    'materials': {'功能材料':'高温超导材料 电子功能陶瓷 电子胶黏剂 钠离子电池材料 燃料电池催化材料 柔性玻璃 固态电池电解质 碳纤维复合材料 光学薄膜 光刻胶',
                  '基础材料与化工':'生物基化学品 钛及钛合金材料 有色金属合金制造'},
    'communications-electronics': {'通信设备与网络':'射频测试设备 物联网模组 卫星通信设备 光通信设备 5G通信模组',
                                   '电子器件':'光学传感器 柔性压力传感器 射频器件 光通信激光器 量子磁场传感器',
                                   '消费与智能终端':'联网家用监控摄像机 智能手机研发与销售 智能穿戴设备 电子书阅读器 智能眼镜 智能手表 智能音箱 虚拟现实头显'},
    'software-enterprise': {'管理与行业软件':'财税软件 协同办公 财务软件 ERP CRM 人力资源软件 营销自动化 电商软件 客户服务软件 科学计算软件 仿真软件 供应链管理软件',
                            '数据与云服务':'数据治理 数据仓库 容器云 数据治理平台 数据分析平台 云存储',
                            '网络与信息安全':'数据安全 身份认证 云安全 安全审计 安全运营平台',
                            '开发工具与基础设施':'软件开发工具'},
    'finance': {'支付与清算':'移动支付 支付清算', '保险与风险服务':'保险经纪',
                '信贷与资产服务':'消费金融 融资租赁 财富管理 资产管理 汽车金融 信托管理',
                '金融数据与软件':'金融信息服务 保险软件','银行服务':'城市商业银行 农村商业银行',
                '证券与交易服务':'证券经纪与承销 国有产权交易服务'},
    'consumer-retail': {'零售与交易平台':'B2C电商 B2B电商 C2C电商 跨境电商 生鲜电商 二手时尚电商 农业电商 农产品电子商务 服装零售',
                        '餐饮与食品':'餐饮连锁 咖啡 中式糕点 营养补充品 功能营养食品 功能性食品',
                        '生活商品与服务':'护肤 IP玩具 时尚配饰 潮玩IP 宠物服务 宠物用品'},
    'agriculture-food': {'种植与养殖':'园林园艺 生猪育种与养殖 奶牛养殖与生鲜乳 水产养殖 种业 生猪种业 珍稀食用菌',
                         '农资与装备':'农业机械 农用无人机 生物肥料','食品加工与检测':'食品安全检测 葡萄酒酿造 乳制品'},
    'logistics': {'运输与履约':'冷链 跨境物流 城市配送 港口运营 快递收发','供应链软件':'仓储管理软件 货运物流软件 港口物流软件',
                  '仓储与供应链服务':'仓储服务 农产品供应链'},
    'aerospace': {'飞行器与整机':'无人机 电动垂直起降航空器 通用航空器 商用卫星制造',
                  '航天运营与在轨服务':'商业航天发射 卫星通信 卫星测运控 卫星导航服务 卫星遥感数据服务',
                  '动力与航空部件':'航空发动机零部件 航空精密零部件 卫星通信载荷 航天推进系统'},
    'tourism-hospitality': {'住宿与接待':'短租管理平台 精品酒店','旅行产品与预订':'亲子旅行 定制旅行 出境旅行服务 商旅预订与交通贵宾厅'},
    'media': {'活动与互动平台':'体育赛事 电子竞技', '内容制作与发行':'动漫 直播 出版发行 电视剧制作与发行 广播电视节目制作 移动游戏研发 手机游戏研发与运营 网络游戏研发与运营 在线视频平台'},
    'education-talent': {'教育产品与服务':'在线教育 职业教育 早幼教 素质教育 体育培训 语言培训 留学教育 K12 在线英语学习 在线练习题库',
                         '人才服务':'招聘服务 职业招聘 在线招聘与人才信息服务'},
    'property-construction': {'开发与工程':'医药洁净工程 住宅开发 产业地产开发 消防系统工程 家装 保障房开发运营',
                              '物业与交易服务':'房地产中介 物业管理 二手房房源信息服务 长租公寓',
                              '建筑软件与供应链':'建筑项目管理软件 装配式建筑供应链平台'},
    'auto-mobility': {'整车与零部件':'新能源汽车 车载系统 车载显示 电动两轮车 汽车减振器 新能源汽车零部件 汽车座椅 汽车电子控制器',
                      '智能驾驶系统':'辅助驾驶 自动驾驶系统','车辆流通与服务':'共享出行 二手车 网约车 出租车叫车平台 新能源汽车分时租赁'},
    'internet-it': {'网络与系统基础设施':'卫星宽带网络 网络虚拟化与软件定义网络 网络用户身份管理',
                    '开发与应用服务':'移动社交应用 云视频会议 网站设计工具 日历与个人效率应用'},
    'robotics-automation': {'核心零部件':'机器人关节模组 机器人力传感器 机器人执行器 机器人仿生面部',
                            '机器人整机':'移动机器人 农业搬运机器人 建筑机器人 足式机器人 陪伴机器人',
                            '机器人运营服务':'商用机器人租赁 机器人租赁','自动化设备与集成':'实验室自动化 科研实验室自动化 工业机器人产线集成',
                            '感知与控制系统':'机器人视觉感知 工业3D机器视觉 工业机器人集群控制'},
}


def index(groups):
    result = {}
    for root, entries in groups.items():
        for group, words in entries.items():
            for word in words.split():
                if result.setdefault((root,word),group) != group or INDEX.get(root,{}).get(word,group) != group:
                    raise ValueError('Conflicting company category '+word)
    return result


FAMILY = index(GROUPS)
PRODUCT = index(DETAILS)
# A complete archived activity may describe both indexes. Keep its literal
# wording and require agreement with the independently assigned product code.
# Never apply this crosswalk to a headline, investor name or incidental mention.
_ARCHIVE_PRODUCTS = {
    'chips-computing': {
        '01.01': ('半导体', '全功能GPU 数据中心安全与管理芯片 模拟及混合信号芯片'),
        '01.02': ('制造与封测', '车规芯片测试 模拟芯片制造'),
        '01.03': ('设备与材料', 'MEMS晶圆测试探针卡'),
        '02.01': ('算力系统', '企业级磁盘阵列与存储设备'),
        '02.02': ('算力系统', '数据中心建设与运营 政企数据中心运营 算力基础设施浸没式液冷'),
        '02.03': ('算力系统', 'GPU云计算 算力运营与云计算平台 GPU云与算力基础设施'),
    },
    'communications-electronics': {
        '03.01': ('通信设备与网络', '通信网络配套设备 量子通信网络 光纤接入无源器件 通信网络规划与工程设计 融合通信与指挥调度系统'),
        '03.04': ('通信设备与网络', '北斗导航通信模块'),
        '04.01': ('消费与智能终端', '智能穿戴与语音交互硬件'),
        '04.02': ('消费与智能终端', '智能音箱与家庭交互终端'),
        '04.03': ('消费与智能终端', '身份认证终端'),
    },
    'internet-it': {
        '03.01': ('网络与系统基础设施', '互联网接入服务 教育科研网络运营'),
        '16.03': ('开发与应用服务', '社交媒体平台'),
    },
    'education-talent': {'18.04': ('人才服务', '人力资源服务与劳务派遣')},
    'software-enterprise': {
        '06.01': ('开发工具与基础设施', '开发运维平台'),
        '06.02': ('网络与信息安全', '身份安全 身份与密码管理 声纹识别与身份认证 企业内容与文件安全'),
        '06.03': ('管理与行业软件', '人力资源SaaS与协同办公 会计与税务软件 企业费控与财务流程自动化 企业资源计划与在线管理软件 客服工单与服务流程自动化SaaS'),
        '06.04': ('管理与行业软件', '广电与运营商视频软件 产业园区数据与招商软件 智慧城市系统与软件 电商搜索与营销软件 摄影测量与三维测绘软件 金融行业软件与数字化服务 工业仿真与注塑CAE软件 工业研发与管理软件'),
    },
}


def archive_products():
    codes = json.loads(Path(__file__).with_name('industry-terms.json').read_bytes())
    table = {}
    for root, families in _ARCHIVE_PRODUCTS.items():
        for code, (group, terms) in families.items():
            for term in terms.split():
                if (codes.get(term) != code or (root, term) in table
                        or PRODUCT.get((root, term), group) != group):
                    raise ValueError('Conflicting archive term ' + term)
                table[root, term] = group
    return table


ARCHIVE_PRODUCTS = archive_products()
PENDING = re.compile('待归类|待细分|待核|待确认|待定位|未知|未分类|^其他$')


def depth(root, group='', direction='', *, labels=ROOT_DISPLAY):
    if root not in labels or root == 'unknown':
        return 0
    if not group or group == labels[root] or PENDING.search(group):
        return 1
    if not direction or direction in (group, labels[root]) or PENDING.search(direction):
        return 2
    return 3


# Whole noun phrases. Modifiers can qualify an item, never supply its category.
# Capture only a comparable product, not the publisher's marketing copy.
NOUN_RULES = {
    'health': {
        '医疗器械与诊断': (
            r'(?:生物|免疫|核酸|分子|体外|临床|病原|肿瘤|快速|医用|精准)?(诊断试剂)',
            r'(?:POCT|即时)(诊断产品|诊断设备|诊断试剂)',
            r'(?:循环|心血管|神经|外周血管|冠脉)?(介入医疗器材|介入医疗器械|介入器械)',
            r'(?:微创|医用|高精度|智能|一次性|便携式)?(给药装置|微创手术器械|医疗内窥镜|手术器械|监护仪|血糖仪|制氧机|呼吸机|心电监测设备|X射线平板探测器|超声诊断设备|生物传感器|心脏瓣膜|骨科植入物|人工关节|眼科医疗器械|口腔医疗器械|助听器|康复训练设备|基因测序仪|质谱仪|隐形眼镜|医学影像设备)'),
        '生物技术': (r'(?:高通量|微流控|重组|工业用)?(生物芯片|微流控芯片|特种酶|基因编辑工具|基因测序平台|细胞培养基|科研试剂|生物反应器)',),
        '药品与生物制品': (
            r'(?:靶向|新型|创新|小分子|长效)?(抗肿瘤|抗病毒|抗感染|降糖|抗癌|降脂|心血管|自身免疫性疾病|罕见病|眼科|神经系统)(?:治疗)?(?:新药|创新药|药物)',
            r'(?:新型|创新|治疗性|重组|长效)?(单抗药物|双抗药物|蛋白药物|多肽药物|抗体药物|细胞治疗药物|基因治疗药物|核酸药物|人用疫苗|肿瘤疫苗|mRNA疫苗|动物疫苗|生物类似药)'),
        '诊疗与健康服务': (r'(?:连锁|专业)?(口腔|眼科|肿瘤|儿科|妇产|精神)(?:专科)?(?:医疗|诊疗|医院)',),
    },
    'industrial':{
        '生产装备': (r'(?:台式|工业级|工业|高端|智能|精密|高精度|自动化|全自动|三维|3D)?(扫描电子显微镜|电子显微镜|光电仪器|光谱仪|量子测控仪器|数控系统|数控机床|激光器|半导体检测设备|真空设备|激光加工设备|焊接设备|锂电设备|锂电池生产设备|光伏设备|智能仓储设备|工业相机|机器视觉设备|自动化产线|测量仪器|工业传感器|工业控制器|工业电机|伺服电机|工业泵|压缩机|增材制造设备|3D打印机)',),
        '零部件与材料加工': (r'(?:高精密|高性能|精密|汽车用|工业用)?(辐射加工|压铸件|电磁线|密封件|紧固件|陶瓷零部件|工业轴承|齿轮箱|轴承|金属粉末|齿轮|滚珠丝杠|液压元件|减速器)',),
    },
    'chips-computing':{
        '设备与材料': (r'(?:高纯|高端|先进|新型|超高纯|高精度)?(半导体光掩模|光掩模|半导体射频电源|半导体检测设备|半导体测试设备|晶圆检测设备|半导体量测设备|半导体清洗设备|半导体封装设备|半导体刻蚀设备|薄膜沉积设备|离子注入机|半导体硅片|硅晶圆|存储产品测试设备|内存存储产品测试设备|光刻胶|电子特气|电子特种气体|碳化硅衬底|碳化硅晶圆|氮化镓外延片|氧化镓半导体材料|半导体抛光材料)',),
        '制造与封测': (r'(?:半导体|集成电路|芯片)?(晶圆中道加工|晶圆测试|晶圆制造|晶圆代工|封装测试|先进封装)',),
        '半导体': (r'(?:5G|高性能|高端|车规级|低功耗|超低功耗|高精度|高频|中高频|新一代|国产){0,2}(体声波滤波器芯片|滤波器芯片|射频前端模组|激光雷达芯片|光通信芯片|通信芯片|毫米波芯片|毫米波雷达芯片|电源管理芯片|模拟芯片|数模混合芯片|传感器芯片|存储芯片|计算芯片|AI芯片|AI推理芯片|音频芯片|GPU芯片|功率器件|碳化硅功率器件|氮化镓功率器件|光芯片|处理器芯片|控制器芯片|微控制器|MCU芯片|光电探测器)',),
    },
    'materials':{
        '功能材料': (r'(?:电子级|电子|高纯|高性能|高端|新型|先进|新能源|高分子|高强度|特种)?(电子浆料|导电浆料|光伏银浆|碳纳米材料|碳纳米管|石墨烯材料|碳纤维|碳纤维复合材料|陶瓷基复合材料|吸波材料|导热材料|超导材料|功能薄膜|光学薄膜|半导体硅片|压电材料|永磁材料|稀土永磁材料|钕铁硼永磁材料|闪蒸纺超材料|工程塑料|光刻胶|聚酰亚胺薄膜|固态电解质|锂离子电池正极材料|锂电池正极材料|锂电池负极材料|锂电池隔膜|电池电解液|锂电池电解液|胶粘剂|胶黏剂|生物可降解材料)',),
        '基础材料与化工': (r'(?:高纯|新型|工业用|高性能)?(稳定化学同位素|精细化学品|煤基合成油|催化剂|有机硅材料|铝合金材料|钛合金粉末|金属粉末|水性涂料|工业涂料|特种气体)',),
    },
    'energy-environment':{
        '储能与电池': (r'(?:新型|高性能|工商业|户用|分布式|汽车)?(动力电池|动力电池储能系统|储能系统|储能变流器|锂电池|锂离子电池|固态电池|钠离子电池|液流电池|氢燃料电池|钠电池|电池管理系统|正极材料|负极材料|锂电池隔膜|电池电解液|全钒液流电池储能介质)',),
        '发电与能源开发': (r'(?:新型|高效|分布式|海上|户用)?(光伏组件|光伏逆变器|光伏电池|钙钛矿太阳能电池|光伏电站|风力发电机|风电叶片|风力发电|生物质发电|生物质能|太阳能电池)',),
        '燃料与资源循环': (r'(?:工业|市政|生活|MBBR)?(固废处理|固废处理资源化|污水处理|废水处理|垃圾焚烧发电|餐厨垃圾处理|废气治理|动力电池回收|废旧电池回收|再生资源回收|电解水制氢)',),
        '供能与公用设施': (r'(?:智能|新能源|电动汽车)?(充电桩|充电设备|充电站|换电站|高压直流配电|水务运营|水务综合运营|配电设备|智能电表)',)
    },
    'communications-electronics':{
        '消费与智能终端': (r'(?:智能|高清|家用|消费级)?(视频监控设备|监控摄像机|智能眼镜|智能手表|智能音箱|无线耳机|AR眼镜|VR头显|AR潜水面罩|智能门锁|智能家居设备|可穿戴设备|运动相机)',),
        '电子器件': (r'(?:高精度|高端|精密|微型)?(光学镜头|声学器件|光学传感器|图像传感器|温度传感器|压力传感器|光通信模块|连接器|射频器件|电子连接器|印制电路板|柔性电路板|显示面板|激光二极管|光电探测器)',),
        '通信设备与网络': (r'(?:5G|卫星|无线)?(通信模组|物联网模组|光模块|通信天线|通信温控|光通信设备|射频测试设备|网络交换机)',)
    },
    'software-enterprise':{
        '数据与云服务': (r'(?:智能化|智能|企业级|分布式|云原生|开源)?(云计算平台|大数据挖掘分析软件|数据治理平台|数据分析软件|数据库|容器云|云存储平台|数据仓库|数据管理软件|数据可视化软件)',),
        '管理与行业软件': (r'(?:企业级|智能|工业|云端|在线)?(维修管理软件|设备管理软件|财务管理软件|客户关系管理软件|供应链管理软件|仿真软件|设计软件|研发管理软件|仓储管理软件|财税软件|人力资源管理软件|电子签名|协同办公软件|生产管理软件|CAD软件|ERP软件|CRM软件)',)
    },
    'aerospace':{
        '航天运营与在轨服务': (r'(卫星在轨服务|在轨服务|卫星测运控|卫星遥感|卫星通信|卫星导航服务|卫星数据服务)',),
        '动力与航空部件': (r'(?:航天|航空|民用|卫星|火箭)?(液体火箭发动机|火箭发动机|航空发动机|卫星推进系统|卫星通信载荷|航空发动机零部件|机载电子设备|航天激光通信)',)
    },
    'auto-mobility':{'整车与零部件':(r'(?:智能|车载|新能源汽车|汽车|车规级)?(电驱系统|汽车座椅|智能座舱|电动两轮车|车载显示屏|激光雷达|毫米波雷达|车载摄像头|车联网终端|汽车芯片|自动驾驶域控制器)',)},
    'consumer-retail':{'餐饮与食品':(r'(?:特色|休闲|健康|速冻)?(方便食品|烘焙食品|乳制品|咖啡饮品|预制菜|植物蛋白饮料|功能性食品|冷冻食品|连锁餐饮)',)},
    'property-construction':{'开发与工程':(r'(?:家庭|住宅|商业空间)?(装修装饰|建筑设计|园林工程|消防工程|装配式建筑)',)},
    'robotics-automation':{'机器人整机':(r'(?:智能|商用|家用|自主|水下)?(清洁泳池机器人|泳池清洁机器人|智能割草机器人|物流搬运机器人|焊接机器人|巡检机器人|配送机器人|手术机器人|清洁机器人|陪伴机器人|康复机器人|农业机器人|采摘机器人|四足机器人|人形机器人)',)},
}
NOUNS={root:[(g,re.compile(p)) for g,patterns in families.items() for p in patterns]
       for root,families in NOUN_RULES.items()}
ROLE=re.compile(r'(?:(?:研发|设计|研制|生产|制造|销售|产销|研产销|开发){1,3}(?:服务)?|供应|提供|服务提供|服务|运营)商?$')


def specialty(root, term):
    paths=set()
    for group,pattern in NOUNS.get(root,()):
        match=pattern.fullmatch(term)
        if not match:
            continue
        word=match[1]
        if group=='药品与生物制品' and word in ('抗肿瘤','抗病毒','抗感染','降糖','抗癌','降脂','心血管','自身免疫性疾病','罕见病','眼科','神经系统'):
            word+='药物'
        if word in ('口腔','眼科','肿瘤','儿科','妇产','精神') and group=='诊疗与健康服务':
            word+='医疗'
        if word in ('诊断产品','诊断设备','诊断试剂') and term.startswith(('POCT','即时')):
            word='即时诊断'
        if word=='清洁泳池机器人':
            word='泳池清洁机器人'
        # Reuse existing terminology when a modifier is removed.
        paths.add((PRODUCT.get((root,word),INDEX.get(root,{}).get(word,group)),word))
    if len(paths)==1:
        return paths.pop()


@lru_cache(maxsize=20000)
def source_path(root, raw, allow_typed=True):
    base = classify(root, raw)
    group, direction = base['group'], base['direction']
    label = ALIASES.get(raw,raw)
    if depth(root,group,direction)==3 or root in ('ai','unknown'):
        return group,direction
    if allow_typed and (root,raw) in ARCHIVE_PRODUCTS:
        destination = ARCHIVE_PRODUCTS[root,raw]
        if depth(root,group)<2 or group==destination:
            return destination,raw
    if (root,label) in PRODUCT:
        return PRODUCT[root,label],label
    path=specialty(root,label)
    if path and (depth(root,group)<2 or path[0]==group):
        return path
    typed=(product(root,label) or archive_object(root,label)) if allow_typed else None
    if typed and (depth(root,group)<2 or typed[0]==group):
        return typed
    if depth(root,group)<2 and (root,label) in FAMILY:
        return FAMILY[root,label],''
    return group,direction


def headline_path(root, headline):
    # One whole noun phrase only. No search inside descriptions or use of client industries.
    if not headline or len(headline)>48:
        return
    term = ROLE.sub('',headline.removeprefix('一家'))
    for word in (headline,term,term.removesuffix('产品'),term.removesuffix('技术')):
        group,direction = source_path(root,word,False)
        if depth(root,group,direction)==3:
            if group=='芯片设计' and '制造商' in headline and '研发' not in headline:
                return '半导体',direction
            return group,direction
    return product(root,headline) or concrete(root,headline,role=True)


@lru_cache(maxsize=1)
def title_reviews():
    path=Path(__file__).with_name('profile-industry-reviews.json')
    return json.loads(path.read_bytes())['companies'] if path.is_file() else {}


def title_binding(key, root, raw, legal, url, fingerprint, headline, group, direction):
    fields=[key,root,raw,legal,url,fingerprint,headline,group,direction]
    return sha256(json.dumps(fields,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


@lru_cache(maxsize=1)
def heading_holds():
    path=Path(__file__).with_name('profile-heading-holds.json')
    return json.loads(path.read_bytes()) if path.is_file() else {}


def heading_hold(key,root,raw,legal,fact):
    """Only suppress repeated review of an identical rejected title. Never approve a path."""
    item=heading_holds().get(key)
    if not item or not fact or fact.get('provider')!='direct' or fact.get('source')!=fact.get('url'):
        return
    reason,pin=item
    group=source_path(root,raw)[0]
    if title_binding(key,root,raw,legal,fact.get('url'),fact.get('row'),
                     fact.get('headline'),group,reason)==pin:
        return reason


# Nonstandard word boundaries in direct publisher titles. The final component
# is the complete remaining text, including punctuation. Never split a new
# title on a suffix alone. These forms still require an exact per-ID review.
REVIEWED_TITLE_FORMS = frozenset({
    ('industrial','生产装备','电机','研发制造商'),
    ('industrial','生产装备','电机','研发生产商'),
    ('industrial','生产装备','半导体供气设备','等研发商'),
    ('industrial','生产装备','增材制造设备','研发与技术研发商'),
    ('materials','基础材料与化工','精细化学品','研发与生产商'),
    ("auto-mobility", "整车与零部件", "汽车底盘系统零部件", "的研发商"),
    ('communications-electronics','通信设备与网络','光电子器件','等研发制造商'),
    ('auto-mobility', '车辆流通与服务', '汽配供应链', '龙头服务商'),
    ('consumer-retail', '零售与交易平台', '无人值守自助购物消费场景', '搭建商'),
    ('health', '医疗器械与诊断', '脑血管介入器械设备', '智能化研发商'),
    ('health', '诊疗与健康服务', '移动健康营养师', '服务平台'),
    ('property-construction', '开发与工程', '生态环境规划设计工程', '建设'),
    # Literal title boundaries reviewed against inbox 52419612557. Each also requires a per-company evidence pin.
    ('agriculture-food', '种植与养殖', '蔬菜产业及其相关服务', '商'),
    ('auto-mobility', '整车与零部件', '汽车座椅舒适系统', '方案集成与生产'),
    ('auto-mobility', '整车与零部件', '汽车自动变速箱研发测试', '技术服务'),
    ('auto-mobility', '整车与零部件', '汽车零部件制造', '商'),
    ('auto-mobility', '整车与零部件', '汽车零部件生产', '商'),
    ('auto-mobility', '整车与零部件', '汽车零部件研发制造', '商'),
    ('auto-mobility', '车辆流通与服务', '汽车产业的互联网平台', '服务供应商'),
    ('communications-electronics', '通信设备与网络', '军工工业特种通信装备', '研制批产'),
    ('communications-electronics', '通信设备与网络', '天线生产', '商'),
    ('communications-electronics', '通信设备与网络', '通讯设备产销', '商'),
    ('communications-electronics', '通信设备与网络', '通讯设备技术服务', '商'),
    ('consumer-retail', '零售与交易平台', '出版物批发零售', '商'),
    ('consumer-retail', '零售与交易平台', '化妆品销售及研发', '商'),
    ('consumer-retail', '零售与交易平台', '化妆品饰品销售', '商'),
    ('consumer-retail', '零售与交易平台', '大排量摩托车总经销', '商'),
    ('consumer-retail', '零售与交易平台', '尾货折扣连锁零售', '商'),
    ('consumer-retail', '零售与交易平台', '日用百货等商品销售', '商'),
    ('consumer-retail', '零售与交易平台', '日用百货食品润滑油销售', '商'),
    ('consumer-retail', '零售与交易平台', '珠宝箱包化妆品工艺美术品销售', '商'),
    ('consumer-retail', '零售与交易平台', '电子元器件授权分销', '商'),
    ('consumer-retail', '零售与交易平台', '白酒智能分量零售', '商'),
    ('consumer-retail', '零售与交易平台', '进出口电动两轮销售', '商'),
    ('consumer-retail', '零售与交易平台', '高品质酒水新零售', '商'),
    ('consumer-retail', '餐饮与食品', '企业团餐数字化平台', '服务'),
    ('energy-environment', '发电与能源开发', '煤炭供应链综合服务', '商'),
    ('energy-environment', '发电与能源开发', '矿产资源勘查及矿产品销售', '商'),
    ('finance', '保险与风险服务', 'AI数据驱动的健康险风险管理', '商'),
    ('finance', '保险与风险服务', '健康消费商业保险', '第三方服务商'),
    ('finance', '信贷与资产服务', '一站式家庭资产配置咨询', '商'),
    ('finance', '信贷与资产服务', '互联网金融', '服务供应商'),
    ('finance', '信贷与资产服务', '商业银行零售服务', '及中小企业服务'),
    ('finance', '信贷与资产服务', '手机炒股软件', '综合服务商'),
    ('finance', '支付与清算', 'POS机商户服务', '投放维护'),
    ('finance', '支付与清算', '电子货币虚拟产品交易兑换', '商'),
    ('health', '医疗器械与诊断', '医疗器械产销', '商'),
    ('health', '医疗器械与诊断', '医疗器械仪器制造销售', '商'),
    ('health', '医疗器械与诊断', '医疗器械制造', '商'),
    ('health', '医疗器械与诊断', '医疗器械技术服务', '商'),
    ('health', '医疗器械与诊断', '医疗器械生产', '商'),
    ('health', '医疗器械与诊断', '医疗器械生产经营', '商'),
    ('health', '医疗器械与诊断', '医疗器械研发', '商'),
    ('health', '医疗器械与诊断', '医疗器械研发生产', '商'),
    ('health', '医疗器械与诊断', '医疗器械销售', '商'),
    ('health', '医疗器械与诊断', '医疗技术服务及医疗器械产销', '商'),
    ('health', '医疗器械与诊断', '医疗设备制造', '商'),
    ('health', '医疗器械与诊断', '医疗设备技术研发', '商'),
    ('health', '医疗器械与诊断', '医疗设备研发制造', '商'),
    ('health', '医疗器械与诊断', '医疗设备综合服务', '商'),
    ('health', '医疗器械与诊断', '第一类医疗器械销售', '商'),
    ('health', '医疗器械与诊断', '高端医疗器械研发制造', '商'),
    ('health', '医疗器械与诊断', '高端医疗器械研发生产', '商'),
    ('health', '药品与生物制品', '中成药研制与生产', '商'),
    ('health', '药品与生物制品', '中药化学药物研发申报', '商'),
    ('health', '药品与生物制品', '人工智能赋能药物设计', '商'),
    ('health', '药品与生物制品', '创新药研发', '商'),
    ('health', '药品与生物制品', '医药产品研发', '商'),
    ('health', '药品与生物制品', '医药制造', '商'),
    ('health', '药品与生物制品', '医药生产', '商'),
    ('health', '药品与生物制品', '医药研发', '商'),
    ('health', '药品与生物制品', '小核酸药物早期研发', '商'),
    ('health', '药品与生物制品', '新型生物医药研发孵化', '商'),
    ('health', '药品与生物制品', '新药研发服务', '商'),
    ('health', '药品与生物制品', '生物制品研发生产', '商'),
    ('health', '药品与生物制品', '生物医药技术研发', '商'),
    ('health', '药品与生物制品', '生物医药技术研发制造', '商'),
    ('health', '药品与生物制品', '生物医药研发', '商'),
    ('health', '药品与生物制品', '生物药品制造', '商'),
    ('health', '药品与生物制品', '生物药品研发生产', '商'),
    ('health', '药品与生物制品', '药品批发配送', '批发商'),
    ('health', '药品与生物制品', '药品生产批发零售', '商'),
    ('health', '药品与生物制品', '药品研发制造销售', '商'),
    ('health', '药品与生物制品', '药品销售', '商'),
    ('health', '药品与生物制品', '药物研发', '商'),
    ('health', '药品与生物制品', '药物研发服务', '商'),
    ('health', '药品与生物制品', '藏药材种植深加工', '及销售'),
    ('health', '诊疗与健康服务', '健康管理个性化诊疗', '服务'),
    ('health', '诊疗与健康服务', '医疗影像服务', '商'),
    ('health', '诊疗与健康服务', '肿瘤分子诊断', '研发与服务商'),
    ('health', '诊疗与健康服务', '血液病及肿瘤治疗', '商'),
    ('materials', '基础材料与化工', '废旧金属贸易', '商'),
    ('materials', '基础材料与化工', '有色金属矿采选', '商'),
    ('materials', '基础材料与化工', '稀有金属开采冶炼加工', '贸易商'),
    ('materials', '基础材料与化工', '金属制品研发技术服务', '商'),
    ('materials', '基础材料与化工', '金属结构制造', '商'),
    ('media', '内容制作与发行', '影视内容版权分销', '商'),
    ('media', '内容制作与发行', '影视剧制作发行', '投资商'),
    ('media', '内容制作与发行', '影视游戏版权运营及发行', '商'),
    ('property-construction', '开发与工程', '城市公共交通工程建设', '商'),
    ('property-construction', '开发与工程', '房产开发', '商'),
    ('property-construction', '开发与工程', '房地产开发及建筑工程', '服务'),
    ('property-construction', '开发与工程', '房地产开发工程项目建设', '商'),
    ('property-construction', '开发与工程', '港口码头及航道疏浚工程施工', '商'),
    ('property-construction', '开发与工程', '高铁基础设施建设', '商'),
    ('property-construction', '物业与交易服务', '商业地产投资及管理', '服务'),
    ('software-enterprise', '企业运营服务', '办公基础设施', '与综合服务运营商'),
    ('software-enterprise', '网络与信息安全', '互联网威胁情报与业务安全', '服务'),
    ('software-enterprise', '网络与信息安全', '数据防泄密解决方案', '及服务提供商'),
    ('software-enterprise', '网络与信息安全', '网络安全技术研发人才培养', '商'),
    ('auto-mobility', '整车与零部件', '整车制造', '商'),
    ('consumer-retail', '零售与交易平台', '地板销售', '商'),
    ('energy-environment', '发电与能源开发', '矿产资源开采', '商'),
    ('health', '药品与生物制品', '连锁医药零售', '商'),
    ('health', '医疗器械与诊断', '医疗用品制造', '商'),
    ('health', '药品与生物制品', '药品生产制造', '商'),
    ('materials', '基础材料与化工', '钢结构产品', '智能化生产商'),
    ('property-construction', '开发与工程', '混凝土生产', '商'),
    ('auto-mobility', '车辆流通与服务', '汽车智能诊断', '领域供应商'),
    ('energy-environment', '供能与公用设施', '电力生产销售水电开发', '商'),
    ('health', '医疗器械与诊断', '医疗器械生产销售', '商'),
    ('health', '医疗器械与诊断', '医疗器械研发生产销售', '商'),
    ('health', '医疗器械与诊断', '给药器械', '研发制造及方案服务商'),
    ('health', '药品与生物制品', '兽药生产', '商'),
    ('health', '药品与生物制品', '医药CXO CDMO', '服务商'),
    ('health', '药品与生物制品', '医药仿制药创新药', '研发引进商'),
    ('health', '药品与生物制品', '新药研发', '商'),
    ('health', '药品与生物制品', '药品研发生产销售', '商'),
    ('health', '药品与生物制品', '药物研发制造', '商'),
    ('materials', '基础材料与化工', '钢铁制造', '商'),
    ('agriculture-food', '种植与养殖', '桃品种种植', '商'),
    ('agriculture-food', '种植与养殖', '种子生产加工推广', '商'),
    ('consumer-retail', '零售与交易平台', '电助力自行车经销', '商'),
    ('consumer-retail', '零售与交易平台', '男装皮具经销', '商'),
    ('consumer-retail', '零售与交易平台', '食用农产品加工批发', '商'),
    ('energy-environment', '供能与公用设施', '配售电及电力供应', '商'),
    ('health', '医疗器械与诊断', '医疗器械生产销售租赁', '商'),
    ('health', '诊疗与健康服务', '慢性肾病全病程管理', '服务'),
    ('health', '诊疗与健康服务', '骨科医疗综合服务', '商'),
    ('materials', '基础材料与化工', '铋金属冶炼加工', '商'),
    ('property-construction', '开发与工程', '房地产开发及产业园运营', '商'),
    ('property-construction', '开发与工程', '房地产开发建设经营', '商'),
    ('property-construction', '开发与工程', '房地产开发经营', '商'),
    ('software-enterprise', '网络与信息安全', 'AI Agent大模型安全平台', '服务商'),
    ('tourism-hospitality', '住宿与接待', '生态温泉酒店', '综合服务商'),
    ('consumer-retail', '零售与交易平台', '纺织品进出口贸易', '商'),
    ('energy-environment', '新能源', '消费者端储能产品', '品牌商'),
    ('health', '生物技术', '微流控技术', '成果转化商'),
    ('health', '药品与生物制品', '生物医药创新药物', '研发生产营销'),
    ('health', '诊疗与健康服务', '康复医疗服务', '医院'),
    ('industrial', '生产装备', '油气回收产品', '生产销售安装商'),
    ('industrial', '生产装备', '高端装备及锂电后段设备', '集成商'),
    ('property-construction', '开发与工程', '公路市政房建', '建设商'),
    ('agriculture-food', '农业科技', '辣椒深加工', '商'),
    ('energy-environment', '新能源', '流域梯级规划及电站经营', '商'),
    ('materials', '新材料', '玻璃精密加工', '商'),
    ('materials', '新材料', '精密磁路设计及材料深加工', '商'),
    ('software-enterprise', '管理与行业软件', '软件开发、测试', '等综合服务提供商'),
    ('chips-computing', '半导体', 'IC设计 MCU方案', '服务商'),
    ('health', '医疗器械与诊断', '二类医疗器械生产销售租赁', '商'),
    ('industrial', '先进制造', 'OIS VCM', '研发制造商'),
    ('materials', '新材料', '高纯度钛产品加工', '商'),
    ('tourism-hospitality', '旅游与户外活动', '国际健康旅游目的地开发', '商'),
    ('chips-computing', '半导体', 'EDA Signoff工具链', '研发商'),
    ('health', '医疗器械与诊断', '第三类医疗器械经营租赁', '商'),
    ('media', '内容制作与发行', '游戏开发制作', '商'),
    ('media', '内容制作与发行', '游戏开发运营', '商'),
    ('software-enterprise', '数据与云服务', '交通AI SaaS', '服务商'),
    ('aerospace', '动力与航空部件', '航空航天管路部件配套', '服务'),
    ('aerospace', '航天运营与在轨服务', '中轨道中继卫星测控数传', '服务'),
    ('agriculture-food', '农资与装备', '农药制剂', '制造及服务提供商'),
    ('chips-computing', '半导体', 'AI EDA软件', '研发商'),
    ('chips-computing', '半导体', 'ASIC MEMS传感芯片', '设计商'),
    ('chips-computing', '半导体', 'SDH+SDR芯片', '设计研发商'),
    ('chips-computing', '半导体', '数字集成电路EDA IP', '研发生产商'),
    ('chips-computing', '半导体', '模拟、混合信号集成电路', '研发商'),
    ('chips-computing', '半导体', '消费工业级MCU/DSP芯片', '设计服务商'),
    ('chips-computing', '半导体', '玻璃基射频芯片', '研发量产商'),
    ('chips-computing', '半导体', '集成电路芯片设计', '及服务商'),
    ('chips-computing', '半导体', '集成电路芯片设计', '及研发商'),
    ('consumer-retail', '零售与交易平台', '图书报刊批发零售', '商'),
    ('consumer-retail', '零售与交易平台', '日用百货零售', '商'),
    ('consumer-retail', '零售与交易平台', '连锁便利店管理', '服务'),
    ('consumer-retail', '零售与交易平台', '食杂折扣连锁零售', '商'),
    ('energy-environment', '发电与能源开发', '火力发电及煤炭开采', '商'),
    ('energy-environment', '发电与能源开发', '钻完井工具及油气田技术', '服务'),
    ('energy-environment', '环境保护', '工业废物处理', '商'),
    ('health', '医疗器械与诊断', '心律管理(CRM)系统', '开发商'),
    ('health', '医疗器械与诊断', '植入式心律管理医疗器械', '商'),
    ('health', '药品与生物制品', '原料药、成品药', '研发生产商'),
    ('health', '诊疗与健康服务', '脑及神经康复医疗', '服务'),
    ('industrial', '生产装备', '半导体芯片与模组精密封装设备', '商'),
    ('industrial', '生产装备', '工业激光设备', '研发及定制服务'),
    ('industrial', '生产装备', '生物制药设备', '设计生产安装服务'),
    ('industrial', '生产装备', '锂电池安全测试设备', '及服务商'),
    ('logistics', '运输与履约', '进出口货物汽车运输', '商'),
    ('materials', '基础材料与化工', '有色金属冶炼', '商'),
    ('materials', '基础材料与化工', '铝型材', '研发与生产商'),
    ('materials', '新材料', '太阳能电极浆料', '研发供应商'),
    ('materials', '新材料', '搪瓷釉料', '生产厂商'),
    ('materials', '新材料', '真空镀膜材料', '研发生产回收商'),
    ('materials', '新材料', '铝碳化硅', '研发、生产商'),
    ('materials', '新材料', '高端覆铜板', '生产、销售商'),
    ('media', '内容制作与发行', '图书策划及文化传媒', '服务'),
    ('media', '内容制作与发行', '少数民族歌舞剧创排演出', '商'),
    ('media', '内容制作与发行', '影视话剧喜剧内容创作', '商'),
    ('media', '内容制作与发行', '生活类图书出版', '商'),
    ('media', '活动与互动平台', '二次元兴趣社交平台', '服务'),
    ('media', '活动与互动平台', '社交K歌应用', '服务'),
    ('property-construction', '开发与工程', '公路工程承包', '商'),
    ('property-construction', '开发与工程', '公路桥梁建设', '商'),
    ('property-construction', '开发与工程', '园林绿化工程承包', '商'),
    ('property-construction', '物业与交易服务', '商贸物流园区物业', '服务'),
})


# A whole title and a previously checked family are both required. These rules
# are used to prepare reviews, never to classify an unreviewed company. The
# title, legal name, URL, source digest and destination remain pinned below.
_SPECIALTIES = {
    ('media', '内容制作与发行'): (
        r'(?:一家)?(VR游戏)开发商', r'(社交游戏)开发及代理运营发布商'),
    ('media', '活动与互动平台'): (r'(女性时尚图片分享社交)',),
    ('health', '药品与生物制品'): (
        r'(?:一家|一站式)?(生物药品|生物药)(?:制造|研发)商',
        r'[一-龥]{2,8}是一家(抗癌新药)研发商',),
    ('health', '医疗器械与诊断'): (r'一家(肺癌内镜介入诊疗)研发商',),
    ('property-construction', '开发与工程'): (
        r'(地基与基础工程)施工',),
    ('auto-mobility', '整车与零部件'): (
        r'(智能房车)制造商', r'一家(汽车零部件及配件)研发制造商'),
    ('consumer-retail', '零售与交易平台'): (
        r'(户外用品)代理分销商', r'(化妆品)品牌代理商', r'主要经营(化妆品类的B2C电商)'),
}


def review_specialty(root, group, title):
    for pattern in _SPECIALTIES.get((root, group), ()):
        match = re.fullmatch(pattern, title or '')
        if match:
            return match[1]


def reviewed_title(key, root, raw, legal, url, fingerprint, headline):
    """A reviewed literal specialty belongs to one exact publisher record only."""
    approval=title_reviews().get(key)
    if not approval:
        if depth(root,*source_path(root,raw)) < 3:
            return directory_paths.literal(key,root,raw,legal,url,fingerprint,headline)
        return
    if not headline:
        return
    group,direction,pin=approval
    # In a compound such as 燃气综合开发商, 开发 is part of the activity
    # as well as the role. Still verify the full 开发商 suffix below.
    boundary = len(direction)
    real_estate = (root, group, direction) == ('property-construction', '开发与工程', '房地产开发')
    if (direction.endswith('综合开发') or real_estate) and headline == direction+'商':
        boundary -= len('开发')
    ordinary = (re.fullmatch(r'[一-龥A-Za-z0-9-]{3,22}',direction)
                and re.fullmatch(r'(?:(?:研发|制造|生产|设计|销售|开发|研产销|研制|制作|发行|运营|产销){1,3}(?:服务)?商?|厂商|服务商|服务提供商|供应商|提供商|'
                                 r'研发(?:及产业化|推广商|经营商|生产供应|、生产提供商|制备商|及临床应用|转化商)|生产(?:经销商|经营商|销售及精密加工))',
                                 headline[boundary:]))
    specialty = review_specialty(root, group, headline)
    if (specialty and specialty == direction and '是一家' in headline
            and headline.split('是一家')[0] not in (legal or '')):
        return
    if ((specialty != direction and not headline.startswith(direction))
            or direction.endswith(('与','及','和','的','第三方'))
            or not (ordinary or specialty == direction or (root, group, direction, headline[len(direction):]) in REVIEWED_TITLE_FORMS)
            or depth(root,group,direction)!=3 or depth(root,*source_path(root,raw))>=3
            or not (LEGAL.fullmatch(legal or '') and (PE.fullmatch(url or '') or KR.fullmatch(url or '')))
            or not re.fullmatch('[0-9a-f]{64}',fingerprint or '')
            or title_binding(key,root,raw,legal,url,fingerprint,headline,group,direction)!=pin):
        return
    return group,direction


def verified(entry):
    return [(p.get('rootId'),p['group'],p['direction']) for p in entry.get('products',[])
            if p.get('pathVerified') and p.get('group') and p.get('direction')]


def current(row, profiles):
    root,raw = row['rootId'], row['originalDirection']
    if root=='unknown' and profiles.get('root'):
        s = classify_sector(profiles['root'],profiles['label'])
        return s.id,s.direction
    return root,raw


def public_path(tax, key, root, raw):
    products = verified(tax.get('companyClassifications',{}).get(key,{}))
    if products:
        return max(products,key=lambda p:depth(*p))
    if key in tax.get('companyLevels',{}):
        i = tax['companyLevels'][key]
        r,label,g,d = tax['levelPaths'][i]
        if (r,label)==(root,raw):
            return root,g,d
    return root,*tax['rows'][root][raw][1:3]


def coverage(rows):
    counts=Counter(rows)
    return {f'L{i}':dict(covered=sum(counts[j] for j in range(i,4)),
                         missing=sum(counts[j] for j in range(i))) for i in range(1,4)}


def targets(inventory, manual, aliases, old, frozen):
    names = defaultdict(set)
    result = {}
    for key,row in inventory.items():
        label = manual.get(key,{})
        legal = label.get('registeredName') or old.get(key,{}).get('legal') or row['name']
        for name in [legal,row['name'],*aliases.get(key,[])]:
            if name:
                names[normalized_name(name)].add(key)
        if (key not in frozen and not row.get('identityCandidates') and LEGAL.fullmatch(legal)
                and (row['name']==legal or legal in aliases.get(key,[]))):
            result[key]=legal
    return {k:v for k,v in result.items() if len(names[normalized_name(v)])==1}


def links_for(legal, rows, owners, links, manual):
    result = {}
    for key,name in legal.items():
        urls = {x['url'] for x in rows.get(key,[]) if PE.fullmatch(x['url'])}
        urls.update(links.get(key,()))
        urls.update(u for u in manual.get(key,{}).get('sources',[]) if PE.fullmatch(u) or KR.fullmatch(u))
        if len(urls)!=1:
            continue
        url = next(iter(urls))
        if not owners.get(url,set()) - {normalized_name(name)}:
            result[key]=(name,url)
    counts=Counter(u for _,u in result.values())
    return {k:v for k,v in result.items() if counts[v[1]]==1}


def reviewed_bearing_title(k, row, profile, source, fact):
    # Group introduction only, not the subsidiary's product certificate:
    # https://zhejiangmade.zjamr.zj.gov.cn/Portal/Product/Product.aspx?id=425
    # Automotive applications and supplier identity (paragraphs 1-2):
    # https://www.sdicfund.com/gtcx/gszx/gsxw/webinfo/2020/11/160637807761755676.htm
    if (k!='f9c4998a3e41a3dd3e25c44f' or not fact or fact.get('label')!='机械设备'
            or fact.get('provider')!='direct' or fact.get('objects')!=[]
            or fact.get('brand')!=row.get('name') or row.get('name')!='慈兴集团'
            or source[0]!='慈兴集团有限公司' or row.get('registeredName') not in ('',None,source[0])
            or fact.get('source')!=source[1] or fact.get('url')!=source[1]
            or any(row.get(f) for f in ('identityCandidates','namesakes','identityWarning','legalCandidates','redirect'))):
        return False
    root, raw=current(row,profile)
    return reviewed_title(k,root,raw,*source,fact.get('row'),fact.get('headline'))==('整车与零部件','球轴承')


def lookup(inventory, profiles, sources, state, fetcher, now, limit):
    """Spend a separate, bounded source budget on IDs still lacking detailed evidence."""
    import classification_worker as w
    cache=state.setdefault('subsectorChecks',{})
    queue=[]
    facts={}
    stats=Counter(attempted=0,fetchErrors=0,unbound=0,matched=0,rateLimited=0)
    priority=set(state.get('primaryReviewPending',[]))
    def usable(fact,k,r):
        from profile_evidence import SECTORS
        if fact and SECTORS.get(fact.get('label'),r)==r and (fact.get('headline') or fact.get('objects')):
            facts[k]=fact
        elif k not in priority and reviewed_bearing_title(k,inventory[k],profiles.get(k,{}),sources[k],fact):
            facts[k]=fact
    for k,(legal,url) in sources.items():
        r,raw=current(inventory[k],profiles.get(k,{}))
        if r=='unknown' or (depth(r,*source_path(r,raw))==3 and k not in priority):
            continue
        # Reuse an exact profile fetch when the two queues touch the same page.
        check=cache.get(url,{})
        shared=state.get('profileChecks',{}).get(url,{})
        if 'headline' in (shared.get('fact') or {}) and shared.get('next','')>check.get('next',''):
            check=shared
        if (check.get('id'),check.get('legal'))!=(k,legal):
            check={}
        if w.date_value(check.get('next'))>now:
            usable(check.get('fact'),k,r)
            continue
        queue.append((check.get('next',''),k,r,legal,url,check))
    budget = 15 if limit<10 else min(375,1.3*limit)
    start=time.monotonic()
    last=0
    attempted_ids=set()
    paused=set()
    # Change only ties in the same retry and review cohort. No extra requests.
    one_gap=set(state.get('industryOnly',()))
    recent=set(state.get('recentFinancing',()))
    def order(row):
        due,key=row[:2]
        return due,key not in priority,key not in recent,key not in one_gap,key
    for _,k,r,legal,url,check in sorted(queue,key=order):
        host=url.split('/')[2]
        if (stats['attempted']>=limit or host in paused or time.monotonic()-start>budget):
            usable(check.get('fact'),k,r)
            continue
        if last:
            time.sleep(max(0,1-(time.monotonic()-last)))
        last=time.monotonic()
        stats['attempted']+=1
        attempted_ids.add(k)
        try:
            fact=direct_page(legal,url,fetcher.page(url,now))
            if not fact:
                stats['unbound']+=1
            days=30 if fact else 7
        except w.FetchError as error:
            if re.search(r'HTTP (?:403|429)',str(error)):
                stats['rateLimited']+=1
                paused.add(host)
            stats['fetchErrors']+=1
            fact=check.get('fact')
            days=1
        cache[url]=dict(id=k,legal=legal,fact=fact,next=w.iso(now+timedelta(days=days)))
        usable(fact,k,r)
        stats['matched']+=int(k in facts and bool(headline_path(r,facts[k]['headline'])))
    stats['industryOnlyAttempted']=len(attempted_ids & one_gap)
    stats['industryOnlyWithFact']=len(attempted_ids & one_gap & facts.keys())
    stats.update({'dueRemaining':len(queue)-stats['attempted'],'availableHeaders':len(facts),
                  'seconds':round(time.monotonic()-start,2)})
    return facts,dict(stats),attempted_ids


# A first-party statement stays usable even when a third-party directory
# starts listing multiple legal names. Never infer equivalence from a suffix.
REVIEWED_BUSINESS = {
    '971943e95a43e03b4784b0e9': dict(
        method='reviewed', legal='深圳公大激光有限公司',
        url='https://www.gongdalaser.com/company_news/119.html',
        hash='f7f5564235c7c8ec2113020f164f033c3b66e61f8511524dd94f414c226d53a3',
        root='industrial', raw='智能装备', group='生产装备', direction='短波长全光纤激光器'),
    'c4abe2b14779c2c6c571fc3c': dict(
        method='reviewed', legal='Tradomate One Private Limited',
        url='https://tradomate.one/about-us/',
        hash='37720e9cfd1eef39d61d9ec2b97f1bfb66cba64c06fd939c6b0ea54166231c22',
        root='finance', raw='', group='证券与交易服务', direction='AI交易平台'),
    'bb62a66baaa74b6222689cf0': dict(
        method='reviewed', legal='北京海舶无人船科技有限公司',
        url='https://aquahelpers.com/about/',
        hash='5698c469eafe0890aa4dbf083a3fef949fb37531cd5cd8d6ee698c19ee284a76',
        root='robotics-automation', raw='', group='机器人整机', direction='智能无人船'),
}


def decide(inventory, live, profiles, entries, sources, facts, frozen, previous,
           supplemental=None, conflicts=(), legal_names=None, *, retained=None, bindings=None, paired_details=None):
    live_counts, projected, decisions, missing = {}, {}, {}, {}
    changes = Counter()
    for key,row in inventory.items():
        root,raw=row['rootId'],row['originalDirection']
        before=public_path(live,key,root,raw)
        live_counts[key]=depth(*before)
        r,label=current(row,profiles.get(key,{}))
        base=classify(r,label)
        paths=verified(entries.get(key,{}))
        after=max(paths,key=lambda p:depth(*p)) if paths else (r,base['group'],base['direction'])
        reason='incompleteProductPath' if paths else 'needsEvidence'
        if key in frozen or row.get('identityCandidates'):
            reason='reserved' if key in frozen else 'identityConflict'
        elif not paths and r!='unknown' and depth(*after)<3:
            group,direction=source_path(r,label)
            fact=facts.get(key,{})
            detail=headline_path(r,fact.get('headline'))
            if not detail and key in sources and fact.get('provider')=='direct' and fact.get('url')==sources[key][1]:
                entry=directory_paths.reviews().get(key)
                if not entry or (row.get('name')==entry[0] and
                                 ((key not in directory_paths.OWNER_TITLES and row.get('name')==fact.get('brand'))
                                  or (key in directory_paths.OWNER_TITLES and label and directory_paths.header_label(key, row.get('name'), sources[key][0], fact) == label))
                                 and fact.get('source')==fact['url']
                                 and row.get('registeredName') in ('',None,sources[key][0])
                                 and not any(row.get(f) for f in ('namesakes','identityWarning','legalCandidates','redirect'))
                                 and entries.get(key,{}).get('status')!='identity_conflict'):
                    detail=reviewed_title(key,r,label,*sources[key],fact.get('row'),fact.get('headline'))
            proof={}
            extra=(supplemental or {}).get(key)
            proposed=disclosure_product(r,extra['term']) if extra else None
            equivalent=lambda x: (product(r,x[1]) or x)[1].replace('锂离子电池','锂电池')
            if key in conflicts or (detail and proposed and equivalent(detail)!=equivalent(proposed)):
                detail=None
                reason='sourceConflict'
            elif proposed and not detail:
                detail=proposed
            if detail and depth(r,group,direction)<3:
                if depth(r,base['group'])==2 and detail[0]!=base['group']:
                    reason='familyConflict'
                else:
                    group,direction=detail
                    if proposed and proposed==detail:
                        proof=extra
                    else:
                        legal,url=sources[key]
                        proof=dict(legal=legal,url=url,hash=fact['row'],headline=fact['headline'])
            elif key in sources and reason!='sourceConflict':
                reason='unmappedHeader' if fact else 'pendingSource'
                if fact and fact.get('url')==sources[key][1]:
                    hold=heading_hold(key,r,label,sources[key][0],fact)
                    if hold:
                        reason='reviewHeading:'+hold
            paired = (paired_details or {}).get(key)
            if (paired and key not in conflicts and not extra and not proof and not fact
                    and reason == 'needsEvidence' and not paths and depth(r, group, direction)<3
                    and (legal_names or {}).get(key)==paired['legal']
                    and (r,label,group)==(paired['root'],paired['raw'],paired['group'])):
                validate(paired,key)
                direction = paired['direction']
                proof = {field:paired[field] for field in ('method','legal','url','hash')}
            reviewed = REVIEWED_BUSINESS.get(key)
            if key in directory_paths.STATEMENTS and key not in conflicts:
                reviewed = directory_paths.statement_path(key, row, profiles.get(key, {}), entries.get(key, {}))
            if (reviewed and reason == 'needsEvidence' and not proof
                    and (legal_names or {}).get(key) == reviewed['legal']
                    and (r,label) == (reviewed['root'],reviewed['raw'])
                    and depth(r,group,direction) < 3
                    and (depth(r,group) < 2 or group == reviewed['group'])):
                group,direction = reviewed['group'],reviewed['direction']
                proof = {field:reviewed[field] for field in ('method','legal','url','hash')}
            if depth(r,group,direction)>depth(*after):
                after=(r,group,direction)
                decisions[key]=dict(root=r,raw=label,group=group,direction=direction,**proof)
                changes[proof.get('method','header') if proof else 'archiveLabel']+=1
        elif r=='unknown':
            reason='missingPrimary'
        prior=(retained or {}).get(key)
        if (prior and not paths and reason in ('needsEvidence','pendingSource')
                and depth(*after)<depth(*before) and not decisions.get(key,{}).get('url')
                and (r,label)==(prior['root'],prior['raw'])
                and before==(r,prior['group'],prior['direction'])
                and not prior.get('method') and prior.get('headline') and prior.get('url')
                and (bindings or {}).get(key)==prior.get('legal') and prior.get('legal')
                and (key not in sources or tuple(sources[key])==(prior['legal'],prior['url']))):
            validate(prior,key)
            decisions[key]=dict(prior)
            after=before
            changes['retainedHeader']+=1
        projected[key]=depth(*after)
        if projected[key]<3:
            missing[key]=[projected[key]+1,reason]
    levels={k:v for k,v in projected.items() if v!=live_counts[k]}
    stats=dict(inventory=len(inventory),version=VERSION,live=coverage(live_counts.values()),
               projected=coverage(projected.values()),evidence=dict(changes),
               reasons=dict(Counter(v[1] for v in missing.values())))
    stats['candidateLosses'] = {
        k:dict(before=live_counts[k],after=v,reason=missing[k][1])
        for k,v in levels.items() if v < live_counts[k]}
    for i in (1,2,3):
        stats['L'+str(i)]=dict(newVsLive=sum(live_counts[k]<i<=v for k,v in projected.items()),
                                lostVsLive=sum(v<i<=live_counts[k] for k,v in projected.items()),
                                newVsCheckpoint=sum(previous.get(k,live_counts[k])<i<=v for k,v in projected.items()),
                                lostVsCheckpoint=sum(v<i<=previous.get(k,live_counts[k]) for k,v in projected.items()))
    return decisions,missing,levels,stats


def validate(d, key=None):
    root,raw=d['root'],d['raw']
    base=classify(root,raw)
    group,direction=d['group'],d['direction']
    if depth(root,group,direction)<=depth(root,base['group'],base['direction']):
        raise ValueError('No additional company detail')
    if d.get('method') == 'issuer_pair':
        from company_enrichment import pair_detail
        if (not key or pair_detail(key)!=d or group!=base['group']
                or depth(root,*source_path(root,raw))>=3):
            raise ValueError('Issuer detail differs from the reviewed pair')
    elif d.get('method') == 'reviewed':
        if d != REVIEWED_BUSINESS.get(key) and d != directory_paths.STATEMENTS.get(key, (None, None))[1]:
            raise ValueError('Reviewed business evidence does not match this company')
    elif d.get('method'):
        if not (valid_proof(d) and depth(root,*source_path(root,raw))<3
                and (depth(root,base['group'])<2 or base['group']==group)):
            raise ValueError('Invalid supplemental business evidence')
    elif 'url' in d:
        if not ((PE.fullmatch(d['url']) or KR.fullmatch(d['url'])) and LEGAL.fullmatch(d['legal'])
                and re.fullmatch('[0-9a-f]{64}',d['hash'])
                and (headline_path(root,d['headline']) or reviewed_title(
                    key,root,raw,d['legal'],d['url'],d['hash'],d['headline']))==(group,direction)
                and depth(root,*source_path(root,raw))<3
                and (depth(root,base['group'])<2 or base['group']==group)):
            raise ValueError('Unbound or conflicting detail')
    elif source_path(root,raw)!=(group,direction):
        raise ValueError('Unsupported company detail')


# Only a reviewed description of the delivered product can narrow the current
# industry. A financing label, customer, enabling technology or investor cannot.
# The path in the parallel primary index must agree with the existing root.
_FINANCING_FAMILIES = {
    '05.02': ('模型工程与运行', r'模型网关', r'连接和管理多种模型服务的网关'),
    '10.04': ('航天运营与在轨服务', r'在轨光通信中继', r'在轨计算和光通信数据中继网络'),
    '11.04': ('环境保护', r'生物多样性声学监测', r'声音采集和人工智能分析监测生物多样性'),
    '06.01': ('开发工具与基础设施', r'形式化验证', r'形式化验证工具'),
    '06.02': ('网络与信息安全', r'网络安全', r'网络安全防护'),
    '07.02': ('核心零部件', r'(?:一体化)?伺服执行器', r'机器人.*伺服执行器'),
    '07.03': ('感知与控制系统', r'(?:服务)?机器人(?:运动控制模型|控制软件|集群调度)',
              r'机器人(?:运动控制|控制|调度)'),
    '10.01': ('飞行器与整机', r'(?:消防|救援|巡检)无人机', r'无人机系统'),
    '13.01': ('药品与生物制品', r'肿瘤小分子靶向药物', r'肿瘤治疗.*小分子靶向药物'),
    '13.02': ('医疗器械与诊断', r'超声检查机器人', r'超声检查的机器人'),
    '14.02': ('农资与装备', r'水产养殖机器人', r'水产养殖的智能机器人'),
}


def financing_specialty(key, row, profile, reviews):
    from industry_v2 import PATHS
    code = profile.get('code')
    rule = _FINANCING_FAMILIES.get(code)
    event = profile.get('codeEvent')
    review = reviews.get(event)
    root = row.get('primaryId')
    leaf = profile.get('leaf') or ''
    business = profile.get('business') or ''
    sources = profile.get('sources') or []
    entry = row.get('classification') or {}
    if (not rule or not review or not event or event != profile.get('businessEvent')
            or root != PATHS[code][0] or row.get('sub') or profile.get('pending')
            or review.get('company') != key or review.get('name') != row.get('name')
            or not review.get('day') or review.get('pending')
            or any(review.get(f) != profile.get(f) for f in ('code','business','leaf','sources'))
            or any(obj.get(f) for obj in (row, entry) for f in
                   ('redirect','namesakes','identityCandidates','identityWarning','legalCandidates'))
            or verified(entry) or entry.get('status') in ('identity_conflict','source_conflict','multi_business')
            or not sources or not profile.get('businessSource') or profile['businessSource'] != sources[0]
            or not all(re.fullmatch(r'https://[^\s]+', u) for u in sources)
            or sum(e[:2] == ['deal.html?id='+event,review['day']] for e in row.get('events',[])) != 1
            or not re.fullmatch(rule[1], leaf) or not re.search(rule[2], business)
            or re.search('计划|拟|将要|曾经|代理|投资|代销|外包|子公司|不再|并非', business)
            or depth(root, rule[0], leaf) != 3):
        return
    return dict(group=rule[0], direction=leaf, url=profile['businessSource'])


def project(records, source=Path('company-classifications.json')):
    """Recheck the root, raw label, ID and any issuer evidence at snapshot time."""
    from industry_disclosures import company_direction
    doc=json.loads(source.read_bytes()) if source.exists() else {}
    decisions=doc.get('subsectorDecisions',{})
    source_profiles=doc.get('profileDecisions',{})
    link = records/'financing-profiles.json'
    financing = json.loads(link.read_bytes()) if link.is_file() else {}
    reviews = json.loads(Path(__file__).with_name('daily-profile-review.json').read_bytes()) if financing else {}
    held = set(doc.get('publicationScope',{}).get('heldCompanies',()))
    for path in records.glob('company-??.json'):
        rows=json.loads(path.read_bytes())
        changed=False
        for key,row in rows.items():
            old=row.pop('subsector',None)
            d=decisions.get(key)
            if (d and key in directory_paths.STATEMENTS and d.get('method') == 'reviewed'
                    and not directory_paths.statement_path(key, row, source_profiles.get(key, {}), row.get('classification', {}))):
                d = None
            if (d and not row.get('redirect') and row.get('primaryId')==d['root']
                    and company_direction(key,row.get('sub') or '')==d['raw']
                    and not verified(row.get('classification',{}))
                    and ('url' not in d or (row['name'] if d.get('method')=='press' else
                            row.get('registeredName') or row['name'])==d['legal'])):
                validate(d,key)
                row['subsector']={f:d[f] for f in ('group','direction','url') if f in d}
            elif key not in decisions and key not in held and key in financing and not company_direction(key,row.get('sub') or ''):
                supplement = financing_specialty(key, row, financing[key], reviews)
                if supplement:
                    row['subsector'] = supplement
            changed |= old!=row.get('subsector')
        if changed:
            path.write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')))


def compact(current, details):
    labels={}
    ids={}
    for k,d in sorted(details.items()):
        value=(*current[k][:2],d['group'],d['direction'])
        ids[k]=labels.setdefault(value,len(labels))
    return dict(companyLevels=ids,levelPaths=list(labels))


def verify_index(decisions,read):
    tax=read('industry-taxonomy.json')
    inventory={k:v for prefix in '0123456789abcdef' for k,v in read('industry-company-'+prefix+'.json').items()}
    actual={k:public_path(tax,k,*row[:2]) for k,row in inventory.items()}
    failed=[k for k,d in decisions.items() if k not in actual or inventory[k][:2]!=[d['root'],d['raw']]
            or actual[k]!=(d['root'],d['group'],d['direction'])]
    retired = set(failed) - actual.keys()
    if retired:
        # A reviewed merger can retire a checkpoint ID for one snapshot.
        # Require the exact old path, one-hop redirect and reviewed live path.
        rules = json.loads(Path(__file__).with_name('company-archive-groups.json').read_bytes())
        for group in rules:
            if not group.get('reviewedPairs'):
                continue
            target = group['canonical']
            for old, pin in group.get('retiredSector', {}).items():
                if old not in retired or target not in actual or old not in group['archives']:
                    continue
                before = [decisions[old][field] for field in ('root','raw','group','direction')]
                after = [*inventory[target][:2], *actual[target][1:]]
                if (before == pin['before'] and after == pin['after'] and before[0] == after[0]
                        and depth(*actual[target]) >= depth(before[0], *before[2:])
                        and read('identity.json')['company'].get(old) == target
                        and read('company-'+old[:2]+'.json')[old].get('redirect') == target):
                    failed.remove(old)
    return dict(inventory=len(inventory),live=coverage(depth(*p) for p in actual.values()),
                confirmed=len(decisions)-len(failed),notConfirmed=failed)
