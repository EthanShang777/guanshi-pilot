"""Controlled business objects. Only the object of a current issuer disclosure is evidence."""
import re
from functools import lru_cache
from unicodedata import normalize

# Sector, existing family, canonical product or service, then exact synonyms.
# A word at the end of another product (e.g. equipment for making batteries)
# does not establish that the company supplies batteries.
TERMS = """
chips-computing 半导体 计算芯片=算力芯片 AI芯片=人工智能芯片 AI算力芯片=AI计算芯片 推理芯片=推理加速芯片 模拟芯片=模拟集成电路 模数混合芯片=混合信号芯片 通信芯片 射频芯片 电源管理芯片 存储芯片=存储器芯片 图像传感器芯片 MCU芯片=微控制器芯片 光通信芯片=光通信电芯片 光互连芯片 光芯片=光电子芯片 光电探测器 激光雷达芯片 数字信号处理器 车规芯片=汽车芯片 量子芯片 传感器芯片 交换芯片 控制芯片 GPU芯片=图形处理器 CPU芯片=中央处理器 DPU芯片 FPGA芯片 磁性随机存储器 功率半导体=功率半导体器件 碳化硅功率器件 氮化镓功率器件 IGBT模块 分立器件=半导体分立器件
chips-computing 芯片设计 半导体IP=半导体IP授权 EDA软件=EDA工具 芯片定制服务=集成电路定制服务
chips-computing 设备与材料 半导体材料 化合物半导体材料 碳化硅衬底 硅片=半导体硅片 晶圆检测设备 测试机=半导体测试机 半导体测试设备 存储测试设备 刻蚀设备=刻蚀机 薄膜沉积设备 半导体等离子设备 先进封装设备 半导体封装材料 半导体清洗设备 电子特气 光刻胶 光掩模=掩膜版|半导体光掩模
chips-computing 制造与封测 晶圆代工 晶圆制造 半导体封装=集成电路封装 芯片封装测试=集成电路封装测试 半导体测试服务
chips-computing 算力系统 量子计算=量子计算机 超导量子计算 离子阱量子计算 中性原子量子计算 智算中心=智能计算中心 AI服务器=人工智能服务器 光互连
health 医疗器械与诊断 体外诊断=体外诊断设备及耗材 诊断试剂=体外诊断试剂 分子诊断 免疫诊断 医用影像设备=医用成像器械|医学影像设备|医疗影像设备 X射线探测器 超声设备=医用超声设备 磁共振成像设备 CT设备 基因检测=多基因联检 基因测序仪 质谱仪 内窥镜=内镜 眼科医疗器械=眼科治疗器械|眼科器械 口腔医疗器械=口腔器械|牙科器械 骨科医疗器械=骨科器械 心血管介入器械 神经介入器械=神经介入医疗器械 血管介入器械 手术机器人 康复机器人 医疗机器人 手术器械 微创手术器械 吻合器 监护仪 血糖监测=血糖监测系统 生物传感器 脑机接口 植入式医疗器械 人工关节 隐形矫治器 眼科激光设备 康复医疗器械=康复设备 医疗美容设备=医美设备
health 药品与生物制品 抗肿瘤药物=抗癌药物|抗肿瘤新药|抗肿瘤创新药 肿瘤免疫治疗=抗肿瘤免疫治疗 免疫细胞治疗=肿瘤免疫细胞治疗 细胞治疗=细胞疗法 基因治疗=基因疗法 干细胞治疗 CAR-T细胞治疗=CAR-T疗法 免疫疗法=免疫治疗 单克隆抗体=单克隆抗体药物 抗体药物=抗体新药 双特异性抗体 抗体偶联药物=ADC药物 多肽药物=多肽新药 蛋白药物 小分子药物=小分子创新药|小分子新药 核酸药物=核酸新药 小核酸药物 mRNA疫苗 疫苗 人用疫苗 动物疫苗 中成药=中成药制剂 中药饮片 中药配方颗粒 化学药制剂=化药制剂 原料药=化学原料药 生物类似药 微生态制剂
health 生物技术 基因编辑=基因组编辑 单细胞测序 蛋白质组学 微流控芯片 生物芯片 工业酶 合成生物学试剂 细胞培养基
health 诊疗与健康服务 眼科医疗=眼科医疗服务 口腔医疗=口腔医疗服务 骨科医疗=骨科医疗服务 医疗美容服务 体检服务=健康体检 连锁药房=药品零售连锁|药品连锁零售 互联网医疗
health 医疗软件与研发服务 医药研发外包=CRO|医药研发外包服务|药物研发外包服务 医药合同研发生产=CDMO|医药CDMO 临床试验服务 临床研究服务 医院管理软件 医学影像软件
industrial 生产装备 半导体设备 半导体检测设备 半导体封装设备 真空设备 线束加工设备 锂电设备 光伏设备 纺织机械 农业机械 食品加工设备 包装机械 工程机械配件 数控机床 机床 工业机器人 工业相机 工业传感器 伺服电机 变频器 工业控制器 测量仪器 电子测量仪器 实验分析仪器 光谱仪 光谱仪器 电子显微镜 激光器 光纤激光器 激光加工设备 激光切割机 激光焊接设备 3D打印机 工业打印机 燃气轮机 航空发动机 物料搬运设备=物料搬运装备 仓储物流设备 自动化生产线 机器视觉设备 工业泵 压缩机 阀门 电梯
industrial 零部件与材料加工 精密加工 金属切削机床零件 紧固件 齿轮 链条 电线电缆 电磁线 轴承 铸件 压铸件 汽车零部件=汽车零配件 密封件 光电子器件 金属结构件 粉末冶金制品=粉末冶金工艺制品 液压元件 减速器 连接器 永磁材料
industrial 工业软件与集成 工业控制软件=工业控制系统软件 工业软件 工业自动化系统 数控系统
industrial 轻工制造 照明产品 家用电器 厨房小家电 纸包装 纺织面料 服装制造
materials 功能材料 锂电池正极材料=锂离子电池正极材料 磷酸铁锂正极材料 锂电池负极材料 电池隔膜=锂电池隔膜 固态电解质 光刻胶 电子化学品 电子浆料 电子陶瓷 功能陶瓷 复合陶瓷=陶瓷复合材料 碳纤维 碳纳米管 超导材料 半导体材料 化合物半导体材料 硅基材料 显示材料=半导体显示材料 稀土永磁材料 稀土功能材料 高分子材料 聚酰亚胺薄膜 光学薄膜 功能薄膜 胶黏剂=胶粘剂 导热材料
materials 基础材料与化工 特种树脂 合成树脂 有机硅材料 催化剂 涂料 工业涂料 农药 化肥=化学肥料 硬质合金 钨制品 铜箔 铝合金 铝型材 铝晶粒细化剂 钛合金 镍合金 不锈钢 特钢=特殊钢 水泥 玻璃纤维 浮法玻璃 建筑陶瓷
energy-environment 储能与电池 储能电池 储能系统=电化学储能系统 锂离子电池=锂离子蓄电池 锂电池 锂电池正极材料 动力电池 钠离子电池 固态电池 全固态电池 液流电池 电池管理系统 储能变流器 储能设备 氢燃料电池
energy-environment 发电与能源开发 光伏发电=光伏电站 光伏系统 光伏逆变器 光伏组件=光伏电池组件 光伏电池 太阳能电池 钙钛矿太阳能电池 水力发电=水电站 风力发电=风电场 风电叶片 风电装备 生物质发电 太阳能发电 火力发电 核电设备 石油开采 煤炭开采
energy-environment 供能与公用设施 充电桩 充电设备 换电站 城市燃气=城镇燃气 燃气输配 供热 电力供应 配电设备 电网设备 智能电表
energy-environment 燃料与资源循环 资源回收 再生资源回收 电池回收 动力电池回收 固废处理=固体废物处理|固体废物处置 污水处理=水污染治理|水污染治理服务 废水处理 垃圾焚烧发电 废气治理 烟气治理 危险废物处置 电解水制氢
communications-electronics 电子器件 光模块=光通信模块 光通信器件 光学镜头 电声器件 光电子器件 连接器 印制电路板=PCB|印刷电路板 柔性电路板 显示面板 液晶显示模组 射频器件 光学传感器 图像传感器 MEMS传感器
communications-electronics 通信设备与网络 无线通信设备=无线通信装备 卫星通信设备 光通信设备 通信传输设备 通信模组 物联网模组 通信天线 网络交换机 测试仪表
communications-electronics 消费与智能终端 智能手表 智能眼镜 AR眼镜 VR头显 视频监控设备 智能家居设备 声波电动牙刷 智能手机 智能音箱
software-enterprise 数据与云服务 数据库 云计算平台 数据治理 数据仓库 数据分析软件 数据中心基础设施=数据中心IT基础设施服务 云存储
software-enterprise 网络与信息安全 网络安全 数据安全 云安全 身份认证 网络安全软件 安全运营平台
software-enterprise 管理与行业软件 工业软件=工业应用软件 工业控制软件=工业控制系统软件 仿真软件=CAE软件|CAE工业软件 工业设计软件 研发管理软件 企业资源管理=ERP软件 供应链管理软件 客户关系管理软件=客户管理SaaS|CRM软件 仓储管理软件 生产管理软件 财务管理软件 人力资源管理软件 财税软件 协同办公软件 电子签名
software-enterprise 企业运营服务 数字营销 精准营销 效果营销 整合营销
finance 信贷与资产服务 融资担保=融资担保服务 融资租赁 财富管理 资产管理 信托管理 消费金融 供应链金融
finance 证券与交易服务 证券经纪 投资银行 证券承销
finance 保险与风险服务 财产保险 人寿保险 保险经纪
media 内容制作与发行 移动游戏=手机游戏 游戏软件 网络游戏 电子游戏 广播电视节目制作 影视节目制作 电视剧制作 电影发行 动画制作 动漫制作 图书出版 影视发行
media 活动与互动平台 语音社交=语音聊天交友 电子竞技 体育赛事
auto-mobility 整车与零部件 汽车电子=汽车电子产品 汽车座椅 汽车玻璃 车用轮胎=汽车轮胎 轮胎 汽车空调 车载显示 车载摄像头 车载系统 车载激光雷达 汽车转向泵 汽车转向系统 制动系统 电驱系统 新能源汽车零部件 电动两轮车 自行车=自行车整车 智能座舱
auto-mobility 智能驾驶系统 自动驾驶系统 辅助驾驶系统 无人驾驶环卫车
auto-mobility 车辆流通与服务 汽车维修 汽车租赁 汽车检测 二手车交易
consumer-retail 生活商品与服务 声波牙刷 电动牙刷 宠物用品 宠物食品 护肤品 功能性护肤品 化妆品 珠宝首饰 珠宝手工艺品 厨房小家电 小家电 智能家电 智能家居 家具 照明产品 运动服饰 休闲服饰
consumer-retail 餐饮与食品 方便食品 速冻食品 乳制品=新鲜乳品 休闲食品 烘焙食品 肉制品 酱卤肉制品 酒类饮料 白酒 啤酒 葡萄酒 软饮料 调味品 功能性食品 连锁餐饮
consumer-retail 零售与交易平台 跨境电商 农产品电商 珠宝零售 连锁超市 连锁便利店
agriculture-food 种植与养殖 生猪养殖 水产养殖 家禽养殖 水果种植 种业=农作物种子
agriculture-food 农资与装备 农业机械=农用机械 农用无人机 生物肥料 动物饲料 饲料加工
agriculture-food 食品加工与检测 乳制品 肉制品 水产品加工 白酒 葡萄酒 食品安全检测
property-construction 开发与工程 装配式建筑 市政工程 轨道交通工程 公路工程 桥梁工程 建筑装饰工程 室内装饰 消防工程 建筑设计 园林绿化工程 水利工程 保障房开发 产业园区开发
property-construction 物业与交易服务 房地产经纪 长租公寓 物业管理 商业物业运营
logistics 运输与履约 港口装卸 港口运营 港口物流 保税仓储 冷链物流 跨境物流 快递服务 航空货运 公路货运 货运代理
aerospace 飞行器与整机 无人机 航天器 运载火箭 商业卫星 通信卫星 SAR卫星 浮空器 电动垂直起降飞行器
aerospace 动力与航空部件 航空发动机 火箭发动机 液体火箭发动机 航空零部件 卫星载荷
aerospace 航天运营与在轨服务 卫星通信 卫星遥感 卫星导航 卫星在轨服务
robotics-automation 机器人整机 手术机器人 康复机器人 清洁机器人 物流机器人 仓储机器人 焊接机器人 末端配送机器人 工业机器人 人形机器人 协作机器人 四足机器人 巡检机器人 移动机器人 水下机器人
robotics-automation 核心零部件 末端执行器 机器人关节模组 力矩传感器 伺服驱动器 伺服电机 机器人减速器 精密减速器 灵巧手 机器人灵巧手
robotics-automation 自动化设备与集成 工业机器人系统集成 自动化产线 实验室自动化
internet-it 开发与应用服务 视频会议 低代码开发平台 网站建设工具
education-talent 教育产品与服务 职业培训 语言培训 留学服务 企业培训 在线题库
education-talent 人才服务 在线招聘 灵活用工
tourism-hospitality 住宿与接待 连锁酒店 酒店管理 度假酒店
tourism-hospitality 旅行产品与预订 在线旅游预订 定制旅行
"""

