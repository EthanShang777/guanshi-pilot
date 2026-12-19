"""Versioned display classification. Retain every source label and its historical identity."""
from collections import Counter, defaultdict
from hashlib import sha256
import csv
import json
from pathlib import Path
import re
import sys

from investor_scope import OUT_OF_FINANCING
from sector_taxonomy import ROOTS

VERSION = 'business-paths-3-2026-12-13'
ROOT_DISPLAY = {**ROOTS, 'consumer':'消费与零售', 'consumer-lifestyle':'消费与零售',
                'consumer-services':'消费与零售', 'transport':'汽车与出行'}
# These are product families, not inclusion quotas. Terms on the right are source vocabulary.
FAMILIES = {
 'robotics-automation': {
  '核心零部件': '灵巧手|机器人灵巧手|机器人关节模组|关节模组|末端执行器|机器人执行器|精密减速器|机器人精密传动|机器人触觉传感器|机器人运动控制部件|机器人伺服电机|机器人减速器|力矩传感器|六维力传感器|机器人丝杠|末端执行器与关节|机器人灵巧手与执行器|机器人仿生面部',
  '机器人整机':'人形机器人|四足机器人|协作机器人|工业机器人|工业焊接机器人|服务机器人|消费机器人|商用服务机器人|仓储机器人|工业作业机器人|手术机器人|康复机器人|外骨骼机器人|水下作业机器人|移动机器人|自主移动机器人|工业移动机器人|仓储搬运机器人|配送机器人|物流分拣机器人|工业巡检机器人|家用机器人|清洁机器人|陪伴机器人|家庭陪伴机器人|具身智能机器人|通用具身机器人|机器人本体|无人叉车|机器人整机|移动操作机器人|智能割草机器人|建筑机器人|足式机器人|泳池清洁机器人|农业搬运机器人|商用清洁机器人|家用清洁机器人|牙科手术机器人|神经外科手术机器人|工业喷涂机器人|本体/具身全栈',
  '感知与控制系统':'机器人控制系统|具身智能控制系统|机器人运动控制|机器人视觉感知|机器人机器视觉|工业机器视觉|工业3D机器视觉|机器人激光雷达与定位|机器人集群控制|工业机器人集群控制',
  '模型与数据系统':'具身智能模型|机器人控制基础模型|具身世界模型|空间世界模型与具身控制|具身智能数据|机器人数据|具身数据采集|具身决策|机器人仿真平台',
  '自动化设备与集成':'实验室自动化|制造自动化|工业机器人产线集成|工业机器人与自动化产线|工业机器人与智能产线|服装护理自动化',
  '机器人运营服务':'商用机器人租赁|机器人租赁'},
 'ai':{'模型与计算平台':'基础大模型|具身智能模型|世界模型|多模态大模型|大语言模型|通用大模型|推理平台|企业智能体平台|AI开发平台|端侧模型部署平台','视觉与内容工具':'计算机视觉|工业机器视觉|AI视频生成|多模态视觉生成|AI图像生成|智能语音|自然语言处理','行业应用软件':'自主实验室系统|AI营销|AI编程|AI材料研发|气候风险 AI|AI客服|智能客服|AI制药|AI教育|AI法律'},
 'health':{'药品与生物制品':'医药|生物医药|创新药|医药制造|生物制药|抗体药物|细胞治疗|基因治疗|小分子药物|疫苗|仿制药|中药','医疗器械与诊断':'医疗器械|脑机接口|体外诊断|医学影像|医疗设备|诊断试剂|植入式医疗器械|基因检测|手术机器人','诊疗与健康服务':'医疗服务|健康管理|互联网医疗|专科诊疗|连锁医疗|口腔医疗|健康服务','医疗软件与研发服务':'医疗信息化|药物研发服务|临床研究服务|临床试验服务|医疗软件'},
 'chips-computing':{'芯片设计':'功率半导体|AI计算芯片|AI训练推理芯片|模拟芯片|传感器芯片|射频芯片|存储芯片|车规芯片|车载雷达芯片|AI芯片|GPU芯片|高速互联芯片','制造与封测':'晶圆代工|晶圆制造|先进封装|芯片封装测试|半导体封测','设备与材料':'半导体材料|半导体设备|光刻胶|硅片|半导体检测设备','算力系统':'量子计算|GPU云/AI算力|高性能计算平台|光互连|算力服务|算力基础设施'},
 'software-enterprise':{'数据与云服务':'大数据|大数据服务|云计算|云服务|数据库|数据治理|数据分析|数据仓库','网络与信息安全':'网络安全|信息安全服务|数据安全|身份认证|云安全','管理与行业软件':'行业信息化|工业软件|可再生能源项目软件|财税软件|企业管理软件|法律科技|协同办公|财务软件|ERP|CRM|人力资源软件','企业运营服务':'广告营销|创业服务|企业咨询|人力资源服务|营销服务'},
 'finance':{'支付与清算':'支付|支付基础设施|跨境支付|移动支付|支付清算','保险与风险服务':'保险|保险科技|保险经纪|风险管理','信贷与资产服务':'理财|投融资|消费金融|融资租赁|财富管理|供应链金融|资产管理','金融数据与软件':'金融信息服务|金融软件|金融数据'},
 'consumer-retail':{'零售与交易平台':'批发零售|电商服务|B2C电商|B2B电商|电子商务|跨境电商|其他电商|生鲜电商|二手时尚电商','餐饮与食品':'餐饮|餐饮连锁|咖啡|中式糕点|营养补充品|功能营养食品','生活商品与服务':'生活服务|美业|护肤|IP玩具|时尚配饰|潮玩IP|家居厨房用品|厨卫家居'},
 'agriculture-food':{'种植与养殖':'农业生产|园林园艺|生猪育种与养殖|畜牧养殖|奶牛养殖与生鲜乳|水产养殖|种业','农资与装备':'农业设备|农资服务|农业机械|农用无人机|生物肥料','食品加工与检测':'农副食品加工|食品安全检测|冷冻食品与餐食|食品加工'},
 'industrial':{'生产装备':'机械设备|智能装备|高端装备制造|3D打印|工业机器人|数控机床|激光设备|自动化设备','工业软件与集成':'工业软件|工业互联网|工业自动化系统|自动化产线|能源管理软件','零部件与材料加工':'精密加工|精密零部件|金属加工|精密传动|工业陶瓷'},
 'energy-environment':{'发电与能源开发':'光伏|核聚变|聚变能源|石油矿采|风电|核能|新能源电站|地热能','储能与电池':'动力电池|电池电解液|固态电池|储能系统|储能电池|锂电池|钠离子电池','燃料与资源循环':'氢能|可持续航空燃料|电池回收|废弃物资源化|污水处理|再生资源回收','供能与公用设施':'公用事业|电网设备|充电基础设施'},
 'logistics':{'运输与履约':'物流服务|物流运输|冷链|跨境物流|城市配送|港口运营','仓储与供应链服务':'仓储服务|仓储物流|外贸综合供应链服务','供应链软件':'物流信息化|供应链软件|仓储管理软件'},
 'aerospace':{'飞行器与整机':'无人机|电动垂直起降飞行器|电动垂直起降航空器|商业运载火箭|通用航空器','航天运营与在轨服务':'商业航天发射|在轨运输与卫星部署|卫星通信|卫星遥感','动力与航空部件':'航空发动机|航空发动机零部件|航空精密零部件'},
 'tourism-hospitality':{'住宿与接待':'酒店住宿|短租管理平台|精品酒店','旅行产品与预订':'旅行搜索与规划应用|精品旅行预订与定制|商旅预订与交通贵宾厅|入出境旅行服务|出入境旅行服务'},
 'materials':{'功能材料':'高温超导材料|半导体材料|功能材料|高分子功能材料|电子功能陶瓷|电子胶黏剂|钠离子电池材料','基础材料与化工':'钢铁和有色金属|关键金属回收|化工产业|生物基化学品|食品添加剂与维生素原料药'},
 'media':{'内容制作与发行':'影视视频|动漫|音乐|游戏|直播|媒体平台|出版发行','活动与互动平台':'体育赛事|电子竞技|社交|体育产业|社区平台'},
 'education-talent':{'教育产品与服务':'在线教育|职业教育|早幼教|素质教育|兴趣教育|体育培训|语言培训|留学教育|K12','人才服务':'人力资源服务|招聘服务|职业招聘'},
 'property-construction':{'开发与工程':'建筑|房地产开发|城市基础设施开发|室内装饰与空间设计|医药洁净工程','物业与交易服务':'房地产中介|物业服务|物业管理|二手房房源信息服务','建筑软件与供应链':'建筑项目管理软件|装配式建筑供应链平台'},
 'auto-mobility':{'整车与零部件':'汽车制造|新能源汽车|车载系统|车载显示|汽车零部件|车载电子','智能驾驶系统':'自动驾驶|辅助驾驶|自动驾驶系统','车辆流通与服务':'汽车后市场|共享出行|二手车|出租车叫车平台|汽车订阅与租赁|网约车'},
 'communications-electronics':{'通信设备与网络':'通信制造|通信设备|射频测试设备|物联网模组','消费与智能终端':'3C电子|联网家用监控摄像机|智能手机研发与销售|AR/VR|智能穿戴设备','电子器件':'光学传感器|柔性压力传感器|射频器件'},
 'internet-it':{'网络与系统基础设施':'卫星宽带网络|网络虚拟化与软件定义网络|网络用户身份管理','开发与应用服务':'开发者社区与技术内容平台|日历与个人效率应用|移动端应用开发|移动社交应用'},
}
# Retain the old AI membership separately so saved filters keep their original
# set of source labels even when the displayed product families become clearer.
LEGACY_GROUPS = {'ai': {term:group for group, terms in FAMILIES['ai'].items()
                       for term in terms.split('|')}}

