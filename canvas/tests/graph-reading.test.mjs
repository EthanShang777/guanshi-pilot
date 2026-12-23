import test from 'node:test';
import assert from 'node:assert/strict';
import { graphDirection, readingSelection, graphEdgePresentation, activeGraphFrame, graphOverviewModel, graphReadingViewport } from '../src/graphReading.js';

const board = {
  nodes: [
    { id: 'root', data: { kind: 'frame', sourceGraphId: 'g', layoutDirection: 'vertical' } },
    { id: 'sectionA', parentId: 'root', data: { kind: 'frame', sourceGraphId: 'g', sourceGraphSectionId: 'a' } },
    { id: 'a', parentId: 'sectionA', data: { kind: 'note', sourceGraphId: 'g', sourceGraphSectionId: 'a' } },
    { id: 'b', parentId: 'sectionA', data: { kind: 'note', sourceGraphId: 'g', sourceGraphSectionId: 'a' } },
    { id: 'c', parentId: 'root', data: { kind: 'note', sourceGraphId: 'g', sourceGraphSectionId: 'b' } },
    { id: 'manual', data: { kind: 'note' } },
  ],
  edges: [
    { id: 'ab', source: 'a', target: 'b', label: '支持', data: { sourceGraphId: 'g', basis: 'stated', reason: '证据支持' } },
    { id: 'bc', source: 'b', target: 'c', label: '竞争', data: { sourceGraphId: 'g', basis: 'inferred', reason: '竞争条件' } },
    { id: 'manual-edge', source: 'manual', target: 'a', label: '启发' },
  ],
};

test('reading a section includes its descendants and inherits actual layout direction', () => {
  assert.deepEqual([...readingSelection(board.nodes, ['sectionA'])].sort(), ['a', 'b']);
  assert.equal(graphDirection(board.nodes[2], board.nodes), 'vertical');
  assert.equal(graphDirection(board.nodes[5], board.nodes), 'horizontal');
  assert.equal(activeGraphFrame(board, ['a']).id, 'root');
});

test('quiet cross-section links reveal on card focus without deleting or mutating any relationship', () => {
  const snapshot = structuredClone(board);
  const quiet = graphEdgePresentation(board);
  assert.equal(quiet.length, board.edges.length);
  assert.equal(quiet[1].label, undefined);
  assert.ok(quiet[1].style.opacity < quiet[0].style.opacity);
  const focused = graphEdgePresentation(board, { selectedIds: ['b'] });
  assert.equal(focused[1].label, '竞争');
  assert.equal(focused[1].style.opacity, 1);
  assert.equal(focused[1].markerEnd, undefined, 'competition has no causal arrow');
  assert.equal(focused[1].data.reason, '竞争条件');
  assert.strictEqual(focused[2], board.edges[2], 'manual links retain their exact presentation');
  assert.equal(graphEdgePresentation(board, { showAll: true })[1].label, '竞争');
  assert.deepEqual(board, snapshot);
});

test('section and manual-group reading highlights internal relations while external links stay quiet', () => {
  const map = {
    ...board,
    edges: [...board.edges, { id: 'ac', source: 'a', target: 'c', label: '制约', data: { sourceGraphId: 'g', basis: 'stated' } }],
  };
  const grouped = { ...map, nodes: map.nodes.map(node => node.id === 'sectionA' ? { ...node, data: { kind: 'frame' } } : node) };
  for (const current of [map, grouped]) {
    const focused = graphEdgePresentation(current, { selectedIds: ['sectionA'], zoom: .82 });
    assert.equal(focused[0].style.opacity, 1);
    assert.equal(focused[0].label, '支持');
    for (const index of [1, 3]) {
      assert.ok(focused[index].style.opacity < 1);
      assert.equal(focused[index].label, undefined);
    }
  }
  const explicitCard = graphEdgePresentation(map, { selectedIds: ['sectionA', 'b'] });
  assert.equal(explicitCard[1].style.opacity, 1);
  assert.ok(explicitCard[3].style.opacity < 1, 'another card in the section does not reveal its external link');
  const explicitEdge = graphEdgePresentation(map, { selectedIds: ['sectionA'], selectedEdge: 'bc' });
  assert.equal(explicitEdge[1].style.opacity, 1);
  assert.equal(explicitEdge[1].label, '竞争');
  assert.ok(explicitEdge[3].style.opacity < 1, 'selecting a relation does not expand the focused section');
  assert.equal(graphEdgePresentation(map, { selectedIds: ['sectionA'], showAll: true })[3].style.opacity, 1);
});

