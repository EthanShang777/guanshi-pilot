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
    if not cn:literal=r'(?<![a-z0-9])'+literal+r'(?![a-z0-9])\.?'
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
    tail=text[-650:]
    company_lines=[s.strip() for s in tail.splitlines() if re.search('有限公司|有限责任公司|股份公司',s)]
    sole=bool(cn and company_lines and all(rx.match(s) and len(s)<130 and
        not re.search('合作伙伴|客户|供应商|投资者|关联公司|分公司|子公司',s) for s in company_lines))
    return dict(soleFooter=sole,isHome=route in ('','zh','en','cn','index.html','home','zh-cn'),aboutPage=about,
                privacyPage=privacy,termsPage=terms,contactPage=contact,
                issuerInTitle=bool(rx.search(page)),issuerInLead=bool(rx.search(lead)),
                publisherDefinition=firstperson or defined,
                aliasDefinition=alias,companyIntro=own,companyContact=rights,
                companyURL=reference,
                translatedCopyright=bool(re.search('[a-z]{3,}',quote) and
                    re.search(r'\bco\.?\s*,?\s*ltd\b|\blimited\b',quote) and
                    not re.search('有限公司|股份公司|有限责任公司',quote)))


def match_operator(pages):
    """Require a direct first-party declaration, or complementary site sections."""
    valid=[p for p in pages if p.get('legal') and not p.get('shell') and p.get('corporate')]
    if not valid or any(p.get('cnConflict') or p.get('owner')=='regulatory' for p in pages):
        return None,''
    # A foreign publisher can only support a Chinese name with a Chinese
    # registered-name heading or an explicit first-party alias, not by itself.
    foreign=any(p.get('different') for p in pages)
    # Domestic policies can identify an operator separately from the
    # product copyright holder. Require both legal documents plus a filed home.
    if any(p.get('cn') and p.get('isHome') and p.get('icp') and p.get('identityLine') for p in valid):
        for p in valid:
            if (p.get('termsPage') and p.get('legalRole') and p.get('issuerInLead')
                    and any(q.get('privacyPage') and q.get('companyURL') and q.get('issuerInLead')
                            and q['hash']!=p['hash'] and q['url']!=p['url'] for q in valid)):
                return p,'legal_sections'
    if foreign and not all(p.get('translatedCopyright') for p in pages if p.get('different')):
        return None,''
    brand=any(p.get('brand') and (p.get('isHome') or p.get('aboutPage')) for p in pages)
    for p in valid:
        if not p.get('cn'):
            if not foreign and p.get('publisherDefinition') and p.get('issuerInLead') and (
                    p.get('contact') or p.get('brandClaim') or p.get('domainName')):
                return p,'legal_definition'
            continue
        if p.get('icp') and p.get('brand') and p.get('companyURL') and p.get('contact'):
            return p,'legal_definition'
        if p.get('icp') and brand and p.get('issuerInTitle') and p.get('titleStarts') and p.get('identityLine'):
            # The exact registered name has to recur in a different first-party
            # section. A repeated URL or an identical response isn't a second page.
            if any(q['hash']!=p['hash'] and q['url']!=p['url'] and q.get('icp') and (
                    q.get('aboutPage') or q.get('contactPage')) for q in valid):
                return p,'legal_sections'
        if p.get('isHome') and p.get('brand') and p.get('contact') and p.get('icp') and p.get('translatedCopyright'):
            if any(q.get('contactPage') and q.get('brand') and q.get('contact') and q.get('icp')
                   and q.get('translatedCopyright') and q['hash']!=p['hash'] for q in valid):
                return p,'legal_sections'
        if foreign:continue
        if p.get('aliasDefinition') and (p.get('isHome') or p.get('aboutPage')) and (
                p.get('brand') or p.get('contact')) and (p.get('identityLine') or p.get('companyIntro')):
            return p,'legal_definition'
        if p.get('aboutPage') and p.get('identityLine') and p.get('companyIntro') and p.get('contact') and (
                brand or p.get('icp') or p.get('brandClaim') or
                (p.get('brandTail') and any(q.get('isHome') and q.get('contact') and q.get('brandTail')
                    and q['hash']!=p['hash'] for q in pages))):
            return p,'legal_intro'
        if (p.get('isHome') and p.get('brand') and p.get('identityLine') and p.get('tail')
                and p.get('issuerInLead') and p.get('contact') and p.get('latinFooter')
                and any(q.get('contactPage') and q.get('brand') and q.get('contact') and
                        q.get('brandTail') and q['hash']!=p['hash'] for q in pages)):
            return p,'legal_sections'
    # The brand and an otherwise unresolved domestic publisher can be
    # co-disclosed in the footer of both a home page and an about page.
    # A name found only in customer logos or the body is insufficient.
    if foreign:return None,''
    def domestic_footer(p):
        return (p.get('cn') and p.get('brand') and p.get('brandTail') and p.get('tail')
                and p.get('identityLine') and p['owner']=='unresolved' and p.get('soleFooter'))
    for p in valid:
        if p.get('isHome') and domestic_footer(p) and any(
                q.get('aboutPage') and domestic_footer(q) and q['url']!=p['url'] and q['hash']!=p['hash']
                for q in valid):
            return p,'legal_sections'
    for p in valid:
        if p.get('cn') or not p.get('termsPage') or not p.get('contact'):continue
        if any(q.get('privacyPage') and q.get('contact') and q['url']!=p['url'] and q['hash']!=p['hash']
               and q.get('issuerInLead') and (p.get('issuerInLead') or p.get('identityLine'))
               and (q.get('identityLine') or q.get('brandClaim') or p.get('brandClaim')
                    or (q.get('tail') and q.get('brandTail') and p.get('latinFooter') and q.get('latinFooter')))
               for q in valid):
            return p,'legal_sections'
    return None,''
