import test from 'node:test';
import assert from 'node:assert/strict';
import { readResearchEvents } from '../src/researchApi.js';
import { mergeResearchTurns } from '../src/researchState.js';
import { GRAPH_PROMPT, canGenerateGraph, completedGraph, createGraphCompletionGate, graphRequest, savedGraphForSource, unresolvedGraphForSource } from '../src/researchGraphActions.js';

const request = () => graphRequest({ board: { id: 'board-a', title: '研究主题' }, sourceTurnId: 'source-turn', requestId: 'graph-turn' });
const graph = () => ({
  id: 'graph-turn', sourceTurnId: 'source-turn', title: '试点如何变成可重复的收入',
  nodes: [
    { id: 'signal', kind: 'source', claim: '三家试点付费，两家来自同一渠道。', evidence: '虚构访谈', scope: '样本有限', sources: [] },
    { id: 'method', kind: 'method', claim: '验证不同渠道能否重复获得付费。', evidence: '已有付费集中于同一渠道。', scope: '需独立渠道试验', sources: [] },
  ],
  edges: [{ source: 'signal', target: 'method', label: '支持', reason: '渠道集中提示转化独立性仍需验证。', basis: 'inferred' }],
});
const turn = overrides => ({ id: 'graph-turn', boardId: 'board-a', mode: 'graph', sourceTurnId: 'source-turn', status: 'completed', answer: '逻辑图已生成。', graph: graph(), createdAt: '2026-12-08T06:00:00Z', updatedAt: '2026-12-08T06:01:00Z', ...overrides });
const record = (event, data) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
const stream = text => new ReadableStream({ start(controller) { controller.enqueue(new TextEncoder().encode(text)); controller.close(); } });

test('graph generation isolates its saved answer from unsent draft, selected nodes, attachments and web settings', () => {
  const composer = {
    draft: '尚未发送的新研究问题', mode: 'extract', searchMode: 'on', attachmentIds: ['new-private-file'],
    board: { id: 'board-a', title: '研究主题', question: '另一个问题', nodes: [{ id: 'unrelated-node', text: '未选择的草稿信息' }] },
  };
  const before = structuredClone(composer);
  const payload = graphRequest({ ...composer, sourceTurnId: 'source-turn', requestId: 'graph-turn' });
  assert.deepEqual(payload, {
    boardId: 'board-a', requestId: 'graph-turn', prompt: GRAPH_PROMPT, mode: 'graph', searchMode: 'off', sourceTurnId: 'source-turn',
    context: { title: '研究主题', question: '', nodes: [] },
  });
  assert.deepEqual(composer, before);
  assert.ok(!JSON.stringify(payload).includes('new-private-file'));
  assert.throws(() => graphRequest({ board: composer.board, requestId: 'graph-turn' }), /已经完成/);
});

test('only a completed live result applies once; SSE replay after undo does not rebuild it', async () => {
  const gate = createGraphCompletionGate();
  const result = turn();
  let additions = 0;
  const onEvent = (event, data) => { if (gate.take({ event, turn: data.turn, request: request() })) additions += 1; };
  await readResearchEvents(stream(record('meta', { turn: { ...result, status: 'streaming', graph: undefined } }) + record('graph', { graph: result.graph }) + record('done', { turn: result })), onEvent);
  assert.equal(additions, 1);
  additions = 0; // The user undid the single graph transaction.
  await readResearchEvents(stream(record('meta', { turn: result, replay: true }) + record('graph', { graph: result.graph }) + record('done', { turn: result, replay: true })), onEvent);
  assert.equal(additions, 0);
  assert.deepEqual(savedGraphForSource([result], 'board-a', 'source-turn'), result.graph, 'the saved result remains available for an explicit Add');
});

