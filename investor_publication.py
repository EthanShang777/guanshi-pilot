"""Shared navigation and private workbench shells for the public Pages artifact."""
from hashlib import sha256
from html import escape
from pathlib import Path
import re
import json
import shutil


NAV = (
    ('index.html', '工作台', 'home'), ('discover.html', '发现与检索', 'discover'),
    ('companies.html', '公司', 'companies'), ('institutions.html', '机构与基金', 'institutions'),
    ('research.html', '研究', 'research'), ('projects.html', '我的项目', 'projects'),
)
THEME = '<link rel="stylesheet" href="investor-theme.css?v=1">'
HEADER = re.compile(r'<header class="top"[^>]*>.*?</header>', re.S)
WORKBENCH = '<section id="investor-workbench"'
WORKFLOW_ASSET = re.compile(
    r'\b(src|href)="(atlas\.(?:js|css)|company-browser\.js|company-research\.(?:js|css)|'
    r'fa-(?:match|projects)\.js|institution-views\.css|investor-(?:compare|evidence)\.css|'
    r'investor-actions\.js|report-reader\.css|workspace\.css)(?:\?[^"]*)?"'
)
ASSETS = ('investor-theme.css', 'investor-workbench.js', 'investor-lookup.js', 'investor-actions.js',
          'investor-compare.js', 'investor-compare.css', 'report-reader.css', 'investor-tasks.js')


def area_for(path):
    if path == 'sectors.html':
        return 'sectors'
    if path == 'index.html':
        return 'home'
    if path.startswith(('institutions', 'institution')):
        return 'institutions'
    if path in ('workspace.html', 'projects.html'):
        return 'projects'
    if path.startswith(('report', 'landscape', 'research', 'company-research')) or path in (
            'compare.html', 'judgments.html', 'changes.html'):
        return 'research'
    if path.startswith(('company', 'companies')):
        return 'companies'
    return 'discover'


def header(area, search_version=''):
    canvas = ' aria-current="page"' if area == 'canvas' else ''
    home = ' aria-current="page"' if area == 'home' else ''
    return ('<header class="top" data-investor-shell="1"><a class="brand" href="index.html" aria-label="观势今日"><span class="desk-mark" aria-hidden="true"></span>观势</a>'
            '<form class="site-lookup" action="answer-work.html" method="get" role="search">'
            '<label for="site-query" class="sr-only">搜索对象或问题</label>'
            f'<input id="site-query" name="q" type="search" data-index="{search_version}" placeholder="搜索公司、机构、赛道或研究问题" required maxlength="500">'
            '<button type="submit">搜索</button></form>'
            f'<nav aria-label="工作导航"><a href="index.html"{home}>今日</a><a href="search.html">融资</a>'
            '<a href="institutions.html">机构</a><a href="sectors.html">赛道</a><a href="innovation.html">发现</a><a href="reports.html">研究周报</a>'
            f'<a href="canvas.html" aria-label="研究画布"{canvas}><span>研究</span>画布</a><a href="index.html#today-tracking">我的关注</a></nav></header>')



def script(name):
    revision = {'investor-evidence.js':'workflow1', 'investor-judgments.js':'workflow1', 'investor-compare.js':'workflow1', 'investor-workbench.js':'workflow1'}.get(name,'1')
    return f'<script defer src="{name}?v={revision}"></script>'


def route_assets(path, html):
    interactive = {
        'index.html','lookup.html','compare.html','changes.html','judgments.html','companies.html','research.html',
        'company.html','institution.html','projects.html','search.html','workspace.html',
    }
    if path not in interactive:
        return ''
    assets = ''
    if path != 'changes.html' and 'src="fa-store.js' not in html:
        assets += '<script defer src="fa-store.js?v=workflow1"></script>'
    if path in ('companies.html','company.html','search.html','workspace.html','compare.html','lookup.html'):
        assets += '<link rel="stylesheet" href="investor-compare.css?v=1">' + script('investor-compare.js')
    if path in ('index.html','judgments.html','changes.html'):
        assets += '<link rel="stylesheet" href="investor-evidence.css?v=1">' + script('investor-evidence.js')
    if path in ('index.html','judgments.html','projects.html'):
        assets += script('investor-tasks.js')
    if path in ('index.html','company.html','institution.html','projects.html','research.html'):
        assets += script('investor-actions.js')
    leaf = {'index.html':'investor-workbench.js','lookup.html':'investor-lookup.js','judgments.html':'investor-judgments.js'}.get(path)
    return assets + (script(leaf) if leaf else '')


