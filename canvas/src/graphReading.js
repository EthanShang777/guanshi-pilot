/** Presentation only: selection never changes saved relations or evidence. */
export const GRAPH_OVERVIEW_ZOOM = .52;
const NON_CAUSAL_RELATIONS = new Set(['对比', '相关', '竞争', '协同']);

/** Fit readable content into the space beside an open detail panel. */
export function graphReadingViewport(bounds, { width, height, detailsWidth = 0 }) {
  const minZoom = .82;
  const availableWidth = Math.max(1, width - Math.max(0, detailsWidth));
  // A fixed toolbar gutter would push a readable card underneath the drawer.
  // Spend only the horizontal room remaining after the card at minimum scale.
  const compactGutter = Math.max(0, (availableWidth - bounds.width * minZoom) / 2);
  const left = detailsWidth > 0 ? Math.min(88, compactGutter) : Math.min(88, availableWidth * .12);
  const right = detailsWidth > 0 ? Math.min(44, compactGutter) : Math.min(44, availableWidth * .06);
  const contentWidth = Math.max(1, availableWidth - left - right);
  // The selection/composer strip occupies the lower reading area; leave room
  // for the last card's footer above it when a whole section fits.
  const top = 70, bottom = 160;
  const contentHeight = Math.max(1, height - top - bottom);
  const fit = Math.min(1, contentWidth / Math.max(1, bounds.width), contentHeight / Math.max(1, bounds.height));
  const zoom = Math.max(minZoom, fit);
  // Large sections begin at readable scale and remain available for panning.
  const center = fit >= minZoom;
  return {
    x: left + (center ? (contentWidth - bounds.width * zoom) / 2 : 0) - bounds.x * zoom,
    y: top + (center ? (contentHeight - bounds.height * zoom) / 2 : 0) - bounds.y * zoom,
    zoom,
  };
}

export function graphDirection(node, nodes) {
  const byId = nodes instanceof Map ? nodes : new Map(nodes.map(item => [item.id, item]));
  const seen = new Set();
  let current = node;
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    if (['horizontal', 'vertical'].includes(current.data?.layoutDirection)) return current.data.layoutDirection;
    current = byId.get(current.parentId);
  }
  return 'horizontal';
}

export function readingSelection(nodes, selectedIds = []) {
  const byId = new Map(nodes.map(node => [node.id, node]));
  // Selecting the outer graph locates its overview; sections and manual groups focus their contents.
  const selected = new Set(selectedIds.filter(id => {
    const node = byId.get(id);
    return node && !(node.data?.kind === 'frame' && node.data.sourceGraphId && !node.data.sourceGraphSectionId);
  }));
  const focus = new Set([...selected].filter(id => byId.get(id)?.data?.kind !== 'frame'));
  for (const node of nodes) {
    if (node.data?.kind === 'frame') continue;
    const seen = new Set();
    let current = node;
    while (current?.parentId && !seen.has(current.id)) {
      seen.add(current.id);
      if (selected.has(current.parentId)) { focus.add(node.id); break; }
      current = byId.get(current.parentId);
    }
  }
  return focus;
}

function cardRect(node, byId) {
  if (!node || node.data?.kind === 'frame') return null;
  const width = node.measured?.width ?? node.width ?? node.style?.width;
  const height = node.measured?.height ?? node.height ?? node.style?.height;
  if (![width, height].every(value => Number.isFinite(value) && value > 0)) return null;
  let x = 0, y = 0, current = node;
  const seen = new Set();
  while (current && !seen.has(current.id)) {
    seen.add(current.id);
    if (![current.position?.x, current.position?.y].every(Number.isFinite)) return null;
    x += current.position.x; y += current.position.y;
    current = byId.get(current.parentId);
  }
  return { left: x, right: x + width, top: y, bottom: y + height, x: x + width / 2, y: y + height / 2 };
}

