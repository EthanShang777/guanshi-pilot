import React from 'react';
import { AlertCircle, FileText, LoaderCircle, Paperclip, RefreshCw, X } from 'lucide-react';
import { openResearchSource } from './bridge.js';
import { fileSizeLabel, normalizeAttachments } from './researchAttachments.js';

const statusLabel = item => item.status === 'ready' ? '已保存' : item.status === 'queued' ? '排队上传' : item.status === 'recovering' ? '正在确认保存结果' : item.status === 'uploading' ? '正在上传' : item.uncertain ? '上传结果待确认' : '未完成';
const isPending = item => ['queued', 'uploading', 'recovering'].includes(item.status);

function FileName({ item, onError }) {
  if (item.status !== 'ready' || !item.url) return <span className="attachment-name" title={item.name}>{item.name}</span>;
  return <a className="attachment-name" href={item.url} target="_blank" rel="noopener noreferrer" title={`下载原件：${item.name} · ${fileSizeLabel(item.size)}`} onClick={event => { event.preventDefault(); openResearchSource(item.url).catch(error => onError?.(error.message || '原件暂时无法下载，请重试。')); }}>{item.name}</a>;
}

export default function AttachmentPanel({ libraryRef, bucket, limits, expanded, locked, onToggle, onSelect, onRemove, onRetry, onDismiss, onRefresh, onCloseNotice, onError }) {
  const selected = bucket.selectedIds.map(id => bucket.items.find(item => item.id === id)).filter(Boolean);
  return <section className="attachment-panel" aria-label="本轮研究材料" data-attachment-panel>
    {selected.length > 0 && <div className="attachment-selected">
      <div className="attachment-selected-caption" title={`${fileSizeLabel(selected.reduce((sum, item) => sum + item.size, 0))} / ${fileSizeLabel(limits.maxTotalBytes)}`}><span>已选 {selected.length} 份材料</span></div>
      {selected.map(item => <div className={`attachment-file status-${item.status}`} key={item.id}>
        <span className="attachment-file-icon">{isPending(item) ? <LoaderCircle size={15} className="spin" /> : item.status === 'error' ? <AlertCircle size={15} /> : <FileText size={16} />}</span>
        <div className="attachment-file-copy"><FileName item={item} onError={onError} />{item.status !== 'ready' && <span>{statusLabel(item)}</span>}{item.error && <small>{item.error}</small>}</div>
        {item.status === 'error' && !item.invalid && <button type="button" className="attachment-file-action" disabled={locked} aria-label={`重试上传 ${item.name}`} title="确认结果并重试" onClick={() => onRetry(item.id)}><RefreshCw size={13} /></button>}
        <button type="button" className="attachment-file-action" disabled={locked} aria-label={`移出本轮 ${item.name}`} title="移出本轮，已上传的材料仍会保留" onClick={() => onRemove(item.id)}><X size={13} /></button>
      </div>)}
    </div>}
    {bucket.notice && <div className="attachment-notice" role="status"><span>{bucket.notice}</span><button type="button" aria-label="收起材料提示" onClick={onCloseNotice}><X size={12} /></button></div>}
    {expanded && <div ref={libraryRef} id="research-material-library" className="attachment-library" data-dismissible-layer role="region" aria-label="这张画布的材料">
      <header><strong>材料</strong><button type="button" aria-label="收起材料列表" onClick={() => onToggle(false)}><X size={14} /></button></header>
      <div className="attachment-library-list">
        {bucket.loading && <p className="attachment-library-loading"><LoaderCircle size={13} className="spin" />正在读取材料列表</p>}
        {bucket.error && <div className="attachment-library-error" role="alert"><span>{bucket.error}</span><button type="button" disabled={bucket.loading} onClick={onRefresh}>重新载入</button></div>}
        {!bucket.loading && !bucket.error && !bucket.items.length && <p className="attachment-library-empty">点击回形针添加材料</p>}
        {bucket.items.map(item => <div className={`attachment-library-row status-${item.status}`} key={item.id}>
          <input type="checkbox" aria-label={`本轮使用 ${item.name}`} checked={bucket.selectedIds.includes(item.id)} disabled={locked || item.invalid} onChange={event => event.target.checked ? onSelect(item.id) : onRemove(item.id)} />
          <div className="attachment-library-copy"><FileName item={item} onError={onError} />{item.status !== 'ready' && <span>{isPending(item) ? <LoaderCircle size={12} className="spin" /> : <AlertCircle size={12} />}{statusLabel(item)}</span>}{item.error && <small>{item.error}</small>}</div>
          {item.status === 'error' && <div className="attachment-library-retry">{!item.invalid && <button type="button" disabled={locked} aria-label={`重试上传 ${item.name}`} title="确认结果并重试" onClick={() => onRetry(item.id)}><RefreshCw size={13} /></button>}<button type="button" disabled={locked} aria-label={`移除未完成的上传 ${item.name}`} title="移除这项未完成的上传" onClick={() => onDismiss(item.id)}><X size={12} /></button></div>}
        </div>)}
      </div>
      <footer><p title="支持 PDF、Word、PPT、TXT、Markdown 和 HTML。图表较多时建议使用 PDF。">勾选用于本轮</p><button type="button" disabled={bucket.loading} title="刷新材料列表" aria-label="刷新材料列表" onClick={onRefresh}><RefreshCw size={14} className={bucket.loading ? 'spin' : ''} /></button></footer>
    </div>}
  </section>;
}

export function TurnAttachments({ attachments, boardId, disabled, onReuse, onError }) {
  const items = normalizeAttachments(attachments, boardId);
  if (!items.length) return null;
  return <details className="turn-attachments"><summary><Paperclip size={14} />{items.length} 份材料</summary><div>{items.map(item => <span className="turn-attachment-chip" key={item.id}><FileText size={14} /><FileName item={item} onError={onError} /></span>)}</div><button type="button" disabled={disabled} onClick={() => onReuse(items)}><RefreshCw size={14} />再次使用</button></details>;
}
