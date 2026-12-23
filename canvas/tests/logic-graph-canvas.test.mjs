import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { appendLogicGraph, graphPresence, validateLogicGraph } from '../src/logicGraph.js';
import { absolutePosition, cleanBoard, emptyBoard, makeNode, nodeBounds, ungroupNodes, validateImport } from '../src/canvasState.js';
import { getBoard, saveBoard, validateBoard } from '../core/store.js';
import { createLocalDB } from './local-db.mjs';

function graphFixture() {
  const source = { id: 'attachment:fixture', title: '虚构研究访谈.pdf', url: 'https://studio.test/api/research/attachments/fixture/content' };
  return {
    id: 'research-graph-1', sourceTurnId: 'research-answer-1', title: '从付费试点到可重复增长',
    nodes: [
      { id: 'evidence', kind: 'source', claim: '12 家试点中 3 家付费，其中 2 家来自同一渠道。', evidence: '以下均为虚构验证数据：12 家试点，3 家付费，2 家来自同一渠道。', scope: '仅用于测试', sourceTitle: source.title, sourceUrl: source.url, sources: [source] },
      { id: 'claim', kind: 'insight', claim: '出现了付费信号，但独立获客能力仍未验证。', evidence: '付费样本少且渠道集中。', scope: '不能推断市场整体需求', sourceTitle: source.title, sourceUrl: source.url, sources: [source] },
      { id: 'retention', kind: 'question', claim: '到续费期后，不同渠道的客户会留下多少？', evidence: '还没有客户进入续费期。', scope: '有待后续观察', sourceTitle: source.title, sourceUrl: source.url, sources: [source] },
      { id: 'method', kind: 'method', claim: '将付费、渠道独立性与续费分别验证。', evidence: '三种证据回答不同问题。', scope: '适用于早期商业化判断', sourceTitle: source.title, sourceUrl: source.url, sources: [source] },
    ],
    edges: [
      { source: 'evidence', target: 'claim', label: '支持', reason: '试点付费与渠道集中同时存在。', basis: 'stated' },
      { source: 'claim', target: 'method', label: '前提', reason: '将需求信号和独立获客分开判断。', basis: 'inferred' },
      { source: 'retention', target: 'method', label: '验证', reason: '续费观察补足持续付费证据。', basis: 'inferred' },
    ],
  };
}

function existingBoard() {
  const frame = makeNode('frame', { x: -500, y: -150 }, { text: '人工整理的区域' }); frame.id = 'manual-frame'; frame.style = { width: 900, height: 450 };
  const first = makeNode('note', { x: 40, y: 90 }, { text: '不要覆盖我已经修改的内容。' }); first.id = 'manual-a'; first.parentId = frame.id;
  const second = makeNode('question', { x: 600, y: 250 }, { text: '这项判断有什么边界？' }); second.id = 'manual-b';
  return { ...emptyBoard('graph-board', '研究空间'), nodes: [frame, first, second], edges: [{ id: 'manual-edge', source: first.id, target: second.id, label: '我定义的关系' }], viewport: { x: 52, y: 70, zoom: .75 } };
}

test('graph append keeps every manual detail and places one editable group in free space', () => {
  const board = existingBoard(), before = structuredClone(board), graph = graphFixture();
  const result = appendLogicGraph(board, graph);
  assert.equal(result.added, true);
  assert.equal(result.board.nodes.length, board.nodes.length + graph.nodes.length + 1);
  assert.equal(result.board.edges.length, board.edges.length + graph.edges.length);
  for (const old of board.nodes) assert.deepEqual(result.board.nodes.find(node => node.id === old.id), old);
  assert.deepEqual(result.board.edges[0], board.edges[0]);
  assert.deepEqual(result.board.viewport, board.viewport);
  assert.deepEqual(board, before);
  const frame = result.board.nodes.find(node => node.id === result.frameId);
  const oldBounds = nodeBounds(board.nodes);
  assert.ok(frame.position.x > oldBounds.x + oldBounds.width);
  for (const node of result.board.nodes.filter(node => node.data.sourceGraphId && node.type !== 'frame')) {
    assert.equal(node.parentId, frame.id);
    assert.equal(node.data.sourceGraphTurnId, graph.sourceTurnId);
    assert.ok(node.data.sources.length);
  }
});

