import { StoreError, validateId, validateSourceUrl, validateSources, assertBoardActive, RESEARCH_STALE_MS } from './store.js';
import { candidatesWithIds, nodeKinds } from './candidates.js';
import { researchAccess, researchEndpoint } from './access.js';
import { ResearchSources, ResearchText, safeSourceUrl, recoverMarkdownCitations, answerCitationContext } from './research-sources.js';
import { attachmentLimits, researchAttachments, attachmentInputs } from './attachments.js';
import { graphTool, GRAPH_INSTRUCTIONS, checkedModelGraph, invalidGraphError } from './research-graph.js';
import { INVESTOR_RESEARCH_PROFILE, INVESTOR_DISCUSSION_INSTRUCTIONS } from './investor-policy.js';
import { RESEARCH_METHOD_INSTRUCTIONS } from './research-method.js';
import { SHARED_RESEARCH_INSTRUCTIONS, DISCUSSION_INSTRUCTIONS, EXTRACTION_INSTRUCTIONS } from './research-instructions.js';
import { researchSearchPlan } from './research-routing.js';
import { MAX_EXTRACT_CANDIDATES, RESEARCH_ROLES } from '../shared/research-contract.js';
import { normalizeResponseUsage } from './usage.js';
import { canContinueResearch } from '../shared/research-continuation.js';
import { createResearchLifecycle, RESEARCH_HEARTBEAT_MS } from './research-lifecycle.js';


const DEFAULT_MODEL = 'gpt-6.3-astra';
const MAX_PROMPT = 12000;
const MAX_CONTEXT = 36000;
const MAX_SELECTED = 50;
const MAX_ANSWER = 80000;
const HISTORY_CHARS = 48000;
const encoder = new TextEncoder();

function integerSetting(value, fallback, min, max) {
  const number = Number(value);
  return Number.isSafeInteger(number) && number >= min && number <= max ? number : fallback;
}

function settings(env, mode = 'discuss') {
  const modelSetting = (value, fallback) => typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,99}$/.test(value) ? value : fallback;
  const discussionModel = modelSetting(env.OPENAI_MODEL, DEFAULT_MODEL);
  const extractionModel = modelSetting(env.OPENAI_EXTRACT_MODEL, discussionModel);
  return {
    credentialConfigured: Boolean(researchAccess()), discussionModel, extractionModel,
    model: mode === 'extract' ? extractionModel : discussionModel,
    reasoningEffort: ['low', 'medium', 'high'].includes(env.OPENAI_REASONING_EFFORT) ? env.OPENAI_REASONING_EFFORT : 'low',
    maxOutputTokens: integerSetting(env.OPENAI_MAX_OUTPUT_TOKENS, 32768, 1024, 65536),
    requestsPerDay: integerSetting(env.AI_DAILY_REQUEST_LIMIT, 100, 1, 1000),
  };
}

export function researchStatus(env) {
  const config = settings(env);
  return {
    configured: config.credentialConfigured, model: config.model,
    discussionModel: config.discussionModel, extractionModel: config.extractionModel,
    reasoningEffort: config.reasoningEffort, searchDefault: 'auto', webSearchAvailable: true,
    attachmentLimits, researchProfile: INVESTOR_RESEARCH_PROFILE,
    message: config.credentialConfigured ? 'API 已配置，发送时会验证实际连接；额度以关联组织的账单为准。' : '打开私人启用文件即可使用 AI 对话、提炼和逻辑图。画布可直接编辑。',
    limits: { requestsPerDay: config.requestsPerDay, maxOutputTokens: config.maxOutputTokens, maxPromptChars: MAX_PROMPT, maxContextChars: MAX_CONTEXT, maxSelectedNodes: MAX_SELECTED },
  };
}

function database(db) {
  if (!db || typeof db.prepare !== 'function') throw new StoreError(503, 'STORAGE_UNAVAILABLE', '研究记录存储暂未就绪，请稍后重试。');
  return db;
}

function checkedObject(value, keys, name) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !keys.includes(key))) throw new StoreError(400, 'INVALID_RESEARCH', `${name}格式无效。`);
}

function checkedText(value, maximum, name, fallback = '') {
  if (value === undefined) return fallback;
  if (typeof value !== 'string' || value.length > maximum || value.includes('\u0000')) throw new StoreError(400, 'INVALID_RESEARCH', `${name}须为不超过 ${maximum} 个字符的文本。`);
  return value;
}

export function validateResearchRequest(value) {
  checkedObject(value, ['boardId', 'requestId', 'prompt', 'mode', 'searchMode', 'sourceTurnId', 'continueFromTurnId', 'context', 'attachmentIds'], '研究请求');
  const boardId = validateId(value.boardId, '画布 ID');
  const requestId = validateId(value.requestId, '研究请求 ID');
  const prompt = checkedText(value.prompt, MAX_PROMPT, '问题').trim();
  if (!prompt) throw new StoreError(400, 'INVALID_RESEARCH', '请先输入要讨论的问题。');
  const mode = value.mode ?? 'discuss';
  if (!['discuss', 'extract', 'graph'].includes(mode)) throw new StoreError(400, 'INVALID_RESEARCH', '研究模式无效。');
  const requestedSearchMode = value.searchMode ?? 'auto';
  if (!['auto', 'off', 'on'].includes(requestedSearchMode)) throw new StoreError(400, 'INVALID_RESEARCH', '检索模式无效。');
  const materialsOnly = /(?:不要|不)(?:联网|搜索|检索)|(?:仅|只)(?:根据|依据|使用|用|据).{0,16}(?:给定|提供|上述|以上|这些)?(?:材料|资料|文本|内容|设定)|不(?:加入|引入|使用|补充|添加|参考)(?:任何)?外部(?:信息|资料|事实|来源|知识)|do not (?:search|browse)|no (?:web|internet)|only (?:use|based on).{0,20}(?:provided|supplied)/i.test(prompt);
  const sourceTurnId = value.sourceTurnId === undefined ? undefined : validateId(value.sourceTurnId, '来源对话 ID');
  const continueFromTurnId = value.continueFromTurnId === undefined ? undefined : validateId(value.continueFromTurnId, '续写来源 ID');
  if (continueFromTurnId && (mode !== 'discuss' || sourceTurnId)) throw new StoreError(400, 'INVALID_RESEARCH', '续写只支持指定一轮未完成的研究回答。');
  if (sourceTurnId && !['extract', 'graph'].includes(mode)) throw new StoreError(400, 'INVALID_RESEARCH', '指定历史回答仅用于提炼或逻辑图模式。');
  if (mode === 'graph' && !sourceTurnId) throw new StoreError(400, 'INVALID_RESEARCH', '请先选择一轮已经完成的回答，再生成逻辑图。');
  const suppliedAttachments = value.attachmentIds ?? [];
  if (!Array.isArray(suppliedAttachments) || suppliedAttachments.length > attachmentLimits.maxFilesPerTurn || new Set(suppliedAttachments).size !== suppliedAttachments.length) throw new StoreError(400, 'INVALID_ATTACHMENTS', '本轮最多选择 3 个不同附件。');
  for (const id of suppliedAttachments) validateId(id, '附件 ID');
  // Targeted operations resolve originals from their saved source lineage;
  // files selected in the current composer must never leak into that lineage.
  const attachmentIds = sourceTurnId || continueFromTurnId ? [] : suppliedAttachments;
  const searchMode = continueFromTurnId || ['extract', 'graph'].includes(mode) || materialsOnly || (requestedSearchMode === 'auto' && attachmentIds.length) ? 'off' : requestedSearchMode;
  const context = value.context ?? {};
  checkedObject(context, ['title', 'question', 'nodes'], '画布上下文');
  const nodes = context.nodes ?? [];
  if (!Array.isArray(nodes) || nodes.length > MAX_SELECTED) throw new StoreError(400, 'INVALID_RESEARCH', `一次最多选择 ${MAX_SELECTED} 张卡片参与讨论。`);
  const ids = new Set();
  const normalizedContext = {
    title: checkedText(context.title, 240, '画布标题'),
    question: checkedText(context.question, 4000, '研究问题'),
    nodes: nodes.map(item => {
      checkedObject(item, ['id', 'kind', 'text', 'detail', 'evidence', 'scope', 'sourceTitle', 'sourceUrl', 'sources'], '选中卡片');
      const id = validateId(item.id, '选中卡片 ID');
      if (ids.has(id)) throw new StoreError(400, 'INVALID_RESEARCH', '选中卡片不能重复。');
      ids.add(id);
      const kind = item.kind ?? 'note';
      if (!nodeKinds.includes(kind)) throw new StoreError(400, 'INVALID_RESEARCH', '选中卡片类型无效。');
      return {
        id, kind,
        text: checkedText(item.text, 20000, '卡片正文'),
        ...(item.detail === undefined ? {} : { detail: checkedText(item.detail, 20000, '卡片完整说明') }),
        evidence: checkedText(item.evidence, 40000, '卡片依据'),
        scope: checkedText(item.scope, 5000, '卡片适用范围'),
        sourceTitle: checkedText(item.sourceTitle, 1000, '来源名称'),
        sourceUrl: item.sourceUrl ? validateSourceUrl(item.sourceUrl) : '',
        ...(item.sources === undefined ? {} : { sources: validateSources(item.sources) }),
      };
    }),
  };
  if (JSON.stringify(normalizedContext).length > MAX_CONTEXT) throw new StoreError(400, 'CONTEXT_TOO_LARGE', '选中的材料较长，请减少卡片数量或先聚焦其中一部分。');
  return { boardId, requestId, prompt, mode, searchMode, context: mode === 'graph' || continueFromTurnId ? { title: '', question: '', nodes: [] } : normalizedContext, ...(sourceTurnId ? { sourceTurnId } : {}), ...(continueFromTurnId ? { continueFromTurnId } : {}), ...(attachmentIds.length ? { attachmentIds } : {}) };
}

