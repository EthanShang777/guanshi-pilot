import { safeSourceUrl } from './researchSources.js';

export const DEFAULT_ATTACHMENT_LIMITS = Object.freeze({ maxFileBytes: 10485760, maxFilesPerTurn: 3, maxTotalBytes: 12582912, extensions: ['.pdf', '.docx', '.pptx', '.txt', '.md', '.html', '.htm'] });
export const EMPTY_ATTACHMENTS = Object.freeze({ items: [], selectedIds: [], acceptedRequestIds: [], loaded: false, loading: false, error: '', notice: '' });

export function attachmentLimits(value) {
  const limits = { ...DEFAULT_ATTACHMENT_LIMITS };
  for (const key of ['maxFileBytes', 'maxFilesPerTurn', 'maxTotalBytes']) if (Number.isSafeInteger(value?.[key]) && value[key] > 0) limits[key] = value[key];
  if (Array.isArray(value?.extensions)) {
    const extensions = [...new Set(value.extensions.filter(extension => typeof extension === 'string' && /^\.[a-z0-9]{1,8}$/.test(extension)))];
    if (extensions.length) limits.extensions = extensions;
  }
  return limits;
}

export function fileSizeLabel(bytes) {
  if (!Number.isFinite(bytes) || bytes < 0) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1048576) return `${Math.round(bytes / 1024)} KB`;
  return `${Number((bytes / 1048576).toFixed(1))} MB`;
}

export function attachmentFileError(file, rawLimits) {
  const limits = attachmentLimits(rawLimits);
  if (!file || typeof file.name !== 'string' || !file.name.trim()) return '没有读取到有效文件，请重新选择。';
  const extension = file.name.toLowerCase().match(/\.[^.]+$/)?.[0];
  if (!limits.extensions.includes(extension)) return '暂不支持这种格式。请使用 PDF、Word、PPT、TXT、Markdown 或 HTML 文档。';
  if (!Number.isSafeInteger(file.size) || file.size <= 0) return '文件为空，无法作为研究材料。';
  if (file.size > limits.maxFileBytes) return `单个文件最多 ${fileSizeLabel(limits.maxFileBytes)}，请压缩或拆分后添加。`;
  return '';
}

export function safeAttachmentUrl(value, id, origin = globalThis.location?.origin) {
  const safe = safeSourceUrl(value);
  if (!safe || typeof id !== 'string') return null;
  const url = new URL(safe);
  if (origin && url.origin !== origin) return null;
  if (url.pathname !== `/api/research/attachments/${encodeURIComponent(id)}/content` || url.search || url.hash) return null;
  return safe;
}

export function normalizeAttachment(item, boardId, origin = globalThis.location?.origin) {
  if (!item || typeof item !== 'object' || item.status !== 'ready' || typeof item.id !== 'string' || !/^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/.test(item.id) || typeof item.boardId !== 'string' || (boardId && item.boardId !== boardId) || typeof item.name !== 'string' || !item.name.trim() || !Number.isSafeInteger(item.size) || item.size < 0) return null;
  return { id: item.id, boardId: item.boardId, name: item.name, mimeType: typeof item.mimeType === 'string' ? item.mimeType : '', size: item.size, createdAt: typeof item.createdAt === 'string' ? item.createdAt : '', url: safeAttachmentUrl(item.url, item.id, origin), status: 'ready' };
}

export function normalizeAttachments(items, boardId, origin) {
  return [...new Map((Array.isArray(items) ? items : []).map(item => normalizeAttachment(item, boardId, origin)).filter(Boolean).map(item => [item.id, item])).values()];
}

export function selectAttachmentIds(items, currentIds, requestedIds, rawLimits) {
  const limits = attachmentLimits(rawLimits);
  const byId = new Map(items.map(item => [item.id, item]));
  const ids = [...new Set(currentIds)].filter(id => byId.has(id));
  const rejected = [];
  let totalBytes = ids.reduce((sum, id) => sum + byId.get(id).size, 0);
  for (const id of [...new Set(requestedIds)]) {
    if (ids.includes(id)) continue;
    const item = byId.get(id);
    let reason = !item ? '这份材料尚未载入，请刷新材料列表。' : attachmentFileError(item, limits);
    if (!reason && ids.length >= limits.maxFilesPerTurn) reason = `每轮最多使用 ${limits.maxFilesPerTurn} 份材料，其余文件仍保存在材料列表中。`;
    if (!reason && totalBytes + item.size > limits.maxTotalBytes) reason = `本轮材料合计最多 ${fileSizeLabel(limits.maxTotalBytes)}，请先移出部分文件。`;
    if (reason) { rejected.push({ id, reason }); continue; }
    ids.push(id); totalBytes += item.size;
  }
  return { ids, totalBytes, rejected, notice: rejected[0]?.reason || '' };
}

