import { activate, disconnect } from '../core/access.js';
import React, { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { Sparkles, PanelLeftClose, RefreshCw, Plus, Square, LoaderCircle, Check, MessageSquare, Scissors, Layers3, X, AlertCircle, Globe2, BookOpen, ChevronDown, ArrowDown, Paperclip, Upload, Network, Scan, Info, SlidersHorizontal, MoreHorizontal, Maximize2, Minimize2 } from 'lucide-react';
import { getResearchHistory, getResearchStatus, getResearchAttachments, uploadResearchAttachment, streamResearch, recoverResearchTurn } from './researchApi.js';
import { selectedContext, openResearchSource } from './bridge.js';
import { uid, isCandidateAccepted } from './canvasState.js';
import { mergeResearchTurns } from './researchState.js';
import { graphPresence } from './logicGraph.js';
import { continuationDecision, continuationRequest, researchQuestion } from './researchContinuation.js';
import { GRAPH_PROMPT, EXTRACTION_PROMPT, candidateGroups, extractionSourceId, canGenerateGraph, completedGraph, createGraphCompletionGate, graphGenerationDecision, graphSourceForRegeneration, graphRequest, savedGraphForSource, unresolvedGraphForSource } from './researchGraphActions.js';
import { COVERAGE_DIMENSION_LABELS } from '../shared/research-contract.js';
import { citedSourceGroups, contentSources, normalizeSources, modelLabel, reasoningLabel, SEARCH_LABELS } from './researchSources.js';
import { researchDocument } from './researchMarkdown.js';
import SourceList from './SourceList.jsx';
import DismissibleDetails from './DismissibleDetails.jsx';
import { useDismissibleLayer } from './useDismissibleLayer.js';
import { captureResearchScrollAnchor, isResearchNearBottom, researchAnchorScrollTop } from './researchScrollAnchor.js';
import AttachmentPanel, { TurnAttachments } from './AttachmentPanel.jsx';
import { EMPTY_ATTACHMENTS, attachmentFileError, attachmentLimits, attachmentSearchMode, attachmentSubmission, defaultAttachmentPrompt, normalizeAttachment, reduceAttachmentState } from './researchAttachments.js';

const EMPTY = { turns: [], loaded: false, loading: false, error: '' };
const safeText = value => typeof value === 'string' ? value : '';
const candidateReceipt = turn => turn.mode === 'extract' && turn.candidates?.length > 0 && /^已提炼 \d+ 条候选。点击需要保留的观点即可放到画布。$/.test(safeText(turn.answer).trim());

function CitationLink({ source, onError }) {
  return <a className="inline-citation" data-source-id={source.id} href={source.url} title={source.title || source.url} aria-label={`查看来源 ${source.number}：${source.title || new URL(source.url).hostname}`} target="_blank" rel="noopener noreferrer" onClick={event => { event.preventDefault(); openResearchSource(source.url).catch(error => onError?.(error.message || '来源暂时无法打开。')); }}>[{source.number}]</a>;
}

function AnswerInline({ nodes, onError }) {
  return nodes.map((node, index) => {
    if (node.type === 'text') return <React.Fragment key={index}>{node.text}</React.Fragment>;
    if (node.type === 'strong') return <strong key={index}><AnswerInline nodes={node.children} onError={onError} /></strong>;
    if (node.type === 'code') return <code key={index}>{node.text}</code>;
    if (node.type === 'citations') return <span className="answer-citations" key={index}>{node.sources.map(source => <CitationLink key={source.id} source={source} onError={onError} />)}</span>;
    if (node.type === 'link') return <a key={index} className={`answer-markdown-link ${node.source ? 'inline-reference' : ''}`} data-source-id={node.source?.id} href={node.url} target="_blank" rel="noopener noreferrer" title={node.source?.title || node.url} onClick={event => { event.preventDefault(); openResearchSource(node.url).catch(error => onError?.(error.message || '链接暂时无法打开。')); }}><AnswerInline nodes={node.children} onError={onError} />{node.source && <span className="citation-number">[{node.source.number}]</span>}</a>;
    return null;
  });
}

function AnswerText({ text, turnId, citations, sources, onSelect, onError }) {
  const annotated = useMemo(() => researchDocument(text, citations, sources), [text, citations, sources]);
  return <div className="conversation-answer" data-turn-id={turnId} onMouseUp={onSelect} onKeyUp={onSelect}>
    {annotated.blocks.map((block, index) => {
      if (block.type === 'heading') return <h4 key={index}><AnswerInline nodes={block.children} onError={onError} /></h4>;
      if (block.type === 'code') return <pre className="answer-code" key={index}><code>{block.text}</code></pre>;
      if (block.type === 'quote') return <blockquote key={index}><AnswerInline nodes={block.children} onError={onError} /></blockquote>;
      if (block.type === 'list') {
        const List = block.ordered ? 'ol' : 'ul';
        return <List className="answer-list" start={block.ordered ? block.start : undefined} key={index}>{block.items.map((item, itemIndex) => <li key={itemIndex}><AnswerInline nodes={item} onError={onError} /></li>)}</List>;
      }
      if (block.type === 'table') return <div className="answer-table-wrap" key={index} tabIndex={0} role="region" aria-label="研究对照表，可横向滚动"><table><thead><tr>{block.header.map((cell, cellIndex) => <th key={cellIndex} scope="col" style={{ textAlign: block.alignment[cellIndex] }}><AnswerInline nodes={cell} onError={onError} /></th>)}</tr></thead><tbody>{block.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => <td key={cellIndex} style={{ textAlign: block.alignment[cellIndex] || 'left' }}><AnswerInline nodes={cell} onError={onError} /></td>)}</tr>)}</tbody></table></div>;
      return <p key={index}><AnswerInline nodes={block.children} onError={onError} /></p>;
    })}
    {annotated.fallbackSources.length > 0 && <span className="citation-fallback"><span>相关引用</span>{annotated.fallbackSources.map(source => <CitationLink key={source.id} source={source} onError={onError} />)}</span>}
  </div>;
}

function TurnSources({ turn, onError }) {
  const groups = citedSourceGroups(turn.sources, turn.citations, turn.answer);
  return <div className="conversation-turn-sources"><SourceList sources={groups.cited} title="引用来源" compact numbered onError={onError} /><SourceList sources={groups.related} title={turn.webSearchUsed ? '其他检索参考' : '相关材料'} compact onError={onError} /></div>;
}

const progressTitles = { searching: '正在检索', reading: '正在阅读来源', synthesizing: '正在整理回答', mapping: '正在梳理逻辑关系' };
const isFinishedTurn = turn => ['completed', 'interrupted', 'error'].includes(turn?.status);
function ResearchActivity({ request, progress, compact = false }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    if (!request) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [request]);
  const seconds = request ? Math.max(0, Math.floor((now - request.startedAt) / 1000)) : 0;
  const waiting = request && now - request.lastEventAt >= 20000;
  const label = !request ? '等待同步生成结果' : request.recovering ? '正在同步已保存内容' : waiting ? '等待后续内容' : progressTitles[progress?.stage] || (request.mode === 'graph' ? '正在梳理逻辑关系' : '正在生成');
  return <div className={`research-activity ${compact ? 'is-compact' : ''}`} role="status"><LoaderCircle size={13} className="spin" /><span>{label}</span>{request && <time aria-hidden="true" title={`已用时 ${seconds} 秒`}>{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</time>}</div>;
}

function CandidateResults({ candidates, boardId, disabled, wasAccepted, onAccept, onError }) {
  const candidateCard = (candidate, index) => <div className="conversation-candidate" key={candidate.id || index}>
    <p>{candidate.claim}</p>
    {(candidate.evidence || candidate.scope || contentSources(candidate).length > 0) && <details className="candidate-evidence"><summary>依据与来源</summary>{candidate.evidence && <p>{candidate.evidence}</p>}{candidate.scope && <p>{candidate.scope}</p>}<SourceList sources={contentSources(candidate)} onError={onError} /></details>}
    <button disabled={disabled || wasAccepted(candidate)} onClick={() => onAccept?.({ ...candidate, boardId })}>{wasAccepted(candidate) ? <Check size={13} /> : <Plus size={13} />}{wasAccepted(candidate) ? '已在画布中' : '放入画布'}</button>
  </div>;
  return <div className="conversation-candidates"><div className="conversation-candidate-heading"><Scissors size={13} /><span>可收录 · {candidates.length}</span></div>{candidateGroups(candidates).map(group => group.title
    ? <section className="candidate-group" key={group.title} aria-label={group.title}><h4>{group.title}</h4>{group.candidates.map(candidateCard)}</section>
    : <React.Fragment key="ungrouped">{group.candidates.map(candidateCard)}</React.Fragment>)}</div>;
}

