"""One manually reviewed source can support both industry and company paths."""
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re

from profile_evidence import LEGAL, PE, KR, LISTING


@lru_cache(maxsize=1)
def reviews():
    path = Path(__file__).with_name("directory-path-reviews.json")
    table = json.loads(path.read_bytes()) if path.is_file() else {}
    for key, (_, record, _) in OWNER_TITLES.items():
        if key in table:
            raise ValueError("Duplicate directory title approval")
        table[key] = record
    return table


def binding(key, name, root, raw, legal, url, digest, headline, group, leaf, code):
    fields = [key, name, root, raw, legal, url, digest, headline, group, leaf, code]
    return sha256(json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def literal(key, root, raw, legal, url, digest, headline):
    """No partial matches, generated product names or inferred labels for unseen IDs."""
    entry = reviews().get(key)
    if not isinstance(entry, list) or len(entry) != 5:
        return
    name, group, leaf, code, pin = entry
    if (not all(isinstance(v, str) and v for v in entry)
            or not LEGAL.fullmatch(legal or '') or not (PE.fullmatch(url or '') or KR.fullmatch(url or ''))
            or not re.fullmatch('[a-f0-9]{64}', digest or '')
            or not re.fullmatch(r'[一-龥A-Za-z0-9-]{3,24}', leaf)
            or not (headline or '').startswith(leaf)
            or not re.fullmatch(r'(?:(?:研发|制造|生产|设计|销售|开发|研制|运营|产销|经营|制作){1,3}(?:服务)?商?|厂商|服务商|服务提供商|供应商|提供商|开发服务|运营服务商|研产销服务商|开发和服务商)', headline[len(leaf):])
            or binding(key, name, root, raw, legal, url, digest, headline, group, leaf, code) != pin):
        return
    return group, leaf


def refine(result, key, name, root, raw, paths, decision, families):
    """Use only an independently approved destination for this projected detail."""
    if key in STATEMENTS and decision and decision.get('method') == 'reviewed':
        expected, exact, code, _ = STATEMENTS[key]
        target = families.get(code)
        if (name == expected and decision == exact and target and len(paths) == 1
                and (root, raw) == (exact['root'], exact['raw'])
                and tuple(paths[0]) == (exact['group'], exact['direction'])
                and target[0] == result[0] and not result[2]
                and result[1] == '待细分' and result[3] in ('档案产品线', '主业待核', '原行业保留')):
            return target[0], target[1], exact['direction'], '档案产品线'
        return result
    row = reviews().get(key)
    if (not row or len(paths) != 1 or not decision or decision.get('method')
            or (root, raw) != (decision.get('root'), decision.get('raw'))
            or result[3] not in ('档案产品线', '主业待核', '原行业保留')
            or result[2] or result[1] != '待细分'):
        return result
    pair = literal(key, root, raw, decision.get('legal'), decision.get('url'),
                   decision.get('hash'), decision.get('headline'))
    if (not pair or row[0] != name or tuple(paths[0]) != pair
            or (decision.get('group'), decision.get('direction')) != pair):
        return result
    from profile_subsectors import validate
    validate(decision, key)
    target = families.get(row[3])
    if (not target or target[1] == '待细分' or pair[1] == target[1]
            or result[0] not in ('unknown', target[0])):
        return result
    return target[0], target[1], pair[1], '档案产品线'


# Only approved disclosures whose title and URL were also read back on the site.
STATEMENTS = {
  "a7bb576cb4af7bd0d081bac5": [
    "玻芯成",
    {
      "method": "reviewed",
      "legal": "玻芯成（重庆）半导体科技有限公司",
      "url": "https://www.glassmicro.com/",
      "hash": "a9cc77d9cd712bb1266866371d720c9d39c1abfe3ab9be52de33b22f9ee26674",
      "root": "chips-computing",
      "raw": "半导体",
      "group": "半导体",
      "direction": "玻璃基半导体与先进封装"
    },
    "01.02",
    "304007e8c6b5429702f8635164e4101330f713d65a03c3f858e7b5155390235d"
  ],
  "afe5f8f2c842c74f1ed5ebd5": [
    "赛基生物",
    {
      "method": "reviewed",
      "legal": "杭州赛基生物科技股份有限公司",
      "url": "https://www.cell-genebio.com/fazhanlicheng",
      "hash": "8fe6caeb8078174a93eb60465b25f7fe908184760abc6bd5fd0f7f772848dc02",
      "root": "health",
      "raw": "生物技术",
      "group": "生物技术",
      "direction": "新型流式细胞免疫平台"
    },
    "13.03",
    "77ba4d946a7d2be7435fa053415af4e4a328283d9391fbb2572a0d45db1d7ccc"
  ],
  "5a5ff316cba7e20efcdc790c": [
    "建科智能",
    {
      "method": "reviewed",
      "legal": "建科智能装备制造（天津）股份有限公司",
      "url": "https://paper.cnstock.com/html/2026-04/29/content_2209470.htm",
      "hash": "2d91cf835271ccac0d04af38e44d9a3bce3c3418d5efa1bd7a39c12108fc4562",
      "root": "industrial",
      "raw": "智能装备",
      "group": "生产装备",
      "direction": "智能化钢筋加工机器人装备及配套软件"
    },
    "08.01",
    "15cb625f8cb2738f5ebacab84f414c5683a26cfde7575ccfcb15300f26be48e0"
  ],
  "a2fe2ea8ecb6900c6e253c3c": [
    "威达智",
    {
      "method": "reviewed",
      "legal": "苏州威达智科技股份有限公司",
      "url": "https://winrobs.com/",
      "hash": "8c6c25214cc6b92bd017c919b5cc4761689055ec120564cd4a13768ba979b627",
      "root": "industrial",
      "raw": "智能装备",
      "group": "生产装备",
      "direction": "智能检测设备和精密组装设备"
    },
    "08.01",
    "b9bae476182d91f44eb5d118dac30857749f486e6bab5663c307241264de9128"
  ],
  "153d5bd0b90c212a94415308": [
    "基石药业",
    {
      "method": "reviewed",
      "legal": "基石药业（苏州）有限公司",
      "url": "https://kjj.suzhou.gov.cn/szkj/sxdt/202112/884b2824b81f40ee8e54c0d9df737d15.shtml",
      "hash": "6270cae96f47daf886297a39177c8ac10c69dc22e4d1a92286bf6491ec62fd43",
      "root": "health",
      "raw": "创新药",
      "group": "药品与生物制品",
      "direction": "创新肿瘤免疫治疗及精准治疗药物"
    },
    "13.01",
    "77d46f0b2c708c13162f82c884306ef4038f8f354692b09d6f340b23557e9524"
  ],
  "1d39a69711328afe97f43290": [
    "圆木智能",
    {
      "method": "reviewed",
      "legal": "圆木智能科技（北京）有限公司",
      "url": "https://www.linkxcap.com/zh/portfolio/yuanmu-ai.html",
      "hash": "03e2e4026bc8bed428e244702f64daa71d568d6d9c826986b92b18ea0ade2a33",
      "root": "software-enterprise",
      "raw": "行业信息化",
      "group": "管理与行业软件",
      "direction": "智能排程与生产运营平台"
    },
    "06.04",
    "1d62d32bb979378cab6b88db6bf3d3601b7640041d07b6d2fced8636d659ab02"
  ],
  "40376947131eb2ff6fecbe67": [
    "方润医疗",
    {
      "method": "reviewed",
      "legal": "上海方润医疗科技股份有限公司",
      "url": "https://www.forerunnermed.com.cn/Index/index",
      "hash": "47aae276b41d498fbae880ffc77eb74a99c0f294a5cf6b4d5af855c126eb5f47",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "微创医疗器械"
    },
    "13.02",
    "71b06d952262a001f2e4c49ff7a63d1677d9a3aa6090b1ea6181bf82579281d0"
  ],
  "78f608a03e412a8777723213": [
    "沛嘉医疗",
    {
      "method": "reviewed",
      "legal": "沛嘉医疗科技（苏州）有限公司",
      "url": "https://www.peijiamedical.com/",
      "hash": "e04f79a4f731011045a82ddf5db3a101b78534e3e62e230ac39a505f619813e5",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "结构性心脏病和脑血管介入领域高端医疗器械"
    },
    "13.02",
    "42f97087bda0feb3c2800829efdc3441deb915fd1378fd9f131283127d73c112"
  ],
  "9c8e421f32b29de715108426": [
    "首药控股",
    {
      "method": "reviewed",
      "legal": "首药控股（北京）股份有限公司",
      "url": "https://paper.cnstock.com/html/2026-04/18/content_2201507.htm",
      "hash": "8fd4289352d9fd6312dd5b08f8a2857527ead43a3ecdeee4fe8b29ab44ee0499",
      "root": "health",
      "raw": "创新药",
      "group": "药品与生物制品",
      "direction": "肿瘤领域创新小分子疗法"
    },
    "13.01",
    "38cc670f34a677432f04c4e9807caf9c157b1da514fafa40745fb3a1a143f41a"
  ],
  "a0f7264d3cd56b2aace99e17": [
    "瑞芯微",
    {
      "method": "reviewed",
      "legal": "瑞芯微电子股份有限公司",
      "url": "https://paper.cnstock.com/html/2026-04/15/content_2199974.htm",
      "hash": "5706c188b2002d822fb2ea8e5afadf17ecb4547aedda51ebc615a28171387bed",
      "root": "chips-computing",
      "raw": "芯片设计",
      "group": "芯片设计",
      "direction": "智能应用处理器SoC"
    },
    "01.01",
    "0b5d0f0df85f858cf1988daebddb56d26f19dc01bf8b20732620a71035c7b5c8"
  ],
  "a4a9c1b61bb57ca58ff1202f": [
    "逸飞激光",
    {
      "method": "reviewed",
      "legal": "武汉逸飞激光股份有限公司",
      "url": "https://paper.cnstock.com/html/2026-04/18/content_2201359.htm",
      "hash": "dfa6b84bf72f4ca2d31023b01d6bb237f64d4414e6f19a13a0018ec629526d06",
      "root": "industrial",
      "raw": "智能装备",
      "group": "生产装备",
      "direction": "精密激光加工智能装备"
    },
    "08.01",
    "c69dcbdf6a3532bb1e7198f5a9c3f83b9585701b5dba9bc961cbfcde911bae4c"
  ],
  "d19afe435186a14778e45498": [
    "卓胜微",
    {
      "method": "reviewed",
      "legal": "江苏卓胜微电子股份有限公司",
      "url": "https://disc.static.szse.cn/disc/disk03/finalpage/2026-04-28/bcc527b6-aecc-4448-ac66-9a0d68963341.PDF",
      "hash": "5d4c1c65cfe6a551c84e0a224350efb552bcb0a74b3794e3958c7a8db5a174ca",
      "root": "chips-computing",
      "raw": "集成电路",
      "group": "半导体",
      "direction": "射频集成电路"
    },
    "01.01",
    "99f193a9d8a0b739205f4d8c072196eeaeb9591bac4065a51e77d61dae9bc4d5"
  ],
  "d367c24fb346c23d8aa50b08": [
    "建工修复",
    {
      "method": "reviewed",
      "legal": "北京建工环境修复股份有限公司",
      "url": "https://disc.static.szse.cn/disc/disk03/finalpage/2026-04-25/7671653a-6048-474d-bec6-5365dec30e09.PDF",
      "hash": "4b8fa6d15f59a7432f0854233cf29d5068a1e23c86b70aee840d3a81529cdb3c",
      "root": "energy-environment",
      "raw": "环保",
      "group": "环境保护",
      "direction": "环境修复解决方案"
    },
    "11.04",
    "f043275072760997c3fc7fee3e878eaebce4a6a1677e914d3c2083ce20dc706b"
  ],
  "e3f0478e5c619b77da836011": [
    "汇纳科技",
    {
      "method": "reviewed",
      "legal": "汇纳科技股份有限公司",
      "url": "https://disc.static.szse.cn/disc/disk03/finalpage/2026-04-25/e072024e-8d19-4f15-a40a-e95efc09c26f.PDF",
      "hash": "88a7cdeb38d5b8aaa2cb2d582ec662a4eb469741728e8431c548abf243504367",
      "root": "software-enterprise",
      "raw": "大数据服务",
      "group": "数据与云服务",
      "direction": "人工智能和大数据应用方案"
    },
    "06.06",
    "893a6279c0ebaa8c13ecb8732933176574c619a1a2ff22ad1e7899c555e62215"
  ],
  "6d0433651767e749dda31cc7": [
    "海柔创新",
    {
      "direction": "箱式仓储机器人系统",
      "group": "机器人整机",
      "hash": "cd6e0e321f1a2f8855e49be6fd0319cdb454d0c9960af5cd5081d852df5f0399",
      "legal": "深圳市海柔创新科技有限公司",
      "method": "reviewed",
      "raw": "",
      "root": "robotics-automation",
      "url": "https://sourcecodecap.com/companies/"
    },
    "07.01",
    "609a04c0f854198adb23c9650591bc1d3f2db67fb15ed4f026b2cb81d1c9ebe1"
  ],
  "90cad1b04a42a86eb9489f59": [
    "方泰电子",
    {
      "direction": "模拟及混合信号的设计、开发",
      "group": "半导体",
      "hash": "fb81da162357d890b04160fa6bccb19aaa4859c42277f5c3190557fe6b2683a9",
      "legal": "上海方泰电子科技有限公司",
      "method": "reviewed",
      "raw": "集成电路",
      "root": "chips-computing",
      "url": "https://www.qimingvc.com/cn/portfolio"
    },
    "01.01",
    "5e764d3de4a81ed5d2c2b4e344e81b2b9c43cf45718399df045e8739f92acda1"
  ],
  "18b1a41d521d0b2bb544f870": [
    "赞荣医药",
    {
      "method": "reviewed",
      "legal": "苏州赞荣医药科技有限公司",
      "url": "https://www.qimingvc.com/cn/portfolio",
      "hash": "8963ab01fcc644ebc20b1604abf4e207ac81ccbc9cf0e3dba149bed03218ff19",
      "root": "health",
      "raw": "创新药",
      "group": "药品与生物制品",
      "direction": "小分子创新药研发"
    },
    "13.01",
    "18386db9325c53beda6c13abdef0e2b5a524d7b093fc86a8cb6b98cc031f8e01"
  ],
  "7629068cae1a8d345df0fdc0": [
    "中海储能",
    {
      "method": "reviewed",
      "legal": "中海储能科技（北京）有限公司",
      "url": "https://sourcecodecap.com/companies/",
      "hash": "a8f4a3ce954bd96564ae70fb78ea696538f354e1d84833ac036125d46f7b94b9",
      "root": "energy-environment",
      "raw": "储能",
      "group": "储能与电池",
      "direction": "铁铬液流电池储能系统"
    },
    "11.02",
    "7423fe5622deaa04df44ac998eafb7fab13f52a6732b42333e20750c3520ce3d"
  ],
  "debc1924d46981759a627c3d": [
    "天辰生物",
    {
      "method": "reviewed",
      "legal": "天辰生物医药（苏州）股份有限公司",
      "url": "https://www.qimingvc.com/cn/portfolio",
      "hash": "f9944ef6337dccdcac6a4afff59ab6491eb01940d55c8d4fbca0a2793a51d239",
      "root": "health",
      "raw": "创新药",
      "group": "药品与生物制品",
      "direction": "过敏和补体领域创新抗体药开发"
    },
    "13.01",
    "09b5789492a89d4c26a6122af68264fbfa51a8947b41d0c80f8da19b34d69a2a"
  ],
  "251997db0cbcb3c13ab6a386": [
    "通灵生物",
    {
      "method": "reviewed",
      "legal": "厦门通灵生物医药科技股份有限公司",
      "url": "https://www.talentbiomedical.com/",
      "hash": "7dad798795a60cb76118419429012f28126f691a703b362b64d1cd1c81b4aad1",
      "root": "health",
      "raw": "医疗技术",
      "group": "医疗器械与诊断",
      "direction": "病理诊断"
    },
    "13.02",
    "79865c4ed05bf11e66ea342388795a567615160dd3254ad3e7ae8d056388d342"
  ],
  "6a500b8188055a462d9f6763": [
    "海尔施基因",
    {
      "method": "reviewed",
      "legal": "宁波海尔施基因科技股份有限公司",
      "url": "https://healthgenetech.com/",
      "hash": "1e9f4b522573593d1cb2e4bbdc0d2bf3fdc0602ca541043d05e860b5c1c727d2",
      "root": "health",
      "raw": "医疗技术",
      "group": "医疗器械与诊断",
      "direction": "分子核酸分析与鉴定"
    },
    "13.02",
    "42b59bda8cef0533f8c3a5f922e9bc161fbff2e6ab29e5fcc08490219d431afb"
  ],
  "76cd56b1a666c018fd636bcc": [
    "瑞科生物",
    {
      "method": "reviewed",
      "legal": "江苏瑞科生物技术股份有限公司",
      "url": "https://www.recbio.cn/",
      "hash": "cb12250111e45cd6ee3f41498a8c3927979410f4aa7696d43f0c87fe07cf5ce6",
      "root": "health",
      "raw": "生物技术",
      "group": "生物技术",
      "direction": "创新型疫苗"
    },
    "13.01",
    "497e0efec12dfb5127b0e0db5104e24c09891a851fc5ee42bc04cdca62e56a83"
  ],
  "a484ac05600a079cd683dabc": [
    "诚芯微科技",
    {
      "method": "reviewed",
      "legal": "深圳市诚芯微科技有限公司",
      "url": "https://www.cxwic.com/",
      "hash": "cea931940d5643cd626102417659fcb4a31da6da58aba262ab35a12d0c742584",
      "root": "chips-computing",
      "raw": "集成电路",
      "group": "半导体",
      "direction": "高性能模拟及数模混合集成电路"
    },
    "01.01",
    "4f4813f5bc61b740ec56f26a74e6062ace144ff628bb05378ecd6ca64568f20d"
  ],
  "c586bbea30b957a585b9acda": [
    "启明医疗",
    {
      "method": "reviewed",
      "legal": "杭州启明医疗器械股份有限公司",
      "url": "https://www.venusmedtech.com/",
      "hash": "4109efd829ea1d3f45ae507b9729b387d5283ef1ff966b8eea5c2808e9da969c",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "结构性心脏病经导管治疗产品"
    },
    "13.02",
    "bbef9404333a1e052b831ee2bfdbd89bd589663e64f9cf00cc03c64dee59125d"
  ],
  "3fefd5d33a6ab9658df5e057": [
    "药明巨诺",
    {
      "method": "reviewed",
      "legal": "上海药明巨诺生物科技有限公司",
      "url": "https://www.jwtherapeutics.com/",
      "hash": "a98073979f94cbb27fdda63b1897c368f7c94f324d0d57eeceab998ba3a3597e",
      "root": "health",
      "raw": "医药",
      "group": "药品与生物制品",
      "direction": "细胞免疫治疗产品"
    },
    "13.01",
    "2b2393b47078ac245bae51c2b824dadc4cac687b1e32ca44bd131345b216488a"
  ],
  "4246474af0056c9286c03d41": [
    "耐柯森",
    {
      "method": "reviewed",
      "legal": "耐柯森（北京）工业技术有限公司",
      "url": "https://kw.beijing.gov.cn/xwdt/kcyx/xwdtyqqy/202606/t20260629_4733694.html",
      "hash": "c2f81396eec7e2d65134113634ebbc8f55668618bbf1ef32af052640a428af48",
      "root": "industrial",
      "raw": "工业制造",
      "group": "生产装备",
      "direction": "板式换热器"
    },
    "08.01",
    "6178ab633eaaf563e54f2a96276757cef0dce5d87174c8a1de424713cdb63852"
  ],
  "cd813b948ff8630caa06af2b": [
    "科锐国际",
    {
      "method": "reviewed",
      "legal": "北京科锐国际人力资源股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2025-04-26/1223299939.PDF#page=138",
      "hash": "1db991f89a5144a1ee88e595f7be5503d9f4e765d2230afe4f673086edb4d4e2",
      "root": "education-talent",
      "raw": "人力资源服务",
      "group": "人才服务",
      "direction": "中高端人才访寻与招聘流程外包"
    },
    "18.04",
    "0c74473068f9c208908948ed4066d05c14996cb0ee1d8de05e8a8dcb33f90758"
  ],
  "0d4735c466776db1bccba809": [
    "南芯科技",
    {
      "method": "reviewed",
      "legal": "上海南芯半导体科技股份有限公司",
      "url": "https://static.sse.com.cn/stock/disclosure/announcement/c/202512/688484_20251217_5FJ1.pdf#page=42",
      "hash": "3579b2f6277d958ff0e9f383274d932866daae864d1e829edbb55205e5b0a309",
      "root": "chips-computing",
      "raw": "芯片设计",
      "group": "芯片设计",
      "direction": "模拟与嵌入式芯片设计"
    },
    "01.01",
    "afb10862d85a7d1ffe0e9929b19b8ff608ff81e44476c736799251cdae852411"
  ],
  "13310d15047fb48ad1b9d0b9": [
    "奥华电子",
    {
      "method": "reviewed",
      "legal": "西安奥华电子仪器股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2020-06-11/1207920425.PDF#page=6",
      "hash": "42343415ce5f2ea752a897b777f5922c68b1777e16929fbe7561a944786f5515",
      "root": "industrial",
      "raw": "工业制造",
      "group": "仪器与检测",
      "direction": "石油测井与测试仪器"
    },
    "08.02",
    "5520d0c41a1aa2ef30dcb74ff09a94074d850909c230799d1c22c1206475f339"
  ],
  "1c93262df031189e1edbd685": [
    "德美联合医疗",
    {
      "method": "reviewed",
      "legal": "德美联合（重庆）医疗科技有限公司",
      "url": "https://money.finance.sina.com.cn/corp/view/vCB_AllBulletinDetail.php?id=11971332&stockid=688050",
      "hash": "d7d8c898edb5d2a77a7e47a27d9c872d6d4f38ad435b8246aae025235012caeb",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "运动医学植入物与手术工具"
    },
    "13.02",
    "55c5e01b4cfb2ee30a90f68ea087c2b1ea9c2ea65b810c0dbab8da9a55afc638"
  ],
  "2f62c7c85c7546078c64b32d": [
    "镭测科技",
    {
      "method": "reviewed",
      "legal": "北京镭测科技有限公司",
      "url": "https://www.leice.com/list.asp?classid=9",
      "hash": "e21947979d69eaa6b3e53ec56f934793abcff39bb778b2bf93ee7e5864c58d8e",
      "root": "industrial",
      "raw": "工业制造",
      "group": "仪器与检测",
      "direction": "高精度激光测量仪器"
    },
    "08.02",
    "087f11b3d2eed7af98e50c350a71c487b539cfec7811bc88b2eec09111c74c00"
  ],
  "558cd71ec9d5464779a19224": [
    "晶方科技",
    {
      "method": "reviewed",
      "legal": "苏州晶方半导体科技股份有限公司",
      "url": "https://big5.sse.com.cn/site/cht/www.sse.com.cn/disclosure/listedinfo/announcement/c/new/2026-02-28/603005_20260228_AYEI.pdf#page=9",
      "hash": "4b116cd481236195e10ee5eb5180bf18f59e332912c4599ef587d1f5e9649d40",
      "root": "chips-computing",
      "raw": "半导体",
      "group": "半导体",
      "direction": "传感器领域的封装测试"
    },
    "01.02",
    "d8caed3829f904168a48276bb327e0deca3c85616b3ed78b4e2533db60f9f5fd"
  ],
  "66d158eaacb1c2abd8563819": [
    "钜泉科技",
    {
      "method": "reviewed",
      "legal": "钜泉光电科技（上海）股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2025-08-30/1224625243.PDF#page=11",
      "hash": "262cfd1b9430113936f1b9cae82ada40747dd4e8e8b465a4457388fa394f5041",
      "root": "chips-computing",
      "raw": "集成电路",
      "group": "半导体",
      "direction": "智能电网终端设备芯片"
    },
    "01.01",
    "0de6781a9f673b2c92f25015fc35d55f7a5ff9c7112e3623bc6dc74068da6110"
  ],
  "adeb85c845cf9c69af09295d": [
    "英集芯",
    {
      "method": "reviewed",
      "legal": "深圳英集芯科技股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2026-08-28/1225519143.PDF#page=10",
      "hash": "4e3a7a873512406edf56ca6e97157c8b4f0039c49b7df7a02a7436899f389bc9",
      "root": "chips-computing",
      "raw": "芯片设计",
      "group": "芯片设计",
      "direction": "数模混合集成电路"
    },
    "01.01",
    "cabd8a6bd7cd1a438185004846030e0a2cea794d00d07408d4ecdc8f18899cff"
  ],
  "e146f1df0de2672cbc127f79": [
    "优控智行",
    {
      "method": "reviewed",
      "legal": "苏州优控智行科技有限公司",
      "url": "https://www.sipac.gov.cn/kjzszx/tpxw/202401/b2a33c7de9b64df49d9088f45ccb4fe9.shtml",
      "hash": "678233a8ffb6464abc96ea43ebe57f72b076e73060fad20abfbbd938a47828dd",
      "root": "auto-mobility",
      "raw": "汽车出行",
      "group": "智能驾驶系统",
      "direction": "智能驾驶系统方案与域控制器"
    },
    "09.03",
    "969c855c2b9ba0f456ab7ed1d5092161545486eaf7c3729f68dd0b59e8a6e3ff"
  ],
  "e32e1d1f2ef40988120b47cb": [
    "赛诺医疗",
    {
      "method": "reviewed",
      "legal": "赛诺医疗科学技术股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2026-03-26/1225032368.PDF#page=6",
      "hash": "59aa8d3d1d2e9761d6d387c70aff4bcd165f17be6645a9d46fe406d350c29054",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "高端介入医疗器械"
    },
    "13.02",
    "bbadbd2c6c7107988b67b4dfc8c1862734d1ded0d63fff10d59d0234f9548871"
  ],
  "ebcd426986aebdb36f56c134": [
    "理邦仪器",
    {
      "method": "reviewed",
      "legal": "深圳市理邦精密仪器股份有限公司",
      "url": "https://static.cninfo.com.cn/finalpage/2025-04-24/1223236831.PDF#page=2",
      "hash": "571750ba44d5a6faece7432f09618f88ecc808b250d67d714f538e282e70ed44",
      "root": "health",
      "raw": "医疗器械",
      "group": "医疗器械与诊断",
      "direction": "医疗电子设备与体外诊断产品"
    },
    "13.02",
    "0e0ccf5c298b08178a4e844b84de261189cecb3c1bfdf5da754f1797fef93e70"
  ],
  "bf9bb7c5e64aff262252e529": [
    "芯辰半导体",
    {
      "method": "reviewed",
      "legal": "芯辰半导体（苏州）有限公司",
      "url": "https://www.xinchensemi.com/",
      "hash": "082ab7acde56ea18fa0cf02067930779f7ec2d0baa9975ffa8fb0f06fb016800",
      "root": "chips-computing",
      "raw": "集成电路",
      "group": "半导体",
      "direction": "半导体光电芯片"
    },
    "01.02",
    "f36f253afb5014055a2ab8c3be56222b151b3137a3f03f96fe0ab6f0c91f30a7"
  ]
}


def statement_path(key, row, profile, entry):
    if key not in STATEMENTS:
        return
    name, detail, code, pin = STATEMENTS[key]
    if (name != row.get('name') or name != profile.get('name')
            or row.get('registeredName') not in (None, '', detail['legal'])
            or detail['legal'] != profile.get('legal')
            or entry.get('status') in ('identity_conflict', 'source_conflict')
            or any(row.get(f) for f in ('identityCandidates', 'namesakes', 'identityWarning',
                                        'legalCandidates', 'redirect'))):
        return
    from company_enrichment import public_statements
    source = public_statements().get(key)
    archive = json.loads(Path(__file__).with_name('reviewed-archive-sectors.json').read_bytes()).get(key)
    data = [key, profile, archive, source, detail, code]
    if sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode()).hexdigest() == pin:
        return detail