VOCAB={}
for line in TERMS.strip().splitlines():
    root, group, *words=line.split()
    for entry in words:
        word,_,alts=entry.partition('=')
        for token in [word,*filter(None,alts.split('|'))]:
            VOCAB[root,token.casefold()]=(group,word)

# Product class heads can carry narrow qualifiers, never customers or use cases.
QUALIFIER=re.compile(r'^(?:一家|自主研发的|自主|高品质|高性能|高端|高精度|精密|超精密|专业|新型|新一代|创新型|智能化|智能|核心|先进|新兴|国产化|国产|微型|小型|微小型|大型|轻量化|低功耗|超低功耗|高速|超高速|高频|工业级|车规级|医用|分布式|全自动|端侧|消费级|企业级|低轨道|低轨|电子级|工业用|高纯度|高纯|社会化|数字化|集成式|5G|3D|AI驱动的|基于AI的)')
ROLE=re.compile(r'(?:的)?(?:(?:研发|研制|设计|开发|生产|制造|销售|产销|研产|运营|加工|服务|供应|提供){1,4}商?|供应企业|生产企业|生产厂家|专业厂商|制造企业|生产厂商|研发企业|厂商)$')
UNSAFE=re.compile(r'禁止|不含|不涉及|不生产|不从事|尚未|计划|筹划|拟|可能|有望|将要|探索|筹建|希望|预计|意向|客户|应用于|服务于|适用于|用于|面向|所需|下游|上游|采购|代理|进口|为其|不提供|不做|不生产|非本公司|经销|投资于|竞品|关联企业|前身|原为|曾经|停止|退出|转型|不再|相关公司|合作伙伴|解决方案|项目推荐|涵盖行业|专用于|非主营|许可项目|一般项目|经营范围|概念股|行业资讯|新闻推荐')


