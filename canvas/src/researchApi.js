import { localRequest } from '../core/local.js';
function researchError(message, code, status) {
  const error = new Error(message);
  error.code = code;
  error.status = status;
  return error;
}

export const RESEARCH_STREAM_IDLE_TIMEOUT_MS = 45000;

function researchAbortError(signal) {
  return signal?.reason instanceof Error ? signal.reason : new DOMException('读取已停止。', 'AbortError');
}

function streamIdleError() {
  return researchError('回复连接暂时没有新数据，已显示的内容仍保留。请刷新结果确认保存状态。', 'STREAM_IDLE_TIMEOUT', 504);
}

/** Bound a read even when the underlying transport ignores abort or cancel. */
function readGuard(signal, timeoutMs, timeoutError) {
  let timer, rejectWait, stopped = false, disposed = false;
  const interruption = new Promise((_, reject) => { rejectWait = reject; });
  const stop = error => {
    if (stopped || disposed) return;
    stopped = true;
    clearTimeout(timer);
    rejectWait(error);
  };
  const onAbort = () => stop(researchAbortError(signal));
  const touch = () => {
    if (stopped || disposed) return;
    clearTimeout(timer);
    timer = setTimeout(() => stop(timeoutError()), timeoutMs);
  };
  signal?.addEventListener('abort', onAbort, { once: true });
  if (signal?.aborted) onAbort();
  touch();
  return {
    wait: promise => Promise.race([promise, interruption]),
    touch,
    dispose() { disposed = true; clearTimeout(timer); signal?.removeEventListener('abort', onAbort); },
  };
}

async function readJsonResponse(response) {
  let body;
  try { body = await response.json(); }
  catch { throw researchError('研究服务暂时没有返回有效结果，请稍后重试。', 'INVALID_RESPONSE', response.status); }
  if (!response.ok || body.error) {
    const detail = body.error || {};
    throw researchError(detail.message || '暂时无法连接研究服务。', detail.code || 'RESEARCH_ERROR', detail.status || response.status);
  }
  return body;
}

export async function getResearchStatus(signal) {
  return readJsonResponse(await localRequest('/api/research/status', { credentials: 'same-origin', cache: 'no-store', signal }));
}

export async function getResearchHistory(boardId, signal) {
  return readJsonResponse(await localRequest(`/api/research/threads/${encodeURIComponent(boardId)}`, { credentials: 'same-origin', cache: 'no-store', signal }));
}

/** One read-only lookup; never submits, resumes, or creates a model request. */
export async function recoverResearchTurn(boardId, requestId, { signal, timeoutMs = 10000 } = {}) {
  if (signal?.aborted) throw researchAbortError(signal);
  if (typeof boardId !== 'string' || !boardId || typeof requestId !== 'string' || !requestId) return null;
  const controller = new AbortController();
  const duration = Number.isFinite(timeoutMs) && timeoutMs > 0 ? timeoutMs : 10000;
  const guard = readGuard(signal, duration, () => researchError('暂时无法确认保存状态，已收到的内容仍保留。', 'RESEARCH_RECOVERY_TIMEOUT', 504));
  try {
    const result = await guard.wait(getResearchHistory(boardId, controller.signal));
    return Array.isArray(result.turns) ? result.turns.find(turn => turn?.id === requestId && turn.boardId === boardId) || null : null;
  } finally { guard.dispose(); controller.abort(); }
}

export async function getResearchAttachments(boardId, signal) {
  const params = new URLSearchParams({ boardId });
  return readJsonResponse(await localRequest(`/api/research/attachments?${params}`, { credentials: 'same-origin', cache: 'no-store', signal }));
}

export async function uploadResearchAttachment({ id, boardId, file }, { signal, recoverFirst = false } = {}) {
  const matches = attachment => attachment?.id === id && attachment.boardId === boardId && attachment.name === file.name && attachment.size === file.size && attachment.status === 'ready';
  if (recoverFirst) {
    const listed = await getResearchAttachments(boardId, signal);
    const saved = listed.attachments?.find(item => item.id === id);
    if (saved) {
      if (!matches(saved)) throw researchError('这个上传标识对应的文件与当前文件不一致，请刷新材料列表。', 'ATTACHMENT_CONFLICT', 409);
      return { attachment: saved, recovered: true, limits: listed.limits };
    }
  }
  const params = new URLSearchParams({ boardId, filename: file.name });
  const result = await readJsonResponse(await localRequest(`/api/research/attachments/${encodeURIComponent(id)}?${params}`, {
    method: 'PUT', credentials: 'same-origin', signal,
    headers: { 'Content-Type': file.type || 'application/octet-stream' }, body: file,
  }));
  if (!matches(result.attachment)) throw researchError('文件上传的结果尚未确认，请重试以读取已保存的文件。', 'INVALID_ATTACHMENT_RESPONSE', 502);
  return result;
}