# Only the reviewed publisher header, not a generic event or registry label.
OWNER_TITLES = {
 "61781d83a7eaed57706698f9": [
  "电子商务",
  [
   "致美生活（北京）科技有限公司",
   "零售与交易平台",
   "二手时尚闲置交易",
   "15.03",
   "8c9a54d07f9a1f292fc85f43346959b0694aa49487aa602c609226aae951a9b3"
  ],
  "e024869bb09c3fc35366e2cb3163ac8fd20c971855d66fd6ffcbc33391574087"
 ],
 "8751889139f4bb4acf021e55": [
  "电子商务",
  [
   "批批网",
   "零售与交易平台",
   "服装B2B平台",
   "15.03",
   "fc027cb7a459a2c7dd3a726e952b5b95d909094319bf2c25d5483660afc776d7"
  ],
  "65db9f314dd7cbbedbbb59498edbe8ccd68a1b8228d33492c3c5d5b89a9e9920"
 ],
 "934dfca5dc3018b743c2f754": [
  "电子商务",
  [
   "成都药王科技股份有限公司",
   "零售与交易平台",
   "医药电商B2B交易",
   "15.03",
   "203d334568698a72e62b7085cdf4a04e6f6f8ef7f482941526775c00141d917a"
  ],
  "c54496118f480acbb2365e803d6e2cf8aef0f00416b4257a70dc7893a774683d"
 ],
 "999e2a67a12a977a9264f1a8": [
  "企业服务",
  [
   "世展智能",
   "管理与行业软件",
   "活动管理平台",
   "06.03",
   "b22714f77ad3982f9e51d72a6031cf4a0326a74ba44db6bc528570f6b7d1ff38"
  ],
  "0bf9c740f2f2cfe7263c4a95eb059a56db6d17bf8fd667fc3c93fca116b2e45f"
 ],
 "aee2955c90d323f0f9ec41b1": [
  "企业服务",
  [
   "愿景仿视",
   "数据与云服务",
   "仿真可视技术",
   "06.06",
   "762bdcceed803837f993ca0ee2729b5246519ed269ced83a0e314da0ee490822"
  ],
  "67bd5ce6bf7d5948fed37d63b2eb0f605f78b9b13f03dde910e7d3368d9f4e92"
 ],
 "c280a123159351b53003cfb7": [
  "电子商务",
  [
   "铭朋信息",
   "零售与交易平台",
   "生活用品采购平台",
   "15.03",
   "97fe88c9a22ab8c98f1d2410d03ec048867fee72652942f07ad7b27e7f7a2676"
  ],
  "c8750268c05288240b41ed878083d9577627181deab491b72700755760880ff3"
 ],
 "c3d5f135f350e1a3d1fad17b": [
  "电子商务",
  [
   "北京创锐文化传媒有限公司",
   "零售与交易平台",
   "化妆品团购特卖",
   "15.03",
   "155325d4ec3d8275d020312c2105b1cd3f0c5ac7cbf073c74cb599a0cd49d633"
  ],
  "392b6af94518c5d5c50251ccb741d15002d2ac7a199e23c10b86625424ca5081"
 ],
 "cfb58f2975d9d9b165b8319e": [
  "金融服务",
  [
   "天道计然",
   "信贷服务",
   "个人消费金融",
   "17.01",
   "e3c1996f4669fee7d283cf80e2226ff42a1e39609631e0e51cbb6ef06b9e4633"
  ],
  "5d565cd26b84f72c98001ac15135335319c8672d5fa2cfafe72d0b46e6608b62"
 ],
 "d0a8e0b4ed6b933a67cfd01a": [
  "电子元器件",
  [
   "磁明科技",
   "电子器件",
   "继电器开关",
   "03.02",
   "c300d39e85f96485b174db5c2b16b7fd8f313774b14a79cd6aab4299749b5ddd"
  ],
  "64fb51e1314cef93aee4fd3cc1a9389081b632c323e308fde3f6daf5530ba70e"
 ],
 "d5d22be8e84404496ad5cdb0": [
  "电子商务",
  [
   "醋溜网络",
   "零售与交易平台",
   "淘宝商品导购",
   "15.03",
   "018b16a068b779ac57662bed99b54a86715cec09a0f1e42cac3d09ae846a0fb5"
  ],
  "36f7db98e203f01fff0155ce42026a589743ecb5efed266fecfb8172b4f2fa7f"
 ],
 "e278d6aa0b7c4f6799c4e08b": [
  "行业信息化",
  [
   "绿云科技",
   "管理与行业软件",
   "酒店云PMS",
   "06.04",
   "535579295022284ff40b5a85d389771f66495a1da8cb8865be1181e3672c2fd5"
  ],
  "5237d9ba6a6498d117ad6eed7b768114337e0c30b643f749b2efc34c78d8db4a"
 ],
 "9dc45078b7c4150ef216e85a": [
  "行业信息化",
  [
   "链库",
   "管理与行业软件",
   "冷库大数据服务平台",
   "06.04",
   "7eabf328b722096b254b455f63972b134b3ee93eec7a47002d74991c1a0c1d32"
  ],
  "358538d70408eb400c263b7a70b8cf39253728c5ad80125f886ac6f3bc5234ba"
 ],
 "3b77ae85cb76862b1a5c48c2": [
  "文娱传媒",
  [
   "成都开心音符科技有限公司",
   "内容制作与发行",
   "音乐铃声共享制作",
   "16.01",
   "9649a8001db0db0e3a7849d7e295fcd4ccab9a31177c2c45f4ca40f3918d1622"
  ],
  "ea9acaba192895ffca64d524165b8ccc2a93e3878dd7920490d30fe2ddcf75e8"
 ],
 "a4c104feb0f20621dd774eb8": [
  "行业信息化",
  [
   "博研智通",
   "管理与行业软件",
   "交管信控引擎底座",
   "06.04",
   "aa72509a208b104f20da9dabc1a76163f68a9fd2dd592662ef7f193ac7d4dcac"
  ],
  "2b86384cbbff845607d51d0bf9c102c01ee39b8b69408b4b39d1ed66fe3891be"
 ],
 "eaff6fbbfdb4a01f464849b1": [
  "行业信息化",
  [
   "乐软世纪",
   "管理与行业软件",
   "物业地产智慧方案",
   "06.04",
   "06a8c0655d11717e3bd0c3f26dc1d29929093bfba88a51e6eee4d09a79219f72"
  ],
  "d74a58b8c3829a364f1e1e51c3c66207ab599a42af849e23b9930784101c9bbb"
 ],
 "f86fd5bc50e1e128142c81c0": [
  "电子商务",
  [
   "花伍鲜花",
   "零售与交易平台",
   "花卉交易平台",
   "15.03",
   "464ee3d137e0b261db863e7fbac4f2a82c202ab7a0b6ddaf0f9edf7398ee107d"
  ],
  "cc30e3ef195e26ea359a2647c176e4d04de1ec9662d819c8cc206ea462744d37"
 ],
 "f1415d6b13333d49998add4e": [
  "大数据",
  [
   "北京聚道科技有限公司",
   "数据与云服务",
   "基因大数据分析平台",
   "06.04",
   "89bbab0fcaa2b75e00a3d1e375b94090d66f389d9d4ac7ea0750076bae349d33"
  ],
  "c93a7a4ae88b187a93ec4cb3e81c80eb095dc73f422f90370740337313a36adc"
 ],
 "ce63e29fa69a638f9866a782": [
  "企业服务",
  [
   "知微行易",
   "管理与行业软件",
   "企业智能数字化",
   "06.03",
   "b39c40a358b9936b2b3760048259451b03e91b145ca4bcbd2348b9682525be28"
  ],
  "4179a23b9e529277c4316a2de2980743013871dbe85f5014a1ac2771d0a84834"
 ],
 "08e16a425273c5ffe9f05dd3": [
  "行业信息化",
  [
   "车满满",
   "管理与行业软件",
   "智能物流管理系统",
   "06.04",
   "2f271347415f040b5b6236e08bea4ecb63fd4b9b3604b9295b96c1e6508737e4"
  ],
  "a08128ee4cddb219fe6499fb0686afd98820f8ac7d13e8fc27e1d85c2f669c8b"
 ],
 "0ddea055d817fe4de8e5e344": [
  "新消费",
  [
   "植护",
   "生活商品与服务",
   "日护家居母婴用品",
   "15.02",
   "6d851640d03eff700294eb4cdf7fedf1e14a8e7b289dde9e9ca9a31f0510e227"
  ],
  "07b1b3722c538f5cc8fe5feb991bebafe3f87772067333ca234c6f35db9e28fb"
 ],
 "2333550126e5e02956adc31d": [
  "文娱传媒",
  [
   "五人成军",
   "活动与互动平台",
   "足球IP赛事",
   "16.04",
   "998d9f635428c18865298bc0894ae56c896c4cbc2913c8542e6652e0600b2a48"
  ],
  "260ad96e25a4644c020e20c9a1b2da9fcb80c7b5daa7e27ab3f98a552961bdcf"
 ],
 "2347af96cd0f8fc661b82c33": [
  "金融服务",
  [
   "后河出行",
   "信贷与资产服务",
   "汽车融资租赁",
   "17.01",
   "ec4e52849c9ccbc9221cb2572ee42b7ad530ee6bcb0d57c2b335b2ad5b92766f"
  ],
  "2a921372a33cd1de139c58c81b8b6c94961c8d20d16ed01b910b331e29272789"
 ],
 "283adc749c449c9c00e7c1f1": [
  "行业信息化",
  [
   "洽斯特",
   "管理与行业软件",
   "餐饮管理平台",
   "06.04",
   "1ab634c501993590ee1dedb6ba2725cf46f9fa56818b96c94858f16343e5164c"
  ],
  "2286a29b076b81fb879ebf8192eea54ba46c66def43f0f130b858b2e1aa4c373"
 ],
 "2a06d930f449cbdfe0a50f2b": [
  "行业信息化",
  [
   "芯极客",
   "管理与行业软件",
   "半导体CIM方案",
   "06.04",
   "5d0192c447f80185eb77b18fcc351d97ccdde179fb1a84bc31ae4a7c6efe90c3"
  ],
  "b16b5376750cbac6d3322be3fb8d9b70ae63ad7da9e1b8fd8e35dc6998492f11"
 ],
 "402c2f924bdad1e683332273": [
  "电子商务",
  [
   "这里信息",
   "零售与交易平台",
   "社交电商平台",
   "15.03",
   "7491eeaeb142a425cbf60157fce742711e9bfcf179c5f60da7048a97f8ddd5f0"
  ],
  "b3fef860c1724ca2e2cd7fec85ced3a3ef62b9912865f83e887bbc7c463c6fa8"
 ],
 "404c7a21a43b643f6a36eabc": [
  "行业信息化",
  [
   "凌云智擎",
   "管理与行业软件",
   "CAE仿真软件",
   "06.04",
   "67c0189dbfaa333986d8a9c52390d10d6231ba07cd2e78a1f93054811886f507"
  ],
  "a10a066a9bcd65955f9fd61de66ebfff6a41fd0c808542fcd9ef0536e9623cae"
 ],
 "4986fdb4aef0732c65a03945": [
  "新消费",
  [
   "中誉宠物",
   "生活商品与服务",
   "宠物食品",
   "15.02",
   "d12b1647967ff160356ce5f9e28a02c4cefe292919fd070fc7d0e9ff96328b52"
  ],
  "b618f7b790be7b79d3867abfc6e9d10eb6183f217f8aceb4bdb602903316839e"
 ],
 "4ae86884bc6b623b0611135c": [
  "电子商务",
  [
   "度行企业",
   "零售与交易平台",
   "移动社交电商分销",
   "15.03",
   "519430d3445b3103ed608e3fddfd82ccec5249b4b74e2f1fd27461767807a238"
  ],
  "8cde6e1a4792715895771e7d337d5b166be1570613840958569f6014f9acc640"
 ],
 "5204a8fad4aba279a340c8db": [
  "大数据服务",
  [
   "行知技术",
   "数据与云服务",
   "智慧教育大数据分析",
   "06.06",
   "ee992234680b0e706cd3aa9241d8711105836086afb0bb18b248fa65a6cef9cc"
  ],
  "d6df6e35142c838650fdd6e9b7ddaa8d20ceb3300c8e0820cf2738f0f4f7a0ef"
 ],
 "53c9cdaab2dff0c7691a617c": [
  "文娱传媒",
  [
   "人民视听",
   "内容制作与发行",
   "直播短视频",
   "16.01",
   "3126aa451eb45d3485bba276ca9c0e26ce1a5db4029ab813773dbb5eb839534b"
  ],
  "2810e73e0f09a0f69c69749ac8b8e190ea5f1c459e551ee2f158bebed5f2a880"
 ],
 "577873d7c6439d358711e1c8": [
  "汽车后市场",
  [
   "北京淘车",
   "车辆流通与服务",
   "二手车新零售",
   "09.04",
   "53f4a1c88d494e5f3201deaebdbd5f86ec6de93b61490ed9eabc19448e48b66a"
  ],
  "0df9e698f7b3fb6d0fc08598ba9c1e144d2d2356b0f0c149ad710a1af40d49e7"
 ],
 "6013a0167d0555c08096b962": [
  "行业信息化",
  [
   "热度星选",
   "管理与行业软件",
   "电商SaaS",
   "06.04",
   "5f30f5bc766ccf8d4e535fb9dcbb047109607ed4768074961055676b8dc64917"
  ],
  "5467adf7714ca154ad0ffffd8bc4a2ec7f805c8700181cf2308b97a17e9725c3"
 ],
 "696537ea528093671fadfbf7": [
  "电子商务",
  [
   "乐村淘",
   "零售与交易平台",
   "农村电商平台",
   "15.03",
   "588b38234fa95417cbb1ee8506f69f576252764671f2a372221fe621c8365ba8"
  ],
  "6f3555252c093ef6b9e50d6ec6785c98bfbf711724ec74a12b03e9b93bebf02b"
 ],
 "7d0bd2a3f6e5644e68fc2360": [
  "行业信息化",
  [
   "智易农批",
   "管理与行业软件",
   "农贸批发SaaS",
   "06.04",
   "318fc836cef5f30861dded91317d19daa1dbae35fce41a8a20470833a15607c1"
  ],
  "c4b350c369bf790cf67666e9efb8cf37fbcad95b563e914085616a13ccc9bb79"
 ],
 "864c4737af743df37337f201": [
  "批发零售",
  [
   "国免GDFS",
   "零售与交易平台",
   "美妆零售",
   "15.03",
   "8103687ca450cc10d0abf03649b058d86359187cba4f0f366b5628ac81ff4a82"
  ],
  "391aae911cb35a31fb3b7586765e8aae999186498ad417d096c995c0ed6b3d1b"
 ],
 "898a403fb46f30fe58a54259": [
  "行业信息化",
  [
   "蓝卓工业",
   "管理与行业软件",
   "工业互联网平台",
   "06.04",
   "51a914e2578b4a0d74139429cccaa142508ebd3ea1558749b87f9e5b5e0a23de"
  ],
  "12eeabfcd0c5330e2b451e56fade60d6bdfe4db92a0b500435c3c97d6fdec69d"
 ],
 "8c24469ecedcbde79dc6ca43": [
  "行业信息化",
  [
   "混沌能源",
   "管理与行业软件",
   "能源管理数字化平台",
   "06.04",
   "2e8247c1e8c0887932ca1f2d5375d5f1d5851f50658831dd3816bd3dfb534e46"
  ],
  "fc71340137efaf61993b8a7489247fbd43939b18333d94ff061e5aa744a6779b"
 ],
 "9bcebc3b6efec94c175a4102": [
  "汽车后市场",
  [
   "车置宝",
   "车辆流通与服务",
   "二手车C2B交易平台",
   "09.04",
   "d503afb2cf1e50c655470c40fc22aac2fe4bf1c96c5394fc7e5de746d080c75c"
  ],
  "ad1538973b6c89d7127a9fe30ee668003c3349612495e8062f4d3e2991070523"
 ],
 "9d69c56baff203e3f1b8e78f": [
  "企业服务",
  [
   "甄云信息",
   "管理与行业软件",
   "采购数字化管理平台",
   "06.03",
   "c39c83149d4df42c38e8869efce1edece337abcc0610b600c5f2cdfb269180bb"
  ],
  "b2c9b6be472097224646f75d455f3ba10fbcf81510385d87c2ec29bc865704d4"
 ],
 "a500db06a62093e7c16cb6b2": [
  "电子商务",
  [
   "喜购宝",
   "零售与交易平台",
   "B2B电子商务平台",
   "15.03",
   "06eb6589a46e6f3428d4afd757c19b59c2af5c13a7a05e2e01e45efdc9916001"
  ],
  "fd6c380258fa7bdbb39d5a6e89b28a961db8bb4983683ddc1f5b201f4bb58937"
 ],
 "af701857ff90ccd100283af9": [
  "企业服务",
  [
   "云智慧",
   "管理与行业软件",
   "应用性能管理平台",
   "06.03",
   "226539cc3a92925599f9d5b0c0bf70784e94d5a18e1fb32cc18c0b878aef312d"
  ],
  "fb7bdabd6c070900516a79e8460a278b8ef53314690a8ee8c5eac4024f2feec9"
 ],
 "b6d30f0250d83d07d04288f3": [
  "行业信息化",
  [
   "辰知科技",
   "管理与行业软件",
   "校园信息化SaaS解决方案",
   "06.04",
   "91e9c1d37552af740fd1446052b0dea7012e2f084c05b0c34393faf5cc25afcc"
  ],
  "6610f5e27bfed523a2805ca61d92af201defc68d59e377dfc1585a293e8f91d0"
 ],
 "c6da5237313b1f46b66676c2": [
  "电子商务",
  [
   "公拍网",
   "零售与交易平台",
   "网络拍卖平台",
   "15.03",
   "009be8e215ee9aadb3b6c119fea37fd5745631fb524e763d46aa64176f9745dd"
  ],
  "c0e55321e4615e1b8c717105d38f83d91f5e45d51da7005c742bba57f726afc5"
 ],
 "d9c6fe7284587f85d5ab2604": [
  "企业服务",
  [
   "云简软件",
   "管理与行业软件",
   "业财融合SaaS",
   "06.03",
   "79a0bf268d1a1128999113dc4a60ebeb9b86b0d1d2269e6181225988897ee829"
  ],
  "860532b553920137936a3766d19bb09cfb959a0fc7cadbdbbe13e4f9b1a75065"
 ],
 "d9c9821ec9d637a8133a4e7b": [
  "行业信息化",
  [
   "智周深鉴",
   "管理与行业软件",
   "复杂工业控制方案软件",
   "06.04",
   "305228edd12ff12ddefdac4400c24665843ec635edde72b9f244084c968d6397"
  ],
  "6be47ae55678f4ec05512de627136ed0acd2085bc1acfbf348df59da79a1d065"
 ],
 "ed574fc5b597d559c5304c73": [
  "企业服务",
  [
   "亿方云",
   "管理与行业软件",
   "企业文件管理协作SaaS",
   "06.03",
   "241e77262178b448ab3dcccd02444b2e99f09a729d88c337820dc9c2306ae77f"
  ],
  "41d52d97862905983795f2b12068d363ca13c5a68ba491fb2e476876ceb9c627"
 ],
 "fbd9f1a82b33323c6e3076a9": [
  "电子商务",
  [
   "拍库科技",
   "零售与交易平台",
   "跨境拍卖在线交易平台",
   "15.03",
   "9e4a92043566b44b0d4b5f03dffbf87a0d00884237a42b782fa04c768311c7cc"
  ],
  "1ae71e0bc8f7f6b58fc35ff1f66bd50cfba54b6451aa6fcade3c0672a1d34e8b"
 ]
}