AI_MODEL = '基础与专用模型'
AI_ENGINEERING = '模型工程与运行'
AI_DATA = '数据与评测'
AI_APPLICATION = '应用软件与智能体'
AI_DEVICE = '智能终端'
AI_SERVICE = '技术与开发服务'
AI_ASSET = '研发资产'
AI_DELIVERY_PENDING = '方向已知 · 交付待核'

# Exact, reviewed source vocabulary only. A known task such as video generation
# does not establish whether the company supplies a model, software or a service.
# Generic technology names and mixed product roles stay unassigned. No rule uses
# a company name, extracts a primary role from a compound label or implies sales.
AI_PRODUCTS = (
 (AI_MODEL, '基础模型', '基础大模型|自主进化基础模型'),
 (AI_MODEL, '通用基础模型', '通用基础模型|通用大模型|通用基础大模型'),
 (AI_MODEL, '语言模型', '大语言模型|扩散语言模型|扩散语言基础模型'),
 (AI_MODEL, '多模态基础模型', '多模态大模型|多模态基础模型'),
 (AI_MODEL, '多模态生成模型', '多模态生成模型|实时多模态生成模型'),
 (AI_MODEL, '实时交互模型', '全模态实时交互模型|实时交互多模态模型|实时交互生成模型'),
 (AI_MODEL, '视频生成模型', '视频生成模型'),
 (AI_MODEL, '语音生成模型', '语音生成模型'),
 (AI_MODEL, '世界模型', '世界模型|物理世界模型|物理交互世界模型'),
 (AI_MODEL, '具身智能模型', '具身智能模型'),
 (AI_MODEL, '具身基础模型', '具身智能基础模型|具身智能基座模型'),
 (AI_MODEL, '具身世界与动作模型', '具身世界模型|具身世界动作模型|具身智能世界模型'),
 (AI_MODEL, '生命科学基础模型', '生命科学基础模型'),
 (AI_MODEL, '科研基础模型', '科研基础模型'),
 (AI_MODEL, '工业模型', '工业大模型|工业智能模型'),
 (AI_MODEL, '端侧模型', '端侧大模型'),
 (AI_MODEL, '类脑基础模型', '类脑基础模型'),
 (AI_MODEL, '决策模型', '决策模型'),
 (AI_MODEL, '结构化数据模型', '结构化数据模型'),
 (AI_ENGINEERING, 'AI开发与编排', 'AI开发平台|AI 系统开发平台|AI应用开发平台|AI软件开发平台|大模型开发平台|AI开发与工作流编排|视觉AI开发工具'),
 (AI_ENGINEERING, '智能体开发工具', '智能体开发平台|智能体开发框架'),
 (AI_ENGINEERING, '推理优化与调度', '推理平台|生成式 AI 推理平台|大模型推理优化|AI推理与计算效率|多模型调度|端侧AI推理'),
 (AI_ENGINEERING, '模型部署', 'AI 模型部署|端侧模型部署平台|边缘AI部署|特种行业大模型私有化部署'),
 (AI_ENGINEERING, '模型训练与适配', '大模型后训练|大模型持续学习|联邦 AI 训练'),
 (AI_ENGINEERING, '模型训练与推理', 'AI 模型推理与训练'),
 (AI_ENGINEERING, '模型算力与运行', '大模型算力基础设施|生成式AI算力平台'),
 (AI_ENGINEERING, '智能体运行基础设施', '智能体基础设施|智能体长时记忆'),
 (AI_ENGINEERING, '搜索与检索API', '搜索与检索API|搜索API|检索API'),
 (AI_DATA, '训练数据', 'AI训练数据服务|大模型训练数据|机器人训练数据|物理 AI 训练数据|训练数据/环境'),
 (AI_DATA, '数据采集与标注', 'AI 数据采集网络|训练数据标注|训练数据采集标注与内容审核|训练数据标注与内容审核|AI训练数据与内容审核'),
 (AI_DATA, '合成与仿真数据', 'AI合成数据与标注平台|具身仿真训练数据'),
 (AI_DATA, '具身训练数据', '具身智能数据|具身智能数据采集与训练'),
 (AI_DATA, '文档解析与结构化', '文档智能解析|文档结构化解析'),
 (AI_DATA, '数据管理与特征平台', 'AI数据基础设施与多模态数据湖|机器学习数据基础设施|机器学习特征平台|计算机视觉训练数据管理'),
 (AI_DATA, '模型与智能体评测', 'AI 测试评估|AI 评估与可观测性|大模型评测|智能体训练数据与评测|语音AI质量评估与监测'),
 (AI_DATA, '训练与评测', '大模型训练与评测|大模型训练数据与评测'),
 (AI_DATA, '仿真训练平台', '机器人仿真训练平台'),
 (AI_DATA, '训练数据处理平台', '训练数据处理平台|训练数据策展平台'),
 (AI_APPLICATION, '编程工具', 'AI 编程工具|AI编程工具|AI编码工具|自然语言软件需求分析工具'),
 (AI_APPLICATION, '软件开发智能体', '编程智能体|软件开发智能体|软件研发智能体'),
 (AI_APPLICATION, '内容创作工具', '生成式内容工具|AI社交媒体内容创作工具|三维视觉与内容生产工具'),
 (AI_APPLICATION, '视频创作智能体', '视频创作智能体'),
 (AI_APPLICATION, '设计软件与工具', '生成式设计软件|建筑与室内AI设计工具'),
 (AI_APPLICATION, '学习与写作软件', 'AI学习与写作工具|儿童AI教评与学习软件|教育语音识别软件'),
 (AI_APPLICATION, '个人助手与智能体', '个人 AI 助手|个人AI助手|个人AI代理|个人AI助手与智能体|个人智能体|个性化智能体|多模态个人记忆助手|个性化新闻助手'),
 (AI_APPLICATION, '智能体（任务待核）', 'AI智能体|AI智能体应用'),
 (AI_APPLICATION, '通用智能体', '通用AI智能体'),
 (AI_APPLICATION, '计算机使用智能体', '计算机使用智能体'),
 (AI_APPLICATION, '企业流程软件与智能体', '企业工作流软件|企业数字员工软件|企业智能体|企业智能体工具|企业流程智能体|运营决策软件'),
 (AI_APPLICATION, '客服智能体', '客服智能体|语音客服智能体'),
 (AI_APPLICATION, '销售与营销智能体', 'AI增长智能体|销售智能体|AI销售助手与质检|销售与售前AI助手|跨境销售与智能报价工具'),
 (AI_APPLICATION, 'AI 营销软件', 'AI 营销工作台|AI营销工作台'),
 (AI_APPLICATION, '运维智能体', 'IT 运维智能体'),
 (AI_APPLICATION, '供应链与物流智能体', '供应链智能体|物流流程智能体'),
 (AI_APPLICATION, '工业研发智能体', '工程研发智能体|硬件研发智能体|芯片设计智能体'),
 (AI_APPLICATION, '生产运营与调度智能体', '离散制造生产调度智能体'),
 (AI_APPLICATION, '科研工具与智能体', 'AI科研工具|生命科学智能体'),
 (AI_APPLICATION, '金融智能体', '金融智能体'),
 (AI_APPLICATION, '政务与情报智能体', '政务行业智能体|情报分析智能体'),
 (AI_APPLICATION, '药物研发软件', 'AI药物研发软件'),
 (AI_APPLICATION, '工程与行业软件', '制造工程软件|空间认知调度软件|矿产勘探与交易AI软件|防务信息智能化软件|量子计算软件'),
 (AI_APPLICATION, '语音工具', '语音工具'),
 (AI_APPLICATION, '陪伴应用', 'AI陪伴应用'),
 (AI_APPLICATION, '生成式AI应用软件', 'AIGC应用软件'),
 (AI_DEVICE, '个人内容硬件', '个人内容智能硬件|智能记忆硬件|可穿戴录音硬件'),
 (AI_DEVICE, '陪伴硬件', '情感交互智能硬件|情绪陪伴智能玩具'),
 (AI_DEVICE, '智能眼镜', '智能眼镜'),
 (AI_DEVICE, '视觉感知硬件', '安防视觉识别与边缘AI一体机|机器人视觉感知模块'),
 (AI_DEVICE, '机器人与无人系统', '具身智能机器人|末端物流无人车|电力巡检无人机'),
 (AI_SERVICE, '企业AI应用服务', '企业AI应用服务'),
 (AI_SERVICE, '识别与验证服务', '图像识别与验证服务'),
 (AI_SERVICE, '知识检索服务', '半导体产业AI搜索与知识服务'),
 (AI_SERVICE, '系统集成', '具身智能系统集成'),
 (AI_ASSET, '自研药物资产', '自研药物资产|自有药物管线'),
 (AI_DELIVERY_PENDING, '企业智能体平台', '企业智能体平台'),
 (AI_DELIVERY_PENDING, '通用智能体平台', '通用智能体平台'),
 (AI_DELIVERY_PENDING, '企业AI平台', '企业AI应用平台|企业级AI应用平台|企业人工智能平台|企业级生成式AI平台|企业机器学习平台'),
 (AI_DELIVERY_PENDING, 'AI应用开发', 'AI 应用开发|AI应用软件开发|AI软件开发|人工智能软件与系统开发'),
 (AI_DELIVERY_PENDING, 'AI编程', 'AI编程|代码生成与辅助编程'),
 (AI_DELIVERY_PENDING, '视频生成', 'AI视频生成|实时视频生成|生成式视频|交互视频生成平台'),
 (AI_DELIVERY_PENDING, '视频生成与编辑', 'AI视频生成与编辑'),
 (AI_DELIVERY_PENDING, '视频与内容创作', 'AI视频与内容创作'),
 (AI_DELIVERY_PENDING, '图像生成', 'AI图像生成'),
 (AI_DELIVERY_PENDING, '图像编辑与增强', 'AI图像编辑|AI图像增强|视觉创作与图像编辑AI'),
 (AI_DELIVERY_PENDING, '多模态视觉生成', '多模态视觉生成|多模态图像与配音生成'),
 (AI_DELIVERY_PENDING, '三维内容生成', '3D生成式AI|三维内容多模态AI|空间生成式AI'),
 (AI_DELIVERY_PENDING, '语音与音频生成', '生成式语音|生成式音频 AI|语音与音频生成'),
 (AI_DELIVERY_PENDING, '营销与广告', 'AI营销|AI营销内容生成|AI营销设计|AI搜索营销|品牌智能与数字营销|外贸营销人工智能|营销智能与广告分析|广告创意生成 AI|广告投放与分析 AI'),
 (AI_DELIVERY_PENDING, '客户服务', 'AI客服|智能客服|AI语音客服|客服自动化 AI|对话式智能客服与意图识别|智能客服与自然语言处理|语音识别与智能客服|AI客服与知识管理'),
 (AI_DELIVERY_PENDING, '材料研发', 'AI材料研发|AI材料发现|AI电池材料研发|AI驱动材料研发|无机晶体材料发现'),
 (AI_DELIVERY_PENDING, '药物与制药研发', 'AI制药|AI药物发现|人工智能辅助药物研发|制药工艺AI'),
 (AI_DELIVERY_PENDING, '法律与合规', 'AI法律|法律 AI|法律AI与尽调自动化|法律文档与检索AI|企业用工合规与法律AI|合同 AI'),
 (AI_DELIVERY_PENDING, '教育与学习', 'AI教育|阅读分级与教育文本理解'),
 (AI_DELIVERY_PENDING, '气象与气候分析', '气候风险 AI|天气预测 AI|气象人工智能'),
 (AI_DELIVERY_PENDING, '科研与实验', 'AI科研|AI科研实验自动化|实验室自动化AI|自主实验室系统|AI 科学计算|AI 科研工作流|AI化学研发平台'),
 (AI_DELIVERY_PENDING, '医学影像分析', '医学影像AI|医学影像识别AI|医疗影像人工智能|医疗超声分析 AI'),
 (AI_DELIVERY_PENDING, '工业视觉检测', '工业机器视觉检测|工业视觉质检|工业质量检测 AI'),
 (AI_DELIVERY_PENDING, '金融分析与投研', '金融事件分析 AI|金融分析 AI|金融投研 AI'),
 (AI_DELIVERY_PENDING, '工业设计', '工业设计AI|工程设计人工智能|硬件设计人工智能'),
 (AI_DELIVERY_PENDING, '设备故障预测', '工业设备故障预测|车辆故障预测 AI'),
 (AI_DELIVERY_PENDING, '内容真实性检测', 'AI内容真实性检测'),
 (AI_DELIVERY_PENDING, '情感陪伴', 'AI伴侣|AI陪伴|适老陪伴人工智能|情感交互人工智能'),
)
AI_INDEX = {}
for _group, _direction, _terms in AI_PRODUCTS:
    for _term in _terms.split('|'):
        if _term in AI_INDEX:
            raise ValueError('AI display vocabulary must have one mapping per source label: '+_term)
        AI_INDEX[_term] = (_group, _direction)