test('locating the whole graph keeps low-zoom relations quiet unless explicitly revealed', () => {
  assert.deepEqual([...readingSelection(board.nodes, ['root'])], []);
  assert.equal(activeGraphFrame(board, ['root']).id, 'root');
  const overview = graphEdgePresentation(board, { selectedIds: ['root'], zoom: .3 });
  assert.deepEqual(overview, graphEdgePresentation(board, { zoom: .3 }));
  for (const edge of overview.filter(edge => edge.data?.sourceGraphId)) {
    assert.equal(edge.label, undefined);
    assert.ok(edge.style.opacity < 1);
  }
  const revealed = graphEdgePresentation(board, { selectedIds: ['root'], zoom: .3, showAll: true });
  assert.equal(revealed[1].label, '竞争');
  assert.equal(revealed[1].style.opacity, 1);
});

test('section, individual-card, and manual-group focus survives a selected graph root', () => {
  assert.deepEqual([...readingSelection(board.nodes, ['root', 'sectionA'])].sort(), ['a', 'b']);
  assert.deepEqual([...readingSelection(board.nodes, ['root', 'b'])], ['b']);
  const grouped = [
    ...board.nodes.map(node => node.id === 'sectionA' ? { ...node, parentId: 'group' } : node),
    { id: 'group', parentId: 'root', data: { kind: 'frame' } },
  ];
  assert.deepEqual([...readingSelection(grouped, ['group'])].sort(), ['a', 'b']);
  assert.deepEqual([...readingSelection(grouped, ['root', 'group'])].sort(), ['a', 'b']);
});

test('only an actual overview hides generated paths; a low-zoom free canvas keeps its relations', () => {
  const snapshot = structuredClone(board);
  const overview = graphEdgePresentation(board, { overview: true, selectedIds: ['b'], selectedEdge: 'bc', showAll: true, zoom: .3 });
  assert.equal(overview.filter(edge => edge.data?.sourceGraphId).every(edge => edge.hidden === true && edge.label === undefined), true);
  assert.strictEqual(overview[2], board.edges[2], 'manual relation data is not changed by the projection');
  const freeCanvas = graphEdgePresentation(board, { zoom: .3, showAll: true, overview: false });
  assert.equal(freeCanvas[1].hidden, undefined);
  assert.equal(freeCanvas[1].label, '竞争');
  assert.deepEqual(board, snapshot);
});

test('specific mechanisms are readable while arrow direction still comes from the relation type', () => {
  const map = structuredClone(board);
  map.edges[0].data.mechanism = '付费证据提高需求可信度';
  map.edges[1].data.mechanism = '争夺客户入口';
  const rendered = graphEdgePresentation(map, { showAll: true });
  assert.equal(rendered[0].label, '付费证据提高需求可信度');
  assert.ok(rendered[0].markerEnd);
  assert.equal(rendered[1].label, '竞争 · 争夺客户入口');
  assert.equal(rendered[1].markerEnd, undefined, 'a competition mechanism must not become a causal arrow');
  assert.equal(map.edges[1].label, '竞争');
  delete map.edges[0].data.mechanism;
  assert.equal(graphEdgePresentation(map, { showAll: true })[0].label, '支持', 'old graphs retain their genuine type label');
});

function overviewBoard() {
  return {
    nodes: [
      { id: 'r', data: { kind: 'frame', text: '投资研究', sourceGraphId: 'g' } },
      { id: 'sa', parentId: 'r', data: { kind: 'frame', text: '模型供给变化与独立产品的边界', sourceGraphId: 'g', sourceGraphSectionId: 'a', leadNodeId: 'a' } },
      { id: 'sb', parentId: 'r', data: { kind: 'frame', text: '企业系统、组织记忆与执行权', sourceGraphId: 'g', sourceGraphSectionId: 'b', leadNodeId: 'c' } },
      { id: 'a', parentId: 'sa', data: { kind: 'insight', text: '用户已改写的核心判断，保留条件。', sourceGraphId: 'g', sourceGraphSectionId: 'a' } },
      { id: 'b', parentId: 'sa', data: { kind: 'note', text: '具体原有证据。', sourceGraphId: 'g', sourceGraphSectionId: 'a' } },
      { id: 'c', parentId: 'sb', data: { kind: 'insight', text: '另一段的实际判断。', sourceGraphId: 'g', sourceGraphSectionId: 'b' } },
    ],
    edges: [
      { id: 'inside', source: 'b', target: 'a', label: '支持', data: { sourceGraphId: 'g', reason: '材料如此说明', basis: 'stated' } },
      { id: 'cross', source: 'a', target: 'c', label: '制约', data: { sourceGraphId: 'g', mechanism: '切换成本限制替代', reason: '仅在已部署的企业系统中成立', basis: 'inferred' } },
    ],
  };
}

