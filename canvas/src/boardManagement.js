export const managementStorageKey = 'guanshi.knowhow.pending-management';

export function boardSummary(board, deletedAt = null) {
  return { id: board.id, title: board.title, revision: Number(board.revision) || 0, updatedAt: board.updatedAt || '', nodeCount: board.nodes?.length ?? board.nodeCount ?? 0, deletedAt };
}

export function detachedDraft(board, newId) {
  return { ...structuredClone(board), id: newId, title: `${board.title || '研究画布'} · 未同步副本`, revision: 0, updatedAt: '' };
}

export function upsertBoard(items, summary) {
  const previous = items.find(item => item.id === summary.id);
  if (previous && previous.revision > summary.revision) return items;
  return [summary, ...items.filter(item => item.id !== summary.id)].sort((a, b) => Number(!b.revision) - Number(!a.revision) || (b.updatedAt || '').localeCompare(a.updatedAt || ''));
}

export function applyBoardManagement(lists, result) {
  const summary = boardSummary(result.board, result.deletedAt);
  const newest = [...lists.active, ...lists.trash].filter(item => item.id === summary.id).reduce((revision, item) => Math.max(revision, item.revision || 0), -1);
  if (newest > summary.revision) return lists;
  const active = lists.active.filter(item => item.id !== summary.id);
  const trash = lists.trash.filter(item => item.id !== summary.id);
  return result.deletedAt ? { active, trash: upsertBoard(trash, summary) } : { active: upsertBoard(active, summary), trash };
}

export function parsePendingManagement(value) {
  if (!value || !['rename', 'trash', 'restore'].includes(value.action) || typeof value.boardId !== 'string' || !value.boardId || typeof value.mutationId !== 'string' || !value.mutationId || !Number.isInteger(value.expectedRevision) || value.expectedRevision < 0) return null;
  if (value.action === 'rename' && (typeof value.title !== 'string' || !value.title.trim() || value.title.length > 240)) return null;
  return { boardId: value.boardId, action: value.action, expectedRevision: value.expectedRevision, mutationId: value.mutationId, ...(value.action === 'rename' ? { title: value.title } : {}) };
}

// Keep uncertain writes intact. A retry must use the same payload and mutation ID.
export function createBoardActionRunner({ request, onPending = () => {} }) {
  let pending = null;
  let running = false;
  const setPending = value => { pending = value; onPending(value); };
  return {
    get pending() { return pending; },
    get running() { return running; },
    restore(value) { if (!running) setPending(parsePendingManagement(value)); },
    async run(prepare, retry = false) {
      if (running) throw Object.assign(new Error('画布操作正在完成，请稍候。'), { code: 'MANAGEMENT_BUSY' });
      if (pending && !retry) throw Object.assign(new Error('上次操作的结果待确认，请先重试该操作。'), { code: 'MANAGEMENT_PENDING' });
      running = true;
      try {
        if (!pending) setPending(parsePendingManagement(await prepare()));
        if (!pending) throw Object.assign(new Error('画布操作参数不完整。'), { status: 400, code: 'INVALID_MANAGEMENT' });
        const result = await request(pending);
        if (!result?.board?.id || result.board.id !== pending.boardId || !Number.isInteger(result.board.revision) || !Object.hasOwn(result, 'deletedAt')) throw Object.assign(new Error('服务器结果未能确认，请重试以读取这次操作的结果。'), { code: 'UNKNOWN_MANAGEMENT_RESULT' });
        setPending(null);
        return result;
      } catch (error) {
        // A definite rejection is safe to release; a dropped response is not.
        if (error.status >= 400 && error.status < 500 && error.status !== 408) setPending(null);
        throw error;
      } finally { running = false; }
    },
  };
}