@lru_cache(maxsize=30000)
def product(root, phrase):
    if not phrase or len(phrase)>44 or UNSAFE.search(phrase):
        return
    word=normalize('NFKC',phrase).strip(' 。.')
    for _ in range(5):
        for item in (word,ROLE.sub('',word)):
            for term in (item,item.removesuffix('产品'),item.removesuffix('技术')):
                path=VOCAB.get((root,term.casefold()))
                if path:
                    return path
        short=QUALIFIER.sub('',word,count=1)
        if short==word:
            break
        word=short


def objects(text, issuer=False):
    """Take direct objects after first-party business predicates. Never scan an article."""
    text=normalize('NFKC',text or '').strip()
    if not text:
        return []
    parts=[]
    for i,sentence in enumerate(re.split('[。;！!\n]',text[:420])[:4]):
        if not sentence or UNSAFE.search(sentence):
            continue
        # An issuer's own 主营业务 field may consist of just the product list.
        m=re.search(r'主要产品(?:有|包括|为|是)|主营(?:业务|产品)?(?:包括|为|是|有|覆盖)?|(?:主要|专业)?从事(?:主要从事)?|专注于?|核心产品(?:包括|为|是)|致力于|自主研发(?:的|生产)?|主要提供',sentence)
        if m:
            if len(sentence[:m.start()])>55 or re.search('客户|合作|其子公司|对方|服务商|通过|竞争|不|曾|供应商',sentence[:m.start()]):
                continue
            sentence=sentence[m.end():]
        elif not (issuer and i==0):
            continue
        sentence=re.sub(r'^(?:研发、生产(?:和|及)销售|研发生产|开发和销售|生产和销售|研发|研制|提供|生产|制造|经营|开发|设计制造|设计)(?:的)?','',sentence)
        sentence=re.split(r'(?:等|之)?的(?:研发|研制|制造|设计|生产|开发|运营|技术|销售|加工)|产品主要应用|主要包括|,',sentence)[0]
        if re.search('包括但不限于|领域|场景|相关行业|以及其他|等行业',sentence):
            continue
        for token in re.split(r'、|以及|和|及|与',sentence):
            term=token.strip(' :').removesuffix('等')
            if 2<=len(term)<=32 and not re.search('[()<>:]',term):
                parts.append(term)
    return list(dict.fromkeys(parts))[:12]

