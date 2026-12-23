import { KINDS, makeNode, nodeBounds, absolutePosition, uid } from './canvasState.js';
import { chooseLayout, graphCardSize, layeredLayout } from './graphLayout.js';
import { normalizeSources } from './researchSources.js';
import { MAX_GRAPH_NODES, MAX_GRAPH_EDGES, MAX_GRAPH_SECTIONS, RESEARCH_ROLES, COVERAGE_DIMENSION_LABELS } from '../shared/research-contract.js';

const validSectionId = value => typeof value === 'string' && /^[A-Za-z][A-Za-z0-9_-]{0,31}$/.test(value);
const validId = value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value);
const fail = message => { throw new Error(message); };
const cleanText = (value, maximum, required = false) => {
  if (typeof value !== 'string' || value.length > maximum || value.includes('\u0000') || (required && !value.trim())) fail('逻辑图内容不完整，请重新生成。');
  return value.trim();
};

/** Identity is independent of wording, positions, grouping, or a user's edits. */
export function graphPresence(board, graph) {
  const nodes = graph?.id ? (board?.nodes || []).filter(node => node.data?.sourceGraphId === graph.id) : [];
  return { present: nodes.length > 0, nodeIds: nodes.map(node => node.id), frameId: nodes.find(node => node.data.kind === 'frame' && !node.data.sourceGraphSectionId)?.id || null };
}

export function validateLogicGraph(graph) {
  if (!graph || !validId(graph.id) || !validId(graph.sourceTurnId) || !Array.isArray(graph.nodes) || !Array.isArray(graph.edges) || graph.nodes.length > MAX_GRAPH_NODES || graph.edges.length > MAX_GRAPH_EDGES) fail('逻辑图格式无效，画布未作修改。');
  const title = cleanText(graph.title, 80, true);
  if (graph.sections !== undefined && (!Array.isArray(graph.sections) || graph.sections.length > MAX_GRAPH_SECTIONS)) fail('逻辑图分区格式无效。');
  const sectionIds = new Set();
  const sections = (graph.sections || []).map(section => {
    if (!section || !validSectionId(section.id) || sectionIds.has(section.id) || Object.keys(section).some(key => !['id', 'title', 'leadNodeId'].includes(key))) fail('逻辑图分区标识无效或重复。');
    if (Object.hasOwn(section, 'leadNodeId') && !validId(section.leadNodeId)) fail('逻辑图分区的核心判断标识无效。');
    sectionIds.add(section.id);
    return { id: section.id, title: cleanText(section.title, 60, true), ...(Object.hasOwn(section, 'leadNodeId') ? { leadNodeId: section.leadNodeId } : {}) };
  });
  const ids = new Set();
  const nodes = graph.nodes.map(node => {
    if (!validId(node.id) || ids.has(node.id) || !Object.hasOwn(KINDS, node.kind) || node.kind === 'frame') fail('逻辑图节点标识或类型无效。');
    const role = node.role ?? 'general';
    if (!RESEARCH_ROLES.includes(role)) fail('逻辑图节点的研究角色无效。');
    ids.add(node.id);
    if (sections.length ? !sectionIds.has(node.sectionId) : node.sectionId !== undefined && node.sectionId !== '') fail('逻辑图节点的分区不存在。');
    const sources = normalizeSources(node.sources || [], { strict: true, maximum: 12 });
    const sourceUrl = cleanText(node.sourceUrl || '', 2048);
    if (sourceUrl) {
      let parsed;
      try { parsed = new URL(sourceUrl); } catch { fail('逻辑图含有无效来源链接。'); }
      if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) fail('逻辑图含有无效来源链接。');
    }
    return { id: node.id, kind: node.kind, role, ...(node.headline !== undefined ? { headline: cleanText(node.headline, 72, true).replace(/\s+/g, ' ') } : {}), claim: cleanText(node.claim, 180, true).replace(/\s+/g, ' '), evidence: cleanText(node.evidence || '', 4000), scope: cleanText(node.scope || '', 2000), sourceTitle: cleanText(node.sourceTitle || '', 1000), sourceUrl, sources, ...(sections.length ? { sectionId: node.sectionId } : {}) };
  });
  if (sections.some(section => !nodes.some(node => node.sectionId === section.id))) fail('逻辑图分区不能留空。');
  if (sections.some(section => section.leadNodeId && !nodes.some(node => node.id === section.leadNodeId && node.sectionId === section.id))) fail('逻辑图分区的核心判断必须来自本区节点。');
  const relationships = new Set();
  const edges = graph.edges.map(edge => {
    if (!ids.has(edge.source) || !ids.has(edge.target) || edge.source === edge.target || !['stated', 'inferred'].includes(edge.basis)) fail('逻辑图关系不完整，画布未作修改。');
    const label = cleanText(edge.label, 40, true), reason = cleanText(edge.reason || '', 800);
    const key = `${edge.source}:${edge.target}`;
    if (relationships.has(key)) fail('逻辑图包含重复关系。');
    relationships.add(key);
    return { source: edge.source, target: edge.target, label, ...(Object.hasOwn(edge, 'mechanism') ? { mechanism: cleanText(edge.mechanism, 40, true).replace(/\s+/g, ' ') } : {}), reason, basis: edge.basis };
  });
  if (graph.coverage !== undefined && (!Array.isArray(graph.coverage) || graph.coverage.length > 6)) fail('逻辑图的材料覆盖信息无效。');
  const dimensions = new Set();
  const coverage = (graph.coverage || []).map(item => {
    if (!item || !Object.hasOwn(COVERAGE_DIMENSION_LABELS, item.dimension) || dimensions.has(item.dimension) || !['covered', 'partial', 'not_covered'].includes(item.status) || !Array.isArray(item.nodeIds) || item.nodeIds.length > MAX_GRAPH_NODES || item.nodeIds.some(id => !ids.has(id)) || new Set(item.nodeIds).size !== item.nodeIds.length || (item.status === 'not_covered' ? item.nodeIds.length !== 0 : item.nodeIds.length === 0)) fail('逻辑图的材料覆盖信息无效。');
    dimensions.add(item.dimension);
    return { dimension: item.dimension, status: item.status, note: cleanText(item.note, 240), nodeIds: [...item.nodeIds] };
  });
  return { id: graph.id, sourceTurnId: graph.sourceTurnId, title, nodes, edges, ...(graph.sections !== undefined ? { sections } : {}), ...(graph.coverage !== undefined ? { coverage } : {}) };
}

