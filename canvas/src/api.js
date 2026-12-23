import { localRequest } from '../core/local.js';


async function request(path, options = {}) {
  const response = await localRequest(path, { credentials: 'same-origin', ...options, headers: { 'Content-Type': 'application/json', ...options.headers } });
  let data;
  try { data = await response.json(); }
  catch { if (response.ok) throw new Error('服务器响应未能确认，请重新连接以读取操作结果。'); data = {}; }
  if (!response.ok) {
    const error = new Error(data.error?.message || (response.status === 401 ? '登录后才能打开和保存私人画布。' : `画布操作失败（${response.status}），请重试。`));
    error.status = response.status;
    error.code = data.error?.code;
    error.board = data.board;
    error.currentBoard = data.board;
    error.deletedAt = data.deletedAt;
    throw error;
  }
  return data;
}

export const listBoards = (view = 'active') => request(`/api/boards?view=${encodeURIComponent(view)}`);
export const getBoard = (id = 'default') => request(`/api/boards/${encodeURIComponent(id)}`);
export const saveBoard = (board, expectedRevision, mutationId) => request(`/api/boards/${encodeURIComponent(board.id)}`, { method: 'PUT', body: JSON.stringify({ board, expectedRevision, mutationId }) });
export const manageBoard = payload => request(`/api/boards/${encodeURIComponent(payload.boardId)}/actions`, { method: 'POST', body: JSON.stringify(payload) });