/** Geometry changes the reading path, never the stored relation or a chosen handle. */
function readingHandles(edge, source, target, byId) {
  if (edge.sourceHandle || edge.targetHandle) return {};
  const a = cardRect(source, byId), b = cardRect(target, byId);
  if (!a || !b) return {};
  const direction = graphDirection(source, byId);
  const forward = direction === graphDirection(target, byId) && (direction === 'vertical' ? b.top >= a.bottom : b.left >= a.right);
  if (forward && !NON_CAUSAL_RELATIONS.has(edge.label)) return {};
  const dx = b.x - a.x, dy = b.y - a.y;
  if (!dx && !dy) return {};
  const horizontal = dx >= 0 ? { source: 'right', target: 'left', gap: b.left - a.right } : { source: 'left', target: 'right', gap: a.left - b.right };
  const vertical = dy >= 0 ? { source: 'bottom', target: 'top', gap: b.top - a.bottom } : { source: 'top', target: 'bottom', gap: a.top - b.bottom };
  // Overlapping projections rule out a path through the two card bodies.
  // For diagonal cards choose the shorter pair of facing edge midpoints.
  const side = horizontal.gap < 0 && vertical.gap >= 0 ? vertical
    : vertical.gap < 0 && horizontal.gap >= 0 ? horizontal
      : Math.max(0, horizontal.gap) ** 2 + dy ** 2 <= Math.max(0, vertical.gap) ** 2 + dx ** 2 ? horizontal : vertical;
  return { sourceHandle: `logic-source-${side.source}`, targetHandle: `logic-target-${side.target}` };
}

export function graphEdgePresentation(board, { selectedIds = [], selectedEdge = null, showAll = false, zoom = 1, overview = false, arrowType = 'arrowclosed' } = {}) {
  const byId = new Map(board.nodes.map(node => [node.id, node]));
  const obstacles = overview ? [] : board.nodes.flatMap(node => { const rect = cardRect(node, byId); return rect ? [{ id: node.id, ...rect }] : []; });
  const focus = readingSelection(board.nodes, selectedIds);
  const selectedCards = new Set(selectedIds.filter(id => byId.has(id) && byId.get(id).data?.kind !== 'frame'));
  const edgeFocus = board.edges.find(edge => edge.id === selectedEdge);
  const hasFocus = focus.size > 0 || Boolean(edgeFocus);
  return board.edges.map(edge => {
    if (!edge.data?.sourceGraphId) return edge;
    // Overview shows a separate, readable projection. Original edges would point
    // to hidden cards, so even “all relations” must not bring those paths back.
    if (overview) return { ...edge, hidden: true, label: undefined };
    const source = byId.get(edge.source), target = byId.get(edge.target);
    const crossSection = source?.data?.sourceGraphSectionId !== target?.data?.sourceGraphSectionId;
    // Groups reveal their internal argument; explicit cards reveal their external connections too.
    const related = (focus.has(edge.source) && focus.has(edge.target)) || selectedCards.has(edge.source) || selectedCards.has(edge.target) || edge.id === selectedEdge;
    const emphasized = showAll || related;
    const opacity = emphasized ? 1 : hasFocus ? .08 : crossSection ? .14 : .65;
    const color = edge.data.basis === 'inferred' ? '#8a829a' : '#6f879b';
    const directional = !NON_CAUSAL_RELATIONS.has(edge.label);
    const mechanism = edge.data.mechanism?.trim();
    // At shared junctions, keep a comparison distinct from nearby causal arrows.
    const caption = mechanism ? directional ? mechanism : `${edge.label} · ${mechanism}` : edge.label;
    return {
      ...edge, ...readingHandles(edge, source, target, byId), type: 'logic', className: `logic-edge ${crossSection ? 'is-cross-section' : ''} ${related ? 'is-related' : ''}`,
      label: (emphasized || (!crossSection && !hasFocus && zoom >= .65)) ? caption : undefined,
      style: { stroke: color, strokeWidth: related ? 2 : 1.35, opacity, ...(edge.data.basis === 'inferred' ? { strokeDasharray: '5 5' } : {}) },
      labelStyle: { fill: '#566b7c', fontSize: 16, opacity },
      markerEnd: directional ? { type: arrowType, width: 14, height: 14, color } : undefined,
      interactionWidth: emphasized || !crossSection ? 22 : 10,
      pathOptions: { borderRadius: 18, offset: 32, obstacles },
    };
  });
}

