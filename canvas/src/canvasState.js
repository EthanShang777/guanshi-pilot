import { normalizeSources } from './researchSources.js';
import { RESEARCH_ROLES } from '../shared/research-contract.js';

export const KINDS = {
  insight: { label: '判断', width: 380, height: 180, placeholder: '留下一个值得反复思考的判断。' },
  note: { label: '笔记', width: 280, height: 170, placeholder: '一个想法，也可以还没有答案。' },
  source: { label: '材料', width: 300, height: 200, placeholder: '记下原文、观察或证据。' },
  question: { label: '问题', width: 300, height: 180, placeholder: '还有什么值得继续问？' },
  method: { label: '方法', width: 340, height: 190, placeholder: '下次遇到类似问题，可以怎样判断？' },
  frame: { label: '区域', width: 560, height: 360, placeholder: '给这组想法一个名字' },
};

export const uid = (prefix = 'n') => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`}`;

const normalizeCandidateText = value => String(value || '').replace(/\s+/g, ' ').trim();
const validCandidateId = value => typeof value === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value);

// The wording belongs to the researcher; adoption belongs to the source identity.
export function isCandidateAccepted(board, candidate) {
  const nodes = board?.nodes || [];
  const hasIdentity = validCandidateId(candidate?.id);
  if (hasIdentity && nodes.some(node => node.data?.sourceCandidateId === candidate.id)) return true;
  const text = normalizeCandidateText(candidate?.claim || candidate?.text);
  return Boolean(text) && nodes.some(node => node.data?.kind !== 'frame' && (!hasIdentity || !node.data?.sourceCandidateId) && normalizeCandidateText(node.data?.text) === text);
}

// Migrate a legacy text match during its first edit, without guessing ambiguous origins.
export function withCandidateIdentity(node, candidates = []) {
  if (node.data?.sourceCandidateId || node.data?.kind === 'frame') return node;
  const text = normalizeCandidateText(node.data?.text);
  if (!text) return node;
  const matches = new Set(candidates.filter(candidate => validCandidateId(candidate.id) && normalizeCandidateText(candidate.claim || candidate.text) === text).map(candidate => candidate.id));
  if (matches.size !== 1) return node;
  return { ...node, data: { ...node.data, sourceCandidateId: [...matches][0] } };
}

export function emptyBoard(id = 'default', title = '未命名画布') {
  return { id, title, question: '', revision: 0, updatedAt: '', nodes: [], edges: [], viewport: { x: 0, y: 0, zoom: 1 } };
}

export function makeNode(kind = 'note', position = { x: 0, y: 0 }, data = {}) {
  const spec = KINDS[kind] || KINDS.note;
  return fitNodeText({
    id: uid(kind), type: kind === 'frame' ? 'frame' : 'research', position,
    data: { kind, text: data.text ?? '', ...data },
    style: { width: spec.width, height: spec.height },
  }, data.text ?? '');
}

// Grow only when text is created or edited; never rearrange a saved layout on load.
export function fitNodeText(node, text) {
  const next = { ...node, data: { ...node.data, text } };
  if (node.type === 'frame' || !text) return next;
  const metrics = node.data.sourceGraphId ? { insight: [19, 1.6], question: [19, 1.6], method: [19, 1.6], source: [19, 1.6], note: [19, 1.6] } : { insight: [30, 1.55], question: [24, 1.55], method: [22, 1.65], source: [16, 1.85], note: [15, 1.9] };
  const [font, leading] = metrics[node.data.kind] || metrics.note;
  const width = node.width || node.style?.width || 300;
  const capacity = Math.max(4, (width - 58) / (font * 1.04));
  const lines = text.split('\n').reduce((count, line) => count + Math.max(1, Math.ceil([...line].reduce((n, c) => n + (c.codePointAt(0) > 255 ? 1 : .58), 0) / capacity)), 0);
  const height = Math.max(node.height || node.style?.height || 180, Math.min(720, Math.ceil(lines * font * leading + 102)));
  return { ...next, ...(node.height ? { height } : {}), style: { ...node.style, height } };
}

