import test from 'node:test';
import assert from 'node:assert/strict';
import {
  emptyBoard, cleanBoard, absolutePosition, addCandidate, removeNodes, duplicateNodes,
  groupNodes, ungroupNodes, arrangeSelection, validateImport,
} from '../src/canvasState.js';

function card(id, x, y, options = {}) {
  const kind = options.kind ?? 'note';
  return {
    id, type: kind === 'frame' ? 'frame' : 'research',
    position: { x, y }, style: { width: kind === 'frame' ? 700 : 300, height: kind === 'frame' ? 500 : 180 },
    data: { kind, text: `人工内容 · ${id}`, evidence: `原始证据 · ${id}`, sourceTitle: '测试来源', sourceUrl: 'https://example.com/source', scope: '具体条件' },
    ...(options.parentId ? { parentId: options.parentId } : {}),
    ...(options.selected ? { selected: true } : {}),
  };
}

function nestedBoard({ unordered = false } = {}) {
  const outer = card('outer', 100, 200, { kind: 'frame' });
  const inner = card('inner', 40, 80, { kind: 'frame', parentId: 'outer' });
  const child = card('child', 25, 35, { parentId: 'inner' });
  const sibling = card('sibling', 380, 100, { parentId: 'outer' });
  const outside = card('outside', 1200, 50);
  return {
    ...emptyBoard('nested-test', '我的人工画布'),
    question: '核验空间操作会不会改变已有内容',
    nodes: unordered ? [child, sibling, inner, outside, outer] : [outer, inner, child, sibling, outside],
    edges: [
      { id: 'internal-edge', source: 'child', target: 'sibling', sourceHandle: 'right', targetHandle: 'left', label: '支撑' },
      { id: 'external-edge', source: 'child', target: 'outside', label: '对照' },
      { id: 'frame-edge', source: 'outer', target: 'outside', label: '区域说明' },
    ],
    viewport: { x: -180.25, y: 75.5, zoom: 0.72 },
  };
}

function find(board, id) { return board.nodes.find(node => node.id === id); }
function at(board, id) { return absolutePosition(find(board, id), board.nodes); }
function add(point, delta) { return { x: point.x + delta, y: point.y + delta }; }

test('group and ungroup preserve absolute positions, content and unrelated nodes', () => {
  const board = { ...emptyBoard('simple'), nodes: [card('a', 120, 80), card('b', 520, 230), card('unrelated', -400, 800)], edges: [] };
  const before = structuredClone(board);
  const grouped = groupNodes(board, ['a', 'b']);
  const frame = grouped.nodes.find(node => node.data.kind === 'frame');
  assert.ok(frame);
  for (const id of ['a', 'b']) {
    assert.deepEqual(at(grouped, id), at(before, id));
    assert.equal(find(grouped, id).parentId, frame.id);
    assert.deepEqual(find(grouped, id).data, find(before, id).data);
  }
  assert.deepEqual(at(grouped, 'unrelated'), at(before, 'unrelated'));
  const ungrouped = ungroupNodes(grouped, [frame.id]);
  assert.equal(ungrouped.nodes.length, before.nodes.length);
  for (const node of before.nodes) {
    assert.deepEqual(at(ungrouped, node.id), at(before, node.id));
    assert.equal(find(ungrouped, node.id).parentId, node.parentId);
    assert.deepEqual(find(ungrouped, node.id).data, node.data);
  }
  assert.deepEqual(board, before, 'grouping must not mutate its input');
});

test('grouping a selected ancestor and grandchild preserves the existing nested hierarchy', () => {
  const board = nestedBoard();
  const grouped = groupNodes(board, ['outer', 'child']);
  assert.equal(find(grouped, 'child').parentId, 'inner', 'a selected descendant already travels with its selected ancestor');
  assert.equal(find(grouped, 'inner').parentId, 'outer');
  for (const node of board.nodes) assert.deepEqual(at(grouped, node.id), at(board, node.id), node.id);
});