test('graph metadata and private original links survive actual save, database reopen and export/import', async () => {
  const directory = mkdtempSync(join(tmpdir(), 'knowhow-graph-'));
  const filename = join(directory, 'board.sqlite');
  let db = createLocalDB({ filename });
  try {
    const graph = graphFixture(), board = cleanBoard(appendLogicGraph(existingBoard(), graph).board);
    const stored = await saveBoard(db, 'graph-owner', { board, expectedRevision: 0, mutationId: 'graph-save-1' });
    db.close(); db = createLocalDB({ filename });
    const restored = await getBoard(db, 'graph-owner', board.id);
    assert.equal(restored.revision, stored.revision);
    assert.deepEqual(restored.nodes, board.nodes);
    assert.deepEqual(restored.edges, board.edges);
    const imported = validateImport(JSON.parse(JSON.stringify({ board: cleanBoard(restored) })));
    assert.deepEqual(imported.nodes.map(node => node.data), restored.nodes.map(node => ({ evidence: '', sourceTitle: '', sourceUrl: '', scope: '', ...node.data })));
    assert.deepEqual(imported.edges.map(({ id, ...rest }) => rest), restored.edges.map(({ id, ...rest }) => rest));
    assert.equal(graphPresence(imported, graph).present, true);
    validateBoard(cleanBoard(imported));
  } finally { db.close(); rmSync(directory, { recursive: true, force: true }); }
});

test('replayed graph never duplicates or overwrites edits, even after ungrouping', () => {
  const graph = graphFixture(), result = appendLogicGraph(existingBoard(), graph);
  let board = ungroupNodes(result.board, [result.frameId]);
  const edited = board.nodes.find(node => node.data.sourceGraphId);
  edited.data.text = '我改写后的判断'; edited.position = { x: 999, y: -300 };
  const replay = appendLogicGraph(board, graph);
  assert.equal(replay.board, board);
  assert.equal(replay.added, false);
  assert.equal(graphPresence(board, graph).frameId, null);
  assert.equal(replay.board.nodes.find(node => node.id === edited.id).data.text, '我改写后的判断');
});

test('layered layout supports long Chinese claims, disconnected nodes and feedback without overlaps', () => {
  for (const structure of ['chain', 'cycle', 'disconnected', 'multiline']) {
    const graph = { id: 'layout-graph', sourceTurnId: 'layout-answer', title: '布局验证', nodes: Array.from({ length: 9 }, (_, index) => ({ id: `n${index}`, kind: index % 3 === 0 ? 'insight' : 'method', claim: '验证材料中的关键条件与可重复使用的方法。'.repeat(index % 4 + 1), evidence: '', scope: '', sources: [] })), edges: [] };
    if (structure !== 'disconnected') graph.edges = graph.nodes.slice(1).map((node, index) => ({ source: `n${index}`, target: node.id, label: '前提', reason: '布局测试', basis: 'stated' }));
    if (structure === 'cycle') graph.edges.push({ source: 'n8', target: 'n0', label: '反馈', reason: '布局测试', basis: 'inferred' });
    if (structure === 'multiline') { graph.nodes.forEach(node => { node.claim = '字\n'.repeat(89) + '字'; }); graph.edges = graph.nodes.slice(1).map(node => ({ source: 'n0', target: node.id, label: '支持', reason: '布局测试', basis: 'stated' })); }
    const first = appendLogicGraph(emptyBoard('layout-board'), graph), second = appendLogicGraph(emptyBoard('layout-board'), graph);
    const frame = first.board.nodes[0], cards = first.board.nodes.slice(1);
    assert.deepEqual(cards.map(node => node.position), second.board.nodes.slice(1).map(node => node.position));
    for (const card of cards) {
      assert.ok(card.position.x >= 0 && card.position.y >= 80);
      assert.ok(card.position.x + card.style.width <= frame.style.width);
      assert.ok(card.position.y + card.style.height <= frame.style.height);
      for (const other of cards.filter(node => node.id !== card.id)) {
        const overlaps = card.position.x < other.position.x + other.style.width && card.position.x + card.style.width > other.position.x && card.position.y < other.position.y + other.style.height && card.position.y + card.style.height > other.position.y;
        assert.equal(overlaps, false, `${structure}: cards overlap`);
      }
    }
    validateBoard(cleanBoard(first.board));
  }
});

