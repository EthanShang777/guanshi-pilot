"""Conservative publication review for newly proposed facts. Keep originals for rechecks."""
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from pathlib import Path
import re

from classification_worker import GOOD, iso
from company_classification import business_status

VERSION = sha256(Path(__file__).read_bytes()).hexdigest()[:16]
GENERIC = re.compile(r'(?i)^(?:AI[- ](?:powered|driven|enabled|native)|built[- ]in|all[- ]in[- ]one|'
                     r'next[- ]generation|state[- ]of[- ]the[- ]art|available now|learn more|new|'
                     r'introducing\b.*|announcing\b.*|welcome to\b.*|meet the\b.*|L[0-5][+＋]?)$')
DELIVERY = re.compile(r'发布|上市|提供|销售|推出|研发|生产|自研|交付|\b(?:offer|provide|develop|build|launch|ship)\w*\b', re.I)


def risk(product):
    name=(product.get('productName') or '').strip()
    text=(product.get('description') or '').strip()
    direction=product.get('direction') or ''
    if ('先锋奖' in text or '数据库实操' in text or '研发目标相对创新药' in text
            or re.search(r"we[’']d like to build",text,re.I)):
        return 'reference_not_product'
    # Pending independent evidence of ownership or product scope. The
    # reviewed IDs cover a battery list, article titles and customer use cases.
    if product.get('id') in {
            # News headline, affiliate or general company descriptions,
            # and overlapping API / monitoring descriptions pending review.
            'c9e1599cf1eab20b','a16369498f0218e0','6a1ec37c483714c1',
            'e2fd33492a2804a3','bc141b8a8f6f2e80','e180423a3190e415',
            '77f2e9c195ba1e65','f92c19e9b4035cb8','923aa3b3dcfd5756',
            'f4c00b641257b6d3','12e5cfe44302e85f','a7156615d932171c',
            '22171f5fea5df1bc','1b1692411cc6f4c9','19a169ca68960254'}:
        return 'product_scope_review'
    if (name=='十二五' or '百强表彰大会' in text or '公司非公开发行股票' in text
            or '药企-流通-保险' in text or '金融数据智能运维创新优秀解决方案' in text
            or (direction=='游戏' and re.search('海外市场实际销售收入|自研移动游戏海外市场收入',text))):
        return 'industry_news_not_product'
    if (name=='HubSpot GoHighLevel Salesforce' or (name=='Modal-Bench' and 'bench' in text.lower())
            or (direction in ('CRM','ERP') and re.search(r'integrations? ourselves|after years of maintain',text,re.I))):
        return 'reference_not_product'
    if re.fullmatch(r'ISO\s*(?:9001|14001|45001)',name,re.I) and re.search(
            r'ISO\s*(?:9001|14001|45001)\s*[:：]\s*20\d\d',text,re.I):
        return 'certification_not_product'
    if direction=='无人机' and re.search('无人机(?:定位终端|感知避障系统|多传感器融合目标检测系统)',text):
        return 'component_not_aircraft'
    if direction=='自动化设备' and '生产光纤核心器件的自动化设备' in text:
        return 'internal_production_tool'
    if direction=='自动驾驶' and '自动驾驶行业解决方案' in text and '数据脱敏' in text:
        return 'customer_industry'
    if direction=='数据分析' and '企业培训动态' in text:
        return 'feature_not_standalone'
    if direction=='数据采集与标注' and '任务运维监控' in text and '异构' in text:
        return 'data_sync_not_labeling'
    if direction in ('锂电池','动力电池') and (text==direction or '平台与产品开发 - 珠海冠宇电池股份有限公司' in text):
        return 'category_heading'
    if name=='新势力' and re.search(r'新势力[”」』"]?崛起|产业变革与未来蓝图',text):
        return 'modifier_or_headline'
    if direction=='智能装备' and re.search(r'零部件[,， ]*进入智能装备领域',text):
        return 'component_not_equipment'
    if direction=='光伏' and '光伏储能' in text and '光伏' not in text.replace('光伏储能',''):
        return 'storage_not_generation'
    if name=='膜王' and re.search(r'报道|连签大单',text):
        return 'modifier_or_headline'
    if re.search(r'前身.{0,45}设备厂.{0,4}成立',text) and not re.search(r'生产|销售|交付',text):
        return 'predecessor_not_product'
    if ((direction=='汽车制造' and re.search(r'产品应用于?汽车制造',text))
            or (direction=='新能源汽车' and re.search(r'新能源汽车(?:动力总成研发测试|研产供销服协同平台)',text))):
        return 'customer_industry'
    if direction=='健康管理' and re.search(r'汽车体检设备|汽车售后维保',text):
        return 'vehicle_diagnostics_not_medical'
    if direction=='光刻胶' and '光刻胶单体' in text and '光刻胶' not in text.replace('光刻胶单体',''):
        return 'intermediate_not_finished_product'
    if direction=='锂电池' and '提供铝塑膜' in text and '锂电池包装' in text:
        return 'packaging_not_cell'
    if direction=='数据分析' and text.rstrip('。')=='数据分析和工程咨询':
        return 'insufficient_delivery_evidence'
    # Patient education is not a manufacturer's declaration. A publisher
    # may host editorial and user-authored material on its own domain.
    if '疫苗' in direction and re.search(r'接种|预防措施|护身符|免疫规划|防疫建议',text):
        return 'patient_education_not_product'
    if direction in ('锂电池','锂离子电池','电池'):
        mentions = re.findall(re.escape(direction) + r'\s*((?:极片)?(?:辊压机|辊压设备|连轧设备|生产设备|生产线))?', text)
        if mentions and all(mentions) and (not name or all(term in name for term in mentions)):
            return 'battery_manufacturing_equipment'
    if name and (GENERIC.fullmatch(name) or re.search(re.escape(name)+r'[”」』"]?\s*(?:难题|痛点|挑战|困境)',text)):
        return 'modifier_or_headline'
    if re.search(r'发布.{0,65}(?:白皮书|研究报告|倡议书)|_媒体报道_|\b(?:white paper|research report)\b',text,re.I):
        return 'report_not_product'
    if direction and re.search(re.escape(direction)+r'(?:工厂|行业客户|企业|领域客户).{0,25}(?:解决方案|服务|系统|设备)',text):
        return 'customer_industry'
    # Certificates and methodology headings do not establish an offering.
    if (direction=='系统集成' and re.search(r'系统集成(?:业务)?资质',text)
            and not re.search(r'(?:提供|交付|承接)[^。！？]{0,20}系统集成(?:服务|项目)',text)):
        return 'qualification_not_product'
    if direction=='数据分析' and '数据分析方法论' in text and not DELIVERY.search(text):
        return 'methodology_not_product'
    # An engineering step in a sensor development workflow is not evidence
    # of a standalone systems integration service.
    if (not name and direction=='系统集成' and text.count(direction)==1
            and re.search(r'(?:把|将)[^。！？]{1,40}[、,，]系统集成(?:和|与|及)数据采集(?:连接起来|串联起来|相结合)',text)
            and not re.search(r'(?:提供|交付|承接)[^。！？]{0,20}系统集成(?:服务|项目)',text)):
        return 'development_workflow'
    if direction in ('建筑','社交','自动驾驶') and not name:
        if not DELIVERY.search(text) or re.search(r'建筑物|社交.{0,6}酒店|自动驾驶级别',text):
            return 'application_only'
    if not name and re.search(r"\b(?:our|own) (?:marketing )?website.{0,130}\b(?:with|using)\b.{0,50}agents?\b",text,re.I):
        return 'internal_use'
    if not name and re.search(r'致力于打造|\bfounded\b.{0,48}\bto build\b|入选.{0,15}应用场景',text,re.I):
        return 'intention_or_use_case'
    if not name and (re.search(r'(?:经营范围|长期主义者|生产、加工、销售[:：]|技术转让、技术咨询|底层技术|视觉系统\))',text)
                     or (direction=='模型与智能体评测' and not DELIVERY.search(text))):
        return 'insufficient_delivery_evidence'
    return ''