test('duplicating a nested frame includes all descendants independent of node order', () => {
  const board = nestedBoard({ unordered: true });
  const before = structuredClone(board);
  const duplicated = duplicateNodes(board, ['outer']);
  const originals = new Set(board.nodes.map(node => node.id));
  const copies = duplicated.nodes.filter(node => !originals.has(node.id));
  assert.equal(copies.length, 4, 'outer, inner, child and sibling should all be copied');
  const copyOf = id => copies.find(node => node.data.text === find(board, id).data.text);
  for (const id of ['outer', 'inner', 'child', 'sibling']) {
    const copy = copyOf(id);
    assert.ok(copy, `missing descendant: ${id}`);
    assert.deepEqual(absolutePosition(copy, duplicated.nodes), add(at(board, id), 48), id);
    assert.deepEqual(copy.data, find(board, id).data);
  }
  assert.equal(copyOf('inner').parentId, copyOf('outer').id);
  assert.equal(copyOf('child').parentId, copyOf('inner').id);
  assert.equal(copyOf('sibling').parentId, copyOf('outer').id);
  const copiedEdges = duplicated.edges.filter(edge => !board.edges.some(original => original.id === edge.id));
  assert.equal(copiedEdges.length, 1, 'only edges fully inside the copied subtree should be duplicated');
  assert.equal(copiedEdges[0].source, copyOf('child').id);
  assert.equal(copiedEdges[0].target, copyOf('sibling').id);
  assert.equal(copiedEdges[0].sourceHandle, 'right');
  assert.equal(copiedEdges[0].targetHandle, 'left');
  for (const node of board.nodes) assert.deepEqual(at(duplicated, node.id), at(board, node.id));
  assert.deepEqual(board, before, 'duplication must not mutate its input');
});

test('deleting a frame releases its contents without deleting children or moving their world positions', () => {
  const board = nestedBoard();
  for (const ids of [['outer'], ['inner'], ['outer', 'inner']]) {
    const result = removeNodes(board, ids);
    assert.equal(result.nodes.length, board.nodes.length - ids.length);
    for (const node of board.nodes.filter(node => !ids.includes(node.id))) {
      assert.deepEqual(at(result, node.id), at(board, node.id), `${ids.join(',')} must preserve ${node.id}`);
      assert.deepEqual(find(result, node.id).data, node.data);
    }
    assert.ok(result.edges.every(edge => !ids.includes(edge.source) && !ids.includes(edge.target)));
    assert.ok(result.edges.some(edge => edge.id === 'internal-edge'), 'children retain their own relationships');
  }
});

test('accepting an AI candidate preserves all manual text, geometry, groups and relationships', () => {
  const board = nestedBoard();
  find(board, 'child').selected = true;
  const before = structuredClone(board);
  const result = addCandidate(board, {
    claim: '新候选，只有确认收录才成为节点', kind: 'insight', evidence: '明确的新增材料',
    sourceTitle: '访谈节选', sourceUrl: 'https://example.com/new-source', scope: '仅适用于该访谈',
  });
  assert.equal(result.nodes.length, board.nodes.length + 1);
  for (const node of board.nodes) {
    const stored = find(result, node.id);
    assert.deepEqual(stored.data, node.data);
    assert.deepEqual(stored.position, node.position);
    assert.deepEqual(stored.style, node.style);
    assert.equal(stored.parentId, node.parentId);
  }
  assert.deepEqual(result.edges, board.edges);
  assert.deepEqual(result.viewport, board.viewport);
  const accepted = result.nodes.find(node => !board.nodes.some(original => original.id === node.id));
  assert.equal(accepted.data.text, '新候选，只有确认收录才成为节点');
  assert.equal(accepted.data.evidence, '明确的新增材料');
  assert.equal(accepted.data.sourceUrl, 'https://example.com/new-source');
  assert.deepEqual(board, before, 'candidate acceptance must not mutate manual content');
});