function sameOrigin(request) {
  const origin = request.headers.get('origin');
  if ((origin && origin !== new URL(request.url).origin) || request.headers.get('sec-fetch-site') === 'cross-site') throw new StoreError(403, 'ORIGIN_NOT_ALLOWED', '请从观势页面发起研究请求。');
}

function parseJson(value, fallback = null) {
  if (!value) return fallback;
  try { return JSON.parse(value); } catch { return fallback; }
}

function turnFromRow(row, origin) {
  const metadata = parseJson(row.research_meta_json, {});
  return {
    id: row.id, boardId: row.board_id, prompt: row.prompt, mode: row.mode,
    answer: row.answer, candidates: parseJson(row.candidates_json, []), status: row.status,
    model: row.model, createdAt: row.created_at, updatedAt: row.updated_at,
    sources: metadata.sources || [], citations: recoverMarkdownCitations(row.answer, metadata.sources || [], metadata.citations || []),
    attachments: (metadata.attachments || []).map(attachment => ({ ...attachment, ...(origin ? { url: new URL(`/api/research/attachments/${encodeURIComponent(attachment.id)}/content`, origin).href } : {}) })),
    reasoningEffort: metadata.reasoningEffort || 'low', searchMode: metadata.searchMode || 'off', webSearchUsed: metadata.webSearchUsed === true,
    ...(Number.isSafeInteger(metadata.webSearchCalls) && metadata.webSearchCalls >= 0 ? { webSearchCalls: metadata.webSearchCalls, webSearchCallsComplete: metadata.webSearchCallsComplete === true } : {}),
    ...(Number.isSafeInteger(metadata.maxOutputTokens) && metadata.maxOutputTokens > 0 ? { maxOutputTokens: metadata.maxOutputTokens } : {}),
    ...(metadata.researchProfile ? { researchProfile: metadata.researchProfile } : {}),
    ...(metadata.sourceTurnId ? { sourceTurnId: metadata.sourceTurnId } : {}),
    ...(metadata.continueFromTurnId ? { continueFromTurnId: metadata.continueFromTurnId } : {}),
    ...(metadata.reusedAttachmentTurnId ? { reusedAttachmentTurnId: metadata.reusedAttachmentTurnId } : {}),
    ...(row.status === 'completed' && metadata.graph ? { graph: metadata.graph } : {}),
    ...(metadata.warnings?.length ? { warnings: metadata.warnings } : {}),
    ...(row.error_json ? { error: parseJson(row.error_json) } : {}),
    ...(row.usage_json ? { usage: parseJson(row.usage_json) } : {}),
  };
}

async function expireStale(db, userId) {
  const before = new Date(Date.now() - RESEARCH_STALE_MS).toISOString();
  const error = { code: 'STREAM_INTERRUPTED', message: '上次连接已中断，已保留收到的内容。重新生成会开始一次新的 API 调用。' };
  await db.prepare("UPDATE kh_research_turns SET status = 'interrupted', error_json = ?, updated_at = ? WHERE owner_id = ? AND status = 'streaming' AND updated_at < ?")
    .bind(JSON.stringify(error), new Date().toISOString(), userId, before).run();
}

async function rowById(db, userId, id) {
  return db.prepare('SELECT * FROM kh_research_turns WHERE owner_id = ? AND id = ?').bind(userId, id).first();
}

export async function getResearchThread(db, userId, boardId, origin) {
  database(db); validateId(boardId, '画布 ID');
  await expireStale(db, userId);
  const result = await db.prepare('SELECT * FROM kh_research_turns WHERE owner_id = ? AND board_id = ? ORDER BY created_at DESC, id DESC LIMIT 100').bind(userId, boardId).all();
  return { turns: (result.results ?? []).reverse().map(row => turnFromRow(row, origin)) };
}

async function fingerprint(value) {
  const hash = await crypto.subtle.digest('SHA-256', encoder.encode(JSON.stringify(value)));
  return Array.from(new Uint8Array(hash), byte => byte.toString(16).padStart(2, '0')).join('');
}

function existingTurn(row, hash, legacyHash, origin) {
  const isLegacy = !parseJson(row.research_meta_json, {}).reasoningEffort;
  if (row.fingerprint !== hash && !(isLegacy && legacyHash && row.fingerprint === legacyHash)) throw new StoreError(409, 'REQUEST_CONFLICT', '同一个研究请求 ID 已对应不同内容，请保留原问题或明确发起新一轮。');
  if (row.status === 'streaming') throw new StoreError(409, 'RESEARCH_IN_PROGRESS', '这次研究仍在进行，没有重复调用模型。稍后刷新研究记录可查看结果。');
  return turnFromRow(row, origin);
}

/** Re-read only when the user explicitly asks to revisit their documents.
 * Never infer a file selection from a broad follow-up, an article title, or an
 * unrelated question. This runs after idempotent replay resolution.
 */
