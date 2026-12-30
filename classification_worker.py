"""Incremental, evidence-backed company product classification.

This worker reads public company records and writes only its own checkpoint and
classification projection. It never imports the financing writer or queue.
"""
from __future__ import annotations

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
from io import BytesIO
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
from threading import BoundedSemaphore, Lock
import time
from urllib.parse import parse_qsl, quote, unquote, urljoin, urlsplit, urlunsplit
import xml.etree.ElementTree as ET
import zlib


UTC = timezone.utc
DEFAULT_BASE = 'https://ethanshang777.github.io/guanshi-pilot/'
ROOTS_DEFAULT = ('ai', 'robotics-automation')
GOOD = {'verified', 'multi_business'}
LOCAL_GAPS = {'rule_unmatched', 'taxonomy_ambiguous', 'identity_conflict', 'evidence_gap'}
MODEL_HOSTS = {'api.openai.com', 'api.anthropic.com', 'generativelanguage.googleapis.com',
               'api.deepseek.com', 'api.moonshot.cn', 'api.mistral.ai', 'api.x.ai'}
# Revoke a whole validator release, not individual company IDs. Retain its
# private checkpoint evidence for diagnosis, but never reuse it as verified.
REJECTED_RULE_VERSIONS = {
    'f8995885caf825de93410399': '该规则版本存在产品归属与交付角色误核，结果已隔离并等待重新核查。',
    '4432c3567cac5821c5a571a3': '该规则版本将内部使用的控制模型误核为独立交付，结果已隔离并等待重新核查。',
    '664939ffa77c746588f1919f': '该过渡版本沿用已撤回的交付判断规则，结果已隔离并等待重新核查。',
    'bdfbfe053b334942653ab833': '该规则版本将访谈中的前雇主经历误归现公司，结果已隔离并等待重新核查。',
    'dedab7d5a437f86c27510439': '该过渡版本仍将访谈中的前雇主经历误归现公司，结果已隔离并等待重新核查。',
}
LEGACY_PUBLISHED_VERSION = 'legacy-published'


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
        host = parts.hostname.encode('idna').decode('ascii').rstrip('.').lower()
        if host in {'localhost', 'metadata.google.internal'} or host.endswith(('.localhost', '.local', '.internal')):
            raise ValueError('source host is not public')
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address is not None and not address.is_global:
            raise ValueError('source address is not public')
        authority = '[' + host + ']' if ':' in host else host
        if parts.port is not None:
            authority += ':' + str(parts.port)
        # http.client requires an ASCII request target. Preserve existing
        # percent escapes and URI separators while encoding Unicode as UTF-8.
        path = quote(parts.path or '/', safe="/:@!$&'()*+,;=%", encoding='utf-8', errors='strict')
        query = quote(parts.query, safe="/?:@!$&'()*+,;=[]%", encoding='utf-8', errors='strict')
        return urlunsplit((parts.scheme, authority, path, query, ''))
    except UnicodeError:
        raise FetchError('source URL cannot be encoded') from None
    except (TypeError, ValueError) as error:
        raise FetchError(str(error)) from None


def diagnostic_url(url):
    """Diagnostics retain only the public location, never URL credentials."""
    try:
        parts = urlsplit(str(url))
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            return '[invalid source URL]'
        host = parts.hostname.encode('idna').decode('ascii')
        host = '[' + host + ']' if ':' in host else host
        if parts.port not in (None, 80, 443):
            host += ':' + str(parts.port)
        path = quote(parts.path or '/', safe="/:@!$&'()*+,;=%", encoding='utf-8', errors='replace')
        return urlunsplit((parts.scheme, host, path, '', ''))
    except (TypeError, ValueError):
        return '[invalid source URL]'


def diagnostic_reason(reason):
    return re.sub(r'https?://[^\s<>"\']+', lambda match: diagnostic_url(match.group()), str(reason), flags=re.I)


