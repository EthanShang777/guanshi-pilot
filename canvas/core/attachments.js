import { StoreError, validateId, assertBoardActive } from './store.js';

const formats = {
  '.pdf': 'application/pdf',
  '.docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  '.pptx': 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
  '.txt': 'text/plain', '.md': 'text/markdown', '.html': 'text/html', '.htm': 'text/html',
};
export const attachmentLimits = Object.freeze({
  maxFileBytes: 10 * 1024 * 1024, maxFilesPerTurn: 3, maxTotalBytes: 12 * 1024 * 1024,
  extensions: Object.freeze(Object.keys(formats)), maxFilesPerBoard: 100,
  maxBoardBytes: 512 * 1024 * 1024, maxOwnerBytes: 2 * 1024 * 1024 * 1024,
});

function database(env) {
  if (!env.DB?.prepare) throw new StoreError(503, 'STORAGE_UNAVAILABLE', '附件记录存储暂未就绪，请稍后重试。');
  return env.DB;
}

function bucket(env) {
  if (!env.BUCKET?.put || !env.BUCKET?.get || !env.BUCKET?.head) throw new StoreError(503, 'ATTACHMENT_STORAGE_UNAVAILABLE', '附件存储暂未连接，请稍后重试。');
  return env.BUCKET;
}

function checkOwner(userId) {
  if (typeof userId !== 'string' || !userId.trim() || userId.length > 256) throw new StoreError(401, 'UNAUTHENTICATED', '请先登录观势。');
}

function sameOrigin(request) {
  const origin = request.headers.get('origin');
  if ((origin && origin !== new URL(request.url).origin) || request.headers.get('sec-fetch-site') === 'cross-site') throw new StoreError(403, 'ORIGIN_NOT_ALLOWED', '请从观势页面上传附件。');
}

async function digest(bytes) {
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)), byte => byte.toString(16).padStart(2, '0')).join('');
}

function filename(value) {
  if (typeof value !== 'string' || !value.trim() || value.length > 240 || /[\u0000-\u001f\u007f/\\]/.test(value)) throw new StoreError(400, 'INVALID_ATTACHMENT_NAME', '文件名无效，请使用不含路径或控制字符的文件名。');
  const name = value.trim();
  const extension = /\.[^.]+$/.exec(name)?.[0].toLowerCase();
  if (!formats[extension]) throw new StoreError(415, 'UNSUPPORTED_ATTACHMENT_TYPE', '支持 PDF、DOCX、PPTX、TXT、Markdown 和 HTML 文件。');
  return { name, extension, mimeType: formats[extension] };
}

async function readUpload(request) {
  const declared = Number(request.headers.get('content-length'));
  if (Number.isFinite(declared) && declared > attachmentLimits.maxFileBytes) throw new StoreError(413, 'ATTACHMENT_TOO_LARGE', '每个附件最多 10 MiB，请缩小文件后重试。');
  if (!request.body) throw new StoreError(400, 'EMPTY_ATTACHMENT', '不能上传空文件。');
  const reader = request.body.getReader();
  const chunks = [];
  let length = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      length += value.byteLength;
      if (length > attachmentLimits.maxFileBytes) { await reader.cancel(); throw new StoreError(413, 'ATTACHMENT_TOO_LARGE', '每个附件最多 10 MiB，请缩小文件后重试。'); }
      chunks.push(value);
    }
  } finally { reader.releaseLock(); }
  if (!length) throw new StoreError(400, 'EMPTY_ATTACHMENT', '不能上传空文件。');
  const bytes = new Uint8Array(length);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  return bytes;
}

function checkFormat(bytes, extension) {
  if (extension === '.pdf') {
    if (!new TextDecoder('latin1').decode(bytes.subarray(0, 1024)).includes('%PDF-')) throw new StoreError(415, 'ATTACHMENT_FORMAT_MISMATCH', '这个文件没有有效的 PDF 文件头，请重新导出 PDF。');
  } else if (['.docx', '.pptx'].includes(extension)) {
    if (bytes[0] !== 0x50 || bytes[1] !== 0x4b || bytes[2] !== 0x03 || bytes[3] !== 0x04) throw new StoreError(415, 'ATTACHMENT_FORMAT_MISMATCH', '这个文件不是有效的 Office 文档容器，请重新导出 DOCX 或 PPTX。');
  } else {
    let text;
    try { text = new TextDecoder('utf-8', { fatal: true }).decode(bytes); }
    catch { throw new StoreError(415, 'ATTACHMENT_TEXT_ENCODING', '文本附件请使用 UTF-8 编码后重新上传。'); }
    if (/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(text)) throw new StoreError(415, 'ATTACHMENT_FORMAT_MISMATCH', '这个文件包含二进制内容，请上传原始文档或 UTF-8 文本。');
  }
}

