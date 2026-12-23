import { MAX_BODY_BYTES, StoreError, validateId, getBoard, listBoards, saveBoard, manageBoard } from './store.js';

import { researchStatus, getResearchThread, streamResearch } from './research.js';
import { getResearchUsage } from './usage.js';
import { listAttachments, uploadAttachment, downloadAttachment } from './attachments.js';
function json(value, status = 200, extraHeaders = {}) {
  return Response.json(value, { status, headers: { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', ...extraHeaders } });
}

async function readJson(request) {
  const declared = Number(request.headers.get('content-length'));
  if (Number.isFinite(declared) && declared > MAX_BODY_BYTES) throw new StoreError(413, 'PAYLOAD_TOO_LARGE', '请求不能超过 2 MiB。');
  if (!request.body) throw new StoreError(400, 'INVALID_JSON', '请求缺少 JSON 正文。');
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let bytes = 0, source = '';
  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      bytes += value.byteLength;
      if (bytes > MAX_BODY_BYTES) { await reader.cancel(); throw new StoreError(413, 'PAYLOAD_TOO_LARGE', '请求不能超过 2 MiB。'); }
      source += decoder.decode(value, { stream: true });
    }
    source += decoder.decode();
  } finally { reader.releaseLock(); }
  try { return JSON.parse(source); } catch { throw new StoreError(400, 'INVALID_JSON', 'JSON 格式无效，请保留内容后重试。'); }
}

function errorPayload(error) {
  if (error instanceof StoreError) return { error: { code: error.code, message: error.message, status: error.status }, ...(error.board ? { board: error.board } : {}), ...(Object.hasOwn(error, 'deletedAt') ? { deletedAt: error.deletedAt } : {}) };
  console.error('Know-how request failed', error?.name ?? 'Error');
  return { error: { code: 'INTERNAL_ERROR', message: '服务暂时无法完成请求。请保留当前修改后重试。', status: 500 } };
}


import { DB, BUCKET } from './storage.js';

// The editor and its data stay in this browser. Only explicit research runs use the network.
export async function localRequest(path, options = {}) {
  const request = new Request(new URL(path, location.origin), options);
  const env = { DB, BUCKET };
  const userId = 'device';
  const url = new URL(request.url);
  try {
    if (url.pathname === '/api/research/status' && request.method === 'GET') return json(researchStatus(env));
    if (url.pathname === '/api/research/usage' && request.method === 'GET') return json(await getResearchUsage(env.DB, userId, url.searchParams.get('period') ?? 'month'));
    if (url.pathname === '/api/research/attachments' && request.method === 'GET') return json(await listAttachments(env, userId, url.searchParams.get('boardId'), url.origin));
    const attachmentMatch = /^\/api\/research\/attachments\/([^/]+)(\/content)?$/.exec(url.pathname);
    if (attachmentMatch) {
      let id;
      try { id = validateId(decodeURIComponent(attachmentMatch[1]), '附件 ID'); }
      catch (error) { if (error instanceof StoreError) throw error; throw new StoreError(400, 'INVALID_ID', '附件 ID 无效。'); }
      if (attachmentMatch[2] && request.method === 'GET') return await downloadAttachment(env, userId, id);
      if (!attachmentMatch[2] && request.method === 'PUT') return json(await uploadAttachment(request, env, userId, id, url.searchParams.get('boardId'), url.searchParams.get('filename')));
      return json({ error: { code: 'METHOD_NOT_ALLOWED', message: '此附件接口不支持该操作。' } }, 405, { Allow: attachmentMatch[2] ? 'GET' : 'PUT' });
    }
    const researchThread = /^\/api\/research\/threads\/([^/]+)$/.exec(url.pathname);
    if (researchThread && request.method === 'GET') {
      let boardId;
      try { boardId = validateId(decodeURIComponent(researchThread[1]), '画布 ID'); }
      catch (error) { if (error instanceof StoreError) throw error; throw new StoreError(400, 'INVALID_ID', '画布 ID 无效。'); }
      return json(await getResearchThread(env.DB, userId, boardId, url.origin));
    }
    if (url.pathname === '/api/research/stream' && request.method === 'POST') return await streamResearch(request, env, userId, await readJson(request));
    if (url.pathname === '/api/boards' && request.method === 'GET') return json({ boards: await listBoards(env.DB, userId, url.searchParams.get('view') ?? 'active') });
    const actionMatch = /^\/api\/boards\/([^/]+)\/actions$/.exec(url.pathname);
    if (actionMatch) {
      if (request.method !== 'POST') return json({ error: { code: 'METHOD_NOT_ALLOWED', message: '画布管理仅支持 POST。' } }, 405, { Allow: 'POST' });
      const origin = request.headers.get('origin');
      if ((origin && origin !== url.origin) || request.headers.get('sec-fetch-site') === 'cross-site') throw new StoreError(403, 'ORIGIN_NOT_ALLOWED', '请从观势页面管理画布。');
      let id;
      try { id = validateId(decodeURIComponent(actionMatch[1]), '画布 ID'); } catch (error) { if (error instanceof StoreError) throw error; throw new StoreError(400, 'INVALID_ID', '画布 ID 无效。'); }
      const payload = await readJson(request);
      if (payload?.boardId !== id) throw new StoreError(400, 'INVALID_BOARD', '路径中的画布 ID 与管理请求不一致。');
      return json(await manageBoard(env.DB, userId, payload));
    }
    const match = /^\/api\/boards\/([^/]+)$/.exec(url.pathname);
    if (match) {
      let id;
      try { id = validateId(decodeURIComponent(match[1]), '画布 ID'); } catch (error) { if (error instanceof StoreError) throw error; throw new StoreError(400, 'INVALID_ID', '画布 ID 无效。'); }
      if (request.method === 'GET') return json({ board: await getBoard(env.DB, userId, id) });
      if (request.method === 'PUT') {
        const payload = await readJson(request);
        if (payload?.board?.id !== id) throw new StoreError(400, 'INVALID_BOARD', '路径中的画布 ID 与保存内容不一致。');
        return json({ board: await saveBoard(env.DB, userId, payload) });
      }
      return json({ error: { code: 'METHOD_NOT_ALLOWED', message: '此接口仅支持 GET 或 PUT。' } }, 405, { Allow: 'GET, PUT' });
    }
    return json({ error: { code: 'NOT_FOUND', message: '没有这个接口。' } }, 404);

  } catch (error) {
    return json(errorPayload(error), error instanceof StoreError ? error.status : 500);
  }
}
