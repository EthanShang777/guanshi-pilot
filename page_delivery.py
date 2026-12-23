"""Last-mile Pages assets. Read verified records only, undo before any snapshot refresh."""
from datetime import date, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import sys

PAGES = ('index', 'search', 'institutions', 'institution', 'company', 'deal', 'reports', 'sectors', 'innovation')
CSS = re.compile(r'<link rel="stylesheet" href="([\w.-]+\.css)(?:\?[^"]*)?"\s*/?>')
SCRIPT = re.compile(r'<script (defer )?src="([\w.-]+\.js)(?:\?[^"]*)?"></script>')
BLOCK = re.compile(r'<!--delivery:(.*?)-->.*?<!--/delivery-->', re.S)


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')


def digest(data):
    return sha256(data).hexdigest()[:12]


def read(root, name):
    return json.loads((root / (name + '.json')).read_bytes())


def write(root, name, data):
    body = compact(data).encode()
    (root / (name + '.json')).write_bytes(body)
    return digest(body)


def verify_asset_replay(accepted, records):
    def signatures(root):
        result = {}
        for page in root.glob('company-overview-??.json'):
            for key, row in json.loads(page.read_bytes()).items():
                result[key] = (row.get('intro'), row.get('brands'))
        return result
    before = signatures(accepted)
    if not before or before != signatures(records):
        raise ValueError('Asset refresh would change business introductions or institution brands')
    print('Verified identical introductions and brands for', len(before), 'companies')


def preview(records, out):
    meta = read(records, 'manifest')
    primary = read(records, 'answer-primary')
    rows = []
    for year in meta['years']:
        rows.extend(read(records, 'search-' + str(year))[:24-len(rows)])
        if len(rows) == 24:
            break
    if not rows or not all(row[11].split('?id=')[-1] in primary.get('preview', {}) for row in rows):
        return None
    through = read(records, 'today')['through']
    cutoff = (date.fromisoformat(through) - timedelta(days=29)).isoformat()
    latest = [r for year in meta['years'] if cutoff[:4] <= str(year) <= through[:4]
              for r in read(records, 'search-' + str(year))
              if re.fullmatch(r'\d{4}-\d{2}-\d{2}', r[3] or '') and cutoff <= r[3] <= through]
    index = read(records, 'primary-index')
    ids = {row[11].split('?id=')[-1] for row in latest}
    paths = {k: index['paths'][index['lookup'][k]] for k in ids if k in index['lookup']}
    recent = ''
    if len(paths) == len(ids):
        month = dict(through=through, rows=latest, paths=paths)
        recent = digest(compact(month).encode())
        write(out, 'month', dict(month, revision=recent))
    names = {n for row in rows + latest for n in row[7]}
    brands = [v for v in read(records, 'institution-brands').values() if v[0] in names]
    return dict(meta={k: meta[k] for k in ('events', 'years')}, primary=primary, rows=rows, brands=brands,
                through=through, recent=recent)


def portfolios(records, out):
    # Reuse the browser classifier, including historical paths and tags. No
    # company-level fallback rules are needed when every ID has a primary path.
    taxonomy = read(records, 'industry-taxonomy')
    if not taxonomy.get('primaryVersion'):
        return ''
    base = {k: taxonomy[k] for k in ('primaryVersion', 'roots', 'sourceRoots', 'rows', 'legacyGroups', 'eventDirections') if k in taxonomy}
    companies, primary = {}, {}
    fingerprint = sha256(compact(base).encode())
    for path in sorted(records.glob('industry-company-?.json')):
        companies.update(json.loads(path.read_bytes()))
        primary.update(read(records, 'primary-' + path.stem[-1]))
    for data in (companies, primary):
        fingerprint.update(compact(data).encode())
    shards = {}
    for path in sorted(records.glob('institution-??.json')):
        ids = sorted({e[7].split('?id=')[-1] for row in json.loads(path.read_bytes()).values()
                      for e in row.get('events', []) if len(e) > 7 and e[7] and e[7].startswith('company.html?id=')})
        shards[path.stem[-2:]] = ids
    fingerprint.update(compact(shards).encode())
    version = fingerprint.hexdigest()[:12]
    write(out, 'classification', dict(base, revision=version))
    for prefix, ids in shards.items():
        write(out, 'portfolio-' + prefix, dict(revision=version,
              companies={k: companies[k] for k in ids if k in companies},
              primary={k: primary[k] for k in ids if k in primary}))
    return version


def small_filter(root, out):
    # Keep the original full script available for all other pages.
    source = (root / 'sector-filter.js').read_text()
    taxonomy, _ = json.JSONDecoder().raw_decode(source.split('const taxonomy = ', 1)[1])
    version = write(out, 'directions', taxonomy.pop('directions'))
    taxonomy.update(directions={}, directionFile='delivery/directions.json?v=' + version)
    return Path(__file__).with_name('sector-filter.js').read_text().replace('/* TAXONOMY */ null', compact(taxonomy))


