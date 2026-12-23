// Anchor to a paragraph or row, rather than a pixel in the whole document. Text
// above the reader can reflow substantially when the research pane gets wider.
const READING_BLOCKS = [
  '.conversation-user',
  '.conversation-answer > p',
  '.conversation-answer > h4',
  '.conversation-answer > pre',
  '.conversation-answer > blockquote',
  '.conversation-answer > .answer-list > li',
  '.conversation-answer .answer-table-wrap tr',
  '.conversation-candidate',
  '.conversation-graph-result',
  '.conversation-turn-sources',
  '.conversation-turn-actions',
  '.conversation-notice',
  '.conversation-setup',
].join(',');

const maxScrollTop = container => Math.max(0, container.scrollHeight - container.clientHeight);
const clampScrollTop = (container, value) => Math.max(0, Math.min(maxScrollTop(container), Number.isFinite(value) ? value : 0));

export function isResearchNearBottom(container, threshold = 100) {
  return maxScrollTop(container) - container.scrollTop < threshold;
}

export function captureResearchScrollAnchor(container) {
  if (!container?.clientWidth || !container.clientHeight) return null;
  const top = container.getBoundingClientRect().top + (container.clientTop || 0);
  for (const element of container.querySelectorAll(READING_BLOCKS)) {
    const rect = element.getBoundingClientRect();
    if (rect.height <= 0 || rect.bottom <= top + 1 || rect.top >= top + container.clientHeight) continue;
    const offset = rect.top - top;
    return {
      element,
      offset,
      // A paragraph may become shorter. Keep the same approximate place inside
      // it instead of retaining an offset that is now beyond its last line.
      progress: offset < 0 ? Math.min(1, -offset / rect.height) : null,
      scrollTop: container.scrollTop,
    };
  }
  return { element: null, scrollTop: container.scrollTop };
}

export function researchAnchorScrollTop(container, anchor) {
  if (!anchor) return clampScrollTop(container, container.scrollTop);
  if (!anchor.element || !container.contains(anchor.element)) return clampScrollTop(container, anchor.scrollTop);
  const rect = anchor.element.getBoundingClientRect();
  if (rect.height <= 0) return clampScrollTop(container, anchor.scrollTop);
  const top = container.getBoundingClientRect().top + (container.clientTop || 0);
  const offset = anchor.progress == null ? anchor.offset : -anchor.progress * rect.height;
  return clampScrollTop(container, container.scrollTop + rect.top - top - offset);
}