def restore_timeline(out):
    index = out / 'index.html'
    old = index.read_text()
    if WORKBENCH in old:
        timeline = (out / 'discover.html').read_text()
        index.write_text(timeline)


def publish_workspace(out, page):
    from company_classification import apply_to_records
    from capital_work import publish as publish_capital
    from answer_work import publish as publish_answers
    from investor_today import publish as publish_today
    from profile_projection import apply as apply_profiles
    apply_profiles(out / 'records')
    apply_to_records(out / 'records')
    from daily_profile import project as project_financing_profiles
    project_financing_profiles(out / 'records')
    from profile_subsectors import project
    project(out / 'records')
    publish_capital(out)
    publish_answers(out)
    publish_today(out)
    # Match the existing two-character company shards without shipping profile payloads.
    records = out / 'records'
    for profile in records.glob('company-??.json'):
        names = {key: row['name'] for key, row in json.loads(profile.read_bytes()).items()
                 if row.get('name') and not row.get('redirect')}
        (records / profile.name.replace('company-', 'display-names-')).write_text(
            json.dumps(names, ensure_ascii=False, separators=(',', ':')))
    publish_shell(out, page)
    from ledger_amounts import publish_amounts
    publish_amounts(out / "records")
    from investor_directory import publish as publish_directory
    publish_directory(out)
    publish_company_entry(out)


