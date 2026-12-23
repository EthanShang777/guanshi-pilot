import React, { useEffect, useRef } from 'react';

/** Readable projection only. It never changes canvas geometry or synthesizes a thesis. */
export default function GraphOverview({ model, graphs = [], onExit, onSelectGraph, onReadSection, onReadNode, onReadRelation }) {
  const panel = useRef(null);
  useEffect(() => { panel.current?.focus({ preventScroll: true }); }, [model.id]);
  return <section ref={panel} className="graph-overview-panel" aria-label="研究图总览" tabIndex={-1} onKeyDown={event => {
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onExit(); }
    else event.stopPropagation();
  }}>
    <header className="graph-overview-header">
      <div><p>研究总览 · {model.count} 个要点</p><h2>{model.title}</h2></div>
      <button type="button" className="graph-overview-return" onClick={onExit}>返回画布</button>
    </header>
    {graphs.length > 1 && <label className="graph-overview-picker"><span>当前逻辑图</span><select value={model.id} onChange={event => onSelectGraph(event.target.value)}>{graphs.map((graph, index) => <option key={graph.id} value={graph.id}>{graph.data.text || '未命名逻辑图'}{graphs.some(other => other.id !== graph.id && other.data.text === graph.data.text) ? ` · ${index + 1}` : ''}</option>)}</select></label>}
    {model.lead && <button type="button" className="graph-overview-thesis" onClick={() => onReadNode(model.lead.id)}><span>核心判断</span><strong>{model.lead.data.text}</strong></button>}
    <div className="graph-overview-grid">
      {model.sections.map(section => <article className="graph-overview-card" key={section.id}>
        <h3>{section.title}</h3>
        {section.lead ? <button type="button" className="graph-overview-proposition" onClick={() => onReadNode(section.lead.id)} aria-label={`阅读判断：${section.lead.data.text}`}><span>核心判断</span><p>{section.lead.data.text}</p></button> : <div className="graph-overview-original"><span>原有要点</span>{section.preview.length ? section.preview.map(node => <button type="button" key={node.id} onClick={() => onReadNode(node.id)}><p>{node.data.text || '未填写内容'}</p></button>) : <p>暂无要点</p>}</div>}
        <button type="button" className="graph-overview-read" onClick={() => onReadSection(section.id, section.nodeIds)} aria-label={`阅读分段：${section.title}`}><span>展开推导</span><span>{section.count} 个要点</span></button>
      </article>)}
    </div>
    {model.relations.length > 0 && <details className="graph-overview-relations">
      <summary>节点间的跨段关联 <span>{model.relations.length}</span></summary>
      <p>以下保留具体节点之间的关系。</p>
      <div>{model.relations.map(relation => <article className="graph-overview-relation" key={relation.id}>
        <button type="button" className="graph-overview-endpoint" onClick={() => onReadNode(relation.source.id)}>{relation.source.data.text}</button>
        <div className="graph-overview-connection"><span>{relation.mechanism || relation.type}</span><small>{relation.mechanism ? relation.type : ''}{relation.basis === 'inferred' ? ' · 推论' : ''}</small></div>
        <button type="button" className="graph-overview-endpoint" onClick={() => onReadNode(relation.target.id)}>{relation.target.data.text}</button>
        {relation.reason && <p>{relation.reason}</p>}
        <button type="button" className="graph-overview-relation-open" onClick={() => onReadRelation(relation.id)}>查看这条关系</button>
      </article>)}</div>
    </details>}
  </section>;
}