FAMILIES['ai'] = {group:'|'.join(term for term, path in AI_INDEX.items() if path[0] == group)
                  for group in dict.fromkeys(path[0] for path in AI_INDEX.values())}

# Product-specific suffixes allow named variants to stop at the family. Mixed descriptions stay in review.
PRODUCT_PATTERNS = {
 'robotics-automation': [('机器人整机',r'(?:机器人|无人叉车|无人搬运车|外骨骼)$'),('核心零部件',r'(?:关节模组|减速器|伺服电机|触觉传感器|末端执行器|滚柱丝杠|灵巧手)$'),('模型与数据系统',r'(?:机器人基础模型|具身.{0,4}模型|机器人仿真平台|具身数据采集平台)$'),('感知与控制系统',r'(?:机器人控制系统|机器人操作系统|运动控制器|机器视觉系统)$'),('自动化设备与集成',r'(?:自动化产线|自动化设备|产线集成)$')],
 'health':[('医疗器械与诊断',r'(?:医疗器械|诊断试剂|监护仪|医疗影像设备|植入器械|手术器械)$'),('药品与生物制品',r'(?:抗体药物|创新药|治疗药物|小分子药物|疫苗)$'),('诊疗与健康服务',r'(?:医疗服务|诊疗服务|专科医院|健康管理服务)$'),('医疗软件与研发服务',r'(?:临床试验服务|医疗信息系统|医院管理软件)$')],
 'chips-computing':[('芯片设计',r'(?:处理器|芯片设计|计算芯片|控制芯片|射频芯片|模拟芯片|传感器芯片)$'),('设备与材料',r'(?:半导体材料|半导体设备|刻蚀设备|沉积设备|光刻胶|半导体检测设备)$'),('制造与封测',r'(?:晶圆代工|封装测试|晶圆制造)$'),('算力系统',r'(?:算力平台|算力服务|算力基础设施|算力云)$')],
 'software-enterprise':[('数据与云服务',r'(?:数据库|数据平台|数据治理平台|云服务|数据分析平台)$'),('网络与信息安全',r'(?:网络安全|身份认证|安全审计|安全运营平台)$'),('管理与行业软件',r'(?:管理软件|设计软件|行业软件|财务系统|营销软件|协同办公软件|工业软件)$')],
 'aerospace':[('飞行器与整机',r'(?:无人机|运载火箭|电动垂直起降飞行器|电动垂直起降航空器)$'),('动力与航空部件',r'(?:航空发动机|发动机零部件|航空零部件|航空复合材料)$'),('航天运营与在轨服务',r'(?:卫星遥感|卫星通信|卫星运营|在轨服务)$')],
 'materials':[('功能材料',r'(?:功能材料|复合材料|绝缘材料|超导材料|电池材料|电子陶瓷|胶黏剂)$')],
 'energy-environment':[('储能与电池',r'(?:储能设备|储能系统|储能电池|锂离子电池|固态电池)$'),('燃料与资源循环',r'(?:污水处理|废水处理|资源回收|固废处理|催化剂回收)$')],
 'auto-mobility':[('整车与零部件',r'(?:汽车零部件|车载显示|汽车整车|商用车|汽车座椅)$'),('智能驾驶系统',r'(?:自动驾驶|辅助驾驶系统|智能驾驶系统)$')],
 'communications-electronics':[('电子器件',r'(?:光学传感器|压力传感器|电子元器件|光学器件|射频器件)$'),('通信设备与网络',r'(?:通信设备|通信模组|射频测试设备)$')],
 'agriculture-food':[('种植与养殖',r'(?:种植|养殖|育种)$'),('食品加工与检测',r'(?:食品加工|食品检测|食品安全检测)$')],
 'industrial':[('生产装备',r'(?:数控机床|工业装备|检测设备|激光加工设备|工业打印机)$'),('零部件与材料加工',r'(?:精密零部件|精密加工|精密铸件|金属加工)$')],
}
ALIASES={'机器人灵巧手':'灵巧手','人形本体':'人形机器人','dexterous-hand':'灵巧手','协作/工业机器人':'工业机器人','新能源电动垂直起降飞行器':'电动垂直起降飞行器'}
# Third-level labels require an explicit, comparable product; broad families stop at level two.
LEAVES={'灵巧手','人形机器人','四足机器人','协作机器人','工业机器人','康复机器人','清洁机器人','手术机器人','机器人关节模组',
        '机器人触觉传感器','末端执行器','具身智能模型','机器人控制基础模型','具身世界模型','量子计算','晶圆代工','先进封装','固态电池',
        '功率半导体','模拟芯片','存储芯片','抗体药物','疫苗','体外诊断','脑机接口','基因检测','跨境支付','供应链金融','电动垂直起降飞行器',
        '商业运载火箭','卫星遥感','航空发动机','自动驾驶','网络安全','工业软件','数据库','云计算','光伏','核聚变','氢能','3D打印'}