def diagnostic_rows(rows):
    return [{**row, 'url': diagnostic_url(row.get('url', '')),
             'reason': diagnostic_reason(row.get('reason', ''))}
            for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


def sanitize_company_sources(company):
    company = dict(company)
    excluded = diagnostic_rows(company.get('sourceExclusions', []))
    for field in ('seedSourceUrls', 'sourceUrls'):
        if field not in company:
            continue
        allowed = []
        for url in company[field] if isinstance(company[field], list) else []:
            try:
                allowed.append(source_document(url))
            except FetchError as error:
                excluded.append({'url': diagnostic_url(url), 'reason': diagnostic_reason(error)})
        company[field] = list(dict.fromkeys(allowed))
    if excluded:
        company['sourceExclusions'] = excluded
    return company


def sanitize_task_diagnostics(task):
    if isinstance(task.get('company'), dict):
        task['company'] = sanitize_company_sources(task['company'])
    for field in ('result', 'lastVerified'):
        entry = task.get(field)
        if not isinstance(entry, dict):
            continue
        for key in ('fetchErrors', 'sourceExclusions'):
            if key in entry:
                entry[key] = diagnostic_rows(entry[key])
        if 'reason' in entry:
            entry['reason'] = diagnostic_reason(entry['reason'])


def validation_version(entry, verified=False):
    if not isinstance(entry, dict):
        return ''
    return str((entry.get('verifiedRuleVersion') if verified else None)
               or entry.get('validatedRuleVersion') or entry.get('ruleVersion') or '')


def published_verified(entry):
    return (isinstance(entry, dict) and bool(entry.get('products'))
            and (entry.get('status') in GOOD or entry.get('usingLastVerified'))
            and validation_version(entry) not in REJECTED_RULE_VERSIONS
            and validation_version(entry, verified=True) not in REJECTED_RULE_VERSIONS)


def same_published_facts(entry, published):
    return (published_verified(published) and entry.get('products') == published.get('products')
            and entry.get('evidence', []) == published.get('evidence', []))


def quarantine_result(task, field, version, reason, now):
    entry = task.get(field)
    if not isinstance(entry, dict):
        return
    snapshot = deepcopy(entry)
    fingerprint = digest({'result': snapshot, 'inputHash': task.get('inputHash', '')})
    quarantined = task.setdefault('quarantinedClassifications', [])
    if not any(item.get('fingerprint') == fingerprint for item in quarantined):
        quarantined.append({'fingerprint': fingerprint, 'validatedRuleVersion': version,
                            'reason': reason, 'quarantinedAt': iso(now), 'sourceField': field,
                            'inputHash': task.get('inputHash', ''),
                            'input': deepcopy(task.get('company', {})), 'result': snapshot})
    task['requeueReason'] = reason
    task.pop(field, None)


def quarantine_rejected(task, now):
    """Capture legacy provenance before reconcile changes task.ruleVersion."""
    sanitize_task_diagnostics(task)
    old_version = str(task.get('ruleVersion') or '')
    result = task.get('result') or {}
    previous = task.get('lastVerified') or {}
    if result.get('status') not in (None, 'queued') and not validation_version(result):
        # A queued result was reset by reconcile and cannot identify the
        # version which produced an older lastVerified entry.
        if old_version:
            result['validatedRuleVersion'] = old_version
    if previous and not validation_version(previous, verified=True):
        matched_current = (result.get('status') in GOOD and previous.get('checkedAt')
                           and previous.get('checkedAt') == result.get('checkedAt'))
        if old_version in REJECTED_RULE_VERSIONS or matched_current:
            previous['validatedRuleVersion'] = old_version
    rejected_current = False
    for field in ('result', 'lastVerified'):
        entry = task.get(field) or {}
        version = next((candidate for candidate in (validation_version(entry), validation_version(entry, verified=True))
                        if candidate in REJECTED_RULE_VERSIONS), '')
        if version in REJECTED_RULE_VERSIONS:
            quarantine_result(task, field, version, REJECTED_RULE_VERSIONS[version], now)
            rejected_current = rejected_current or field == 'result'
    if rejected_current or (task.get('status') in GOOD and not task.get('result')):
        company = task.get('company') or {}
        task.update(status='queued', nextCheckAt=iso(now), result={
            'companyId': company.get('companyId', ''), 'name': company.get('name', ''),
            'rootId': company.get('rootId', ''), 'status': 'queued',
            'reason': task.get('requeueReason', '历史核准结果已隔离，等待重新核查。'),
            'attempts': task.get('attempts', 0)})


def source_document(url):
    parts = urlsplit(safe_url(url))
    host = parts.hostname.lower().rstrip('.')
    path = unquote(unquote(parts.path)).lower()
    documentation = (any(label in {'docs', 'documentation', 'developers'} for label in host.split('.'))
                     or bool(re.search(r'/(?:docs?|documentation|api-reference|reference)(?:/|$)', path)))
    # A public document may be XML/JSON, or explain an API under /docs/api/.
    # Those are ordinary GET evidence sources, not model inference requests.
    if (host in MODEL_HOSTS
            or (not documentation and
                (re.search(r'/(?:responses|completions|generatecontent|graphql)(?:[/.;]|$)', path)
                 or re.search(r'/(?:api|v[0-9]+)/(?:chat|generate|classify|inference|predict)(?:[/.;]|$)', path)))
            or any(key.lower() in {'q', 'query', 'keyword', 'search', 'api_key', 'apikey', 'access_token',
                                  'token', 'auth', 'authorization', 'password', 'secret', 'x-amz-credential', 'x-amz-security-token'}
                   for key, _ in parse_qsl(parts.query))):
        raise FetchError('source must be a direct public document URL')
    return parts.geturl()


def structured_document(text, kind):
    """Read bounded public structured documents without entity expansion."""
    if kind == 'json':
        try:
            value = json.loads(text)
        except (ValueError, RecursionError):
            raise FetchError('source returned invalid or excessively nested JSON') from None
        parts, pending, count = [], [(value, 0)], 0
        while pending:
            item, depth = pending.pop()
            count += 1
            if count > 30000 or depth > 30:
                raise FetchError('source structured document exceeds complexity limit')
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict):
                pending.extend((value, depth + 1) for key, value in reversed(list(item.items()))
                               if key.lower() not in {'password', 'secret', 'token', 'api_key', 'access_token'})
            elif isinstance(item, list):
                pending.extend((value, depth + 1) for value in reversed(item))
        return '\n'.join(parts), []
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', text, re.I):
        raise FetchError('source XML contains unsupported entity declarations')
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError):
        raise FetchError('source returned invalid XML') from None
    if sum(1 for _ in root.iter()) > 30000:
        raise FetchError('source structured document exceeds complexity limit')
    return '\n'.join(part.strip() for part in root.itertext() if part.strip()), []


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
        self.json_ld = None
        self.organizations = []
        self.subject_organizations = []
        self.navigation = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('nav', 'header'):
            self.navigation += 1
        if tag == 'script' and dict(attrs).get('type', '').lower() == 'application/ld+json':
            self.json_ld = []
        if tag in ('script', 'style', 'noscript', 'svg'):
            self.skip += 1
        if self.skip:
            return
        if tag in ('p', 'div', 'section', 'article', 'li', 'h1', 'h2', 'h3', 'br', 'footer'):
            self.parts.append('\n')
        if tag == 'a':
            href = dict(attrs).get('href', '')
            if href:
                self.anchor = (urljoin(self.base, href), len(self.parts), bool(self.navigation))

    def handle_endtag(self, tag):
        if tag in ('nav', 'header') and self.navigation:
            self.navigation -= 1
        if tag == 'script' and self.json_ld is not None:
            try:
                pending = [(json.loads(''.join(self.json_ld)), 0, 'root')]
                organization_nodes, publisher_ids = [], set()
                count = 0
                while pending and count < 2000:
                    value, depth, relation = pending.pop()
                    count += 1
                    if depth > 15:
                        continue
                    if isinstance(value, dict):
                        types = value.get('@type', [])
                        types = [types] if isinstance(types, str) else types
                        if isinstance(types, list) and set(types) & {'Organization', 'Corporation'}:
                            organization_nodes.append((value, relation))
                        if isinstance(types, list) and set(types) & {'WebSite', 'WebPage', 'Article', 'NewsArticle', 'Blog'}:
                            for key in ('publisher', 'copyrightHolder'):
                                publisher = value.get(key)
                                if isinstance(publisher, dict) and isinstance(publisher.get('@id'), str):
                                    publisher_ids.add(publisher['@id'])
                        for key, item in value.items():
                            if not isinstance(item, (list, dict)):
                                continue
                            child_relation = ('subject' if relation == 'subject' or key in
                                              {'mainEntity', 'about', 'mentions', 'author', 'itemListElement'} else
                                              key if key in {'publisher', 'copyrightHolder'} else relation)
                            pending.append((item, depth + 1, child_relation))
                    elif isinstance(value, list):
                        pending.extend((item, depth + 1, relation) for item in value if isinstance(item, (list, dict)))
                base = urlsplit(self.base)
                for value, relation in organization_nodes[:40]:
                    record = {key: value[key][:500] for key in ('name', 'legalName', 'url')
                              if isinstance(value.get(key), str)}
                    if not record.get('url') or not (record.get('name') or record.get('legalName')):
                        continue
                    declared = urlsplit(record['url'])
                    root_identity = (base.path.rstrip('/') in {'', '/en', '/cn', '/zh'}
                                     and declared.hostname == base.hostname
                                     and declared.path.rstrip('/') in {'', '/en', '/cn', '/zh'}
                                     and relation != 'subject')
                    role = ('publisher' if relation in {'publisher', 'copyrightHolder'} or value.get('@id') in publisher_ids
                            else 'site_owner' if root_identity else 'subject')
                    record['role'] = role
                    target = self.organizations if role != 'subject' else self.subject_organizations
                    if len(target) < 20:
                        target.append(record)
            except (ValueError, RecursionError, TypeError):
                pass
            self.json_ld = None
        if tag in ('script', 'style', 'noscript', 'svg') and self.skip:
            self.skip -= 1
            return
        if tag == 'a' and self.anchor:
            url, start, navigation = self.anchor
            try:
                url = safe_url(url)
                self.links.append({'url': url, 'text': ' '.join(self.parts[start:]).strip(),
                                   'navigation': navigation, '_start': start})
            except FetchError:
                pass
            self.anchor = None
        if tag in ('p', 'div', 'li', 'section', 'article', 'footer') and not self.skip:
            self.parts.append('\n')

    def handle_data(self, value):
        if self.json_ld is not None:
            self.json_ld.append(value)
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
        self.reads_lock = Lock()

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
                    'User-Agent': 'Guanshi-ProductResearch/1.0', 'Accept': 'text/html,application/json,application/xml,text/plain',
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
            with self.reads_lock:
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
        if headers.get('content-encoding', '').strip().lower() == 'gzip':
            try:
                with gzip.GzipFile(fileobj=BytesIO(body)) as source:
                    body = source.read(self.max_bytes + 1)
            except (OSError, EOFError, zlib.error):
                raise FetchError('source returned invalid gzip') from None
            if len(body) > self.max_bytes:
                raise FetchError('source exceeds decompressed size limit')
        kind = headers.get('content-type', '').split(';')[0].lower()
        if kind not in ('text/html', 'application/xhtml+xml', 'text/plain', 'application/json',
                        'application/ld+json', 'application/xml', 'text/xml'):
            raise FetchError('source format is not supported: ' + kind)
        charset = re.search(r'''charset\s*=\s*["']?([\w-]+)''', headers.get('content-type', ''), re.I)
        encoding = charset[1] if charset else ''
        if not encoding and kind in {'text/html', 'application/xhtml+xml'}:
            meta = re.search(rb'''<meta\b[^>]*?\bcharset\s*=\s*["']?([\w-]+)''', body[:2048], re.I)
            if meta:
                encoding = meta[1].decode('ascii')
        try:
            text = body.decode(encoding or 'utf-8', errors='replace')
        except LookupError:
            text = body.decode('utf-8', errors='replace')
        organizations, subject_organizations = [], []
        if kind in ('application/json', 'application/ld+json'):
            text, links = structured_document(text, 'json')
        elif kind in ('application/xml', 'text/xml'):
            text, links = structured_document(text, 'xml')
        elif kind in ('text/html', 'application/xhtml+xml') or re.search(r'<(?:html|body|div|p)\b', text[:2000], re.I):
            parser = _PageParser(final)
            parser.feed(text)
            text, links = parser.result()
            organizations = parser.organizations
            subject_organizations = parser.subject_organizations
        else:
            links = []
        if len(text.strip()) < 30:
            raise FetchError('source body contains insufficient readable text')
        return {'text': text, 'contentHash': hashlib.sha256(text.encode()).hexdigest(),
                'finalUrl': final, 'retrievedAt': iso(now), 'links': links,
                'organizations': organizations, 'subjectOrganizations': subject_organizations}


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
    from classification_compat import FIXED_REVIEW_TRANSITION
    previous = state.get('ruleVersion')
    fixed_review_only = (previous, version) == FIXED_REVIEW_TRANSITION
    if previous != version and not fixed_review_only:
        state['ruleCalibration'] = {'ruleVersion': version, 'status': 'pending', 'createdAt': iso(now)}
    tasks = state.setdefault('companies', {})
    for key, company in sorted(inventory.items()):
        company = sanitize_company_sources(company)
        fingerprint = digest({'company': company, 'version': version})
        task = tasks.setdefault(key, {'status': 'queued', 'attempts': 0,
                                     'nextCheckAt': iso(now), 'result': {'companyId': key,
                                     'name': company['name'], 'rootId': company['rootId'],
                                     'status': 'queued', 'reason': '等待自动核查'}})
        quarantine_rejected(task, now)
        changed = task.get('inputHash') != fingerprint
        # The explicitly audited update only adds opt-in fixed review evidence.
        # Recalculate both input hashes. A company edit or stale hash remains due.
        if (changed and fixed_review_only and task.get('active') is True
                and task.get('ruleVersion') == previous and task.get('company') == company
                and task.get('inputHash') == digest({'company': company, 'version': previous})):
            changed = False
        task.update(company=company, active=True, inputHash=fingerprint, ruleVersion=version)
        if changed:
            task.update(status='queued', nextCheckAt=iso(now))
            task['result'] = {'companyId': key, 'name': company['name'], 'rootId': company['rootId'],
                              'status': 'queued', 'reason': task.get('requeueReason') or '资料或分类规则更新，等待核查'}
    # An inventory is authoritative only after every shard and the identity index loaded.
    for key, task in tasks.items():
        quarantine_rejected(task, now)
        if key not in inventory:
            task['active'] = False
    state['ruleVersion'] = version
    state['inventoryHash'] = digest(sorted((key, task['inputHash']) for key, task in tasks.items() if task.get('active')))