async function rowById(db, userId, id) {
  return db.prepare('SELECT * FROM kh_attachments WHERE owner_id = ? AND id = ?').bind(userId, id).first();
}

function publicAttachment(row, origin) {
  return { id: row.id, boardId: row.board_id, name: row.name, mimeType: row.mime_type, size: row.size, createdAt: row.created_at, url: new URL(`/api/research/attachments/${encodeURIComponent(row.id)}/content`, origin).href, status: 'ready' };
}

function sameFile(row, { boardId, name, mimeType, size, hash }) {
  if (row.board_id !== boardId || row.name !== name || row.mime_type !== mimeType || row.size !== size || row.sha256 !== hash) throw new StoreError(409, 'ATTACHMENT_CONFLICT', '这个附件 ID 已用于其他文件。重试请使用原文件；新文件请重新选择上传。');
}

export async function listAttachments(env, userId, boardId, origin) {
  checkOwner(userId); validateId(boardId, '画布 ID');
  const db = database(env);
  const result = await db.prepare("SELECT * FROM kh_attachments WHERE owner_id = ? AND board_id = ? AND status = 'ready' ORDER BY created_at DESC, id ASC LIMIT ?").bind(userId, boardId, attachmentLimits.maxFilesPerBoard).all();
  return { attachments: (result.results ?? []).map(row => publicAttachment(row, origin)), limits: attachmentLimits };
}

export async function uploadAttachment(request, env, userId, id, boardId, nameValue) {
  checkOwner(userId); sameOrigin(request); validateId(id, '附件 ID'); validateId(boardId, '画布 ID');
  const db = database(env), storage = bucket(env);
  await assertBoardActive(db, userId, boardId);
  const { name, extension, mimeType } = filename(nameValue);
  const bytes = await readUpload(request);
  checkFormat(bytes, extension);
  const hash = await digest(bytes);
  const identity = { boardId, name, mimeType, size: bytes.byteLength, hash };
  let row = await rowById(db, userId, id);
  if (row) sameFile(row, identity);
  else {
    const now = new Date().toISOString();
    const ownerHash = (await digest(new TextEncoder().encode(userId))).slice(0, 32);
    const key = `research-attachments/${ownerHash}/${boardId}/${id}/${hash}`;
    row = await db.prepare(`INSERT INTO kh_attachments
      (owner_id, id, board_id, name, mime_type, size, sha256, object_key, status, created_at, updated_at)
      SELECT ?, ?, ?, ?, ?, ?, ?, ?, 'uploading', ?, ?
      WHERE NOT EXISTS (SELECT 1 FROM kh_boards WHERE owner_id = ? AND id = ? AND deleted_at IS NOT NULL)
      AND (SELECT COUNT(*) FROM kh_attachments WHERE owner_id = ? AND board_id = ?) < ?
      AND COALESCE((SELECT SUM(size) FROM kh_attachments WHERE owner_id = ? AND board_id = ?), 0) + ? <= ?
      AND COALESCE((SELECT SUM(size) FROM kh_attachments WHERE owner_id = ?), 0) + ? <= ?
      ON CONFLICT(owner_id, id) DO NOTHING RETURNING *`)
      .bind(userId, id, boardId, name, mimeType, bytes.byteLength, hash, key, now, now, userId, boardId,
        userId, boardId, attachmentLimits.maxFilesPerBoard, userId, boardId, bytes.byteLength, attachmentLimits.maxBoardBytes,
        userId, bytes.byteLength, attachmentLimits.maxOwnerBytes).first();
    if (!row) {
      row = await rowById(db, userId, id);
      if (row) sameFile(row, identity);
      else {
        await assertBoardActive(db, userId, boardId);
        throw new StoreError(409, 'ATTACHMENT_CAPACITY_EXCEEDED', '附件数量或累计容量已达上限：每张画布最多 100 件、512 MiB，账户总计最多 2 GiB。已有附件仍可继续使用。');
      }
    }
  }
  try {
    // Immutable content identity makes uncertain or concurrent retries safe.
    // A stored object with unfinished metadata can be finalized without re-put.
    const existingObject = await storage.head(row.object_key);
    if (!existingObject || existingObject.size !== row.size || existingObject.customMetadata?.sha256 !== row.sha256) {
      await storage.put(row.object_key, bytes, { httpMetadata: { contentType: mimeType }, customMetadata: { sha256: hash } });
    }
    const ready = await db.prepare("UPDATE kh_attachments SET status = 'ready', updated_at = ? WHERE owner_id = ? AND id = ? AND sha256 = ? RETURNING *").bind(new Date().toISOString(), userId, id, hash).first();
    if (!ready) throw new Error('Attachment metadata not finalized');
    return { attachment: publicAttachment(ready, new URL(request.url).origin) };
  } catch {
    await db.prepare("UPDATE kh_attachments SET status = 'error', updated_at = ? WHERE owner_id = ? AND id = ? AND status <> 'ready'").bind(new Date().toISOString(), userId, id).run().catch(() => {});
    throw new StoreError(503, 'ATTACHMENT_UPLOAD_INCOMPLETE', '附件尚未完整保存。请保留原文件并重试同一次上传，不会覆盖其他文件。');
  }
}