test('invalid graphs are rejected atomically and empty graphs never mutate a board', () => {
  const board = existingBoard(), before = structuredClone(board);
  for (const mutate of [
    graph => graph.nodes.push(graph.nodes[0]),
    graph => graph.edges.push({ ...graph.edges[0] }),
    graph => { graph.edges[0].target = 'missing'; },
    graph => { graph.edges[0].target = graph.edges[0].source; },
    graph => { graph.edges[0].basis = 'verified'; },
    graph => { graph.nodes[0].sourceUrl = 'javascript:alert(1)'; },
    graph => { graph.nodes[0].claim = '字'.repeat(181); },
  ]) {
    const graph = graphFixture(); mutate(graph);
    assert.throws(() => appendLogicGraph(board, graph));
    assert.deepEqual(board, before);
  }
  const empty = { ...graphFixture(), nodes: [], edges: [] };
  assert.equal(appendLogicGraph(board, empty).board, board);
});

test('board validation rejects unsafe or oversized generated relationship metadata', () => {
  const original = cleanBoard(appendLogicGraph(existingBoard(), graphFixture()).board);
  for (const change of [
    edge => { edge.data.basis = 'proven'; },
    edge => { edge.data.reason = '字'.repeat(801); },
    edge => { edge.data.sourceGraphId = 'bad id'; },
    edge => { edge.data.extra = 'unsupported'; },
  ]) {
    const board = structuredClone(original); change(board.edges[1]);
    assert.throws(() => validateBoard(board));
    assert.throws(() => validateImport(board));
  }
  const nearLimit = { ...existingBoard(), nodes: Array.from({ length: 998 }, (_, index) => ({ ...makeNode('note'), id: `existing-${index}` })), edges: [] };
  assert.throws(() => appendLogicGraph(nearLimit, graphFixture()), /空间/);
  assert.equal(nearLimit.nodes.length, 998);
  assert.equal(validateLogicGraph(graphFixture()).nodes.length, 4);
});

function sectionedGraphFixture() {
  const source = graphFixture().nodes[0].sources[0];
  return {
    id: 'research-graph-sectioned', sourceTurnId: 'research-answer-sectioned', title: '六组论证形成完整的行业判断',
    sections: Array.from({ length: 6 }, (_, index) => ({ id: `section${index + 1}`, title: ['机会出现的条件', '价值获取的机制', '验证责任与风险', '真实数据闭环', '产业导入的约束', '价值兑现的路径'][index] })),
    nodes: Array.from({ length: 24 }, (_, index) => ({
      id: `n${index}`, sectionId: `section${Math.floor(index / 4) + 1}`, kind: index % 3 === 0 ? 'insight' : index % 3 === 1 ? 'source' : 'method',
      claim: `论证节点 ${index + 1}：` + '原材料中的条件与机制需要同时保留。'.repeat(index % 3 + 1),
      evidence: '这是验证分区布局、完整保存和来源传递的虚构材料。', scope: '仅布局验证。',
      sourceTitle: source.title, sourceUrl: source.url, sources: [source],
    })),
    edges: [
      ...Array.from({ length: 23 }, (_, index) => ({ source: `n${index}`, target: `n${index + 1}`, label: '前提', reason: '仅测试跨区连线的完整传递。', basis: 'stated' })),
      ...Array.from({ length: 17 }, (_, index) => ({ source: `n${index}`, target: `n${index + 2}`, label: '支持', reason: '仅测试同区和跨区关系的完整传递。', basis: 'inferred' })),
    ],
  };
}

function overlaps(first, second, nodes) {
  const a = absolutePosition(first, nodes), b = absolutePosition(second, nodes);
  return a.x < b.x + second.style.width && a.x + first.style.width > b.x && a.y < b.y + second.style.height && a.y + first.style.height > b.y;
}