export function cleanBoard(board) {
  return {
    id: board.id, title: board.title || '未命名画布', question: board.question || '',
    revision: board.revision || 0, updatedAt: board.updatedAt || '',
    nodes: board.nodes.map(node => ({
      id: node.id, type: node.data.kind === 'frame' ? 'frame' : 'research',
      position: { x: node.position.x, y: node.position.y }, data: { ...node.data, ...(Array.isArray(node.data.sources) ? { sources: node.data.sources.map(source => ({ ...source })) } : {}) },
      style: { width: node.width || node.style?.width || KINDS[node.data.kind]?.width || 300, height: node.height || node.style?.height || KINDS[node.data.kind]?.height || 180 },
      ...(node.parentId ? { parentId: node.parentId } : {}),
    })),
    edges: board.edges.map(edge => ({ id: edge.id, source: edge.source, target: edge.target, ...(edge.label ? { label: String(edge.label) } : {}), ...(edge.sourceHandle ? { sourceHandle: edge.sourceHandle } : {}), ...(edge.targetHandle ? { targetHandle: edge.targetHandle } : {}), ...(edge.data ? { data: { ...edge.data } } : {}) })),
    viewport: { ...board.viewport },
  };
}

export function absolutePosition(node, nodes, visited = new Set()) {
  if (!node?.parentId || visited.has(node.id)) return node?.position || { x: 0, y: 0 };
  visited.add(node.id);
  const parent = nodes.find(item => item.id === node.parentId);
  if (!parent) return node.position;
  const p = absolutePosition(parent, nodes, visited);
  return { x: p.x + node.position.x, y: p.y + node.position.y };
}

export function nodeBounds(nodes, allNodes = nodes) {
  if (!nodes.length) return { x: 0, y: 0, width: 0, height: 0 };
  const points = nodes.map(node => ({ ...absolutePosition(node, allNodes), width: node.width || node.style?.width || 300, height: node.height || node.style?.height || 180 }));
  const x = Math.min(...points.map(p => p.x));
  const y = Math.min(...points.map(p => p.y));
  return { x, y, width: Math.max(...points.map(p => p.x + p.width)) - x, height: Math.max(...points.map(p => p.y + p.height)) - y };
}

function selectedRoots(nodes, ids) {
  const chosen = new Set(ids);
  const byId = new Map(nodes.map(node => [node.id, node]));
  return nodes.filter(node => {
    if (!chosen.has(node.id)) return false;
    const seen = new Set([node.id]);
    let parentId = node.parentId;
    while (parentId && !seen.has(parentId)) {
      if (chosen.has(parentId)) return false;
      seen.add(parentId);
      parentId = byId.get(parentId)?.parentId;
    }
    return true;
  });
}

function parentsFirst(nodes) {
  const byId = new Map(nodes.map(node => [node.id, node]));
  const result = [], visited = new Set(), visiting = new Set();
  const visit = node => {
    if (visited.has(node.id)) return;
    if (visiting.has(node.id)) throw new Error('区域嵌套形成循环，请检查导入文件。');
    visiting.add(node.id);
    const parent = node.parentId && byId.get(node.parentId);
    if (parent) visit(parent);
    visiting.delete(node.id);
    visited.add(node.id);
    result.push(node);
  };
  nodes.forEach(visit);
  return result;
}