test('overview reads declared current judgments and actual node relations without synthesizing section causality', () => {
  const map = overviewBoard(), snapshot = structuredClone(map);
  const overview = graphOverviewModel(map, 'r');
  assert.equal(overview.count, 3);
  assert.equal(overview.sections[0].title, '模型供给变化与独立产品的边界');
  assert.equal(overview.sections[0].lead.data.text, '用户已改写的核心判断，保留条件。');
  assert.equal(overview.relations.length, 1);
  assert.equal(overview.relations[0].source.id, 'a');
  assert.equal(overview.relations[0].target.id, 'c');
  assert.equal(overview.relations[0].mechanism, '切换成本限制替代');
  assert.equal(overview.relations[0].reason, '仅在已部署的企业系统中成立');
  assert.deepEqual(map, snapshot);
});

test('legacy, deleted, or moved leads fall back to real member text without guessing another core judgment', () => {
  const map = overviewBoard();
  delete map.nodes[1].data.leadNodeId;
  map.nodes[2].data.leadNodeId = 'missing';
  let overview = graphOverviewModel(map, 'r');
  assert.equal(overview.sections[0].lead, null);
  assert.deepEqual(overview.sections[0].preview.map(node => node.id), ['a', 'b']);
  assert.equal(overview.sections[1].lead, null);
  map.nodes[1].data.leadNodeId = 'a';
  map.nodes.push({ id: 'manual-group', parentId: 'sb', data: { kind: 'frame', text: '我的新分组' } });
  map.nodes.find(node => node.id === 'a').parentId = 'manual-group';
  overview = graphOverviewModel(map, 'r');
  assert.equal(overview.sections[0].lead, null, 'source section metadata cannot override the user’s current grouping');
  assert.deepEqual(overview.sections[0].nodeIds, ['b']);
  assert.deepEqual(overview.sections[1].nodeIds, ['a', 'c']);
  assert.deepEqual(overview.relations.map(edge => edge.id), ['inside'], 'cross-section relationships follow current membership too');
  map.nodes.find(node => node.id === 'a').parentId = 'r';
  overview = graphOverviewModel(map, 'r');
  assert.deepEqual(overview.sections.at(-1).nodeIds, ['a']);
  assert.equal(overview.sections.at(-1).lead, null);
});

test('two maps and copied maps remain separate canvas instances even when their source identity matches', () => {
  const map = overviewBoard();
  const copied = map.nodes.map(node => ({ ...node, id: `copy-${node.id}`, ...(node.parentId ? { parentId: `copy-${node.parentId}` } : {}), data: { ...node.data, ...(node.data.leadNodeId ? { leadNodeId: `copy-${node.data.leadNodeId}` } : {}) } }));
  map.nodes.push(...copied);
  map.edges.push(...map.edges.map(edge => ({ ...edge, id: `copy-${edge.id}`, source: `copy-${edge.source}`, target: `copy-${edge.target}`, data: { ...edge.data } })));
  const first = graphOverviewModel(map, 'r'), second = graphOverviewModel(map, 'copy-r');
  assert.equal(first.count, 3);
  assert.equal(second.count, 3);
  assert.equal(second.sections[0].lead.id, 'copy-a');
  assert.equal(second.relations[0].source.id, 'copy-a');
  assert.equal(first.sections.some(section => section.id.startsWith('copy-')), false);
  assert.equal(activeGraphFrame(map, ['copy-a']).id, 'copy-r');
  assert.equal(activeGraphFrame(map, ['a', 'copy-a']), null);
  assert.equal(graphOverviewModel(map, 'absent'), null);
});

test('explicit orphan selections cannot target the remaining copy for layout through shared provenance', () => {
  const map = overviewBoard();
  const copied = map.nodes.map(node => ({ ...node, id: `copy-${node.id}`, ...(node.parentId ? { parentId: `copy-${node.parentId}` } : {}), data: { ...node.data, ...(node.data.leadNodeId ? { leadNodeId: `copy-${node.data.leadNodeId}` } : {}) } }));
  const released = {
    ...map,
    nodes: [...map.nodes.filter(node => node.id !== 'r').map(node => { const next = { ...node }; if (next.parentId === 'r') delete next.parentId; return next; }), ...copied],
  };
  assert.equal(activeGraphFrame(released, ['a']), null);
  assert.equal(activeGraphFrame(released, ['sa']), null);
  assert.equal(activeGraphFrame(released, ['a', 'copy-a']), null);
  assert.equal(activeGraphFrame(released, ['missing-node']), null);
  assert.equal(activeGraphFrame(released, ['copy-a']).id, 'copy-r');
  assert.equal(activeGraphFrame(released, []).id, 'copy-r', 'only an unselected board may default to its sole root');
});

