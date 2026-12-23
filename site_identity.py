"""Evidence specific to public company homepages. Never execute a site's scripts."""
from html.parser import HTMLParser
from hashlib import sha256
from urllib.parse import urljoin, urlsplit
from unicodedata import normalize
import re,time
from classification_worker import FetchError
from website_index import host,owner,LEGAL

ICP=re.compile(r'ICP\s*备\s*\d{6,}',re.I)
CORP=re.compile(r'有限公司|有限责任公司|股份公司|株式会社|\b(?:Inc|LLC|Ltd|Corp|GmbH|Limited|Corporation)\b',re.I)
def clean(s):
    return re.sub(r'[^a-z0-9一-龥]','',normalize('NFKC',s).lower())

def evidence(row,doc,proof,full):
    a=owner(row)
    legal=clean(a)
    body=normalize('NFKC',doc['text'])
    url=doc.get('finalUrl') or ''
    quote=normalize('NFKC',proof.get('ownerQuote',''))
    lines=[line.strip() for line in body.splitlines() if line.strip()]
    title=lines[0][:150]
    # Registration numbers are not another company's name.
    only_number=bool(ICP.search(quote) and not CORP.search(quote) and not re.search(
        '[a-zA-Z一-龥]{3,}',re.sub(r'copyright|all rights reserved|版权所有|[一-龥]?ICP备|公网安备','',quote,flags=re.I)))
    # An English-language publisher can be the issuer's international name.
    # Keep the signal distinct; it never substitutes for a Chinese legal identity.
    latin=bool(re.search('[a-z]{3,}',quote,re.I) and not re.search(
        '[一-龥]{2,}',re.sub(r'版权所有|[一-龥]?ICP备|公网安备','',quote)))
    cn=bool(LEGAL.fullmatch(a))
    exact_title=full and clean(title).startswith(legal)
    declaration=False
    if full and len(legal)>=6:
        for line in lines:
            if len(line)>2500:continue
            s=clean(line)
            if legal not in s:continue
            if (s.startswith(legal) and re.search(
                r'^(?:成立于|是一家|创立于|以下简称|专注于|我们|weare|isacompany|anditsaffiliates|hereinafter)',s[len(legal):])
                or re.search(r'(?:enteredintobyandbetween|agreementbetweenyouand|providedby|operatedby|datacontrolleris|weare|ownedandoperatedby|termsbetweenyouand|运营者为|本网站由|本政策由)'+re.escape(legal),s)):
                declaration=True
                break
    policy=bool(re.search('privacy|terms|imprint|legal|policy|notice|conditions|隐私|协议',urlsplit(url).path+' '+title,re.I))
    controller=bool(policy and full and legal in clean(body[:2500]) and re.search(
        r'(?:'+re.escape(legal)+r'(?:we|our|us|company|hereinafter|thecompany|isresponsible|isthecontroller|thecontroller|dba|tradingas|以下简称)|(?:thisprivacypolicyof|thisprivacypolicyappliesto|betweenyouand|datacontroller|responsibleparty|websiteoperatedby|servicesprovidedby|隐私政策由)'+re.escape(legal)+')',clean(body[:2500])))
    # If only a distinctive brand was disclosed, hash the candidate publishing
    # entity for an exact join with independent third-party references.
    mark=clean(row['name'])
    claim=''
    if not full and re.fullmatch('[一-龥]{4,12}',mark):
        m=re.search(r'(?:copyright|©|版权所有)[\s©\d.:,-]{0,30}([一-龥()]{0,10}'+mark+r'[一-龥()]{0,15}(?:有限公司|股份公司|有限责任公司))',quote,re.I)
        if m:claim=sha256(clean(m[1]).encode()).hexdigest()
    from site_operator import markers
    extra=markers(row,doc,proof,legal,mark,full,cn)
    return dict(**extra,issuerClaim=claim,cn=cn,titleStarts=exact_title,registrationOnly=only_number,latinFooter=latin,
                selfIntro=declaration,policy=policy,operator=controller,
                cnConflict=bool(cn and re.search('有限公司|有限责任公司|股份公司',quote) and legal not in clean(quote)))

def more_links(page,origin,seen):
    result={}
    for a in page.get('links',[]):
        url=a['url'].split('#')[0]
        if (url in seen or url==page.get('finalUrl') or len(url)>320
                or host(url).removeprefix('www.')!=host(origin).removeprefix('www.')):continue
        text=a.get('text','').strip()[:65]
        path=urlsplit(url).path
        if re.search(r'/(?:blog|news|article|case|customers?|posts?|events?)/',path,re.I):continue
        for idx,pattern in enumerate((
            '隐私|隐私政策|privacy|imprint|legal.notice|法律声明|impressum',
            r'关于|公司简介|公司介绍|企业介绍|公司概况|公司信息|about|our.company|who.we.are|company.profile',
            '用户协议|服务协议|terms|conditions|^legal$|/legal/?$',
            '联系我们|contact|about.us|/company/?$')):
            if re.search(pattern,text,re.I) or re.search(pattern,path,re.I):
                result.setdefault(idx,url)
                break
    return list(dict.fromkeys(result[i] for i in sorted(result)))