def wrap(original, replacement):
    if '--' in original:
        raise ValueError('Unsafe tag in delivery template')
    return '<!--delivery:' + original + '-->' + replacement + '<!--/delivery-->'


def restore(root):
    for name in PAGES:
        path = root / (name + '.html')
        if path.exists():
            source = path.read_text()
            if '<!--delivery:' in source:
                path.write_text(BLOCK.sub(lambda m: m[1], source))


def startup(name, html, root, out, revision):
    """Start only the resources that the selected route will consume."""
    if name == 'search':
        data = preview(root / 'records', out)
        return '<script>window.guanshiPreview=' + compact(data) + '</script>' if data else ''
    prefix = ''
    if name == 'sectors':
        meta = json.loads(re.search(r'<script type="application/json" id="sector-data">(.*?)</script>', html, re.S)[1])
        image = meta['plate']
        if digest((root / 'sector-exploded.png').read_bytes()) == '5783339e9d97':
            dest = out / 'plate.webp'
            shutil.copyfile(Path(__file__).with_name('sector-exploded.webp'), dest)
            image = 'delivery/plate.webp?v=' + digest(dest.read_bytes())
        data = next(row for row in meta['roots'] if row[0] == 'embodied')
        action = """
        if((q.get('sector')||'embodied')==='embodied'&&!['days','round','page'].some(k=>q.has(k))&&q.get('view')!=='list'){
          hint('preload',%s,'image');
          hint('modulepreload',%s,'script');
          record(%s);
        }""" % (compact(image), compact(meta['explorer']), compact('sector-view-embodied.json?v=' + data[3]))
    elif name == 'institutions':
        action = """if(![...q.keys()].some(k=>['basis','explicit','currency','sample','entity','industry','q','role','phase','sector','sub','letter','page','type'].includes(k)))record('investor-start.json');"""
    elif name == 'institution':
        if revision:
            prefix = '<meta name="portfolio-version" content="' + revision + '">'
        action = """if(valid&&q.get('detail')!=='archive')for(const key of ['institution-','institution-roles-','investor-facts-'])record(key+id.slice(0,2)+'.json');"""
    elif name in ('deal', 'company'):
        release = re.search(r'<meta name="guanshi-release" content="([\w.-]+)">', html)
        if not release:
            return ''
        keys = ("['deal-'+id.slice(0,2),'institution-brands']" if name == 'deal' else
                "['company-'+id.slice(0,2),'company-overview-'+id.slice(0,2),'primary-'+id[0],'answer-briefs']")
        action = "if(valid)for(const key of "+keys+")record(key+'.json?v="+release[1]+"');"
    else:
        return ''
    return prefix + """<script>(()=>{
      const q=new URLSearchParams(location.search),id=q.get('id'),valid=/^[a-f0-9]{24}$/.test(id||'');
      function hint(rel,href,as){
        const link=Object.assign(document.createElement('link'),{rel,href,as});
        if(as==='fetch')link.crossOrigin='anonymous';
        if(as==='image')link.id='sector-plate-preload';
        document.head.append(link);
      }
      const record=key=>hint('preload','records/'+key,'fetch');
      """ + action + """})();</script>"""


def publish_canvas(root):
    assets = Path(__file__).with_name('canvas') / 'assets'
    target = root / 'canvas'
    target.mkdir(exist_ok=True)
    for name in ('studio.js', 'studio.css', 'sql-wasm.wasm', 'studio.js.LEGAL.txt', 'LICENSE.txt'):
        shutil.copyfile(assets / name, target / name)
    from investor_publication import header
    version = root / 'records/answer-version.json'
    shell = header('canvas', digest(version.read_bytes()) if version.exists() else '')
    lookup = root / 'answer-work.js'
    if lookup.exists():
        shell += f'<script defer src="answer-work.js?v={digest(lookup.read_bytes())}"></script>'
    template = (assets / 'canvas.html').read_text()
    (root / 'canvas.html').write_text(template.replace('<!--guanshi-header-->', shell))


def remove_retired_views(root):
    # Older Pages artifacts also include the retired graph's static shards.
    for pattern in ('landscape.html', 'landscape-*.html', 'changes.html', 'records/shelf-changes.html', 'records/shelf-reports.html',
                    'atlas.js', 'atlas.css', 'atlas/graph-*.json*', 'atlas/directory.json', 'atlas/search.json'):
        for path in root.glob(pattern):
            path.unlink()