/** Concise visible wording and its original explanation remain separately editable. */
function graphCard(node, graph) {
  const text = node.headline || node.claim;
  const card = makeNode(node.kind, { x: 0, y: 0 }, {
    text, ...(node.headline && node.headline !== node.claim ? { detail: node.claim } : {}), evidence: node.evidence, scope: node.scope,
    sourceTitle: node.sourceTitle, sourceUrl: node.sourceUrl, sources: node.sources, researchRole: node.role,
    sourceGraphId: graph.id, sourceGraphTurnId: graph.sourceTurnId, ...(node.sectionId ? { sourceGraphSectionId: node.sectionId } : {}),
  });
  card.style = graphCardSize(text);
  return card;
}

/** Leave room for a four-line mechanism label without changing semantic ranks. */
function graphSpacing(edges, direction, grouped = false) {
  const spacing = { gap: grouped ? 80 : 44, rankGap: grouped ? 120 : 100 };
  const hasMechanism = edges.some(edge => {
    const mechanism = edge.mechanism ?? edge.data?.mechanism;
    return typeof mechanism === 'string' && mechanism.trim();
  });
  return hasMechanism ? { gap: 88, rankGap: Math.max(spacing.rankGap, direction === 'horizontal' ? 208 : 116) } : spacing;
}

/** Full-depth semantic ranks, with real horizontal and vertical placement. */
export function layoutLogicGraph(graph, cards, options = {}) {
  const items = graph.nodes.map((node, index) => ({ id: node.id, ...cards[index].style }));
  return chooseLayout(direction => layeredLayout(items, graph.edges, direction, { ...graphSpacing(graph.edges, direction), targetAspect: direction === 'horizontal' ? 1.8 : .8 }), options);
}

