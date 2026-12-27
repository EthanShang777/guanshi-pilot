import React, { createContext, memo, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';
import { ReactFlow, ReactFlowProvider, Background, BackgroundVariant, Handle, Position, NodeResizer, MiniMap, SelectionMode, MarkerType, useUpdateNodeInternals } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { ArrowUp, ArrowUpRight, ArrowRight, Plus, Minus, PanelRight, PanelLeft, FolderOpen, MessageSquare, X, Search, ChevronDown, Check, HardDrive, CloudOff, LoaderCircle, Undo2, Redo2, MousePointer2, Hand, Type, StickyNote, Quote, CircleHelp, BookOpen, Frame, Scan, Copy, Trash2, Group, Ungroup, LayoutGrid, ExternalLink, Download, Upload, Sparkles, Link2, Layers3, RotateCcw, Maximize2, CornerDownLeft, FileText, Command, MoreHorizontal, Coins } from 'lucide-react';
import { listBoards, getBoard, saveBoard, manageBoard } from './api.js';
import { requestFullscreen, exportResearchFile, openResearchSource } from './bridge.js';
import { KINDS, uid, emptyBoard, makeNode, fitNodeText, cleanBoard, absolutePosition, nodeBounds, addCandidate, isCandidateAccepted, withCandidateIdentity, removeNodes, duplicateNodes, groupNodes, ungroupNodes, arrangeSelection, validateImport, demoBoard } from './canvasState.js';
import { publicMaterial } from './publicMaterial.js';
import ResearchPanel from './ResearchPanel.jsx';
import SourceList from './SourceList.jsx';
import BoardSidebar from './BoardSidebar.jsx';
import UsagePanel from './UsagePanel.jsx';
import StudioLayout from './StudioLayout.jsx';
import DismissibleDetails from './DismissibleDetails.jsx';
import GraphOverview from './GraphOverview.jsx';
import GraphMechanismEdge from './GraphMechanismEdge.jsx';
import { useDismissibleLayer } from './useDismissibleLayer.js';
import { applyBoardManagement, boardSummary, createBoardActionRunner, detachedDraft, managementStorageKey, upsertBoard } from './boardManagement.js';
import { contentSources } from './researchSources.js';
import { appendLogicGraph, graphPresence, relayoutLogicGraph } from './logicGraph.js';
import { graphDirection, graphEdgePresentation, activeGraphFrame, graphOverviewModel, graphReadingViewport, GRAPH_OVERVIEW_ZOOM } from './graphReading.js';
import './styles.css';
import './logicGraph.css';
import './quietCanvas.css';
import './quietSidebar.css';
import './quietResearchPanel.css';
import './graphReading.css';

const NodeActions = createContext({});
const kindIcons = { insight: Type, note: StickyNote, source: Quote, question: CircleHelp, method: BookOpen, frame: Frame };
const safeUrl = url => { try { const parsed = new URL(url); return ['http:', 'https:'].includes(parsed.protocol) && !parsed.username && !parsed.password ? parsed.href : null; } catch { return null; } };
const recoveryKey = id => `guanshi.knowhow.unsaved.${id}`;

function IconButton({ label, children, className = '', ...props }) {
  return <button type="button" className={`icon-button ${className}`} aria-label={label} title={label} {...props}>{children}</button>;
}

function WorkspaceOptions({ onExport, onFullscreen, onHelp, onDemo, onUsage, onResetLayout }) {
  const ref = useRef(null);
  const act = callback => { ref.current?.removeAttribute('open'); ref.current?.querySelector('summary')?.focus({ preventScroll: true }); callback(); };
  return <DismissibleDetails ref={ref} className="workspace-options">
    <summary aria-label="更多操作" title="更多操作"><MoreHorizontal size={19} /></summary>
    <div className="workspace-options-panel">{onUsage && <button type="button" onClick={() => act(onUsage)}><Coins size={16} />用量与费用</button>}<button type="button" onClick={() => act(onExport)}><Download size={16} />导出画布</button><button type="button" onClick={() => act(onFullscreen)}><Maximize2 size={16} />全屏</button><button type="button" onClick={() => act(onResetLayout)}><PanelLeft size={16} />恢复默认分栏</button><button type="button" onClick={() => act(onHelp)}><Command size={16} />操作提示</button><button type="button" onClick={() => act(onDemo)}><Layers3 size={16} />打开演示画布</button></div>
  </DismissibleDetails>;
}

const ResearchNode = memo(function ResearchNode({ id, data, selected }) {
  const actions = useContext(NodeActions);
  const updateInternals = useUpdateNodeInternals();
  const direction = actions.directions?.get(id) || 'horizontal';
  useEffect(() => { updateInternals(id); }, [id, direction, updateInternals]);
  const editing = actions.editId === id;
  const [draft, setDraft] = useState(data.text || '');
  const originalRef = useRef(data.text || '');
  useEffect(() => { if (!editing) setDraft(data.text || ''); }, [data.text, editing]);
  const Icon = kindIcons[data.kind] || StickyNote;
  const sources = contentSources(data);
  const finish = () => actions.setEditId(null);
  return <div className={`research-node kind-${data.kind} ${data.sourceGraphId ? 'is-logic-node' : ''} ${actions.leadNodes?.has(id) ? 'is-core-judgment' : ''} ${selected ? 'is-selected' : ''} ${editing ? 'is-editing' : ''}`} onDoubleClick={event => { event.stopPropagation(); if (editing) return; originalRef.current = data.text || ''; actions.beginGesture(); setDraft(data.text || ''); actions.setEditId(id); }}>
    <NodeResizer isVisible={selected} minWidth={data.kind === 'insight' ? 220 : 180} minHeight={110} onResizeStart={actions.beginGesture} lineClassName="node-resize-line" handleClassName="node-resize-handle" />
    <Handle type="target" position={direction === 'vertical' ? Position.Top : Position.Left} />
    {actions.leadNodes?.has(id) && <span className="node-core-label">核心判断</span>}
    <div className="node-eyebrow"><Icon size={13} strokeWidth={1.55} /><span>{KINDS[data.kind]?.label || '笔记'}</span>{data.scope && <span className="node-status-dot" title="有适用范围或待验证条件" />}</div>
    {editing ? <textarea autoFocus aria-label="编辑节点内容" className="node-editor nodrag nowheel" maxLength={20000} value={draft} placeholder={KINDS[data.kind]?.placeholder} onChange={e => { setDraft(e.target.value); actions.editText(id, e.target.value, false); }} onBlur={finish} onKeyDown={e => { e.stopPropagation(); if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setDraft(originalRef.current); actions.editText(id, originalRef.current, false); actions.setEditId(null); } }} /> : <div className={`node-text nowheel ${!data.text ? 'is-placeholder' : ''}`}>{data.text || KINDS[data.kind]?.placeholder}</div>}
    {(data.detail || data.evidence || data.scope || data.sourceTitle || data.sourceUrl || sources.length > 0) && <div className="node-footer"><button className="node-source-button nodrag" title={sources.map(source => source.title || source.url).join('\n') || data.sourceTitle || '依据与备注'} aria-label="展开依据与备注" onClick={e => { e.stopPropagation(); actions.inspect(id); }}><Link2 size={12} /><span>{data.detail ? '展开' : sources.length ? `${sources.length} 个来源` : data.sourceUrl ? '查看来源' : '依据'}</span></button></div>}
    <Handle type="source" position={direction === 'vertical' ? Position.Bottom : Position.Right} />
    {[Position.Top, Position.Right, Position.Bottom, Position.Left].flatMap(position => ['source', 'target'].map(type => <Handle key={`${type}-${position}`} id={`logic-${type}-${position}`} type={type} position={position} isConnectable={false} style={{ opacity: 0, pointerEvents: 'none' }} />))}
  </div>;
});