def publish_shell(out, page):
    from investor_brief import home
    from investor_scope import scope_script, search_slices
    for asset in (*ASSETS, 'investor-directory.js', 'investor-directory.css', 'watch-reader.js', 'watch-reader.css', 'desk-flow.css', 'investor-brief.js', 'investor-judgments.js', 'fa-store.js', 'fa-match.js', 'fa-projects.js', 'fa-navigation.js', 'investor-evidence.js', 'watch-work.js', 'investor-today.js', 'investor-switch.js', 'investor-today.css', 'investor-desk.css', 'industry-layout.js', 'industry-layout.css'):
        shutil.copyfile(asset,out / asset)
    detail_version = sha256((out / 'master-detail.js').read_bytes()).hexdigest()[:12]
    desk_revision = sha256(Path('investor-desk.css').read_bytes()).hexdigest()[:12]
    timeline = (out / 'index.html').read_text()
    if WORKBENCH not in timeline:
        (out / 'discover.html').write_text(timeline)
    (out / 'records' / 'investor-sectors.json').write_text(_sector_json())
    page('index.html','今日研判','工作台',home(out),with_find=False)
    from sector_atlas import publish as publish_sectors
    publish_sectors(out,page)
    page('institutions.html','投资机构','机构库',Path('investor-directory.html').read_text(),with_find=False)
    page('lookup.html','查找公司与机构','发现与检索','<section id="investor-lookup" aria-label="搜索结果"></section>',with_find=False)
    page('compare.html','公司比较','研究','<section id="investor-compare" aria-label="公司比较"></section>',with_find=False)
    page('judgments.html','研究判断','研究','<section id="investor-judgments" aria-label="我的研究判断"></section>',with_find=False)
    links = (
        ('company-research.html','公司研究台','打开公司已有研究、资料缺口和证据。'),
        ('compare.html','公司比较','选取多家公司，按统一字段比较和保存。'),
        ('reports.html','研究周报','查看历期判断、覆盖区间与来源。'),
        ('landscape.html','赛道画布','从关系图或列表定位公司、机构与融资依据。'),
        ('changes.html','变化追踪','回看公开证据变化和历期研究复核。'),
        ('judgments.html','我的研究判断','保存待核问题、原有判断与下一步。'),
    )
    page('research.html','研究','研究',
         '<nav class="task-links" aria-label="开始研究"><a class="task-button task-primary" href="company-research.html">查找公司研究</a>'
         '<a class="task-button" href="compare.html">开始比较</a><a class="task-button" href="judgments.html">记录研究判断</a></nav>'
         '<div id="recent-research" aria-live="polite"></div>'
         '<details class="research-directory"><summary>研究与证据目录</summary><ul>'+''.join(
             f'<li><a href="{path}">{escape(title)}</a></li>' for path,title,_ in links)+'</ul></details>',with_find=False)
    changes = out / 'changes.html'
    html = changes.read_text()
    if 'id="investor-evidence"' not in html:
        anchor = html.find('<div class="report-reader"')
        if anchor < 0:
            anchor = html.index('</main>')
        html = html[:anchor]+'<section id="investor-evidence" aria-label="公开证据变动"></section>'+html[anchor:]
        changes.write_text(html)
    # Immutable revisions prevent an old object renderer from running against new markup.
    revisioned = ('sector-filter.js','investor-directory.js','investor-directory.css','watch-reader.js','watch-reader.css','desk-flow.css','investor-lookup.js','master-search.js','fa-match.js','industry-layout.js','industry-layout.css','investor-compare.js','investor-compare.css','answer-work.js','answer-work.css','investor-workbench.js','investor-today.js',
                  'investor-switch.js','investor-brief.js','investor-judgments.js','watch-work.js','capital-work.js','capital-work.css',
                  'institution-portfolio.js','institution-views.js','institution-views.css','institution-work.js','capital-cash.js','fa-store.js')
    versions = {asset:sha256((out / asset).read_bytes()).hexdigest()[:12]
                for asset in revisioned if (out / asset).is_file()}
    search_version = sha256((out / 'records/answer-version.json').read_bytes()).hexdigest()[:12]
    revision_pattern = re.compile(r'(src|href)="('+'|'.join(map(re.escape,versions))+r')(?:\?[^"]*)?"')
    for path in out.glob('*.html'):
        html = path.read_text()
        if path.name == 'answer-work.html':
            html = re.sub(r'<nav class="aw-bar">.*?</nav>', '<header class="top"></header>', html, count=1, flags=re.S)
        if path.name=='deal.html':
            html = re.sub(r'<div id="local-find".*?</div>','',html,count=1,flags=re.S)
            html = html.replace('<script src="within-page.js"></script>','')
        if not HEADER.search(html):
            continue
        area = area_for(path.name)
        html = re.sub(r'<div data-investor-assets="1" hidden>.*?</div>', '', html, count=1, flags=re.S)
        html = html.replace(THEME,'')
        html = re.sub(r'fa-store\.js\?v=\w+', 'fa-store.js?v=workflow1', html)
        html = re.sub(r'src="(master-search|company-browser)\.js(?:\?v=[^"]+)?"',
                      r'src="\1.js?v=investor1"', html)
        html = re.sub(r'src="master-detail\.js(?:\?v=[^"]+)?"', f'src="master-detail.js?v={detail_version}"', html)
        html = re.sub(r'href="palette\.css(?:\?v=[^"]+)?"', 'href="palette.css?v=investor1"', html)
        shared = ''
        if path.name == 'sectors.html':
            shared += script('industry-layout.js')
        if path.name in {'institution.html','answer-work.html','index.html'} and 'src="industry-layout.js' not in html:
            shared += script('industry-layout.js') + '<link rel="stylesheet" href="industry-layout.css">'
        assets = shared + route_assets(path.name,html) + script('investor-switch.js') + '<link rel="stylesheet" href="investor-today.css?v=1">'
        if path.name == 'index.html':
            assets += script('watch-work.js')
        if path.name in ('search.html','workspace.html','answer-work.html','deal.html','institution.html','company.html','projects.html'):
            slices=search_slices(out/'records') if path.name=='search.html' else None
            assets=scope_script(slices)+assets
        if 'src="answer-work.js' not in html:
            assets += script('answer-work.js')
        if path.name == 'index.html':
            preload = '<link rel="preload" as="fetch" crossorigin href="records/today.json">'
            if preload not in html:
                html = html.replace('<title>', preload + '<title>', 1)
            # Start the public edition after its two dependencies, before secondary research tools.
            evidence = script('investor-evidence.js')
            assert evidence in assets
            assets = assets.replace(evidence, evidence + '<link rel="stylesheet" href="watch-reader.css">' + script('watch-reader.js') + script('investor-brief.js') + script('investor-today.js'), 1)
        rebuilt = THEME + ('<div data-investor-assets="1" hidden>'+assets+'</div>' if assets else '') + header(area, search_version)
        rebuilt = rebuilt.replace('<header class="top"', f'<link rel="stylesheet" href="investor-desk.css?v={desk_revision}"><header class="top"', 1)
        html = re.sub(r'<link rel="stylesheet" href="investor-desk.css[^"]*">', '', html)
        if 'name="referrer"' not in html:
            html = html.replace('<meta charset="utf-8">', '<meta charset="utf-8"><meta name="referrer" content="no-referrer">', 1)
        rebuilt=rebuilt.replace('<header class="top"', '<link rel="stylesheet" href="desk-flow.css"><header class="top"', 1)
        html=re.sub(r'<link rel="stylesheet" href="desk-flow.css[^"]*">','',html)
        if path.name in {'search.html','deal.html','discover.html'} or path.name.startswith('index-'):
            rebuilt=rebuilt.replace('href="search.html">融资','href="search.html" aria-current="page">融资')
        if area == 'sectors':
            rebuilt=rebuilt.replace('href="sectors.html">赛道','href="sectors.html" aria-current="page">赛道')
        if area == 'institutions':
            rebuilt=rebuilt.replace('href="institutions.html">机构','href="institutions.html" aria-current="page">机构')
        if 'data-weekly-reader' in html or path.name.startswith(('landscape','changes.','research.')):
            rebuilt = rebuilt.replace('href="reports.html">研究周报','href="reports.html" aria-current="page">研究周报')
        html = HEADER.sub(lambda _: rebuilt,html,count=1)
        if re.fullmatch(r'index-\d+\.html',path.name):
            html = html.replace('href="index.html">上一页','href="discover.html">上一页')
        if path.name == 'discover.html' and 'aria-label="发现工具"' not in html:
            html = html.replace('</h1>', '</h1><nav class="task-links" aria-label="发现工具"><a href="search.html">融资交叉检索</a><a href="lookup.html">查找公司和机构</a></nav>',1)
        html = WORKFLOW_ASSET.sub(r'\1="\2?v=workflow1"', html)
        html = revision_pattern.sub(lambda m:f'{m[1]}="{m[2]}?v={versions[m[2]]}"', html)
        path.write_text(html)


def publish_company_entry(out):
    from company_overview import publish as publish_overviews
    publish_overviews(out / "records")
    company = out / 'company.html'
    default = re.search(r'data-default="([^"]+)"', company.read_text())
    html = (out / 'answer-work.html').read_text().replace('搜索与研究 · 观势', '公司档案 · 观势')
    attrs = 'data-company-entry="1"' + (' data-default="' + default[1] + '"' if default else '')
    company.write_text(html.replace('id="aw-result"', 'id="aw-result" ' + attrs, 1))


def _sector_json():
    import json
    from industry_v2 import LABELS

    return json.dumps([{'id':'v2-'+key,'name':label} for key,label in LABELS.items() if key != 'unknown'],
                      ensure_ascii=False,separators=(',',':'))
