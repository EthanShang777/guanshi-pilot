import { RESEARCH_ROLES } from '../shared/research-contract.js';

export const MAX_BODY_BYTES = 2 * 1024 * 1024;
export const MAX_NODES = 1000;
export const MAX_EDGES = 3000;
export const RESEARCH_STALE_MS = 300000;

export class StoreError extends Error {
  constructor(status, code, message, details = {}) {
    super(message);
    this.name = 'StoreError';
    this.status = status;
    this.code = code;
    Object.assign(this, details);
  }
}

const fail = (message) => { throw new StoreError(400, 'INVALID_BOARD', message); };
const plain = (value) => value !== null && typeof value === 'object' && !Array.isArray(value);
const own = (value, key) => Object.prototype.hasOwnProperty.call(value, key);
const kinds = new Set(['insight', 'note', 'source', 'question', 'method', 'frame']);

function object(value, label, keys) {
  if (!plain(value)) fail(`${label}必须是对象。`);
  for (const key of Object.keys(value)) if (!keys.includes(key)) fail(`${label}包含不支持的字段：${key}`);
  return value;
}

export function validateId(value, label = 'ID') {
  if (typeof value !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(value)) fail(`${label}须为 1–128 位字母、数字或 . _ : -，并以字母或数字开头。`);
  return value;
}

function text(value, label, maximum, minimum = 0) {
  if (typeof value !== 'string' || value.length > maximum || value.length < minimum || value.includes('\u0000')) fail(`${label}须为 ${minimum}–${maximum} 个字符的文本。`);
  return value;
}

function number(value, label, minimum, maximum) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < minimum || value > maximum) fail(`${label}须为 ${minimum}–${maximum} 范围内的有限数值。`);
  return value;
}

function revision(value, label = '版本') {
  if (!Number.isSafeInteger(value) || value < 0 || value >= Number.MAX_SAFE_INTEGER) fail(`${label}须为非负安全整数。`);
  return value;
}

export function validateSourceUrl(value) {
  if (value === '') return '';
  text(value, '来源链接', 2048, 1);
  let parsed;
  try { parsed = new URL(value); } catch { fail('来源链接须为完整的 http 或 https 地址。'); }
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) fail('来源链接仅支持不含登录凭据的 http 或 https 地址。');
  return parsed.href;
}

export function validateSources(value, maximum = 12) {
  if (!Array.isArray(value) || value.length > maximum) fail(`来源须为最多 ${maximum} 项的数组。`);
  const ids = new Set();
  return value.map((source, index) => {
    object(source, `来源 ${index + 1}`, ['id', 'title', 'url']);
    const id = validateId(source.id, `来源 ${index + 1} ID`);
    if (ids.has(id)) fail('来源 ID 不能重复。');
    ids.add(id);
    const url = validateSourceUrl(source.url);
    if (!url) fail('来源链接不能为空。');
    const title = text(source.title, `来源 ${index + 1}标题`, 1000).trim() || new URL(url).hostname;
    return { id, title, url };
  });
}

function position(value, label) {
  object(value, label, ['x', 'y']);
  return { x: number(value.x, `${label}.x`, -10000000, 10000000), y: number(value.y, `${label}.y`, -10000000, 10000000) };
}