function ContinueResearchAction({ turn, turns, boardId, disabled, onContinue, onView }) {
  const decision = continuationDecision({ turn, turns, boardId });
  if (decision.action === 'unavailable') return null;
  const viewing = decision.action === 'view';
  return <button type="button" className="continue-research-button" disabled={!viewing && disabled}
    title={viewing ? '查看这轮研究已有的续写' : '从断点接着写，会发起一次新的 API 调用'}
    onClick={() => viewing ? onView(decision.turn.id) : onContinue(turn)}>
    {viewing ? <BookOpen size={14} /> : <RefreshCw size={14} />}{viewing ? '查看续写' : '接着写完'}
  </button>;
}

function GraphCoverage({ coverage }) {
  if (!Array.isArray(coverage) || !coverage.length) return null;
  const gaps = coverage.filter(item => item.status !== 'covered').length;
  const statusLabels = { covered: '已覆盖', partial: '部分覆盖', not_covered: '未覆盖' };
  return <details className="graph-coverage"><summary>材料覆盖{gaps > 0 && <span>{gaps} 项待补</span>}</summary><dl>{coverage.map(item => <div key={item.dimension}><dt>{COVERAGE_DIMENSION_LABELS[item.dimension]}<span>{statusLabels[item.status]}</span></dt>{item.note && <dd>{item.note}</dd>}</div>)}</dl></details>;
}

function GraphResult({ turn, board, disabled, regenerationDisabled, onApply, onRegenerate }) {
  const graph = completedGraph(turn);
  if (!graph?.nodes.length) return null;
  const present = graphPresence(board, graph).present;
  const sections = (Array.isArray(graph.sections) ? graph.sections : []).map(section => {
    const frame = board.nodes.find(node => node.data.kind === 'frame' && node.data.sourceGraphId === graph.id && node.data.sourceGraphSectionId === section.id);
    return frame ? { ...section, title: frame.data.text || section.title } : section;
  });
  return <section className="conversation-graph-result" aria-label="生成的逻辑图">
    <div className="graph-result-heading"><Network size={15} /><span>逻辑图</span><div className="graph-result-tools">{present && <span className="graph-result-present" title="已在画布" aria-label="已在画布"><Check size={14} /></span>}<DismissibleDetails className="graph-result-options"><summary aria-label="逻辑图更多操作" title="更多操作"><MoreHorizontal size={16} /></summary><div><button type="button" disabled={disabled || regenerationDisabled} title="根据同一研究来源重新梳理，生成新图并保留已有内容" onClick={event => { event.currentTarget.closest('details').open = false; onRegenerate?.(turn); }}><RefreshCw size={14} />重新梳理</button></div></DismissibleDetails></div></div>
    <h4>{graph.title || '这轮研究的核心逻辑'}</h4>
    <p title={`${graph.edges.length} 条逻辑关系`}>{graph.nodes.length} 个要点{sections.length > 0 && <><span>·</span>{sections.length} 个分段</>}</p>
    {sections.length > 0 && <nav className="graph-section-nav" aria-label="分段查看逻辑图">{sections.map(section => <button key={section.id} type="button" disabled={disabled} aria-label={`查看分段：${section.title}`} title={`查看 ${graph.nodes.filter(node => node.sectionId === section.id).length} 个要点`} onClick={() => onApply(turn.boardId, graph, { focusSectionId: section.id })}><span>{section.title}</span></button>)}</nav>}
    <GraphCoverage coverage={graph.coverage} />
    <button type="button" disabled={disabled} onClick={() => onApply(turn.boardId, graph)}>{present ? <Scan size={14} /> : <Plus size={14} />}{present ? sections.length ? '查看全图' : '查看逻辑图' : '放入画布'}</button>
  </section>;
}

function GenerateGraphAction({ turn, turns, board, active, disabled, configured, onGenerate, onApply, onResume }) {
  const saved = savedGraphForSource(turns, board.id, turn.id);
  const unresolved = saved ? null : unresolvedGraphForSource(turns, board.id, turn.id);
  const present = saved ? graphPresence(board, saved).present : false;
  const generating = active?.boardId === board.id && active?.mode === 'graph' && active?.sourceTurnId === turn.id;
  const title = generating ? '生成中…' : saved ? present ? '查看逻辑图' : '放入画布' : unresolved ? '恢复逻辑图' : '生成逻辑图';
  return <button type="button" className={`graph-generate-button ${saved ? 'has-result' : ''}`} aria-label={title} title={saved ? '定位已保存的逻辑图' : '根据这轮研究与原材料生成逻辑图'} disabled={disabled || (!saved && !unresolved && !configured)} onClick={() => saved ? onApply(board.id, saved) : unresolved ? onResume(unresolved) : onGenerate(turn)}>
    {generating ? <LoaderCircle size={14} className="spin" /> : saved && present ? <Scan size={14} /> : unresolved ? <RefreshCw size={14} /> : <Network size={14} />}<span>{title}</span>
  </button>;
}

function TurnMetadata({ turn }) {
  const outputTokens = turn.usage?.outputTokens;
  const reasoningTokens = turn.usage?.reasoningTokens;
  const outputLimit = turn.maxOutputTokens;
  return <DismissibleDetails className="turn-metadata">
    <summary aria-label="查看回复信息" title="回复信息"><Info size={14} /></summary>
    <div className="turn-metadata-content"><span>{modelLabel(turn.model)} · {reasoningLabel(turn.reasoningEffort)}</span>{turn.researchProfile?.label && <span>{turn.researchProfile.label}</span>}<span>{turn.mode === 'graph' ? turn.attachments?.length ? '基于原材料' : '基于这轮回答' : turn.webSearchUsed ? '已检索网页' : turn.searchMode === 'off' || turn.mode === 'extract' ? '仅用材料' : turn.status === 'completed' ? '未使用联网检索' : SEARCH_LABELS[turn.searchMode] || '研究中'}</span>{Number.isSafeInteger(outputTokens) && outputTokens >= 0 && <span>本轮生成 {outputTokens.toLocaleString('zh-CN')} tokens（含推理）</span>}{Number.isSafeInteger(reasoningTokens) && reasoningTokens >= 0 && <span>其中推理 {reasoningTokens.toLocaleString('zh-CN')} tokens</span>}{Number.isSafeInteger(outputLimit) && outputLimit > 0 && <span>本轮上限 {outputLimit.toLocaleString('zh-CN')} tokens</span>}{turn.graph && <span>{turn.graph.nodes?.length || 0} 个要点 · {turn.graph.edges?.length || 0} 条关系</span>}</div>
  </DismissibleDetails>;
}

