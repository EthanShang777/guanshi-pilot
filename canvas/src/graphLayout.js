const NON_DIRECTIONAL = new Set(['反馈', '对比', '相关', '竞争', '协同']);
const finite = (value, fallback) => Number.isFinite(value) && value > 0 ? value : fallback;

export const graphCardSize = text => {
  const width = 328, font = 19, capacity = (width - 44) / (font * 1.04);
  const lines = String(text || '').split('\n').reduce((sum, line) => sum + Math.max(1, Math.ceil([...line].reduce((length, character) => length + (character.codePointAt(0) > 255 ? 1 : .58), 0) / capacity)), 0);
  return { width, height: Math.max(148, Math.min(720, Math.ceil(lines * font * 1.6 + 76))) };
};

export function layoutMode(options = {}) {
  const direction = options.direction ?? 'auto';
  if (!['auto', 'horizontal', 'vertical'].includes(direction)) throw new Error('请选择自动、横向或竖向布局。');
  return direction;
}

/** Collapse real cycles for placement only. Every original relationship survives. */
function ranksFor(ids, edges) {
  const known = new Set(ids), next = new Map(ids.map(id => [id, []]));
  for (const edge of edges) if (known.has(edge.source) && known.has(edge.target) && edge.source !== edge.target && !NON_DIRECTIONAL.has(edge.label)) next.get(edge.source).push(edge.target);
  const stack = [], active = new Set(), indices = new Map(), low = new Map(), groups = [], groupOf = new Map();
  let index = 0;
  function visit(id) {
    indices.set(id, index); low.set(id, index++); stack.push(id); active.add(id);
    for (const target of next.get(id)) {
      if (!indices.has(target)) { visit(target); low.set(id, Math.min(low.get(id), low.get(target))); }
      else if (active.has(target)) low.set(id, Math.min(low.get(id), indices.get(target)));
    }
    if (low.get(id) !== indices.get(id)) return;
    const group = [];
    let member;
    do { member = stack.pop(); active.delete(member); groupOf.set(member, groups.length); group.push(member); } while (member !== id);
    groups.push(group);
  }
  ids.forEach(id => { if (!indices.has(id)) visit(id); });
  const predecessors = new Map(groups.map((_, i) => [i, new Set()]));
  for (const [source, targets] of next) for (const target of targets) if (groupOf.get(source) !== groupOf.get(target)) predecessors.get(groupOf.get(target)).add(groupOf.get(source));
  const groupRanks = new Map();
  function rank(group) {
    if (!groupRanks.has(group)) groupRanks.set(group, Math.max(0, ...[...predecessors.get(group)].map(parent => rank(parent) + 1)));
    return groupRanks.get(group);
  }
  const ranks = new Map(ids.map(id => [id, rank(groupOf.get(id))]));
  return { ranks, next };
}

function grid(items, gap, targetAspect) {
  if (!items.length) return { width: 0, height: 0, positions: new Map() };
  let best;
  for (let columns = 1; columns <= items.length; columns++) {
    const rows = Math.ceil(items.length / columns), widths = Array(columns).fill(0), heights = Array(rows).fill(0);
    items.forEach((item, index) => { widths[index % columns] = Math.max(widths[index % columns], item.width); heights[Math.floor(index / columns)] = Math.max(heights[Math.floor(index / columns)], item.height); });
    const width = widths.reduce((a, b) => a + b, 0) + (columns - 1) * gap;
    const height = heights.reduce((a, b) => a + b, 0) + (rows - 1) * gap;
    const score = Math.abs(Math.log((width / height) / targetAspect)) + (columns * rows - items.length) / items.length * .18;
    if (best && score >= best.score) continue;
    const xs = [], ys = [];
    widths.reduce((sum, size, index) => { xs[index] = sum; return sum + size + gap; }, 0);
    heights.reduce((sum, size, index) => { ys[index] = sum; return sum + size + gap; }, 0);
    best = { width, height, score, positions: new Map(items.map((item, index) => [item.id, { x: xs[index % columns] + (widths[index % columns] - item.width) / 2, y: ys[Math.floor(index / columns)] }])) };
  }
  return best;
}