export function addCandidate(board, candidate, near) {
  if (isCandidateAccepted(board, candidate)) return board;
  const focus = board.nodes.filter(n => n.selected);
  const bounds = focus.length ? nodeBounds(focus, board.nodes) : null;
  const p = near || (bounds ? { x: bounds.x + bounds.width + 72, y: bounds.y } : { x: 100, y: 100 });
  // A new thought stays near the user's focus. Existing positions are never changed.
  const siblings = board.nodes.filter(n => Math.abs(absolutePosition(n, board.nodes).x - p.x) < 100 && Math.abs(absolutePosition(n, board.nodes).y - p.y) < 90);
  const kind = Object.hasOwn(KINDS, candidate.kind) && candidate.kind !== 'frame' ? candidate.kind : 'insight';
  const node = makeNode(kind, { x: p.x + siblings.length * 36, y: p.y + siblings.length * 52 }, {
    text: candidate.claim || candidate.text || '', evidence: candidate.evidence || '',
    sourceTitle: candidate.sourceTitle || '', sourceUrl: candidate.sourceUrl || '', scope: candidate.scope || '',
    ...(validCandidateId(candidate.id) ? { sourceCandidateId: candidate.id } : {}),
    ...(Array.isArray(candidate.sources) ? { sources: normalizeSources(candidate.sources, { maximum: 12 }) } : {}),
  });
  return { ...board, nodes: [...board.nodes.map(n => ({ ...n, selected: false })), { ...node, selected: true }] };
}

export function removeNodes(board, ids) {
  const remove = new Set(ids);
  // Deleting a region releases its contents rather than silently deleting them.
  const nodes = board.nodes.filter(n => !remove.has(n.id)).map(n => {
    let next = n;
    if (remove.has(n.data?.leadNodeId)) {
      const { leadNodeId, ...data } = n.data;
      next = { ...n, data };
    }
    if (n.parentId && remove.has(n.parentId)) {
      const { parentId, ...rest } = next;
      return { ...rest, position: absolutePosition(n, board.nodes) };
    }
    return next;
  });
  return { ...board, nodes, edges: board.edges.filter(e => !remove.has(e.source) && !remove.has(e.target)) };
}

export function duplicateNodes(board, ids) {
  const selected = new Set(ids);
  const children = new Map();
  board.nodes.forEach(node => {
    if (node.parentId) children.set(node.parentId, [...(children.get(node.parentId) || []), node.id]);
  });
  const pending = [...selected];
  for (let index = 0; index < pending.length; index++) {
    for (const childId of children.get(pending[index]) || []) {
      if (!selected.has(childId)) { selected.add(childId); pending.push(childId); }
    }
  }
  const originals = parentsFirst(board.nodes.filter(n => selected.has(n.id)));
  const mapping = new Map(originals.map(n => [n.id, uid(n.data.kind)]));
  const copies = originals.map(n => {
    const parentCopied = n.parentId && mapping.has(n.parentId);
    const pos = parentCopied ? n.position : absolutePosition(n, board.nodes);
    const copy = { ...n, id: mapping.get(n.id), selected: true, data: { ...n.data }, position: { x: pos.x + (parentCopied ? 0 : 48), y: pos.y + (parentCopied ? 0 : 48) } };
    if (n.data.leadNodeId) {
      if (mapping.has(n.data.leadNodeId)) copy.data.leadNodeId = mapping.get(n.data.leadNodeId);
      else delete copy.data.leadNodeId;
    }
    delete copy.parentId;
    if (parentCopied) copy.parentId = mapping.get(n.parentId);
    return copy;
  });
  return {
    ...board, nodes: [...board.nodes.map(n => ({ ...n, selected: false })), ...copies],
    edges: [...board.edges, ...board.edges.filter(e => mapping.has(e.source) && mapping.has(e.target)).map(e => ({ ...e, id: uid('edge'), source: mapping.get(e.source), target: mapping.get(e.target), ...(e.data ? { data: { ...e.data } } : {}) }))],
  };
}

export function groupNodes(board, ids) {
  const nodes = selectedRoots(board.nodes, ids);
  if (!nodes.length) return board;
  const bounds = nodeBounds(nodes, board.nodes);
  const frame = makeNode('frame', { x: bounds.x - 36, y: bounds.y - 72 }, { text: '一组相关的想法' });
  frame.style = { width: bounds.width + 72, height: bounds.height + 108 };
  const topIds = new Set(nodes.map(n => n.id));
  return { ...board, nodes: [frame, ...board.nodes.map(n => {
    if (!topIds.has(n.id)) return { ...n, selected: false };
    const p = absolutePosition(n, board.nodes);
    return { ...n, parentId: frame.id, position: { x: p.x - frame.position.x, y: p.y - frame.position.y }, selected: false };
  })].map(n => n.id === frame.id ? { ...n, selected: true } : n) };
}