def load_project_reviews(path, existing):
    """Group reviewed product phrases by both taxonomy destinations.

    Each approval additionally pins an investor listing to the direct page.
    Neither the sector name nor a phrase alone authorizes a new subject.
    """
    titles, anchors = {}, {}
    for family in json.loads(path.read_bytes()):
        label, group, code = (family[k] for k in ('label', 'group', 'path'))
        if not label or not group or not re.fullmatch(r'[0-9]{2}\.[0-9]{2}', code):
            raise ValueError('Incomplete project family')
        for key, name, leaf, phrase, heading, anchor in family['approvals']:
            if (not re.fullmatch('[0-9a-f]{24}', key) or key in existing or key in titles
                    or not name or not leaf
                    or any(not re.fullmatch('[0-9a-f]{64}', x) for x in (phrase, heading, anchor))):
                raise ValueError('Invalid or duplicate project approval')
            titles[key] = [label, [name, group, leaf, code, phrase], heading]
            anchors[key] = anchor
    return titles, anchors


PROJECT_TITLES, PROJECT_ANCHORS = load_project_reviews(
    Path(__file__).with_name('directory-sector-reviews.json'), OWNER_TITLES)
OWNER_TITLES.update(PROJECT_TITLES)


def confirmed_project(key, name, legal, root, label, evidence):
    """Require matching investor and project captures, including the listing row."""
    if key not in PROJECT_TITLES or not LEGAL.fullmatch(legal or ''):
        return False
    expected, record, heading = PROJECT_TITLES[key]
    if (name, label) != (record[0], expected):
        return False
    for fact in evidence:
        url = fact.get('url', '')
        if (fact.get('provider') != 'direct' or url != fact.get('source') or not PE.fullmatch(url)
                or not re.fullmatch('[0-9a-f]{64}', fact.get('row', ''))):
            continue
        for other in evidence:
            if (other.get('provider') != 'pedaily' or other.get('url') != url
                    or not LISTING.fullmatch(other.get('source', ''))
                    or not re.fullmatch(r'\d+', other.get('row', ''))):
                continue
            fields = [key, name, legal, root, label, url, fact['row'], other['source'],
                      other['row'], record, heading]
            data = json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()
            if sha256(data).hexdigest() == PROJECT_ANCHORS[key]:
                return True
    return False


def header_label(key, name, legal, fact):
    if key not in OWNER_TITLES or not LEGAL.fullmatch(legal or ''):
        return
    label, record, expected = OWNER_TITLES[key]
    url = fact.get('url') or ''
    if (name != record[0] or name not in (legal, fact.get('brand'))
            or fact.get('provider') != 'direct' or fact.get('source') != url
            or not PE.fullmatch(url) or not re.fullmatch('[a-f0-9]{64}', fact.get('row') or '')):
        return
    fields = [key, name, legal, fact.get('brand'), fact.get('label'), fact.get('headline'),
              url, fact.get('row'), label, record]
    if sha256(json.dumps(fields, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest() == expected:
        return label