test('twenty-four points form six independently readable nested sections while preserving every cross-section edge', () => {
  const original = existingBoard(), snapshot = structuredClone(original), graph = sectionedGraphFixture();
  const result = appendLogicGraph(original, graph);
  const added = result.board.nodes.slice(original.nodes.length), root = added[0];
  const sections = added.filter(node => node.type === 'frame' && node.data.sourceGraphSectionId);
  const cards = added.filter(node => node.type !== 'frame');
  assert.equal(added.length, 31);
  assert.equal(cards.length, 24);
  assert.equal(sections.length, 6);
  assert.equal(root.id, result.frameId);
  assert.equal(root.data.sourceGraphSectionId, undefined);
  assert.equal(result.board.edges.length, original.edges.length + 40);
  assert.deepEqual(original, snapshot, 'append is one immutable board mutation for the caller undo transaction');
  assert.deepEqual(result.board.nodes.slice(0, original.nodes.length), original.nodes);
  assert.deepEqual(result.board.viewport, original.viewport);
  assert.equal(graphPresence(result.board, graph).frameId, root.id);
  for (const [index, section] of sections.entries()) {
    assert.equal(section.parentId, root.id);
    assert.equal(section.data.sourceGraphSectionId, graph.sections[index].id);
    assert.equal(section.data.text, graph.sections[index].title);
    assert.ok(section.position.x >= 40 && section.position.y >= 90);
    assert.ok(section.position.x + section.style.width <= root.style.width);
    assert.ok(section.position.y + section.style.height <= root.style.height);
    assert.ok(section.style.width <= 2200, 'four full dependency stages remain one bounded reading region');
    assert.ok(section.style.height < 2000);
    const members = cards.filter(card => card.parentId === section.id);
    assert.equal(members.length, 4);
    for (const card of members) {
      assert.equal(card.data.sourceGraphSectionId, section.data.sourceGraphSectionId);
      assert.equal(card.data.sourceGraphId, graph.id);
      assert.equal(card.data.sourceGraphTurnId, graph.sourceTurnId);
      assert.equal(card.data.sources[0].id, graph.nodes[0].sources[0].id);
      assert.ok(card.position.x >= 0 && card.position.y >= 90);
      assert.ok(card.position.x + card.style.width <= section.style.width);
      assert.ok(card.position.y + card.style.height <= section.style.height);
    }
    for (const other of sections.filter(item => item.id !== section.id)) assert.equal(overlaps(section, other, result.board.nodes), false, 'section frames never overlap');
  }
  for (const card of cards) for (const other of cards.filter(item => item.id !== card.id)) assert.equal(overlaps(card, other, result.board.nodes), false, 'all cards, including across sections, remain separate');
  const axis = root.data.layoutDirection === 'horizontal' ? 'x' : 'y';
  const size = root.data.layoutDirection === 'horizontal' ? 'width' : 'height';
  for (let index = 1; index < sections.length; index++) assert.ok(sections[index].position[axis] > sections[index - 1].position[axis] + sections[index - 1].style[size], 'cross-section dependency order remains visible');
  const crossSectionEdges = result.board.edges.slice(original.edges.length).filter(edge => {
    const first = cards.find(card => card.id === edge.source), second = cards.find(card => card.id === edge.target);
    return first.data.sourceGraphSectionId !== second.data.sourceGraphSectionId;
  });
  assert.ok(crossSectionEdges.length >= 5);
  assert.ok(root.style.width <= 20000 && root.style.height <= 20000);
  validateBoard(cleanBoard(result.board));
});

test('section membership and nested relative positions survive database save/reopen and JSON import', async () => {
  const directory = mkdtempSync(join(tmpdir(), 'knowhow-sectioned-'));
  const filename = join(directory, 'sectioned.sqlite');
  let db = createLocalDB({ filename });
  try {
    const graph = sectionedGraphFixture(), applied = appendLogicGraph(existingBoard(), graph), board = cleanBoard(applied.board);
    await saveBoard(db, 'graph-owner', { board, expectedRevision: 0, mutationId: 'save-sectioned' });
    db.close(); db = createLocalDB({ filename });
    const restored = await getBoard(db, 'graph-owner', board.id);
    assert.deepEqual(restored.nodes, board.nodes);
    assert.deepEqual(restored.edges, board.edges);
    const imported = validateImport(JSON.parse(JSON.stringify({ board: restored })));
    for (const node of restored.nodes.filter(item => item.data.sourceGraphSectionId)) {
      const copy = imported.nodes.find(item => item.id === node.id);
      assert.equal(copy.data.sourceGraphSectionId, node.data.sourceGraphSectionId);
      assert.equal(copy.parentId, node.parentId);
      assert.deepEqual(copy.position, node.position);
      assert.deepEqual(absolutePosition(copy, imported.nodes), absolutePosition(node, restored.nodes));
    }
    assert.equal(graphPresence(imported, graph).frameId, applied.frameId);
    assert.equal(appendLogicGraph(imported, graph).added, false);
    validateBoard(cleanBoard(imported));
  } finally { db.close(); rmSync(directory, { recursive: true, force: true }); }
});