export function ungroupNodes(board, ids) {
  const groups = new Set(ids.filter(id => board.nodes.find(n => n.id === id)?.data.kind === 'frame'));
  if (!groups.size) board.nodes.forEach(n => { if (ids.includes(n.id) && n.parentId) groups.add(n.parentId); });
  if (!groups.size) return board;
  return removeNodes(board, [...groups]);
}

export function arrangeSelection(board, ids) {
  const selected = selectedRoots(board.nodes, ids);
  if (selected.length < 2) return board;
  const bounds = nodeBounds(selected, board.nodes);
  const columns = Math.ceil(Math.sqrt(selected.length));
  const maxW = Math.max(...selected.map(n => n.width || n.style?.width || 300));
  const maxH = Math.max(...selected.map(n => n.height || n.style?.height || 180));
  const positions = new Map(selected.map((n, i) => [n.id, { x: bounds.x + (i % columns) * (maxW + 52), y: bounds.y + Math.floor(i / columns) * (maxH + 52) }]));
  return { ...board, nodes: board.nodes.map(n => {
    if (!positions.has(n.id)) return n;
    const p = positions.get(n.id);
    const parent = n.parentId && board.nodes.find(item => item.id === n.parentId);
    const parentPosition = parent ? absolutePosition(parent, board.nodes) : { x: 0, y: 0 };
    return { ...n, position: { x: p.x - parentPosition.x, y: p.y - parentPosition.y } };
  }) };
}

