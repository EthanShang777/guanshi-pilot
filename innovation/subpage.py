"""Build a self-contained discovery page from the same verified Pages snapshot."""
import json,re,sys
from pathlib import Path
if __package__:
    from .publish import ROOT,link
else:
    from publish import ROOT,link

MARK='<!-- guanshi-innovation-v1 -->'

def build(out):
    home=(out/'index.html').read_text()
    shell=re.search(r'<header class="top" data-investor-shell="1".*?</header>',home,re.S)[0]
    shell=shell.replace(' aria-current="page"','')
    if 'href="innovation.html"' not in shell:
        shell=shell.replace('<a href="reports.html"', '<a href="innovation.html">发现</a><a href="reports.html"',1)
    shell=shell.replace('href="innovation.html"', 'href="innovation.html" aria-current="page"',1)
    if 'href="innovation.html"' not in shell:raise ValueError('Missing discovery tab')
    data=json.loads((ROOT/'catalog.json').read_bytes())
    link(data,out/'records')
    covers=json.loads((ROOT/'covers.json').read_bytes())
    for name in ('editorial','schedule'):
        data[name]=json.loads((ROOT/(name+'.json')).read_bytes())
    for p in data['products']:
        if p['id'] in covers:p['cover']=covers[p['id']]
    js=(ROOT/'live.js').read_text()+'\n'+(ROOT/'app.js').read_text()
    encoded=json.dumps(data,separators=(',',':'),ensure_ascii=False).replace('<',r'\u003c')
    html=(ROOT/'index.html').read_text().replace('<!--header-->',shell)
    html=html.replace('<link rel="stylesheet" href="innovation.css" />','<style>'+(ROOT/'style.css').read_text()+'</style>')
    html=html.replace('<script defer src="innovation.js"></script>',MARK)
    lookup=out/'answer-work.js'
    if lookup.exists():
        from hashlib import sha256
        rev=sha256(lookup.read_bytes()).hexdigest()[:12]
        html=html.replace('</head>',f'<script defer src="answer-work.js?v={rev}"></script></head>')
    html=html.replace('</body>',f'<script type="application/json" id="snapshot">{encoded}</script><script>{js}</script></body>')
    assert "<style>" in html and MARK in html and data["boards"]["gh"] and data['boards']['ph'] and html.count('id="snapshot"')==1
    page=out/'innovation.html'
    if page.is_symlink() or page.exists() and MARK not in page.read_text():raise ValueError('Unrelated filename already in use')
    page.write_text(html)
    print(len(data['products']),'products,',sum('archive' in p for p in data['products']),'links')

if __name__=='__main__':build(Path(sys.argv[1]))
