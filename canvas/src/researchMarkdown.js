import { citedAnswerSegments, cleanUnlinkedCitationMarkers, normalizeSources, safeSourceUrl } from './researchSources.js';
import { findReferenceLinks, readReferenceLink, referenceLinkDefinitions } from './researchReferenceLinks.js';

function documentReferenceUrl(value) {
  const safe = safeSourceUrl(value);
  if (!safe) return null;
  const url = new URL(safe); url.hash = '';
  return url.href;
}

function comparableUrl(value) {
  const safe = safeSourceUrl(value);
  if (!safe) return null;
  const url = new URL(safe);
  for (const key of [...url.searchParams.keys()]) if (/^utm_/i.test(key)) url.searchParams.delete(key);
  return url.href;
}

function splitCells(line) {
  const cells = [];
  let cell = '', ticks = 0, pipes = 0;
  for (let index = 0; index < line.length; index++) {
    const char = line[index];
    if (char === '\\' && index + 1 < line.length) { cell += char + line[++index]; continue; }
    if (char === '`') { ticks = ticks ? 0 : 1; cell += char; continue; }
    if (char === '|' && !ticks) { cells.push(cell.trim()); cell = ''; pipes++; } else cell += char;
  }
  cells.push(cell.trim());
  if (line.trim().startsWith('|')) cells.shift();
  if (line.trim().endsWith('|') && cells.at(-1) === '') cells.pop();
  return { cells, pipes };
}

function tableAlignment(line) {
  const split = splitCells(line);
  if (!split.pipes || split.cells.length < 2 || split.cells.some(cell => !/^:?-{3,}:?$/.test(cell))) return null;
  return split.cells.map(cell => cell.startsWith(':') && cell.endsWith(':') ? 'center' : cell.endsWith(':') ? 'right' : 'left');
}

function plainTokenText(text, tokens) {
  let value = text;
  for (const [key] of tokens) value = value.split(key).join('');
  return cleanUnlinkedCitationMarkers(value);
}