def build(root):
    restore(root)
    remove_retired_views(root)
    publish_canvas(root)
    out = root / 'delivery'
    out.mkdir(exist_ok=True)
    revision = portfolios(root / 'records', out)
    sector = small_filter(root, out)
    for name in PAGES:
        page = root / (name + '.html')
        if not page.exists():
            continue
        source = page.read_text()
        extra = startup(name, source, root, out, revision)
        scripts = SCRIPT.findall(source)
        for deferred, asset in scripts:
            if not deferred and asset not in {'fa-store.js','fa-navigation.js','sector-filter.js','shelf.js'}:
                raise ValueError('Check parser dependency: ' + asset)
        if scripts:
            # Classic scripts share global bindings. Preserve parser-before-defer
            # order and separate files explicitly, including trailing comments.
            files = sorted(scripts, key=lambda pair: bool(pair[0]))
            body = '\n;\n'.join(sector if f == 'sector-filter.js' else (root / f).read_text() for _, f in files)
            url = 'view-' + name + '.js'
            (root / url).write_text(body)
            extra = '<script defer src="' + url + '?v=' + digest(body.encode()) + '"></script>' + extra
        html = SCRIPT.sub(lambda m: wrap(m[0], ''), source)
        def inline(match):
            css = (root / match[1]).read_text()
            if '</style' in css.lower() or '@import' in css:
                raise ValueError('Unsafe inline CSS: ' + match[1])
            return wrap(match[0], '<style>' + css + '</style>')
        html = CSS.sub(inline, html)
        # Snapshots can predate the canvas. Restore must reproduce the original header.
        nav = re.search(r'<nav aria-label="工作导航">.*?</nav>', html, re.S)
        if nav:
            links = nav[0].replace('>研究周报</a>', '>周报</a>').replace(
                '<span>研究</span>画布', '画布').replace('研究画布', '画布')
            if 'href="canvas.html"' not in links:
                anchor = links.index('<a href="index.html#today-tracking"')
                links = links[:anchor] + '<a href="canvas.html" aria-label="画布">画布</a>' + links[anchor:]
            if links != nav[0]:
                html = html[:nav.start()] + wrap(nav[0], links) + html[nav.end():]
            extra += """<style>
            @media(max-width:760px){
              body .top[data-investor-shell] nav[aria-label="工作导航"]{display:flex;gap:4px;flex-wrap:nowrap;justify-content:space-between}
            }
            @media(max-width:365px){
              body .top[data-investor-shell] nav[aria-label="工作导航"]>a{font-size:12px;padding-inline:0}
            }</style>"""
        if name == 'search':
            setup, marker, _ = (root / 'master-search.js').read_text().partition('// End synchronous form setup')
            if marker and '</script' not in setup.lower():
                first = html.index('</form>', html.index('<form id="archive-form"')) + len('</form>')
                initialize = ('<script>(()=>{' + setup +
                              "if(!new URLSearchParams(location.search).has('project'))"
                              "setupArchiveForm(document.getElementById('archive-form'))})()</script>")
                html = html[:first] + wrap('', initialize) + html[first:]
            extra += '''<style>
              .flow-finance #match-count:empty{min-height:1lh}
              .flow-finance main:has(#matches:empty)>nav{display:none}
            </style>'''
        elif name == 'innovation':
            extra += '''<style>
              #main:has(>p[role=status]:only-child){min-height:100vh}
              @media(max-width:1060px){#tabs:empty{min-height:calc(1lh + 16px)}}
            </style>'''
        elif name == 'index':
            extra += '''<style>
              main>.hero:has(+ #investor-workbench):not(:has(.flow-shortcuts))::after{
                content:" ";font-size:14px;line-height:1.55;padding:9px 0}
              @media(max-width:760px){
                main>.hero:has(+ #investor-workbench):not(:has(.flow-shortcuts))::after{padding:6px 0}
              }
            </style>'''
        charset = re.search(r'<meta charset="utf-8"\s*/?>', html, re.I)
        if not charset:
            raise ValueError('Missing charset: ' + name)
        # Keep the page's referrer policy and viewport ahead of every new request.
        policy = re.search(r'<meta name="referrer"[^>]*>', html, re.I)
        viewport = re.search(r'<meta name="viewport"[^>]*>', html, re.I)
        pos = max(tag.end() for tag in (charset, policy, viewport) if tag)
        html = html[:pos] + wrap('', extra) + html[pos:]
        if BLOCK.sub(lambda m: m[1], html) != source:
            raise ValueError('Non-reversible page transformation: ' + name)
        page.write_text(html)


if __name__ == '__main__':
    {'build': build, 'restore': restore}[sys.argv[1]](Path(sys.argv[2] if len(sys.argv) > 2 else 'public'))