/** The parser retains incomplete records, including split CRLF and UTF-8 chunks. */
export async function readResearchEvents(body, onEvent, { signal, idleTimeoutMs = RESEARCH_STREAM_IDLE_TIMEOUT_MS } = {}) {
  if (signal?.aborted) throw researchAbortError(signal);
  if (!body) throw researchError('研究服务没有返回可读取的内容。', 'EMPTY_STREAM', 502);
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const duration = Number.isFinite(idleTimeoutMs) && idleTimeoutMs > 0 ? idleTimeoutMs : RESEARCH_STREAM_IDLE_TIMEOUT_MS;
  const guard = readGuard(signal, duration, streamIdleError);
  let buffer = '', terminal = false;
  const dispatch = record => {
    let name = 'message';
    const lines = [];
    for (const line of record.split(/\r?\n/)) {
      if (line.startsWith(':')) continue;
      if (line.startsWith('event:')) name = line.slice(6).trim();
      if (line.startsWith('data:')) lines.push(line.slice(5).replace(/^ /, ''));
    }
    if (!lines.length) return;
    let data;
    try { data = JSON.parse(lines.join('\n')); }
    catch { throw researchError('回复传输中断，已显示的内容仍保留。请恢复结果。', 'INVALID_STREAM_EVENT', 502); }
    if (name === 'done' || name === 'error') terminal = true;
    onEvent(name, data);
  };
  try {
    while (true) {
      const { done, value } = await guard.wait(reader.read());
      if (done) break;
      // Comment heartbeats prove the connection is alive even between text deltas.
      if (value?.byteLength) guard.touch();
      buffer += decoder.decode(value, { stream: true });
      if (buffer.length > 512000) throw researchError('单段回复过长，请缩小问题范围后重试。', 'STREAM_TOO_LARGE', 502);
      let match;
      while ((match = /\r?\n\r?\n/.exec(buffer))) {
        dispatch(buffer.slice(0, match.index));
        buffer = buffer.slice(match.index + match[0].length);
        if (terminal) return;
      }
    }
    buffer += decoder.decode();
    if (buffer.trim()) dispatch(buffer);
    if (!terminal) throw researchError('连接提前结束，已收到的内容仍保留。请恢复结果以确认完成状态。', 'STREAM_INTERRUPTED', 502);
  } finally {
    guard.dispose();
    // A terminal result must not wait for a transport's cancellation handshake.
    try { void reader.cancel().catch(() => {}); } catch {}
    try { reader.releaseLock(); } catch {}
  }
}

export async function streamResearch(payload, { signal, onEvent, idleTimeoutMs = RESEARCH_STREAM_IDLE_TIMEOUT_MS }) {
  if (signal?.aborted) throw researchAbortError(signal);
  const controller = new AbortController();
  const duration = Number.isFinite(idleTimeoutMs) && idleTimeoutMs > 0 ? idleTimeoutMs : RESEARCH_STREAM_IDLE_TIMEOUT_MS;
  const guard = readGuard(signal, duration, streamIdleError);
  try {
    const response = await guard.wait(localRequest('/api/research/stream', {
      method: 'POST', credentials: 'same-origin', signal: controller.signal,
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(payload),
    }));
    if (!response.ok) return await guard.wait(readJsonResponse(response));
    if (!response.headers.get('content-type')?.includes('text/event-stream')) {
      throw researchError('研究服务未能建立连续回复，请稍后重试。', 'INVALID_STREAM', 502);
    }
    guard.dispose();
    await readResearchEvents(response.body, onEvent, { signal, idleTimeoutMs: duration });
  } finally { guard.dispose(); controller.abort(); }
}