function node(value, index) {
  const label = `节点 ${index + 1}`;
  object(value, label, ['id', 'type', 'position', 'data', 'width', 'height', 'style', 'parentId']);
  const id = validateId(value.id, `${label} ID`);
  if (!['research', 'frame'].includes(value.type)) fail(`${label}类型无效。`);
  object(value.data, `${label}内容`, ['kind', 'text', 'detail', 'evidence', 'sourceTitle', 'sourceUrl', 'scope', 'sourceCandidateId', 'sources', 'sourceGraphId', 'sourceGraphTurnId', 'sourceGraphSectionId', 'layoutDirection', 'layoutMode', 'leadNodeId', 'researchRole']);
  if (!kinds.has(value.data.kind) || ((value.type === 'frame') !== (value.data.kind === 'frame'))) fail(`${label}内容类型与节点类型不一致。`);
  const data = { kind: value.data.kind, text: text(value.data.text, `${label}正文`, 20000) };
  for (const [key, limit] of [['detail', 20000], ['evidence', 40000], ['sourceTitle', 1000], ['scope', 5000]]) if (own(value.data, key)) data[key] = text(value.data[key], `${label}.${key}`, limit);
  if (own(value.data, 'researchRole')) {
    if (value.type === 'frame' || !RESEARCH_ROLES.includes(value.data.researchRole)) fail(`${label}的研究角色无效。`);
    data.researchRole = value.data.researchRole;
  }
  if (own(value.data, 'leadNodeId')) {
    if (value.type !== 'frame') fail(`${label}只有区域可以指定核心判断。`);
    data.leadNodeId = validateId(value.data.leadNodeId, `${label}核心判断 ID`);
  }
  for (const [key, choices] of [['layoutDirection', ['horizontal', 'vertical']], ['layoutMode', ['auto', 'horizontal', 'vertical']]]) if (own(value.data, key)) {
    if (value.type !== 'frame' || !choices.includes(value.data[key])) fail(`${label}.${key}仅支持区域的有效布局方向。`);
    data[key] = value.data[key];
  }
  if (own(value.data, 'sourceUrl')) data.sourceUrl = validateSourceUrl(value.data.sourceUrl);
  if (own(value.data, 'sourceCandidateId')) data.sourceCandidateId = validateId(value.data.sourceCandidateId, `${label}来源候选 ID`);
  for (const key of ['sourceGraphId', 'sourceGraphTurnId', 'sourceGraphSectionId']) if (own(value.data, key)) data[key] = validateId(value.data[key], `${label}.${key}`);
  if (own(value.data, 'sources')) data.sources = validateSources(value.data.sources);
  const normalized = { id, type: value.type, position: position(value.position, `${label}位置`), data };
  for (const key of ['width', 'height']) if (own(value, key)) normalized[key] = number(value[key], `${label}.${key}`, 24, 20000);
  if (own(value, 'style')) {
    object(value.style, `${label}尺寸样式`, ['width', 'height']);
    normalized.style = {};
    for (const key of ['width', 'height']) if (own(value.style, key)) normalized.style[key] = number(value.style[key], `${label}.style.${key}`, 24, 20000);
  }
  if (own(value, 'parentId')) normalized.parentId = validateId(value.parentId, `${label}父级 ID`);
  return normalized;
}