# Specific archived descriptions can be more informative than a directory.
# Preserve a named type of software / instrument / robot as written. These
# expressions apply only to the company's single current business label.
SUFFIXES={
    'software-enterprise':{
        '管理与行业软件':r'管理软件|分析软件|设计软件|仿真软件|运营软件|开发软件|财务软件|营销软件|采购软件|调度软件|协作软件|合规软件|监测软件|办公软件|自动化软件|生产软件|执行系统|管理系统|软件工具',
        '数据与云服务':r'数据库|数据平台|数据分析|数据管理|云服务|数据仓库',
        '网络与信息安全':r'身份验证|身份认证|网络安全|数据安全|安全软件|安全审计|安全检测',
        '开发工具与基础设施':r'开发工具|开发平台|开发框架|代码测试|代码审查|测试工具'},
    'robotics-automation':{'机器人整机':r'机器人','核心零部件':r'减速器|执行器|力传感器|触觉传感器|关节模组',
                            '感知与控制系统':r'运动控制系统|控制器|视觉系统'},
    'aerospace':{'飞行器与整机':r'无人机|直升机|飞行器|运载火箭|卫星',
                 '动力与航空部件':r'发动机|推进系统|动力系统|通信载荷'},
    'health':{'医疗器械与诊断':r'检测试剂|诊断试剂|检测试剂盒|基因检测|分子检测|辅助诊断|成像设备|影像设备|内窥镜|生命科学仪器|手术器械|植入物|医用耗材|手术机器人',
              '药品与生物制品':r'抗体药物|小分子药物|核酸药物|治疗药物|疫苗|细胞疗法|细胞治疗|基因治疗',
              '医疗软件与研发服务':r'管理软件|临床试验服务|研发服务|影像软件|医疗信息系统|诊断软件'},
    'industrial':{'生产装备':r'检测设备|测量设备|生产设备|加工设备|工业装备|制造设备|分析仪器|测试设备|测试仪器|自动化设备|成套设备|生产线|工业机器人|机床|传感器|激光器',
                  '零部件与材料加工':r'密封件|精密零部件|结构件|金属加工|铸件|模具'},
    'chips-computing':{'半导体':r'芯片|集成电路|处理器|半导体器件','设备与材料':r'检测设备|封装设备|刻蚀设备|半导体材料'},
    'finance':{'金融数据与软件':r'合规测试|合规软件|交易软件|金融数据|风控软件|管理软件',
               '支付与清算':r'跨境支付|在线支付|支付处理|支付清算','保险与风险服务':r'财产保险|责任保险|健康保险|保险经纪|风险管理'},
    'consumer-retail':{'零售与交易平台':r'电商|零售|交易平台','生活商品与服务':r'家居用品|厨房用品|护肤品|护理用品|宠物用品'},
    'energy-environment':{'储能与电池':r'储能系统|储能电池|电池正极材料|电池负极材料|电池电解液|电池隔膜',
                          '燃料与资源循环':r'废水处理|污染治理|污水处理|电池回收|金属回收|资源回收|循环利用'},
    'communications-electronics':{'电子器件':r'传感器|电子元器件|光学器件|连接器|光模块','通信设备与网络':r'通信设备|通信模组|通信天线|宽带运营'},
    'auto-mobility':{'整车与零部件':r'汽车零部件|电驱系统|动力系统|底盘|制动系统','智能驾驶系统':r'辅助驾驶|自动驾驶系统'},
    'media':{'内容制作与发行':r'视频制作|动画制作|影视制作|游戏发行|游戏开发|游戏研发|视频平台',
             '活动与互动平台':r'社交平台|交流社区|交友平台|内容社区'},
    'education-talent':{'人才服务':r'人才招聘|在线招聘|灵活用工','教育产品与服务':r'职业培训|教育软件|语言培训|教育培训'},
    'logistics':{'供应链软件':r'管理软件|物流软件|调度系统|仓储系统','运输与履约':r'配送|货运|货物运输'},
    'materials':{'功能材料':r'复合材料|功能材料|导热材料|绝缘材料|超导材料|防护材料|高分子材料'},
    'internet-it':{'开发与应用服务':r'开发工具|移动应用|编辑工具|内容平台|视频会议'},
    'agriculture-food':{'种植与养殖':r'种植|养殖|育种','食品加工与检测':r'食品加工|食品检测'},
}
BROAD=re.compile(r'^(?:其他|通用|综合|多种|新型|高端|先进|高科技|创新|智能化?|数字化?|新兴|传统|专业|专用|国产|国际|多功能|现代|各类|技术|企业级|一体化|信息|科技|多领域|消费级|智能硬件|新一代|自动化|研发|工业级|商用|软件|服务|系统|平台|产品|设备|移动|移动端|高性能|精密|多场景)$')