def choose_tasks(state, now, limit):
    if limit <= 0:
        return []
    tasks = state['companies']
    due = [key for key, item in tasks.items()
           if item.get('active') and date_value(item.get('nextCheckAt')) <= now]
    cursor = state.get('cursor', '')
    recent=set(state.get('recentFinancing',[]))
    def prioritized(key):
        return key in recent or priority_company(tasks[key].get('company', {}))
    def order(key):
        task = tasks[key]
        has_fine = any(product.get('direction') and product.get('pathVerified', True)
                       for product in task.get('lastVerified', {}).get('products', []))
        has_lead = bool(task.get('company', {}).get('seedSourceUrls'))
        return (key not in recent, not prioritized(key), not bool(task.get('requeueReason')),
                has_fine, not has_lead, key <= cursor, key)
    # Interleave from the very first company: a time-limited batch must not
    # spend its whole budget on a contiguous reservation of background work.
    buckets = {
        'priority': deque(sorted((key for key in due if tasks[key]['status'] == 'queued'
                                  and prioritized(key)), key=order)),
        'recheck': deque(sorted((key for key in due if tasks[key]['status'] != 'queued'),
                               key=lambda key: (date_value(tasks[key].get('nextCheckAt')), order(key)))),
        'background': deque(sorted((key for key in due if tasks[key]['status'] == 'queued'
                                    and not prioritized(key)), key=order)),
    }
    # 13 priority / 5 overdue / 2 background per 20, with early representation
    # of each group and immediate borrowing whenever a bucket is empty.
    pattern = ('priority', 'recheck', 'priority', 'priority', 'priority', 'background',
               'priority', 'recheck', 'priority', 'priority', 'priority', 'recheck',
               'priority', 'priority', 'background', 'priority', 'recheck', 'priority',
               'priority', 'recheck')
    selected = []
    while len(selected) < limit:
        wanted = pattern[len(selected) % len(pattern)]
        bucket = next((name for name in (wanted, 'priority', 'recheck', 'background') if buckets[name]), None)
        if bucket is None:
            break
        selected.append(buckets[bucket].popleft())
    return selected