/** Every action carries its original board ID; loading a directory never selects it. */
export function reduceAttachmentState(state, boardId, action) {
  const current = state[boardId] || EMPTY_ATTACHMENTS;
  let next = current;
  if (action.type === 'loading') next = { ...current, loading: true, error: '' };
  else if (action.type === 'load-error') next = { ...current, loading: false, error: action.message };
  else if (action.type === 'library' || action.type === 'add') {
    const incoming = action.type === 'library' ? normalizeAttachments(action.items, boardId, action.origin) : (action.items || []).filter(item => item.boardId === boardId);
    const items = [...new Map([...current.items, ...incoming].map(item => [item.id, item])).values()];
    next = { ...current, items, ...(action.type === 'library' ? { loaded: true, loading: false, error: '' } : {}) };
  } else if (action.type === 'update') {
    // A refresh can confirm an upload before its response arrives or is lost.
    const items = current.items.map(item => item.id !== action.id || (item.status === 'ready' && action.patch.status !== 'ready') ? item : { ...item, ...action.patch, boardId, id: item.id });
    next = { ...current, items };
  } else if (action.type === 'select') {
    const result = selectAttachmentIds(current.items, current.selectedIds, action.ids, action.limits);
    next = { ...current, selectedIds: result.ids, notice: result.notice };
  } else if (action.type === 'deselect' || action.type === 'accepted') {
    if (action.type === 'accepted' && action.requestId && current.acceptedRequestIds?.includes(action.requestId)) return state;
    const removed = new Set(action.ids || []);
    next = { ...current, selectedIds: current.selectedIds.filter(id => !removed.has(id)), notice: '', ...(action.type === 'accepted' && action.requestId ? { acceptedRequestIds: [...(current.acceptedRequestIds || []), action.requestId] } : {}) };
  } else if (action.type === 'dismiss') {
    next = { ...current, items: current.items.filter(item => item.id !== action.id || item.status === 'ready'), selectedIds: current.selectedIds.filter(id => id !== action.id), notice: '' };
  } else if (action.type === 'notice') next = { ...current, notice: action.message || '' };
  return { ...state, [boardId]: next };
}

export function attachmentSubmission(bucket = EMPTY_ATTACHMENTS, rawLimits, sourceTurnId) {
  if (sourceTurnId) return { ids: [], attachments: [], error: '' };
  const selectedIds = [...new Set(bucket.selectedIds || [])];
  const attachments = selectedIds.map(id => bucket.items.find(item => item.id === id));
  if (attachments.some(item => !item || item.status !== 'ready')) return { ids: [], attachments: [], error: '本轮仍有材料未准备好。请等待上传、重试，或将它移出本轮。' };
  const checked = selectAttachmentIds(bucket.items, [], selectedIds, rawLimits);
  if (checked.rejected.length) return { ids: [], attachments: [], error: checked.notice };
  return { ids: [...selectedIds], attachments: attachments.map(item => ({ ...item })), error: '' };
}

export function attachmentSearchMode(requested, mode, count) {
  if (mode === 'extract') return 'off';
  return count && requested !== 'on' ? 'off' : requested;
}

export function defaultAttachmentPrompt(mode, count) {
  const structure = '行业或投资材料应建立市场结构、具体玩家定位及关系、利润与控制点、瓶颈机制、变化与机会窗口，以及判断成立的条件；重要玩家与中间机制单独保留，其他研究按原目标组织。按真实论证分组，数量由信息量和推导完整性决定。';
  if (!count) return mode === 'extract' ? `请沿用原研究问题，从这张画布已有讨论和选中内容中提炼完整的认知结构。${structure}保留来源、依据与作者归属，区分综合推论和材料缺口，不把判断改成尽调清单，不补造事实。` : '';
  return mode === 'extract'
    ? `请只基于本轮选择的材料，提炼能重建主题的完整认知结构。${structure}保持原文判断方向，保留来源、依据和适用条件；区分材料事实、作者判断与综合推论，材料未涉及的信息明确留为缺口，不用通用问题填空。`
    : `请阅读本轮选择的材料，帮我建立对主题的理解。${structure}梳理关键判断为什么成立，多份材料按共同论证整合，保留新增机制和实质分歧。标清来源，把作者判断、综合推论与材料未覆盖的信息区分开，不补造玩家、数据或拐点。`;
}