LEAVES.update({'水下作业机器人','仓储机器人','仓储搬运机器人','无人叉车','配送机器人','物流分拣机器人',
               '工业移动机器人','自主移动机器人','移动操作机器人','工业巡检机器人','工业焊接机器人',
               '工业喷涂机器人','工业作业机器人','外骨骼机器人','家用清洁机器人','商用清洁机器人',
               '泳池清洁机器人','智能割草机器人','家庭陪伴机器人','牙科手术机器人','神经外科手术机器人',
               '机器人控制系统','具身智能控制系统','机器人仿真平台','机器人减速器','机器人伺服电机',
               '机器人丝杠','六维力传感器','力矩传感器','精密减速器','关节模组'})
TECH=('具身智能','人工智能','机器视觉','世界模型','多模态','深度学习','量子','区块链','触觉','5G','云计算')
SCENES=('工业','农业','医疗','仓储','商用','家用','水下','航天','车载','临床','园区')
INDEX={root:{term:group for group,terms in groups.items() for term in terms.split('|')} for root,groups in FAMILIES.items()}
# These are exact source labels only. Unknown labels remain visible in audit, never inferred from name.
ROOT_BY_DISPLAY={value:key for key,value in ROOTS.items()}
def classify(root,raw):
    root_id=ROOT_BY_DISPLAY.get(root,root)
    if root_id not in ROOT_DISPLAY:root_id='unknown'
    label=ALIASES.get(raw,raw)
    lookup={'consumer':'consumer-retail','consumer-lifestyle':'consumer-retail','consumer-services':'consumer-retail','transport':'auto-mobility'}.get(root_id,root_id)
    group=INDEX.get(lookup,{}).get(label,'')
    basis='受控词表精确匹配' if group else '仅保留原档案领域'
    if not group and not re.search(r'与|及|、|/|解决方案|软件机器人|聊天机器人',label):
        matched={family for family,pattern in PRODUCT_PATTERNS.get(lookup,()) if re.search(pattern,label)}
        if len(matched)==1:
            group=matched.pop();basis='原标签含明确产品类型'

    direction=label if group and label in LEAVES else ''
    if lookup=='ai' and label in AI_INDEX:
        group,direction=AI_INDEX[label]
        if group==AI_DELIVERY_PENDING:
            basis='原标签明确业务方向，交付形态待核'
    tags=[v for v in TECH if v in raw]+[v for v in SCENES if v in raw]
    return {'root':ROOT_DISPLAY[root_id],'group':group or '待细分','direction':direction,
            'tags':list(dict.fromkeys(tags)),'technology':[v for v in TECH if v in raw], 'scenarios':[v for v in SCENES if v in raw],'basis':basis}