@lru_cache(maxsize=24000)
def archive_object(root, raw):
    if root not in SUFFIXES or not (5<=len(raw)<=20) or UNSAFE.search(raw):
        return
    if not re.fullmatch(r'[A-Za-z0-9一-龥 +.-]+',raw) or re.search(
            '待|未知|未披露|综合|其他|通用具身|通用服务机器人|具身智能机器人|消费机器人|工业云机器人|相关|概念|行业信息化|为主|面向|与|以及|和|及|或|方案|投资|采购|代理|运营商|研发商|制造商|软件机器人|聊天机器人|流程机器人|RPA|陪聊|数字人|智能体|软件开发服务',raw,re.I):
        return
    for group,pattern in SUFFIXES.get(root,{}).items():
        m=re.fullmatch('(.{2,14}?)(?:'+pattern+')',raw)
        if m and not BROAD.fullmatch(m[1]) and not m[1].endswith(('与','及','和','等','类','的')):
            return group,raw

# Open compounds are allowed only for single product nouns from the stated
# business field. Match the entire head, never infer from an arbitrary substring.
HEADS={
 'chips-computing':{
    '半导体': '通信芯片 射频芯片 控制芯片 芯片 传感芯片 计算芯片 处理器 光电子器件 功率器件 集成电路 存储器 探测器 光模块 晶体管 滤波器 二极管',
    '设备与材料': '刻蚀机 光刻机 掩模版 光刻胶 硅片 外延片 晶圆 测试设备 清洗设备 沉积设备 刻蚀设备 检测设备 半导体材料 封装材料 制程设备 半导体设备'},
 'industrial':{
    '生产装备':'生产设备 生产线 测试设备 机械设备 印刷设备 检测设备 检测系统 监测设备 监测系统 控制系统 传动系统 线性驱动系统 涂装系统 测量系统 加工设备 机床 传感器 变压器 电源 电机 压缩机 仪器 检测仪 分析仪 测量仪 测试仪 光谱仪 电子显微镜 工业相机 摄像机 激光器 工程机械 农业机械 纺织机械 机电设备 机器人 数控系统',
    '零部件与材料加工':'轴承 电线电缆 连接器 紧固件 阀门 铸件 金属制品 粉末冶金制品 模具 结构件 减速器 金属加工 零部件 配件 传动部件 液压元件 刀具 齿轮 泵'},
 'health':{
    '医疗器械与诊断':'介入器械 手术器械 医疗器械 治疗器械 诊断设备 医疗设备 影像设备 治疗设备 手术机器人 检测试剂 检测试剂盒 诊断试剂 监护仪 分析仪 质谱仪 测序仪 内窥镜 导管 植入物 植入器械 人工关节 医用耗材 医用材料 医用高分子材料',
    '药品与生物制品':'治疗药物 抗体药物 小分子药物 核酸药物 单克隆抗体 疫苗 抗体偶联药物 细胞治疗 基因治疗 免疫疗法 细胞疗法 化学药制剂 原料药 中药饮片',
    '生物技术':'生物芯片 蛋白质组学 基因测序 细胞培养基 生物试剂 工具酶 生物反应器',
    '诊疗与健康服务':'口腔诊疗 眼科诊疗 专科医院 连锁药房 医疗检验'},
 'materials':{
    '基础材料与化工':'铝型材 金属材料 合金 钢板 钢材 玻璃 玻璃纤维 涂料 金属粉末 冶炼 化学品 树脂 催化剂 化工原料 水泥 建筑材料 建筑陶瓷 饰面材料 塑料',
    '功能材料':'覆铜板 复合材料 功能材料 半导体材料 屏蔽材料 导热材料 防护材料 绝缘材料 陶瓷材料 电子材料 电池材料 电池正极材料 电池负极材料 薄膜 碳纤维 电子陶瓷 永磁材料 胶粘剂 橡胶制品 复合膜'},
 'energy-environment':{
    '储能与电池':'动力电池 电池系统 储能系统 储能设备 锂电池 电池隔膜 电池材料 储能电池 电池正极材料 电池负极材料 电池电解液 充电电池 电池管理系统',
    '发电与能源开发':'光伏组件 光伏电池 光伏设备 发电设备 光伏发电 风力发电 热力发电 水力发电 发电机 风电设备 太阳能电池',
    '燃料与资源循环':'污水处理 废水处理 废气治理 污染治理 废物处理 固废处理 环境修复 资源回收 电池回收 水处理设备 水处理药剂 废物处置 污泥处理',
    '供能与公用设施':'充电设备 充电桩 充电站 变压器 配电设备 电表 配电系统 开关设备'},
 'communications-electronics':{
    '电子器件':'光电子器件 光学镜头 摄像头模组 光学器件 连接器 光模块 射频器件 半导体器件 电声器件 天线 传感器 印制电路板 显示面板 摄像模组 显示模组',
    '通信设备与网络':'通信模组 通信终端 通信设备 通讯设备 通信网络设备 无线通信装备 测试仪表 通信天线 网络设备 路由器 交换机',
    '消费与智能终端':'笔记本电脑 台式电脑 平板电脑 显示器 摄像机 智能音箱 智能眼镜 智能手表 电视机 耳机 扫地机'},
 'software-enterprise':{
    '管理与行业软件':'管理软件 分析软件 设计软件 仿真软件 运营软件 财务软件 营销软件 管理系统 医疗软件 交易软件 协作软件 监测软件 工业软件 自动化软件 办公软件 工业控制软件 审计软件 企业软件',
    '网络与信息安全':'网络安全 数据安全 安全软件 身份验证 身份认证 加密软件',
    '开发工具与基础设施':'中间件 低代码开发工具 开发工具 编译器 开发框架',
    '数据与云服务':'数据库 数据仓库 数据治理 数据分析平台 云存储 云计算平台',
    '企业运营服务':'营销服务 广告投放 广告制作 数字营销'},
 'consumer-retail':{
    '生活商品与服务':'家具 家电 小家电 厨房电器 童装 服饰 运动鞋 珠宝首饰 护肤品 化妆品 清洁用品 卫生用品 家居用品 个护用品 宠物用品 宠物食品 玩具',
    '餐饮与食品':'乳制品 肉制品 烘焙食品 休闲食品 方便食品 速冻食品 饮料 调味品 白酒 葡萄酒 连锁餐饮',
    '零售与交易平台':'电商 交易平台 专业零售 电子商务平台 便利店'},
 'auto-mobility':{'整车与零部件':'汽车零部件 汽车配件 车载系统 转向系统 制动系统 轮胎 汽车电子 整车 底盘 汽车座椅 新能源汽车 商用车 车载显示屏 车用电机 电驱动系统'},
 'finance':{'金融数据与软件':'风控软件 合规软件 交易系统 投资管理软件 金融数据','信贷与资产服务':'融资租赁 资产管理 财富管理 消费信贷 供应链金融','保险与风险服务':'财产保险 健康保险 责任保险'},
 'media':{'内容制作与发行':'纪录片制作 影视制作 游戏制作 游戏研发 动画制作 音乐游戏 网络游戏 视频制作 图书出版 电视剧制作 电影发行'},
 'property-construction':{'开发与工程':'装饰工程 市政工程 工程设计 公路工程 桥梁工程 建筑设计 建筑施工 消防工程 园林工程 城市更新','物业与交易服务':'物业管理 物业服务 房屋租赁'},
 'robotics-automation':{'机器人整机':'机器人 无人叉车','核心零部件':'触觉传感器 力传感器 末端执行器 关节模组 灵巧手 减速器 伺服驱动器','感知与控制系统':'运动控制器 控制系统'},
 'aerospace':{'飞行器与整机':'无人机 飞行器 直升机 卫星 运载火箭','动力与航空部件':'发动机 推进系统 航空零部件 航空电子设备'},
 'agriculture-food':{'种植与养殖':'种植 养殖 育种 农作物种子','食品加工与检测':'食品加工 乳制品 水产加工 食品检测'},
 'logistics':{'运输与履约':'运输 配送 跨境物流 冷链物流 货运代理 港口运营','仓储与供应链服务':'仓储服务 供应链管理'},
}
ENDING={r:sorted([(word,g) for g,words in groups.items() for word in words.split()],key=lambda v:-len(v[0]))
        for r,groups in HEADS.items()}
