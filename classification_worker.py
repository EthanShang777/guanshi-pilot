"""Incremental, evidence-backed company product classification.

This worker reads public company records and writes only its own checkpoint and
classification projection. It never imports the financing writer or queue.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import hashlib
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import time
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit, urlunsplit


UTC = timezone.utc
DEFAULT_BASE = 'https://ethanshang777.github.io/guanshi-pilot/'
ROOTS_DEFAULT = ('ai', 'robotics-automation')
GOOD = {'verified', 'multi_business'}


class InventoryError(RuntimeError):
    pass


class FetchError(RuntimeError):
    pass


class SourceNotFound(FetchError):
    pass


class CheckpointError(RuntimeError):
    pass


def iso(now):
    return now.astimezone(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z')


def date_value(value):
    if not value:
        return datetime(1970, 1, 1, tzinfo=UTC)
    return datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(UTC)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


def rule_version(catalog):
    directory = Path(__file__).resolve().parent
    implementation = {name: hashlib.sha256((directory / name).read_bytes()).hexdigest()
                      for name in ('classification_worker.py', 'classification_rules.py', 'company_classification.py')}
    return digest({'catalog': catalog, 'implementation': implementation})[:24]


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n'
    if path.exists() and path.read_text() == data:
        return
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(data)
    os.replace(temporary, path)


def safe_url(url):
    try:
        parts = urlsplit(str(url))
        if parts.scheme not in ('https', 'http') or not parts.hostname:
            raise ValueError('only public HTTP(S) sources are supported')
        if parts.username is not None or parts.password is not None:
            raise ValueError('source URL contains credentials')
        if parts.port not in (None, 80, 443):
            raise ValueError('nonstandard source port')
        host = parts.hostname.rstrip('.').lower()
        if host in {'localhost', 'metadata.google.internal'} or host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('source host is not public')
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError('source address is not public')
        return urlunsplit((parts.scheme, parts.netloc, parts.path or '/', parts.query, ''))
    except (TypeError, ValueError) as error:
        raise FetchError(str(error)) from None


def source_document(url):
    parts = urlsplit(safe_url(url))
    host = parts.hostname.lower().rstrip('.')
    path = unquote(unquote(parts.path)).lower()
    if (any(re.fullmatch(r'(?:api|apis|graphql|search)[0-9-]*', label) for label in host.split('.'))
            or re.search(r'/(?:api|apis|graphql|search|responses|completions|v[0-9]+)(?:[/.;]|$)', path)
            or path.endswith(('.json', '.xml'))
            or any(key.lower() in {'q', 'query', 'keyword', 'search', 'api_key', 'apikey', 'access_token'}
                   for key, _ in parse_qsl(parts.query))):
        raise FetchError('source must be a direct public document URL')
    return parts.geturl()


def public_addresses(host, port, resolver=socket.getaddrinfo):
    try:
        answers = resolver(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise FetchError('source DNS lookup failed') from None
    addresses = list(dict.fromkeys(answer[4][0] for answer in answers))
    if not addresses or any(not ipaddress.ip_address(value).is_global for value in addresses):
        raise FetchError('source DNS returned a non-public address')
    return addresses


class _PageParser(HTMLParser):
    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.parts, self.links = base, [], []
        self.skip = 0
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'noscript', 'svg'):
            self.skip += 1
        if self.skip:
            return
        if tag in ('p', 'div', 'section', 'article', 'li', 'h1', 'h2', 'h3', 'br', 'footer'):
            self.parts.append('\n')
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if href:
                self.anchor = (urljoin(self.base, href), len(self.parts))

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'noscript', 'svg') and self.skip:
            self.skip -= 1
            return
        if tag == 'a' and self.anchor:
            url, start = self.anchor
            try:
                url = safe_url(url)
                self.links.append({'url': url, 'text': ' '.join(self.parts[start:]).strip(), '_start': start})
            except FetchError:
                pass
            self.anchor = None
        if tag in ('p', 'div', 'li', 'section', 'article', 'footer') and not self.skip:
            self.parts.append('\n')

    def handle_data(self, value):
        if not self.skip and value.strip():
            self.parts.append(value.strip())

    def result(self):
        text = re.sub(r'[ \t]+', ' ', ' '.join(self.parts))
        text = re.sub(r' *\n *', '\n', text).strip()
        for link in self.links[:200]:
            start = link.pop('_start')
            link['context'] = ' '.join(self.parts[max(0, start - 8):start + 10])[:1000]
        return text, [{k: v for k, v in link.items() if not k.startswith('_')} for link in self.links[:200]]


class PublicFetcher:
    """Resolve and pin the public address on every hop, retaining TLS hostname checks."""
    def __init__(self, timeout=12, max_bytes=1_200_000, resolver=socket.getaddrinfo, transport=None,
                 json_max_bytes=24_000_000):
        self.timeout, self.max_bytes = timeout, max_bytes
        self.json_max_bytes = json_max_bytes
        self.resolver, self.transport = resolver, transport
        self.reads = {'staticJsonGets': 0, 'sourceDocumentGets': 0}

    def _request(self, url, addresses, max_bytes, deadline):
        if self.transport is not None:
            return self.transport(url, addresses, max(0.1, deadline - time.monotonic()), max_bytes)
        parts = urlsplit(url)
        port = parts.port or (443 if parts.scheme == 'https' else 80)
        failure = None
        for address in addresses[:4]:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FetchError('source time limit reached')
            connection = http.client.HTTPConnection(parts.hostname, port, timeout=remaining)
            try:
                sock = socket.create_connection((address, port), timeout=remaining)
                if parts.scheme == 'https':
                    sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parts.hostname)
                connection.sock = sock
                path = urlunsplit(('', '', parts.path or '/', parts.query, ''))
                connection.request('GET', path, headers={'Host': parts.netloc,
                    'User-Agent': 'Guanshi-ProductResearch/1.0', 'Accept': 'text/html,application/json,text/plain',
                    'Accept-Encoding': 'identity'})
                response = connection.getresponse()
                headers = {key.lower(): value for key, value in response.getheaders()}
                length = headers.get('content-length', '')
                if length.isdigit() and int(length) > max_bytes:
                    raise FetchError('source exceeds size limit')
                chunks, size = [], 0
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise FetchError('source time limit reached')
                    sock.settimeout(remaining)
                    chunk = response.read1(min(65536, max_bytes + 1 - size))
                    if not chunk:
                        break
                    chunks.append(chunk)
                    size += len(chunk)
                    if size > max_bytes:
                        raise FetchError('source exceeds size limit')
                body = b''.join(chunks)
                return response.status, headers, body
            except (OSError, http.client.HTTPException) as error:
                failure = type(error).__name__
            finally:
                connection.close()
        raise FetchError('source connection failed: ' + (failure or 'unknown'))

    def raw(self, url, max_bytes=None, document=False, static_json=False):
        current = safe_url(url)
        deadline = time.monotonic() + self.timeout
        max_bytes = self.max_bytes if max_bytes is None else max_bytes
        for _ in range(5):
            parts = urlsplit(current)
            if document:
                source_document(current)
            addresses = public_addresses(parts.hostname, parts.port or (443 if parts.scheme == 'https' else 80), self.resolver)
            self.reads['sourceDocumentGets' if document else 'staticJsonGets'] += 1
            status, headers, body = self._request(current, addresses, max_bytes, deadline)
            if len(body) > max_bytes:
                raise FetchError('source exceeds size limit')
            if status in (301, 302, 303, 307, 308):
                if not headers.get('location'):
                    raise FetchError('source redirect has no location')
                if static_json:
                    raise FetchError('static snapshot resource redirected')
                current = safe_url(urljoin(current, headers['location']))
                continue
            if status != 200:
                if status == 404:
                    raise SourceNotFound('source HTTP 404')
                raise FetchError('source HTTP ' + str(status))
            return current, headers, body
        raise FetchError('source redirect limit reached')

    def json(self, url):
        _, _, body = self.raw(url, self.json_max_bytes, static_json=True)
        try:
            return json.loads(body)
        except (ValueError, UnicodeError):
            raise FetchError('source returned invalid JSON') from None

    def page(self, url, now):
        final, headers, body = self.raw(url, document=True)
        kind = headers.get('content-type', '').split(';')[0].lower()
        if kind not in ('text/html', 'application/xhtml+xml', 'text/plain'):
            raise FetchError('source format is not supported: ' + kind)
        charset = re.search(r'charset\s*=\s*([\w-]+)', headers.get('content-type', ''), re.I)
        try:
            text = body.decode(charset[1] if charset else 'utf-8', errors='replace')
        except LookupError:
            text = body.decode('utf-8', errors='replace')
        if kind in ('text/html', 'application/xhtml+xml') or re.search(r'<(?:html|body|div|p)\b', text[:2000], re.I):
            parser = _PageParser(final)
            parser.feed(text)
            text, links = parser.result()
        else:
            links = []
        if len(text.strip()) < 30:
            raise FetchError('source body contains insufficient readable text')
        return {'text': text, 'contentHash': hashlib.sha256(text.encode()).hexdigest(),
                'finalUrl': final, 'retrievedAt': iso(now), 'links': links}


def load_inventory(fetch_json, public_base, roots=ROOTS_DEFAULT):
    base = safe_url(public_base).rstrip('/') + '/'
    try:
        identity = fetch_json(urljoin(base, 'records/identity.json'))
        redirects = identity.get('company', {})
        rows = {}
        for prefix in '0123456789abcdef':
            shard = fetch_json(urljoin(base, 'records/industry-company-' + prefix + '.json'))
            if not isinstance(shard, dict):
                raise ValueError('invalid inventory shard')
            rows.update(shard)
        concept = fetch_json(urljoin(base, 'records/answer-concept-embodied-intelligence.json'))
        topic_ids = {item[0] for item in concept['players']}
        try:
            source_inputs = fetch_json(urljoin(base, 'records/answer-classification-inputs.json'))
        except SourceNotFound:
            source_inputs = {}  # First release may still be reading the preceding site artifact.
        if not isinstance(source_inputs, dict) or any(not isinstance(value, str) for value in source_inputs.values()):
            raise ValueError('invalid classification source fingerprint index')
    except (FetchError, ValueError, KeyError, TypeError) as error:
        raise InventoryError('Public inventory is incomplete: ' + str(error)) from None

    def canonical(key):
        seen = set()
        while key in redirects:
            if key in seen:
                raise InventoryError('Public identity redirect cycle')
            seen.add(key)
            key = redirects[key]
        return key

    topic_ids = {canonical(key) for key in topic_ids}
    selected = set(roots)
    all_roots = 'all' in selected
    result = {}
    for key, row in rows.items():
        if not isinstance(row, list) or len(row) < 3 or not re.fullmatch(r'[a-f0-9]{24}', key):
            raise InventoryError('Invalid company inventory entry')
        key = canonical(key)
        root, raw, name = row[:3]
        if not all_roots and root not in selected and key not in topic_ids:
            continue
        item = {'companyId': key, 'id': key, 'name': name, 'rootId': root,
                'originalDirection': raw, 'registeredName': row[3] if len(row) > 3 else '',
                'location': row[4] if len(row) > 4 else '', 'aliases': [],
                'inEmbodiedTopic': key in topic_ids, 'inputSourceHash': source_inputs.get(key, '')}
        # Existing manually reviewed references are leads, never automatic proof.
        prior = concept.get('classifications', {}).get(key, {})
        references = prior.get('originalSources', prior.get('sources', []) if not prior.get('classificationStatus') else [])
        item['seedSourceUrls'] = sorted({url for url in references if isinstance(url, str) and url.startswith(('https://', 'http://'))})
        if key in result and (result[key]['name'], result[key]['rootId']) != (name, root):
            item = result[key]
            item.setdefault('identityCandidates', []).append({'name': name, 'rootId': root})
        else:
            result[key] = item
    if not result:
        raise InventoryError('Public inventory is unexpectedly empty')
    return result


def reconcile_inventory(state, inventory, version, now):
    state.setdefault('schemaVersion', 1)
    tasks = state.setdefault('companies', {})
    for key, company in sorted(inventory.items()):
        fingerprint = digest({'company': company, 'version': version})
        task = tasks.setdefault(key, {'status': 'queued', 'attempts': 0,
                                     'nextCheckAt': iso(now), 'result': {'companyId': key,
                                     'name': company['name'], 'rootId': company['rootId'],
                                     'status': 'queued', 'reason': '等待自动核查'}})
        changed = task.get('inputHash') != fingerprint
        task.update(company=company, active=True, inputHash=fingerprint, ruleVersion=version)
        if changed:
            task.update(status='queued', nextCheckAt=iso(now))
            task['result'] = {'companyId': key, 'name': company['name'], 'rootId': company['rootId'],
                              'status': 'queued', 'reason': '资料或分类规则更新，等待核查'}
    # An inventory is authoritative only after every shard and the identity index loaded.
    for key, task in tasks.items():
        if key not in inventory:
            task['active'] = False
    state['ruleVersion'] = version
    state['inventoryHash'] = digest(sorted((key, task['inputHash']) for key, task in tasks.items() if task.get('active')))


def choose_tasks(state, now, limit):
    due = sorted(key for key, item in state['companies'].items()
                 if item.get('active') and date_value(item.get('nextCheckAt')) <= now)
    cursor = state.get('cursor', '')
    due.sort(key=lambda key: (state['companies'][key]['status'] != 'queued', key <= cursor))
    return due[:limit]


def source_urls(profile):
    urls = []
    def visit(value):
        if isinstance(value, str):
            if value.startswith(('https://', 'http://')):
                try:
                    urls.append(source_document(value))
                except FetchError:
                    pass
        elif isinstance(value, list):
            for item in value:
                visit(item)
        elif isinstance(value, dict):
            if value.get('classificationProductId'):
                return  # Never make this worker's own published facts a new input.
            for key in ('url', 'href', 'source', 'sources', 'fields', 'documents', 'claims', 'research', 'business', 'technology', 'commercial', 'difference'):
                if key in value:
                    visit(value[key])
    visit(profile.get('nameSources', []))
    visit(profile.get('research', {}))
    for event in sorted(profile.get('events', []), key=lambda row: str(row[1] if len(row) > 1 else ''), reverse=True):
        if len(event) > 5:
            visit(event[5])
    return list(dict.fromkeys(urls))


def company_context(company, profile):
    value = dict(company)
    value['registeredName'] = profile.get('registeredName') or value.get('registeredName', '')
    value['aliases'] = list(dict.fromkeys([*company.get('aliases', []), *profile.get('aliases', []),
                                         *filter(None, [value['registeredName']])]))
    value['sourceUrls'] = list(dict.fromkeys([*source_urls({'nameSources': profile.get('nameSources', [])}),
                                             *company.get('seedSourceUrls', []), *source_urls(profile)]))
    value['officialDomains'] = []
    # Only explicit archived website fields constitute a prior official binding.
    for field in ('officialWebsite', 'website', 'websiteUrl'):
        url = profile.get(field)
        if isinstance(url, str) and url.startswith(('https://', 'http://')):
            try:
                url = source_document(url)
                value['officialDomains'].append(urlsplit(url).hostname)
                value['sourceUrls'].insert(0, url)
            except FetchError:
                pass
    value['sourceUrls'] = list(dict.fromkeys(value['sourceUrls']))
    if profile.get('namesakes') or company.get('identityCandidates'):
        value['namesakes'] = profile.get('namesakes', [])
        value['identityWarning'] = '存在同名档案，必须按法律主体和资料定位，不得合并。'
    return value


class Worker:
    def __init__(self, state, fetcher, checkpoint, public_base=DEFAULT_BASE, max_seconds=900,
                 now=lambda: datetime.now(UTC), monotonic=time.monotonic):
        self.state, self.fetcher, self.checkpoint = state, fetcher, checkpoint
        self.base = public_base.rstrip('/') + '/'
        self.now, self.monotonic = now, monotonic
        self.deadline = monotonic() + max_seconds
        self.shards, self.documents = {}, {}
        self.report = {'attempted': 0, 'verified': 0, 'awaitingEvidence': 0, 'fetchErrors': 0, 'cachedDocuments': 0}

    def pages(self, company, urls):
        pages, errors = {}, {}
        def read(url):
            url = source_document(url)
            if url in self.documents:
                self.report['cachedDocuments'] += 1
            else:
                self.documents[url] = self.fetcher.page(url, self.now())
            return dict(self.documents[url])

        for url in list(dict.fromkeys(urls))[:4]:
            if self.monotonic() > self.deadline - 20:
                errors[url] = 'run time budget reached'
                break
            try:
                pages[url] = read(url)
            except FetchError as error:
                errors[url] = str(error)
        # Follow only explicit official-site links in an already associated source.
        names = [company['name'], company.get('registeredName', ''), *company.get('aliases', [])]
        official_links = []
        for url, page in list(pages.items()):
            if url not in company.get('sourceUrls', []):
                continue
            for link in page.get('links', []):
                context = link.get('context', '')
                if re.search(r'官网|官方网站|official website|company website', context, re.I) and any(name and name in context for name in names):
                    official_links.append((url, link['url'], context))
        for origin, target, quote in official_links[:2]:
            if target in pages or self.monotonic() > self.deadline - 20:
                continue
            try:
                page = read(target)
                page['officialBinding'] = {'kind': 'linked_official_site', 'sourceUrl': origin,
                                           'quote': quote, 'targetUrl': target}
                pages[target] = page
            except FetchError as error:
                errors[target] = str(error)
        from company_classification import _host, _official_kind
        linked = []
        for url, page in list(pages.items()):
            if _official_kind(company, page, url, pages, '') != 'official_product':
                continue
            host = _host(page.get('finalUrl') or url)
            for link in page.get('links', []):
                target = link['url']
                if (_host(target) == host and target not in pages
                        and re.search(r'产品|解决方案|products?|solutions?|about', link.get('text', ''), re.I)):
                    linked.append(target)
        for target in list(dict.fromkeys(linked))[:2]:
            if self.monotonic() > self.deadline - 20:
                break
            try:
                pages[target] = read(target)
            except FetchError as error:
                errors[target] = str(error)
        return pages, errors

    def profile(self, task):
        key = task['company']['companyId']
        prefix = key[:2]
        if prefix not in self.shards:
            self.shards[prefix] = self.fetcher.json(urljoin(self.base, 'records/company-' + prefix + '.json'))
        profile = self.shards[prefix].get(key)
        if not isinstance(profile, dict) or profile.get('redirect'):
            raise FetchError('Canonical company profile is missing or redirected')
        return profile

    def process(self, key):
        from company_classification import validate_proposal
        from classification_rules import propose

        task = self.state['companies'][key]
        task['attempts'] += 1
        self.report['attempted'] += 1
        company = task['company']
        previous = task.get('lastVerified') or {}
        try:
            company = company_context(company, self.profile(task))
            prior_urls = [row['url'] for row in previous.get('evidence', [])
                          if row.get('url') and row.get('sourceKind') in {'official_product', 'regulatory_filing'}]
            pages, errors = self.pages(company, [*prior_urls[:2], *company['sourceUrls']])
            proposal = propose(company, pages)
            result = validate_proposal(company, proposal, pages, iso(self.now()))
            stages_by_path = {}
            for product in result['products']:
                path = product['group'], product['direction']
                stages_by_path.setdefault(path, set()).add(product['stage'])
            if any('停止服务' in stages and stages & {'已发布', '预订'} for stages in stages_by_path.values()):
                result.update(status='source_conflict', reason='同一产品方向的发布与停用原文有冲突，待核实。')
            if result['status'] == 'evidence_gap' and errors:
                result.update(status='fetch_error', reason='部分候选来源未能读取，产品证据待核。')
            if result['status'] == 'evidence_gap' and (company.get('namesakes') or company.get('identityCandidates')):
                result.update(status='identity_conflict', reason='证据不足以区分同名主体并核准产品。')
            if result['status'] in GOOD and previous.get('products'):
                paths = lambda entry: {(p.get('rootId'), p.get('group'), p.get('direction'),
                                        p.get('topicGroup'), p.get('topicDirection'))
                                       for p in entry['products'] if p.get('direction')}
                if not paths(previous) <= paths(result):
                    result.update(status='source_conflict', reason='本次证据未覆盖原已核分类，保留上次结果。')
            if result['status'] == 'fetch_error':
                result['fetchErrors'] = [{'url': url, 'reason': reason} for url, reason in errors.items()]
        except FetchError as error:
            result = {'status': 'fetch_error', 'reason': str(error)}
        now = self.now()
        success = result['status'] in GOOD
        self.report['verified' if success else 'fetchErrors' if result['status'] == 'fetch_error' else 'awaitingEvidence'] += 1
        delay = timedelta(days=30 if success else 90)
        if result['status'] == 'fetch_error':
            delay = timedelta(hours=min(168, 6 * 2 ** min(task['attempts'], 5)))
        next_check = iso(now + delay)
        result.update(companyId=key, name=company['name'], rootId=company['rootId'],
                      checkedAt=iso(now), nextCheckAt=next_check)
        task.update(result=result, status=result['status'], lastAttemptAt=iso(now), nextCheckAt=next_check)
        if success:
            task['lastVerified'] = prior_if_unchanged(previous, result)
        self.state['cursor'] = key

    def run(self, limit):
        batch = choose_tasks(self.state, self.now(), limit)
        for index, key in enumerate(batch, start=1):
            if self.monotonic() >= self.deadline - 30:
                break
            self.process(key)
            if index % 8 == 0:
                self.checkpoint(self.state)
        if not batch or self.report['attempted'] == 0 or self.report['attempted'] % 8:
            self.checkpoint(self.state)
        self.report['queued'] = sum(task['status'] == 'queued' for task in self.state['companies'].values()
                                    if task.get('active'))


def prior_if_unchanged(prior, result):
    def stable(entry):
        evidence = [{k: v for k, v in row.items() if k not in {'retrievedAt', 'contentHash'}} for row in entry.get('evidence', [])]
        return (entry.get('status'), entry.get('products'), evidence)
    return prior if stable(prior) == stable(result) else result


def restore_verified(state, prior):
    # The old remote queue is retained. Obsolete paid job metadata has no
    # effect on local retries, and already verified classifications survive.
    state.pop('service', None)
    state.pop('dailyUsage', None)
    for key, task in state['companies'].items():
        for field in ('pendingResponseId', 'cachedProposal', 'cachedInputHash', 'needsValidation', 'requestId'):
            task.pop(field, None)
        previous = prior.get(key) or {}
        if not task.get('lastVerified') and (previous.get('status') in GOOD or previous.get('usingLastVerified')):
            verified = dict(previous)
            verified.update(status='verified' if len(previous.get('products', [])) == 1 else 'multi_business',
                            checkedAt=previous.get('verifiedAt') or previous.get('checkedAt', ''))
            task['lastVerified'] = verified


def public_output(state, prior=None):
    from collections import Counter
    from company_classification import public_index

    entries = dict(prior or {})
    for key, task in state['companies'].items():
        if not task.get('active') or task['status'] == 'queued':
            continue
        result = task['result']
        verified = task.get('lastVerified')
        if result['status'] in GOOD:
            entries[key] = public_index({key: verified})[key]
        elif verified or key in entries:
            entry = dict(result, lastVerified=verified or {})
            new = public_index({key: entry})[key]
            existing = entries.get(key, {})
            if (new['status'], new['products'], new['reason']) != (
                    existing.get('status'), existing.get('products'), existing.get('reason')):
                entries[key] = new
    counts = Counter(result['status'] for result in entries.values())
    verified_count = sum(counts[status] for status in GOOD)
    return {'schemaVersion': 1, 'companies': entries,
            'coverage': {'total': len(entries), 'verified': verified_count,
                         'multiBusiness': counts['multi_business'],
                         'awaitingVerification': len(entries) - verified_count,
                         'statusCounts': dict(sorted(counts.items()))}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public-base', default=DEFAULT_BASE)
    parser.add_argument('--state', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--limit', type=int, default=8)
    parser.add_argument('--prior', type=Path, default=Path(__file__).with_name('company-classifications.json'))
    parser.add_argument('--roots', default=','.join(ROOTS_DEFAULT))
    parser.add_argument('--max-seconds', type=int, default=900)
    parser.add_argument('--checkpoint-command', default=os.getenv('CLASSIFICATION_CHECKPOINT_COMMAND', ''),
                        help='JSON argv array. Executed without a shell after each durable state write.')
    args = parser.parse_args(argv)
    if not (0 <= args.limit <= 100 and 60 <= args.max_seconds <= 3600):
        parser.error('Invalid batch or time limit')
    from company_classification import classification_catalog
    version = rule_version(classification_catalog())
    state = json.loads(args.state.read_text()) if args.state.exists() else {}
    hook = json.loads(args.checkpoint_command) if args.checkpoint_command else []
    if not isinstance(hook, list) or any(not isinstance(part, str) or not part for part in hook):
        parser.error('checkpoint command must be a JSON argv array of nonempty strings')
    fetcher = PublicFetcher()
    try:
        inventory = load_inventory(fetcher.json, args.public_base, tuple(filter(None, args.roots.split(','))))
    except InventoryError as error:
        atomic_json(args.report, {'status': 'inventory_error', 'reason': str(error)})
        print(json.dumps({'status': 'inventory_error', 'reason': str(error)}, ensure_ascii=False))
        return 3
    reconcile_inventory(state, inventory, version, datetime.now(UTC))

    prior = json.loads(args.prior.read_text())['companies'] if args.prior.is_file() else {}
    restore_verified(state, prior)

    def checkpoint(current):
        try:
            atomic_json(args.state, current)
            if hook:
                subprocess.run(hook, check=True, timeout=90, shell=False)
        except (OSError, subprocess.SubprocessError) as error:
            raise CheckpointError('Classification checkpoint failed: ' + type(error).__name__) from None

    worker = Worker(state, fetcher, checkpoint, public_base=args.public_base, max_seconds=args.max_seconds)
    try:
        worker.run(args.limit)
    except CheckpointError as error:
        atomic_json(args.report, {**worker.report, 'status': 'checkpoint_error', 'reason': str(error)})
        print(json.dumps({'status': 'checkpoint_error', 'reason': str(error)}, ensure_ascii=False))
        return 4
    atomic_json(args.output, public_output(state, prior))
    report = {**worker.report, **getattr(fetcher, 'reads', {}),
              'inventory': len(inventory), 'ruleVersion': version}
    atomic_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