/** Arrange independently readable sections by their relationships and measured sizes. */
function sectionedLayout(graph, cards, options = {}) {
  const cardsById = new Map(graph.nodes.map((node, index) => [node.id, cards[index]]));
  const membership = new Map(graph.nodes.map(node => [node.id, node.sectionId]));
  const between = graph.edges.map(edge => ({ ...edge, source: membership.get(edge.source), target: membership.get(edge.target) })).filter(edge => edge.source !== edge.target);
  return chooseLayout(direction => {
    const sections = graph.sections.map(section => {
      const nodes = graph.nodes.filter(node => node.sectionId === section.id);
      const ids = new Set(nodes.map(node => node.id));
      const sectionCards = nodes.map(node => cardsById.get(node.id));
      const layout = layoutLogicGraph({ nodes, edges: graph.edges.filter(edge => ids.has(edge.source) && ids.has(edge.target)) }, sectionCards, { direction });
      return { ...section, nodes, cards: sectionCards, layout };
    });
    const overall = layeredLayout(sections.map(section => ({ id: section.id, width: section.layout.width, height: section.layout.height })), between, direction, { ...graphSpacing(between, direction, true), targetAspect: direction === 'horizontal' ? 1.8 : .8, parallelAspect: direction === 'horizontal' ? 1.8 : 1.25 });
    sections.forEach(section => { section.position = overall.positions.get(section.id); });
    return { ...overall, sections };
  }, options);
}

/** Append one complete map. The caller owns the single undo/autosave transaction. */
export function appendLogicGraph(board, rawGraph, near = { x: 100, y: 100 }, options = {}) {
  const graph = validateLogicGraph(rawGraph);
  const presence = graphPresence(board, graph);
  if (presence.present) return { board, ...presence, added: false };
  if (!graph.nodes.length) return { board, ...presence, added: false };
  const sectionCount = graph.sections?.length || 0;
  if (board.nodes.length + graph.nodes.length + sectionCount + 1 > 1000 || board.edges.length + graph.edges.length > 3000) fail('这张画布内容较多，请先腾出一些空间再放入逻辑图。');
  const cards = graph.nodes.map(node => graphCard(node, graph));
  const layout = sectionCount ? sectionedLayout(graph, cards, options) : layoutLogicGraph(graph, cards, options);
  if (layout.width > 20000 || layout.height > 20000) fail('这张逻辑图内容过长，请精简后再放入。');
  const bounds = nodeBounds(board.nodes);
  const position = board.nodes.length ? { x: bounds.x + bounds.width + 180, y: bounds.y } : { x: near.x, y: near.y };
  if (![position.x, position.y, position.x + layout.width, position.y + layout.height].every(value => Number.isFinite(value) && Math.abs(value) <= 10000000)) fail('当前位置距离画布原点太远，请移动内容后再放入逻辑图。');
  const frame = makeNode('frame', position, { text: graph.title, layoutDirection: layout.direction, layoutMode: layout.mode, sourceGraphId: graph.id, sourceGraphTurnId: graph.sourceTurnId, sourceTitle: 'AI 研究对话 · 逻辑整理', scope: '根据本轮研究材料整理；虚线为推论关系，点击连线可查看依据。所有内容均可修改。' });
  frame.style = { width: layout.width, height: layout.height };
  frame.selected = true;
  const sectionFrames = [];
  const mapping = new Map();
  graph.nodes.forEach((node, index) => mapping.set(node.id, cards[index].id));
  if (sectionCount) {
    for (const section of layout.sections) {
      const sectionFrame = makeNode('frame', section.position, { text: section.title, ...(section.leadNodeId ? { leadNodeId: mapping.get(section.leadNodeId) } : {}), layoutDirection: layout.direction, sourceGraphId: graph.id, sourceGraphTurnId: graph.sourceTurnId, sourceGraphSectionId: section.id, sourceTitle: 'AI 研究对话 · 论证分区' });
      sectionFrame.style = { width: section.layout.width, height: section.layout.height };
      sectionFrame.parentId = frame.id;
      sectionFrames.push(sectionFrame);
      section.nodes.forEach((node, index) => {
        const card = section.cards[index];
        card.position = section.layout.positions.get(node.id);
        card.parentId = sectionFrame.id;
      });
    }
  } else {
    graph.nodes.forEach((node, index) => { cards[index].position = layout.positions.get(node.id); cards[index].parentId = frame.id; });
  }
  const edges = graph.edges.map(edge => ({ id: uid('logic-edge'), source: mapping.get(edge.source), target: mapping.get(edge.target), label: edge.label, data: { sourceGraphId: graph.id, basis: edge.basis, reason: edge.reason, ...(edge.mechanism !== undefined ? { mechanism: edge.mechanism } : {}) } }));
  const addedNodes = [frame, ...sectionFrames, ...cards];
  return {
    board: { ...board, nodes: [...board.nodes.map(node => node.selected ? { ...node, selected: false } : node), ...addedNodes], edges: [...board.edges.map(edge => edge.selected ? { ...edge, selected: false } : edge), ...edges] },
    added: true, present: true, nodeIds: addedNodes.map(node => node.id), frameId: frame.id, direction: layout.direction, mode: layout.mode,
  };
}