test('a full sectioned graph survives the live completion and history gates without truncation', async () => {
  const expanded = {
    ...graph(),
    sections: Array.from({ length: 6 }, (_, index) => ({ id: `section${index}`, title: `论证 ${index + 1}` })),
    nodes: Array.from({ length: 24 }, (_, index) => ({ ...graph().nodes[0], id: `node${index}`, claim: `独立命题 ${index + 1}`, sectionId: `section${Math.floor(index / 4)}` })),
    edges: Array.from({ length: 40 }, (_, index) => ({ ...graph().edges[0], source: `node${index % 24}`, target: `node${(index % 24 + Math.floor(index / 24) + 1) % 24}` })),
  };
  const saved = turn({ graph: expanded });
  const gate = createGraphCompletionGate();
  let applied;
  await readResearchEvents(stream(record('done', { turn: saved })), (event, data) => { applied = gate.take({ event, turn: data.turn, request: request() }); });
  assert.deepEqual(applied, expanded);
  assert.deepEqual(savedGraphForSource([saved], 'board-a', 'source-turn'), expanded);
  assert.equal(completedGraph(turn({ graph: { ...expanded, nodes: [...expanded.nodes, expanded.nodes[0]] } })), null);
  assert.equal(completedGraph(turn({ graph: { ...expanded, edges: [...expanded.edges, expanded.edges[0]] } })), null);
});

test('stopped, incomplete, mismatched and history results cannot trigger an automatic canvas mutation', () => {
  const gate = createGraphCompletionGate();
  const result = turn();
  const take = (changed = {}) => gate.take({ event: 'done', turn: result, request: request(), ...changed });
  for (const status of ['streaming', 'uncertain', 'error', 'interrupted']) assert.equal(take({ turn: turn({ status }) }), null);
  assert.equal(take({ aborted: true }), null);
  assert.equal(take({ event: 'history' }), null);
  assert.equal(take({ turn: turn({ boardId: 'board-b' }) }), null);
  assert.equal(take({ turn: turn({ id: 'another-request' }) }), null);
  assert.equal(take({ turn: turn({ sourceTurnId: 'another-source' }) }), null);
  assert.equal(take({ turn: turn({ graph: { ...graph(), sourceTurnId: 'another-source' } }) }), null);
  assert.equal(take({ turn: turn({ graph: { ...graph(), nodes: [] } }) }), null);
  assert.deepEqual(take(), result.graph, 'unusable observations do not consume the valid completion');
  assert.equal(take(), null);
});

test('history reconciliation preserves an in-flight graph and keeps its completed version authoritative', () => {
  const received = turn({ status: 'streaming' });
  const stale = { ...received, graph: undefined, sourceTurnId: undefined, answer: '', updatedAt: '2026-12-08T06:00:30Z' };
  const merged = mergeResearchTurns([stale], [received], received.id)[0];
  assert.deepEqual(merged.graph, received.graph);
  assert.equal(merged.sourceTurnId, 'source-turn');
  assert.equal(completedGraph(merged), null);
  const finished = turn();
  assert.deepEqual(mergeResearchTurns([stale], [finished], null), [finished]);
  assert.deepEqual(mergeResearchTurns([finished], [{ ...received, status: 'uncertain' }], null), [finished]);
  assert.equal(savedGraphForSource([finished], 'board-b', 'source-turn'), null);
  assert.equal(savedGraphForSource([finished], 'board-a', 'other-source'), null);
});

test('an uncertain graph offers recovery before regeneration, while thin or unfinished answers are not eligible', () => {
  const source = { id: 'source-turn', boardId: 'board-a', status: 'completed', mode: 'discuss', answer: '已有证据支持的判断。' };
  assert.equal(canGenerateGraph(source), true);
  assert.equal(canGenerateGraph({ ...source, status: 'interrupted' }), false);
  assert.equal(canGenerateGraph({ ...source, answer: '  ', candidates: [] }), false);
  assert.equal(canGenerateGraph({ ...source, answer: '', candidates: [{ claim: '已提炼出的核心判断。' }] }), true);
  assert.equal(canGenerateGraph({ ...source, answer: '', candidates: [{ claim: 12 }] }), false);
  assert.equal(canGenerateGraph(turn()), false);
  const pending = turn({ status: 'uncertain', graph: undefined });
  assert.equal(savedGraphForSource([source, pending], 'board-a', source.id), null);
  assert.strictEqual(unresolvedGraphForSource([source, pending], 'board-a', source.id), pending);
  assert.equal(unresolvedGraphForSource([source, pending], 'board-b', source.id), null);
  assert.equal(unresolvedGraphForSource([source, pending, turn({ id: 'new-graph-turn', status: 'error', graph: undefined })], 'board-a', source.id), null);
  assert.equal(unresolvedGraphForSource([source, turn()], 'board-a', source.id), null);
});
