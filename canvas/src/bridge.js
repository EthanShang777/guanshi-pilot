import { contentSources } from './researchSources.js';
import { localRequest } from '../core/local.js';

export function selectedContext(nodes = [], board) {
  const selected = new Set(nodes.map(node => node.id));
  if (board?.nodes) {
    // Selecting a research region also selects its contents for follow-up.
    let changed = true;
    while (changed) {
      changed = false;
      for (const node of board.nodes) if (node.parentId && selected.has(node.parentId) && !selected.has(node.id)) {
        selected.add(node.id); changed = true;
      }
    }
  }
  return (board?.nodes || nodes).filter(node => selected.has(node.id) && node.data?.kind !== 'frame').map(node => ({
    id: node.id, kind: node.data?.kind, text: node.data?.text || '',
    ...(node.data?.detail ? { detail: node.data.detail } : {}),
    ...(node.data?.evidence ? { evidence: node.data.evidence } : {}),
    ...(node.data?.sourceTitle ? { sourceTitle: node.data.sourceTitle } : {}),
    ...(node.data?.sourceUrl ? { sourceUrl: node.data.sourceUrl } : {}),
    ...(node.data?.scope ? { scope: node.data.scope } : {}),
    ...(contentSources(node.data).length ? { sources: contentSources(node.data) } : {}),
  }));
}

export async function requestFullscreen() {
  if (document.fullscreenElement) return document.exitFullscreen();
  return document.documentElement.requestFullscreen?.();
}

export async function openResearchSource(url) {
  const parsed = new URL(url);
  if (!['http:', 'https:'].includes(parsed.protocol) || parsed.username || parsed.password) throw new Error('请使用完整的 http 或 https 来源链接。');
  if (parsed.origin === location.origin && /^\/api\/research\/attachments\/[^/]+\/content$/.test(parsed.pathname)) {
    const response = await localRequest(parsed.pathname);
    if (!response.ok) throw Error('当前浏览器没有这份原件。');
    const href = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = href;
    link.download = decodeURIComponent(response.headers.get('Content-Disposition').split("''")[1]);
    link.click();
    setTimeout(() => URL.revokeObjectURL(href), 10000);
    return;
  }
  window.open(parsed.href, '_blank', 'noopener,noreferrer');
}

export async function exportResearchFile(filename, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const link = document.createElement('a');
  link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