def priority_company(company):
    return company.get('rootId') in ROOTS_DEFAULT or bool(company.get('inEmbodiedTopic'))


def source_urls(profile, rejected=None):
    urls = []
    def visit(value):
        if isinstance(value, str):
            if value.startswith(('https://', 'http://')):
                try:
                    urls.append(source_document(value))
                except FetchError as error:
                    if rejected is not None:
                        rejected.append({'url': diagnostic_url(value), 'reason': diagnostic_reason(error)})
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


def evidence_url_leads(task):
    """Keep old source locations, never old text or ownership, for a fresh GET."""
    entries = [task.get('lastVerified') or {}]
    entries.extend(item.get('result') or {} for item in reversed(task.get('quarantinedClassifications', []))
                   if isinstance(item, dict))
    urls = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        for row in entry.get('evidence', []):
            if not isinstance(row, dict):
                continue
            try:
                urls.append(source_document(row.get('url')))
            except FetchError:
                continue
    return list(dict.fromkeys(urls))


def company_context(company, profile):
    value = dict(company)
    exclusions = diagnostic_rows(company.get('sourceExclusions', []))
    value['registeredName'] = profile.get('registeredName') or value.get('registeredName', '')
    value['aliases'] = list(dict.fromkeys([*company.get('aliases', []), *profile.get('aliases', []),
                                         *filter(None, [value['registeredName']])]))
    value['sourceUrls'] = list(dict.fromkeys([*source_urls({'nameSources': profile.get('nameSources', [])}, exclusions),
                                             *company.get('seedSourceUrls', []), *source_urls(profile, exclusions)]))
    value['officialDomains'] = []
    # Archived website fields are discovery leads. Ownership is verified from
    # the fetched page before any part of that host is trusted for products.
    for field in ('officialWebsite', 'website', 'websiteUrl'):
        url = profile.get(field)
        if isinstance(url, str) and url.startswith(('https://', 'http://')):
            try:
                url = source_document(url)
                value['sourceUrls'].insert(0, url)
            except FetchError as error:
                exclusions.append({'url': diagnostic_url(url), 'reason': diagnostic_reason(error)})
    value['sourceUrls'] = list(dict.fromkeys(value['sourceUrls']))
    value['sourceExclusions'] = list({(item['url'], item['reason']): item for item in exclusions}.values())
    if profile.get('namesakes') or company.get('identityCandidates'):
        value['namesakes'] = profile.get('namesakes', [])
        value['identityWarning'] = '存在同名档案，必须按法律主体和资料定位，不得合并。'
    return value