export function validateImport(input) {
  const data = input?.board || input;
  if (!data || typeof data !== 'object') throw new Error('这个文件不包含可识别的画布。');
  if (!Array.isArray(data.nodes) || !Array.isArray(data.edges)) throw new Error('这个文件不包含可识别的画布节点与连线。');
  if (data.nodes.length > 1000 || data.edges.length > 3000) throw new Error('单次导入请控制在 1000 个节点、3000 条连线以内。');
  const nodeIds = new Set();
  const nodes = data.nodes.map(n => {
    if (!n.id || nodeIds.has(n.id)) throw new Error('节点标识缺失或重复。');
    if (!Number.isFinite(n.position?.x) || !Number.isFinite(n.position?.y)) throw new Error('有节点缺少有效的位置。');
    nodeIds.add(n.id);
    const kind = Object.hasOwn(KINDS, n.data?.kind) ? n.data.kind : 'note';
    const node = makeNode(kind, { x: n.position.x, y: n.position.y });
    node.id = String(n.id);
    node.data = { kind, text: String(n.data?.text || ''), evidence: String(n.data?.evidence || ''), sourceTitle: String(n.data?.sourceTitle || ''), sourceUrl: String(n.data?.sourceUrl || ''), scope: String(n.data?.scope || '') };
    if (Object.prototype.hasOwnProperty.call(n.data || {}, 'detail')) {
      if (typeof n.data.detail !== 'string' || n.data.detail.length > 20000 || n.data.detail.includes('\u0000')) throw new Error('节点的完整说明须为不超过 20000 字的文本。');
      node.data.detail = n.data.detail;
    }
    if (Object.hasOwn(n.data || {}, 'researchRole')) {
      if (kind === 'frame' || !RESEARCH_ROLES.includes(n.data.researchRole)) throw new Error('节点的研究角色无效。');
      node.data.researchRole = n.data.researchRole;
    }
    if (Object.hasOwn(n.data || {}, 'leadNodeId')) {
      if (kind !== 'frame' || !validCandidateId(n.data.leadNodeId)) throw new Error('区域的核心判断标识无效。');
      node.data.leadNodeId = n.data.leadNodeId;
    }
    for (const [key, choices] of [['layoutDirection', ['horizontal', 'vertical']], ['layoutMode', ['auto', 'horizontal', 'vertical']]]) if (Object.prototype.hasOwnProperty.call(n.data || {}, key)) {
      if (kind !== 'frame' || !choices.includes(n.data[key])) throw new Error('布局方向仅支持区域的自动、横向或竖向布局。');
      node.data[key] = n.data[key];
    }
    if (Object.prototype.hasOwnProperty.call(n.data || {}, 'sources')) node.data.sources = normalizeSources(n.data.sources, { strict: true, maximum: 12 });
    if (Object.prototype.hasOwnProperty.call(n.data || {}, 'sourceCandidateId')) {
      if (!validCandidateId(n.data.sourceCandidateId)) throw new Error('候选来源标识须为 1–128 位字母、数字或 . _ : -，并以字母或数字开头。');
      node.data.sourceCandidateId = n.data.sourceCandidateId;
    }
    for (const key of ['sourceGraphId', 'sourceGraphTurnId', 'sourceGraphSectionId']) if (Object.prototype.hasOwnProperty.call(n.data || {}, key)) {
      if (!validCandidateId(n.data[key])) throw new Error('逻辑图来源标识无效。');
      node.data[key] = n.data[key];
    }
    for (const key of ['width', 'height']) {
      const value = n[key] ?? n.style?.[key];
      if (value !== undefined) {
        const size = Number(value);
        if (!Number.isFinite(size) || size < 24 || size > 20000) throw new Error('节点尺寸须在 24–20000 之间，请检查导入文件。');
        node.style[key] = size;
      }
    }
    if (n.parentId) node.parentId = String(n.parentId);
    return node;
  });
  const byId = new Map(nodes.map(node => [node.id, node]));
  for (const node of nodes) if (node.data.leadNodeId) {
    const lead = byId.get(node.data.leadNodeId);
    // Grouping is user-owned. A moved lead can be hidden by the overview without blocking saves.
    if (!lead || lead.data.kind === 'frame' || (node.data.sourceGraphId && lead.data.sourceGraphId !== node.data.sourceGraphId)) throw new Error('区域的核心判断必须引用本画布中同一逻辑图的卡片。');
  }
  nodes.forEach(n => { if (n.parentId && (!nodeIds.has(n.parentId) || n.parentId === n.id)) delete n.parentId; });
  for (const n of nodes) {
    const seen = new Set([n.id]);
    let p = n.parentId;
    while (p) {
      if (seen.has(p)) throw new Error('区域嵌套形成循环，请检查导入文件。');
      seen.add(p); p = nodes.find(x => x.id === p)?.parentId;
    }
  }
  const orderedNodes = parentsFirst(nodes);
  const edges = data.edges.filter(e => nodeIds.has(e.source) && nodeIds.has(e.target) && e.source !== e.target).map(e => {
    if (e.data && (!validCandidateId(e.data.sourceGraphId) || !['stated', 'inferred'].includes(e.data.basis) || typeof e.data.reason !== 'string' || e.data.reason.length > 800 || e.data.reason.includes('\u0000') || Object.keys(e.data).some(key => !['sourceGraphId', 'basis', 'reason', 'mechanism'].includes(key)))) throw new Error('逻辑图的关系依据格式无效。');
    if (e.data && Object.hasOwn(e.data, 'mechanism') && (typeof e.data.mechanism !== 'string' || !e.data.mechanism.trim() || e.data.mechanism.length > 40 || e.data.mechanism.includes('\u0000'))) throw new Error('逻辑图的关系机制须为 1–40 字的文本。');
    return {
      id: uid('edge'), source: String(e.source), target: String(e.target),
      ...(e.label ? { label: String(e.label) } : {}),
      ...(e.sourceHandle ? { sourceHandle: String(e.sourceHandle) } : {}),
      ...(e.targetHandle ? { targetHandle: String(e.targetHandle) } : {}),
      ...(e.data ? { data: { ...e.data } } : {}),
    };
  });
  const viewport = data.viewport && Number.isFinite(data.viewport.x) && Number.isFinite(data.viewport.y) && data.viewport.zoom >= .05 && data.viewport.zoom <= 8 ? { ...data.viewport } : { x: 0, y: 0, zoom: 1 };
  return { ...emptyBoard(uid('board'), `${String(data.title || '导入画布')} · 导入`), question: String(data.question || ''), nodes: orderedNodes, edges, viewport };
}