export async function downloadAttachment(env, userId, id) {
  checkOwner(userId); validateId(id, '附件 ID');
  const row = await rowById(database(env), userId, id);
  if (!row || row.status !== 'ready') throw new StoreError(404, 'ATTACHMENT_NOT_FOUND', '没有找到可读取的附件。');
  const object = await bucket(env).get(row.object_key);
  if (!object || object.size !== row.size) throw new StoreError(503, 'ATTACHMENT_CONTENT_UNAVAILABLE', '附件原件暂时无法读取，请稍后重试或用原文件重新上传修复。');
  return new Response(object.body, { headers: {
    'Content-Type': row.mime_type === 'text/html' ? 'text/plain; charset=utf-8' : row.mime_type,
    'Content-Length': String(row.size), 'Content-Disposition': `attachment; filename*=UTF-8''${encodeURIComponent(row.name).replace(/[!'()*]/g, character => '%' + character.charCodeAt(0).toString(16).toUpperCase())}`,
    'Cache-Control': 'private, no-store', 'X-Content-Type-Options': 'nosniff',
    'Content-Security-Policy': "sandbox; default-src 'none'",
  } });
}

export async function researchAttachments(env, userId, boardId, ids, origin) {
  if (!ids?.length) return [];
  checkOwner(userId); bucket(env);
  const db = database(env);
  const result = [];
  let total = 0;
  for (const id of ids) {
    const row = await rowById(db, userId, id);
    if (!row || row.board_id !== boardId) throw new StoreError(404, 'ATTACHMENT_NOT_FOUND', '所选附件不在当前画布中，请重新选择。');
    if (row.status !== 'ready') throw new StoreError(409, 'ATTACHMENT_NOT_READY', '附件尚未上传完成，请等待完成或重试上传后再发送。');
    total += row.size;
    if (total > attachmentLimits.maxTotalBytes) throw new StoreError(413, 'ATTACHMENT_TOTAL_TOO_LARGE', '本轮附件合计最多 12 MiB，请减少所选文件后再发送。');
    result.push(publicAttachment(row, origin));
  }
  return result;
}

function base64(bytes) {
  const chunks = [];
  // A multiple of three avoids padding between chunks and bounds call-stack use.
  for (let offset = 0; offset < bytes.length; offset += 24576) chunks.push(btoa(String.fromCharCode(...bytes.subarray(offset, offset + 24576))));
  return chunks.join('');
}

export async function attachmentInputs(env, userId, boardId, attachments, signal) {
  const inputs = [];
  for (const attachment of attachments) {
    if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
    const row = await rowById(database(env), userId, attachment.id);
    if (!row || row.board_id !== boardId || row.status !== 'ready') throw new StoreError(409, 'ATTACHMENT_NOT_READY', '附件原件暂时不可用，请确认上传完成后重新发送。');
    const object = await bucket(env).get(row.object_key);
    if (!object || object.size !== row.size) throw new StoreError(503, 'ATTACHMENT_CONTENT_UNAVAILABLE', '附件原件暂时无法读取，请用原文件重试上传修复后再发送。');
    const bytes = new Uint8Array(await object.arrayBuffer());
    if (bytes.byteLength !== row.size || await digest(bytes) !== row.sha256) throw new StoreError(503, 'ATTACHMENT_CONTENT_UNAVAILABLE', '附件原件校验未通过，请用原文件重试上传修复后再发送。');
    inputs.push({ type: 'input_file', filename: `attachment-${row.id}${filename(row.name).extension}`, file_data: `data:${row.mime_type};base64,${base64(bytes)}` });
  }
  return inputs;
}