function explicitlyRereadsMaterials(payload) {
  if (payload.mode !== 'discuss' || payload.sourceTurnId || payload.attachmentIds?.length) return false;
  const prompt = payload.prompt;
  if (/(?:不要|不用|不必|无需|不需要).{0,8}(?:再|重|看|读|分析|梳理)|(?:换个|换一|新的)(?:话题|主题)|(?:do not|don't|no need to)\s+(?:re-?read|review|read)/i.test(prompt)) return false;
  return /(?:再(?:重新)?|重新|回头)(?:看|读|阅读|分析|梳理|提炼|整理)[^。！？\n]{0,30}(?:文章|材料|原文|文档|文件|附件|PDF)|(?:重读|重看)[^。！？\n]{0,25}(?:文章|材料|原文|文档|文件|附件|PDF)|(?:这两篇|这几篇|这份|这些|上次的|刚才的)(?:文章|材料|原文|文档|文件|附件)[^。！？\n]{0,16}(?:重新|再)(?:读|看|分析|梳理)|\b(?:re-?read|revisit|review again)\b[^.!?\n]{0,60}\b(?:articles?|documents?|files?|attachments?|materials?|PDFs?)\b/i.test(prompt);
}

async function selectedOrReusedAttachments(db, userId, payload, env, origin, selectedTurn) {
  if (selectedTurn) {
    const materialIds = new Set();
    let materialTurnId;
    for (const row of [...(selectedTurn.linkedSourceTurns || []), selectedTurn]) {
      const stored = parseJson(row.research_meta_json, {}).attachments;
      if (!Array.isArray(stored) || !stored.length) continue;
      if (stored.some(item => !item || typeof item.id !== 'string')) throw new StoreError(409, 'ATTACHMENT_REFERENCE_INVALID', '原研究的材料记录不完整，请从材料列表重新选择。');
      for (const item of stored) materialIds.add(validateId(item.id, '附件 ID'));
      materialTurnId ||= row.id;
    }
    if (materialIds.size > attachmentLimits.maxFilesPerTurn) throw new StoreError(409, 'ATTACHMENT_REFERENCE_LIMIT', '这组原研究关联的材料超过单轮上限，请选择原始研究回答，或在材料列表中明确本轮范围。');
    return {
      attachments: await researchAttachments(env, userId, payload.boardId, [...materialIds], origin),
      ...(materialIds.size ? { reusedAttachmentTurnId: materialTurnId } : {}),
    };
  }
  if (!explicitlyRereadsMaterials(payload)) return { attachments: await researchAttachments(env, userId, payload.boardId, payload.attachmentIds, origin) };
  const rows = (await db.prepare("SELECT id, research_meta_json FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND mode = 'discuss' AND status = 'completed' ORDER BY created_at DESC, id DESC LIMIT 32").bind(userId, payload.boardId).all()).results || [];
  for (const row of rows) {
    const stored = parseJson(row.research_meta_json, {}).attachments;
    if (!Array.isArray(stored) || !stored.length) continue;
    // Do not silently choose a different older set if the referenced originals
    // are gone or no longer readable; let existing ownership/readiness checks explain it.
    if (stored.length > attachmentLimits.maxFilesPerTurn || stored.some(item => !item || typeof item.id !== 'string')) throw new StoreError(409, 'ATTACHMENT_REFERENCE_INVALID', '之前使用的材料记录不完整，请在材料列表中重新选择。');
    const ids = [...new Set(stored.map(item => validateId(item.id, '附件 ID')))];
    return { attachments: await researchAttachments(env, userId, payload.boardId, ids, origin), reusedAttachmentTurnId: row.id };
  }
  return { attachments: [] };
}

async function reserveTurn(db, userId, payload, config, env, origin) {
  await assertBoardActive(db, userId, payload.boardId);
  await expireStale(db, userId);
  const hash = await fingerprint(payload);
  const { searchMode, sourceTurnId, ...legacyPayload } = payload;
  const legacyHash = !sourceTurnId && !payload.attachmentIds?.length && searchMode !== 'on' ? await fingerprint(legacyPayload) : null;
  const existing = await rowById(db, userId, payload.requestId);
  if (existing) return { turn: existingTurn(existing, hash, legacyHash, origin), replay: true };
  const selectedTurn = await sourceTurn(db, userId, payload);
  const { attachments, reusedAttachmentTurnId } = await selectedOrReusedAttachments(db, userId, payload, env, origin, selectedTurn);
  if (!config.credentialConfigured) throw new StoreError(503, 'AI_NOT_CONFIGURED', '请先在此浏览器启用研究服务。');
  const now = new Date().toISOString();
  const dayStart = now.slice(0, 10) + 'T00:00:00.000Z';
  const effectiveSearchMode = attachments.length && payload.searchMode === 'auto' ? 'off' : payload.searchMode;
  const metadata = { reasoningEffort: config.reasoningEffort, maxOutputTokens: config.maxOutputTokens, searchMode: effectiveSearchMode, webSearchUsed: false, webSearchCalls: 0, webSearchCallsComplete: false, sources: [], citations: [], attachments, ...(payload.mode === 'discuss' ? { researchProfile: INVESTOR_RESEARCH_PROFILE } : {}), ...(payload.sourceTurnId ? { sourceTurnId: payload.sourceTurnId } : {}), ...(reusedAttachmentTurnId ? { reusedAttachmentTurnId } : {}) };
  if (payload.continueFromTurnId) metadata.continueFromTurnId = payload.continueFromTurnId;
  const inserted = await db.prepare(`INSERT INTO kh_research_turns
    (owner_id, id, board_id, fingerprint, prompt, mode, context_json, answer, candidates_json, status, model, created_at, updated_at, research_meta_json)
    SELECT ?, ?, ?, ?, ?, ?, ?, '', '[]', 'streaming', ?, ?, ?, ?
    WHERE NOT EXISTS (SELECT 1 FROM kh_research_turns WHERE owner_id = ? AND status = 'streaming')
    AND NOT EXISTS (SELECT 1 FROM kh_boards WHERE owner_id = ? AND id = ? AND deleted_at IS NOT NULL)
    AND (SELECT COUNT(*) FROM kh_research_turns WHERE owner_id = ? AND created_at >= ?) < ?
    ON CONFLICT(owner_id, id) DO NOTHING RETURNING *`)
    .bind(userId, payload.requestId, payload.boardId, hash, payload.prompt, payload.mode, JSON.stringify(payload.context), config.model, now, now, JSON.stringify(metadata), userId, userId, payload.boardId, userId, dayStart, config.requestsPerDay).first();
  if (inserted) return { turn: turnFromRow(inserted, origin), replay: false, selectedTurn };
  await assertBoardActive(db, userId, payload.boardId);
  const raced = await rowById(db, userId, payload.requestId);
  if (raced) return { turn: existingTurn(raced, hash, legacyHash, origin), replay: true };
  const active = await db.prepare("SELECT id FROM kh_research_turns WHERE owner_id = ? AND status = 'streaming' LIMIT 1").bind(userId).first();
  if (active) throw new StoreError(409, 'RESEARCH_BUSY', '另一轮研究仍在进行。请先停止或等它完成，再发起新问题。');
  throw new StoreError(429, 'DAILY_REQUEST_LIMIT', `今天的站内 ${config.requestsPerDay} 次研究调用上限已达到（按 UTC 日期计数）。这不是 API 账户余额。`);
}

async function saveTurn(db, userId, turn) {
  turn.updatedAt = new Date().toISOString();
  const metadata = { sources: turn.sources, citations: turn.citations, attachments: turn.attachments, reasoningEffort: turn.reasoningEffort, searchMode: turn.searchMode, webSearchUsed: turn.webSearchUsed, ...(Number.isSafeInteger(turn.webSearchCalls) && turn.webSearchCalls >= 0 ? { webSearchCalls: turn.webSearchCalls, webSearchCallsComplete: turn.webSearchCallsComplete === true } : {}), ...(Number.isSafeInteger(turn.maxOutputTokens) && turn.maxOutputTokens > 0 ? { maxOutputTokens: turn.maxOutputTokens } : {}), ...(turn.researchProfile ? { researchProfile: turn.researchProfile } : {}), ...(turn.sourceTurnId ? { sourceTurnId: turn.sourceTurnId } : {}), ...(turn.reusedAttachmentTurnId ? { reusedAttachmentTurnId: turn.reusedAttachmentTurnId } : {}), ...(turn.status === 'completed' && turn.graph ? { graph: turn.graph } : {}), ...(turn.warnings?.length ? { warnings: turn.warnings } : {}) };
  if (turn.continueFromTurnId) metadata.continueFromTurnId = turn.continueFromTurnId;
  const saved = await db.prepare("UPDATE kh_research_turns SET answer = ?, candidates_json = ?, status = ?, error_json = ?, usage_json = ?, updated_at = ?, research_meta_json = ? WHERE owner_id = ? AND id = ? AND status = 'streaming'")
    .bind(turn.answer, JSON.stringify(turn.candidates), turn.status, turn.error ? JSON.stringify(turn.error) : null, turn.usage ? JSON.stringify(turn.usage) : null, turn.updatedAt, JSON.stringify(metadata), userId, turn.id).run();
  if (saved?.meta?.changes === 0) throw new StoreError(409, 'RESEARCH_LEASE_LOST', '这轮研究的保存状态已变化，已停止继续生成。请刷新记录核对已保存内容。');
}

const candidateTool = {
  type: 'function', name: 'emit_knowhow_candidates', strict: true,
  description: '按研究目标提炼有结构的知识候选，最多 30 条，数量取决于来源覆盖度。行业研究须保留材料中的市场分层、具体玩家、竞争差异和机会形成机制；按具体主题填 section，以 role 标明作用。引用已有卡片用 source_node_ids，已给来源用 source_ids。同轮搜索只可用真实返回的 source_urls，没有依据不创造来源。',
  parameters: {
    type: 'object', additionalProperties: false, required: ['candidates'],
    properties: { candidates: { type: 'array', maxItems: MAX_EXTRACT_CANDIDATES, items: {
      type: 'object', additionalProperties: false,
      required: ['claim', 'evidence', 'scope', 'kind', 'section', 'role', 'source_node_ids', 'source_ids', 'source_urls'],
      properties: {
        claim: { type: 'string', maxLength: 1200 },
        evidence: { type: 'string', maxLength: 4000 },
        scope: { type: 'string', maxLength: 2000 },
        kind: { type: 'string', enum: nodeKinds },
        section: { type: 'string', maxLength: 60 },
        role: { type: 'string', enum: RESEARCH_ROLES },
        source_node_ids: { type: 'array', maxItems: 5, items: { type: 'string' } },
        source_ids: { type: 'array', maxItems: 12, items: { type: 'string' } },
        source_urls: { type: 'array', maxItems: 12, items: { type: 'string', maxLength: 2048 } },
      },
    } } },
  },
};

function instructionsFor(payload, searchPlan) {
  if (payload.mode === 'graph') return GRAPH_INSTRUCTIONS;
  const today = new Date().toISOString().slice(0, 10);
  const task = payload.mode === 'discuss'
    ? `${DISCUSSION_INSTRUCTIONS}\n${RESEARCH_METHOD_INSTRUCTIONS}\n${INVESTOR_DISCUSSION_INSTRUCTIONS}`
    : EXTRACTION_INSTRUCTIONS;
  const retrieval = searchPlan.required
    ? '本轮必须先实际调用 web_search，随后给出有来源的自然语言回答；本轮不生成画布候选，用户可另行点击提炼。'
    : payload.mode === 'extract' || payload.searchMode === 'off'
      ? '本轮不允许联网；仅处理已提供的内容和来源。'
      : '本轮可按研究需要检索，稳定知识与纯材料分析不必搜索。';
  const continuation = payload.continueFromTurnId ? '\n这是用户明确请求的续写。sourceTurn 及 linkedSourceTurns 是同一问题已经保存的回答片段，按先前片段再到 sourceTurn 的顺序阅读；researchQuestion 是最初问题。接着最后一段未写完的位置完成剩余论证，不重复开场、不把既有内容整篇重写。先补全截断的句子或列表项，再完成必要的结论与边界。只使用原材料和已验证来源，不能把之前的分析当成新增证据；依据不足时明确缺口。只续写正文，不输出关于超时、费用或续写操作的解释。' : '';
  return `${SHARED_RESEARCH_INSTRUCTIONS}\n${task}\n当前日期（UTC）：${today}。\n本轮模式：${payload.mode}；搜索选择：${payload.searchMode}。${retrieval}${searchPlan.instructions ? `\n${searchPlan.instructions}` : ''}${continuation}`;
}

function shortened(text, maximum) {
  const marker = '［历史内容已截短］';
  return text.length > maximum ? text.slice(0, Math.max(0, maximum - marker.length)) + marker : text;
}

function historicalContext(value) {
  const result = { title: shortened(value.title || '', 240), question: shortened(value.question || '', 2000), nodes: [] };
  for (const node of value.nodes ?? []) {
    const compact = { ...node, text: shortened(node.text || '', 800), evidence: shortened(node.evidence || '', 800), scope: shortened(node.scope || '', 400), sourceTitle: shortened(node.sourceTitle || '', 240) };
    if (JSON.stringify({ ...result, nodes: [...result.nodes, compact] }).length > 9000) { result.truncated = true; break; }
    result.nodes.push(compact);
  }
  return result;
}

async function sourceTurn(db, userId, payload) {
  const sourceId = payload.continueFromTurnId || payload.sourceTurnId;
  if (!sourceId) return null;
  const row = await db.prepare('SELECT * FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND id = ?').bind(userId, payload.boardId, sourceId).first();
  if (!row) throw new StoreError(404, 'SOURCE_TURN_NOT_FOUND', '这轮回答不在当前画布中，请重新选择来源回答。');
  if (row.status === 'streaming') throw new StoreError(409, 'SOURCE_TURN_IN_PROGRESS', '这轮回答仍在生成，请等它结束后再操作。');
  if (payload.continueFromTurnId && !canContinueResearch(turnFromRow(row))) throw new StoreError(409, 'CONTINUATION_NOT_AVAILABLE', '这轮回答不适合从断点续写，请先刷新结果或重新提问。');
  if (['graph', 'extract'].includes(payload.mode)) {
    if (row.status !== 'completed') throw new StoreError(409, 'SOURCE_TURN_NOT_COMPLETED', '这轮回答尚未完整结束，请选一轮已完成的回答生成逻辑图。');
    if (row.mode === 'graph') throw new StoreError(400, 'INVALID_GRAPH_SOURCE', '请从原始研究回答生成逻辑图。已有逻辑图可以直接再次放入画布。');
    if (!row.answer?.trim() && !parseJson(row.candidates_json, []).some(candidate => candidate.claim?.trim())) throw new StoreError(400, 'SOURCE_TURN_EMPTY', '这轮回答还没有可整理的内容，请先完成讨论。');
  }
  if (row.mode === 'extract' || parseJson(row.research_meta_json, {}).continueFromTurnId) {
    const linked = [], seen = new Set([row.id]);
    let child = row;
    while (true) {
      const childMeta = parseJson(child.research_meta_json, {});
      const continuationParent = childMeta.continueFromTurnId;
      const parentId = continuationParent || (child.mode === 'extract' ? childMeta.sourceTurnId : null);
      if (!parentId) break; // A direct material extraction has no parent answer.
      if (typeof parentId !== 'string' || seen.has(parentId) || linked.length >= 4) throw new StoreError(409, 'GRAPH_SOURCE_CHAIN_INVALID', '原始研究的引用链过长或重复，请从原始回答生成逻辑图。');
      const parent = await db.prepare('SELECT * FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND id = ?').bind(userId, payload.boardId, parentId).first();
      if (!parent) throw new StoreError(404, 'GRAPH_SOURCE_CHAIN_MISSING', '这次提炼引用的原回答不在当前画布中，请重新选择原始研究回答。');
      const validParent = continuationParent ? canContinueResearch(turnFromRow(parent)) : parent.status === 'completed' && parent.mode !== 'graph';
      if (!validParent) throw new StoreError(409, 'GRAPH_SOURCE_CHAIN_INCOMPLETE', '这组研究的来源状态不完整，请重新选择原始回答。');
      seen.add(parentId); linked.unshift(parent); child = parent;
    }
    return { ...row, linkedSourceTurns: linked };
  }
  return row;
}

async function registerNodeSources(registry, nodes) {
  for (const node of nodes) {
    for (const source of node.sources ?? []) await registry.add(source);
    if (node.sourceUrl) await registry.add({ url: node.sourceUrl, title: node.sourceTitle });
  }
}

async function graphTurnInput(registry, selectedTurn) {
  const metadata = parseJson(selectedTurn.research_meta_json, {});
  const savedCandidates = parseJson(selectedTurn.candidates_json, []);
  const validCitations = recoverMarkdownCitations(selectedTurn.answer, metadata.sources || [], metadata.citations || []).slice(0, 160);
  const citedIds = new Set(validCitations.map(citation => citation.sourceId));
  const citedSources = [], candidateSources = [], relatedSources = [];
  const addSources = async (sources, target) => {
    for (const source of sources) {
      const known = await registry.add(source);
      if (known && !target.some(item => item.id === known.id)) target.push({ ...known });
    }
  };
  await addSources((metadata.sources || []).filter(source => citedIds.has(source.id)), citedSources);
  await addSources(savedCandidates.flatMap(candidate => [
    ...(candidate.sources || []), ...(candidate.sourceUrl ? [{ url: candidate.sourceUrl, title: candidate.sourceTitle }] : []),
  ]), candidateSources);
  await addSources((metadata.sources || []).filter(source => !citedIds.has(source.id)), relatedSources);
  const attachments = [];
  for (const attachment of (metadata.attachments || []).slice(0, 3)) {
    const source = await registry.add({ id: `attachment:${attachment.id}`, title: attachment.name, url: attachment.url });
    if (source) {
      attachments.push({ id: attachment.id, name: attachment.name, sourceId: source.id, originalFileIncluded: false });
      if (![...citedSources, ...candidateSources, ...relatedSources].some(item => item.id === source.id)) relatedSources.push({ ...source });
    }
  }
  const sourceCitations = validCitations.flatMap(citation => {
    const source = registry.fromId(citation.sourceId);
    return source ? [{ sourceId: source.id, startIndex: citation.startIndex, endIndex: citation.endIndex, ...answerCitationContext(selectedTurn.answer, citation) }] : [];
  });
  const candidateConclusions = savedCandidates.slice(0, MAX_EXTRACT_CANDIDATES).map(candidate => ({
    claim: candidate.claim, evidence: candidate.evidence, scope: candidate.scope || '', kind: candidate.kind,
    ...(candidate.section ? { section: candidate.section } : {}), ...(candidate.role ? { role: candidate.role } : {}),
    source_ids: [...new Set([
      ...(candidate.sources || []).map(source => registry.fromUrl(source.url)?.id),
      ...(candidate.sourceUrl ? [registry.fromUrl(candidate.sourceUrl)?.id] : []),
    ].filter(Boolean))],
  }));
  return {
    id: selectedTurn.id, question: selectedTurn.prompt, answer: selectedTurn.answer,
    candidateConclusions, citedSources, candidateSources, relatedSources, sourceCitations, attachments,
  };
}

async function sourceModelInput(payload, registry, selectedTurn, currentAttachments, fileInputs) {
  const linkedSourceTurns = [];
  for (const parent of selectedTurn.linkedSourceTurns || []) linkedSourceTurns.push(await graphTurnInput(registry, parent));
  const selected = await graphTurnInput(registry, selectedTurn);
  const includedIds = new Set(currentAttachments.map(item => item.id));
  for (const source of [...linkedSourceTurns, selected]) for (const attachment of source.attachments) {
    attachment.originalFileIncluded = includedIds.has(attachment.id);
  }
  const sourceNodes = new Map();
  if (payload.mode === 'extract' || payload.continueFromTurnId) {
    const sourceRows = [...(selectedTurn.linkedSourceTurns || []), selectedTurn];
    const normalizedSources = [...linkedSourceTurns, selected];
    for (const [index, row] of sourceRows.entries()) {
      const context = parseJson(row.context_json, { nodes: [] });
      normalizedSources[index].context = context;
      await registerNodeSources(registry, context.nodes || []);
      for (const node of context.nodes || []) sourceNodes.set(node.id, node);
    }
  }
  // Only explicit same-board parents and their verified originals are included.
  // Current composer selections and unrelated history stay out of this input.
  const content = JSON.stringify({
    mode: payload.mode, request: payload.prompt,
    ...(currentAttachments.length ? { attachments: currentAttachments } : {}),
    sourceTurn: {
      ...selected,
      researchQuestion: linkedSourceTurns[0]?.question || selected.question,
      ...(linkedSourceTurns.length ? { linkedSourceTurns } : {}),
    },
  });
  return { input: [{ role: 'user', content: fileInputs.length ? [{ type: 'input_text', text: content }, ...fileInputs] : content }], sourceNodes };
}

async function modelInput(db, userId, payload, registry, selectedTurn, attachments = [], fileInputs = []) {
  const currentAttachments = [];
  for (const [index, attachment] of attachments.entries()) {
    const source = await registry.add({ id: `attachment:${attachment.id}`, title: attachment.name, url: attachment.url }, true, true);
    if (source) currentAttachments.push({ id: attachment.id, name: attachment.name, inputFilename: fileInputs[index]?.filename, sourceId: source.id, url: source.url, originalFileIncluded: Boolean(fileInputs[index]) });
  }
  if (selectedTurn) return sourceModelInput(payload, registry, selectedTurn, currentAttachments, fileInputs);
  await registerNodeSources(registry, payload.context.nodes);
  const rows = selectedTurn ? [selectedTurn] : (await db.prepare("SELECT * FROM kh_research_turns WHERE owner_id = ? AND board_id = ? AND id <> ? AND status <> 'streaming' AND mode <> 'graph' ORDER BY created_at DESC, id DESC LIMIT 16").bind(userId, payload.boardId, payload.requestId).all()).results ?? [];
  const history = [];
  const sourceNodes = new Map();
  let count = 0;
  for (const row of rows) {
    const savedCandidates = parseJson(row.candidates_json, []);
    const candidates = savedCandidates.slice(0, MAX_EXTRACT_CANDIDATES).map(candidate => ({
      claim: shortened(candidate.claim || '', 1200), evidence: shortened(candidate.evidence || '', 800),
      scope: shortened(candidate.scope || '', 500), kind: candidate.kind,
      ...(candidate.section ? { section: candidate.section } : {}), ...(candidate.role ? { role: candidate.role } : {}),
      sourceTitle: shortened(candidate.sourceTitle || '', 300), sourceUrl: candidate.sourceUrl || '',
      sources: (candidate.sources || []).slice(0, 12).map(source => ({ id: source.id, title: shortened(source.title || '', 160) })),
    }));
    if (!row.answer && !candidates.length) continue;
    const context = historicalContext(parseJson(row.context_json, { nodes: [] }));
    const metadata = parseJson(row.research_meta_json, {});
    const historicalAttachments = [];
    for (const attachment of (metadata.attachments || []).slice(0, 3)) {
      const source = await registry.add({ id: `attachment:${attachment.id}`, title: attachment.name, url: attachment.url });
      if (source) historicalAttachments.push({ id: attachment.id, name: attachment.name, sourceId: source.id, url: source.url, originalFileIncluded: false });
    }
    const storedSources = metadata.sources || [];
    const validCitations = recoverMarkdownCitations(row.answer, storedSources, metadata.citations || []).slice(0, 160);
    const citedIds = new Set(validCitations.map(citation => citation.sourceId));
    const citedSources = [], consultedSources = [], candidateSources = [];
    const sourceGroups = [
      [storedSources.filter(source => citedIds.has(source.id)), citedSources],
      [savedCandidates.flatMap(candidate => candidate.sources || []), candidateSources],
      [storedSources.filter(source => !citedIds.has(source.id)), consultedSources],
    ];
    let sourceCharacters = 0;
    for (const [sources, target] of sourceGroups) for (const source of sources) {
      const known = await registry.add(source);
      if (!known || target.some(item => item.id === known.id)) continue;
      const compact = { ...known, title: shortened(known.title, 300) };
      const size = JSON.stringify(compact).length;
      if (citedSources.length + consultedSources.length + candidateSources.length < 40 && sourceCharacters + size <= 10000) { target.push(compact); sourceCharacters += size; }
    }
    let citationCharacters = 0;
    const sourceCitations = validCitations.flatMap(citation => {
      const known = registry.fromId(citation.sourceId);
      if (!known || !citedSources.some(source => source.id === known.id)) return [];
      const entry = { ...citation, sourceId: known.id, marker: row.answer.slice(citation.startIndex, citation.endIndex).slice(0, 600), ...answerCitationContext(row.answer, citation, 800) };
      const size = JSON.stringify(entry).length;
      if (citationCharacters + size > 6000) return [];
      citationCharacters += size;
      return [entry];
    });
    await registerNodeSources(registry, context.nodes);
    for (const candidate of savedCandidates) if (candidate.sourceUrl) await registry.add({ url: candidate.sourceUrl, title: candidate.sourceTitle });
    const userContent = JSON.stringify({ question: shortened(row.prompt, 6000), context, ...(historicalAttachments.length ? { attachments: historicalAttachments } : {}) });
    const metadataContent = { candidateConclusions: candidates, citedSources, consultedSources, candidateSources, sourceCitations, ...(row.status !== 'completed' ? { originalStatus: row.status } : {}) };
    while (JSON.stringify(metadataContent).length > 28000 && metadataContent.consultedSources.length) { metadataContent.consultedSources.pop(); metadataContent.historyTruncated = true; }
    while (JSON.stringify(metadataContent).length > 28000 && metadataContent.candidateConclusions.length > 1) { metadataContent.candidateConclusions.pop(); metadataContent.historyTruncated = true; }
    const replyBudget = Math.max(1000, 30000 - JSON.stringify(metadataContent).length - 100);
    const reply = shortened(row.answer, replyBudget);
    metadataContent.sourceCitations = sourceCitations.filter(citation => citation.endIndex <= (row.answer.length > replyBudget ? replyBudget - '［历史内容已截短］'.length : row.answer.length));
    const assistantContent = candidates.length || citedSources.length || consultedSources.length || candidateSources.length
      ? JSON.stringify({ reply, ...metadataContent })
      : shortened(row.answer, 30000);
    if (count + userContent.length + assistantContent.length > HISTORY_CHARS) break;
    count += userContent.length + assistantContent.length;
    history.unshift({ role: 'user', content: userContent }, { role: 'assistant', content: assistantContent });
    for (const node of context.nodes ?? []) if (!sourceNodes.has(node.id)) sourceNodes.set(node.id, node);
  }
  await registerNodeSources(registry, payload.context.nodes);
  for (const node of payload.context.nodes) sourceNodes.set(node.id, node);
  const content = JSON.stringify({ mode: payload.mode === 'discuss' ? 'discussion' : 'extract', question: payload.prompt, context: payload.context, ...(currentAttachments.length ? { attachments: currentAttachments } : {}), ...(payload.sourceTurnId ? { sourceTurnId: payload.sourceTurnId, instruction: '仅提炼上方指定历史回答，保留原有依据与边界；不增加新事实。' } : {}) });
  history.push({ role: 'user', content: fileInputs.length ? [{ type: 'input_text', text: content }, ...fileInputs] : content });
  return { input: history, sourceNodes };
}

async function checkedModelCandidates(argumentsText, sourceNodes, registry) {
  const args = JSON.parse(argumentsText);
  checkedObject(args, ['candidates'], '模型候选');
  if (!Array.isArray(args.candidates) || args.candidates.length > MAX_EXTRACT_CANDIDATES) throw new Error('Invalid candidate count');
  const mapped = args.candidates.map(item => {
    checkedObject(item, ['claim', 'evidence', 'scope', 'kind', 'section', 'role', 'source_node_ids', 'source_ids', 'source_urls'], '模型候选');
    if (['claim', 'evidence', 'scope', 'kind'].some(key => typeof item[key] !== 'string')) throw new Error('Incomplete candidate');
    if (item.role !== undefined && !RESEARCH_ROLES.includes(item.role)) throw new Error('Invalid research role');
    if (!Array.isArray(item.source_node_ids) || item.source_node_ids.length > 5 || item.source_node_ids.some(id => typeof id !== 'string' || !sourceNodes.has(id))) throw new Error('Unknown source node');
    const requestedIds = item.source_ids ?? [], requestedUrls = item.source_urls ?? [];
    if (!Array.isArray(requestedIds) || !Array.isArray(requestedUrls) || requestedIds.length > 12 || requestedUrls.length > 12) throw new Error('Invalid source references');
    const nodes = [...new Set(item.source_node_ids)].map(id => sourceNodes.get(id));
    const referenced = [];
    for (const id of requestedIds) {
      const source = typeof id === 'string' && registry.fromId(id);
      if (!source) throw new Error('Unknown source ID');
      referenced.push(source);
    }
    for (const url of requestedUrls) {
      const source = typeof url === 'string' && registry.fromUrl(url);
      if (!source) throw new Error('Unknown source URL');
      referenced.push(source);
    }
    for (const node of nodes) {
      for (const original of node.sources || []) {
        const source = registry.fromUrl(original.url);
        if (!source) throw new Error('Unavailable node source');
        referenced.push(source);
      }
      if (node.sourceUrl) {
        const source = registry.fromUrl(node.sourceUrl);
        if (!source) throw new Error('Unavailable node source');
        referenced.push(source);
      }
    }
    const sources = [...new Map(referenced.map(source => [source.url, source])).values()];
    if (sources.length > 12) throw new Error('Too many candidate sources');
    for (const source of sources) registry.include(source, true);
    return {
      claim: checkedText(item.claim, 1200, '候选正文'), evidence: checkedText(item.evidence, 4000, '候选依据'),
      scope: checkedText(item.scope, 2000, '候选边界'), kind: item.kind,
      ...(item.section !== undefined ? { section: checkedText(item.section, 60, '候选分组').trim() } : {}),
      ...(item.role !== undefined ? { role: item.role } : {}),
      sourceTitle: sources.length ? sources.map(source => source.title).join('；').slice(0, 1000) : nodes.length ? nodes.map(node => node.sourceTitle || '画布卡片').join('；').slice(0, 1000) : '本次研究对话 · AI 提炼',
      sourceUrl: sources[0]?.url || '', sources: sources.map(source => ({ ...source })),
    };
  });
  return candidatesWithIds(mapped);
}

function usageFromResponse(response) {
  return normalizeResponseUsage(response);
}

function incompleteResponseError(response, maxOutputTokens) {
  const reason = response?.incomplete_details?.reason;
  if (reason === 'max_output_tokens') return { code: 'OUTPUT_LIMIT', reason, message: `本轮已达到单次输出上限（${maxOutputTokens} tokens，包含推理与输出内容）；已有正文和来源已保留。` };
  if (reason === 'content_filter') return { code: 'AI_CONTENT_FILTER', reason, message: '模型服务因内容过滤停止了本轮生成；已有正文和来源已保留。没有自动重复调用。' };
  // Preserve only recognized reason codes; provider details can contain private data.
  return { code: 'AI_RESPONSE_INCOMPLETE', message: '模型服务返回了未完成的回复，但未提供可识别的中断原因；已有正文和来源已保留。没有自动重复调用。' };
}

function upstreamError(status, code, hasAttachments = false, detail = '') {
  if (code === 'device') return { code: 'DEVICE_ACCESS', message: '请在研究设置中停用后，重新选择启用文件。' };
  if (status === 401 || ['invalid_api_key', 'authentication_error'].includes(code)) return { code: 'AI_KEY_INVALID', message: 'API 密钥无效或已过期，请更新安全配置后重试。' };
  if (status === 403 || code === 'permission_denied') return { code: 'AI_ACCESS_DENIED', message: '当前 API 项目没有访问该模型的权限，请检查项目与模型权限。' };
  if (['credit_balance_exhausted', 'insufficient_quota', 'billing_hard_limit_reached'].includes(code)) return { code: 'AI_CREDIT_EXHAUSTED', message: 'API 返回额度或消费限制，请在领取赠送额度的组织里核对余额、有效期和限制。没有自动重试。' };
  if (status === 429 || code === 'rate_limit_exceeded') return { code: 'AI_RATE_LIMIT', message: 'API 暂时达到请求或 token 速率限制，请稍后明确重试。' };
  if (['context_length_exceeded', 'input_too_large', 'request_too_large'].includes(code) || (hasAttachments && /context.{0,16}(length|window)|too many tokens|maximum context/i.test(String(detail)))) return { code: 'AI_INPUT_TOO_LARGE', message: '本轮材料超过模型可读取的长度，请减少附件、拆分长文档，或缩小所选卡片范围后重新发送。原件没有被截断。' };
  if (hasAttachments && (status === 400 || /file|document|parse/i.test(String(code)))) return { code: 'AI_ATTACHMENT_REJECTED', message: '模型未能读取这批附件。请确认文件未加密且内容完整，必要时重新导出 PDF 或 UTF-8 文本，再减少附件逐份重试。没有自动重复调用。' };
  if (status === 400 || status === 404 || code === 'model_not_found') return { code: 'AI_MODEL_CONFIGURATION', message: 'API 暂未接受当前模型或请求配置，请检查服务端模型设置。' };
  return { code: 'AI_SERVICE_ERROR', message: '模型服务暂时未完成请求，已保留现有内容。没有自动重复调用。' };
}

async function* responseEvents(body, onActivity, signal) {
  if (!body) throw new Error('Missing stream');
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  // Native fetch aborts its body, but also release a pending read explicitly.
  // This covers a body whose underlying transport ignores the fetch signal.
  const stopReading = () => { reader.cancel().catch(() => {}); };
  signal?.addEventListener('abort', stopReading, { once: true });
  if (signal?.aborted) stopReading();
  try {
    while (true) {
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      const { value, done } = await reader.read();
      if (signal?.aborted) throw new DOMException('Aborted', 'AbortError');
      if (!done && value?.byteLength) onActivity?.();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      buffer = buffer.replace(/\r\n/g, '\n');
      if (buffer.length > 262144) throw new Error('Oversized stream event');
      let boundary;
      while ((boundary = buffer.indexOf('\n\n')) !== -1) {
        const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
        const data = frame.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        if (!data || data === '[DONE]') continue;
        yield JSON.parse(data);
      }
      if (done) break;
    }
  } finally {
    signal?.removeEventListener('abort', stopReading);
    // Releasing the transport must not delay a provider-confirmed terminal
    // result. Some underlying streams never settle their cancel promise; the
    // outer lifecycle still aborts fetch after saving and sending the result.
    void reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

function sse(event, data) { return encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`); }
const streamHeaders = { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-store, no-transform', 'X-Content-Type-Options': 'nosniff', 'X-Accel-Buffering': 'no' };

function lifecycleError(reason) {
  if (reason === 'idle') return { code: 'AI_IDLE_TIMEOUT', message: '模型服务连续 5 分钟未返回进展，本轮已停止；已有正文和来源已保留。没有自动重复调用。' };
  if (reason === 'total') return { code: 'AI_TOTAL_TIMEOUT', message: '本轮研究已达到 30 分钟执行上限，已有正文和来源已保留。没有自动重复调用。' };
  return { code: 'RESEARCH_STORAGE_TIMEOUT', message: '研究记录连续 3 分钟未能确认保存，为避免重复生成已停止本轮。请保留当前文字，连接恢复后可刷新记录确认。' };
}

async function settlePersistence(promise, timeoutMs = 10000) {
  let timer;
  try {
    return await Promise.race([promise, new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error('Research persistence did not settle')), timeoutMs);
    })]);
  } finally { clearTimeout(timer); }
}

function replayStream(turn) {
  const frames = [sse('meta', { turn, replay: true })];
  frames.push(sse('sources', { sources: turn.sources, citations: turn.citations, webSearchUsed: turn.webSearchUsed }));
  if (turn.candidates.length) frames.push(sse('candidates', { items: turn.candidates }));
  if (turn.status === 'completed' && turn.graph) frames.push(sse('graph', { graph: turn.graph }));
  if (turn.error) frames.push(sse('error', { ...turn.error, turn }));
  frames.push(sse('done', { turn, replay: true }));
  return new Response(new ReadableStream({ start(controller) { for (const frame of frames) controller.enqueue(frame); controller.close(); } }), { headers: streamHeaders });
}

export async function streamResearch(request, env, userId, rawPayload, executionContext) {
  sameOrigin(request);
  let payload = validateResearchRequest(rawPayload);
  const db = database(env.DB);
  const config = settings(env, payload.mode);
  const reserved = await reserveTurn(db, userId, payload, config, env, new URL(request.url).origin);
  if (reserved.replay) return replayStream(reserved.turn);
  const selectedTurn = reserved.selectedTurn;
  const turn = reserved.turn;
  // Keep the submitted request fingerprint unchanged; material resolution belongs
  // to this reserved execution and is replayed from its stored metadata.
  payload = { ...payload, searchMode: turn.searchMode };
  const graphMode = payload.mode === 'graph';
  const registry = new ResearchSources();
  const textParts = new ResearchText(registry);
  const searchAllowed = payload.mode === 'discuss' && payload.searchMode !== 'off';
  const searchPlan = researchSearchPlan(payload);
  const requiredSearch = searchPlan.required;
  const abort = new AbortController();
  let cancelled = false, timeoutReason = null, checkpointError = null, closed = false, finished = false, pump, lifecycle;
  const cancel = () => { if (finished) return; cancelled = true; lifecycle?.finish(); abort.abort(); };
  request.signal.addEventListener('abort', cancel, { once: true });
  if (request.signal.aborted) cancel();
  const body = new ReadableStream({
    start(controller) {
      const send = (event, data) => {
        if (closed) return;
        try { controller.enqueue(sse(event, data)); } catch { closed = true; cancel(); }
      };
      const keepAlive = () => {
        if (closed || finished) return;
        try { controller.enqueue(encoder.encode(': keep-alive\n\n')); } catch { closed = true; cancel(); }
      };
      let lastSources = '', lastStage = '';
      const progress = (stage, message) => {
        if (lastStage !== stage) { lastStage = stage; send('progress', { stage, message }); }
      };
      const warning = message => {
        turn.warnings ??= [];
        if (!turn.warnings.includes(message) && turn.warnings.length < 8) { turn.warnings.push(message); send('warning', { message }); }
      };
      const syncSources = (force = false) => {
        turn.citations = textParts.citations(); turn.sources = registry.sources();
        const data = { sources: turn.sources, citations: turn.citations, webSearchUsed: turn.webSearchUsed };
        const signature = JSON.stringify(data);
        if (force || lastSources !== signature) { lastSources = signature; send('sources', data); }
      };
      send('meta', { turn });
      pump = (async () => {
        lifecycle = createResearchLifecycle({ onTimeout: reason => { timeoutReason = reason; abort.abort(); } });
        let checkpoint = Promise.resolve();
        let checkpointRunning = false, pendingSnapshot = null;
        const persist = () => {
          if (finished || checkpointError) return checkpoint;
          pendingSnapshot = structuredClone(turn);
          if (checkpointRunning) return checkpoint;
          checkpointRunning = true;
          checkpoint = (async () => {
            while (pendingSnapshot && !finished && !checkpointError) {
              const snapshot = pendingSnapshot; pendingSnapshot = null;
              try {
                await saveTurn(db, userId, snapshot);
                lifecycle.checkpointSucceeded();
              } catch (error) {
                if (error?.code === 'RESEARCH_LEASE_LOST') {
                  checkpointError = { code: error.code, message: error.message };
                  lifecycle.finish();
                  abort.abort();
                }
                // One failed write must not poison later checkpoints or stop a
                // healthy model stream. The durable-lease watchdog bounds how
                // long inference may continue without confirmed persistence.
              }
            }
          })().finally(() => { checkpointRunning = false; });
          return checkpoint;
        };
        const heartbeat = setInterval(() => { if (!finished) { keepAlive(); persist(); } }, RESEARCH_HEARTBEAT_MS);
        let lastCheckpoint = Date.now();
        let pendingGraph, responseIncomplete = false;
        try {
          const access = researchAccess();
          if (graphMode) progress('mapping', '正在梳理核心结论与逻辑关系');
          if (turn.attachments.length) progress('reading', turn.reusedAttachmentTurnId ? '正在重新读取这轮研究对应的材料原件' : '正在准备本轮所选附件');
          const files = await attachmentInputs(env, userId, payload.boardId, turn.attachments, abort.signal);
          const { input, sourceNodes } = await modelInput(db, userId, payload, registry, selectedTurn, turn.attachments, files);
          if (abort.signal.aborted) throw new DOMException('Aborted', 'AbortError');
          const webTool = { type: 'web_search', search_context_size: 'medium' };
          const tools = graphMode ? [graphTool] : requiredSearch ? [webTool] : searchAllowed ? [webTool, candidateTool] : [candidateTool];
          const modelRequest = {
            model: config.model, input, instructions: instructionsFor(payload, searchPlan),
            stream: true, store: false, max_output_tokens: config.maxOutputTokens,
            tools, parallel_tool_calls: false,
            tool_choice: graphMode ? { type: 'function', name: graphTool.name } : requiredSearch ? 'required' : payload.mode === 'extract' ? { type: 'function', name: candidateTool.name } : 'auto',
            ...(searchAllowed ? { include: ['web_search_call.action.sources'], max_tool_calls: searchPlan.maxToolCalls } : {}),
            ...(/^gpt-6\.[23](?:-|$)/.test(config.model) ? { reasoning: { effort: config.reasoningEffort } } : {}),
          };
          const upstream = await fetch(researchEndpoint, {
            redirect: 'error', credentials: 'omit',
            method: 'POST', headers: { Authorization: `Bearer ${access}`, 'Content-Type': 'application/json' },
            body: JSON.stringify(modelRequest), signal: abort.signal,
          });
          if (!upstream.ok) {
            const failure = await upstream.json().catch(() => null);
            const details = upstreamError(upstream.status, failure?.error?.code, turn.attachments.length > 0, failure?.error?.message);
            throw Object.assign(new Error(details.message), { publicError: details });
          }
          if (!upstream.headers.get('content-type')?.includes('text/event-stream')) throw new Error('Expected stream');
          const toolNames = new Map(), queuedTools = new Map(), observedSearchIds = new Set(), observedWebIds = new Set();
          let unidentifiedWebCall = false;
          const observeWebIdentity = id => {
            if (typeof id === 'string' && id.length) observedWebIds.add(id);
            else unidentifiedWebCall = true;
          };
          const observeSearchCall = id => {
            if (typeof id === 'string' && id.length) observedSearchIds.add(id);
            turn.webSearchCalls = observedSearchIds.size;
          };
          let completed = false, rejectedCandidates = false, completedWebCall = false;
          const queueTool = (id, name, args) => {
            if (name !== (graphMode ? graphTool.name : candidateTool.name) || typeof args !== 'string') return;
            if (args.length > (graphMode ? 200000 : 250000) || (queuedTools.size >= (graphMode ? 1 : 5) && !queuedTools.has(id)) || (graphMode && typeof id !== 'string')) { rejectedCandidates = true; return; }
            queuedTools.set(id, args);
          };
          const observeItem = async (item, outputIndex) => {
            if (item?.type === 'web_search_call') {
              if (graphMode) throw invalidGraphError();
              turn.webSearchUsed = true;
              observeWebIdentity(item.id);
              if (item.status === 'completed' && item.action?.type === 'search') observeSearchCall(item.id);
              if (item.status === 'completed') completedWebCall = true;
              for (const source of (item.action?.sources || []).slice(0, 200)) await registry.add(source, true);
              progress('reading', '正在核对检索来源');
            } else if (item?.type === 'message') {
              if (graphMode) return;
              await textParts.reconcileMessage(item, outputIndex);
              const answer = textParts.answer();
              if (answer.length > MAX_ANSWER) throw Object.assign(new Error('Answer too long'), { publicError: { code: 'OUTPUT_LIMIT', message: '本轮回复已达到站内长度限制，已有内容已保留。' } });
              turn.answer = answer;
            } else if (item?.type === 'function_call') queueTool(item.id, item.name, item.arguments);
          };
          const observeResponse = async response => {
            for (const [index, item] of (response?.output || []).entries()) await observeItem(item, index);
            const usage = usageFromResponse(response);
            if (usage) turn.usage = usage;
            // Terminal output is authoritative and may include calls whose
            // intermediate stream events were omitted. Only search actions
            // incur the documented web-search call fee (open/find are separate
            // browsing actions). Never bill by number of returned sources.
            if (Array.isArray(response?.output)) {
              const calls = response.output.filter(item => item?.type === 'web_search_call');
              const outputWebIds = new Set(calls.flatMap(item => typeof item.id === 'string' && item.id ? [item.id] : []));
              const allObservedCallsPresent = !unidentifiedWebCall && [...observedWebIds].every(id => outputWebIds.has(id));
              const searches = calls.filter(item => item.status === 'completed' && item.action?.type === 'search');
              const terminalIds = new Set(searches.map((item, index) => typeof item.id === 'string' && item.id ? item.id : `anonymous:${index}`));
              if (terminalIds.size >= observedSearchIds.size) {
                turn.webSearchCalls = terminalIds.size;
                turn.webSearchCallsComplete = allObservedCallsPresent && calls.every(item => item.status === 'completed' && ['search', 'open_page', 'find_in_page'].includes(item.action?.type));
              } else turn.webSearchCallsComplete = false;
            }
            syncSources();
          };
          const finishCandidates = async () => {
            if (graphMode) {
              if (rejectedCandidates || queuedTools.size !== 1) throw invalidGraphError();
              pendingGraph = await checkedModelGraph(queuedTools.values().next().value, payload.requestId, payload.sourceTurnId, args => checkedModelCandidates(args, sourceNodes, registry));
              return;
            }
            for (const args of queuedTools.values()) {
              try {
                const items = await checkedModelCandidates(args, sourceNodes, registry);
                const maximum = payload.mode === 'extract' ? MAX_EXTRACT_CANDIDATES : 5;
                for (const item of items) if (!turn.candidates.some(candidate => candidate.id === item.id) && turn.candidates.length < maximum) turn.candidates.push(item);
              } catch { rejectedCandidates = true; warning('回复已保留，但这次候选的格式或来源未通过检查。你仍可选中回复里的句子收录。'); }
            }
            if (turn.candidates.length) send('candidates', { items: turn.candidates });
            syncSources();
          };
          for await (const event of responseEvents(upstream.body, () => lifecycle.activity(), abort.signal)) {
            if (abort.signal.aborted) throw new DOMException('Aborted', 'AbortError');
            if (['response.output_text.delta', 'response.refusal.delta'].includes(event.type) && typeof event.delta === 'string') {
              if (graphMode) continue;
              if (turn.answer.length + event.delta.length > MAX_ANSWER) throw Object.assign(new Error('Answer too long'), { publicError: { code: 'OUTPUT_LIMIT', message: '本轮回复已达到站内长度限制，已有内容已保留。' } });
              textParts.append(event); turn.answer = textParts.answer();
              progress('synthesizing', '正在形成回答'); send('delta', { text: event.delta });
            } else if (event.type === 'response.output_text.annotation.added') {
              if (graphMode) continue;
              await textParts.annotate(event.item_id, event.content_index, event.annotation, event.output_index);
              syncSources();
            } else if (event.type === 'response.content_part.done') {
              if (graphMode) continue;
              if (['output_text', 'refusal'].includes(event.part?.type)) {
                const part = textParts.part(event.item_id, event.content_index, event.output_index);
                const finalText = event.part.type === 'refusal' ? event.part.refusal : event.part.text;
                if (typeof finalText === 'string' && finalText.length <= MAX_ANSWER) part.text = finalText;
                for (const annotation of event.part.annotations || []) await textParts.annotate(event.item_id, event.content_index, annotation, event.output_index);
                const answer = textParts.answer();
                if (answer.length > MAX_ANSWER) throw Object.assign(new Error('Answer too long'), { publicError: { code: 'OUTPUT_LIMIT', message: '本轮回复已达到站内长度限制，已有内容已保留。' } });
                turn.answer = answer; syncSources();
              }
            } else if (['response.web_search_call.in_progress', 'response.web_search_call.searching', 'response.web_search_call.completed'].includes(event.type)) {
              if (graphMode) throw invalidGraphError();
              turn.webSearchUsed = true;
              observeWebIdentity(event.item_id);
              progress(event.type.endsWith('.completed') ? 'reading' : 'searching', event.type.endsWith('.completed') ? '正在核对检索来源' : '正在检索公开资料');
              syncSources();
            } else if (event.type === 'response.output_item.added' && event.item?.type === 'web_search_call') {
              if (graphMode) throw invalidGraphError();
              turn.webSearchUsed = true;
              observeWebIdentity(event.item.id);
              syncSources();
            } else if (event.type === 'response.output_item.added' && event.item?.type === 'function_call') {
              toolNames.set(event.item.id, event.item.name);
            } else if (event.type === 'response.function_call_arguments.done') {
              queueTool(event.item_id, toolNames.get(event.item_id), event.arguments);
            } else if (event.type === 'response.output_item.done') {
              await observeItem(event.item, event.output_index); syncSources();
            } else if (event.type === 'response.completed') {
              lifecycle.finish();
              await observeResponse(event.response); await finishCandidates();
              completed = true; break;
            } else if (event.type === 'response.incomplete') {
              lifecycle.finish();
              responseIncomplete = true;
              await observeResponse(event.response);
              throw Object.assign(new Error('Incomplete response'), { publicError: incompleteResponseError(event.response, config.maxOutputTokens) });
            } else if (['response.failed', 'error'].includes(event.type)) {
              lifecycle.finish();
              if (event.response) await observeResponse(event.response);
              const code = event.response?.error?.code || event.code;
              const details = upstreamError(code === 'rate_limit_exceeded' ? 429 : 500, code, turn.attachments.length > 0, event.response?.error?.message || event.message);
              throw Object.assign(new Error(details.message), { publicError: details });
            }
            if (Date.now() - lastCheckpoint > 1000) { persist(); lastCheckpoint = Date.now(); }
          }
          if (!completed) throw Object.assign(new Error('Stream ended early'), { publicError: { code: 'STREAM_INTERRUPTED', message: '连接在回复完成前中断，已有内容和来源已保留。重新生成会开始一次新的调用。' } });
          if (requiredSearch && !completedWebCall) throw Object.assign(new Error('Required search absent'), { publicError: { code: 'WEB_SEARCH_REQUIRED', message: '本轮未返回已完成的联网检索记录，结果尚未完成来源核验。没有自动重复调用。' } });
          if (turn.webSearchUsed && !turn.sources.length) warning('本轮检索未返回可展示的来源，具体信息仍需核验。');
          if (graphMode) {
            if (abort.signal.aborted) throw new DOMException('Aborted', 'AbortError');
            if (!pendingGraph) throw invalidGraphError();
            turn.graph = pendingGraph;
            turn.answer = pendingGraph.nodes.length
              ? `已整理成 ${pendingGraph.nodes.length} 个核心节点、${pendingGraph.edges.length} 条逻辑关系。节点与连线均可继续编辑，推断关系会单独标明。`
              : '这轮回答还不足以形成有依据的逻辑图，没有添加节点。可以继续讨论、补充依据后再生成。';
            send('delta', { text: turn.answer });
          }
          if (!turn.answer) {
            turn.answer = turn.candidates.length ? `已提炼 ${turn.candidates.length} 条候选。点击需要保留的观点即可放到画布。` : rejectedCandidates ? '本轮候选的格式或来源未通过检查，没有生成可收录的候选。可以补充材料后再提炼。' : payload.mode === 'extract' ? '这次没有形成适合保留的核心候选。可以补充依据，或指定想提炼的内容。' : '这次没有返回可展示的文字。可以明确问题后再发起新一轮。';
            send('delta', { text: turn.answer });
          }
          turn.status = 'completed';
        } catch (error) {
          if (graphMode) delete turn.graph;
          turn.status = cancelled || timeoutReason || checkpointError || responseIncomplete || turn.answer ? 'interrupted' : 'error';
          turn.error = cancelled ? { code: 'STOPPED', message: '已停止生成，收到的内容和来源已保留。' }
            : checkpointError || (timeoutReason ? lifecycleError(timeoutReason)
              : error.publicError || (error instanceof StoreError ? { code: error.code, message: error.message } : { code: 'STREAM_INTERRUPTED', message: '模型连接暂时中断，已有内容和来源已保留。没有自动重复调用。' }));
        } finally {
          finished = true;
          lifecycle.finish(); clearInterval(heartbeat); pendingSnapshot = null;
          request.signal.removeEventListener('abort', cancel);
          abort.abort();
          syncSources(true);
          try {
            await settlePersistence(checkpoint).catch(() => {});
            await settlePersistence(saveTurn(db, userId, turn));
          } catch { warning('本轮回复暂未完整保存，请先保留当前内容。恢复连接时不会自动重复调用。'); }
          if (turn.error) send('error', { ...turn.error, turn });
          if (turn.status === 'completed' && turn.graph) send('graph', { graph: turn.graph });
          send('done', { turn });
          if (!closed) { closed = true; controller.close(); }
        }
      })();
      executionContext?.waitUntil?.(pump);
    },
    cancel() { closed = true; cancel(); return pump; },
  });
  return new Response(body, { headers: streamHeaders });
}
