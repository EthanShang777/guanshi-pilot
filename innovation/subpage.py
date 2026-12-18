"""Build one self-contained subpage against an existing public snapshot."""
from pathlib import Path
import hashlib,json,re,sys
from publish import ROOT,link

FILE='innovation.html'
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
    for p in data['products']:
        if p['id'] in covers:p['cover']=covers[p['id']]
    js=(ROOT/'app.js').read_text()
    js=js[:js.index('  let data;')]+"""  let data=JSON.parse(document.querySelector('#snapshot').textContent);
"""+(ROOT/"live.js").read_text()+js[js.index('  const storage='):]
    js=js.replace("'公司与融资'","'公司与融资 · 档案匹配于 "+data["checked"]+"'")
    encoded=json.dumps(data,separators=(',',':'),ensure_ascii=False).replace('<',r'\u003c')
    html=(ROOT/'index.html').read_text().replace('<!--header-->',shell)
    html=html.replace('<link rel="stylesheet" href="innovation.css">','<style>'+(ROOT/'style.css').read_text()+'</style>')
    html=html.replace('<script defer src="innovation.js"></script>',MARK).replace(' data-url="innovation.json"','')
    html=html.replace('</body>',f'<script type="application/json" id="snapshot">{encoded}</script><script>{js}</script></body>')
    assert len(data['products'])>0 and 'Relay Q' in encoded and html.count('id="snapshot"')==1
    page=out/FILE
    if page.is_symlink() or page.exists() and MARK not in page.read_text():raise ValueError('Unrelated filename already in use')
    page.write_text(html)
    print(len(data['products']),'products,',sum('archive' in p for p in data['products']),'links',hashlib.sha256(page.read_bytes()).hexdigest())
if __name__=='__main__':build(Path(sys.argv[1]))