def source_ownership(company, page, url):
    """Distinguish the publisher/site owner from a company described on it."""
    from company_classification import (
        LEGAL_SUFFIX, REGULATORY_DOMAINS, _app_policy_operator, _bilingual_copyright,
        _bilingual_legal_footer, _declared_copyright_holder, _host, _key, _names,
    )
    final = page.get('finalUrl') or url
    host = _host(final)
    base = {'companyId': company['companyId'], 'sourceUrl': diagnostic_url(final)}
    if any(host == domain or host.endswith('.' + domain) for domain in REGULATORY_DOMAINS):
        return {**base, 'kind': 'regulatory', 'reason': '监管原文，需另行核对文件中的公司主体。'}
    policy_operator = _app_policy_operator(page, company)
    if policy_operator:
        return {**base, 'kind': 'official', 'method': 'app_policy_operator',
                'ownerQuote': policy_operator, 'reason': '应用协议明确列出该法律运营主体。'}
    legal_footer = _bilingual_legal_footer(page, company)
    if legal_footer:
        return {**base, 'kind': 'official', 'method': 'copyright', 'ownerQuote': legal_footer,
                'reason': '版权页脚紧邻的完整法律主体与公司一致。'}
    names = _names(company)
    names += [re.sub(r'(?:,\s*|\s+)(?:incorporated|inc\.?|limited|ltd\.?|llc|corporation)\s*$', '', name, flags=re.I)
              for name in names]
    if company.get('namesakes') or company.get('identityCandidates'):
        names = [name for name in names if LEGAL_SUFFIX.search(name)]
    names = [name for name in dict.fromkeys(names) if len(_key(name)) >= (3 if name.isascii() else 2)]
    tail = str(page.get('text', ''))[-6000:]
    markers = list(re.finditer(r'©|\bcopyright\b|版权所有|本网站由|网站运营主体|operated by|owned by', tail, re.I))
    owner_quote = ''
    if markers:
        marker = markers[-1]
        left = max(tail.rfind('\n', 0, marker.start()) + 1, marker.start() - 120)
        right = tail.find('\n', marker.end())
        owner_quote = tail[left:right if right >= 0 else marker.end() + 300].strip()[:420]
        if right >= 0 and _key(owner_quote).strip(' ©:：') in {'copyright', '版权所有'}:
            following = next((line.strip() for line in tail[right:].splitlines() if line.strip()), '')
            if following and len(following) <= 130:
                owner_quote += '\n' + following
        normalized = _key(owner_quote)
        if _declared_copyright_holder(owner_quote, company):
            return {**base, 'kind': 'official', 'method': 'copyright', 'ownerQuote': owner_quote,
                    'reason': '页脚的版权声明列明与档案完全匹配的法律主体。'}
        for name in names:
            term = re.escape(_key(name)) + (r'(?![a-z0-9])' if name[-1:].isascii() else '')
            if (re.search(r'(?:©|copyright|版权所有)[\s\d©,，.：:/\-–]*(?:all rights reserved to\s+)?' + term, normalized)
                    or re.search(term + r'\s*[,，:：]?\s*(?:版权所有|©|copyright)', normalized)
                    or re.search(r'(?:本网站由|网站运营主体[:：]?|operated by|owned by)\s*' + term, normalized)):
                return {**base, 'kind': 'official', 'method': 'copyright', 'ownerQuote': owner_quote,
                        'reason': '页面明确的版权或运营主体与公司一致。'}
        bilingual = _bilingual_copyright(page, company)
        if bilingual:
            return {**base, 'kind': 'official', 'method': 'bilingual_icp_copyright', 'ownerQuote': bilingual,
                    'reason': '中英文页脚备案编号相同，中文版权声明列明该法律主体。'}
        residual = re.sub(r'copyright|all (?:rights|copyrights) reserved|rights reserved|版权所有|'
                          r'privacy|terms|cookies?|policy|©|[\d\s\W_]+', '', normalized)
        if len(residual) >= 2:
            return {**base, 'kind': 'third_party', 'method': 'copyright', 'ownerQuote': owner_quote,
                    'reason': '页面版权或运营主体与公司不一致，不能作为该公司的官方产品资料。'}
    for organization in page.get('organizations', []) or []:
        if (not isinstance(organization, dict) or organization.get('role') not in {'publisher', 'copyrightHolder', 'site_owner'}
                or _host(organization.get('url')) != host):
            continue
        declared = [_key(organization.get(field, '')) for field in ('name', 'legalName')]
        if any(_key(name) in declared for name in names):
            return {**base, 'kind': 'official', 'method': 'publisher', 'ownerQuote': organization.get('name', ''),
                    'reason': '站点发布者的结构化身份与公司一致。'}
        if any(declared):
            return {**base, 'kind': 'third_party', 'method': 'publisher', 'ownerQuote': organization.get('name', ''),
                    'reason': '站点发布者与被介绍公司不同，保留为第三方来源。'}
    return {**base, 'kind': 'unresolved', 'reason': '尚无可核对的站点版权或发布者身份；来源链接本身不证明官网归属。'}


