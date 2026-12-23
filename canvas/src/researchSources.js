const sourceIdPattern = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;

export function safeSourceUrl(value) {
  if (typeof value !== 'string' || value.length > 2048 || /[\u0000-\u001f\u007f\\]/.test(value) || !/^https?:\/\//i.test(value.trim())) return null;
  try {
    const url = new URL(value.trim());
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password && url.hostname ? url.href : null;
  } catch { return null; }
}

function legacySourceId(url) {
  let hash = 2166136261;
  for (let index = 0; index < url.length; index++) hash = Math.imul(hash ^ url.charCodeAt(index), 16777619);
  return `legacy-${(hash >>> 0).toString(16)}-${url.length}`;
}

export function normalizeSources(value, { strict = false, maximum = 40 } = {}) {
  if (value === undefined) return [];
  if (!Array.isArray(value) || (strict && value.length > maximum)) {
    if (strict) throw new Error(`来源须为最多 ${maximum} 项的列表。`);
    return [];
  }
  const result = [], ids = new Map(), urls = new Set();
  for (const item of value) {
    const url = safeSourceUrl(item?.url);
    const valid = item && typeof item === 'object' && !Array.isArray(item) &&
      typeof item.id === 'string' && sourceIdPattern.test(item.id) &&
      typeof item.title === 'string' && item.title.length <= 1000 && (!strict || item.title.trim().length > 0) && !item.title.includes('\u0000') && url &&
      Object.keys(item).every(key => ['id', 'title', 'url'].includes(key));
    if (!valid) { if (strict) throw new Error('来源需要有效的标识、标题与不含登录凭据的 http(s) 链接。'); continue; }
    if (ids.has(item.id) && ids.get(item.id) !== url) {
      if (strict) throw new Error('相同来源标识不能对应不同链接。');
      continue;
    }
    if (ids.has(item.id) || urls.has(url)) continue;
    ids.set(item.id, url); urls.add(url);
    result.push({ id: item.id, title: item.title.trim() || new URL(url).hostname, url });
    if (result.length >= maximum) break;
  }
  return result;
}

export function contentSources(data, maximum = 12) {
  const sources = normalizeSources(data?.sources, { maximum });
  const legacyUrl = safeSourceUrl(data?.sourceUrl);
  if (legacyUrl && !sources.some(source => source.url === legacyUrl) && sources.length < maximum) {
    sources.push({ id: legacySourceId(legacyUrl), title: (typeof data.sourceTitle === 'string' ? data.sourceTitle.replace(/\u0000/g, '').slice(0, 1000).trim() : '') || new URL(legacyUrl).hostname, url: legacyUrl });
  }
  return sources;
}

const opaqueCitation = /^(?:[^]*|\[\d+(?:\s*[,，]\s*\d+)*\]|【\d+(?:\s*[,，]\s*\d+)*】)$/;

export const cleanUnlinkedCitationMarkers = text => text.replace(/[^]*/g, '［来源待确认］');

/** Render offsets against the untouched answer. A bad range becomes a linked fallback. */
export function citedAnswerSegments(text, citations = [], sources = []) {
  const answer = typeof text === 'string' ? text : '';
  const normalized = normalizeSources(sources);
  const byId = new Map(normalized.map(source => [source.id, source]));
  const references = new Map();
  const numbered = source => {
    if (!references.has(source.id)) references.set(source.id, { ...source, number: references.size + 1 });
    return references.get(source.id);
  };
  const groups = new Map(), fallbacks = new Map();
  const markers = [...answer.matchAll(/[^]*/g)].map(match => ({ start: match.index, end: match.index + match[0].length }));
  const codePointOffsets = [0];
  for (const character of answer) codePointOffsets.push(codePointOffsets.at(-1) + character.length);
  for (const citation of Array.isArray(citations) ? citations : []) {
    const source = byId.get(citation?.sourceId);
    if (!source) continue;
    let { startIndex: start, endIndex: end } = citation;
    if (Number.isInteger(start) && Number.isInteger(end) && start >= 0 && end >= start) {
      const possible = [[start, end], [start, end + 1], [codePointOffsets[start], codePointOffsets[end]], [codePointOffsets[start], codePointOffsets[end + 1]]];
      const exactMarkers = markers.filter(marker => possible.some(([from, to]) => marker.start === from && marker.end === to));
      if (exactMarkers.length === 1) ({ start, end } = exactMarkers[0]);
      else if (exactMarkers.length > 1) { fallbacks.set(source.id, source); continue; }
    }
    if (!Number.isInteger(start) || !Number.isInteger(end) || start < 0 || end < start || end > answer.length) { fallbacks.set(source.id, source); continue; }
    const key = `${start}:${end}`;
    if (!groups.has(key)) groups.set(key, { start, end, sources: new Map() });
    groups.get(key).sources.set(source.id, source);
  }
  const entries = [...groups.values()].sort((a, b) => a.end - b.end || a.start - b.start);
  const segments = [];
  let cursor = 0;
  for (const item of entries) {
    if (item.end < cursor) { for (const source of item.sources.values()) fallbacks.set(source.id, source); continue; }
    const marker = answer.slice(item.start, item.end);
    const replaceMarker = item.start >= cursor && opaqueCitation.test(marker.trim());
    const textEnd = replaceMarker ? item.start : item.end;
    if (textEnd > cursor) segments.push({ type: 'text', text: answer.slice(cursor, textEnd), startIndex: cursor, endIndex: textEnd });
    segments.push({ type: 'citations', sources: [...item.sources.values()].map(numbered), startIndex: item.start, endIndex: item.end });
    cursor = Math.max(cursor, item.end);
  }
  if (cursor < answer.length) segments.push({ type: 'text', text: answer.slice(cursor), startIndex: cursor, endIndex: answer.length });
  const linked = new Set(segments.flatMap(segment => segment.sources?.map(source => source.id) || []));
  const fallbackSources = [...fallbacks.values()].filter(source => !linked.has(source.id)).map(numbered);
  return { segments, fallbackSources, references: [...references.values()] };
}

export function citedSourceGroups(sources = [], citations = [], answer) {
  const items = normalizeSources(sources);
  const orderedIds = answer !== undefined ? citedAnswerSegments(answer, citations, sources).references.map(source => source.id) : [...(Array.isArray(citations) ? citations : [])].sort((a, b) => (a.startIndex ?? Infinity) - (b.startIndex ?? Infinity)).map(citation => citation?.sourceId);
  const ids = new Set(orderedIds);
  const byId = new Map(items.map(source => [source.id, source]));
  return { cited: [...ids].map(id => byId.get(id)).filter(Boolean), related: items.filter(source => !ids.has(source.id)) };
}

export function modelLabel(value) {
  if (typeof value !== 'string' || !value) return '模型待确认';
  if (value.includes('astra')) {
    const version = /^gpt-(\d+(?:\.\d+)?)-astra(?:-|$)/.exec(value)?.[1];
    return version ? `Astra ${version}` : 'Astra';
  }
  if (value.includes('sol')) return 'Sol';
  return value;
}

export function reasoningLabel(value) {
  return value === 'low' ? '轻度推理' : value ? `推理：${value}` : '推理强度未记录';
}

export const SEARCH_LABELS = { auto: '自动检索', on: '联网检索', off: '仅用材料' };