def pack(path):
    return [path[k] for k in ('root','group','direction','tags','technology','scenarios')]
def publish(records,players,events,details=None,*,shared_profiles=None):
    from profile_subsectors import compact
    from industry_disclosures import EVENT_DIRECTIONS
    from company_classification import load_public_index
    seen=defaultdict(set)
    shards=defaultdict(dict)
    for root,rows in players.items():
        for row in rows:
            key,name,raw=row[:3];seen[root].add(raw)
            identity = [row[6], row[3]] if len(row)>6 and (row[6] or row[3]) else []
            shards[key[0]][key]=[root,raw,name,*identity]
    current={k:v for shard in shards.values() for k,v in shard.items()}
    current_events=defaultdict(list)
    from industry_stages import conflicting_disclosures, derive_stage
    history=defaultdict(dict)
    for root,rows in events.items():
        for row in rows:
            seen[root].add(row[5] or '')
            company=current.get(row[8])
            if company:
                history[row[8]][row[0]] = (row[0], row[2], row[3])
                # Both profiles retain their stage. Only one event enters the totals.
                if shared_profiles and row[0] in shared_profiles:
                    for profile in shared_profiles[row[0]]:
                        history[profile][row[0]] = history[row[8]][row[0]]
                current_events[company[0]].append([row[0],company[2],*row[2:7],[],row[8],root])

    conflicts = conflicting_disclosures(records)
    latest = {key: derive_stage(events.values(), conflicts) for key, events in history.items()}
    mapped={root:{raw:pack(classify(root,raw)) for raw in sorted(seen[root]|{''})} for root in ROOTS}
    from industry_v2 import VERSION as CURRENT_VERSION
    data={'version':VERSION,'primaryVersion':CURRENT_VERSION,'roots':ROOT_DISPLAY,'sourceRoots':ROOTS,'eventDirections':EVENT_DIRECTIONS,
          'legacyGroups':LEGACY_GROUPS,'rows':mapped,
          'companyClassifications':load_public_index(records),**compact(current,details or {})}
    def save(name,value):
        (records/(name+'.json')).write_text(json.dumps(value,ensure_ascii=False,separators=(',',':')))
    save('industry-taxonomy',data)
    for root in ROOTS:save('industry-current-events-'+root,sorted(current_events[root],key=lambda e:(e[2],e[0]),reverse=True))
    for prefix in '0123456789abcdef':
        save('industry-company-'+prefix,shards[prefix])
        save('industry-latest-'+prefix,{key:latest[key] for key in shards[prefix] if key in latest})
    return mapped