class Worker:
    def __init__(self, state, fetcher, checkpoint, public_base=DEFAULT_BASE, max_seconds=900,
                 now=lambda: datetime.now(UTC), monotonic=time.monotonic,
                 calibration_limit=32, calibration_seconds=180):
        self.state, self.fetcher, self.checkpoint = state, fetcher, checkpoint
        self.base = public_base.rstrip('/') + '/'
        self.now, self.monotonic = now, monotonic
        calibration = state.get('ruleCalibration') or {}
        self.calibrating = (calibration.get('ruleVersion') == state.get('ruleVersion')
                            and calibration.get('status') == 'pending')
        self.calibration_limit = calibration_limit
        if self.calibrating:
            max_seconds = min(max_seconds, calibration_seconds)
        self.deadline = monotonic() + max_seconds
        self.shards, self.documents = {}, {}
        self.document_errors = {}
        self.cache_lock = Lock()
        self.host_limits = {}
        self.report = {'attempted': 0, 'verified': 0, 'awaitingEvidence': 0, 'fetchErrors': 0,
                       'cachedDocuments': 0, 'cachedSourceErrors': 0, 'statusCounts': {},
                       'batchMode': 'rule_calibration' if self.calibrating else 'normal',
                       'timeBudgetSeconds': max_seconds}

    def pages(self, company, urls, offset=0, preferred_urls=()):
        pages, errors = {}, {}
        page_deadline = min(self.deadline - 15, self.monotonic() + 60)
        def read(url):
            url = source_document(url)
            with self.cache_lock:
                if url in self.documents:
                    self.report['cachedDocuments'] += 1
                    return dict(self.documents[url])
                if url in self.document_errors:
                    self.report['cachedSourceErrors'] += 1
                    raise FetchError(self.document_errors[url])
                gate = self.host_limits.setdefault(urlsplit(url).hostname, BoundedSemaphore(2))
            with gate:
                if self.monotonic() >= page_deadline:
                    raise FetchError('company source time budget reached')
                try:
                    page = self.fetcher.page(url, self.now())
                except FetchError as error:
                    with self.cache_lock:
                        self.document_errors[url] = str(error)
                    raise
                # Cached source content is reusable across companies; any
                # ownership claim is recomputed on each company's copy.
                page = {key: value for key, value in page.items() if key not in
                        {'sourceOwnership', 'officialBinding', 'boundOfficial', 'officialDomainVerified', 'companyId'}}
                with self.cache_lock:
                    self.documents[url] = page
                return dict(page)

        def read_many(targets):
            targets = [url for url in dict.fromkeys(targets) if url not in pages]
            if not targets:
                return
            # Only source GETs are concurrent. Queue mutation, validation and
            # checkpoints remain serial; each host has at most two requests.
            with ThreadPoolExecutor(max_workers=3) as executor:
                futures = {executor.submit(read, url): url for url in targets}
                results = {}
                for future in as_completed(futures):
                    url = futures[future]
                    try:
                        results[url] = future.result()
                    except FetchError as error:
                        errors[url] = str(error)
                # Deterministic document order must not depend on response speed.
                for url in targets:
                    if url in results:
                        pages[url] = results[url]
                        pages[url]['sourceOwnership'] = source_ownership(company, pages[url], url)

        preferred = list(dict.fromkeys(preferred_urls))[:2]
        urls = list(dict.fromkeys([*preferred_urls, *urls]))
        def rank(url):
            try:
                host = urlsplit(url).hostname or ''
            except ValueError:
                return (True, True)
            official = any(host == domain or host.endswith('.' + domain)
                           for domain in company.get('officialDomains', []))
            product = bool(re.search(r'products?|platform|models?|solutions?|/docs?(?:/|$)|/api/', url, re.I))
            return (not official, not product)
        urls.sort(key=rank)
        # A revoked result's source is still only a lead. Pin at most two
        # exact locations so rotation cannot lose a previously found original;
        # their current content and publisher go through the same checks.
        urls = [*preferred, *(url for url in urls if url not in preferred)]
        # Retain the best two known leads and rotate the rest, so a fifth or
        # later source is not permanently starved by an unchanged URL order.
        pinned, rotating = urls[:2], urls[2:]
        if rotating:
            start = offset % len(rotating)
            rotating = rotating[start:] + rotating[:start]
        read_many([*pinned, *rotating[:4]])
        # Follow only explicit official-site links in an already associated source.
        names = [company['name'], company.get('registeredName', ''), *company.get('aliases', [])]
        official_links = []
        for url, page in list(pages.items()):
            if url not in company.get('sourceUrls', []):
                continue
            for link in page.get('links', []):
                context = link.get('context', '')
                if (not link.get('navigation')
                        and re.search(r'官网|官方网站|official website|company website', link.get('text', ''), re.I)
                        and any(name and name in context for name in names)):
                    official_links.append((url, link['url'], context))
        for origin, target, quote in official_links[:2]:
            if target in pages or self.monotonic() >= page_deadline:
                continue
            try:
                page = read(target)
                page['sourceOwnership'] = source_ownership(company, page, target)
                page['officialBinding'] = {'kind': 'official_site_lead', 'sourceUrl': origin,
                                          'quote': quote, 'targetUrl': target}
                pages[target] = page
            except FetchError as error:
                errors[target] = str(error)
        from company_classification import _host, _official_kind
        for wave in range(2):
            targets = {}
            for url, page in list(pages.items()):
                if _official_kind(company, page, url, pages, '') != 'official_product':
                    continue
                host = _host(page.get('finalUrl') or url)
                occurrences = {}
                for link in page.get('links', []):
                    occurrences[link['url']] = occurrences.get(link['url'], 0) + 1
                for link in page.get('links', []):
                    target = link['url']
                    if _host(target) != host or target in pages or target in errors:
                        continue
                    path = urlsplit(target).path.rstrip('/')
                    title = link.get('text', '').strip()
                    label = title + ' ' + target
                    if re.search(r'careers?|jobs?|privacy|terms|contact|investors?|fundrais|series-[a-z]|accessibility|login|sign.?up|sign.?in', label, re.I):
                        continue
                    direct = bool(re.search(r'产品|解决方案|技术|文档|products?|solutions?|platform|models?|documentation|docs?', label, re.I))
                    home = path in {'', '/en', '/cn', '/zh'}
                    secondary = bool(re.search(r'关于|about|company|/blogs?/|/news/|introducing|launch', label, re.I))
                    # Product names such as a model family often have no
                    # "product" token. Real navigation structure (or repeated
                    # header/footer links) supplies a bounded discovery lead.
                    named_navigation = (2 <= len(title) <= 50 and path.count('/') <= 2
                                        and (link.get('navigation') or occurrences[target] > 1)
                                        and not re.fullmatch(r'news|blog|company|about|home|index|learn more|more|首页|新闻|公司|关于', title, re.I))
                    detail = bool(re.search(r'/(?:products?/details?|pipeline-details?)/[^/]+$', path, re.I))
                    pipeline = bool(re.search(r'/pipeline$', path, re.I) and '管线' in title)
                    if direct or home or secondary or named_navigation or detail or pipeline:
                        parent = page.get('officialBinding', {})
                        owner_url = parent.get('sourceUrl') if parent.get('kind') == 'same_host_owner' else url
                        priority = -1 if detail else 0 if direct or pipeline else 0.5 if named_navigation else 1 if home else 2
                        if target not in targets or priority < targets[target][1]:
                            targets[target] = (host, priority, owner_url)
            ranked = sorted(targets, key=lambda url: (targets[url][1], url))
            # Second hop opens product/model links discovered on an official
            # home/product page. Rotation also reaches name-only news links.
            if wave and ranked:
                # A newly discovered product detail gets one slot even when
                # the rotation would otherwise select two general pages.
                details = [url for url in ranked if targets[url][1] < 0]
                shift = offset % len(ranked)
                ranked = ranked[shift:] + ranked[:shift]
                if details and not any(url in details for url in ranked[:2]):
                    first = details[offset % len(details)]
                    ranked.remove(first)
                    ranked.insert(0, first)
            selected = ranked[:2]
            if not selected or self.monotonic() >= page_deadline:
                break
            read_many(selected)
            for target in selected:
                page = pages.get(target)
                if (page and page.get('sourceOwnership', {}).get('kind') != 'third_party'
                        and _host(page.get('finalUrl') or target) == targets[target][0]):
                    owner_url = targets[target][2]
                    owner = pages.get(owner_url, {})
                    ownership = owner.get('sourceOwnership', {})
                    page['officialBinding'] = {'kind': 'same_host_owner', 'sourceUrl': owner_url,
                                              'companyId': company['companyId'],
                                              'ownerQuote': ownership.get('ownerQuote', '') if ownership.get('method') == 'copyright' else '',
                                              'parentContentHash': hashlib.sha256(owner.get('text', '').encode()).hexdigest()}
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
            prior_urls = evidence_url_leads(task)
            company['sourceUrls'] = list(dict.fromkeys([*prior_urls, *company['sourceUrls']]))
            pages, errors = self.pages(company, company['sourceUrls'], task.get('sourceCursor', 0),
                                       preferred_urls=prior_urls)
            task['sourceCursor'] = task.get('sourceCursor', 0) + 4
            proposal = propose(company, pages)
            result = validate_proposal(company, proposal, pages, iso(self.now()))
            diagnostic = proposal.get('diagnostics') or {}
            if not result.get('products') and diagnostic.get('status') in LOCAL_GAPS:
                result.update(status=diagnostic['status'], reason=diagnostic.get('reason') or result['reason'])
            # Different products in one direction may legitimately have
            # different life cycles. Product-level conflicts are validated
            # by validate_proposal, never by a direction-level union here.
            if not result.get('products') and not pages and errors:
                result.update(status='fetch_error', reason='部分候选来源未能读取，产品证据待核。')
            if result['status'] == 'evidence_gap' and (company.get('namesakes') or company.get('identityCandidates')):
                result.update(status='identity_conflict', reason='证据不足以区分同名主体并核准产品。')
            if result['status'] in GOOD and previous.get('products'):
                paths = lambda entry: {(p.get('rootId'), p.get('group'), p.get('direction'),
                                        p.get('topicGroup'), p.get('topicDirection'))
                                       for p in entry['products'] if p.get('direction')}
                if not paths(previous) <= paths(result):
                    result.update(status='source_conflict', reason='本次证据未覆盖原已核分类，保留上次结果。')
            if errors:
                result['fetchErrors'] = [{'url': diagnostic_url(url), 'reason': diagnostic_reason(reason)}
                                         for url, reason in errors.items()]
            if company.get('sourceExclusions'):
                result['sourceExclusions'] = company['sourceExclusions']
            source_types = {}
            for page in pages.values():
                kind = page.get('sourceOwnership', {}).get('kind', 'unresolved')
                source_types[kind] = source_types.get(kind, 0) + 1
            if source_types:
                diagnostic['sourceTypes'] = source_types
            if not result.get('products') and source_types and set(source_types) == {'third_party'}:
                result.update(status='identity_conflict', reason='当前可读资料为第三方报道或资料目录，尚无该公司的官方产品归属依据。')
            if diagnostic:
                result['diagnostics'] = diagnostic
            result['sourceAssessments'] = [dict(page['sourceOwnership'], url=diagnostic_url(url))
                                           for url, page in pages.items() if page.get('sourceOwnership')]
        except FetchError as error:
            result = {'status': 'fetch_error', 'reason': diagnostic_reason(error)}
        now = self.now()
        success = result['status'] in GOOD
        self.report['verified' if success else 'fetchErrors' if result['status'] == 'fetch_error' else 'awaitingEvidence'] += 1
        self.report['statusCounts'][result['status']] = self.report['statusCounts'].get(result['status'], 0) + 1
        retry_days = {'rule_unmatched': 3, 'taxonomy_ambiguous': 7, 'identity_conflict': 7,
                      'evidence_gap': 7, 'taxonomy_gap': 7, 'source_conflict': 1}
        delay = timedelta(days=30 if success else retry_days.get(result['status'], 7))
        if result['status'] == 'fetch_error':
            delay = timedelta(hours=min(72, 6 * 2 ** min(task['attempts'], 5)))
        next_check = iso(now + delay)
        result.update(companyId=key, name=company['name'], rootId=company['rootId'],
                      checkedAt=iso(now), nextCheckAt=next_check, attempts=task['attempts'],
                      validatedRuleVersion=task.get('ruleVersion') or self.state.get('ruleVersion', ''))
        task.update(result=result, status=result['status'], lastAttemptAt=iso(now), nextCheckAt=next_check)
        if success:
            task['lastVerified'] = prior_if_unchanged(previous, result)
            task.pop('requeueReason', None)
        self.state['cursor'] = key

    def run(self, limit):
        if self.calibrating:
            limit = min(limit, self.calibration_limit)
        self.report['batchLimit'] = limit
        batch = choose_tasks(self.state, self.now(), limit)
        self.report['selected'] = len(batch)
        self.report['timeLimitReached'] = False
        for index, key in enumerate(batch, start=1):
            if self.monotonic() >= self.deadline - 30:
                self.report['timeLimitReached'] = True
                break
            self.process(key)
            if index % 8 == 0:
                self.checkpoint(self.state)
        completed_calibration = self.calibrating and (self.report['attempted'] > 0 or (not batch and limit > 0))
        if completed_calibration:
            # Intermediate checkpoints retain pending. A crashed first batch
            # resumes with the small budget; only its completed checkpoint
            # enables normal automatic throughput for this same rule version.
            self.state['ruleCalibration'].update(status='completed', completedAt=iso(self.now()),
                                                  selected=self.report['selected'], attempted=self.report['attempted'],
                                                  timeLimitReached=self.report['timeLimitReached'])
        if completed_calibration or not batch or self.report['attempted'] == 0 or self.report['attempted'] % 8:
            self.checkpoint(self.state)
        self.report['queued'] = sum(task['status'] == 'queued' for task in self.state['companies'].values()
                                    if task.get('active'))