export function validateBoard(value) {
  object(value, '画布', ['id', 'title', 'question', 'revision', 'updatedAt', 'nodes', 'edges', 'viewport']);
  if (!Array.isArray(value.nodes) || value.nodes.length > MAX_NODES) fail(`每张画布最多支持 ${MAX_NODES} 个节点。`);
  if (!Array.isArray(value.edges) || value.edges.length > MAX_EDGES) fail(`每张画布最多支持 ${MAX_EDGES} 条关系。`);
  const nodes = value.nodes.map(node);
  const byId = new Map(nodes.map((item) => [item.id, item]));
  if (byId.size !== nodes.length) fail('节点 ID 不能重复。');
  for (const item of nodes) {
    if (item.data.leadNodeId) {
      const lead = byId.get(item.data.leadNodeId);
      // Do not constrain current parentage: users can move cards between regions.
      if (!lead || lead.type === 'frame' || (item.data.sourceGraphId && lead.data.sourceGraphId !== item.data.sourceGraphId)) fail('区域的核心判断必须引用本画布中同一逻辑图的卡片。');
    }
    if (item.parentId && (!byId.has(item.parentId) || byId.get(item.parentId).type !== 'frame')) fail('节点的父级必须是本画布中存在的分组。');
    const ancestors = new Set([item.id]);
    let current = item;
    while (current.parentId) {
      if (ancestors.has(current.parentId)) fail('分组不能循环嵌套或包含自身。');
      ancestors.add(current.parentId);
      current = byId.get(current.parentId);
      if (!current) fail('分组引用不存在。');
    }
  }
  const edgeIds = new Set();
  const edges = value.edges.map((item, index) => {
    const label = `关系 ${index + 1}`;
    object(item, label, ['id', 'source', 'target', 'label', 'sourceHandle', 'targetHandle', 'data']);
    const id = validateId(item.id, `${label} ID`);
    if (edgeIds.has(id)) fail('关系 ID 不能重复。');
    edgeIds.add(id);
    const source = validateId(item.source, `${label}起点`), target = validateId(item.target, `${label}终点`);
    if (!byId.has(source) || !byId.has(target)) fail('关系两端必须引用本画布中存在的节点。');
    const normalized = { id, source, target, ...(own(item, 'label') ? { label: text(item.label, `${label}说明`, 500) } : {}) };
    if (own(item, 'data')) {
      object(item.data, `${label}生成依据`, ['sourceGraphId', 'basis', 'reason', 'mechanism']);
      if (!['stated', 'inferred'].includes(item.data.basis)) fail(`${label}的依据类型无效。`);
      normalized.data = { sourceGraphId: validateId(item.data.sourceGraphId, `${label}来源逻辑图 ID`), basis: item.data.basis, reason: text(item.data.reason, `${label}关系依据`, 800) };
      if (own(item.data, 'mechanism')) {
        const mechanism = text(item.data.mechanism, `${label}关系机制`, 40, 1);
        if (!mechanism.trim()) fail(`${label}关系机制不能为空。`);
        normalized.data.mechanism = mechanism;
      }
    }
    for (const key of ['sourceHandle', 'targetHandle']) if (own(item, key)) normalized[key] = validateId(item[key], `${label}.${key}`);
    return normalized;
  });
  object(value.viewport, '画布视角', ['x', 'y', 'zoom']);
  const updatedAt = text(value.updatedAt, '更新时间', 64);
  if (updatedAt && !Number.isFinite(Date.parse(updatedAt))) fail('更新时间格式无效。');
  const normalized = {
    id: validateId(value.id, '画布 ID'), title: text(value.title, '画布标题', 240, 1), question: text(value.question, '研究问题', 4000),
    revision: revision(value.revision), updatedAt, nodes, edges,
    viewport: { ...position({ x: value.viewport.x, y: value.viewport.y }, '画布视角'), zoom: number(value.viewport.zoom, '缩放比例', 0.05, 8) },
  };
  if (new TextEncoder().encode(JSON.stringify(normalized)).byteLength > MAX_BODY_BYTES) throw new StoreError(413, 'PAYLOAD_TOO_LARGE', '画布数据不能超过 2 MiB。');
  return normalized;
}

export function validateSavePayload(value) {
  object(value, '保存请求', ['board', 'expectedRevision', 'mutationId']);
  return { board: validateBoard(value.board), expectedRevision: revision(value.expectedRevision, '预期版本'), mutationId: validateId(value.mutationId, '保存请求 ID') };
}

export function validateManagePayload(value) {
  object(value, '画布管理请求', ['boardId', 'action', 'title', 'expectedRevision', 'mutationId']);
  if (!['rename', 'trash', 'restore'].includes(value.action)) fail('画布管理操作无效。');
  if (value.action !== 'rename' && own(value, 'title')) fail('只有重命名操作可以提交标题。');
  const title = value.action === 'rename' ? text(value.title, '画布标题', 240, 1).trim() : undefined;
  if (value.action === 'rename' && !title) fail('画布标题不能为空。');
  return {
    boardId: validateId(value.boardId, '画布 ID'), action: value.action,
    ...(title === undefined ? {} : { title }),
    expectedRevision: revision(value.expectedRevision, '预期版本'), mutationId: validateId(value.mutationId, '管理请求 ID'),
  };
}

export function emptyBoard(id = 'default', title = '未命名画布') {
  return { id: validateId(id, '画布 ID'), title, question: '', revision: 0, updatedAt: '', nodes: [], edges: [], viewport: { x: 0, y: 0, zoom: 1 } };
}

function database(db) {
  if (!db || typeof db.prepare !== 'function') throw new StoreError(503, 'STORAGE_UNAVAILABLE', '持久化存储尚未就绪，请保留当前内容并稍后重试。');
  return db;
}

function owner(userId) {
  if (typeof userId !== 'string' || !userId.trim() || userId.length > 256) throw new StoreError(401, 'UNAUTHENTICATED', '请先使用你的账户登录观势。');
  return userId;
}