REJECT_NOUN=re.compile(r'^(?:部分|一些|各项|精品|包含|含有|国外|国内|其他|多种|各|从事|通过|公司|一家|该|提供|研发|生产|销售|开发|基于|适用|用于|面向|包含|服务|经营|专业|主要|全球|国内|国际|中国|领先|打造|提供|其中|为|以|依托|自主|相关|先进|非|拥有)|'
    r'投资|代理|客户|市场|包含|上游|下游|配套|计划|产业链|一体化服务|相关|领域|转型|应用于|赋能|服务于|技术服务|销售|经销|供应商|咨询|贸易|维修|租赁服务|研究院|项目|研发商|合作|一站式|其他|各类|等|和|及|与|或|的|中介|测试服务|检验服务|集成商|行业|研究所|有限公司|企业|业务|制造用|概念|高端智能|技术推广|软件机器人|聊天机器人|流程机器人|RPA|虚拟机器人|具身智能机器人|通用机器人|产品线',re.I)


@lru_cache(maxsize=35000)
def concrete(root,phrase,role=False):
    """Require an unambiguous type, a non-generic modifier and a bounded noun."""
    if not phrase or root not in ENDING or UNSAFE.search(phrase):
        return
    text=normalize('NFKC',phrase).strip().removeprefix('一家')
    if role:
        m=re.search(r'(?:(?:研发|生产|制造|研制|开发|设计|研产|产销|供应|提供|运营){1,3}(?:商|企业|厂家|厂商))$',text)
        if not m:
            return
        text=text[:m.start()].removesuffix('产品')
    if text in {'集成电路芯片','高速相机摄像机','芯片半导体','智能仓储设备系统','高端机械设备','通用机械设备'}:
        return
    if not re.fullmatch(r'[一-龥A-Za-z0-9-]{4,15}',text) or REJECT_NOUN.search(text):
        return
    for head,group in ENDING[root]:
        if not text.endswith(head):
            continue
        modifier=text[:-len(head)]
        if len(modifier)<2 or modifier.isdigit() or BROAD.fullmatch(modifier) or not QUALIFIER.sub('',modifier):
            continue
        if modifier.endswith(('高端','新型','新兴','专用','技术','配套','用于','研发','生产','开发','制造','设备用','产业','材料用','科技','产品','设计','相关','多类','驱动的')):
            continue
        return group,text


