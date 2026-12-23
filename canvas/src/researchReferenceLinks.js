// A small shared parser for full Markdown references: [visible label][id].
// Resolving a definition is syntax handling only; callers must still require a
// safe URL and an already known source before treating it as attribution.
const normalizedLabel = value => value.replace(/\\([\\\[\]])/g, '$1').trim().replace(/\s+/g, ' ').toLowerCase();

export function referenceLinkDefinitions(answer) {
  const definitions = new Map(), ranges = [], literalRanges = [], ambiguous = new Set();
  let offset = 0, fence = null;
  for (const line of answer.split('\n')) {
    const end = Math.min(offset + line.length + 1, answer.length);
    const marker = /^\s*(`{3,}|~{3,})(.*)$/.exec(line);
    if (fence) {
      if (marker && marker[1][0] === fence.character && marker[1].length >= fence.length && !marker[2].trim()) {
        literalRanges.push({ startIndex: fence.start, endIndex: end }); fence = null;
      }
    } else if (marker) fence = { start: offset, character: marker[1][0], length: marker[1].length };
    else if (/^(?: {4}|\t)/.test(line)) literalRanges.push({ startIndex: offset, endIndex: end });
    else {
      const definition = /^ {0,3}\[([^\]\r\n]{1,999})\]:[ \t]*(?:<([^<>\r\n]+)>|(\S+))(?:[ \t]+(?:"[^"\r\n]*"|'[^'\r\n]*'|\([^\r\n]*\)))?[ \t]*\r?$/.exec(line);
      if (definition) {
        const label = normalizedLabel(definition[1]), url = definition[2] || definition[3];
        if (label) {
          ranges.push({ startIndex: offset, endIndex: end, label, url });
          if (definitions.has(label) && definitions.get(label) !== url) ambiguous.add(label);
          if (!ambiguous.has(label)) definitions.set(label, url);
        }
      }
    }
    offset += line.length + 1;
  }
  if (fence) literalRanges.push({ startIndex: fence.start, endIndex: answer.length });
  for (const label of ambiguous) definitions.delete(label);
  return { definitions, ranges, literalRanges };
}

export function readReferenceLink(answer, start, definitions) {
  if (answer[start] !== '[' || (start > 0 && answer[start - 1] === '!')) return null;
  let cursor = start + 1, depth = 1;
  while (cursor < answer.length && depth) {
    if (answer[cursor] === '\\') { cursor += 2; continue; }
    if (answer[cursor] === '[') depth++;
    else if (answer[cursor] === ']') depth--;
    if (depth) cursor++;
  }
  if (depth || answer[cursor + 1] !== '[') return null;
  const labelEnd = cursor, idStart = cursor + 2;
  cursor = idStart;
  while (cursor < answer.length && answer[cursor] !== ']' && answer[cursor] !== '\n' && cursor - idStart <= 999) cursor += answer[cursor] === '\\' ? 2 : 1;
  if (answer[cursor] !== ']') return null;
  const id = normalizedLabel(answer.slice(idStart, cursor));
  const url = id && definitions.get(id);
  if (!url) return null;
  return { startIndex: start, endIndex: cursor + 1, label: answer.slice(start + 1, labelEnd), url };
}

export function findReferenceLinks(answer, context = referenceLinkDefinitions(answer)) {
  const ignored = [...context.ranges, ...context.literalRanges].sort((a, b) => a.startIndex - b.startIndex);
  const links = [];
  let range = 0;
  for (let index = 0; index < answer.length;) {
    while (range < ignored.length && ignored[range].endIndex <= index) range++;
    if (ignored[range] && index >= ignored[range].startIndex) { index = ignored[range].endIndex; continue; }
    if (answer[index] === '\\') { index += 2; continue; }
    if (answer[index] === '`') {
      let length = 1;
      while (answer[index + length] === '`') length++;
      let end = answer.indexOf('`'.repeat(length), index + length);
      while (end >= 0 && (answer[end - 1] === '`' || answer[end + length] === '`')) end = answer.indexOf('`'.repeat(length), end + length);
      if (end >= 0) { index = end + length; continue; }
      index += length; continue;
    }
    const link = readReferenceLink(answer, index, context.definitions);
    if (link && !(ignored[range] && ignored[range].startIndex < link.endIndex)) {
      links.push(link); index = link.endIndex;
    } else index++;
  }
  return links;
}
