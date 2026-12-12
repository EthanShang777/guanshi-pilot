"""Check unseen registered names against historical and same-snapshot observations."""
import re,json
from pathlib import Path
from collections import defaultdict
from record_identity import normalized_name

def compact(name):
    return normalized_name(name).replace(' ','')

def stem(name):
    return re.sub(r'(?:股份)?有限(?:责任)?公司$','',compact(name))

class Registry:
    def __init__(self,h):
        self.known=defaultdict(set)
        self.names=defaultdict(set)
        self.links=defaultdict(set)
        self.events=defaultdict(set)
        self.by_key=defaultdict(set)
        for name,ids in h.names.items():
            self.known[stem(name)].update(ids)
        for x in h.rows.values():
            if x['company_name']:
                self.known[stem(x['company_name'])].add(x['company_id'] or '?')
        self.separate={}
        for rule in json.loads(Path(__file__).with_name('issuer_evidence.json').read_bytes()):
            if not rule.get('source'):continue
            name,url=rule['company'],rule['url']
            if 'existing' in rule:
                prior=h.rows.get(rule['anchor'])
                if prior and prior.get('company_name')==rule['existing'] and prior.get('company_id'):
                    h.names[normalized_name(name)].add(prior['company_id'])
                    h.links[url].add(prior['company_id'])
            else:
                self.separate[compact(name),url]=rule['distinctFrom']
        self.history=h

    def observe(self,company,url,day,stage,key=None):
        if not company or not url:return
        name=compact(company)
        self.names[name].add(url)
        self.links[url].add(name)
        if key:
            self.events[key].add((name,day,stage))
            self.by_key[name,day,stage].add(key)

    def check(self,row):
        from reuse import company_url
        name=compact(row['company'])
        url=company_url(row['companyLinks'][0]['url'])
        key=row.get('raw',{}).get('sourceRow')
        if not url or not self.names.get(name) or not self.links.get(url):
            return '未核对整表公司链接'
        if len(self.names[name])>1 or len(self.links[url])>1:
            return '批内同名异链或同链异名'
        if key and (len(self.events[key])>1 or len(self.by_key[name,row['date'],row['round']])>1):
            return '来源事件编号冲突'
        if self.history.names.get(normalized_name(row['company'])) or self.history.links.get(url):
            return ''
        if len(name)<7 or not re.fullmatch(r'.+有限(?:责任)?公司',name) or re.search('[…*?]|曾用名|原名',name):
            return '缺完整工商全称'
        if self.known.get(stem(name)):
            return '历史主体名称近似'
        brand=compact(row.get('sourceBrand') or '')
        if len(brand)>=3 and self.known.get(brand):
            separate=self.separate.get((name,url))
            if separate and self.known[brand] <= self.history.names.get(normalized_name(separate),set()):
                return ''
            return '历史品牌可能已建档'
        return ''