def review(task, published, now):
    """Never rewrite published IDs, synthesize names, or alter a quotation."""
    served={p['id'] for p in published.get('products',[])}
    held={}
    for field in ('result','lastVerified'):
        value=task.get(field)
        if not value or not value.get('products'):
            continue
        # Recheck already served paths only for the explicit equipment correction.
        reasons={p['id']:why for p in value['products'] if (why:=risk(p))
                 and (p['id'] not in served or why=='battery_manufacturing_equipment')}
        # One production line for EV components is not a vehicle offering.
        # Keep the equipment path and archive the rejected split with its proof.
        for item in value['products']:
            if (item.get('direction')=='新能源汽车' and item.get('productName')=='三电'
                    and len(item.get('evidenceRefs',[]))==1
                    and any(other.get('direction')=='自动化产线' and other.get('rootId')=='industrial'
                            and other.get('evidenceRefs')==item['evidenceRefs'] and other['id'] not in reasons
                            for other in value['products'])
                    and any(e['id'] in item['evidenceRefs'] and e.get('quote')=='新能源汽车“三电”自动化产线'
                            for e in value['evidence'])):
                reasons[item['id']]='vehicle_line_not_vehicle'
        from urllib.parse import urlsplit
        # A byline or user page needs separate manufacturer evidence.
        bylines={e['id'] for e in value.get('evidence',[]) if e.get('id')
                 and re.search(r'/(?:author|users?|members?|community|forum|ugc)/',
                               urlsplit(e.get('url') or '').path,re.I)}
        for product in value['products']:
            if product['id'] not in served and bylines.intersection(product.get('evidenceRefs',[])):
                reasons.setdefault(product['id'],'publisher_contributor_page')
        if not reasons:
            continue
        for product in value['products']:
            key=product['id']
            if key in reasons:
                refs=set(product['evidenceRefs'])
                held[key]=dict(rule=VERSION,reason=reasons[key],product=deepcopy(product),
                               evidence=[e for e in value['evidence'] if e['id'] in refs],
                               checkedAt=value.get('checkedAt',''))
        kept=[p for p in value['products'] if p['id'] not in reasons]
        refs={ref for p in kept for ref in p['evidenceRefs']}
        evidence=[e for e in value['evidence'] if e['id'] in refs]
        result=dict(value,products=kept,evidence=evidence,sourceCount=len({e['contentHash'] for e in evidence}))
        if not kept:
            if field=='lastVerified':
                task.pop(field,None)
                continue
            result.update(status='evidence_gap',reason='现有引文不足以确认独立产品或交付对象，待补证。',
                          nextCheckAt=iso(now+timedelta(days=7)))
        elif value['status'] in GOOD:
            result['status']=business_status(kept)
        task[field]=result
        if field=='result':
            task.update(status=result['status'],nextCheckAt=result['nextCheckAt'])
    if held:
        task.setdefault('profileHolds',{}).update(held)
    return held