export function activeGraphFrame(board, selectedIds = []) {
  const roots = board.nodes.filter(node => node.data?.sourceGraphId && node.data.kind === 'frame' && !node.data.sourceGraphSectionId);
  if (!selectedIds.length) return roots.length === 1 ? roots[0] : null;
  const rootIds = new Set(roots.map(root => root.id)), byId = new Map(board.nodes.map(node => [node.id, node]));
  const selectedRoots = new Set();
  for (const id of selectedIds) {
    const node = byId.get(id), seen = new Set();
    let current = node, found = false;
    while (current && !seen.has(current.id)) {
      seen.add(current.id);
      if (rootIds.has(current.id)) { selectedRoots.add(current.id); found = true; break; }
      current = byId.get(current.parentId);
    }
    if (!found) return null;
  }
  return selectedRoots.size === 1 ? roots.find(root => selectedRoots.has(root.id)) : null;
}

/** A screen-space reading index, never another saved graph or a new inference. */
export function graphOverviewModel(board, rootId) {
  const roots = board.nodes.filter(node => node.data?.sourceGraphId && node.data.kind === 'frame' && !node.data.sourceGraphSectionId);
  const root = roots.find(node => node.id === rootId) || roots.find(node => node.data.sourceGraphId === rootId);
  if (!root) return null;
  const graphId = root.data.sourceGraphId;
  const allNodes = new Map(board.nodes.map(node => [node.id, node]));
  const rootIds = new Set(roots.map(node => node.id));
  const currentRoot = node => {
    let current = node;
    const seen = new Set();
    while (current && !seen.has(current.id)) {
      seen.add(current.id);
      if (rootIds.has(current.id)) return current.id;
      current = allNodes.get(current.parentId);
    }
    return null;
  };
  // Provenance is shared by copied maps. Only the current canvas subtree can
  // establish instance membership; detached original content stays free.
  const belongs = node => currentRoot(node) === root.id;
  const cards = board.nodes.filter(node => node.data?.kind !== 'frame' && belongs(node));
  const byId = new Map(cards.map(node => [node.id, node]));
  const frames = board.nodes.filter(node => node.data?.kind === 'frame' && node.data.sourceGraphSectionId && belongs(node));
  const frameIds = new Set(frames.map(frame => frame.id));
  const owner = new Map();
  for (const node of cards) {
    let current = node;
    const seen = new Set();
    while (current?.parentId && !seen.has(current.id)) {
      seen.add(current.id);
      if (frameIds.has(current.parentId)) { owner.set(node.id, current.parentId); break; }
      current = allNodes.get(current.parentId);
    }
  }
  const sections = (frames.length ? frames : [root]).map(frame => {
    const members = frames.length ? cards.filter(node => owner.get(node.id) === frame.id) : cards;
    const lead = members.find(node => node.id === frame.data.leadNodeId && (frame.id !== root.id || currentRoot(node) === root.id)) || null;
    return { id: frame.id, title: frame.data.text || '未命名分段', lead, preview: lead ? [] : members.slice(0, 2), nodeIds: members.map(node => node.id), count: members.length };
  });
  const unassigned = frames.length ? cards.filter(node => !owner.has(node.id)) : [];
  if (unassigned.length) sections.push({ id: root.id, title: '其他原有要点', lead: null, preview: unassigned.slice(0, 2), nodeIds: unassigned.map(node => node.id), count: unassigned.length });
  const sectionByNode = new Map(sections.flatMap(section => section.nodeIds.map(id => [id, section.id])));
  const relations = board.edges.filter(edge => byId.has(edge.source) && byId.has(edge.target) && sectionByNode.get(edge.source) !== sectionByNode.get(edge.target)).map(edge => ({
    id: edge.id, source: byId.get(edge.source), target: byId.get(edge.target),
    type: edge.label || '关联', mechanism: edge.data?.mechanism?.trim() || '',
    reason: edge.data?.reason || '', basis: edge.data?.basis || '',
  }));
  const declaredLead = byId.get(root.data.leadNodeId);
  return { id: root.id, graphId, title: root.data.text || '研究图', lead: declaredLead && currentRoot(declaredLead) === root.id ? declaredLead : null, count: cards.length, sections, relations };
}
