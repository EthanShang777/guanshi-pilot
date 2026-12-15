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
