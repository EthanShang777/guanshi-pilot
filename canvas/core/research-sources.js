import { findReferenceLinks } from '../src/researchReferenceLinks.js';

const MAX_SOURCES = 40;
const MAX_CITATIONS = 160;
const encoder = new TextEncoder();

export function safeSourceUrl(value) {
  if (typeof value !== 'string' || !value || value.length > 2048 || /[\u0000-\u001f\u007f]/.test(value)) return null;
  try {
    const url = new URL(value);
    if (!['http:', 'https:'].includes(url.protocol)) return null;
    url.username = ''; url.password = ''; url.hash = '';
    return url.href.length <= 2048 ? url.href : null;
  } catch { return null; }
}

async function sourceRecord(value) {
  const url = safeSourceUrl(value?.url);
  if (!url) return null;
  const hash = await crypto.subtle.digest('SHA-256', encoder.encode(url));
  const id = 'source-' + Array.from(new Uint8Array(hash).slice(0, 12), byte => byte.toString(16).padStart(2, '0')).join('');
  const title = typeof value.title === 'string' ? value.title.replace(/[\u0000-\u001f\u007f]/g, ' ').trim().slice(0, 1000) : '';
  return { id, title: title || new URL(url).hostname, url };
}

function localCitationRange(text, start, end) {
  // Providers do not specify the Unicode offset unit. When a complete citation
  // marker is present, disambiguate on its exact raw span within this part
  // before adding the global UTF-16 offset. Other spans retain provider indices.
  const markers = [...text.matchAll(/cite[^]+|【\d+†[^】]+】/g)].map(match => [match.index, match.index + match[0].length]);
  const positions = [0];
  for (const character of text) positions.push(positions.at(-1) + character.length);
  const candidates = [[start, end], [start, end + 1], [positions[start], positions[end]], [positions[start], positions[end + 1]]];
  const matching = candidates.filter(candidate => markers.some(marker => candidate[0] === marker[0] && candidate[1] === marker[1]));
  const unique = [...new Map(matching.map(candidate => [candidate.join(':'), candidate])).values()];
  if (unique.length === 1) return unique[0];
  if (unique.length > 1) return null;
  return start >= 0 && end > start && end <= text.length ? [start, end] : null;
}

// These URLs are compared only with already registered sources. A document
// link is evidence of attribution in the answer, never a reason to fetch a URL
// or to adopt its label as a source title.
function markdownSourceUrl(value) {
  if (typeof value !== 'string' || /[\u0000-\u0020\u007f\\]/.test(value) || !/^https?:\/\//i.test(value)) return null;
  try {
    const url = new URL(value);
    return url.username || url.password ? null : safeSourceUrl(value);
  } catch { return null; }
}

function literalBlockRanges(answer) {
  const ranges = [];
  let offset = 0, fence = null;
  for (const line of answer.split('\n')) {
    const end = offset + line.length + 1;
    const marker = /^\s*(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker && marker[1][0] === fence.character && marker[1].length >= fence.length && !marker[2].trim()) {
        ranges.push([fence.start, Math.min(end, answer.length)]); fence = null;
      }
    } else if (marker) fence = { character: marker[1][0], length: marker[1].length, start: offset };
    else if (/^(?: {4}|\t)|^ {0,3}\[[^\]]+\]:/.test(line)) ranges.push([offset, Math.min(end, answer.length)]);
    offset = end;
  }
  if (fence) ranges.push([fence.start, answer.length]);
  return ranges.sort((a, b) => a[0] - b[0]);
}

