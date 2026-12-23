import test from 'node:test';
import assert from 'node:assert/strict';
import { safeSourceUrl, normalizeSources, contentSources, citedAnswerSegments, citedSourceGroups, cleanUnlinkedCitationMarkers } from '../src/researchSources.js';
import { emptyBoard, addCandidate, fitNodeText, cleanBoard, validateImport, isCandidateAccepted } from '../src/canvasState.js';
import { selectedContext } from '../src/bridge.js';
import { mergeResearchTurns } from '../src/researchState.js';

const sources = [
  { id: 'source-one', title: '原始公告', url: 'https://example.com/announcement' },
  { id: 'source-two', title: '研究报告', url: 'https://research.example.com/report' },
];
const plainText = result => result.segments.filter(segment => segment.type === 'text').map(segment => segment.text).join('');

test('raw answer citations keep surrounding Chinese and emoji text and render a shared marker with multiple sources', () => {
  const prefix = '🔎 **结论**：仍需核验。';
  const marker = 'citeturn42search0turn42search1';
  const suffix = '\n\n另一个问题。';
  const answer = prefix + marker + suffix;
  const range = { startIndex: prefix.length, endIndex: prefix.length + marker.length };
  const result = citedAnswerSegments(answer, sources.map(source => ({ ...range, sourceId: source.id })), sources);
  assert.equal(plainText(result), prefix + suffix);
  const references = result.segments.filter(segment => segment.type === 'citations');
  assert.equal(references.length, 1);
  assert.deepEqual(references[0].sources.map(source => source.url), sources.map(source => source.url));
  assert.equal(result.fallbackSources.length, 0);
});

test('a complete marker can be uniquely reconciled across code-point/UTF-16 and inclusive/exclusive offsets', () => {
  const prefix = '😀中文正文。';
  const marker = 'citeturn12search7';
  const answer = prefix + marker + '最后一句。';
  for (const [start, end] of [
    [prefix.length, prefix.length + marker.length],
    [prefix.length, prefix.length + marker.length - 1],
    [[...prefix].length, [...prefix + marker].length],
    [[...prefix].length, [...prefix + marker].length - 1],
  ]) {
    const result = citedAnswerSegments(answer, [{ startIndex: start, endIndex: end, sourceId: 'source-one' }], sources);
    assert.equal(plainText(result), prefix + '最后一句。');
    assert.equal(result.fallbackSources.length, 0);
    assert.equal(result.segments.filter(segment => segment.type === 'citations').length, 1);
  }
});

test('a substantive cited range stays intact and invalid offsets retain clickable fallback sources', () => {
  const answer = '研究判断有适用条件。';
  const result = citedAnswerSegments(answer, [{ startIndex: 0, endIndex: 6, sourceId: 'source-one' }, { startIndex: 999, endIndex: 1000, sourceId: 'source-two' }], sources);
  assert.equal(plainText(result), answer, 'a citation must not delete a statement it annotates');
  assert.deepEqual(result.fallbackSources.map(source => source.url), [sources[1].url]);
  assert.equal(cleanUnlinkedCitationMarkers('原文citeturn9search1结束'), '原文［来源待确认］结束');
});

test('source links reject script URLs and embedded credentials before they reach anchors or canvas data', () => {
  for (const url of ['javascript:alert(1)', 'data:text/html,<script>alert(1)</script>', 'file:///tmp/a', '//evil.example', 'https://user:password@example.com', 'https://example.com\n/path', 'https://example.com\\@evil.example']) {
    assert.equal(safeSourceUrl(url), null, url);
    const invalid = [{ id: 'unsafe', title: '不可信链接', url }];
    assert.deepEqual(normalizeSources(invalid), []);
    assert.throws(() => normalizeSources(invalid, { strict: true, maximum: 12 }));
    const cited = citedAnswerSegments('正文', [{ sourceId: 'unsafe', startIndex: 0, endIndex: 2 }], invalid);
    assert.equal(cited.segments.some(segment => segment.type === 'citations'), false);
  }
});