/** Rank has its full semantic depth; parallel peers may wrap inside one rank. */
export function layeredLayout(items, edges, direction, { gap = 44, rankGap = 100, header = 90, padding = 40, targetAspect = 1.4, parallelAspect } = {}) {
  const normalized = items.map(item => ({ ...item, width: finite(item.width, 328), height: finite(item.height, 180) }));
  const ids = normalized.map(item => item.id), byId = new Map(normalized.map(item => [item.id, item]));
  const { ranks, next } = ranksFor(ids, edges);
  const order = new Map(ids.map((id, index) => [id, index]));
  const buckets = new Map();
  for (const id of ids) { const rank = ranks.get(id); buckets.set(rank, [...(buckets.get(rank) || []), id]); }
  const layers = [...buckets].sort(([a], [b]) => a - b).map(([, members]) => members);
  // Barycentric ordering keeps siblings near the stages they connect to.
  const neighborOrder = new Map(order);
  for (let pass = 0; pass < 4; pass++) {
    const sequence = pass % 2 ? [...layers].reverse() : layers;
    for (const members of sequence) {
      const average = id => {
        const neighbors = pass % 2 ? next.get(id) : ids.filter(other => next.get(other).includes(id));
        return neighbors.length ? neighbors.reduce((sum, other) => sum + neighborOrder.get(other), 0) / neighbors.length : order.get(id);
      };
      members.sort((a, b) => average(a) - average(b) || order.get(a) - order.get(b));
      members.forEach((id, index) => neighborOrder.set(id, index));
    }
  }
  const single = layers.length <= 1;
  const blocks = layers.map(members => grid(members.map(id => byId.get(id)), gap, single ? targetAspect : parallelAspect || (direction === 'horizontal' ? .8 : 2.6)));
  const crossSize = Math.max(0, ...blocks.map(block => direction === 'horizontal' ? block.height : block.width));
  const positions = new Map();
  let cursor = direction === 'horizontal' ? padding : header;
  for (const block of blocks) {
    const offset = direction === 'horizontal' ? { x: cursor, y: header + (crossSize - block.height) / 2 } : { x: padding + (crossSize - block.width) / 2, y: cursor };
    for (const [id, position] of block.positions) positions.set(id, { x: position.x + offset.x, y: position.y + offset.y });
    cursor += (direction === 'horizontal' ? block.width : block.height) + rankGap;
  }
  const mainSize = Math.max(0, cursor - rankGap);
  return {
    positions,
    width: direction === 'horizontal' ? Math.max(408, mainSize + padding) : Math.max(408, crossSize + padding * 2),
    height: direction === 'horizontal' ? Math.max(238, crossSize + header + padding) : Math.max(238, mainSize + padding),
    direction,
  };
}

export function chooseLayout(build, options = {}) {
  const mode = layoutMode(options);
  if (mode !== 'auto') return { ...build(mode), direction: mode, mode };
  const viewport = { width: finite(options.viewport?.width, 1200), height: finite(options.viewport?.height, 780) };
  const target = viewport.width / viewport.height;
  const horizontal = build('horizontal'), vertical = build('vertical');
  const score = layout => {
    const overflow = Math.max(0, layout.width - 20000) + Math.max(0, layout.height - 20000);
    // Maximize the readable overview, then prefer the viewport's reading direction.
    return Math.abs(Math.log((layout.width / layout.height) / target)) + overflow + Math.sqrt(layout.width * layout.height) / 100000;
  };
  const difference = score(horizontal) - score(vertical);
  const direction = Math.abs(difference) < .02 ? (target >= 1 ? 'horizontal' : 'vertical') : difference < 0 ? 'horizontal' : 'vertical';
  return { ...(direction === 'horizontal' ? horizontal : vertical), direction, mode };
}