const FrameNode = memo(function FrameNode({ id, data, selected }) {
  const actions = useContext(NodeActions);
  const [draft, setDraft] = useState(data.text || '');
  const originalRef = useRef(data.text || '');
  const editing = actions.editId === id;
  useEffect(() => { if (!editing) setDraft(data.text || ''); }, [data.text, editing]);
  return <div className={`research-frame ${data.sourceGraphId ? 'is-logic-frame' : ''} ${data.sourceGraphSectionId ? 'is-logic-section' : ''} ${selected ? 'is-selected' : ''}`}>
    <NodeResizer isVisible={selected} minWidth={260} minHeight={180} onResizeStart={actions.beginGesture} lineClassName="node-resize-line" handleClassName="node-resize-handle" />
    <div className="frame-heading" onDoubleClick={e => { e.stopPropagation(); if (editing) return; originalRef.current = data.text || ''; actions.beginGesture(); actions.setEditId(id); }}><Frame size={14} />{editing ? <input autoFocus aria-label="区域名称" className="nodrag" maxLength={20000} value={draft} onChange={e => { setDraft(e.target.value); actions.editText(id, e.target.value, false); }} onBlur={() => actions.setEditId(null)} onKeyDown={e => { e.stopPropagation(); if (e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { actions.editText(id, originalRef.current, false); setDraft(originalRef.current); actions.setEditId(null); } }} /> : <span title={data.text || '未命名区域'}>{data.text || '未命名区域'}</span>}</div>
  </div>;
});

const nodeTypes = { research: ResearchNode, frame: FrameNode };
const edgeTypes = { logic: GraphMechanismEdge };
const defaultEdgeOptions = { type: 'bezier', style: { stroke: '#a4adb8', strokeWidth: 1.25 }, labelStyle: { fill: '#7d8793', fontSize: 11 }, labelBgStyle: { fill: '#f7f8fa', fillOpacity: .96 }, labelBgPadding: [7, 4], labelBgBorderRadius: 6 };

function DetailField({ label, value = '', onChange, onBegin, placeholder, single = false }) {
  const [draft, setDraft] = useState(value);
  const focused = useRef(false);
  const changed = useRef(false);
  const original = useRef(value);
  useEffect(() => { if (!focused.current) setDraft(value); }, [value]);
  const limits = { '原文与依据': 40000, '适用范围 / 待验证条件': 5000, '来源名称': 1000, '来源链接': 2048, '关系类型': 240, '具体机制': 40 };
  const invalidUrl = label === '来源链接' && draft.trim() && !safeUrl(draft.trim());
  const props = { value: draft, placeholder, maxLength: limits[label] || 20000, onFocus: () => { focused.current = true; changed.current = false; original.current = value; }, onChange: e => { const next = e.target.value; setDraft(next); if (!changed.current) { onBegin?.(); changed.current = true; } if (label !== '来源链接' || !next.trim() || safeUrl(next.trim())) onChange(next); }, onBlur: () => { focused.current = false; }, onKeyDown: e => { if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') e.currentTarget.blur(); if (e.key === 'Escape') { setDraft(original.current); onChange(original.current); e.currentTarget.blur(); } } };
  return <label className="detail-field"><span>{label}</span>{single ? <input {...props} /> : <textarea {...props} rows={3} />}{invalidUrl && <small className="field-error" role="alert">链接尚未保存：请填写完整的 http(s) 地址，且不要包含登录凭据。</small>}</label>;
}

function Studio() {
  const [board, setBoard] = useState(() => emptyBoard());
  const boardRef = useRef(board);
  const revisionRef = useRef(0);
  const epochRef = useRef(0);
  const dirtyRef = useRef(false);
  const savedPromiseRef = useRef(null);
  const pendingMutationRef = useRef(null);
  const saveTimerRef = useRef(null);
  const backupTimerRef = useRef(null);
  const flushRef = useRef(null);
  const pastRef = useRef([]);
  const futureRef = useRef([]);
  const [historyTick, setHistoryTick] = useState(0);
  const [changeEpoch, setChangeEpoch] = useState(0);
  const [loading, setLoading] = useState(true);
  const loadingRef = useRef(true);
  const [loadError, setLoadError] = useState('');
  const [saveStatus, setSaveStatus] = useState('saved');
  const [saveError, setSaveError] = useState('');
  const [boardList, setBoardList] = useState([]);
  const boardListRef = useRef([]);
  const [trashList, setTrashList] = useState([]);
  const trashListRef = useRef([]);
  const [sidebarOpen, setSidebarOpen] = useState(() => window.matchMedia('(min-width: 1121px)').matches);
  const [directoryLoading, setDirectoryLoading] = useState(true);
  const [managementError, setManagementError] = useState('');
  const [managementPending, setManagementPending] = useState(null);
  const [workflow, setWorkflow] = useState('');
  const workflowRef = useRef(false);
  const directoryVersionRef = useRef(0);
  const directoryRequestsRef = useRef({ active: 0, trash: 0 });
  const deletedBoardsRef = useRef(new Map());
  const fallbackRef = useRef(null);
  const requestedBoardRef = useRef('default');
  const actionRunnerRef = useRef(null);
  const [deletedNotice, setDeletedNotice] = useState(null);
  const [researchBoardId, setResearchBoardId] = useState(null);
  const researchBoardRef = useRef(null);
  if (!actionRunnerRef.current) actionRunnerRef.current = createBoardActionRunner({ request: manageBoard, onPending: pending => {
    setManagementPending(pending);
    try { if (pending) localStorage.setItem(managementStorageKey, JSON.stringify(pending)); else localStorage.removeItem(managementStorageKey); } catch { /* Recovery is optional; the in-memory request still keeps its ID. */ }
  } });
  const [boardMenu, setBoardMenu] = useState(false);
  const [editId, setEditId] = useState(null);
  const [tool, setTool] = useState('select');
  const [spacePressed, setSpacePressed] = useState(false);
  const [insertMenu, setInsertMenu] = useState(false);
  const [drawer, setDrawer] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const knownCandidatesRef = useRef(new Map());
  const appliedGraphRequests = useRef(new Set());
  const [selectedIds, setSelectedIds] = useState([]);
  const [selectedEdge, setSelectedEdge] = useState(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [prompt, setPrompt] = useState('');
  const [sending, setSending] = useState(false);
  const [chatOpen, setChatOpen] = useState(false);
  const [incoming,setIncoming] = useState(null);
  useEffect(() => {
    let current = true;
    const key = new URLSearchParams(window.location.search).get('cite');
    if (key) publicMaterial(key).then(row => {
      if (current && row) setIncoming({id:'material-'+row.id, kind:'source', claim:row.title, evidence:row.excerpt,
        scope:[row.date,row.attribute].filter(Boolean).join(' · '), sourceTitle:row.title,
        sourceUrl:new URL(row.href, location.href).href,
        sources:[...row.sources,...row.targets.filter(t=>t.type==='company').map(t=>({title:t.name,url:new URL('company.html?id='+t.id,location.href).href}))]});
    }).catch(error=>{if(current)setIncoming({error:error.message});});
    return () => {current=false;};
  }, []);
  const [readingFocus, setReadingFocus] = useState(false);
  const layoutRef = useRef(null);
  const [chatRequest, setChatRequest] = useState(null);
  const [toast, setToast] = useState('');
  const [mapVisible, setMapVisible] = useState(false);
  const [showAllRelations, setShowAllRelations] = useState(false);
  const [graphView, setGraphView] = useState('auto');
  const [helpOpen, setHelpOpen] = useState(false);
  const [usageOpen, setUsageOpen] = useState(false);
  const [flow, setFlow] = useState(null);
  const [zoom, setZoom] = useState(1);
  const [recovery, setRecovery] = useState(null);
  const flowRef = useRef(null);
  const canvasRef = useRef(null);
  const fileRef = useRef(null);
  const toastTimer = useRef(null);
  const loadTokenRef = useRef(0);
  const hasLoadedRef = useRef(false);
  const boardMenuRef = useRef(null);
  const boardMenuTrigger = useRef(null);
  const insertMenuRef = useRef(null);
  const insertMenuTrigger = useRef(null);
  const helpRef = useRef(null);
  const searchRef = useRef(null);
  useDismissibleLayer({ open: boardMenu, contentRef: boardMenuRef, triggerRef: boardMenuTrigger, onDismiss: () => setBoardMenu(false) });
  useDismissibleLayer({ open: insertMenu, contentRef: insertMenuRef, triggerRef: insertMenuTrigger, onDismiss: () => setInsertMenu(false) });
  useDismissibleLayer({ open: helpOpen, contentRef: helpRef, onDismiss: () => setHelpOpen(false) });
  useDismissibleLayer({ open: searchOpen, contentRef: searchRef, onDismiss: () => setSearchOpen(false), modal: true, autoFocus: true });

  const notify = useCallback(message => { setToast(message); clearTimeout(toastTimer.current); toastTimer.current = setTimeout(() => setToast(''), 4200); }, []);
  const update = useCallback(fn => { const next = typeof fn === 'function' ? fn(boardRef.current) : fn; boardRef.current = next; setBoard(next); return next; }, []);
  const replaceLists = useCallback(({ active = boardListRef.current, trash = trashListRef.current }) => { boardListRef.current = active; trashListRef.current = trash; setBoardList(active); setTrashList(trash); }, []);
  const upsertActive = useCallback(next => { if (deletedBoardsRef.current.has(next.id)) return; directoryVersionRef.current += 1; replaceLists({ active: upsertBoard(boardListRef.current, boardSummary(next)) }); }, [replaceLists]);
  const backup = useCallback(() => { clearTimeout(backupTimerRef.current); if (deletedBoardsRef.current.has(boardRef.current.id)) return; try { localStorage.setItem(recoveryKey(boardRef.current.id), JSON.stringify({ board: cleanBoard(boardRef.current), expectedRevision: revisionRef.current, pending: pendingMutationRef.current })); } catch { /* A blocked local store must not prevent server saves. */ } }, []);
  const pushHistory = useCallback(() => { const snapshot = cleanBoard(boardRef.current); const previous = pastRef.current.at(-1); const comparable = value => JSON.stringify({ ...value, revision: 0, updatedAt: '' }); if (previous && comparable(previous) === comparable(snapshot)) return; pastRef.current.push(snapshot); if (pastRef.current.length > 60) pastRef.current.shift(); futureRef.current = []; setHistoryTick(t => t + 1); }, []);
  const editingBlocked = useCallback(() => loadingRef.current || workflowRef.current || Boolean(actionRunnerRef.current.pending) || deletedBoardsRef.current.has(boardRef.current.id), []);
  const markDirty = useCallback(() => { if (editingBlocked()) return; dirtyRef.current = true; epochRef.current += 1; setChangeEpoch(epochRef.current); setSaveStatus(s => s === 'conflict' ? s : 'unsaved'); clearTimeout(backupTimerRef.current); backupTimerRef.current = setTimeout(backup, 260); }, [backup, editingBlocked]);
  const mutate = useCallback((fn, record = true) => { if (editingBlocked()) { notify('正在同步画布状态，请稍后编辑。'); return; } if (record) pushHistory(); update(fn); markDirty(); }, [pushHistory, update, markDirty, notify, editingBlocked]);

  const activate = useCallback((next, dirty = false) => {
    if (deletedBoardsRef.current.has(next.id)) return false;
    loadTokenRef.current += 1;
    loadingRef.current = false;
    clearTimeout(saveTimerRef.current);
    clearTimeout(backupTimerRef.current);
    pendingMutationRef.current = null;
    revisionRef.current = Number(next.revision) || 0;
    epochRef.current += 1;
    dirtyRef.current = dirty;
    hasLoadedRef.current = true;
    requestedBoardRef.current = next.id;
    pastRef.current = []; futureRef.current = [];
    update({ ...emptyBoard(next.id), ...next, nodes: next.nodes || [], edges: next.edges || [] });
    setChangeEpoch(epochRef.current); setHistoryTick(t => t + 1); setSaveStatus(dirty ? 'unsaved' : 'saved'); setSaveError('');
    setSelectedIds([]); setSelectedEdge(null); setEditId(null); setZoom(next.viewport?.zoom || 1); setGraphView('auto'); setBoardMenu(false); setLoading(false); setLoadError(''); setRecovery(null);
    requestAnimationFrame(() => flowRef.current?.setViewport(next.viewport || { x: 0, y: 0, zoom: 1 }, { duration: 0 }));
    try { localStorage.setItem('guanshi.knowhow.last-board', next.id); } catch { /* Optional preference. */ }
    if (dirty) backup();
    return true;
  }, [update, backup]);

  const rememberDeleted = useCallback((id, deletedAt, revision = 0) => {
    deletedBoardsRef.current.set(id, Math.max(revision, deletedBoardsRef.current.get(id) || 0));
    directoryVersionRef.current += 1;
    const previous = boardListRef.current.find(item => item.id === id) || (boardRef.current.id === id ? boardSummary(boardRef.current) : null);
    replaceLists({ active: boardListRef.current.filter(item => item.id !== id), ...(previous ? { trash: upsertBoard(trashListRef.current, { ...previous, revision: Math.max(revision, previous.revision), deletedAt: deletedAt || new Date().toISOString() }) } : {}) });
    if (requestedBoardRef.current === id) loadTokenRef.current += 1;
    if (boardRef.current.id === id) { dirtyRef.current = false; clearTimeout(saveTimerRef.current); clearTimeout(backupTimerRef.current); setSaveStatus('saved'); setSaveError(''); }
    if (pendingMutationRef.current?.snapshot?.id === id) pendingMutationRef.current = null;
    knownCandidatesRef.current.delete(id); setCandidates(items => items.filter(item => item.boardId !== id)); setRecovery(value => value?.id === id ? null : value);
    try { localStorage.removeItem(recoveryKey(id)); if (localStorage.getItem('guanshi.knowhow.last-board') === id) localStorage.removeItem('guanshi.knowhow.last-board'); } catch { /* Server state is authoritative even without local storage. */ }
  }, [replaceLists]);

  const preserveDeletedDraft = useCallback((id, currentDraft) => {
    let draft = currentDraft;
    if (!draft) { try { const stored = JSON.parse(localStorage.getItem(recoveryKey(id)) || 'null'); if (stored?.board?.id === id) draft = stored.board; } catch { /* A corrupt optional copy must not resurrect its old board ID. */ } }
    if (!draft) return null;
    const copy = detachedDraft(cleanBoard(draft), uid('board'));
    // Write the independent backup before discarding the tombstoned board's replay.
    try { localStorage.setItem(recoveryKey(copy.id), JSON.stringify({ board: copy, expectedRevision: 0, pending: null })); localStorage.setItem('guanshi.knowhow.last-board', copy.id); } catch { /* The copy also stays in memory and is saved below. */ }
    return copy;
  }, []);

  const flushSave = useCallback(async () => {
    if (!dirtyRef.current) return true;
    if (deletedBoardsRef.current.has(boardRef.current.id) || actionRunnerRef.current.pending) return false;
    if (savedPromiseRef.current) { const ok = await savedPromiseRef.current; return ok && dirtyRef.current ? flushRef.current() : ok; }
    const pending = pendingMutationRef.current?.snapshot.id === boardRef.current.id ? pendingMutationRef.current : { snapshot: cleanBoard(boardRef.current), epoch: epochRef.current, expected: revisionRef.current, mutationId: uid('save') };
    pendingMutationRef.current = pending;
    const { snapshot, epoch, expected, mutationId } = pending;
    let wasDeleted = false;
    let detached = null;
    setSaveStatus('saving'); setSaveError('');
    const job = (async () => {
      try {
        const result = await saveBoard(snapshot, expected, mutationId);
        if (boardRef.current.id !== snapshot.id) return true;
        pendingMutationRef.current = null;
        const saved = result.board;
        revisionRef.current = saved.revision;
        update(current => ({ ...current, revision: saved.revision, updatedAt: saved.updatedAt }));
        upsertActive(saved);
        if (epoch === epochRef.current) {
          dirtyRef.current = false; setSaveStatus('saved');
          clearTimeout(backupTimerRef.current);
          try { localStorage.removeItem(recoveryKey(saved.id)); } catch { /* Optional recovery storage. */ }
        } else { backup(); setSaveStatus('unsaved'); }
        return true;
      } catch (error) {
        if (error.status === 410 || error.code === 'BOARD_TRASHED') {
          wasDeleted = true;
          detached = preserveDeletedDraft(snapshot.id, boardRef.current.id === snapshot.id ? boardRef.current : snapshot);
          rememberDeleted(snapshot.id, error.deletedAt, error.board?.revision);
          return false;
        }
        if (boardRef.current.id === snapshot.id) {
          if (error.status && error.status < 500) pendingMutationRef.current = null;
          setSaveStatus(error.status === 409 ? 'conflict' : 'error');
          setSaveError(error.status === 409 ? '这个画布在另一处有更新。你的修改仍在，可另存为副本。' : error.message || '保存暂未完成，你的编辑仍保留在此页面。');
          backup();
        }
        return false;
      }
    })();
    savedPromiseRef.current = job;
    const result = await job;
    if (savedPromiseRef.current === job) savedPromiseRef.current = null;
    if (wasDeleted && boardRef.current.id === snapshot.id) {
      if (detached) { activate(detached, true); upsertActive(detached); await flushRef.current(); notify('原画布已在另一处删除。未同步编辑已保留为新的独立副本。'); }
      else { notify('这张画布已移到最近删除，正在打开其他画布。'); await fallbackRef.current?.(snapshot.id); }
    }
    if (result && dirtyRef.current && boardRef.current.id === snapshot.id) return flushRef.current();
    return result;
  }, [update, backup, upsertActive, rememberDeleted, preserveDeletedDraft, activate, notify]);
  flushRef.current = flushSave;

  useEffect(() => {
    if (!loading && !workflow && !managementPending && dirtyRef.current && saveStatus !== 'conflict') {
      clearTimeout(saveTimerRef.current);
      saveTimerRef.current = setTimeout(() => flushRef.current(), 800);
    }
    return () => clearTimeout(saveTimerRef.current);
  }, [changeEpoch, loading, workflow, managementPending]);

  const refreshDirectory = useCallback(async (view = 'active', keepError = false) => {
    const generation = directoryVersionRef.current;
    const requestId = ++directoryRequestsRef.current[view];
    setDirectoryLoading(true);
    try {
      const result = await listBoards(view);
      if (generation !== directoryVersionRef.current || requestId !== directoryRequestsRef.current[view]) return;
      const items = Array.isArray(result.boards) ? result.boards : [];
      if (view === 'active') {
        for (const item of items) if (item.revision > (deletedBoardsRef.current.get(item.id) ?? Infinity)) deletedBoardsRef.current.delete(item.id);
        replaceLists({ active: items.filter(item => !deletedBoardsRef.current.has(item.id)) });
      } else replaceLists({ trash: items });
      if (!actionRunnerRef.current.pending && !keepError) setManagementError('');
    } catch (error) { if (generation === directoryVersionRef.current && requestId === directoryRequestsRef.current[view]) setManagementError(error.message || '画布列表暂未读取，当前内容仍保留。'); }
    finally { if (requestId === directoryRequestsRef.current[view]) setDirectoryLoading(false); }
  }, [replaceLists]);

  const loadBoard = useCallback(async (id, initial = false, suggestedTitle, internal = false) => {
    if (deletedBoardsRef.current.has(id)) { notify('这张画布在最近删除中，恢复后即可打开。'); return false; }
    if (!internal && (workflowRef.current || actionRunnerRef.current.pending)) { notify('请先完成正在进行的画布操作。'); return false; }
    if (id === boardRef.current.id && hasLoadedRef.current && !initial) { requestedBoardRef.current = id; setLoadError(''); return true; }
    const ownsWorkflow = !workflowRef.current;
    if (ownsWorkflow) { workflowRef.current = true; setWorkflow('正在切换画布'); }
    clearTimeout(saveTimerRef.current);
    if (!initial && !(await flushRef.current())) { if (ownsWorkflow) { workflowRef.current = false; setWorkflow(''); } notify('请先解决保存问题，当前编辑没有丢失。'); return false; }
    const token = ++loadTokenRef.current;
    requestedBoardRef.current = id;
    loadingRef.current = true;
    setLoading(true); setLoadError('');
    try {
      const result = await getBoard(id);
      if (token !== loadTokenRef.current || deletedBoardsRef.current.has(id)) return false;
      let loaded = result.board;
      if (!loaded.revision && !loaded.nodes.length && suggestedTitle) loaded = { ...loaded, title: suggestedTitle };
      let recovered = false;
      let pendingReplay = null;
      try {
        const stored = JSON.parse(localStorage.getItem(recoveryKey(id)) || 'null');
        if (stored?.board?.id === id && !actionRunnerRef.current.pending) {
          if (stored.pending?.snapshot?.id === id) { loaded = { ...stored.board, revision: stored.expectedRevision }; recovered = true; pendingReplay = stored.pending; }
          else if (stored.expectedRevision === loaded.revision) { loaded = { ...stored.board, revision: loaded.revision }; recovered = true; }
          else pendingReplay = { conflict: stored.board };
        }
      } catch { /* Corrupt optional backups do not block loading. */ }
      activate(loaded, recovered);
      if (pendingReplay?.conflict) setRecovery(pendingReplay.conflict);
      else if (pendingReplay) { pendingMutationRef.current = { ...pendingReplay, epoch: -1 }; backup(); }
      if (recovered) notify('已恢复尚未保存的编辑，正在同步。');
      upsertActive(loaded);
      return true;
    } catch (error) {
      if (token !== loadTokenRef.current) return false;
      if (error.status === 410 || error.code === 'BOARD_TRASHED') {
        const detached = preserveDeletedDraft(id);
        rememberDeleted(id, error.deletedAt, error.board?.revision);
        if (detached) { activate(detached, true); upsertActive(detached); await flushRef.current(); notify('原画布已删除，尚未同步的编辑已保留为新的独立副本。'); return true; }
        notify('这张画布已删除，可以在最近删除中恢复。'); return await fallbackRef.current?.(id);
      }
      loadingRef.current = false; setLoading(false); setLoadError(error.message || '画布暂时无法打开。'); return false;
    } finally { if (ownsWorkflow) { workflowRef.current = false; setWorkflow(''); } }
  }, [activate, notify, backup, rememberDeleted, preserveDeletedDraft, upsertActive]);

  fallbackRef.current = async excludedId => {
    const next = boardListRef.current.find(item => item.id !== excludedId && !deletedBoardsRef.current.has(item.id));
    if (next) return loadBoard(next.id, true, undefined, true);
    const blank = emptyBoard(uid('board'), '新的研究');
    activate(blank, true); upsertActive(blank); setDrawer(null);
    if (!actionRunnerRef.current.pending) await flushRef.current();
    return true;
  };

  useEffect(() => {
    let live = true;
    const generation = directoryVersionRef.current;
    (async () => {
      try {
        const result = await listBoards();
        if (!live) return;
        const items = result.boards || [];
        replaceLists({ active: generation === directoryVersionRef.current ? items : items.reduce((all, item) => deletedBoardsRef.current.has(item.id) ? all : upsertBoard(all, item), boardListRef.current) }); setDirectoryLoading(false);
        let id;
        try {
          id = localStorage.getItem('guanshi.knowhow.last-board');
          const pending = JSON.parse(localStorage.getItem(managementStorageKey) || 'null');
          if (pending) { actionRunnerRef.current.restore(pending); if (actionRunnerRef.current.pending) { setManagementError('上次画布操作的结果待确认，请重试以读取结果。'); setSidebarOpen(true); } }
        } catch { /* Optional recovery data cannot prevent server reads. */ }
        if (id || result.boards?.length) await loadBoard(id || result.boards[0].id, true, undefined, true);
        else await fallbackRef.current?.();
      } catch (error) { if (live) { setDirectoryLoading(false); loadingRef.current = false; setLoading(false); setLoadError(error.message || '研究空间暂时无法连接。'); setManagementError(error.message || '画布列表暂未读取。'); } }
    })();
    return () => { live = false; loadTokenRef.current += 1; clearTimeout(toastTimer.current); clearTimeout(backupTimerRef.current); };
  }, [loadBoard, replaceLists]);

  const runManagement = useCallback(async (boardId, action, title, retry = false) => {
    if (workflowRef.current || actionRunnerRef.current.running) { notify('画布操作正在完成，请稍候。'); return false; }
    const original = retry ? actionRunnerRef.current.pending : null;
    const targetId = original?.boardId || boardId;
    const targetAction = original?.action || action;
    if (targetAction === 'trash' && researchBoardRef.current === targetId) { setManagementError('这张画布正在生成回复，请先完成或停止，再删除。'); return false; }
    workflowRef.current = true; setWorkflow(targetAction === 'trash' ? '正在移到最近删除' : targetAction === 'restore' ? '正在恢复画布' : '正在保存画布名称');
    clearTimeout(saveTimerRef.current); clearTimeout(backupTimerRef.current); directoryVersionRef.current += 1;
    setManagementError(''); setBoardMenu(false); setEditId(null);
    try {
      const result = await actionRunnerRef.current.run(async () => {
        if (!(await flushRef.current())) throw new Error('当前编辑尚未保存。请先重试保存，再管理画布。');
        if (targetAction === 'trash' && researchBoardRef.current === targetId) throw new Error('这张画布正在生成回复，请先完成或停止。');
        const isCurrent = boardRef.current.id === targetId && !deletedBoardsRef.current.has(targetId);
        const current = isCurrent ? boardRef.current : [...boardListRef.current, ...trashListRef.current].find(item => item.id === targetId);
        if (!current) throw Object.assign(new Error('这张画布已不在当前列表中，请刷新列表。'), { status: 404 });
        return { boardId: targetId, action: targetAction, expectedRevision: isCurrent ? revisionRef.current : current.revision, mutationId: uid('manage'), ...(targetAction === 'rename' ? { title: title.trim() } : {}) };
      }, retry);
      const before = { active: boardListRef.current, trash: trashListRef.current };
      const after = applyBoardManagement(before, result);
      if (before === after) { notify('这张画布已有更新版本，列表中的最新状态已保留。'); return true; }
      directoryVersionRef.current += 1; replaceLists(after);
      if (result.deletedAt) {
        rememberDeleted(result.board.id, result.deletedAt, result.board.revision);
        setDeletedNotice({ id: result.board.id, title: result.board.title }); setToast('');
        if (boardRef.current.id === result.board.id) await fallbackRef.current?.(result.board.id);
      } else {
        deletedBoardsRef.current.delete(result.board.id);
        if (targetAction === 'rename' && boardRef.current.id === result.board.id) {
          revisionRef.current = result.board.revision;
          update(current => ({ ...current, title: result.board.title, revision: result.board.revision, updatedAt: result.board.updatedAt }));
        }
        setDeletedNotice(previous => previous?.id === result.board.id ? null : previous);
        notify(targetAction === 'restore' ? '画布已恢复到全部画布，内容和对话都在。' : '画布名称已更新。');
      }
      return true;
    } catch (error) {
      if (error.code === 'BOARD_TRASHED' || error.status === 410) {
        rememberDeleted(targetId, error.deletedAt, error.board?.revision);
        if (boardRef.current.id === targetId) await fallbackRef.current?.(targetId);
      } else if (error.code === 'REVISION_CONFLICT') {
        if (targetId === boardRef.current.id) await loadBoard(targetId, true, undefined, true);
        await refreshDirectory(targetAction === 'restore' ? 'trash' : 'active', true);
      }
      const message = error.code === 'RESEARCH_IN_PROGRESS' ? '这张画布正在生成回复，请先完成或停止，再删除。' : error.code === 'REVISION_CONFLICT' ? '画布在另一处有更新，本次操作没有覆盖它。已读取最新版本，请再试一次。' : actionRunnerRef.current.pending ? '操作结果暂未确认。请重试同一次操作，以读取服务器保存的结果。' : error.message || '画布操作未完成，内容仍然保留。';
      setManagementError(message); setSidebarOpen(true); return false;
    } finally { workflowRef.current = false; setWorkflow(''); }
  }, [notify, replaceLists, rememberDeleted, update, loadBoard, refreshDirectory]);

  const researchBusyChanged = useCallback((busy, id) => { setSending(busy); researchBoardRef.current = busy ? id : null; setResearchBoardId(busy ? id : null); }, []);
  const canResearch = useCallback(id => !loadingRef.current && !workflowRef.current && !actionRunnerRef.current.pending && !deletedBoardsRef.current.has(id), []);

  const stageCandidates = useCallback((targetId, incoming, reveal = false) => {
    if (deletedBoardsRef.current.has(targetId) || !Array.isArray(incoming) || !incoming.length) return;
    const known = knownCandidatesRef.current.get(targetId) || new Map();
    for (const candidate of incoming) if (candidate?.id && candidate?.claim?.trim()) known.set(candidate.id, candidate);
    knownCandidatesRef.current.set(targetId, known);
    setCandidates(current => {
      const next = [...current];
      for (const candidate of incoming) {
        if (!candidate?.claim?.trim()) continue;
        if (targetId === boardRef.current.id && isCandidateAccepted(boardRef.current, candidate)) continue;
        const fingerprint = JSON.stringify([candidate.claim || '', candidate.evidence || '', candidate.scope || '', candidate.sourceTitle || '', candidate.sourceUrl || '', candidate.kind || 'insight', contentSources(candidate)]);
        if (!next.some(c => c.boardId === targetId && ((candidate.id && c.id === candidate.id) || c.fingerprint === fingerprint))) next.push({ ...candidate, id: candidate.id || uid('candidate'), boardId: targetId, fingerprint });
      }
      return next;
    });
    if (reveal && targetId === boardRef.current.id) {
      notify(`提炼出 ${incoming.length} 条候选，点击后才会放入画布。`);
    } else if (reveal && targetId !== boardRef.current.id) notify('另一张画布收到了候选内容，切换回去后可以查看。');
  }, [notify]);

  useEffect(() => {
    const handler = event => { if (dirtyRef.current) { backup(); event.preventDefault(); event.returnValue = ''; } };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [backup]);

  const chosen = useMemo(() => board.nodes.filter(n => selectedIds.includes(n.id)), [board.nodes, selectedIds]);
  const selectedNode = chosen.length === 1 ? chosen[0] : null;
  const edge = board.edges.find(e => e.id === selectedEdge);
  const readingRoot = selectedNode?.data.sourceGraphId ? activeGraphFrame(board, [selectedNode.id]) : null;
  const readingMemberIds = readingRoot ? new Set(graphOverviewModel(board, readingRoot.id)?.sections.flatMap(section => section.nodeIds)) : null;
  const readingCards = selectedNode?.data.sourceGraphId ? board.nodes.filter(node => node.data.kind !== 'frame' && (readingMemberIds ? readingMemberIds.has(node.id) : node.data.sourceGraphId === selectedNode.data.sourceGraphId)) : [];
  const readingIndex = readingCards.findIndex(node => node.id === selectedNode?.id);
  const activeGraph = useMemo(() => activeGraphFrame(board, selectedIds), [board.nodes, selectedIds]);
  const graphRoots = useMemo(() => board.nodes.filter(node => node.data?.sourceGraphId && node.data.kind === 'frame' && !node.data.sourceGraphSectionId), [board.nodes]);
  const overviewGraph = activeGraph || graphRoots[graphRoots.length - 1];
  const overviewModel = useMemo(() => overviewGraph ? graphOverviewModel(board, overviewGraph.id) : null, [board.nodes, board.edges, overviewGraph]);
  const showOverview = (graphView === 'overview' || (graphView === 'auto' && zoom < GRAPH_OVERVIEW_ZOOM)) && !loading && !loadError && !editId && Boolean(overviewModel?.sections.length);
  const previousReadingZoom = useRef(zoom);
  useEffect(() => {
    if (previousReadingZoom.current >= GRAPH_OVERVIEW_ZOOM && zoom < GRAPH_OVERVIEW_ZOOM && graphView === 'canvas') setGraphView('auto');
    previousReadingZoom.current = zoom;
  }, [zoom, graphView]);
  const renderedEdges = useMemo(() => graphEdgePresentation(board, { selectedIds, selectedEdge, showAll: showAllRelations, zoom, overview: showOverview, arrowType: MarkerType.ArrowClosed }), [board.nodes, board.edges, selectedIds, selectedEdge, showAllRelations, zoom, showOverview]);

  const undo = useCallback(() => {
    if (editingBlocked() || !pastRef.current.length) return;
    futureRef.current.push(cleanBoard(boardRef.current));
    const previous = pastRef.current.pop();
    update({ ...previous, revision: revisionRef.current, updatedAt: boardRef.current.updatedAt });
    setHistoryTick(t => t + 1); setSelectedIds([]); setSelectedEdge(null); markDirty();
    flowRef.current?.setViewport(previous.viewport, { duration: 180 });
  }, [update, markDirty, editingBlocked]);
  const redo = useCallback(() => {
    if (editingBlocked() || !futureRef.current.length) return;
    pastRef.current.push(cleanBoard(boardRef.current));
    const next = futureRef.current.pop();
    update({ ...next, revision: revisionRef.current, updatedAt: boardRef.current.updatedAt });
    setHistoryTick(t => t + 1); setSelectedIds([]); setSelectedEdge(null); markDirty();
    flowRef.current?.setViewport(next.viewport, { duration: 180 });
  }, [update, markDirty, editingBlocked]);

  const focusNode = useCallback(id => {
    setGraphView('canvas');
    setReadingFocus(false);
    update(b => ({ ...b, nodes: b.nodes.map(n => ({ ...n, selected: n.id === id })) }));
    setSelectedIds([id]); setSelectedEdge(null);
    requestAnimationFrame(() => flowRef.current?.fitView({ nodes: [{ id }], duration: 350, padding: '18%', maxZoom: 1.1 }));
  }, [update]);
  const focusGraphNodes = useCallback((ids, readable = true, { detailsOpen } = {}) => {
    const current = boardRef.current;
    const nodes = current.nodes.filter(node => ids.includes(node.id));
    const rect = canvasRef.current?.getBoundingClientRect();
    if (!nodes.length || !rect || !flowRef.current) return;
    if (!readable) { flowRef.current.fitView({ nodes: nodes.map(node => ({ id: node.id })), duration: 320, padding: '6%', maxZoom: 1 }); return; }
    const bounds = nodeBounds(nodes, current.nodes);
    const details = canvasRef.current.querySelector('.research-drawer');
    const detailsWidth = detailsOpen === false ? 0 : details?.getBoundingClientRect().width || (details ? Number.parseFloat(getComputedStyle(details).width) : 0) || (detailsOpen ? Math.min(360, rect.width) : 0);
    flowRef.current.setViewport(graphReadingViewport(bounds, { width: rect.width, height: rect.height, detailsWidth }), { duration: 320 });
  }, []);
  const readSection = useCallback((id, nodeIds = []) => {
    const section = boardRef.current.nodes.find(node => node.id === id);
    if (!section) return;
    setGraphView('canvas');
    update(current => ({ ...current, nodes: current.nodes.map(node => ({ ...node, selected: node.id === id })) }));
    setSelectedIds([id]); setSelectedEdge(null); setDrawer(null);
    requestAnimationFrame(() => focusGraphNodes(nodeIds.length ? nodeIds : [id], true, { detailsOpen: false }));
  }, [update, focusGraphNodes]);
  const inspect = useCallback(id => { update(b => ({ ...b, nodes: b.nodes.map(n => ({ ...n, selected: n.id === id })) })); setSelectedIds([id]); setSelectedEdge(null); setDrawer('details'); }, [update]);
  const editText = useCallback((id, text, record = true) => {
    if (boardRef.current.nodes.find(n => n.id === id)?.data.text === text) return;
    const known = [...(knownCandidatesRef.current.get(boardRef.current.id)?.values() || [])];
    mutate(b => ({ ...b, nodes: b.nodes.map(n => {
      if (n.id !== id) return n;
      const preserved = n.data.sourceGraphId && n.data.kind !== 'frame' && !Object.hasOwn(n.data, 'detail') && n.data.text
        ? { ...n, data: { ...n.data, detail: n.data.text } } : n;
      return fitNodeText(withCandidateIdentity(preserved, known), text);
    }) }), record);
  }, [mutate]);
  const editData = useCallback((id, key, value, record = true) => {
    if (key === 'sourceUrl' && value.trim() && !safeUrl(value.trim())) { notify('来源链接需要完整的 http(s) 地址，且不能包含账号或密码。'); return; }
    mutate(b => ({ ...b, nodes: b.nodes.map(n => n.id === id ? { ...n, data: { ...n.data, [key]: key === 'sourceUrl' ? value.trim() : value } } : n) }), record);
  }, [mutate, notify]);

  const centerPosition = useCallback(() => {
    const rect = canvasRef.current?.getBoundingClientRect();
    if (!rect || !flowRef.current) return { x: 160, y: 120 };
    const p = flowRef.current.screenToFlowPosition({ x: rect.left + (rect.width - (drawer ? 360 : 0)) * .52, y: rect.top + rect.height * .43 });
    return { x: p.x - 150, y: p.y - 80 };
  }, [drawer]);

  const insertNode = useCallback((kind, position) => {
    const node = makeNode(kind, position || centerPosition());
    mutate(b => ({ ...b, nodes: [...b.nodes.map(n => ({ ...n, selected: false })), { ...node, selected: true }] }));
    setSelectedIds([node.id]); setSelectedEdge(null); setEditId(node.id); setInsertMenu(false); setTool('select');
  }, [mutate, centerPosition]);

  useEffect(() => {
    const form = document.querySelector('[data-investor-shell] .site-lookup');
    if (!form) return;
    const addSource = event => {
      if (editingBlocked() || loadError) { notify('请先完成画布加载或同步。'); return; }
      const { name, context, href } = event.detail;
      if (!safeUrl(href) || new URL(href).origin !== location.origin) return;
      event.preventDefault();
      setReadingFocus(false); setGraphView('canvas'); setDrawer(null);
      if (window.innerWidth <= 1120) { setSidebarOpen(false); setChatOpen(false); }
      const nodes = boardRef.current.nodes;
      const existing = nodes.find(n => n.data.sourceUrl === href);
      const position = centerPosition();
      if (!existing && nodes.length) {
        // Keep the visible row of source cards readable when adding several results.
        const row = nodes.map(n => nodeBounds([n], nodes))
          .filter(box => box.y < position.y + 220 && box.y + box.height > position.y - 20)
          .sort((a, b) => a.x - b.x);
        for (const box of row) {
          if (box.x > position.x + 320) break;
          position.x = Math.max(position.x, box.x + box.width + 24);
        }
      }
      const node = existing || makeNode('source', position, {
        text: [name, context].filter(Boolean).join('\n'), sourceTitle: name, sourceUrl: href,
      });
      const select = b => ({ ...b, nodes: (existing ? b.nodes : [...b.nodes, node]).map(n => ({ ...n, selected: n.id === node.id })) });
      if (existing) update(select); else mutate(select);
      setEditId(null); setSelectedIds([node.id]); setSelectedEdge(null);
      const box = nodeBounds([node], nodes);
      requestAnimationFrame(() => {
        const view = canvasRef.current;
        if (!view) return;
        const zoom = Math.max(.25, Math.min(1, (view.clientWidth - 28) / box.width, (view.clientHeight - 200) / box.height));
        flowRef.current?.setCenter(box.x + box.width / 2, box.y + box.height / 2 + (chatOpen && window.innerWidth > 1120 ? 0 : 42 / zoom), { zoom, duration: 200 });
      });
      if (existing) notify('已定位到已有材料');
    };
    form.dataset.addSource = '';
    form.addEventListener('guanshi-add-source', addSource);
    return () => { delete form.dataset.addSource; form.removeEventListener('guanshi-add-source', addSource); };
  }, [centerPosition, chatOpen, editingBlocked, loadError, mutate, notify, update]);

  const deleteSelection = useCallback(() => {
    const ids = boardRef.current.nodes.filter(n => n.selected).map(n => n.id);
    const edgeIds = boardRef.current.edges.filter(e => e.selected).map(e => e.id);
    if (!ids.length && !edgeIds.length && !selectedEdge) return;
    mutate(b => { const next = removeNodes(b, ids); return { ...next, edges: next.edges.filter(e => !edgeIds.includes(e.id) && e.id !== selectedEdge) }; });
    setSelectedIds([]); setSelectedEdge(null); setEditId(null);
  }, [mutate, selectedEdge]);
  const duplicateSelection = useCallback(() => { const ids = boardRef.current.nodes.filter(n => n.selected).map(n => n.id); if (ids.length) mutate(b => duplicateNodes(b, ids)); }, [mutate]);
  const groupSelection = useCallback(() => { const ids = boardRef.current.nodes.filter(n => n.selected).map(n => n.id); if (ids.length) { mutate(b => groupNodes(b, ids)); notify('已成组。移动区域标题，可以一起移动。'); } }, [mutate, notify]);
  const ungroupSelection = useCallback(() => { const ids = boardRef.current.nodes.filter(n => n.selected).map(n => n.id); if (ids.length) mutate(b => ungroupNodes(b, ids)); }, [mutate]);
  const arrange = useCallback(() => { const ids = boardRef.current.nodes.filter(n => n.selected).map(n => n.id); if (ids.length > 1) { mutate(b => arrangeSelection(b, ids)); notify('只整理了选中的内容，可撤销。'); } }, [mutate, notify]);
  const changeGraphLayout = useCallback(direction => {
    const root = activeGraphFrame(boardRef.current, selectedIds) || (!selectedIds.length ? graphRoots[graphRoots.length - 1] : null);
    if (!root || editingBlocked()) return;
    setGraphView('canvas');
    const rect = canvasRef.current?.getBoundingClientRect();
    try {
      const result = relayoutLogicGraph(boardRef.current, root.data.sourceGraphId, { frameId: root.id, direction, viewport: { width: rect?.width || 1000, height: rect?.height || 720 } });
      const section = boardRef.current.nodes.find(node => selectedIds.includes(node.id) && node.data?.sourceGraphId === root.data.sourceGraphId && node.data?.sourceGraphSectionId && node.data.kind === 'frame') || result.board.nodes.find(node => node.parentId === result.frameId && node.data.kind === 'frame');
      const target = section?.id || result.frameId;
      mutate(() => ({ ...result.board, nodes: result.board.nodes.map(node => ({ ...node, selected: node.id === target })) }));
      setSelectedIds([target]); setSelectedEdge(null); setDrawer(null);
      requestAnimationFrame(() => requestAnimationFrame(() => focusGraphNodes([target])));
      notify(`已${result.direction === 'vertical' ? '竖向' : '横向'}整理，可撤销。`);
    } catch (error) { notify(error.message || '布局暂未调整，内容仍然保留。'); }
  }, [selectedIds, graphRoots, editingBlocked, mutate, notify, focusGraphNodes]);

  useEffect(() => {
    const down = event => {
      if (event.defaultPrevented || event.isComposing || event.keyCode === 229 || editingBlocked() || event.target?.closest?.('[data-board-manager], [data-investor-shell]')) return;
      const typing = event.target instanceof HTMLElement && (event.target.matches('input, textarea, select') || event.target.isContentEditable);
      const mod = event.metaKey || event.ctrlKey;
      if (event.target?.closest?.('[aria-modal="true"]') && !event.target?.closest?.('.search-modal')) return;
      if (mod && event.key.toLowerCase() === 'k') { event.preventDefault(); setSearchOpen(v => !v); return; }
      if (readingFocus) {
        if (event.key === 'Escape') { event.preventDefault(); setReadingFocus(false); }
        return;
      }
      if (typing || event.target?.closest?.('button, a, summary, [role="dialog"], [data-dismissible-layer]')) return;
      if (event.code === 'Space') { event.preventDefault(); setSpacePressed(true); return; }
      if (mod && event.key.toLowerCase() === 'z') { event.preventDefault(); event.shiftKey ? redo() : undo(); }
      else if (mod && event.key.toLowerCase() === 'd') { event.preventDefault(); duplicateSelection(); }
      else if (mod && event.key.toLowerCase() === 'g') { event.preventDefault(); event.shiftKey ? ungroupSelection() : groupSelection(); }
      else if (event.key === 'Backspace' || event.key === 'Delete') { event.preventDefault(); deleteSelection(); }
      else if (!mod && event.key.toLowerCase() === 'n') insertNode('note');
      else if (!mod && event.key.toLowerCase() === 't') insertNode('insight');
      else if (!mod && event.key.toLowerCase() === 'q') insertNode('question');
      else if (!mod && event.key.toLowerCase() === 'v') setTool('select');
      else if (!mod && event.key.toLowerCase() === 'h') setTool('hand');
      else if (!mod && event.key.toLowerCase() === 'f') { setGraphView('auto'); flowRef.current?.fitView({ duration: 350, padding: '12%', maxZoom: 1.1 }); }
      else if (event.key === 'Escape') { setSearchOpen(false); setInsertMenu(false); setBoardMenu(false); setHelpOpen(false); setEditId(null); setDrawer(null); }
    };
    const up = event => { if (event.code === 'Space') setSpacePressed(false); };
    const blur = () => setSpacePressed(false);
    window.addEventListener('keydown', down); window.addEventListener('keyup', up); window.addEventListener('blur', blur);
    return () => { window.removeEventListener('keydown', down); window.removeEventListener('keyup', up); window.removeEventListener('blur', blur); };
  }, [undo, redo, duplicateSelection, deleteSelection, groupSelection, ungroupSelection, insertNode, editingBlocked, readingFocus]);

  const onNodesChange = useCallback(changes => {
    if (editingBlocked()) return;
    const meaningful = changes.toArray().some(c => c.type === 'remove' || c.type === 'add' || c.type === 'replace' || (c.type === 'position' && c.position) || (c.type === 'dimensions' && (c.resizing || c.setAttributes)));
    update(b => ({ ...b, nodes: changes.applyTo(b.nodes) }));
    if (meaningful) markDirty();
  }, [update, markDirty, editingBlocked]);
  const onEdgesChange = useCallback(changes => {
    if (editingBlocked()) return;
    update(b => ({ ...b, edges: changes.applyTo(b.edges) }));
    if (changes.toArray().some(c => c.type !== 'select')) markDirty();
  }, [update, markDirty, editingBlocked]);
  const onSelectionChange = useCallback(({ nodes }) => {
    const ids = nodes.map(n => n.id);
    setSelectedIds(current => current.length === ids.length && current.every((id, i) => id === ids[i]) ? current : ids);
  }, []);
  const onConnect = useCallback(connection => {
    if (connection.source === connection.target) return;
    if (boardRef.current.edges.some(e => e.source === connection.source && e.target === connection.target)) { notify('这两个内容已有关联，可以点击连线修改关系。'); return; }
    const e = { ...connection, id: uid('edge'), label: '关联' };
    mutate(b => ({ ...b, edges: [...b.edges, e] })); setSelectedEdge(e.id); setDrawer('details');
  }, [mutate, notify]);
  const onMoveEnd = useCallback((event, viewport) => {
    setZoom(viewport.zoom);
    if (editingBlocked()) return;
    const before = boardRef.current.viewport;
    if (Math.abs(before.x - viewport.x) + Math.abs(before.y - viewport.y) > .5 || Math.abs(before.zoom - viewport.zoom) > .001) mutate(b => ({ ...b, viewport }), false);
  }, [mutate, editingBlocked]);

  const openFreshBoard = useCallback(async (next, saveCurrent = true) => {
    if (workflowRef.current || actionRunnerRef.current.pending || loadingRef.current) { notify('请先完成正在进行的画布操作。'); return false; }
    workflowRef.current = true; setWorkflow('正在新建画布'); clearTimeout(saveTimerRef.current);
    try {
      if (saveCurrent && !(await flushRef.current())) { notify('当前编辑尚未保存，请先重试或另存副本。'); return false; }
      activate(next, true); upsertActive(next); setDrawer(null);
      await flushRef.current();
      return true;
    } finally { workflowRef.current = false; setWorkflow(''); }
  }, [activate, upsertActive, notify]);
  const newBoard = useCallback(async (demo = false) => {
    const next = demo ? demoBoard() : emptyBoard(uid('board'), '新的研究');
    if (demo && canvasRef.current) {
      const rect = canvasRef.current.getBoundingClientRect();
      const bounds = nodeBounds(next.nodes);
      const level = Math.max(.15, Math.min(.95, (rect.width - 180) / bounds.width, (rect.height - 230) / bounds.height));
      next.viewport = { x: (rect.width - bounds.width * level) / 2 - bounds.x * level, y: 85 - bounds.y * level, zoom: level };
    }
    const opened = await openFreshBoard(next);
    if (demo && opened) notify('已打开独立演示画布，内容为虚构，可自由编辑。');
  }, [openFreshBoard, notify]);
  const saveCopy = useCallback(async () => {
    const next = { ...cleanBoard(boardRef.current), id: uid('board'), title: `${boardRef.current.title} · 副本`, revision: 0, updatedAt: '' };
    if (await openFreshBoard(next, false)) notify('已保留你的编辑并打开独立副本。');
  }, [openFreshBoard, notify]);
  const acceptCandidate = useCallback(candidate => {
    if (candidate.boardId && candidate.boardId !== boardRef.current.id) { notify('请先打开这条候选所属的画布。'); return; }
    if (editingBlocked()) { notify('正在同步画布状态，请稍后收录。'); return; }
    if (isCandidateAccepted(boardRef.current, candidate)) { notify('这条候选已经收录，画布中的改写会继续保留。'); return; }
    setReadingFocus(false);
    const next = addCandidate(boardRef.current, candidate, boardRef.current.nodes.some(n => n.selected) ? undefined : centerPosition());
    mutate(() => next); setCandidates(items => items.filter(c => c.id !== candidate.id || c.boardId !== candidate.boardId));
    const added = next.nodes[next.nodes.length - 1]; setSelectedIds([added.id]);
    notify('已放入画布。双击可以修改，拖动可自由摆放。');
  }, [mutate, centerPosition, notify, editingBlocked]);

  const applyGraph = useCallback((targetId, graph, { automatic = false, focusSectionId = '' } = {}) => {
    if (targetId !== boardRef.current.id) {
      notify('逻辑图已生成，回到原画布即可放入。');
      return false;
    }
    if (editingBlocked()) { notify('逻辑图已保留在对话中，画布同步完成后即可放入。'); return false; }
    const key = JSON.stringify([targetId, graph?.id]);
    if (automatic && appliedGraphRequests.current.has(key)) return true;
    try {
      const rect = canvasRef.current?.getBoundingClientRect();
      const result = appendLogicGraph(boardRef.current, graph, centerPosition(), { direction: 'auto', viewport: { width: rect?.width || 1000, height: rect?.height || 720 } });
      if (!result.present) { notify('这轮材料尚不足以形成逻辑图，可以补充讨论后再生成。'); return false; }
      const sectionId = focusSectionId || (automatic ? graph.sections?.[0]?.id : '');
      const section = graph.sections?.find(item => item.id === sectionId);
      setGraphView(section ? 'canvas' : 'auto');
      const sectionNodes = section ? result.board.nodes.filter(node => node.data.sourceGraphId === graph.id && node.data.sourceGraphSectionId === section.id) : [];
      const selectedId = sectionNodes.find(node => node.data.kind === 'frame')?.id || sectionNodes[0]?.id || result.frameId || result.nodeIds[0];
      if (result.added) mutate(() => ({ ...result.board, nodes: result.board.nodes.map(node => ({ ...node, selected: node.id === selectedId })) }));
      else update(current => ({ ...current, nodes: current.nodes.map(node => ({ ...node, selected: node.id === selectedId })) }));
      appliedGraphRequests.current.add(key);
      setReadingFocus(false);
      setSelectedIds([selectedId]); setSelectedEdge(null); setDrawer(null);
      if (canvasRef.current && canvasRef.current.clientWidth < 1000) setSidebarOpen(false);
      if (window.matchMedia('(max-width: 1120px)').matches) setChatOpen(false);
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (boardRef.current.id !== targetId) return;
        const current = graphPresence(boardRef.current, graph);
        const focused = section ? boardRef.current.nodes.filter(node => node.data.sourceGraphId === graph.id && node.data.sourceGraphSectionId === section.id) : [];
        if (current.present) focusGraphNodes(focused.length ? focused.map(node => node.id) : current.nodeIds, Boolean(section));
      }));
      notify(result.added ? `已生成 ${graph.nodes.length} 个关键点、${graph.edges.length} 条关系${graph.sections?.length ? `，分为 ${graph.sections.length} 段，可在对话中逐段查看` : ''}。⌘Z 撤销整张图。` : sectionNodes.length ? `正在查看：${section.title}` : '已定位到这张逻辑图，保留了你的编辑。');
      return true;
    } catch (error) { notify(error.message || '逻辑图暂未放入，已有画布内容仍在。'); return false; }
  }, [centerPosition, editingBlocked, mutate, notify, update, focusGraphNodes]);

  const research = useCallback(async (text, mode = 'discuss') => {
    const message = (text ?? prompt).trim();
    if (!message || sending || !canResearch(boardRef.current.id)) return;
    setChatOpen(true);
    setChatRequest({ id: uid('question'), boardId: boardRef.current.id, text: message, mode });
    setPrompt('');
  }, [prompt, sending, canResearch]);

  const exportBoard = async () => {
    try {
      await exportResearchFile(`knowhow-${boardRef.current.id}.json`, JSON.stringify({ format: 'guanshi-knowhow-v2', board: cleanBoard(boardRef.current) }, null, 2));
      notify('已导出画布内容、位置与关联。');
    } catch (error) { notify(error.message || '当前环境未能导出，请重试。'); }
  };
  const importBoard = async event => {
    const file = event.target.files?.[0]; event.target.value = '';
    if (!file) return;
    if (file.size > 5 * 1024 * 1024) { notify('请选择小于 5 MB 的画布 JSON。'); return; }
    try { const imported = validateImport(JSON.parse(await file.text())); if (await openFreshBoard(imported)) { if (window.innerWidth <= 1120) setSidebarOpen(false); notify('已导入为一张新画布。'); } }
    catch (error) { notify(error.message || '导入失败，请检查文件格式。'); }
  };

  const nodeActions = useMemo(() => {
    const byId = new Map(board.nodes.map(node => [node.id, node]));
    const directions = new Map(board.nodes.map(node => [node.id, graphDirection(node, byId)]));
    const leadNodes = new Set();
    for (const root of graphRoots) {
      const overview = graphOverviewModel(board, root.id);
      if (overview?.lead) leadNodes.add(overview.lead.id);
      for (const section of overview?.sections || []) if (section.lead) leadNodes.add(section.lead.id);
    }
    return { editId, setEditId, editText, inspect, beginGesture: pushHistory, directions, leadNodes };
  }, [board.nodes, graphRoots, editId, editText, inspect, pushHistory]);
  const filtered = useMemo(() => board.nodes.filter(n => n.data.text?.toLowerCase().includes(query.toLowerCase()) || n.data.detail?.toLowerCase().includes(query.toLowerCase()) || n.data.sourceTitle?.toLowerCase().includes(query.toLowerCase())).slice(0, 12), [board.nodes, query]);
  const hasSelection = chosen.length > 0;
  const currentCandidates = candidates.filter(c => c.boardId === board.id && !isCandidateAccepted(board, c));
  const displayedBoards = boardList.map(item => item.id === board.id ? { ...item, title: board.title, nodeCount: board.nodes.length } : item);
  const managementLocked = Boolean(workflow || managementPending);

  return <div className={`studio ${showOverview ? 'is-graph-overview' : ''} ${drawer ? 'has-drawer' : ''} ${chatOpen ? 'has-conversation' : ''} ${sidebarOpen ? 'has-board-sidebar' : 'has-board-rail'}`}>
    <div className="topbar" role="group" aria-label="当前画布">
      <IconButton className="compact-boards" label={sidebarOpen ? '关闭画布列表' : '展开画布管理'} aria-expanded={sidebarOpen} aria-controls="board-manager" onClick={() => { setReadingFocus(false); setSidebarOpen(v => !v); }}><FolderOpen size={19} /></IconButton>
      <div className="board-switcher" data-board-manager>
        <button ref={boardMenuTrigger} className={`board-title-button ${boardMenu ? 'active' : ''}`} aria-expanded={boardMenu} aria-controls="board-options" disabled={managementLocked || loading} onClick={() => setBoardMenu(v => !v)}><span>{board.title}</span><ChevronDown size={14} /></button>
        {boardMenu && <div ref={boardMenuRef} id="board-options" className="board-popover" data-dismissible-layer role="dialog" aria-label="画布选项"><div className="board-popover-heading"><span>画布选项</span><IconButton label="关闭画布菜单" onClick={() => setBoardMenu(false)}><X size={14} /></IconButton></div><input className="board-rename" maxLength={240} aria-label="画布标题" key={board.id} defaultValue={board.title} placeholder="为这次研究命名" onFocus={pushHistory} onChange={e => { const title = e.target.value.trim(); if (title && title !== boardRef.current.title) mutate(b => ({ ...b, title }), false); }} onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur(); }} />
          <textarea className="board-question" maxLength={4000} aria-label="这次研究要回答什么？" key={`${board.id}-question`} defaultValue={board.question} placeholder="这次研究要回答什么？" rows={2} onFocus={pushHistory} onChange={e => { const question = e.target.value; if (question !== boardRef.current.question) mutate(b => ({ ...b, question }), false); }} />
        </div>}
      </div>
      <button className="save-state" disabled={saveStatus !== 'error'} data-status={saveStatus} aria-label={saveStatus === 'saved' ? '已保存' : saveStatus === 'saving' ? '保存中' : saveStatus === 'conflict' ? '存在冲突' : saveStatus === 'error' ? '待重试' : '未保存'} onClick={() => { if (saveStatus === 'error') flushRef.current(); }} title={saveError || (saveStatus === 'saved' ? '画布自动保存在当前浏览器，可导出 JSON 备份' : '保存状态')}>
        {saveStatus === 'saving' ? <LoaderCircle size={14} className="spin" /> : ['error', 'conflict'].includes(saveStatus) ? <CloudOff size={14} /> : <HardDrive size={14} />}<span>{saveStatus === 'saved' ? '本机已保存' : saveStatus === 'saving' ? '保存中' : saveStatus === 'conflict' ? '存在冲突' : saveStatus === 'error' ? '待重试' : '未保存'}</span></button>
      <div className="topbar-actions">
        {!chatOpen && <IconButton label="展开研究对话" className="open-research" aria-controls="research-panel" onClick={() => { setSidebarOpen(v => window.innerWidth > 1120 && v); setDrawer(null); setChatOpen(true); }}><MessageSquare size={17} /><span>AI 研究</span></IconButton>}
        <IconButton label="搜索画布 · ⌘K" onClick={() => { setReadingFocus(false); if (window.innerWidth <= 1120) { setChatOpen(false); setSidebarOpen(false); } setSearchOpen(true); }}><Search size={17} /><span>查找卡片</span></IconButton>
        <button className={`drawer-toggle ${drawer ? 'active' : ''}`} aria-expanded={Boolean(drawer)} aria-label={currentCandidates.length ? `待收录 ${currentCandidates.length}` : '研究细节'} title={currentCandidates.length ? '待收录内容' : '研究细节'} onClick={() => {
          setReadingFocus(false);
          if (window.innerWidth <= 1120) { setChatOpen(false); setSidebarOpen(false); }
          setDrawer(drawer ? null : currentCandidates.length ? 'candidates' : 'details');
        }}><PanelRight size={17} /><span>{currentCandidates.length ? `待收录 ${currentCandidates.length}` : '详情'}</span>{currentCandidates.length > 0 && <b>{currentCandidates.length}</b>}</button>
        <WorkspaceOptions onResetLayout={() => { setReadingFocus(false); setSidebarOpen(window.matchMedia('(min-width: 1121px)').matches); setChatOpen(window.matchMedia('(min-width: 1121px)').matches); layoutRef.current?.reset(); }} onUsage={() => setUsageOpen(true)} onExport={exportBoard} onFullscreen={() => requestFullscreen().catch(() => notify('当前环境暂不支持全屏，可在独立页面打开。'))} onHelp={() => setHelpOpen(true)} onDemo={() => newBoard(true)} />
      </div>
    </div>

    <StudioLayout ref={layoutRef} sidebarOpen={sidebarOpen} chatOpen={chatOpen} readingFocus={readingFocus && chatOpen}
    sidebar={<BoardSidebar open={sidebarOpen} onToggle={setSidebarOpen} boards={displayedBoards} trash={trashList} currentId={board.id} loading={directoryLoading} busy={Boolean(workflow) || loading} pending={managementPending} error={managementError} researchBoardId={researchBoardId} onSelect={loadBoard} onNew={newBoard} onManage={runManagement} onRetry={() => runManagement(null, null, null, true)} onRefresh={refreshDirectory} onImport={() => fileRef.current?.click()} onDismissError={() => setManagementError('')} />}
    research={<ResearchPanel open={chatOpen} board={board} chosen={chosen} externalRequest={chatRequest} blocked={managementLocked || loading} canResearch={canResearch} readingFocus={readingFocus} onToggleReading={() => setReadingFocus(value => !value)} onClose={() => { setReadingFocus(false); setChatOpen(false); }} onCandidates={stageCandidates} onAccept={acceptCandidate} onApplyGraph={applyGraph} onBusyChange={researchBusyChanged} onNotify={notify} />}>
    <main className="workspace" ref={canvasRef} inert={readingFocus} aria-hidden={readingFocus || undefined}>
      {incoming && !loading && <div className="material-preview" role="region" aria-label="待加入的材料">
        {incoming.error ? <span role="alert">{incoming.error}</span> : <>
          <div><a href={incoming.sourceUrl}>{incoming.claim}</a><small>{incoming.scope}</small></div>
          <button type="button" disabled={managementLocked || !!loadError || isCandidateAccepted(board,incoming)} onClick={()=>acceptCandidate(incoming)}>
            {isCandidateAccepted(board,incoming)?'已在此画布':'加入当前画布'}
          </button></>}
        <button type="button" aria-label="关闭材料" onClick={()=>{setIncoming(null);const u=new URL(location.href);u.searchParams.delete('cite');history.replaceState(history.state,'',u);}}><X size={16}/></button>
      </div>}
      {board.question && <div className="workspace-caption"><span className="workspace-subtitle">{board.question}</span></div>}
      {overviewGraph && !loading && <div className="graph-reading-toolbar" aria-label="逻辑图阅读方式">
        <DismissibleDetails className="graph-layout-picker">
          <summary aria-label="调整逻辑图布局"><LayoutGrid size={15} /><span>{({ auto: '自动布局', horizontal: '横向布局', vertical: '竖向布局' })[overviewGraph.data.layoutMode || 'auto']}</span><ChevronDown size={13} /></summary>
          <div>{[['auto', '自动选择'], ['horizontal', '横向展开'], ['vertical', '竖向展开']].map(([value, label]) => <button key={value} type="button" aria-pressed={(overviewGraph.data.layoutMode || 'auto') === value} onClick={event => { event.currentTarget.closest('details').open = false; changeGraphLayout(value); }}>{label}{(overviewGraph.data.layoutMode || 'auto') === value && <Check size={14} />}</button>)}</div>
        </DismissibleDetails>
        {!showOverview && <button type="button" className="overview-toggle" onClick={() => setGraphView('overview')}>判断总览</button>}
        {!showOverview && <button type="button" className={`relations-toggle ${showAllRelations ? 'active' : ''}`} aria-label="显示全部关系" aria-pressed={showAllRelations} title={showAllRelations ? '恢复按阅读焦点显示' : '同时显示全部关系与标签'} onClick={() => setShowAllRelations(value => !value)}><Link2 size={15} /><span>全部关系</span></button>}
      </div>}
      {showOverview && <GraphOverview model={overviewModel} graphs={graphRoots} onExit={() => setGraphView('canvas')} onSelectGraph={rootId => {
        const root = graphRoots.find(item => item.id === rootId);
        if (!root) return;
        update(current => ({ ...current, nodes: current.nodes.map(node => ({ ...node, selected: node.id === root.id })) }));
        setSelectedIds([root.id]); setSelectedEdge(null);
      }} onReadSection={readSection} onReadNode={id => { setGraphView('canvas'); inspect(id); requestAnimationFrame(() => focusGraphNodes([id], true, { detailsOpen: true })); }} onReadRelation={id => {
        const relation = boardRef.current.edges.find(item => item.id === id);
        if (!relation) return;
        const root = activeGraphFrame(boardRef.current, [relation.source]);
        setGraphView('canvas');
        update(current => ({ ...current, nodes: current.nodes.map(node => ({ ...node, selected: node.id === root?.id })) }));
        setSelectedIds(root ? [root.id] : []); setSelectedEdge(id); setDrawer('details');
        requestAnimationFrame(() => focusGraphNodes([relation.source], true, { detailsOpen: true }));
      }} />}
      <NodeActions.Provider value={nodeActions}>
        <ReactFlow key={board.id} aria-hidden={showOverview || undefined} inert={showOverview || undefined} nodes={board.nodes} edges={renderedEdges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} defaultEdgeOptions={defaultEdgeOptions} onNodesChange={onNodesChange} onEdgesChange={onEdgesChange} onConnect={onConnect} onSelectionChange={onSelectionChange} onNodeDragStart={pushHistory} onSelectionDragStart={pushHistory} onEdgeClick={(event, selected) => { event.stopPropagation(); setSelectedEdge(selected.id); setDrawer('details'); }} onNodeClick={(event, node) => { setSelectedEdge(null); if (zoom < .52 && node.data.kind !== 'frame') focusNode(node.id); }} onPaneClick={() => { setSelectedEdge(null); setInsertMenu(false); setBoardMenu(false); }} onPaneContextMenu={event => { event.preventDefault(); setInsertMenu(true); }} onInit={instance => { setFlow(instance); flowRef.current = instance; setZoom(boardRef.current.viewport.zoom); }} defaultViewport={board.viewport} onMoveEnd={onMoveEnd} onMove={(event, v) => setZoom(v.zoom)} minZoom={.15} maxZoom={2.5} selectionMode={SelectionMode.Partial} selectionOnDrag={tool === 'select' && !spacePressed} panOnDrag={tool === 'hand' || spacePressed ? [0, 1, 2] : [1, 2]} panOnScroll zoomOnScroll={false} zoomOnPinch zoomActivationKeyCode="Meta" selectionKeyCode="Shift" multiSelectionKeyCode={['Meta', 'Control', 'Shift']} deleteKeyCode={null} onlyRenderVisibleElements={false} proOptions={{ hideAttribution: true }} className={tool === 'hand' || spacePressed ? 'hand-mode' : ''}>
          <Background variant={BackgroundVariant.Dots} gap={24} size={.9} color="#d9dfe6" />
          {mapVisible && <MiniMap pannable zoomable nodeColor={node => node.data.kind === 'frame' ? '#e6eaf0' : '#b8c3d1'} maskColor="rgba(247,249,252,.65)" />}
        </ReactFlow>
      </NodeActions.Provider>

      {!loading && !loadError && board.nodes.length === 0 && <section className="empty-state"><h1>从一个想法开始</h1><p>搜索公司、产品或论文，把材料放到这里。</p><button className="empty-add-button" onClick={() => document.getElementById('site-query')?.focus()}><Search size={17} />找材料</button> <button className="empty-add-button" onClick={() => insertNode('insight')}><Plus size={17} />写下想法</button></section>}
      {loading && <div className="loading-overlay"><LoaderCircle className="spin" size={22} /><span>正在打开研究空间</span></div>}
      {managementLocked && <div className="board-management-lock" role="status">{workflow ? <><LoaderCircle size={20} className="spin" /><span>{workflow}</span></> : <><CloudOff size={20} /><span>上次画布操作的结果待确认</span><button onClick={() => runManagement(null, null, null, true)}>重试并确认结果</button></>}</div>}
      {loadError && <div className="error-panel"><CloudOff size={26} /><h2>画布暂时未能打开</h2><p>{loadError}</p><button className="primary-button" onClick={() => loadBoard(requestedBoardRef.current, true)}>重新连接</button></div>}

      <nav className="tool-dock" aria-label="画布工具"><IconButton label="选择与框选 · V" aria-pressed={tool === 'select'} className={tool === 'select' ? 'active' : ''} onClick={() => setTool('select')}><MousePointer2 size={19} /></IconButton><IconButton label="拖动画布 · H / 按住空格" aria-pressed={tool === 'hand'} className={tool === 'hand' ? 'active' : ''} onClick={() => setTool('hand')}><Hand size={19} /></IconButton><span className="dock-divider" /><IconButton ref={insertMenuTrigger} label="添加内容" aria-expanded={insertMenu} aria-controls="insert-options" className={`add-tool ${insertMenu ? 'active' : ''}`} onClick={() => setInsertMenu(v => !v)}><Plus size={21} /></IconButton><span className="dock-divider" /><IconButton label="撤销 · ⌘Z" disabled={!pastRef.current.length} onClick={undo}><Undo2 size={18} /></IconButton><IconButton label="重做 · ⇧⌘Z" disabled={!futureRef.current.length} onClick={redo}><Redo2 size={18} /></IconButton></nav>

      {insertMenu && <div ref={insertMenuRef} id="insert-options" className="insert-popover" data-dismissible-layer role="group" aria-label="添加内容类型">{Object.entries(KINDS).map(([kind, spec]) => { const Icon = kindIcons[kind]; return <button key={kind} onClick={() => insertNode(kind)}><span className={`insert-icon kind-${kind}`}><Icon size={17} /></span><span><strong>{spec.label}</strong></span></button>; })}</div>}

      {(saveStatus === 'error' || saveStatus === 'conflict') && <div className="save-banner"><CloudOff size={16} /><span>{saveError}</span><button onClick={saveStatus === 'conflict' ? saveCopy : () => flushRef.current()}>{saveStatus === 'conflict' ? '另存为副本' : '重试保存'}</button>{saveStatus === 'error' && <button onClick={exportBoard}>导出备份</button>}</div>}
      {recovery && <div className="save-banner recovery-banner"><RotateCcw size={16} /><span>找到尚未同步的编辑，可恢复为独立副本。</span><button onClick={() => openFreshBoard({ ...recovery, id: uid('board'), title: `${recovery.title} · 恢复`, revision: 0, updatedAt: '' })}>恢复副本</button><IconButton label="稍后处理" onClick={() => setRecovery(null)}><X size={14} /></IconButton></div>}

      <div className="viewport-controls"><IconButton label="缩小" onClick={() => flow?.zoomOut({ duration: 200 })}><Minus size={16} /></IconButton><button className="zoom-value" title="恢复到 100%" onClick={() => flow?.zoomTo(1, { duration: 250 })}>{Math.round(zoom * 100)}%</button><IconButton label="放大" onClick={() => flow?.zoomIn({ duration: 200 })}><Plus size={16} /></IconButton><span /><IconButton label="查看全部 · F" onClick={() => { setGraphView('auto'); flow?.fitView({ padding: '12%', duration: 400, maxZoom: 1.1 }); }}><Scan size={17} /></IconButton><IconButton label="切换小地图" className={mapVisible ? 'active' : ''} onClick={() => setMapVisible(v => !v)}><Layers3 size={16} /></IconButton></div>

      {!loading && !loadError && <div className={`research-composer ${hasSelection ? 'with-selection' : ''}`}>
        {hasSelection && <div className="selection-bar"><span className="selection-count"><span />已选 {chosen.length} 项</span><div className="selection-tools"><IconButton label="查看依据与备注" onClick={() => setDrawer('details')}><FileText size={15} /></IconButton><IconButton label="复制所选 · ⌘D" onClick={duplicateSelection}><Copy size={15} /></IconButton><IconButton label="成组 · ⌘G" onClick={groupSelection}><Group size={16} /></IconButton><IconButton label="解除分组 · ⇧⌘G" onClick={ungroupSelection}><Ungroup size={16} /></IconButton><IconButton label="仅整理选区" disabled={chosen.length < 2} onClick={arrange}><LayoutGrid size={15} /></IconButton><IconButton label="删除所选" className="danger-button" onClick={deleteSelection}><Trash2 size={15} /></IconButton></div></div>}
        <form onSubmit={e => { e.preventDefault(); research(); }}><span className="composer-symbol"><Sparkles size={17} strokeWidth={1.6} /></span><input aria-label="围绕所选内容继续研究" value={prompt} onChange={e => setPrompt(e.target.value)} placeholder={hasSelection ? '围绕所选内容，继续推敲…' : '写下一个问题，在这里继续研究…'} /><button className="send-button" disabled={!prompt.trim() || sending} title={'开始研究对话'} aria-label="发送研究问题">{sending ? <LoaderCircle size={17} className="spin" /> : <ArrowUp size={18} />}</button></form>
      </div>}

      {drawer && <aside className="research-drawer"><div className="drawer-header"><div className="drawer-tabs"><button className={drawer === 'details' ? 'active' : ''} onClick={() => setDrawer('details')}>研究细节</button><button className={drawer === 'candidates' ? 'active' : ''} onClick={() => setDrawer('candidates')}>待收录{currentCandidates.length > 0 && <span>{currentCandidates.length}</span>}</button></div><IconButton label="收起侧栏" onClick={() => setDrawer(null)}><X size={17} /></IconButton></div>
        <div className="drawer-body">
          {drawer === 'candidates' ? <>{currentCandidates.length ? <div className="candidate-list">{currentCandidates.map(candidate => <article className="candidate-card" key={candidate.id}><span className="candidate-label">候选 · {KINDS[candidate.kind]?.label || '判断'}</span><h3>{candidate.claim}</h3>{candidate.evidence && <p>{candidate.evidence}</p>}<SourceList sources={contentSources(candidate)} compact onError={notify} /><div><button onClick={() => setCandidates(items => items.filter(c => c.id !== candidate.id || c.boardId !== candidate.boardId))}>略过</button><button className="accept-candidate" onClick={() => acceptCandidate(candidate)}>放入画布<Plus size={14} /></button></div></article>)}</div> : <div className="drawer-empty"><h3>暂无待收录内容</h3><button className="secondary-button" onClick={() => research('请从当前画布的研究对话和选中内容中，提炼值得长期保留的核心判断或方法，保留依据和适用条件。没有值得保留的内容时，不必提出候选。', 'extract')}>{'提炼这次讨论'}<ArrowUpRight size={14} /></button></div>}</> : edge ? <div className="edge-details"><div className="relation-endpoints"><p>{board.nodes.find(node => node.id === edge.source)?.data.text || "起点已移除"}</p><span>{edge.data?.mechanism || edge.label || "关联"}</span><p>{board.nodes.find(node => node.id === edge.target)?.data.text || "终点已移除"}</p></div><section className="logic-relation-basis" hidden={!edge.data?.sourceGraphId}><strong>{edge.data?.basis === 'inferred' ? 'AI 推论 · 仍待核验' : '材料明确表达的关系'}</strong><p>{edge.data?.reason || '未附关系说明，可结合节点依据继续核验。'}</p></section>{edge.data?.sourceGraphId && <DetailField onBegin={pushHistory} label="具体机制" single value={edge.data.mechanism || ''} placeholder="例如：客户入口降低独立产品获客空间" onChange={value => mutate(b => ({ ...b, edges: b.edges.map(e => { if (e.id !== edge.id) return e; const { mechanism, ...data } = e.data; return { ...e, data: value.trim() ? { ...data, mechanism: value } : data }; }) }), false)} />}<DetailField onBegin={pushHistory} label="关系类型" single value={edge.label || ''} placeholder="例如：支持、反证、前提" onChange={value => mutate(b => ({ ...b, edges: b.edges.map(e => e.id === edge.id ? { ...e, label: value } : e) }), false)} /><div className="relation-presets">{['关联', '支持', '反证', '前提', '启发'].map(label => <button key={label} className={edge.label === label ? 'active' : ''} onClick={() => mutate(b => ({ ...b, edges: b.edges.map(e => e.id === edge.id ? { ...e, label } : e) }))}>{label}</button>)}</div><button className="text-button danger-text" onClick={() => { mutate(b => ({ ...b, edges: b.edges.filter(e => e.id !== edge.id) })); setSelectedEdge(null); }}><Trash2 size={14} />删除这条关系</button></div> : selectedNode ? <div className="node-details" key={selectedNode.id}>{readingIndex >= 0 && <nav className="node-reading-nav" aria-label="逐条阅读"><button type="button" disabled={readingIndex === 0} onClick={() => { const next = readingCards[readingIndex - 1]; inspect(next.id); focusGraphNodes([next.id]); }}>上一条</button><span>{readingIndex + 1} / {readingCards.length}</span><button type="button" disabled={readingIndex === readingCards.length - 1} onClick={() => { const next = readingCards[readingIndex + 1]; inspect(next.id); focusGraphNodes([next.id]); }}>下一条</button></nav>}<div className="detail-kind-row"><span>类型</span><select aria-label="内容类型" value={selectedNode.data.kind} onChange={e => { if (selectedNode.data.kind !== 'frame') editData(selectedNode.id, 'kind', e.target.value); }} disabled={selectedNode.data.kind === 'frame'}>{Object.entries(KINDS).filter(([kind]) => kind !== 'frame' || selectedNode.data.kind === 'frame').map(([kind, value]) => <option key={kind} value={kind}>{value.label}</option>)}</select></div><DetailField onBegin={pushHistory} label={selectedNode.data.sourceGraphId && selectedNode.data.kind !== 'frame' ? "卡片短句" : "内容"} value={selectedNode.data.text} placeholder={KINDS[selectedNode.data.kind]?.placeholder} onChange={value => editText(selectedNode.id, value, false)} />{selectedNode.data.sourceGraphId && selectedNode.data.kind !== 'frame' && <DetailField onBegin={pushHistory} label="完整说明" value={selectedNode.data.detail || ''} placeholder="精简卡片后，原来的完整内容保留在这里" onChange={value => editData(selectedNode.id, 'detail', value, false)} />}<div className="detail-divider" /><DetailField onBegin={pushHistory} label="原文与依据" value={selectedNode.data.evidence} placeholder="原文或支持材料" onChange={value => editData(selectedNode.id, 'evidence', value, false)} /><DetailField onBegin={pushHistory} label="适用范围 / 待验证条件" value={selectedNode.data.scope} placeholder="成立条件与待验证之处" onChange={value => editData(selectedNode.id, 'scope', value, false)} /><DetailField onBegin={pushHistory} label="来源名称" value={selectedNode.data.sourceTitle} single placeholder="例如：研究访谈 · 第 2 节" onChange={value => editData(selectedNode.id, 'sourceTitle', value, false)} /><DetailField onBegin={pushHistory} label="来源链接" value={selectedNode.data.sourceUrl} single placeholder="https://…" onChange={value => editData(selectedNode.id, 'sourceUrl', value, false)} /><SourceList sources={contentSources(selectedNode.data)} onError={notify} /><button className="secondary-button" onClick={() => research('围绕我选中的内容，指出最值得继续验证的一个问题，并区分已有依据与推断。')}>围绕它继续研究<ArrowUpRight size={14} /></button></div> : <div className="drawer-empty detail-empty"><h2>{chosen.length > 1 ? `已选中 ${chosen.length} 项` : '选择一条内容'}</h2><p>{chosen.length > 1 ? '单独选择一条内容，查看依据。' : '在这里查看与编辑来源、依据和适用条件。'}</p></div>}
        </div>
      </aside>}
    </main>
    </StudioLayout>

    {toast && <div className={`toast ${deletedNotice ? 'above-delete-notice' : ''}`} role="status"><Check size={15} />{toast}</div>}
    {deletedNotice && <div className="toast board-delete-notice" role="status" data-board-manager><Trash2 size={15} /><span>「{deletedNotice.title}」已移到最近删除</span><button disabled={managementLocked} onClick={() => runManagement(deletedNotice.id, 'restore')}>撤销删除</button><button className="delete-notice-close" aria-label="收起删除提示" onClick={() => setDeletedNotice(null)}><X size={14} /></button></div>}
    {<UsagePanel open={usageOpen} onClose={() => setUsageOpen(false)} />}
    {searchOpen && <div className="modal-scrim"><section ref={searchRef} className="search-modal" data-dismissible-layer role="dialog" aria-modal="true" aria-label="搜索画布" tabIndex={-1}><div className="search-input"><Search size={19} /><input aria-label="搜索当前画布内容" value={query} onChange={e => setQuery(e.target.value)} placeholder="在这张画布中寻找…" /><kbd>Esc</kbd><IconButton label="关闭搜索" onClick={() => setSearchOpen(false)}><X size={17} /></IconButton></div><div className="search-results">{filtered.length ? filtered.map(node => { const Icon = kindIcons[node.data.kind] || StickyNote; return <button key={node.id} onClick={() => { setSearchOpen(false); focusNode(node.id); }}><Icon size={17} /><span>{node.data.text || KINDS[node.data.kind]?.placeholder}</span><ArrowUpRight size={15} /></button>; }) : <p>没有找到匹配的内容。</p>}</div></section></div>}
    {helpOpen && <div ref={helpRef} className="help-popover" data-dismissible-layer role="dialog" aria-label="操作提示"><div><strong>操作提示</strong><IconButton label="关闭提示" onClick={() => setHelpOpen(false)}><X size={14} /></IconButton></div><dl><dt>调整分栏</dt><dd>拖动分隔线 / 双击恢复</dd><dt>专注阅读</dt><dd>研究区右上角 / Esc 返回</dd><dt>平移画布</dt><dd>触控板 / 空格＋拖动</dd><dt>缩放</dt><dd>双指捏合 / ⌘＋滚轮</dd><dt>选择多个内容</dt><dd>空白处框选 / ⇧＋单击</dd><dt>编辑内容</dt><dd>双击节点</dd><dt>添加判断 / 笔记 / 问题</dt><dd>T / N / Q</dd><dt>成组 / 解组</dt><dd>⌘G / ⇧⌘G</dd><dt>复制 / 撤销</dt><dd>⌘D / ⌘Z</dd><dt>查看全部 / 搜索</dt><dd>F / ⌘K</dd><dt>虚线关系</dt><dd>AI 归纳的推论，点击查看依据</dd></dl><p>选中节点后拖动边角可调整大小。所有整理操作都可以撤销。</p></div>}
    <input type="file" accept="application/json,.json" ref={fileRef} hidden onChange={importBoard} />
  </div>;
}

export default function App() { return <ReactFlowProvider><Studio /></ReactFlowProvider>; }