/** A bounded Markdown subset. HTML stays text and citations are opaque nodes. */
export function researchDocument(answer, citations = [], sources = []) {
  const rawAnswer = typeof answer === 'string' ? answer : '';
  const referenceContext = referenceLinkDefinitions(rawAnswer);
  const knownReferences = new Map(normalizeSources(sources).map(source => [documentReferenceUrl(source.url), source]));
  // Legacy answers can have valid document references but no saved offsets.
  // Recover only existing sources, before tokenizing the untouched answer.
  const suppliedCitations = Array.isArray(citations) ? citations : [];
  const referenceCitations = findReferenceLinks(rawAnswer, referenceContext).flatMap(link => {
    const known = knownReferences.get(documentReferenceUrl(link.url));
    return known && !suppliedCitations.some(item => item?.sourceId === known.id && item.startIndex <= link.endIndex && item.endIndex > link.startIndex)
      ? [{ startIndex: link.startIndex, endIndex: link.endIndex, sourceId: known.id }]
      : [];
  });
  const annotated = citedAnswerSegments(rawAnswer, [...suppliedCitations, ...referenceCitations], sources);
  const rawText = annotated.segments.filter(segment => segment.type === 'text').map(segment => segment.text).join('');
  let prefix = '\u0002kh-citation-';
  while (rawText.includes(prefix)) prefix += 'x';
  const tokens = new Map();
  let text = '';
  for (const segment of annotated.segments) {
    if (segment.type === 'text') text += segment.text;
    else {
      const key = `${prefix}${tokens.size}\u0003`;
      tokens.set(key, segment.sources); text += key;
    }
  }
  const tokenAt = (source, index) => {
    if (!source.startsWith(prefix, index)) return null;
    const end = source.indexOf('\u0003', index + prefix.length);
    if (end < 0) return null;
    const key = source.slice(index, end + 1);
    return tokens.has(key) ? { end: end + 1, sources: tokens.get(key) } : null;
  };
  const stripTokens = source => {
    let clean = '', cited = [];
    for (let index = 0; index < source.length;) {
      const token = tokenAt(source, index);
      if (token) { cited.push(...token.sources); index = token.end; }
      else clean += source[index++];
    }
    return { clean, cited };
  };
  const uniqueSources = values => [...new Map(values.map(source => [source.id, source])).values()];

  function inline(source, allowLinks = true, depth = 0) {
    if (depth > 8) return [{ type: 'text', text: plainTokenText(source, tokens) }];
    const nodes = [];
    const pushText = value => {
      if (!value) return;
      const previous = nodes.at(-1);
      if (previous?.type === 'text') previous.text += value;
      else nodes.push({ type: 'text', text: value });
    };
    for (let index = 0; index < source.length;) {
      const token = tokenAt(source, index);
      if (token) { nodes.push({ type: 'citations', sources: token.sources }); index = token.end; continue; }
      if (source[index] === '\\' && index + 1 < source.length && /[\\`*_{}\[\]()#+.!|>-]/.test(source[index + 1])) { pushText(source[index + 1]); index += 2; continue; }
      if (source[index] === '`') {
        const end = source.indexOf('`', index + 1);
        if (end > index + 1) {
          const content = stripTokens(source.slice(index + 1, end));
          nodes.push({ type: 'code', text: cleanUnlinkedCitationMarkers(content.clean) });
          if (content.cited.length) nodes.push({ type: 'citations', sources: uniqueSources(content.cited) });
          index = end + 1; continue;
        }
      }
      if (source.startsWith('**', index)) {
        const end = source.indexOf('**', index + 2);
        if (end > index + 2) { nodes.push({ type: 'strong', children: inline(source.slice(index + 2, end), allowLinks, depth + 1) }); index = end + 2; continue; }
      }
      if (allowLinks && source[index] === '[') {
        const reference = readReferenceLink(source, index, referenceContext.definitions);
        const known = reference && knownReferences.get(documentReferenceUrl(reference.url));
        if (reference && known) {
          const label = stripTokens(reference.label);
          let next = reference.endIndex, after;
          const trailing = [];
          while ((after = tokenAt(source, next))) { trailing.push(...after.sources); next = after.end; }
          const refs = uniqueSources([...label.cited, ...trailing]);
          const linkedSource = refs.find(item => item.id === known.id) || annotated.references.find(item => item.id === known.id);
          nodes.push({ type: 'link', url: known.url, children: inline(label.clean, false, depth + 1), ...(linkedSource ? { source: linkedSource } : {}) });
          const remaining = refs.filter(item => item.id !== known.id);
          if (remaining.length) nodes.push({ type: 'citations', sources: remaining });
          index = next; continue;
        }
      }
      if (allowLinks && source[index] === '[') {
        let labelEnd = index + 1, nested = 1;
        while (labelEnd < source.length && nested) {
          if (source[labelEnd] === '\\') { labelEnd += 2; continue; }
          if (source[labelEnd] === '[') nested++;
          if (source[labelEnd] === ']') nested--;
          if (nested) labelEnd++;
        }
        let destinationStart = labelEnd + 1;
        const between = [];
        let betweenToken;
        while ((betweenToken = tokenAt(source, destinationStart))) { between.push(...betweenToken.sources); destinationStart = betweenToken.end; }
        if (!nested && source[destinationStart] === '(') {
          let end = destinationStart + 1, parentheses = 1;
          while (end < source.length && parentheses) {
            if (source[end] === '\\') { end += 2; continue; }
            if (source[end] === '(') parentheses++;
            if (source[end] === ')') parentheses--;
            if (parentheses) end++;
          }
          if (!parentheses) {
            const label = stripTokens(source.slice(index + 1, labelEnd));
            const destination = stripTokens(source.slice(destinationStart + 1, end));
            const rawDestination = destination.clean.trim();
            const urlText = /^<([^>]+)>/.exec(rawDestination)?.[1] || /^(\S+?)(?:\s+["'][^]*["'])?$/.exec(rawDestination)?.[1] || rawDestination;
            const url = safeSourceUrl(urlText);
            if (url) {
              let next = end + 1, trailing = [];
              let after;
              while ((after = tokenAt(source, next))) { trailing.push(...after.sources); next = after.end; }
              const refs = uniqueSources([...label.cited, ...destination.cited, ...between, ...trailing]);
              const linkedSource = refs.find(item => comparableUrl(item.url) === comparableUrl(url));
              nodes.push({ type: 'link', url: linkedSource?.url || url, children: inline(label.clean, false, depth + 1), ...(linkedSource ? { source: linkedSource } : {}) });
              const remaining = refs.filter(item => item.id !== linkedSource?.id);
              if (remaining.length) nodes.push({ type: 'citations', sources: remaining });
              index = next; continue;
            }
            // Unsafe destinations are ordinary text; no anchor is created.
            pushText(cleanUnlinkedCitationMarkers(label.clean));
            const refs = uniqueSources([...label.cited, ...destination.cited, ...between]);
            if (refs.length) nodes.push({ type: 'citations', sources: refs });
            index = end + 1; continue;
          }
        }
      }
      if (source.startsWith('', index)) {
        const end = source.indexOf('', index + 1);
        if (end >= 0) { pushText('［来源待确认］'); index = end + 1; continue; }
      }
      pushText(source[index++]);
    }
    return nodes;
  }

  const definitionRanges = referenceLinkDefinitions(text).ranges.filter(range => referenceContext.definitions.get(range.label) === range.url && knownReferences.has(documentReferenceUrl(range.url)));
  if (definitionRanges.length) {
    let cursor = 0, visible = '';
    for (const range of definitionRanges) { visible += text.slice(cursor, range.startIndex) + '\n'; cursor = range.endIndex; }
    text = visible + text.slice(cursor);
  }
  const lines = text.split(/\r?\n/), blocks = [];
  for (let index = 0; index < lines.length;) {
    if (!lines[index].trim()) { index++; continue; }
    const fence = /^\s*(```+|~~~+)\s*([^]*)$/.exec(lines[index]);
    if (fence) {
      const fenceSources = stripTokens(fence[2]).cited;
      const code = []; index++;
      while (index < lines.length && !lines[index].trim().startsWith(fence[1])) code.push(lines[index++]);
      if (index < lines.length) { fenceSources.push(...stripTokens(lines[index]).cited); index++; }
      const content = stripTokens(code.join('\n'));
      blocks.push({ type: 'code', text: cleanUnlinkedCitationMarkers(content.clean) });
      const refs = uniqueSources([...fenceSources, ...content.cited]);
      if (refs.length) blocks.push({ type: 'paragraph', children: [{ type: 'citations', sources: refs }] });
      continue;
    }
    const alignment = index + 1 < lines.length ? tableAlignment(lines[index + 1]) : null;
    const header = splitCells(lines[index]);
    if (alignment && header.cells.length === alignment.length && header.pipes) {
      const rows = []; index += 2;
      while (index < lines.length && lines[index].trim()) {
        const row = splitCells(lines[index]);
        if (!row.pipes) break;
        rows.push(row.cells.map(cell => inline(cell))); index++;
      }
      blocks.push({ type: 'table', header: header.cells.map(cell => inline(cell)), alignment, rows });
      continue;
    }
    const heading = /^\s*(#{1,4})\s+(.+)$/.exec(lines[index]);
    if (heading) { blocks.push({ type: 'heading', level: heading[1].length, children: inline(heading[2]) }); index++; continue; }
    const list = /^\s*(?:(\d+)[.)]|[-*+])\s+(.+)$/.exec(lines[index]);
    if (list) {
      const items = [], ordered = Boolean(list[1]), start = ordered ? Number(list[1]) : undefined;
      while (index < lines.length) {
        const item = /^\s*(?:(\d+)[.)]|[-*+])\s+(.+)$/.exec(lines[index]);
        if (!item || Boolean(item[1]) !== ordered) break;
        items.push(inline(item[2])); index++;
      }
      blocks.push({ type: 'list', ordered, start, items }); continue;
    }
    const quote = /^\s*>\s?(.*)$/.exec(lines[index]);
    if (quote) {
      const parts = [];
      while (index < lines.length && /^\s*>/.test(lines[index])) parts.push(lines[index++].replace(/^\s*>\s?/, ''));
      blocks.push({ type: 'quote', children: inline(parts.join('\n')) }); continue;
    }
    const paragraph = [lines[index++]];
    while (index < lines.length && lines[index].trim() && !/^\s*(?:#{1,4}\s|```|~~~|>|[-*+]\s|\d+[.)]\s)/.test(lines[index]) && !tableAlignment(lines[index + 1] || '')) paragraph.push(lines[index++]);
    blocks.push({ type: 'paragraph', children: inline(paragraph.join('\n')) });
  }
  return { blocks, fallbackSources: annotated.fallbackSources, references: annotated.references };
}
