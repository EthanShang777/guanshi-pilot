import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronLeft, FileText, FolderOpen, LoaderCircle, MoreHorizontal, Pencil, Plus, RotateCcw, Search, Trash2, Upload, X } from 'lucide-react';
import { useDismissibleLayer } from './useDismissibleLayer.js';

const dateLabel = value => {
  if (!value) return '刚刚创建';
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return '';
  const minutes = Math.max(0, (Date.now() - date.getTime()) / 60000);
  if (minutes < 1) return '刚刚';
  if (minutes < 60) return `${Math.floor(minutes)} 分钟前`;
  if (minutes < 1440) return `${Math.floor(minutes / 60)} 小时前`;
  return date.toLocaleDateString('zh-CN', { month: 'numeric', day: 'numeric' });
};

export default function BoardSidebar({ open, onToggle, boards, trash, currentId, loading, busy, pending, error, researchBoardId, onSelect, onNew, onManage, onRetry, onRefresh, onImport, onDismissError }) {
  const [view, setView] = useState('active');
  const [query, setQuery] = useState('');
  const [menuId, setMenuId] = useState(null);
  const [renameId, setRenameId] = useState(null);
  const [renameTitle, setRenameTitle] = useState('');
  const rootRef = useRef(null);
  const menuRef = useRef(null);
  const renameRef = useRef(null);
  const menuTriggers = useRef(new Map());
  const menuTriggerRef = useRef(null);
  menuTriggerRef.current = menuTriggers.current.get(menuId) || null;
  const visible = useMemo(() => (view === 'trash' ? trash : boards).filter(item => item.title?.toLocaleLowerCase().includes(query.trim().toLocaleLowerCase())), [boards, trash, view, query]);
  const locked = busy || Boolean(pending);

  useDismissibleLayer({ open: Boolean(open && menuId), contentRef: menuRef, triggerRef: menuTriggerRef, onDismiss: () => setMenuId(null), autoFocus: true });
  useEffect(() => { if (renameId) { renameRef.current?.focus(); renameRef.current?.select(); } }, [renameId]);
  useEffect(() => { if (!open) { setMenuId(null); setRenameId(null); } }, [open]);
  useEffect(() => { if (view === 'active') rootRef.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: 'nearest' }); }, [currentId, view]);

  const chooseView = next => { setView(next); setMenuId(null); setRenameId(null); onRefresh(next); };
  const navigateMenu = event => {
    const buttons = [...event.currentTarget.querySelectorAll('button:not(:disabled)')];
    const index = buttons.indexOf(document.activeElement);
    const step = event.key === 'ArrowDown' ? 1 : event.key === 'ArrowUp' ? -1 : 0;
    if (step) { event.preventDefault(); buttons[(index + step + buttons.length) % buttons.length]?.focus(); }
    if (event.key === 'Home' || event.key === 'End') { event.preventDefault(); buttons[event.key === 'Home' ? 0 : buttons.length - 1]?.focus(); }
  };
  const commitRename = async event => {
    event.preventDefault();
    const title = renameTitle.trim();
    if (title && await onManage(renameId, 'rename', title)) setRenameId(null);
  };
  const select = id => { onSelect(id); if (window.matchMedia('(max-width: 1120px)').matches) onToggle(false); };

  return <>
    {open && <button className="board-sidebar-scrim" aria-label="收起画布管理" onClick={() => onToggle(false)} />}
    <aside id="board-manager" ref={rootRef} className={`board-sidebar ${open ? 'is-open' : 'is-collapsed'}`} aria-label="画布管理" data-board-manager onKeyDown={event => { event.stopPropagation(); if (event.key === 'Escape' && !menuId && !renameId) onToggle(false); }}>
      {!open && <div className="board-manager-rail"><button aria-label="展开画布管理" title="我的画布" onClick={() => onToggle(true)}><FolderOpen size={19} /></button><button aria-label="新建画布" title="新建画布" disabled={locked} onClick={() => onNew()}><Plus size={19} /></button><span /><button aria-label="查看最近删除" title="最近删除" onClick={() => { setView('trash'); onToggle(true); onRefresh('trash'); }}><Trash2 size={17} /></button></div>}
      {open && <div className="board-manager-panel">
        <div className="board-manager-header"><h2>我的画布</h2><button aria-label="收起画布管理" title="收起画布管理" onClick={() => onToggle(false)}><ChevronLeft size={17} /></button></div>
        <button className="board-new-button" aria-label="新建画布" disabled={locked} onClick={() => { setView('active'); setQuery(''); onNew(); if (window.matchMedia('(max-width: 1120px)').matches) onToggle(false); }}><Plus size={16} /><span>新建画布</span></button>
        <label className="board-manager-search"><Search size={14} /><input type="search" aria-label="搜索我的画布" placeholder="搜索画布" value={query} onChange={event => setQuery(event.target.value)} />{query && <button type="button" aria-label="清空画布搜索" onClick={() => setQuery('')}><X size={12} /></button>}</label>
        <div className="board-manager-tabs" role="tablist" aria-label="画布列表"><button role="tab" aria-label="全部画布" aria-selected={view === 'active'} className={view === 'active' ? 'active' : ''} onClick={() => chooseView('active')}>全部</button><button role="tab" aria-selected={view === 'trash'} className={view === 'trash' ? 'active' : ''} onClick={() => chooseView('trash')}>最近删除</button></div>
        {error && <div className="board-manager-error" role="alert"><span>{error}</span><div>{pending ? <button disabled={busy} onClick={onRetry}>{busy ? '正在确认…' : '重试并确认结果'}</button> : <button onClick={() => onRefresh(view)}>刷新列表</button>}{!pending && <button aria-label="收起提示" onClick={onDismissError}><X size={12} /></button>}</div></div>}
        {view === 'trash' && <p className="board-trash-explanation">删除的画布可恢复。</p>}
        <div className="board-manager-list" role="tabpanel" aria-label={view === 'trash' ? '最近删除的画布' : '全部画布'}>
          {loading && <div className="board-list-loading"><LoaderCircle size={14} className="spin" />正在读取画布</div>}
          {!loading && visible.length === 0 && <div className="board-list-empty">{query ? '没有找到画布' : view === 'trash' ? '暂无已删除画布' : '暂无画布'}</div>}
          {visible.map(item => <div key={item.id} data-board-row={item.id} className={`board-manager-row ${item.id === currentId && view === 'active' ? 'is-current' : ''} ${menuId === item.id ? 'has-menu' : ''}`}>
            {renameId === item.id ? <form className="board-inline-rename" onSubmit={commitRename}><input ref={renameRef} aria-label="新的画布名称" value={renameTitle} maxLength={240} disabled={busy} onChange={event => setRenameTitle(event.target.value)} onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setRenameId(null); menuTriggers.current.get(item.id)?.focus(); } }} /><div><button type="submit" disabled={locked || !renameTitle.trim()} aria-label="保存画布名称"><Check size={14} /></button><button type="button" aria-label="取消重命名" onClick={() => setRenameId(null)} disabled={busy}><X size={14} /></button></div></form> : <>
              <button className="board-row-main" disabled={locked || view === 'trash'} aria-current={item.id === currentId && view === 'active' ? 'page' : undefined} aria-label={`${item.title || '未命名画布'}，${item.nodeCount ?? 0} 个节点`} onClick={() => select(item.id)} title={`${item.title || '未命名画布'} · ${item.nodeCount ?? 0} 个节点 · ${view === 'trash' ? '删除于' : '更新于'} ${dateLabel(item.deletedAt || item.updatedAt)}`}><span className="board-row-symbol">{view === 'trash' ? <Trash2 size={15} /> : <FileText size={16} />}</span><span className="board-row-copy"><strong>{item.title || '未命名画布'}</strong></span></button>
              {view === 'trash' ? <button className="board-row-more board-row-restore" aria-label={`恢复 ${item.title}`} title="恢复画布" disabled={locked} onClick={() => onManage(item.id, 'restore')}><RotateCcw size={15} /></button> : <button ref={element => { if (element) menuTriggers.current.set(item.id, element); else menuTriggers.current.delete(item.id); }} className="board-row-more" aria-label={`管理 ${item.title}`} aria-haspopup="menu" aria-expanded={menuId === item.id} title="画布选项" disabled={locked} onClick={() => setMenuId(previous => previous === item.id ? null : item.id)} onKeyDown={event => { if (event.key === 'ArrowDown') { event.preventDefault(); setMenuId(item.id); } }}><MoreHorizontal size={17} /></button>}
            </>}
            {menuId === item.id && <div className="board-row-menu" ref={menuRef} role="menu" onKeyDown={navigateMenu}><button role="menuitem" onClick={() => { setRenameId(item.id); setRenameTitle(item.title || ''); setMenuId(null); }}><Pencil size={13} />重命名</button><button role="menuitem" className="board-trash-action" disabled={researchBoardId === item.id} title={researchBoardId === item.id ? '这张画布正在生成回复，请先完成或停止。' : '移到最近删除，随时可以恢复'} onClick={() => { setMenuId(null); onManage(item.id, 'trash'); }}><Trash2 size={13} />删除画布</button>{researchBoardId === item.id && <small>回复生成中，请先完成或停止。</small>}</div>}
          </div>)}
        </div>
        <div className="board-manager-footer"><button aria-label="导入画布" onClick={onImport} disabled={locked}><Upload size={14} />导入</button><button aria-label="刷新画布列表" title="刷新画布列表" disabled={loading} onClick={() => onRefresh(view)}><RotateCcw size={14} className={loading ? 'spin' : ''} /></button></div>
      </div>}
    </aside>
  </>;
}