export default function ResearchPanel({ open, board, chosen, externalRequest, blocked = false, canResearch, readingFocus = false, onToggleReading, onClose, onCandidates, onAccept, onApplyGraph, onBusyChange, onNotify }) {
  const activationInput = useRef(null);
  const [activating, setActivating] = useState(false);
  const [status, setStatus] = useState(null);
  const [checking, setChecking] = useState(false);
  const [statusError, setStatusError] = useState('');
  const [byBoard, setByBoard] = useState({});
  const [drafts, setDrafts] = useState({});
  const [modes, setModes] = useState({});
  const [searchModes, setSearchModes] = useState({});
  const [active, setActive] = useState(null);
  const [followingBottom, setFollowingBottom] = useState(true);
  const [selection, setSelection] = useState(null);
  const [showContext, setShowContext] = useState(false);
  const [attachmentState, setAttachmentState] = useState({});
  const [attachmentPolicies, setAttachmentPolicies] = useState({});
  const [materialsOpen, setMaterialsOpen] = useState({});
  const [dropTarget, setDropTarget] = useState(null);
  const stateRef = useRef({});
  const boardRef = useRef(board);
  const chosenRef = useRef(chosen);
  const statusRef = useRef(null);
  const searchModesRef = useRef({});
  const activeRef = useRef(null);
  const preparingRef = useRef(false);
  const graphCompletionRef = useRef(null);
  if (!graphCompletionRef.current) graphCompletionRef.current = createGraphCompletionGate();
  const attachmentStateRef = useRef({});
  const attachmentPoliciesRef = useRef({});
  const attachmentLoadTokens = useRef(new Map());
  const uploadJobsRef = useRef(new Map());
  const uploadQueueRef = useRef([]);
  const uploadRunningRef = useRef(false);
  const attachmentInputRef = useRef(null);
  const pickerTargetRef = useRef(null);
  const dropTargetRef = useRef(null);
  const dragDepthRef = useRef(0);
  const requestsRef = useRef(new Map());
  const loadTokens = useRef(new Map());
  const processedRequests = useRef(new Set());
  const callbacks = useRef({ onCandidates, onAccept, onApplyGraph, onBusyChange, onNotify, canResearch });
  const listRef = useRef(null);
  const inputRef = useRef(null);
  const materialLibraryRef = useRef(null);
  const materialTriggerRef = useRef(null);
  useDismissibleLayer({ open: open && Boolean(materialsOpen[board.id]), contentRef: materialLibraryRef, triggerRef: materialTriggerRef, onDismiss: () => setMaterialsOpen(previous => ({ ...previous, [board.id]: false })) });
  const followBottomRef = useRef(true);
  const scrollLayoutRef = useRef({ boardId: null, width: 0, height: 0, anchor: null, expectedTop: null });
  const openRef = useRef(open);
  const mountedRef = useRef(true);
  openRef.current = open;
  boardRef.current = board;
  chosenRef.current = chosen;
  searchModesRef.current = searchModes;
  callbacks.current = { onCandidates, onAccept, onApplyGraph, onBusyChange, onNotify, canResearch };
  const conversation = byBoard[board.id] || EMPTY;
  const draft = drafts[board.id] || '';
  const mode = modes[board.id] || 'discuss';
  const searchMode = mode === 'extract' ? 'off' : searchModes[board.id] || status?.searchDefault || 'auto';
  const activeModel = active?.boardId === board.id && active?.mode === 'graph' ? status?.discussionModel || status?.model : mode === 'extract' ? status?.extractionModel : status?.discussionModel || status?.model;
  const materials = attachmentState[board.id] || EMPTY_ATTACHMENTS;
  const materialLimits = attachmentLimits(attachmentPolicies[board.id] || status?.attachmentLimits);
  const selectedMaterials = attachmentSubmission(materials, materialLimits);
  const selectedMaterialCount = materials.selectedIds.length;
  const materialOnly = Boolean(selectedMaterialCount && searchMode !== 'on');
  const pendingUploadCount = materials.items.filter(item => ['queued', 'uploading', 'recovering'].includes(item.status)).length;
  const failedUploadCount = materials.items.filter(item => item.status === 'error').length;
  const contextNodes = useMemo(() => selectedContext(chosen, board), [chosen, board]);
  const busyHere = active?.boardId === board.id;
  const anyBusy = Boolean(active);
  const visibleAnswerLength = conversation.turns.reduce((sum, turn) => sum + (turn.answer?.length || 0), 0);
  const visibleGraphCount = conversation.turns.reduce((sum, turn) => sum + (completedGraph(turn)?.nodes.length || 0), 0);

  const changeAttachments = useCallback((boardId, action) => {
    if (!mountedRef.current) return;
    const next = reduceAttachmentState(attachmentStateRef.current, boardId, action);
    attachmentStateRef.current = next; setAttachmentState(next);
  }, []);

  const saveAttachmentLimits = useCallback((boardId, value) => {
    if (!value || !mountedRef.current) return;
    const next = { ...attachmentPoliciesRef.current, [boardId]: attachmentLimits(value) };
    attachmentPoliciesRef.current = next; setAttachmentPolicies(next);
  }, []);

  const refreshAttachments = useCallback(async boardId => {
    const token = (attachmentLoadTokens.current.get(boardId) || 0) + 1;
    attachmentLoadTokens.current.set(boardId, token);
    changeAttachments(boardId, { type: 'loading' });
    try {
      const result = await getResearchAttachments(boardId);
      if (!mountedRef.current || attachmentLoadTokens.current.get(boardId) !== token) return;
      changeAttachments(boardId, { type: 'library', items: result.attachments });
      saveAttachmentLimits(boardId, result.limits);
    } catch (error) {
      if (attachmentLoadTokens.current.get(boardId) === token) changeAttachments(boardId, { type: 'load-error', message: error.message || '材料列表暂时无法读取。' });
    }
  }, [changeAttachments, saveAttachmentLimits]);

  const performUpload = useCallback(async job => {
    if (uploadJobsRef.current.get(job.id) !== job || !mountedRef.current) return;
    job.queued = false; job.running = true; job.controller = new AbortController();
    changeAttachments(job.boardId, { type: 'update', id: job.id, patch: { status: job.recoverFirst ? 'recovering' : 'uploading', error: '' } });
    try {
      const result = await uploadResearchAttachment(job, { signal: job.controller.signal, recoverFirst: job.recoverFirst });
      if (!mountedRef.current || uploadJobsRef.current.get(job.id) !== job) return;
      const attachment = normalizeAttachment(result.attachment, job.boardId);
      if (!attachment) throw Object.assign(new Error('文件保存结果暂未确认，请重试。'), { code: 'INVALID_ATTACHMENT_RESPONSE' });
      changeAttachments(job.boardId, { type: 'update', id: job.id, patch: { ...attachment, error: '', uncertain: false } });
      saveAttachmentLimits(job.boardId, result.limits);
      uploadJobsRef.current.delete(job.id);
      if (boardRef.current.id !== job.boardId) callbacks.current.onNotify?.(`材料已保存到「${job.boardTitle}」，切回后可以使用。`);
    } catch (error) {
      if (!mountedRef.current || uploadJobsRef.current.get(job.id) !== job) return;
      if (attachmentStateRef.current[job.boardId]?.items.find(item => item.id === job.id)?.status === 'ready') { uploadJobsRef.current.delete(job.id); return; }
      const uncertain = !error.status || error.status >= 500 || error.code === 'INVALID_RESPONSE' || error.code === 'INVALID_ATTACHMENT_RESPONSE' || error.name === 'AbortError';
      job.recoverFirst = true;
      changeAttachments(job.boardId, { type: 'update', id: job.id, patch: { status: 'error', uncertain, error: error.message || '上传未完成，可以确认结果后重试。' } });
      setMaterialsOpen(previous => ({ ...previous, [job.boardId]: true }));
      if (boardRef.current.id !== job.boardId) callbacks.current.onNotify?.(`「${job.boardTitle}」有材料上传未完成，切回后可重试。`);
    } finally { job.running = false; }
  }, [changeAttachments, saveAttachmentLimits]);

  const drainUploads = useCallback(async () => {
    if (uploadRunningRef.current) return;
    uploadRunningRef.current = true;
    try {
      while (mountedRef.current && uploadQueueRef.current.length) {
        const job = uploadQueueRef.current.shift();
        if (uploadJobsRef.current.get(job.id) === job) await performUpload(job);
      }
    } finally { uploadRunningRef.current = false; }
  }, [performUpload]);

  const addFiles = useCallback((files, target) => {
    if (!target || !files?.length) return;
    const boardId = target.id;
    if (activeRef.current || (callbacks.current.canResearch && !callbacks.current.canResearch(boardId))) { callbacks.current.onNotify?.('文件尚未添加，请完成当前画布操作或停止回复后再添加。'); return; }
    const limits = attachmentLimits(attachmentPoliciesRef.current[boardId] || statusRef.current?.attachmentLimits);
    const items = [], jobs = [];
    for (const file of Array.from(files)) {
      const id = uid('attachment');
      const error = attachmentFileError(file, limits);
      items.push({ id, boardId, name: file.name, size: file.size, mimeType: file.type, createdAt: new Date().toISOString(), status: error ? 'error' : 'queued', error, invalid: Boolean(error), url: null });
      if (!error) {
        const job = { id, boardId, boardTitle: target.title, file, queued: true, running: false, recoverFirst: false };
        uploadJobsRef.current.set(id, job); jobs.push(job);
      }
    }
    changeAttachments(boardId, { type: 'add', items });
    changeAttachments(boardId, { type: 'select', ids: jobs.map(job => job.id), limits });
    if (items.some(item => item.invalid)) setMaterialsOpen(previous => ({ ...previous, [boardId]: true }));
    uploadQueueRef.current.push(...jobs); drainUploads();
    if (boardRef.current.id !== boardId) callbacks.current.onNotify?.(`文件将添加到打开选择器时的画布「${target.title}」。`);
  }, [changeAttachments, drainUploads]);

  const retryUpload = useCallback(id => {
    const job = uploadJobsRef.current.get(id);
    if (!job || job.running || job.queued) return;
    if (activeRef.current || (callbacks.current.canResearch && !callbacks.current.canResearch(job.boardId))) { callbacks.current.onNotify?.('请完成当前画布操作或停止回复后，再重试上传。'); return; }
    job.queued = true; job.recoverFirst = true;
    changeAttachments(job.boardId, { type: 'update', id, patch: { status: 'queued', error: '' } });
    uploadQueueRef.current.push(job); drainUploads();
  }, [changeAttachments, drainUploads]);

  const chooseFiles = () => {
    if (blocked || anyBusy || (callbacks.current.canResearch && !callbacks.current.canResearch(boardRef.current.id))) return;
    pickerTargetRef.current = { id: boardRef.current.id, title: boardRef.current.title };
    attachmentInputRef.current?.click();
  };
  const toggleMaterials = next => {
    const id = boardRef.current.id;
    setMaterialsOpen(previous => ({ ...previous, [id]: next ?? !previous[id] }));
    if (!attachmentStateRef.current[id]?.loaded && !attachmentStateRef.current[id]?.loading) refreshAttachments(id);
  };
  const reuseMaterials = items => {
    const id = boardRef.current.id;
    if (blocked || anyBusy || (callbacks.current.canResearch && !callbacks.current.canResearch(id))) return;
    changeAttachments(id, { type: 'add', items: items.filter(item => item.boardId === id) });
    changeAttachments(id, { type: 'select', ids: items.map(item => item.id), limits: materialLimits });
    inputRef.current?.focus();
  };

  const dragFiles = event => Array.from(event.dataTransfer?.types || []).includes('Files');
  const enterFiles = event => {
    if (!dragFiles(event)) return;
    event.preventDefault(); event.stopPropagation(); dragDepthRef.current += 1;
    if (!dropTargetRef.current) dropTargetRef.current = { id: boardRef.current.id, title: boardRef.current.title };
    setDropTarget(dropTargetRef.current);
  };
  const leaveFiles = event => {
    if (!dropTargetRef.current) return;
    event.preventDefault(); dragDepthRef.current = Math.max(0, dragDepthRef.current - 1);
    if (!dragDepthRef.current) { dropTargetRef.current = null; setDropTarget(null); }
  };
  const dropFiles = event => {
    if (!dragFiles(event) && !event.dataTransfer?.files?.length) return;
    event.preventDefault(); event.stopPropagation();
    const target = dropTargetRef.current || { id: boardRef.current.id, title: boardRef.current.title };
    dropTargetRef.current = null; dragDepthRef.current = 0; setDropTarget(null);
    addFiles(event.dataTransfer.files, target);
  };

  const updateConversation = useCallback((id, fn) => {
    if (!mountedRef.current) return;
    const next = { ...stateRef.current, [id]: fn(stateRef.current[id] || EMPTY) };
    stateRef.current = next;
    setByBoard(next);
  }, []);

  const patchTurn = useCallback((boardId, id, patch) => {
    updateConversation(boardId, previous => ({ ...previous, turns: previous.turns.map(turn => turn.id === id ? { ...turn, ...(typeof patch === 'function' ? patch(turn) : patch) } : turn) }));
  }, [updateConversation]);

  const settleRequest = useCallback(request => {
    request.settled = true;
    if (activeRef.current !== request) return;
    activeRef.current = null;
    if (mountedRef.current) { setActive(null); callbacks.current.onBusyChange?.(false, null); }
  }, []);

  const acceptRecoveredTurn = useCallback((request, turn) => {
    if (!mountedRef.current || request.settled || activeRef.current !== request || turn?.id !== request.requestId || turn?.boardId !== request.boardId || !isFinishedTurn(turn)) return false;
    patchTurn(request.boardId, request.requestId, turn);
    if (turn.candidates?.length) callbacks.current.onCandidates?.(request.boardId, turn.candidates, false);
    // Settle before aborting: a late read/error must not regress this saved result.
    settleRequest(request);
    request.controller.abort();
    return true;
  }, [patchTurn, settleRequest]);

  const refreshStatus = useCallback(async () => {
    setChecking(true); setStatusError('');
    try {
      const next = await getResearchStatus();
      if (mountedRef.current) { statusRef.current = next; setStatus(next); }
      return next;
    } catch (error) {
      if (mountedRef.current) setStatusError(error.message || '连接状态暂时无法读取。');
      return null;
    } finally { if (mountedRef.current) setChecking(false); }
  }, []);

  const refreshHistory = useCallback(async id => {
    const token = (loadTokens.current.get(id) || 0) + 1;
    loadTokens.current.set(id, token);
    updateConversation(id, previous => ({ ...previous, loading: true, error: '' }));
    try {
      const result = await getResearchHistory(id);
      if (!mountedRef.current || loadTokens.current.get(id) !== token) return;
      const turns = Array.isArray(result.turns) ? result.turns : [];
      const request = activeRef.current;
      const recovered = request?.boardId === id && turns.find(turn => turn.id === request.requestId && isFinishedTurn(turn));
      if (recovered) acceptRecoveredTurn(request, recovered);
      updateConversation(id, previous => ({ ...previous, turns: mergeResearchTurns(turns, previous.turns, activeRef.current?.requestId), loaded: true, loading: false, error: '' }));
      for (const turn of turns) {
        if (turn.candidates?.length) callbacks.current.onCandidates?.(id, turn.candidates, false);
        // A history refresh can confirm an acceptance event lost in transit.
        const sentIds = requestsRef.current.get(turn.id)?.attachmentIds;
        if (sentIds?.length) changeAttachments(id, { type: 'accepted', ids: sentIds, requestId: turn.id });
      }
    } catch (error) {
      if (loadTokens.current.get(id) === token) updateConversation(id, previous => ({ ...previous, loading: false, error: error.message || '这张画布的对话暂时未能载入。' }));
    }
  }, [updateConversation, changeAttachments, acceptRecoveredTurn]);

  useEffect(() => {
    const request = activeRef.current;
    if (!active || !request || request.settled) return;
    let disposed = false, checkingResult = false;
    const controller = new AbortController();
    const check = async force => {
      if (disposed || checkingResult || request.settled || activeRef.current !== request || (!force && Date.now() - request.lastEventAt < 20000)) return;
      checkingResult = true;
      try {
        const turn = await recoverResearchTurn(request.boardId, request.requestId, { signal: controller.signal });
        if (!disposed) acceptRecoveredTurn(request, turn);
      } catch { /* A failed read never creates another model request. */ }
      finally { checkingResult = false; }
    };
    const onVisible = () => { if (document.visibilityState === 'visible') check(true); };
    const onOnline = () => check(true);
    const timer = setInterval(() => { if (document.visibilityState !== 'hidden') check(false); }, 15000);
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('online', onOnline);
    return () => { disposed = true; controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', onVisible); window.removeEventListener('online', onOnline); };
  }, [active, acceptRecoveredTurn]);

  useEffect(() => {
    mountedRef.current = true;
    refreshStatus();
    return () => { mountedRef.current = false; activeRef.current?.controller.abort(); for (const job of uploadJobsRef.current.values()) job.controller?.abort(); };
  }, [refreshStatus]);

  useEffect(() => {
    setSelection(null); setShowContext(false); followBottomRef.current = true; setFollowingBottom(true);
    if (!stateRef.current[board.id]?.loaded && !stateRef.current[board.id]?.loading) refreshHistory(board.id);
    else for (const turn of stateRef.current[board.id]?.turns || []) if (turn.candidates?.length) callbacks.current.onCandidates?.(board.id, turn.candidates, false);
  }, [board.id, refreshHistory]);

  useEffect(() => {
    if (!blocked && !attachmentStateRef.current[board.id]?.loaded && !attachmentStateRef.current[board.id]?.loading) refreshAttachments(board.id);
  }, [board.id, blocked, refreshAttachments]);

  const preserveReadingPosition = useCallback((contentChanged = false) => {
    const node = listRef.current;
    if (!openRef.current || !node?.clientWidth || !node.clientHeight) return;
    const state = scrollLayoutRef.current;
    if (state.boardId !== boardRef.current.id) {
      state.boardId = boardRef.current.id;
      state.anchor = null;
      followBottomRef.current = true;
    }
    const resized = node.clientWidth !== state.width || node.clientHeight !== state.height;
    if (!resized && !contentChanged) return;
    const target = followBottomRef.current
      ? Math.max(0, node.scrollHeight - node.clientHeight)
      : researchAnchorScrollTop(node, state.anchor);
    if (Math.abs(node.scrollTop - target) > .5) {
      node.scrollTop = target;
      state.expectedTop = node.scrollTop;
    }
    state.width = node.clientWidth;
    state.height = node.clientHeight;
    state.anchor = followBottomRef.current ? null : captureResearchScrollAnchor(node);
  }, []);

  useLayoutEffect(() => {
    preserveReadingPosition(true);
  }, [open, board.id, readingFocus, visibleAnswerLength, visibleGraphCount, conversation.turns.length, conversation.loading, preserveReadingPosition]);

  useEffect(() => {
    const node = listRef.current;
    if (!node) return;
    const resized = () => preserveReadingPosition();
    if (typeof ResizeObserver === 'undefined') {
      window.addEventListener('resize', resized);
      return () => window.removeEventListener('resize', resized);
    }
    const observer = new ResizeObserver(resized);
    observer.observe(node);
    return () => observer.disconnect();
  }, [preserveReadingPosition]);

  const rememberReadingPosition = event => {
    const node = event.currentTarget;
    const state = scrollLayoutRef.current;
    // Reflow can emit a scroll event before ResizeObserver runs. Keep the old
    // anchor until the resized layout has been restored.
    if (!open || !node.clientWidth || node.clientWidth !== state.width || node.clientHeight !== state.height) return;
    const expected = state.expectedTop;
    state.expectedTop = null;
    if (expected == null || Math.abs(node.scrollTop - expected) > 1) followBottomRef.current = isResearchNearBottom(node);
    setFollowingBottom(followBottomRef.current);
    state.anchor = followBottomRef.current ? null : captureResearchScrollAnchor(node);
  };

  const showLatest = () => {
    const node = listRef.current;
    if (!node) return;
    followBottomRef.current = true; setFollowingBottom(true);
    node.scrollTop = Math.max(0, node.scrollHeight - node.clientHeight);
    scrollLayoutRef.current.expectedTop = node.scrollTop;
    scrollLayoutRef.current.anchor = null;
  };

  const send = useCallback(async (message, requestedMode = 'discuss', existingPayload, sourceTurnId) => {
    const currentBoard = boardRef.current;
    const targetId = existingPayload?.boardId || currentBoard.id;
    const requestMode = existingPayload?.mode || requestedMode;
    const graphAction = requestMode === 'graph';
    const continuationAction = Boolean(existingPayload?.continueFromTurnId);
    let sourceId = existingPayload?.sourceTurnId || sourceTurnId;
    if (graphAction && !sourceId) { callbacks.current.onNotify?.('请先选择一轮已经完成的回答。'); return; }
    const chosenAttachments = graphAction || continuationAction ? { ids: [], error: '' } : existingPayload ? { ids: [...(existingPayload.attachmentIds || [])], error: '' } : attachmentSubmission(attachmentStateRef.current[targetId], attachmentPoliciesRef.current[targetId] || statusRef.current?.attachmentLimits, sourceId);
    if (chosenAttachments.error) { changeAttachments(targetId, { type: 'notice', message: chosenAttachments.error }); return; }
    const contextSnapshot = graphAction || continuationAction ? null : { title: currentBoard.title, question: currentBoard.question, nodes: selectedContext(chosenRef.current, currentBoard) };
    sourceId = extractionSourceId({ mode: requestMode, boardId: targetId, turns: stateRef.current[targetId]?.turns || [], sourceTurnId: sourceId, existingPayload, attachmentIds: chosenAttachments.ids, nodes: contextSnapshot?.nodes || [] });
    const text = message.trim() || (graphAction ? GRAPH_PROMPT : defaultAttachmentPrompt(requestMode, chosenAttachments.ids.length));
    if (!text) return;
    if (callbacks.current.canResearch && !callbacks.current.canResearch(targetId)) { callbacks.current.onNotify?.('正在同步画布状态，请完成画布操作后再提问。'); return; }
    if (activeRef.current || preparingRef.current) { callbacks.current.onNotify?.('还有一条回复正在准备或生成，请稍后继续。'); return; }
    const requestedSearch = graphAction || continuationAction ? 'off' : attachmentSearchMode(searchModesRef.current[targetId] || statusRef.current?.searchDefault || 'auto', requestMode, chosenAttachments.ids.length);
    let configuration = statusRef.current;
    preparingRef.current = true;
    try { if (!configuration?.configured) configuration = await refreshStatus(); }
    finally { preparingRef.current = false; }
    if (!mountedRef.current) return;
    if (!configuration?.configured) {
      if (graphAction || continuationAction) callbacks.current.onNotify?.(continuationAction ? 'AI 连接暂未就绪，恢复连接后可继续这轮研究。你的草稿和材料都已保留。' : 'AI 连接暂未就绪，恢复连接后可生成逻辑图。你的草稿和材料都已保留。');
      else { setDrafts(previous => ({ ...previous, [targetId]: text })); activationInput.current?.click(); }
      return;
    }
    if (activeRef.current) { callbacks.current.onNotify?.('还有一条回复正在生成，可以先停止，再继续提问。'); return; }
    if (callbacks.current.canResearch && !callbacks.current.canResearch(targetId)) { callbacks.current.onNotify?.('画布状态已变化，请完成画布操作后再提问。'); return; }
    // Capture the original context once. Recovery reuses this exact payload.
    const payload = existingPayload || (graphAction ? graphRequest({ board: currentBoard, requestId: uid('research'), sourceTurnId: sourceId, prompt: text }) : {
      boardId: targetId, requestId: uid('research'), prompt: text, mode: requestMode,
      searchMode: requestedSearch,
      ...(sourceId ? { sourceTurnId: sourceId } : {}),
      ...(chosenAttachments.ids.length ? { attachmentIds: chosenAttachments.ids } : {}),
      context: contextSnapshot,
    });
    requestsRef.current.set(payload.requestId, payload);
    const controller = new AbortController();
    const request = { boardId: targetId, requestId: payload.requestId, mode: payload.mode, sourceTurnId: payload.sourceTurnId, continueFromTurnId: payload.continueFromTurnId, controller, startedAt: Date.now(), lastEventAt: Date.now(), settled: false };
    activeRef.current = request; setActive(request); callbacks.current.onBusyChange?.(true, targetId);
    if (!graphAction && !continuationAction) setDrafts(previous => ({ ...previous, [targetId]: '' }));
    setSelection(null); followBottomRef.current = true; setFollowingBottom(true);
    const old = stateRef.current[targetId]?.turns.find(turn => turn.id === payload.requestId);
    const initial = old || { id: payload.requestId, boardId: targetId, prompt: text, answer: '', candidates: [], sources: [], citations: [], mode: requestMode, ...(payload.sourceTurnId ? { sourceTurnId: payload.sourceTurnId } : {}), ...(payload.continueFromTurnId ? { continueFromTurnId: payload.continueFromTurnId } : {}), searchMode: payload.searchMode, model: requestMode === 'extract' ? configuration.extractionModel : configuration.discussionModel || configuration.model, reasoningEffort: configuration.reasoningEffort, status: 'streaming', createdAt: new Date().toISOString() };
    updateConversation(targetId, previous => ({ ...previous, error: '', turns: [...previous.turns.filter(turn => turn.id !== payload.requestId), { ...initial, status: 'streaming', error: null }] }));
    let answerStarted = false;
    try {
      await streamResearch(payload, {
        signal: controller.signal,
        onEvent: (event, data) => {
          if (!mountedRef.current || request.settled || activeRef.current !== request) return;
          request.lastEventAt = Date.now();
          if (event === 'meta' && data.turn) {
            patchTurn(targetId, payload.requestId, { ...data.turn, answer: data.turn.answer || '', error: null });
            if (payload.attachmentIds?.length) changeAttachments(targetId, { type: 'accepted', ids: payload.attachmentIds, requestId: payload.requestId });
            answerStarted = true;
          } else if (event === 'delta' && typeof data.text === 'string') {
            patchTurn(targetId, payload.requestId, turn => ({ answer: (answerStarted ? turn.answer || '' : '') + data.text, status: 'streaming' }));
            answerStarted = true;
          } else if (event === 'candidates' && !graphAction && Array.isArray(data.items)) {
            patchTurn(targetId, payload.requestId, { candidates: data.items });
            callbacks.current.onCandidates?.(targetId, data.items, true);
          } else if (event === 'graph' && graphAction && data.graph) {
            patchTurn(targetId, payload.requestId, { graph: data.graph });
          } else if (event === 'progress' && progressTitles[data.stage]) {
            patchTurn(targetId, payload.requestId, { progress: { stage: data.stage, message: data.message || '' } });
          } else if (event === 'sources') {
            patchTurn(targetId, payload.requestId, { sources: normalizeSources(data.sources), citations: Array.isArray(data.citations) ? data.citations : [], webSearchUsed: Boolean(data.webSearchUsed) });
          } else if (event === 'done' && data.turn) {
            patchTurn(targetId, payload.requestId, data.turn);
            if (!graphAction && data.turn.candidates?.length) callbacks.current.onCandidates?.(targetId, data.turn.candidates, false);
            const graph = graphCompletionRef.current.take({ event, turn: data.turn, request: payload, aborted: controller.signal.aborted });
            if (graph) {
              if (boardRef.current.id !== targetId) callbacks.current.onNotify?.('逻辑图已生成并保留在原来的讨论中。切回那张画布，点击「放入画布」即可。');
              else {
                try {
                  const applied = callbacks.current.onApplyGraph?.(targetId, graph, { automatic: true });
                  if (applied !== true) callbacks.current.onNotify?.('逻辑图已生成。完成当前画布操作后，可以点击「放入画布」。');
                } catch { callbacks.current.onNotify?.('逻辑图已保留，但尚未放入画布。可以稍后点击「放入画布」重试。'); }
              }
            }
            settleRequest(request);
          } else if (event === 'error') {
            patchTurn(targetId, payload.requestId, { ...(data.turn || {}), status: data.turn?.status || 'error', error: { code: data.code || 'RESEARCH_ERROR', message: data.message || '这次回复未能完成。' } });
            settleRequest(request);
          } else if (event === 'warning') patchTurn(targetId, payload.requestId, turn => ({ warnings: [...new Set([...(turn.warnings || []), data.message].filter(message => typeof message === 'string' && message))] }));
        },
      });
    } catch (error) {
      if (request.settled || !mountedRef.current || activeRef.current !== request) return;
      const interrupted = controller.signal.aborted;
      controller.abort();
      const uncertain = interrupted || !error.status || error.status >= 500 || ['RESEARCH_IN_PROGRESS', 'RESEARCH_BUSY', 'STREAM_INTERRUPTED', 'INVALID_STREAM_EVENT'].includes(error.code);
      patchTurn(targetId, payload.requestId, {
        status: uncertain ? 'uncertain' : 'error',
        error: { code: interrupted ? 'CLIENT_STOPPED' : error.code || 'NETWORK_ERROR', message: interrupted ? '已停止接收。已有内容保留；可刷新记录，确认服务端保存结果。' : error.message || '连接中断，已有内容仍保留。' },
      });
      if (uncertain) {
        request.recovering = true;
        try {
          const saved = await recoverResearchTurn(targetId, payload.requestId);
          acceptRecoveredTurn(request, saved);
        } catch { /* Keep the partial answer and its explicit recovery control. */ }
      }
      if (error.code === 'AI_NOT_CONFIGURED') refreshStatus();
    } finally {
      settleRequest(request);
    }
  }, [patchTurn, updateConversation, refreshStatus, changeAttachments, settleRequest, acceptRecoveredTurn]);

  useEffect(() => {
    if (!externalRequest?.id || processedRequests.current.has(externalRequest.id)) return;
    processedRequests.current.add(externalRequest.id);
    setDrafts(previous => ({ ...previous, [externalRequest.boardId]: externalRequest.text }));
    setModes(previous => ({ ...previous, [externalRequest.boardId]: externalRequest.mode || 'discuss' }));
    if (externalRequest.boardId === boardRef.current.id) send(externalRequest.text, externalRequest.mode || 'discuss');
  }, [externalRequest, send]);

  const captureSelection = event => {
    const selected = window.getSelection();
    const element = event.currentTarget;
    const range = selected?.rangeCount ? selected.getRangeAt(0) : null;
    if (range && element.contains(range.commonAncestorContainer)) {
      const commonElement = range.commonAncestorContainer.nodeType === 1 ? range.commonAncestorContainer : range.commonAncestorContainer.parentElement;
      if (commonElement?.closest('.inline-citation, .citation-fallback, .citation-number')) { setSelection(null); return; }
      const excerpt = range.cloneContents();
      excerpt.querySelectorAll('.inline-citation, .citation-fallback, .citation-number').forEach(node => node.remove());
      const text = excerpt.textContent?.trim() || '';
      if (!text) { setSelection(null); return; }
      const sourceIds = [...element.querySelectorAll('a[data-source-id]')].filter(link => range.intersectsNode(link)).map(link => link.dataset.sourceId);
      setSelection({ turnId: element.dataset.turnId, text: text.slice(0, 20000), truncated: text.length > 20000, sourceIds });
    } else setSelection(null);
  };

  const acceptText = (turn, text) => {
    if (!text.trim()) return;
    const allSources = normalizeSources(turn.sources);
    const linked = selection?.turnId === turn.id ? allSources.filter(source => selection.sourceIds?.includes(source.id)) : [];
    const related = linked.length ? linked : allSources;
    const sources = related.slice(0, 12);
    const scope = linked.length ? '来自本画布 AI 讨论，附所选段落中的引用来源；支持关系仍需核验。' : sources.length ? '来自本画布 AI 讨论；附本轮相关来源，尚未逐句核验其支持关系。' : '来自本画布的 AI 讨论，尚未独立核验。';
    callbacks.current.onAccept?.({ id: uid('excerpt'), boardId: board.id, claim: text.trim(), evidence: '', sourceTitle: 'AI 讨论（待核验）', sources, scope: scope + (related.length > 12 ? ' 该节点保留前 12 项来源。' : ''), kind: 'insight' });
    setSelection(null); window.getSelection()?.removeAllRanges();
  };

  const wasAccepted = candidate => isCandidateAccepted(board, candidate);
  async function enableResearch(event) {
    const file = event.currentTarget.files[0];
    event.currentTarget.value = '';
    if (!file) return;
    setActivating(true);
    try { await activate(file); await refreshStatus(); }
    catch (error) { setStatusError(error.message || '请检查网络后重试。'); }
    finally { setActivating(false); }
  }
  const refreshAll = () => { refreshStatus(); refreshHistory(board.id); refreshAttachments(board.id); };
  const resume = turn => {
    const payload = requestsRef.current.get(turn.id);
    if (payload && (turn.mode !== 'graph' || statusRef.current?.configured)) send(payload.prompt, payload.mode, payload);
    else refreshHistory(board.id);
  };
  const reusePrompt = turn => {
    const question = researchQuestion(turn, stateRef.current[board.id]?.turns || [], board.id);
    if (question) setDrafts(previous => ({ ...previous, [board.id]: question }));
    setModes(previous => ({ ...previous, [board.id]: turn.mode || 'discuss' }));
    inputRef.current?.focus();
  };
  const viewResearchTurn = id => {
    const article = [...(listRef.current?.querySelectorAll('[data-research-turn-id]') || [])].find(element => element.dataset.researchTurnId === id);
    if (!article) return;
    followBottomRef.current = false;
    setFollowingBottom(false);
    article.scrollIntoView({ block: 'start', behavior: 'auto' });
    scrollLayoutRef.current.expectedTop = listRef.current.scrollTop;
    scrollLayoutRef.current.anchor = captureResearchScrollAnchor(listRef.current);
  };
  const continueResearch = turn => {
    const boardId = boardRef.current.id;
    const turns = stateRef.current[boardId]?.turns || [];
    const source = turns.find(item => item.id === turn.id && item.boardId === boardId);
    const decision = continuationDecision({ boardId, turn: source, turns });
    if (decision.action === 'view') { viewResearchTurn(decision.turn.id); return; }
    if (decision.action !== 'continue') { callbacks.current.onNotify?.('请在原画布中选择一轮尚未写完的研究。'); return; }
    // send() also guards preparation synchronously, before awaiting any status
    // fetch, so repeated clicks cannot create concurrent paid continuations.
    if (activeRef.current || preparingRef.current) return;
    const payload = continuationRequest({ boardId, turn: source, requestId: uid('research') });
    send(payload.prompt, payload.mode, payload);
  };
  const extractTurn = turn => {
    setModes(previous => ({ ...previous, [board.id]: 'extract' }));
    send(EXTRACTION_PROMPT, 'extract', undefined, turn.id);
  };
  const generateGraph = (turn, { force = false } = {}) => {
    if (!turn) return;
    const turns = stateRef.current[turn.boardId]?.turns || [];
    const decision = graphGenerationDecision({ turn, turns, boardId: boardRef.current.id, force });
    if (decision.action === 'view') applyGraph(turn.boardId, decision.graph);
    else if (decision.action === 'resume') resume(decision.turn);
    else if (decision.action === 'generate') send(GRAPH_PROMPT, 'graph', undefined, decision.sourceTurn.id);
  };
  const applyGraph = (targetId, graph, options = {}) => callbacks.current.onApplyGraph?.(targetId, graph, { ...options, automatic: false });
  const retryGraph = turn => {
    const original = graphSourceForRegeneration(stateRef.current[turn.boardId]?.turns || [], turn, boardRef.current.id);
    if (original) generateGraph(original, { force: true });
    else callbacks.current.onNotify?.('未找到这张图对应的原研究回答，请从原研究回答重新生成。');
  };

  return <aside id="research-panel" className={`conversation-panel ${open ? 'is-open' : ''} ${dropTarget ? 'is-file-drop' : ''}`} hidden={!open} aria-label="AI 研究对话" onDragEnter={enterFiles} onDragLeave={leaveFiles} onDragOver={event => { if (dragFiles(event)) { event.preventDefault(); event.dataTransfer.dropEffect = blocked || anyBusy ? 'none' : 'copy'; } }} onDrop={dropFiles}>
    {dropTarget && <div className="attachment-drop-target" aria-hidden="true"><Upload size={26} strokeWidth={1.4} /><strong>{blocked || anyBusy ? '完成当前操作后再添加材料' : '松开，添加到这张画布'}</strong><span>{dropTarget.title}</span></div>}
    <header className="conversation-header"><h2>研究</h2><div className="conversation-header-tools">
      {checking && <span className="conversation-connecting" role="status"><LoaderCircle size={14} className="spin" /><span>连接中</span></span>}
      <DismissibleDetails className="conversation-settings"><summary aria-label="研究设置" title="研究设置"><SlidersHorizontal size={17} /></summary><div className="conversation-settings-content"><div className="research-connection-state"><span>{status?.configured ? <Check size={14} /> : <AlertCircle size={14} />}{status?.configured ? '已连接' : '等待连接'}</span><button type="button" aria-label="刷新研究服务与记录" title="刷新连接与对话记录" onClick={refreshAll} disabled={checking || conversation.loading}><RefreshCw size={14} className={checking ? 'spin' : ''} /></button></div><dl>{status?.researchProfile?.label && <><dt>默认视角</dt><dd>{status.researchProfile.label}</dd></>}<dt>讨论</dt><dd>{modelLabel(status?.discussionModel || activeModel)}</dd><dt>提炼</dt><dd>{modelLabel(status?.extractionModel)}</dd><dt>推理</dt><dd>{reasoningLabel(status?.reasoningEffort)}</dd></dl>{status?.configured && <button type="button" disabled={anyBusy} onClick={() => { disconnect(); refreshStatus(); }}>在本机停用 AI</button>}</div></DismissibleDetails>
      {onToggleReading && <button type="button" className={`icon-button research-reading-toggle ${readingFocus ? 'active' : ''}`} aria-label={readingFocus ? '退出专注阅读' : '专注阅读'} title={readingFocus ? '退出专注阅读' : '专注阅读'} aria-pressed={readingFocus} onClick={onToggleReading}>{readingFocus ? <Minimize2 size={17} /> : <Maximize2 size={17} />}</button>}
      <button className="icon-button" aria-label="收起研究对话" title="收起研究对话" onClick={onClose}><PanelLeftClose size={18} /></button>
    </div></header>

    <div className="conversation-scroll" ref={listRef} onScroll={rememberReadingPosition}>
      {!status?.configured && !checking && <div className="conversation-setup">
        <h3>启用 AI 研究</h3>
        <p>{statusError || '在此浏览器启用一次，即可对话、提炼和生成逻辑图。'}</p>
        <input ref={activationInput} type="file" hidden aria-label="观势研究启用文件" accept=".canvas-access" onChange={enableResearch} />
        <button type="button" disabled={activating} onClick={() => activationInput.current.click()}>
          <Upload size={14}/>{activating ? '正在验证…' : '选择启用文件'}
        </button>
      </div>}
      {conversation.error && <div className="conversation-notice" role="alert"><span>{conversation.error}</span><button onClick={() => refreshHistory(board.id)}>重新载入</button></div>}
      {conversation.loading && !conversation.turns.length && <div className="conversation-loading"><LoaderCircle className="spin" size={16} />正在读取这张画布的讨论</div>}
      {conversation.turns.map(turn => <article key={turn.id} data-research-turn-id={turn.id} className={`conversation-turn status-${turn.status} ${turn.mode === 'graph' ? 'is-graph-turn' : ''}`}>
        {turn.mode !== 'graph' && <div className="conversation-user"><p>{turn.continueFromTurnId ? '接着写完' : turn.mode === 'extract' && turn.prompt === EXTRACTION_PROMPT ? '提炼这轮研究' : turn.prompt}</p><TurnAttachments attachments={turn.attachments} boardId={board.id} disabled={blocked || anyBusy} onReuse={reuseMaterials} onError={onNotify} /></div>}
        <div className="conversation-assistant">
          {turn.answer && !candidateReceipt(turn) && !(turn.mode === 'graph' && completedGraph(turn)?.nodes.length) && <AnswerText text={turn.answer} turnId={turn.id} citations={turn.citations} sources={turn.sources} onSelect={captureSelection} onError={onNotify} />}
          {turn.status === 'streaming' && <ResearchActivity request={active?.requestId === turn.id ? active : null} progress={turn.progress} />}
          {turn.status === 'completed' && <div className="research-completed" role="status"><Check size={12} />本轮已完成</div>}
          {selection?.turnId === turn.id && <div className="conversation-selection"><span>{selection.truncated ? '所选文字较长，已截取前 20,000 字' : '保留选中的这句话'}</span><button onMouseDown={event => event.preventDefault()} onClick={() => acceptText(turn, selection.text)}><Plus size={13} />放入画布</button><button className="selection-dismiss" aria-label="取消选中文字" onClick={() => setSelection(null)}><X size={13} /></button></div>}
          {turn.mode === 'graph' ? <GraphResult turn={turn} board={board} disabled={blocked || anyBusy} regenerationDisabled={checking || !status?.configured} onApply={applyGraph} onRegenerate={retryGraph} /> : <TurnSources turn={turn} onError={onNotify} />}
          {turn.mode !== 'graph' && turn.candidates?.length > 0 && <CandidateResults candidates={turn.candidates} boardId={board.id} disabled={blocked} wasAccepted={wasAccepted} onAccept={candidate => callbacks.current.onAccept?.(candidate)} onError={onNotify} />}
          {[...new Set([...(Array.isArray(turn.warnings) ? turn.warnings : []), turn.warning].filter(message => typeof message === 'string' && message))].map(message => <p className="conversation-warning" key={message}>{message}</p>)}
          {turn.error && <div className="conversation-turn-error" role="status"><AlertCircle size={14} /><span>{safeText(turn.error?.message) || safeText(turn.error)}</span></div>}
          <div className="conversation-turn-actions">
            <ContinueResearchAction turn={turn} turns={conversation.turns} boardId={board.id} disabled={anyBusy || blocked || checking || !status?.configured} onContinue={continueResearch} onView={viewResearchTurn} />
            {canGenerateGraph(turn) && <GenerateGraphAction turn={turn} turns={conversation.turns} board={board} active={active} disabled={anyBusy || blocked || checking} configured={status?.configured} onGenerate={generateGraph} onApply={applyGraph} onResume={resume} />}
            {turn.status === 'completed' && turn.answer && turn.mode === 'discuss' && <button className="extract-turn-button" disabled={anyBusy || blocked || checking || !status?.configured} onClick={() => extractTurn(turn)}><Scissors size={14} />提炼要点</button>}
            {(turn.status !== 'streaming' || active?.requestId !== turn.id) && (['uncertain', 'streaming'].includes(turn.status) ? <button disabled={anyBusy || blocked || checking} onClick={() => resume(turn)}><RefreshCw size={14} />{turn.status === 'streaming' ? '刷新结果' : '恢复结果'}</button> : turn.mode === 'graph' ? ['error', 'interrupted'].includes(turn.status) && <button disabled={anyBusy || blocked || checking || !status?.configured} onClick={() => retryGraph(turn)}><RefreshCw size={14} />重新生成</button> : <button className="turn-action-icon" aria-label="继续这个问题" title="继续这个问题" disabled={anyBusy || blocked} onClick={() => reusePrompt(turn)}><MessageSquare size={14} /></button>)}
            {turn.status !== 'streaming' && <TurnMetadata turn={turn} />}
          </div>
        </div>
      </article>)}
    </div>

    {!followingBottom && visibleAnswerLength > 0 && <div className="research-latest-bar">
      {busyHere && <ResearchActivity request={active} progress={conversation.turns.find(turn => turn.id === active.requestId)?.progress} compact />}
      <button type="button" onClick={showLatest} title="跳到回复末尾，并跟随后续内容"><ArrowDown size={14} />查看最新内容</button>
    </div>}

    <div className="conversation-compose">
      {contextNodes.length > 0 && <div className="conversation-context"><button onClick={() => setShowContext(value => !value)} aria-expanded={showContext}><Layers3 size={13} /><span>已选 {contextNodes.length} 项</span><span>{showContext ? '收起' : '查看'}</span></button>{showContext && <div>{contextNodes.slice(0, 6).map(node => <p key={node.id}>{node.text || '未填写正文'}</p>)}{contextNodes.length > 6 && <small>另有 {contextNodes.length - 6} 条</small>}</div>}</div>}
      {anyBusy && !busyHere && <p className="conversation-other-busy">另一张画布的回复仍在生成，完成后可以继续。</p>}
      <div className="conversation-mode" role="group" aria-label="研究方式"><button className={mode === 'discuss' ? 'active' : ''} aria-pressed={mode === 'discuss'} onClick={() => setModes(previous => ({ ...previous, [board.id]: 'discuss' }))}><MessageSquare size={13} />讨论</button><button className={mode === 'extract' ? 'active' : ''} aria-pressed={mode === 'extract'} onClick={() => setModes(previous => ({ ...previous, [board.id]: 'extract' }))}><Scissors size={13} />提炼</button><label className={`conversation-search ${mode === 'extract' || materialOnly ? 'is-material-only' : ''}`} title={mode === 'extract' ? '提炼只使用已有材料与来源' : materialOnly ? '本轮先阅读所选材料；需要外部检索时可选“联网检索”' : '选择本轮是否检索网页'}><Globe2 size={12} /><select aria-label="检索方式" value={searchMode} disabled={mode === 'extract' || status?.webSearchAvailable === false} onChange={event => setSearchModes(previous => ({ ...previous, [board.id]: event.target.value }))}>{Object.entries(SEARCH_LABELS).map(([value, label]) => <option key={value} value={value}>{value === 'auto' && selectedMaterialCount ? '本轮仅用材料' : label}</option>)}</select><ChevronDown size={11} /></label></div>
      <form onSubmit={event => { event.preventDefault(); send(draft, mode); }}>
        <AttachmentPanel libraryRef={materialLibraryRef} bucket={materials} limits={materialLimits} expanded={Boolean(materialsOpen[board.id])} locked={blocked || anyBusy} onToggle={toggleMaterials} onSelect={id => changeAttachments(board.id, { type: 'select', ids: [id], limits: materialLimits })} onRemove={id => changeAttachments(board.id, { type: 'deselect', ids: [id] })} onRetry={retryUpload} onDismiss={id => { const job = uploadJobsRef.current.get(id); if (!job?.running && !job?.queued) { uploadJobsRef.current.delete(id); changeAttachments(board.id, { type: 'dismiss', id }); } }} onRefresh={() => refreshAttachments(board.id)} onCloseNotice={() => changeAttachments(board.id, { type: 'notice', message: '' })} onError={onNotify} />
        <textarea ref={inputRef} aria-label="研究对话输入" maxLength={status?.limits?.maxPromptChars || 12000} value={draft} onChange={event => setDrafts(previous => ({ ...previous, [board.id]: event.target.value }))} rows={3} placeholder={mode === 'extract' ? '想提炼什么？' : selectedMaterialCount ? '围绕材料提问…' : contextNodes.length ? '围绕所选内容提问…' : '写下问题，或添加材料…'} onKeyDown={event => { if ((event.metaKey || event.ctrlKey) && event.key === 'Enter') { event.preventDefault(); event.currentTarget.form?.requestSubmit(); } }} />
        <div className="conversation-compose-footer"><div className="attachment-compose-tools"><button type="button" className="attachment-add-button" aria-label="添加研究材料" title={`添加研究材料 · 每轮最多 ${materialLimits.maxFilesPerTurn} 份`} disabled={blocked || anyBusy} onClick={chooseFiles}><Paperclip size={17} /></button><button ref={materialTriggerRef} type="button" aria-controls="research-material-library" className={`attachment-library-toggle ${materialsOpen[board.id] ? 'active' : ''}`} aria-label={`查看这张画布的材料，共 ${materials.items.length} 份`} aria-expanded={Boolean(materialsOpen[board.id])} onClick={() => toggleMaterials()}><span>材料{materials.items.length ? ` ${materials.items.length}` : ''}</span>{pendingUploadCount ? <LoaderCircle size={11} className="spin" /> : failedUploadCount ? <AlertCircle size={11} className="attachment-has-error" /> : <ChevronDown size={11} />}</button></div>{anyBusy ? <button type="button" className="conversation-submit stop" onClick={() => activeRef.current?.controller.abort()}><Square size={12} fill="currentColor" />停止回复</button> : <button className="conversation-submit" title={selectedMaterials.error || '⌘ / Ctrl + Enter 发送'} disabled={blocked || !status?.configured || checking || Boolean(selectedMaterials.error) || (!draft.trim() && mode !== 'extract' && !selectedMaterialCount) || conversation.loading}>{mode === 'extract' ? <Scissors size={13} /> : <Sparkles size={13} />}{mode === 'extract' ? '提炼重点' : '开始讨论'}</button>}</div>
      </form>
      <input ref={attachmentInputRef} type="file" aria-label="选择研究材料文件" multiple hidden accept={materialLimits.extensions.join(',')} onChange={event => { const files = Array.from(event.currentTarget.files || []); event.currentTarget.value = ''; const target = pickerTargetRef.current || { id: boardRef.current.id, title: boardRef.current.title }; pickerTargetRef.current = null; addFiles(files, target); }} />
    </div>
  </aside>;
}
