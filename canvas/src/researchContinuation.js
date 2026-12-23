import { CONTINUATION_PROMPT, canContinueResearch } from '../shared/research-continuation.js';

export { CONTINUATION_PROMPT, canContinueResearch };

/** The server resolves saved source text and originals, never composer state. */
export function continuationRequest({ boardId, turn, requestId }) {
  if (typeof boardId !== 'string' || !boardId || turn?.boardId !== boardId
      || typeof turn.id !== 'string' || !turn.id || !canContinueResearch(turn)
      || typeof requestId !== 'string' || !requestId || requestId === turn.id) {
    throw new Error('请在原画布中选择一轮尚未写完的研究。');
  }
  return {
    boardId, requestId, prompt: CONTINUATION_PROMPT,
    mode: 'discuss', searchMode: 'off', continueFromTurnId: turn.id,
    context: { title: '', question: '', nodes: [] },
  };
}

/** Viewing an existing continuation must never create another paid request. */
export function continuationDecision({ boardId, turn, turns = [] }) {
  if (typeof boardId !== 'string' || !boardId || turn?.boardId !== boardId || !turn.id || !canContinueResearch(turn)) return { action: 'unavailable' };
  for (let index = turns.length - 1; index >= 0; index--) {
    const next = turns[index];
    if (next?.boardId !== boardId || next.mode !== 'discuss' || !next.id || next.id === turn.id || next.continueFromTurnId !== turn.id) continue;
    if (['completed', 'streaming', 'uncertain'].includes(next.status) || (typeof next.answer === 'string' && next.answer.trim())) return { action: 'view', turn: next };
  }
  return { action: 'continue', sourceTurn: turn };
}

/** The normal follow-up shortcut keeps the actual question after continuation. */
export function researchQuestion(turn, turns = [], boardId = turn?.boardId) {
  if (!turn || turn.boardId !== boardId) return '';
  let current = turn;
  const seen = new Set();
  while (current.continueFromTurnId) {
    if (seen.has(current.id)) return '';
    seen.add(current.id);
    const parent = turns.find(item => item.id === current.continueFromTurnId && item.boardId === boardId && item.mode === 'discuss');
    if (!parent) return '';
    current = parent;
  }
  return typeof current.prompt === 'string' ? current.prompt : '';
}