/** Read a conservative inline-link subset, retaining offsets in raw UTF-16. */
function inlineMarkdownLink(answer, start) {
  let cursor = start + 1, depth = 1;
  while (cursor < answer.length && depth) {
    if (answer[cursor] === '\\') { cursor += 2; continue; }
    if (answer[cursor] === '[') depth++;
    else if (answer[cursor] === ']') depth--;
    if (depth) cursor++;
  }
  if (depth) return null;
  const labelEnd = cursor;
  if (answer[cursor + 1] !== '(') return { end: cursor + 1, url: null };
  cursor += 2;
  while (/[ \t\r\n]/.test(answer[cursor] || '') && cursor < answer.length) cursor++;
  let destination = '';
  if (answer[cursor] === '<') {
    const end = answer.indexOf('>', cursor + 1);
    if (end < 0 || /[\r\n<>]/.test(answer.slice(cursor + 1, end))) return null;
    destination = answer.slice(cursor + 1, end); cursor = end + 1;
  } else {
    let nesting = 0;
    while (cursor < answer.length) {
      const character = answer[cursor];
      if (character === '\\' && cursor + 1 < answer.length) { destination += answer.slice(cursor, cursor + 2); cursor += 2; continue; }
      if (/\s/.test(character)) break;
      if (character === '(') { if (++nesting > 8) return null; }
      if (character === ')') { if (!nesting) break; nesting--; }
      destination += character; cursor++;
    }
    if (nesting) return null;
  }
  while (/[ \t\r\n]/.test(answer[cursor] || '') && cursor < answer.length) cursor++;
  if (['"', "'", '('].includes(answer[cursor])) {
    const delimiter = answer[cursor] === '(' ? ')' : answer[cursor];
    cursor++;
    while (cursor < answer.length && answer[cursor] !== delimiter) cursor += answer[cursor] === '\\' ? 2 : 1;
    if (answer[cursor] !== delimiter) return null;
    cursor++;
    while (/[ \t\r\n]/.test(answer[cursor] || '') && cursor < answer.length) cursor++;
  }
  if (answer[cursor] !== ')') return null;
  const decoded = destination.replace(/\\([\\`*_{}\[\]()#+.!|>\-])/g, '$1');
  return { end: cursor + 1, url: answer.slice(start + 1, labelEnd).trim() ? markdownSourceUrl(decoded) : null };
}

/** Recover attribution to known sources in saved answers and live snapshots.
 * Provider citations keep their exact ranges. Inline Markdown adds the full
 * link range so the client can merge the reference with the existing link
 * without deleting its label or inserting a duplicate citation badge.
 * Code and images do not establish attribution here. Full Markdown references
 * must resolve to an unambiguous definition and the same known-source list.
 */
export function recoverMarkdownCitations(answer, sources = [], existingCitations = []) {
  if (typeof answer !== 'string' || !answer) return [];
  const byUrl = new Map(), byId = new Map(), ambiguous = new Set();
  for (const source of Array.isArray(sources) ? sources : []) {
    const url = markdownSourceUrl(source?.url);
    if (!url || typeof source.id !== 'string' || !source.id) continue;
    if (byId.has(source.id) && byId.get(source.id) !== url) ambiguous.add(source.id);
    byId.set(source.id, url);
    if (!byUrl.has(url)) byUrl.set(url, source.id);
  }
  const result = [], seen = new Set();
  for (const item of Array.isArray(existingCitations) ? existingCitations : []) {
    if (!byId.has(item?.sourceId) || ambiguous.has(item.sourceId) || !Number.isSafeInteger(item.startIndex) || !Number.isSafeInteger(item.endIndex) || item.startIndex < 0 || item.endIndex <= item.startIndex || item.endIndex > answer.length) continue;
    const key = `${item.startIndex}:${item.endIndex}:${item.sourceId}`;
    if (seen.has(key)) continue;
    seen.add(key); result.push({ startIndex: item.startIndex, endIndex: item.endIndex, sourceId: item.sourceId });
    if (result.length >= MAX_CITATIONS) return result.sort((a, b) => a.startIndex - b.startIndex || a.endIndex - b.endIndex);
  }
  const ignored = literalBlockRanges(answer);
  let rangeIndex = 0;
  for (let index = 0; index < answer.length && result.length < MAX_CITATIONS;) {
    while (rangeIndex < ignored.length && ignored[rangeIndex][1] <= index) rangeIndex++;
    if (ignored[rangeIndex] && index >= ignored[rangeIndex][0]) { index = ignored[rangeIndex][1]; continue; }
    if (answer[index] === '\\') { index += 2; continue; }
    if (answer[index] === '`') {
      let size = 1;
      while (answer[index + size] === '`') size++;
      let end = answer.indexOf('`'.repeat(size), index + size);
      while (end >= 0 && (answer[end - 1] === '`' || answer[end + size] === '`')) end = answer.indexOf('`'.repeat(size), end + size);
      if (end >= 0) { index = end + size; continue; }
      index += size; continue;
    }
    const image = answer[index] === '!' && answer[index + 1] === '[';
    const start = image ? index + 1 : index;
    if (answer[start] === '[') {
      const link = inlineMarkdownLink(answer, start);
      if (link) {
        const sourceId = link.url && byUrl.get(link.url);
        const intersectsLiteral = ignored[rangeIndex] && ignored[rangeIndex][0] < link.end;
        if (!image && sourceId && !ambiguous.has(sourceId) && !intersectsLiteral && !result.some(item => item.sourceId === sourceId && item.startIndex <= link.end && item.endIndex > start)) {
          result.push({ startIndex: start, endIndex: link.end, sourceId });
        }
        index = link.end; continue;
      }
    }
    index++;
  }
  for (const link of findReferenceLinks(answer)) {
    if (result.length >= MAX_CITATIONS) break;
    const sourceId = byUrl.get(markdownSourceUrl(link.url));
    if (sourceId && !ambiguous.has(sourceId) && !result.some(item => item.sourceId === sourceId && item.startIndex <= link.endIndex && item.endIndex > link.startIndex)) {
      result.push({ startIndex: link.startIndex, endIndex: link.endIndex, sourceId });
    }
  }
  return result.sort((a, b) => a.startIndex - b.startIndex || a.endIndex - b.endIndex);
}

/** Context is from the stored AI answer, not a quote from the source document. */
export function answerCitationContext(answer, citation, maximum = 1200) {
  const empty = { excerpt: '', excerptKind: 'answer_paragraph' };
  if (typeof answer !== 'string' || !Number.isSafeInteger(citation?.startIndex) || !Number.isSafeInteger(citation?.endIndex) || citation.startIndex < 0 || citation.endIndex <= citation.startIndex || citation.endIndex > answer.length) return empty;
  const limit = Number.isSafeInteger(maximum) && maximum > 0 ? Math.min(maximum, 4000) : 1200;
  let start = 0, end = answer.length;
  for (const gap of answer.matchAll(/\r?\n[ \t]*\r?\n/g)) {
    if (gap.index + gap[0].length <= citation.startIndex) start = gap.index + gap[0].length;
    else if (gap.index >= citation.endIndex) { end = gap.index; break; }
  }
  if (end - start > limit) {
    start = Math.max(start, citation.endIndex - Math.floor(limit * 0.85));
    end = Math.min(end, start + limit);
  }
  return { excerpt: answer.slice(start, end).trim(), excerptKind: 'answer_paragraph' };
}

// Available sources are supplied cards/history or provider-returned metadata.
// Only consulted/cited/explicitly chosen sources enter the current turn list.
export class ResearchSources {
  constructor() { this.byUrl = new Map(); this.byId = new Map(); this.current = new Map(); this.preferred = new Set(); }
  async add(value, current = false, preferred = false) {
    const normalized = await sourceRecord(value);
    if (!normalized) return null;
    let record = this.byUrl.get(normalized.url);
    if (!record) {
      if (this.byUrl.size >= (current ? 400 : 160)) return null;
      record = normalized; this.byUrl.set(record.url, record); this.byId.set(record.id, record);
    }
    else if (record.title === new URL(record.url).hostname && normalized.title !== record.title) record.title = normalized.title;
    if (typeof value.id === 'string' && (!this.byId.has(value.id) || this.byId.get(value.id).url === record.url)) this.byId.set(value.id, record);
    if (current) this.include(record, preferred);
    return record;
  }
  include(record, preferred = false) {
    if (!record) return null;
    if (preferred && !this.current.has(record.id) && this.current.size >= MAX_SOURCES) {
      const replaceable = [...this.current.keys()].find(id => !this.preferred.has(id));
      if (replaceable) this.current.delete(replaceable);
    }
    if (this.current.has(record.id) || this.current.size < MAX_SOURCES) {
      this.current.set(record.id, record);
      if (preferred) this.preferred.add(record.id);
    }
    return record;
  }
  fromId(id) { return this.byId.get(id); }
  fromUrl(url) { const normalized = safeSourceUrl(url); return normalized ? this.byUrl.get(normalized) : undefined; }
  knownSources() { return [...this.byUrl.values()].map(record => ({ ...record })); }
  sources() { return [...this.current.values()].map(record => ({ ...record })); }
}

// Offsets remain relative to the exact raw provider text. Each content part has
// its own annotation offsets; convert them only after assembling the raw answer.
export class ResearchText {
  constructor(registry) { this.registry = registry; this.parts = new Map(); this.annotations = []; this.refusalCount = 0; }
  part(itemId, contentIndex = 0, outputIndex) {
    const key = `${itemId || 'default'}:${contentIndex || 0}`;
    let part = this.parts.get(key);
    if (!part) { part = { key, text: '', sequence: this.parts.size, contentIndex: contentIndex || 0 }; this.parts.set(key, part); }
    if (Number.isSafeInteger(outputIndex)) part.outputIndex = outputIndex;
    return part;
  }
  append(event) { this.part(event.item_id, event.content_index, event.output_index).text += event.delta; if (event.type === 'response.refusal.delta') this.refusalCount += 1; }
  async annotate(itemId, contentIndex, annotation, outputIndex) {
    if (annotation?.type !== 'url_citation' || this.annotations.length >= MAX_CITATIONS) return;
    const { start_index: start, end_index: end } = annotation;
    if (!Number.isSafeInteger(start) || !Number.isSafeInteger(end) || start < 0 || end <= start) return;
    const source = await this.registry.add(annotation, true, true);
    if (!source) return;
    const part = this.part(itemId, contentIndex, outputIndex);
    const signature = `${part.key}:${start}:${end}:${source.id}`;
    if (this.annotations.some(item => item.signature === signature)) return;
    this.annotations.push({ signature, partKey: part.key, start, end, sourceId: source.id });
  }
  async reconcileMessage(item, outputIndex) {
    if (item?.type !== 'message' || !Array.isArray(item.content)) return;
    for (const [index, content] of item.content.entries()) {
      if (!['output_text', 'refusal'].includes(content.type)) continue;
      const part = this.part(item.id, index, outputIndex);
      const text = content.type === 'refusal' ? content.refusal : content.text;
      if (typeof text === 'string') part.text = text;
      for (const annotation of content.annotations ?? []) await this.annotate(item.id, index, annotation, outputIndex);
    }
  }
  orderedParts() { return [...this.parts.values()].sort((a, b) => (a.outputIndex ?? a.sequence) - (b.outputIndex ?? b.sequence) || a.contentIndex - b.contentIndex); }
  answer() { return this.orderedParts().map(part => part.text).join(''); }
  citations() {
    const offsets = new Map(); let offset = 0;
    for (const part of this.orderedParts()) { offsets.set(part.key, offset); offset += part.text.length; }
    const sourceIds = new Set(this.registry.sources().map(source => source.id));
    const providerCitations = this.annotations.flatMap(item => {
      const part = this.parts.get(item.partKey);
      if (!part || !sourceIds.has(item.sourceId)) return [];
      const range = localCitationRange(part.text, item.start, item.end);
      if (!range) return [];
      return [{ startIndex: offsets.get(item.partKey) + range[0], endIndex: offsets.get(item.partKey) + range[1], sourceId: item.sourceId }];
    });
    const recovered = recoverMarkdownCitations(this.answer(), this.registry.knownSources(), providerCitations);
    for (const citation of recovered) this.registry.include(this.registry.fromId(citation.sourceId), true);
    const included = new Set(this.registry.sources().map(source => source.id));
    return recovered.filter(citation => included.has(citation.sourceId));
  }
}