def prior_if_unchanged(prior, result):
    # Unchanged product facts still have a new successful source check.
    # Returning the old entry discarded retrievedAt/contentHash and made the
    # public nextCheckAt stale even after the queue had successfully advanced.
    return result


def _compatible_fixed_fact(task, fact, state_version):
    # Do not re-label evidence. Preserve only the exact active result of an
    # unchanged automatic task across this one opt-in review-only upgrade.
    from classification_compat import FIXED_REVIEW_TRANSITION
    company = task.get('company') or {}
    version = validation_version(fact, verified=True)
    return ((version, state_version) == FIXED_REVIEW_TRANSITION
            and task.get('active') is True and task.get('ruleVersion') == state_version
            and task.get('status') in GOOD and fact == task.get('lastVerified')
            and fact == task.get('result') and fact.get('status') == task.get('status')
            and fact.get('companyId') == company.get('id') == company.get('companyId')
            and fact.get('name') == company.get('name')
            and version not in REJECTED_RULE_VERSIONS
            and task.get('inputHash') == digest({'company': company, 'version': state_version}))


def restore_verified(state, prior):
    from company_classification import business_status
    # The old remote queue is retained. Obsolete paid job metadata has no
    # effect on local retries, and already verified classifications survive.
    state.pop('service', None)
    state.pop('dailyUsage', None)
    for key, task in state['companies'].items():
        now = datetime.now(UTC)
        quarantine_rejected(task, now)
        for field in ('pendingResponseId', 'cachedProposal', 'cachedInputHash', 'needsValidation', 'requestId'):
            task.pop(field, None)
        if task.get('status') in {'service_blocked', 'unknown_outcome', 'in_progress'}:
            task.update(status='queued', nextCheckAt=iso(datetime.now(UTC)))
            company = task.get('company', {})
            task['result'] = {'companyId': key, 'name': company.get('name', ''),
                              'rootId': company.get('rootId', ''), 'status': 'queued',
                              'reason': '已切换为本地规则，等待重新核查。', 'attempts': task.get('attempts', 0)}
        previous = prior.get(key) or {}
        last = task.get('lastVerified') or {}
        fact_version = validation_version(last, verified=True)
        if (last and fact_version != state.get('ruleVersion')
                and not _compatible_fixed_fact(task, last, state.get('ruleVersion'))):
            if same_published_facts(last, previous):
                if not fact_version:
                    last['validatedRuleVersion'] = validation_version(previous, verified=True) or LEGACY_PUBLISHED_VERSION
            else:
                reason = ('历史核准结果来自旧规则且未对应已发布资料，已隔离并等待重新核查。' if fact_version else
                          '历史核准结果缺少规则版本且未对应已发布资料，已隔离并等待重新核查。')
                quarantine_result(task, 'lastVerified', fact_version, reason, now)
                task.update(status='queued', nextCheckAt=iso(now))
                company = task.get('company', {})
                task['result'] = {'companyId': key, 'name': company.get('name', ''),
                                  'rootId': company.get('rootId', ''), 'status': 'queued',
                                  'reason': reason, 'attempts': task.get('attempts', 0)}
        if not task.get('lastVerified') and published_verified(previous):
            verified = dict(previous)
            verified.update(status=business_status(previous.get('products', [])),
                            checkedAt=previous.get('verifiedAt') or previous.get('checkedAt', ''),
                            validatedRuleVersion=validation_version(previous, verified=True) or LEGACY_PUBLISHED_VERSION)
            verified.pop('verifiedRuleVersion', None)
            task['lastVerified'] = verified
            sanitize_task_diagnostics(task)