async function record(db, userId, id) {
  return database(db).prepare('SELECT document_json, deleted_at, last_mutation_id, last_mutation_fingerprint FROM kh_boards WHERE owner_id = ? AND id = ?').bind(owner(userId), validateId(id, '画布 ID')).first();
}

function rejectTrashed(row) {
  if (row?.deleted_at) throw new StoreError(410, 'BOARD_TRASHED', '这张画布已移到最近删除。请先恢复，再继续编辑或研究。', { deletedAt: row.deleted_at });
}

export async function assertBoardActive(db, userId, id) {
  const row = await database(db).prepare('SELECT deleted_at FROM kh_boards WHERE owner_id = ? AND id = ?').bind(owner(userId), validateId(id, '画布 ID')).first();
  rejectTrashed(row);
}

export async function getBoard(db, userId, id = 'default') {
  const row = await record(db, userId, id);
  rejectTrashed(row);
  return row ? JSON.parse(row.document_json) : emptyBoard(id);
}

export async function listBoards(db, userId, view = 'active') {
  if (!['active', 'trash'].includes(view)) throw new StoreError(400, 'INVALID_BOARD_VIEW', '画布列表仅支持 active 或 trash。');
  const condition = view === 'trash' ? 'deleted_at IS NOT NULL' : 'deleted_at IS NULL';
  const rows = await database(db).prepare(`SELECT id, title, revision, updated_at, deleted_at, json_array_length(document_json, '$.nodes') AS node_count FROM kh_boards WHERE owner_id = ? AND ${condition} ORDER BY updated_at DESC, id ASC`).bind(owner(userId)).all();
  return (rows.results ?? []).map((row) => ({ id: row.id, title: row.title, revision: row.revision, updatedAt: row.updated_at, deletedAt: row.deleted_at ?? null, nodeCount: row.node_count }));
}

async function fingerprint(value) {
  const result = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(value)));
  return Array.from(new Uint8Array(result), (byte) => byte.toString(16).padStart(2, '0')).join('');
}

function retryResult(row, mutationId, hash) {
  if (!row || row.last_mutation_id !== mutationId) return null;
  const board = JSON.parse(row.document_json);
  if (row.last_mutation_fingerprint !== hash) throw new StoreError(409, 'MUTATION_CONFLICT', '同一个变更请求 ID 已用于不同内容，请保留本地修改并重试。', { board, deletedAt: row.deleted_at ?? null });
  return board;
}

export async function saveBoard(db, userId, value) {
  const payload = validateSavePayload(value);
  database(db); owner(userId);
  const { board, expectedRevision, mutationId } = payload;
  const hash = await fingerprint(payload);
  const existing = await record(db, userId, board.id);
  rejectTrashed(existing);
  const retry = retryResult(existing, mutationId, hash);
  if (retry) return retry;
  const current = existing ? JSON.parse(existing.document_json) : emptyBoard(board.id);
  if (current.revision !== expectedRevision) throw new StoreError(409, 'REVISION_CONFLICT', '画布已在另一个窗口更新。你的本地修改仍应保留，请先比较最新版本。', { board: current });
  const saved = { ...board, revision: expectedRevision + 1, updatedAt: new Date().toISOString() };
  const document = JSON.stringify(saved);
  let returned;
  if (existing) {
    returned = await db.prepare('UPDATE kh_boards SET title = ?, revision = ?, updated_at = ?, document_json = ?, last_mutation_id = ?, last_mutation_fingerprint = ? WHERE owner_id = ? AND id = ? AND revision = ? AND deleted_at IS NULL RETURNING document_json')
      .bind(saved.title, saved.revision, saved.updatedAt, document, mutationId, hash, userId, saved.id, expectedRevision).first();
  } else {
    returned = await db.prepare('INSERT INTO kh_boards (owner_id, id, title, revision, updated_at, document_json, last_mutation_id, last_mutation_fingerprint) VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(owner_id, id) DO NOTHING RETURNING document_json')
      .bind(userId, saved.id, saved.title, saved.revision, saved.updatedAt, document, mutationId, hash).first();
  }
  if (returned) return JSON.parse(returned.document_json);
  const winner = await record(db, userId, board.id);
  rejectTrashed(winner);
  const repeated = retryResult(winner, mutationId, hash);
  if (repeated) return repeated;
  throw new StoreError(409, 'REVISION_CONFLICT', '保存期间画布有新修改。请保留本地内容并与最新版本比较。', { board: winner ? JSON.parse(winner.document_json) : emptyBoard(board.id) });
}

