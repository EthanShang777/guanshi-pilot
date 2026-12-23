import React from 'react';
import { ExternalLink, Link2 } from 'lucide-react';
import { normalizeSources } from './researchSources.js';
import { openResearchSource } from './bridge.js';

export default function SourceList({ sources, title = '参考来源', compact = false, numbered = false, onError }) {
  const items = normalizeSources(sources);
  if (!items.length) return null;
  const list = <ol>{items.map((source, index) => <li key={source.id}><a href={source.url} target="_blank" rel="noopener noreferrer" title={source.title || source.url} onClick={event => { event.preventDefault(); openResearchSource(source.url).catch(error => onError?.(error.message || '来源暂时无法打开。')); }}>{numbered && <span className="source-reference-number">[{index + 1}]</span>}<span>{source.title || new URL(source.url).hostname}<small>{new URL(source.url).hostname}</small></span><ExternalLink size={12} /></a></li>)}</ol>;
  return compact ? <details className="research-source-list is-compact"><summary><Link2 size={12} />{title}<span>{items.length}</span></summary>{list}</details> : <section className="research-source-list"><h3><Link2 size={13} />{title}<span>{items.length}</span></h3>{list}</section>;
}