def audit(before, after, output):
    """Reconcile source identities and relationships, then check both display projections."""
    def load(path):
        return json.loads(path.read_bytes())
    def records(base, kind):
        for path in sorted(base.glob(kind+'-??.json')):
            yield from load(path).items()
    def source(base):
        sets=defaultdict(set)
        for key,row in records(base,'deal'):
            if row.get('redirect'):
                sets['事件旧链接重定向'].add((key,row['redirect']));continue
            sets['独立原始事件（含非融资）'].add(key)
            sets['事件分类'].add((key,row.get('sectorId',''),row.get('sub','')))
            if row.get('companyHref'):sets['事件公司'].add((key,row['companyHref']))
            for party in row.get('parties',[]):
                if len(party)>1 and party[1]:sets['事件机构'].add((key,party[1]))
        for kind,label in [('company','公司'),('institution','机构')]:
            for key,row in records(base,kind):
                if row.get('redirect'):continue
                sets[label].add(key)
                for e in row.get('events',[]):sets[label+'档案关联事件'].add((key,e[0]))
        return sets
    def fingerprint(items):
        return sha256(json.dumps(sorted(items),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    def compare(a,b):
        return {'迁移前':len(a),'迁移后':len(b),'新增':len(b-a),'缺少':len(a-b),'前摘要':fingerprint(a),'后摘要':fingerprint(b)}
    original,current=source(before),source(after)
    report={key:compare(original[key],current[key]) for key in original}
    counts=defaultdict(Counter)
    ids=set()
    history=set()
    projected=set()
    for root in ROOTS:
        for r in load(after/('answer-players-'+root+'.json')):
            counts[(root,r[2])]['公司']+=1;ids.add(r[0])
        for e in load(after/('answer-events-'+root+'.json')):
            counts[(root,e[5] or '')]['历史事件']+=1;history.add(e[0])
        for e in load(after/('industry-current-events-'+root+'.json')):projected.add(e[0])
    report['当前公司布局']=compare(original['公司'],ids)
    eligible={key for key,row in records(before,'deal') if not row.get('redirect') and row.get('stage') not in OUT_OF_FINANCING}
    report['历史融资投影']=compare(eligible,history)
    report['当前业务融资投影']=compare(eligible,projected)
    output.mkdir(parents=True,exist_ok=True)
    with (output/'旧分类映射与待确认.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.writer(f);writer.writerow(['原领域','原标签','业务领域','产业环节','可比较方向','技术','场景','归并依据','当前公司数','历史事件数'])
        for (root,raw),n in sorted(counts.items()):
            p=classify(root,raw);writer.writerow([ROOTS[root],raw,p['root'],p['group'],p['direction'],'、'.join(p['technology']),'、'.join(p['scenarios']),p['basis'],n['公司'],n['历史事件']])
    (output/'分类迁移集合对账.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
    print(json.dumps({k:[v['迁移前'],v['迁移后'],v['缺少'],v['新增']] for k,v in report.items()},ensure_ascii=False))
    if any(r['缺少'] or r['新增'] for r in report.values()):raise ValueError('分类对账存在差异，请检查')
if __name__=='__main__':
    audit(*(Path(v) for v in sys.argv[1:]))