export async function manageBoard(db, userId, value) {
  const payload = validateManagePayload(value);
  database(db); owner(userId);
  const { boardId, action, title, expectedRevision, mutationId } = payload;
  const hash = await fingerprint(payload);
  const existing = await record(db, userId, boardId);
  const retry = retryResult(existing, mutationId, hash);
  if (retry) return { board: retry, deletedAt: existing.deleted_at ?? null };
  const current = existing ? JSON.parse(existing.document_json) : emptyBoard(boardId);
  if (current.revision !== expectedRevision) throw new StoreError(409, 'REVISION_CONFLICT', '画布已更新，请先读取最新版本再管理。', { board: current, deletedAt: existing?.deleted_at ?? null });
  if (action === 'restore') {
    if (!existing) throw new StoreError(404, 'BOARD_NOT_FOUND', '没有找到可恢复的画布。');
    if (!existing.deleted_at) throw new StoreError(409, 'BOARD_NOT_TRASHED', '这张画布没有被删除。', { board: current, deletedAt: null });
  } else rejectTrashed(existing);

  const now = new Date().toISOString();
  const activeAfter = new Date(Date.now() - RESEARCH_STALE_MS).toISOString();
  const deletedAt = action === 'trash' ? now : null;
  const saved = { ...current, ...(action === 'rename' ? { title } : {}), revision: expectedRevision + 1, updatedAt: now };
  // The reservation INSERT uses the reciprocal board predicate, so a delete and
  // a new research request cannot both win, including for an unsaved draft.
  const researchGuard = action === 'trash' ? " AND NOT EXISTS (SELECT 1 FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND status = 'streaming' AND updated_at >= ?)" : '';
  const guardValues = action === 'trash' ? [userId, boardId, activeAfter] : [];
  let returned;
  if (existing) {
    returned = await db.prepare(`UPDATE kh_boards SET title = ?, revision = ?, updated_at = ?, document_json = ?, deleted_at = ?, last_mutation_id = ?, last_mutation_fingerprint = ? WHERE owner_id = ? AND id = ? AND revision = ? AND deleted_at IS ?${researchGuard} RETURNING document_json, deleted_at`)
      .bind(saved.title, saved.revision, now, JSON.stringify(saved), deletedAt, mutationId, hash, userId, boardId, expectedRevision, existing.deleted_at ?? null, ...guardValues).first();
  } else {
    returned = await db.prepare(`INSERT INTO kh_boards (owner_id, id, title, revision, updated_at, document_json, deleted_at, last_mutation_id, last_mutation_fingerprint) SELECT ?, ?, ?, ?, ?, ?, ?, ?, ? WHERE 1 = 1${researchGuard} ON CONFLICT(owner_id, id) DO NOTHING RETURNING document_json, deleted_at`)
      .bind(userId, boardId, saved.title, saved.revision, now, JSON.stringify(saved), deletedAt, mutationId, hash, ...guardValues).first();
  }
  if (returned) return { board: JSON.parse(returned.document_json), deletedAt: returned.deleted_at ?? null };

  const winner = await record(db, userId, boardId);
  const repeated = retryResult(winner, mutationId, hash);
  if (repeated) return { board: repeated, deletedAt: winner.deleted_at ?? null };
  if (action !== 'restore') rejectTrashed(winner);
  if (action === 'trash') {
    const active = await db.prepare("SELECT id FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND status = 'streaming' AND updated_at >= ? LIMIT 1").bind(userId, boardId, activeAfter).first();
    if (active) throw new StoreError(409, 'RESEARCH_IN_PROGRESS', '这张画布仍在生成研究内容，请先停止或等待完成，再移到最近删除。');
  }
  throw new StoreError(409, 'REVISION_CONFLICT', '管理期间画布有新修改，请先读取最新版本。', { board: winner ? JSON.parse(winner.document_json) : emptyBoard(boardId), deletedAt: winner?.deleted_at ?? null });
}