export function demoBoard() {
  const board = emptyBoard(uid('board'), '同一句话，不同的问题');
  board.question = '演示 · 一个结论，究竟在哪些条件下成立？以下材料来自虚构访谈。';
  const a = makeNode('insight', { x: 485, y: 90 }, { text: '同一句抱怨，\n可能指向不同问题。', evidence: '虚构研究访谈：5 位受访者都说找资料费时。进一步追问，2 位耗时在检索，3 位耗时在核对来源。', scope: '这 5 个案例提示任务环节可能不同，不足以估计整体研究人群的需求分布。', sourceTitle: '虚构研究访谈 · 初步判断' });
  a.style = { width: 440, height: 224 };
  const b = makeNode('source', { x: 90, y: 180 }, { text: '“找资料太费时间。”\n\n2 人在检索，\n3 人在核对来源。', sourceTitle: '虚构访谈 · 5 位研究者', evidence: '5 位受访者都提到找资料费时；追问后，2 位描述的瓶颈是检索，3 位描述的瓶颈是来源核对。全部数据仅用于演示。' });
  b.style = { width: 300, height: 230 };
  const c = makeNode('note', { x: 530, y: 420 }, { text: '把“费时”拆开来看：\n找到 → 核对 → 判断\n\n先确定问题发生在哪一步。', evidence: '受访者使用了相同表述，但进一步描述了不同的耗时环节。', sourceTitle: '从原文出发的研究笔记' });
  c.style = { width: 315, height: 210 };
  const d = makeNode('question', { x: 45, y: 70 }, { text: '换一个研究任务，\n瓶颈还相同吗？', evidence: '现有访谈只反映 5 人各自描述的经历，没有覆盖同一人处理不同任务的情况。', scope: '下一次验证：观察同一研究者完成不同任务，记录每个环节的时间。' });
  d.style = { width: 300, height: 190 };
  const frame = makeNode('frame', { x: 1010, y: 130 }, { text: '留给下一次验证' });
  frame.style = { width: 390, height: 300 };
  d.parentId = frame.id;
  const e = makeNode('method', { x: 115, y: 590 }, { text: '听见共同抱怨后，\n再追问一次具体过程。', evidence: '方法候选：请受访者回顾最近一次任务，指出耗时步骤、使用材料与结束标准，再比较不同人的瓶颈。', scope: '适用于模糊需求的探索。访谈回忆仍可能有偏差，可结合实际操作观察验证。', sourceTitle: '可复用方法 · 持续修订' });
  e.style = { width: 370, height: 215 };
  const f = makeNode('source', { x: 970, y: 550 }, { text: '“找到很多了，\n但我不知道该信哪一份。”', sourceTitle: '虚构访谈 · 一位受访者原话', evidence: '这句话解释了其中一位受访者为什么把来源核对描述成“找资料费时”。它不能代表其他受访者的动机。', scope: '反向提醒：增加搜索结果，可能无法改善这类困难。' });
  f.style = { width: 330, height: 190 };
  board.nodes = [frame, a, b, c, d, e, f];
  board.edges = [{ id: uid('edge'), source: b.id, target: a.id, label: '依据' }, { id: uid('edge'), source: a.id, target: d.id, label: '待验证' }];
  board.viewport = { x: 60, y: 24, zoom: .82 };
  return board;
}