/** Reflow only the existing container tree; user wording, grouping and relationships survive. */
export function relayoutLogicGraph(board, graphId, options = {}) {
  const explicitFrame = options.frameId !== undefined;
  if (explicitFrame && !validId(options.frameId)) fail('要整理的逻辑图区域标识无效，画布未作修改。');
  const root = board.nodes.find(node => node.type === 'frame' && node.data?.sourceGraphId === graphId && !node.data.sourceGraphSectionId && (!explicitFrame || node.id === options.frameId));
  if (!root) fail(explicitFrame ? '找不到这张逻辑图的指定区域，画布未作修改。' : '这张逻辑图已解除整体分组，请先把需要整理的内容重新成组。');
  const children = new Map(board.nodes.map(node => [node.id, []]));
  for (const node of board.nodes) if (children.has(node.parentId)) children.get(node.parentId).push(node);
  const descendants = new Map();
  const collect = id => {
    if (descendants.has(id)) return descendants.get(id);
    const ids = new Set([id]);
    for (const child of children.get(id) || []) for (const member of collect(child.id)) ids.add(member);
    descendants.set(id, ids); return ids;
  };
  const members = collect(root.id);
  const build = direction => {
    const changed = new Map();
    const resize = (node, size) => ({ ...node, style: { ...node.style, ...size }, ...(node.width !== undefined ? { width: size.width } : {}), ...(node.height !== undefined ? { height: size.height } : {}) });
    function container(id) {
      const original = board.nodes.find(node => node.id === id), direct = children.get(id) || [];
      const owned = new Map();
      const items = direct.map(node => {
        for (const member of descendants.get(node.id) || [node.id]) owned.set(member, node.id);
        if (node.type === 'frame') {
          const nested = container(node.id);
          return { id: node.id, width: nested.width, height: nested.height };
        }
        const size = node.data?.sourceGraphId === graphId ? graphCardSize(node.data.text) : { width: node.width || node.style?.width || 328, height: node.height || node.style?.height || 180 };
        changed.set(node.id, resize(node, size));
        return { id: node.id, ...size };
      });
      const edges = board.edges.map(edge => ({ ...edge, source: owned.get(edge.source), target: owned.get(edge.target) })).filter(edge => edge.source && edge.target && edge.source !== edge.target);
      const grouped = direct.some(node => node.type === 'frame');
      const layout = layeredLayout(items, edges, direction, { ...graphSpacing(edges, direction, grouped), targetAspect: direction === 'horizontal' ? 1.8 : .8, ...(grouped ? { parallelAspect: direction === 'horizontal' ? 1.8 : 1.25 } : {}) });
      for (const node of direct) changed.set(node.id, { ...(changed.get(node.id) || node), position: layout.positions.get(node.id) });
      changed.set(id, { ...resize(original, { width: layout.width, height: layout.height }), data: { ...original.data, layoutDirection: direction } });
      return layout;
    }
    const size = container(root.id);
    return { ...size, changed };
  };
  const layout = chooseLayout(build, options);
  if (layout.width > 20000 || layout.height > 20000) fail('这个方向的图幅过长，请使用自动布局或先拆分区域。');
  const origin = absolutePosition(root, board.nodes);
  if (![origin.x + layout.width, origin.y + layout.height].every(value => Number.isFinite(value) && Math.abs(value) <= 10000000)) fail('当前位置距离画布原点太远，请移动内容后再整理。');
  const updatedRoot = layout.changed.get(root.id);
  updatedRoot.data = { ...updatedRoot.data, layoutMode: layout.mode };
  return {
    board: { ...board, nodes: board.nodes.map(node => layout.changed.get(node.id) || node) },
    frameId: root.id, nodeIds: [...members], direction: layout.direction, mode: layout.mode,
  };
}