test('edited and ungrouped sectioned maps keep identity without confusing a section for the root', () => {
  const graph = sectionedGraphFixture(), result = appendLogicGraph(existingBoard(), graph);
  const originalCard = result.board.nodes.find(node => node.type !== 'frame' && node.data.sourceGraphId === graph.id);
  let board = ungroupNodes(result.board, [result.frameId]);
  const card = board.nodes.find(node => node.id === originalCard.id);
  card.data.text = '我已经重写了这条论证';
  const sectionFrame = board.nodes.find(node => node.id === card.parentId);
  sectionFrame.data.text = '自定义论证分区';
  assert.equal(graphPresence(board, graph).frameId, null, 'an orphan section does not become the graph root');
  assert.equal(appendLogicGraph(board, graph).board, board);
  board = ungroupNodes(board, [sectionFrame.id]);
  assert.equal(board.nodes.find(node => node.id === card.id).data.sourceGraphSectionId, 'section1');
  assert.equal(board.nodes.find(node => node.id === card.id).data.text, '我已经重写了这条论证');
  assert.equal(appendLogicGraph(board, graph).added, false);
  validateBoard(cleanBoard(board));
});

test('section metadata, enlarged bounds and node budgets are validated before changing the board', () => {
  const board = existingBoard(), before = structuredClone(board);
  for (const change of [
    graph => { graph.sections[0].id = 'bad id'; },
    graph => { graph.sections[1].id = graph.sections[0].id; },
    graph => { graph.sections[0].title = '长'.repeat(61); },
    graph => { graph.nodes[0].sectionId = 'missing'; },
    graph => { delete graph.nodes[0].sectionId; },
    graph => { graph.nodes = graph.nodes.filter(node => node.sectionId !== 'section6'); graph.edges = []; },
    graph => { graph.sections.push({ id: 'seventh', title: '额外分区' }); },
    graph => { graph.nodes.push(...Array.from({ length: 41 }, (_, index) => ({ ...graph.nodes[0], id: `n${24 + index}` }))); },
    graph => {
      graph.edges = [];
      for (let source = 0; source < 24 && graph.edges.length < 97; source++) {
        for (let target = source + 1; target < 24 && graph.edges.length < 97; target++) {
          graph.edges.push({ source: `n${source}`, target: `n${target}`, label: '支持', reason: '测试容量的独立关系', basis: 'inferred' });
        }
      }
      assert.equal(new Set(graph.edges.map(edge => `${edge.source}:${edge.target}`)).size, 97);
    },
  ]) {
    const graph = sectionedGraphFixture(); change(graph);
    assert.throws(() => appendLogicGraph(board, graph));
    assert.deepEqual(board, before);
  }
  const generated = cleanBoard(appendLogicGraph(board, sectionedGraphFixture()).board);
  for (const value of ['bad id', null, 'x'.repeat(129)]) {
    const invalid = structuredClone(generated);
    invalid.nodes.find(node => node.data.sourceGraphSectionId).data.sourceGraphSectionId = value;
    assert.throws(() => validateBoard(invalid));
    assert.throws(() => validateImport(invalid));
  }
  const crowded = { ...emptyBoard('crowded'), nodes: Array.from({ length: 970 }, (_, index) => ({ ...makeNode('note'), id: `existing-${index}` })) };
  assert.throws(() => appendLogicGraph(crowded, sectionedGraphFixture()), /空间/, 'the budget counts all six section frames plus the root');
  assert.equal(crowded.nodes.length, 970);
  assert.throws(() => appendLogicGraph(emptyBoard('far-away'), sectionedGraphFixture(), { x: 9999999, y: 0 }), /原点/);
});