test('arranging selected nodes leaves unrelated nodes, text and viewport intact', () => {
  const board = nestedBoard();
  const before = structuredClone(board);
  const result = arrangeSelection(board, ['child', 'outside']);
  for (const id of ['outer', 'inner', 'sibling']) {
    assert.deepEqual(find(result, id), find(before, id), `unselected node changed: ${id}`);
  }
  for (const id of ['child', 'outside']) {
    assert.deepEqual(find(result, id).data, find(before, id).data);
    assert.equal(find(result, id).parentId, find(before, id).parentId);
  }
  assert.deepEqual(result.edges, board.edges);
  assert.deepEqual(result.viewport, board.viewport);
  assert.deepEqual(board, before);
});

test('arranging an ancestor selection does not move a selected grandchild twice', () => {
  const board = nestedBoard();
  const result = arrangeSelection(board, ['outer', 'child', 'outside']);
  assert.deepEqual(find(result, 'child').position, find(board, 'child').position,
    'a descendant of a selected frame should keep its local position');
  assert.deepEqual(find(result, 'inner').position, find(board, 'inner').position);
  assert.equal(find(result, 'child').parentId, 'inner');
});

test('cleanBoard strips temporary UI state while preserving actual geometry and edge handles', () => {
  const board = nestedBoard();
  const child = find(board, 'child');
  child.width = 437.5;
  child.height = 257.25;
  child.selected = true;
  child.dragging = true;
  child.measured = { width: 420, height: 250 };
  const cleaned = cleanBoard(board);
  assert.deepEqual(find(cleaned, 'child').style, { width: 437.5, height: 257.25 });
  assert.deepEqual(find(cleaned, 'child').position, child.position);
  assert.equal(find(cleaned, 'child').parentId, 'inner');
  for (const transient of ['selected', 'dragging', 'measured']) assert.equal(Object.hasOwn(find(cleaned, 'child'), transient), false);
  assert.deepEqual(cleaned.edges, board.edges);
  assert.deepEqual(cleaned.viewport, board.viewport);
  assert.deepEqual(JSON.parse(JSON.stringify(cleaned)), cleaned);
});

test('JSON export and import preserve node contents, coordinates, grouping and connection handles', () => {
  const board = nestedBoard();
  const exported = cleanBoard(board);
  const imported = validateImport(JSON.parse(JSON.stringify(exported)));
  for (const node of exported.nodes) {
    const restored = find(imported, node.id);
    assert.ok(restored);
    assert.deepEqual(restored.data, node.data);
    assert.deepEqual(restored.style, node.style);
    assert.deepEqual(restored.position, node.position);
    assert.equal(restored.parentId, node.parentId);
  }
  assert.deepEqual(imported.viewport, exported.viewport);
  const normalizedEdges = edges => edges.map(({ id, ...rest }) => rest);
  assert.deepEqual(normalizedEdges(imported.edges), normalizedEdges(exported.edges));
});

test('JSON roundtrip does not silently reset large resized frame geometry', () => {
  const board = nestedBoard();
  find(board, 'outer').style = { width: 4800, height: 4400 };
  const imported = validateImport(JSON.parse(JSON.stringify(cleanBoard(board))));
  assert.deepEqual(find(imported, 'outer').style, find(board, 'outer').style);
  assert.deepEqual(at(imported, 'child'), at(board, 'child'));
});

test('import orders every nested parent before its children for canvas rendering', () => {
  const imported = validateImport(JSON.parse(JSON.stringify(cleanBoard(nestedBoard({ unordered: true })))));
  for (const node of imported.nodes) {
    if (node.parentId) {
      assert.ok(imported.nodes.indexOf(find(imported, node.parentId)) < imported.nodes.indexOf(node), `parent must precede ${node.id}`);
    }
  }
});