test('current descendants include moved-in cards while a detached former lead loses its core status', () => {
  const map = overviewBoard();
  map.nodes[0].data.leadNodeId = 'a';
  map.nodes.push(
    { id: 'manual', parentId: 'sa', data: { kind: 'note', text: '用户补充的实际信息。' } },
    { id: 'imported', parentId: 'sa', data: { kind: 'note', text: '从另一张图移入的判断。', sourceGraphId: 'other', sourceGraphSectionId: 'old-section' } },
  );
  let overview = graphOverviewModel(map, 'r');
  assert.deepEqual(overview.sections[0].nodeIds, ['a', 'b', 'manual', 'imported']);
  assert.equal(overview.lead.id, 'a');
  delete map.nodes.find(node => node.id === 'a').parentId;
  overview = graphOverviewModel(map, 'r');
  assert.equal(overview.lead, null);
  assert.equal(overview.sections[0].lead, null);
  assert.equal(overview.sections.some(section => section.nodeIds.includes('a')), false);
  assert.equal(overview.count, 4, 'detached content remains on the free canvas');
});

test('ungrouping an original root cannot absorb its loose sections into a remaining copy', () => {
  const map = overviewBoard();
  const copied = map.nodes.map(node => ({ ...node, id: `copy-${node.id}`, ...(node.parentId ? { parentId: `copy-${node.parentId}` } : {}), data: { ...node.data, ...(node.data.leadNodeId ? { leadNodeId: `copy-${node.data.leadNodeId}` } : {}) } }));
  map.nodes.push(...copied);
  map.nodes = map.nodes.filter(node => node.id !== 'r').map(node => {
    if (node.parentId !== 'r') return node;
    const { parentId, ...detached } = node;
    return detached;
  });
  const snapshot = structuredClone(map);
  const overview = graphOverviewModel(map, 'copy-r');
  assert.equal(overview.count, 3);
  assert.deepEqual(overview.sections.map(section => section.id), ['copy-sa', 'copy-sb']);
  assert.deepEqual(overview.sections.flatMap(section => section.nodeIds), ['copy-a', 'copy-b', 'copy-c']);
  assert.deepEqual(map, snapshot, 'the detached original remains untouched');
});

test('a readable core card stays wholly beside a drawer in a narrow canvas', () => {
  const bounds = { x: 842, y: 315, width: 328, height: 196 };
  const snapshot = structuredClone(bounds);
  for (const width of [630, 650, 720, 1040]) {
    const viewport = graphReadingViewport(bounds, { width, height: 800, detailsWidth: 360 });
    const left = bounds.x * viewport.zoom + viewport.x;
    const right = left + bounds.width * viewport.zoom;
    assert.ok(viewport.zoom >= .82, 'the actual card fits at readable scale');
    assert.ok(left >= -1e-8, `card starts outside the canvas at ${width}px`);
    assert.ok(right <= width - 360 + 1e-8, `card is underneath the drawer at ${width}px`);
  }
  assert.deepEqual(bounds, snapshot);
});

test('large sections retain readable scale and start at their beginning for panning', () => {
  const bounds = { x: -500, y: 300, width: 1800, height: 1200 };
  const viewport = graphReadingViewport(bounds, { width: 650, height: 800 });
  assert.equal(viewport.zoom, .82);
  assert.equal(bounds.y * viewport.zoom + viewport.y, 70);
  assert.ok(bounds.x * viewport.zoom + viewport.x >= 0);
});

test('a fitting vertical section reserves room for its last footer above the selection bar', () => {
  const bounds = { x: 500, y: -120, width: 328, height: 740 };
  const viewport = graphReadingViewport(bounds, { width: 980, height: 875 });
  const top = bounds.y * viewport.zoom + viewport.y;
  const bottom = top + bounds.height * viewport.zoom;
  assert.ok(viewport.zoom >= .82);
  assert.ok(top >= 70 - 1e-8);
  assert.ok(bottom <= 875 - 160 + 1e-8, 'the last card footer stays above the bottom controls');
});
