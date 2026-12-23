import test from 'node:test';
import assert from 'node:assert/strict';
import { graphEdgePresentation } from '../src/graphReading.js';

function fixture(direction = 'vertical', label = '对比') {
  return {
    nodes: [
      { id: 'root', position: { x: 900, y: -400 }, data: { kind: 'frame', sourceGraphId: 'g', layoutDirection: direction } },
      { id: 'section', parentId: 'root', position: { x: 100, y: 200 }, data: { kind: 'frame', sourceGraphId: 'g', sourceGraphSectionId: 's' } },
      { id: 'source', parentId: 'section', position: { x: 248, y: 374 }, style: { width: 328, height: 168 }, data: { kind: 'insight', sourceGraphId: 'g', sourceGraphSectionId: 's' } },
      { id: 'target', parentId: 'section', position: { x: 456, y: 90 }, style: { width: 328, height: 168 }, data: { kind: 'insight', sourceGraphId: 'g', sourceGraphSectionId: 's' } },
    ],
    edges: [{ id: 'relation', source: 'source', target: 'target', label, data: { sourceGraphId: 'g', mechanism: '两种收益归属存在差异', basis: 'stated', reason: '虚构几何测试依据' } }],
  };
}

test('a backward comparison uses the facing gap without a causal arrow or changing saved semantics', () => {
  const board = fixture(), before = structuredClone(board);
  const [edge] = graphEdgePresentation(board, { showAll: true });
  assert.equal(edge.sourceHandle, 'logic-source-top');
  assert.equal(edge.targetHandle, 'logic-target-bottom');
  assert.equal(edge.markerEnd, undefined);
  assert.equal(edge.label, `对比 · ${board.edges[0].data.mechanism}`);
  assert.deepEqual(edge.data, board.edges[0].data);
  assert.equal(edge.source, 'source'); assert.equal(edge.target, 'target');
  assert.deepEqual(board, before);

  board.edges[0].label = '制约';
  const [backwardCausal] = graphEdgePresentation(board, { showAll: true });
  assert.equal(backwardCausal.sourceHandle, 'logic-source-top');
  assert.equal(backwardCausal.targetHandle, 'logic-target-bottom');
  assert.equal(backwardCausal.markerEnd.type, 'arrowclosed', 'changing anchors does not erase causal direction');
});

test('same-level links follow actual nested positions while forward causal links keep default handles', () => {
  const board = fixture('vertical', '前提');
  board.nodes[2].position = { x: 40, y: 90 };
  board.nodes[3].position = { x: 456, y: 90 };
  let [edge] = graphEdgePresentation(board);
  assert.equal(edge.sourceHandle, 'logic-source-right');
  assert.equal(edge.targetHandle, 'logic-target-left');
  assert.equal(edge.markerEnd.type, 'arrowclosed');

  board.nodes[3].position = { x: 40, y: 374 };
  [edge] = graphEdgePresentation(board);
  assert.equal(edge.sourceHandle, undefined);
  assert.equal(edge.targetHandle, undefined);

  board.nodes[0].data.layoutDirection = 'horizontal';
  [edge] = graphEdgePresentation(board);
  assert.equal(edge.sourceHandle, 'logic-source-bottom');
  assert.equal(edge.targetHandle, 'logic-target-top');

  board.nodes.push({ id: 'other-section', parentId: 'root', position: { x: -400, y: 200 }, data: { kind: 'frame' } });
  board.nodes[3].parentId = 'other-section';
  board.nodes[3].position = { x: 40, y: 90 };
  [edge] = graphEdgePresentation(board);
  assert.equal(edge.sourceHandle, 'logic-source-left', 'absolute positions resolve different nested containers');
  assert.equal(edge.targetHandle, 'logic-target-right');
});

test('explicit user handles and manual links remain untouched and incomplete geometry keeps the default', () => {
  const board = fixture();
  for (const handles of [{ sourceHandle: 'my-output' }, { targetHandle: 'my-input' }, { sourceHandle: 'my-output', targetHandle: 'my-input' }]) {
    board.edges[0] = { ...fixture().edges[0], ...handles };
    const [edge] = graphEdgePresentation(board);
    assert.equal(edge.sourceHandle, handles.sourceHandle);
    assert.equal(edge.targetHandle, handles.targetHandle);
  }
  const manual = { id: 'manual', source: 'source', target: 'target', label: '对比' };
  board.edges = [manual];
  assert.strictEqual(graphEdgePresentation(board)[0], manual);
  board.edges = fixture().edges;
  delete board.nodes[2].style;
  const [edge] = graphEdgePresentation(board);
  assert.equal(edge.sourceHandle, undefined);
  assert.equal(edge.targetHandle, undefined);
});
