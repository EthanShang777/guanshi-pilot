import test from 'node:test';
import assert from 'node:assert/strict';
import { appendLogicGraph, relayoutLogicGraph, validateLogicGraph } from '../src/logicGraph.js';
import { absolutePosition, cleanBoard, emptyBoard, makeNode, ungroupNodes } from '../src/canvasState.js';
import { validateBoard } from '../core/store.js';

function fixture(count = 8) {
  return {
    id: 'adaptive-graph', sourceTurnId: 'adaptive-source', title: '研发能力与价值兑现',
    nodes: Array.from({ length: count }, (_, i) => ({ id: `n${i}`, kind: i % 2 ? 'note' : 'insight', claim: `完整论证${i}：实验数据形成持续反馈，但只有经过客户验证并保留相应权益，才能形成可兑现收入。`, headline: `节点${i}：客户验证制约价值兑现`, evidence: `证据${i}保留`, scope: '仅测试材料', sources: [] })),
    edges: Array.from({ length: count - 1 }, (_, i) => ({ source: `n${i}`, target: `n${i + 1}`, label: '前提', reason: '后一步依赖前一步通过。', basis: 'stated' })),
  };
}

function assertNoOverlap(nodes, all = nodes) {
  for (let i = 0; i < nodes.length; i++) for (let j = i + 1; j < nodes.length; j++) {
    const a = nodes[i], b = nodes[j], ap = absolutePosition(a, all), bp = absolutePosition(b, all);
    const overlaps = ap.x < bp.x + b.style.width && ap.x + a.style.width > bp.x && ap.y < bp.y + b.style.height && ap.y + a.style.height > bp.y;
    assert.equal(overlaps, false, `${a.id} and ${b.id} overlap`);
  }
}

test('a long dependency retains every stage and genuinely changes its reading axis', () => {
  const graph = fixture(10);
  for (const direction of ['horizontal', 'vertical']) {
    const result = appendLogicGraph(emptyBoard('axis-board'), graph, { x: 0, y: 0 }, { direction });
    const root = result.board.nodes[0], cards = result.board.nodes.slice(1);
    assert.equal(root.data.layoutDirection, direction);
    assert.equal(root.data.layoutMode, direction);
    const axis = direction === 'horizontal' ? 'x' : 'y', size = direction === 'horizontal' ? 'width' : 'height';
    for (let i = 1; i < cards.length; i++) assert.ok(cards[i].position[axis] > cards[i - 1].position[axis] + cards[i - 1].style[size]);
    assert.equal(new Set(cards.map(card => card.position[axis])).size, 10, 'semantic stages are not squeezed into three columns');
    assertNoOverlap(cards);
    assert.equal(result.board.edges.length, 9);
    validateBoard(cleanBoard(result.board));
  }
});

test('short visible claims retain the complete explanation and evidence without truncation', () => {
  const graph = fixture(3), original = structuredClone(graph);
  const result = appendLogicGraph(emptyBoard('wording-board'), graph);
  const cards = result.board.nodes.filter(node => node.type !== 'frame');
  cards.forEach((card, index) => {
    assert.equal(card.data.text, graph.nodes[index].headline);
    assert.equal(card.data.detail, graph.nodes[index].claim);
    assert.equal(card.data.evidence, graph.nodes[index].evidence);
    assert.equal(card.data.scope, graph.nodes[index].scope);
  });
  assert.equal(new Set(cards.map(node => node.style.width)).size, 1, 'facts and judgments have the same reading width');
  assert.deepEqual(graph, original);
  const invalid = fixture(); invalid.nodes[0].headline = '字'.repeat(73);
  assert.throws(() => validateLogicGraph(invalid));
});

test('auto direction responds to available reading space while comparisons and cycles stay valid', () => {
  const graph = fixture(6);
  graph.edges.push({ source: 'n5', target: 'n0', label: '反馈', reason: '结果回流形成下一轮输入', basis: 'stated' });
  const wide = appendLogicGraph(emptyBoard('wide'), graph, undefined, { direction: 'auto', viewport: { width: 1600, height: 500 } });
  const narrow = appendLogicGraph(emptyBoard('narrow'), graph, undefined, { direction: 'auto', viewport: { width: 500, height: 1400 } });
  assert.equal(wide.direction, 'horizontal');
  assert.equal(narrow.direction, 'vertical');
  assert.equal(wide.board.edges.length, graph.edges.length);
  graph.edges = graph.nodes.slice(1).map(node => ({ source: 'n0', target: node.id, label: '竞争', reason: '并列路线比较', basis: 'stated' }));
  for (const direction of ['horizontal', 'vertical']) {
    const result = appendLogicGraph(emptyBoard('parallel'), graph, undefined, { direction });
    assertNoOverlap(result.board.nodes.filter(node => node.type !== 'frame'));
    assert.equal(result.board.edges.length, graph.edges.length);
  }
});

test('reflow preserves user edits, details, nested groups, IDs and every relationship', () => {
  const graph = fixture(9);
  graph.sections = [{ id: 'market', title: '市场结构' }, { id: 'changes', title: '变化与兑现' }, { id: 'limits', title: '边界' }];
  graph.nodes.forEach((node, i) => { node.sectionId = graph.sections[Math.floor(i / 3)].id; });
  const base = emptyBoard('reflow-board'), outside = makeNode('note', { x: -700, y: -200 }, { text: '图外的手工研究保留位置' });
  base.nodes = [outside];
  const first = appendLogicGraph(base, graph, undefined, { direction: 'horizontal' });
  const board = cleanBoard(first.board);
  const card = board.nodes.find(node => node.type !== 'frame' && node.id !== outside.id);
  card.data.text = '用户改写后的结论'; card.data.detail = '用户补充的完整推导'; card.data.evidence = '用户核验过的证据';
  const sub = makeNode('frame', { x: 12, y: 12 }, { text: '用户手工分组' });
  sub.parentId = card.parentId; card.parentId = sub.id; board.nodes.push(sub);
  const before = structuredClone(board);
  const result = relayoutLogicGraph(board, graph.id, { direction: 'vertical' });
  assert.deepEqual(board, before, 'reflow is one immutable transaction for Undo');
  assert.deepEqual(result.board.edges, before.edges);
  assert.deepEqual(result.board.nodes.map(node => node.id), before.nodes.map(node => node.id));
  assert.deepEqual(result.board.nodes.find(node => node.id === outside.id), outside);
  assert.deepEqual(result.board.nodes.find(node => node.id === card.id).data, card.data);
  assert.equal(result.board.nodes.find(node => node.id === card.id).parentId, sub.id);
  assert.equal(result.board.nodes.find(node => node.id === sub.id).parentId, sub.parentId);
  for (const frame of result.board.nodes.filter(node => node.type === 'frame')) {
    const siblings = result.board.nodes.filter(node => node.parentId === frame.id);
    assertNoOverlap(siblings, result.board.nodes);
    for (const member of siblings) {
      assert.ok(member.position.x >= 0 && member.position.y >= 80);
      assert.ok(member.position.x + member.style.width <= frame.style.width);
      assert.ok(member.position.y + member.style.height <= frame.style.height);
    }
  }
  validateBoard(cleanBoard(result.board));
  const ungrouped = ungroupNodes(board, [first.frameId]);
  assert.throws(() => relayoutLogicGraph(ungrouped, graph.id), /解除整体分组/, 'does not recreate a group the user deliberately removed');
});
