"""Daily, private source index. Never import the inbox into the public build."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from html import unescape
from pathlib import Path
from urllib.parse import urlsplit, urljoin
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

SOURCES = {
    'Anthropic': 'https://www.anthropic.com/research',
    'OpenAI': 'https://openai.com/news/rss.xml',
    'DeepSeek': 'https://huggingface.co/api/models?author=deepseek-ai&limit=50&sort=lastModified&direction=-1',
    'Google DeepMind': 'https://deepmind.google/blog/rss.xml',
    'NVIDIA': 'https://research.nvidia.com/publications',
    'Figure': 'https://www.figure.ai/news',
    'DeepSeek GitHub': 'https://api.github.com/orgs/deepseek-ai/repos?per_page=60&sort=updated',
}
ROBOT = re.compile(r'robot|embodied|physical intelligence|humanoid|locomotion|manipulation|vision.language.action', re.I)
MONTH = re.compile(r'([A-Z][a-z]+ \d{1,2}, 20\d\d)')


def fetch(url):
    return subprocess.check_output(['curl', '--compressed', '-fsSL', '--proto', '=https', '--retry', '2',
        '--max-time', '25', '--max-filesize', '8000000', url]).decode()


def item(company, title, url, published=None, kind='research'):
    title = ' '.join(title.split())[:300]
    return dict(company=company, title=title, url=url.rstrip('/'), published=published, kind=kind,
                track='具身' if company == 'Figure' or ROBOT.search(title) else 'AI')


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.href, self.parts, self.links, self.when = '', [], [], None

    def handle_starttag(self, tag, attrs):
        if tag == 'article':
            self.when = None
        if tag == 'a':
            self.href, self.parts = dict(attrs).get('href', ''), []

    def handle_data(self, data):
        if self.href:
            self.parts.append(data)
        if MONTH.fullmatch(data.strip()):
            self.when = data.strip()

    def handle_endtag(self, tag):
        if tag == 'a' and self.href:
            self.links.append((self.href, ' '.join(self.parts).strip(), self.when))
            self.href = ''
        if tag == 'article':
            self.when = None


def parse(name, raw):
    url = SOURCES[name]
    if name in ('OpenAI', 'Google DeepMind'):
        for row in ET.fromstring(raw).findall('.//item')[:100]:
            link = row.findtext('link', '')
            if not link.startswith('https://' + urlsplit(url).netloc + '/'):
                continue
            if name == 'OpenAI' and not any(re.search('Research|Publication|Science|Alignment', c.text or '', re.I)
                                            for c in row.findall('category')):
                continue
            yield item(name, row.findtext('title'), link, parsedate_to_datetime(row.findtext('pubDate')).date().isoformat())
    elif name.startswith('DeepSeek'):
        # A model card may reference someone else's paper. Only a lead until verified.
        for row in json.loads(raw):
            slug = row.get('id') if name == 'DeepSeek' else row.get('full_name')
            if not isinstance(slug, str) or not re.fullmatch('deepseek-ai/[A-Za-z0-9_.-]+', slug):
                continue
            if name == 'DeepSeek':
                entry = item('DeepSeek', slug.split('/')[1], 'https://huggingface.co/' + slug, kind='model-card')
                entry['references'] = [t[6:] for t in row.get('tags', []) if re.fullmatch(r'arxiv:\d{4}\.\d{4,5}', t)]
                entry['updated'] = row.get('lastModified')
            elif not row['fork'] and not row['archived']:
                entry = item('DeepSeek', slug.split('/')[1] + ' ' + (row.get('description') or ''),
                             'https://github.com/' + slug, kind='repository')
                entry['updated'] = row.get('pushed_at')
            else:
                continue
            yield entry
    else:
        parser = Links()
        parser.feed(raw)
        if name == 'NVIDIA':
            roster = {}
            for record in raw.split('class="views-row"')[1:]:
                ref = re.search(r'href="(/publication/[^"]+)"', record)
                authors = re.search(r'views-field-field-authors.*?<span[^>]*>(.*?)</span>', record, re.S)
                if ref and authors:
                    names = unescape(re.sub('<[^>]*>', '', authors[1])).split(',')
                    roster[ref[1]] = [dict(position=i,name=a.strip()) for i,a in enumerate(names,1)
                                      if a.strip() and '@' not in a]
            for href, title, _ in parser.links:
                if re.fullmatch(r'/publication/20[0-9]{2}-[01][0-9]_[a-z0-9_-]+', href):
                    entry = item(name, title, urljoin(url, href))
                    if roster.get(href):
                        entry['byline'] = roster[href]
                    entry['month'] = href.split('/')[2][:7]
                    yield entry
            return
        prefix = '/news/' if name == 'Figure' else '/research/'
        for href, title, stamp in parser.links:
            if not re.fullmatch(prefix + r'[\w-]+/?', href) or len(title) < 8:
                continue
            if name == 'Figure' and not re.search('helix|learning|index|generalization|autonom|neural|training|dataset', title, re.I):
                continue
            if name == 'Figure':
                match = MONTH.search(title)
                stamp = match[1] if match else None
            published = None
            if stamp:
                published = datetime.strptime(stamp, '%b %d, %Y' if len(stamp.split()[0]) == 3 else '%B %d, %Y').date().isoformat()
            yield item(name, MONTH.sub('', title).strip(), urljoin(url, href), published)


def report_links(repo):
    slug = urlsplit(repo['url']).path
    try:
        raw = fetch('https://raw.githubusercontent.com' + slug + '/HEAD/README.md')
    except (OSError, subprocess.CalledProcessError):
        return []
    found = re.findall(r'https?://arxiv.org/(?:abs|pdf)/(\d{4}\.\d{4,5})', raw[:18000])
    links = ['https://arxiv.org/abs/' + code for code in found[:2]]
    links += re.findall(r'https://github.com/deepseek-ai/[a-zA-Z0-9_./-]+\.pdf', raw[:18000])[:2]
    return [dict(item('DeepSeek', repo['title'], link, kind='report-link'), via=repo['url'])
            for link in sorted(set(links))]


def scan(name):
    try:
        cache = Path(os.environ.get('DEEPSEEK_REPOS', ''))
        if name == 'DeepSeek GitHub' and cache.is_file():
            raw = cache.read_text()
        else:
            raw = fetch(SOURCES[name])
        rows = list(parse(name, raw))
        if name == 'DeepSeek GitHub':
            # Follow first-party README links only. A citation alone is not authorship.
            repos = sorted(rows, key=lambda r: r.get('updated') or '', reverse=True)
            recent = [r for r in repos if re.match(r'(DeepSeek-|Engram|Janus|FlashMLA)', r['title'], re.I)][:10]
            with ThreadPoolExecutor(4) as pool:
                for links in pool.map(report_links, recent):
                    rows.extend(links)
        if not rows:
            raise ValueError('empty feed')
        return rows, None
    except Exception as exc:
        return [], str(exc)[:250]


class Byline(HTMLParser):
    """Collect unmerged bylines only. A footnote or affiliation is not a role."""
    def __init__(self):
        super().__init__()
        self.authors, self.dates, self.title = [], [], ''

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        key = attr.get('name') or attr.get('property')
        value = ' '.join((attr.get('content') or '').split())
        if tag != 'meta' or not value:
            return
        if key in ('citation_author', 'article:author', 'author') and len(value) <= 100:
            if value not in self.authors and '@' not in value:
                self.authors.append(value)
        elif key in ('citation_date', 'citation_publication_date', 'article:published_time'):
            self.dates.append(value[:10].replace('/', '-'))
        elif key == 'citation_title':
            self.title = value[:300]


def enrich(row):
    try:
        page = Byline()
        raw = fetch(row['url'])
        page.feed(raw)
        for script in re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',raw,re.S):
            try:
                doc = json.loads(script)
            except ValueError:
                continue
            if not isinstance(doc,dict):
                continue
            authors = doc.get('author')
            names = [a.get('name') for a in (authors if isinstance(authors,list) else [authors])
                     if isinstance(a,dict) and a.get('@type') == 'Person' and a.get('name')]
            if names:
                page.authors = [n for n in names if len(n)<100 and '@' not in n]
                break
        if page.title:
            row['title'] = page.title
        if page.dates and not row['published'] and re.fullmatch('20[0-9]{2}-[01][0-9]-[0-3][0-9]', page.dates[0]):
            row['published'] = page.dates[0]
        names = [n for author in page.authors for n in re.split(' and ',author) if n.strip()]
        row['byline'] = [dict(position=i, name=name.strip()) for i, name in enumerate(names, 1)]
    except (ValueError, subprocess.CalledProcessError, OSError, TypeError):
        row['byline'] = None


def enrich_recent(data):
    # Keep requests bounded. Backfill one source page at a time per candidate.
    batch = []
    for company in {r['company'] for r in data['candidates']}:
        fresh = [r for r in data['candidates'] if r['company'] == company
                 and r['last_seen'] == data['day'] and r.get('byline') is None
                 and r['kind'] in ('research', 'report-link') and not r['url'].lower().endswith('.pdf')]
        batch.extend(fresh[:10 if company == 'Anthropic' else 5])
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(enrich, batch))
    print('Bylines collected:', sum(bool(r.get('byline')) for r in data['candidates']))


def merge(previous, results, today):
    cutoff = (date.fromisoformat(today) - timedelta(days=42)).isoformat()
    index = {p['url']: p for p in previous if p['last_seen'] >= cutoff}
    health = {}
    for name, (rows, error) in results.items():
        health[name] = dict(count=len(rows), error=error)
        for entry in rows:
            old = index.get(entry['url'], {})
            if 'byline' in old and not entry.get('byline'):
                entry['byline'] = old['byline']
                if entry['kind'] == 'report-link':
                    entry['title'] = old['title']
            if old.get('published') and not entry['published']:
                entry['published'] = old['published']
            index[entry['url']] = dict(entry, first_seen=old.get('first_seen', today), last_seen=today)
    return dict(day=today, sources=health, candidates=sorted(index.values(),
                key=lambda row: row.get('published') or row.get('updated') or row['first_seen'], reverse=True))


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    previous = json.loads(dest.read_text())['candidates'] if dest.is_file() else []
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    with ThreadPoolExecutor(6) as pool:
        data = merge(previous, dict(zip(SOURCES, pool.map(scan, SOURCES))), today)
    enrich_recent(data)
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n')
    for name, status in data['sources'].items():
        print(('::warning::' if status['error'] else '') + name, status['count'], status['error'] or '')
    print('Rolling candidates:', len(data['candidates']))
    if not any(s['count'] for s in data['sources'].values()):
        sys.exit('all sources unavailable')