class Head(HTMLParser):
    def __init__(self,base):
        super().__init__()
        self.base=base
        self.intitle=False
        self.title=''
        self.meta=[]
        self.scripts=[]
        self.canonical=''
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='title':self.intitle=True
        if tag=='meta' and (a.get('name') or a.get('property') or '').lower() in ('description','og:title','og:description','og:site_name'):
            self.meta.append((a.get('content') or '')[:600])
        if tag=='link' and 'canonical' in (a.get('rel') or '').lower().split() and a.get('href'):
            self.canonical=urljoin(self.base,a['href'])
        if tag=='script' and a.get('src'):
            u=urljoin(self.base,a['src'])
            if host(u)==host(self.base) and re.search(r'/(?:app|index|main|footer|common|layout)[\w.-]*\.js$',u,re.I):
                self.scripts.append(u)
    def handle_endtag(self,tag):
        if tag=='title':self.intitle=False
    def handle_data(self,data):
        if self.intitle:self.title+=data[:180]

def shell(row,origin,reader,until):
    """Retrieve metadata from a short public HTML document, never rely on branding alone."""
    if time.monotonic()>=until or not LEGAL.fullmatch(owner(row)):return
    final,headers,raw=reader.raw(origin,max_bytes=1200000,document=True)
    if (host(final).removeprefix('www.')!=host(origin).removeprefix('www.')
            or not headers.get('content-type','').startswith('text/html')):return
    s=raw.decode('utf-8','replace')
    if re.search('captcha|access denied|安全验证|验证您的身份|域名出售|网站已过期|domain for sale|just a moment',s[:3000],re.I):return
    head=Head(final)
    head.feed(s)
    a=owner(row)
    name=clean(row['name'])
    if len(name)<3 or (name not in clean(head.title) and clean(a) not in clean(head.title)):return
    clean_meta=clean(' '.join(head.meta))
    legal=clean(a)
    sig=dict(url=final,hash=sha256(raw).hexdigest(),full=True,brand=True,strict=False,
             legal=legal in clean_meta,owner='unresolved',title=legal in clean(head.title),about=False,
             tail=False,corporate=False,copyright=False,shell=True,assetOwner=False,
             canonicalHome=bool(host(head.canonical)==host(final) and urlsplit(head.canonical).path in ('','/')),
             metaIntro=any(clean(m).startswith(legal) for m in head.meta),
             metaSelf=any(re.match(re.escape(normalize('NFKC',a))+r'\s*(?:\([^)]{0,60}\))?\s*(?:是|致力于|专注于|成立于|创立于|主营)',normalize('NFKC',m).strip()) for m in head.meta),
             metaHome=any(host(final).removeprefix('www.') in m.lower() for m in head.meta),
             metaContact=bool(re.search('@'+re.escape(host(final).removeprefix('www.'))+r'(?![\w-]|\.[\w-])',' '.join(head.meta),re.I)))
    for link in list(dict.fromkeys(head.scripts))[:2]:
        if time.monotonic()>=until:break
        target,_,asset=reader.raw(link,max_bytes=2400000,document=True)
        if target!=link:continue
        js=normalize('NFKC',asset.decode('utf-8','replace'))
        js=re.sub(r'\\u([0-9a-fA-F]{4})',lambda m:chr(int(m[1],16)),js)
        registered=normalize('NFKC',a)
        # A full name in a customer array is not evidence. Require the exact
        # operator in a copyright literal as well as an ICP marker on the asset.
        exact=re.search(r'(?:©|版权所有|copyright)[\s©0-9.:,\-]{0,28}'+re.escape(registered)+r'(?![一-龥])|'+re.escape(registered)+r'\s*版权所有',js,re.I)
        # Some static bundles split the year and operator across text nodes.
        declared=registered in js and bool(re.search(
            r'(?:版权归属|网站运营主体|网站主办单位|版权所有)[\s:：]{0,8}'+re.escape(registered),js))
        contact=bool(re.search('@'+re.escape(host(final).removeprefix('www.'))+r'(?![\w-]|\.[\w-])',js,re.I))
        if ((exact or declared) and ICP.search(js) and (sig['title'] or sig['legal'])
                or sig['title'] and sig['metaIntro'] and registered in js and contact and ICP.search(js)):
            sig.update(assetOwner=True,legal=True,asset=link,assetHash=sha256(asset).hexdigest())
            break
    return sig
