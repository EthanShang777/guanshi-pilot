"""Additional first-party evidence. No company lists, reference hosts or executable assets."""
import re
from unicodedata import normalize
from urllib.parse import urlsplit


def markers(row,doc,proof,legal,name,full,cn):
    u=urlsplit(doc.get('finalUrl',''))
    host=(u.hostname or '').removeprefix('www.')
    text=normalize('NFKC',doc['text'])
    lead=text[:4800]
    page=text.strip().splitlines()[0][:140]
    route=u.path.lower().strip('/')
    context=route+' '+page.lower()
    about=bool(re.search(r'\babout|company.profile|who.we.are|公司简介|企业简介|关于我们|公司介绍|企业介绍',context))
    terms=bool(re.search(r'terms|conditions|用户协议|使用条款',context))
    privacy=bool(re.search(r'privacy|data.protection|隐私',context))
    contact=bool(re.search(r'contact|imprint|联系我们|联系方式',context))
    quote=normalize('NFKC',proof.get('ownerQuote','')).lower()
    legal_text=normalize('NFKC',row.get('registeredName') or row['name'])
    # Only consider literal legal names with bounded punctuation and word boundaries.
    pieces=re.findall('[a-z0-9]+|[一-龥]+',legal_text.lower())
    if not full or not pieces or len(legal)<6:return {}
    literal=r'[\s.,，()·\-]{0,6}'.join(map(re.escape,pieces))
    if not cn:literal=r'(?<![a-z0-9])'+literal+r'(?![a-z0-9])'
    rx=re.compile(literal,re.I)
    alias=own=reference=defined=firstperson=rights=False
    for i,m in enumerate(rx.finditer(text)):
        if i>=16:break
        left=text[max(0,m.start()-95):m.start()]
        right=text[m.end():m.end()+155]
        if re.search(r'(?:客户|合作伙伴|案例|customer|partner|client|subprocessor|vendor|supplier|processor)\s*[:：\-]?\s*$',left,re.I):
            continue
        if re.match(r'\s*(?:是(?:本公司|我们)的|is (?:our|a) (?:client|customer|partner|subprocessor|vendor)|为客户)',right,re.I):
            continue
        if cn:
            window=right.split('。')[0][:85]
            alias |= bool(len(name)>=3 and re.search('(?:以下简称|下称|简称)[：“”"「」 ]*'+re.escape(name),window))
            own |= bool(re.match(r'\s*(?:\([^)]{0,64}\))?\s*(?:是一家|专注于|成立于|创立于|致力于)',right))
            reference |= bool(host and host in window.lower() and re.search('简称|官网|网站',window))
            rights |= bool(re.match(r'\s*(?:[|·-]\s*)?(?:版权所有|©|copyright|地址[:：]|公司地址|联系电话|联系方式)',right,re.I))
        elif (terms or privacy) and m.start()<len(lead):
            # Legal terms often define an abbreviated trade name before "we".
            firstperson |= bool(re.match(r"""\s*[,;]?\s*(?:a [\w -]{1,50},?\s*)?\([^)]{0,85}["“”'](?:we|our|us|company)["“”']""",right,re.I))
            defined |= bool(re.search(r'(?:legal agreement between|agreement between you and|website (?:is )?(?:provided|operated) by|services (?:are )?provided by|your contract is with|data controller (?:is|:)|your information by|these terms (?:are|apply to) between you and)\s*$',left,re.I))
    return dict(isHome=route in ('','zh','en','cn','index.html','home','zh-cn'),aboutPage=about,
                privacyPage=privacy,termsPage=terms,contactPage=contact,
                issuerInTitle=bool(rx.search(page)),issuerInLead=bool(rx.search(lead)),
                publisherDefinition=firstperson or defined,
                aliasDefinition=alias,companyIntro=own,companyContact=rights,
                companyURL=reference,
                translatedCopyright=bool(re.search('[a-z]{3,}',quote) and
                    re.search(r'\bco\.?\s*,?\s*ltd\b|\blimited\b',quote) and
                    not re.search('有限公司|股份公司|有限责任公司',quote)))