def public_output(state, prior=None):
    from collections import Counter
    from company_classification import public_index

    prior = prior or {}
    entries = {}
    active = {key: task for key, task in state['companies'].items() if task.get('active')}
    effective_statuses = {key: task['status'] for key, task in active.items()}
    for key, task in active.items():
        if task['status'] == 'queued' and not (key in prior or task.get('attempts') or task.get('lastVerified')):
            continue
        result = dict(task['result'])
        for field in ('fetchErrors', 'sourceExclusions'):
            if field in result:
                result[field] = diagnostic_rows(result[field])
        if 'reason' in result:
            result['reason'] = diagnostic_reason(result['reason'])
        verified = task.get('lastVerified')
        previous = prior.get(key) or {}
        if verified:
            fact_version = validation_version(verified, verified=True)
            if (validation_version(verified) in REJECTED_RULE_VERSIONS or fact_version in REJECTED_RULE_VERSIONS
                    or (fact_version != state.get('ruleVersion')
                        and not _compatible_fixed_fact(task, verified, state.get('ruleVersion'))
                        and not same_published_facts(verified, previous))):
                verified = None
        result_version = validation_version(result)
        rejected = result_version in REJECTED_RULE_VERSIONS or (
            not result_version and task.get('ruleVersion') in REJECTED_RULE_VERSIONS and result.get('status') in GOOD)
        untraced = result.get('status') in GOOD and not result_version and not same_published_facts(result, previous)
        if rejected or untraced:
            reason = REJECTED_RULE_VERSIONS.get(result_version or task.get('ruleVersion'),
                                               '历史核准结果缺少可追溯规则版本，等待重新核查。')
            result = {'status': 'queued', 'reason': reason, 'products': [], 'evidence': []}
            effective_statuses[key] = 'queued'
        if task['status'] == 'queued' or rejected or untraced:
            company = task['company']
            result.update(companyId=key, name=company['name'], rootId=company['rootId'], status='queued',
                          reason=task.get('requeueReason') or (result.get('reason') if rejected or untraced else '')
                          or '资料或分类规则更新，等待本地规则核查。')
        result.update(attempts=task.get('attempts', 0), nextCheckAt=task.get('nextCheckAt', ''))
        if task.get('lastAttemptAt'):
            result['checkedAt'] = task['lastAttemptAt']
        if result['status'] in GOOD:
            entries[key] = public_index({key: dict(verified or result, attempts=result['attempts'],
                                                  checkedAt=result.get('checkedAt', ''), nextCheckAt=result['nextCheckAt'])})[key]
        else:
            entry = dict(result, lastVerified=verified or {})
            entries[key] = public_index({key: entry})[key]
    counts = Counter(result['status'] for result in entries.values())
    verified_count = sum(counts[status] for status in GOOD)
    all_counts = Counter(effective_statuses.values())
    priority = [key for key, task in active.items() if priority_company(task.get('company', {}))]
    inventory_coverage = {'total': len(active), 'attempted': sum(bool(task.get('attempts')) for task in active.values()),
                          'queued': all_counts['queued'], 'verified': sum(all_counts[status] for status in GOOD),
                          'statusCounts': dict(sorted(all_counts.items())),
                          'priorityTotal': len(priority),
                          'priorityRemaining': sum(effective_statuses[key] not in GOOD for key in priority),
                          'publishedEntries': len(entries)}
    return {'schemaVersion': 1, 'companies': entries, 'inventoryCoverage': inventory_coverage,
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
    parser.add_argument('--calibration-limit', type=int, default=32)
    parser.add_argument('--calibration-seconds', type=int, default=180)
    parser.add_argument('--checkpoint-command', default=os.getenv('CLASSIFICATION_CHECKPOINT_COMMAND', ''),
                        help='JSON argv array. Executed without a shell after each durable state write.')
    args = parser.parse_args(argv)
    if not (0 <= args.limit <= 200 and 60 <= args.max_seconds <= 3600
            and 1 <= args.calibration_limit <= 200 and 60 <= args.calibration_seconds <= 3600):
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

    worker = Worker(state, fetcher, checkpoint, public_base=args.public_base, max_seconds=args.max_seconds,
                    calibration_limit=args.calibration_limit, calibration_seconds=args.calibration_seconds)
    try:
        worker.run(args.limit)
    except CheckpointError as error:
        atomic_json(args.report, {**worker.report, 'status': 'checkpoint_error', 'reason': str(error)})
        print(json.dumps({'status': 'checkpoint_error', 'reason': str(error)}, ensure_ascii=False))
        return 4
    atomic_json(args.output, public_output(state, prior))
    report = {**worker.report, **getattr(fetcher, 'reads', {}),
              'inventory': len(inventory), 'inventoryCoverage': public_output(state, prior)['inventoryCoverage'],
              'ruleVersion': version}
    atomic_json(args.report, report)
    print(json.dumps(report, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