test('legacy URL-only cards receive a nonempty title and transmit their sources in selected context', () => {
  const card = { id: 'legacy-card', data: { kind: 'insight', text: '旧卡片', sourceUrl: 'https://openai.com/' } };
  const board = { nodes: [card] };
  const items = contentSources(card.data);
  assert.equal(items[0].title, 'openai.com');
  assert.equal(items[0].url, 'https://openai.com/');
  assert.deepEqual(selectedContext([card], board)[0].sources, items);
  assert.throws(() => normalizeSources([{ ...sources[0], title: '' }], { strict: true }));
  assert.equal(normalizeSources([{ ...sources[0], title: '' }])[0].title, 'example.com');
});

test('multiple sources and stable adoption identity survive rewrite, refresh, export/import and the next research context', () => {
  const candidate = { id: 'candidate-multisource', kind: 'insight', claim: '一个有多个来源的判断。', evidence: '材料之间仍需交叉核验。', sources };
  const accepted = addCandidate(emptyBoard('multi-source-board'), candidate);
  const originalPosition = { ...accepted.nodes[0].position };
  accepted.nodes[0] = fitNodeText(accepted.nodes[0], '研究者自己的新措辞。');
  const serialized = JSON.parse(JSON.stringify(cleanBoard(accepted)));
  const imported = validateImport({ board: serialized });
  assert.deepEqual(imported.nodes[0].data.sources, sources);
  assert.deepEqual(imported.nodes[0].position, originalPosition);
  assert.equal(isCandidateAccepted(imported, candidate), true);
  assert.deepEqual(selectedContext(imported.nodes, imported)[0].sources, sources);
  const snapshot = cleanBoard(accepted);
  snapshot.nodes[0].data.sources[0].title = '只修改快照';
  assert.equal(accepted.nodes[0].data.sources[0].title, sources[0].title, 'history snapshots must not share mutable source records');
});

test('cited sources and other retrieved material remain distinguishable', () => {
  const groups = citedSourceGroups(sources, [{ sourceId: 'source-two', startIndex: 2, endIndex: 5 }]);
  assert.deepEqual(groups.cited, [sources[1]]);
  assert.deepEqual(groups.related, [sources[0]]);
});

test('delayed streaming history preserves current reference metadata, while a completed snapshot replaces stale offsets', () => {
  const current = { id: 'research-1', status: 'streaming', answer: '逐步生成的较长回答', sources, citations: [{ sourceId: 'source-one', startIndex: 2, endIndex: 4 }], webSearchUsed: true, progress: { stage: 'reading', message: '正在阅读来源' } };
  const old = { id: 'research-1', status: 'streaming', answer: '逐步', sources: [], citations: [], webSearchUsed: false };
  const retained = mergeResearchTurns([old], [current], current.id)[0];
  assert.equal(retained.answer, current.answer);
  assert.deepEqual(retained.sources, sources);
  assert.deepEqual(retained.citations, current.citations);
  assert.equal(retained.webSearchUsed, true);
  assert.deepEqual(retained.progress, current.progress);
  const completed = { ...current, status: 'completed', answer: '校准后的最终正文', sources: [sources[1]], citations: [{ sourceId: 'source-two', startIndex: 4, endIndex: 8 }] };
  assert.deepEqual(mergeResearchTurns([completed], [current], current.id)[0], completed, 'final text and offsets must be authoritative together');
});

test('source imports enforce size limits and reject source identities that point to conflicting URLs', () => {
  assert.throws(() => normalizeSources(Array.from({ length: 13 }, (_, i) => ({ id: `source-${i}`, title: `来源 ${i}`, url: `https://example.com/${i}` })), { strict: true, maximum: 12 }));
  assert.throws(() => normalizeSources([sources[0], { ...sources[1], id: sources[0].id }], { strict: true }));
});