# Whole, literal outputs found in verified business descriptions. Do not
# apply the header role/qualifier stripping logic to these additional nouns.
DISCLOSED_OUTPUT = {
    ('auto-mobility', '汽车车身覆盖件模具'): '整车与零部件',
    ('auto-mobility', '汽车车轮'): '整车与零部件',
    ('communications-electronics', '电子精密线缆连接组件'): '通信设备与网络',
    ('industrial', '各种起重设备'): '生产装备',
    ('industrial', '成套智能装备'): '生产装备',
    ('industrial', '数字检测仪器设备研发'): '生产装备',
    ('industrial', '自动灭火装置等安全应急产品'): '生产装备',
    ('industrial', '轨道交通机车车辆电气产品'): '生产装备',
    ('industrial', '轨道安全测控设备'): '生产装备',
    ('industrial', '风机研发'): '生产装备',
    ('materials', '各种深加工锂产品的研究'): '基础材料与化工',
    ('materials', '新能源汽车电池系统铝合金零部件'): '基础材料与化工',
    ('materials', '铝土矿开采'): '基础材料与化工',
    ('materials', '高品质铝板带'): '基础材料与化工',
    ('property-construction', '中高端建筑门窗幕墙五金系统'): '开发与工程',
    ('property-construction', '市政公用工程'): '开发与工程',
    ('property-construction', '建筑装饰石材'): '开发与工程',
    ('property-construction', '建筑防水材料'): '开发与工程',
    ('auto-mobility', '汽车内外饰件设计'): '整车与零部件',
    ('communications-electronics', '移动通信产业中射频金属元器件'): '通信设备与网络',
    ('health', '化学药品的研究开发'): '药品与生物制品',
    ('health', '婴儿保育设备研发'): '医疗器械与诊断',
    ('health', '现代中药研发'): '药品与生物制品',
    ('industrial', 'PCB精密加工检测自动化设备'): '生产装备',
    ('industrial', '子午线轮胎生产成套装备'): '生产装备',
    ('materials', '日用化学品原料'): '基础材料与化工',
    ('materials', '焊接钢管产品研发'): '基础材料与化工',
    ('materials', '锆系列制品的研究'): '基础材料与化工',
    ('property-construction', '定制化节能铝包木窗研发'): '开发与工程',
    ('property-construction', '新型建筑防水材料研发'): '开发与工程',
    ('property-construction', '照明工程施工'): '开发与工程',
    ('property-construction', '预应力混凝土管桩产品研发'): '开发与工程',
    ('auto-mobility', '新能源汽车动力电池热管理'): '整车与零部件',
    ('auto-mobility', '轮胎气门嘴'): '整车与零部件',
    ('industrial', 'HVLS风扇'): '生产装备',
    ('industrial', '传动设备'): '生产装备',
    ('industrial', '低压电器产品'): '生产装备',
    ('industrial', '割草机'): '生产装备',
    ('industrial', '智能控制器'): '生产装备',
    ('industrial', '电力电缆附件'): '生产装备',
    ('materials', '无机盐'): '基础材料与化工',
    ('auto-mobility', '半挂车'): '整车与零部件',
    ('auto-mobility', '车用交流发电机'): '整车与零部件',
    ('communications-electronics', '数据电缆'): '通信设备与网络',
    ('industrial', '减速机'): '生产装备',
    ('industrial', '多工位高速冷镦成形装备'): '生产装备',
    ('industrial', '工业控制阀'): '生产装备',
    ('industrial', '智能化纺织成套设备'): '生产装备',
    ('industrial', '机械水表'): '生产装备',
    ('industrial', '流体电磁阀'): '生产装备',
    ('industrial', '高低压开关成套设备'): '生产装备',
    ('industrial', '高压油缸'): '生产装备',
    ('materials', 'PCB光刻胶'): '基础材料与化工',
    ('materials', '丙烯酸'): '基础材料与化工',
    ('materials', '农药原药'): '基础材料与化工',
    ('materials', '尼龙66工业丝'): '基础材料与化工',
    ('materials', '工业用不锈钢管'): '基础材料与化工',
    ('materials', '有机颜料'): '基础材料与化工',
    ('materials', '表面活性剂'): '基础材料与化工',
    ('materials', '高分子材料防老化助剂'): '基础材料与化工',
    ('software-enterprise', '电子认证服务'): '网络与信息安全',
    ('agriculture-food', '森林培育营造'): '种植与养殖',
    ('agriculture-food', '节水灌溉材料'): '农资与装备',
    ('auto-mobility', '乘用车车身零部件'): '整车与零部件',
    ('auto-mobility', '内燃机'): '整车与零部件',
    ('auto-mobility', '内燃机气缸套'): '整车与零部件',
    ('auto-mobility', '发动机零部件'): '整车与零部件',
    ('auto-mobility', '汽车内饰件'): '整车与零部件',
    ('auto-mobility', '汽车尼龙管路'): '整车与零部件',
    ('auto-mobility', '汽车空调压缩机'): '整车与零部件',
    ('auto-mobility', '汽车精密零部件'): '整车与零部件',
    ('auto-mobility', '汽车线缆'): '整车与零部件',
    ('auto-mobility', '汽车轴承'): '整车与零部件',
    ('auto-mobility', '车用电机'): '整车与零部件',
    ('auto-mobility', '铝合金车轮'): '整车与零部件',
    ('consumer-retail', '农产品批发市场'): '零售与交易平台',
    ('consumer-retail', '品牌女装'): '生活商品与服务',
    ('consumer-retail', '燕麦食品'): '餐饮与食品',
    ('consumer-retail', '皮革专业市场'): '零售与交易平台',
    ('consumer-retail', '青稞酒'): '餐饮与食品',
    ('energy-environment', '热力供应'): '供能与公用设施',
    ('health', '化学合成多肽药品'): '药品与生物制品',
    ('health', '化学药品'): '药品与生物制品',
    ('health', '化学药品制剂'): '药品与生物制品',
    ('health', '医用高值耗材'): '医疗器械与诊断',
    ('health', '医疗检验仪器'): '医疗器械与诊断',
    ('health', '手性医药中间体'): '药品与生物制品',
    ('health', '抗肿瘤药物改良型新药'): '药品与生物制品',
    ('health', '注射针剂'): '药品与生物制品',
    ('health', '纯天然植物类心脑血管中成药'): '药品与生物制品',
    ('health', '肝素系列产品'): '药品与生物制品',
    ('health', '血液制品'): '药品与生物制品',
    ('industrial', '全自动数控轧辊磨床'): '生产装备',
    ('industrial', '包装专用设备'): '生产装备',
    ('industrial', '印刷包装设备'): '生产装备',
    ('industrial', '商用冷链设备'): '生产装备',
    ('industrial', '固体制剂设备'): '生产装备',
    ('industrial', '平板显示模组设备'): '生产装备',
    ('industrial', '焊割设备'): '生产装备',
    ('industrial', '瓦楞纸箱多色印刷成套设备'): '生产装备',
    ('industrial', '电脑针织机械'): '生产装备',
    ('industrial', '精密清洗设备'): '生产装备',
    ('industrial', '高等级专业电动工具'): '生产装备',
    ('materials', '双氧水'): '基础材料与化工',
    ('materials', '橡胶助剂'): '基础材料与化工',
    ('materials', '沉淀法二氧化硅产品'): '基础材料与化工',
    ('materials', '涤纶工业长丝'): '基础材料与化工',
    ('materials', '钛白粉'): '基础材料与化工',
    ('materials', '铜合金产品'): '基础材料与化工',
    ('media', '互联网游戏'): '内容制作与发行',
}


def disclosure_product(root,term):
    existing=product(root,term) or concrete(root,term)
    if existing:
        return existing
    group=DISCLOSED_OUTPUT.get((root,term))
    if group and not UNSAFE.search(term):
        return group,term
