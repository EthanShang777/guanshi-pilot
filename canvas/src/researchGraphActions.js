import { validateLogicGraph } from './logicGraph.js';
import { MAX_GRAPH_NODES, MAX_GRAPH_EDGES } from '../shared/research-contract.js';

export const GRAPH_PROMPT = '请沿用原研究问题，仅根据这轮回答、显式提炼来源及本轮恢复的原材料，重建由核心判断组织的 Know-how 逻辑图。每个分区回答一个具体问题，并用 lead_node_id 指向本区已有的核心判断；分区标题简短，不把多个行业名拼成目录。投资研究先识别真正改变判断的结论，再保留足以解释结论的市场结构、具体玩家、变化、稀缺条件、传导机制、价值归属与成立或失效条件。玩家要连接其影响判断的机制，不成为孤立名单；其他研究沿用原目标。每条关系保留类型，并用 mechanism 直接说清如何传导；起点、连线短句、终点应能读成准确的解释，并列前提不要硬串成因果。数量由完整论证决定，不再次压成少数摘要，也不靠重复、通用尽调问题或无依据的连线凑数。每个节点用20–40字左右的完整核心短句表达一个命题，完整说明和证据保留在展开层；来源和作者归属放入依据，不用“作者提到”“文中认为”开头，但预测性质、关键条件、可能性、时间范围和否定必须在短句中保留。区分来源明确表达、有限推论与材料缺口，不补造事实、名单、竞争关系或拐点。';

export const EXTRACTION_PROMPT = '请沿用这轮原研究问题，结合对应原材料提炼完整的认知结构。若是行业或投资研究，请保留市场怎样分层、具体玩家各占什么位置、彼此如何竞争或依赖、利润与控制点归谁、什么瓶颈约束商业化、哪些变化打开机会窗口，以及投资含义成立的条件。主要玩家和中间机制应独立保留，不一概藏在依据中。其他研究按原目标组织。按材料的真实论证分组，保留来源与作者归属；区分原文事实、作者判断与综合推论，材料缺失处明确说明，不用通用尽调问题填充。数量由信息量与推导完整性决定，不固定为几条摘要。每条可收录观点尽量用一句简明命题表达，保留主体和关键条件，补充说明与证据放入依据；不要靠删掉玩家或推导来减少文字。';

/** Group only provided sections; older ungrouped candidates keep their order. */
export function candidateGroups(candidates = []) {
  const groups = new Map();
  for (const candidate of candidates) {
    const title = typeof candidate?.section === 'string' ? candidate.section.trim() : '';
    if (!groups.has(title)) groups.set(title, { title, candidates: [] });
    groups.get(title).candidates.push(candidate);
  }
  return [...groups.values()];
}

/** Empty-composer extraction uses the last completed discussion in this board. */
export function extractionSourceId({ mode, boardId, turns = [], sourceTurnId, existingPayload, attachmentIds = [], nodes = [] }) {
  if (existingPayload) return existingPayload.sourceTurnId;
  if (sourceTurnId) return sourceTurnId;
  if (mode !== 'extract' || attachmentIds.length || nodes.length) return undefined;
  for (let index = turns.length - 1; index >= 0; index--) {
    const turn = turns[index];
    if (turn.boardId === boardId && turn.mode === 'discuss' && canGenerateGraph(turn)) return turn.id;
  }
  return undefined;
}

export function canGenerateGraph(turn) {
  return Boolean(turn?.id && turn.status === 'completed' && turn.mode !== 'graph' && (
    (typeof turn.answer === 'string' && turn.answer.trim()) || (Array.isArray(turn.candidates) && turn.candidates.some(candidate => typeof candidate?.claim === 'string' && candidate.claim.trim()))
  ));
}

/** The server resolves source originals; the current composer is never included. */
export function graphRequest({ board, sourceTurnId, requestId, prompt = GRAPH_PROMPT }) {
  if (!board?.id || !sourceTurnId || !requestId) throw new Error('请先选择一轮已经完成的回答。');
  return {
    boardId: board.id, requestId, prompt, mode: 'graph', searchMode: 'off', sourceTurnId,
    context: { title: board.title || '', question: '', nodes: [] },
  };
}

export function completedGraph(turn) {
  const graph = turn?.graph;
  if (turn?.mode !== 'graph' || turn.status !== 'completed' || !graph || graph.id !== turn.id || !turn.sourceTurnId || graph.sourceTurnId !== turn.sourceTurnId) return null;
  if (!Array.isArray(graph.nodes) || graph.nodes.length > MAX_GRAPH_NODES || !Array.isArray(graph.edges) || graph.edges.length > MAX_GRAPH_EDGES) return null;
  try { validateLogicGraph(graph); } catch { return null; }
  return graph;
}

export function savedGraphForSource(turns, boardId, sourceTurnId) {
  for (let index = turns.length - 1; index >= 0; index--) {
    const turn = turns[index];
    if (turn.boardId !== boardId || turn.sourceTurnId !== sourceTurnId) continue;
    const graph = completedGraph(turn);
    if (graph?.nodes.length) return graph;
  }
  return null;
}

export function unresolvedGraphForSource(turns, boardId, sourceTurnId) {
  for (let index = turns.length - 1; index >= 0; index--) {
    const turn = turns[index];
    if (turn.mode !== 'graph' || turn.boardId !== boardId || turn.sourceTurnId !== sourceTurnId) continue;
    return ['streaming', 'uncertain'].includes(turn.status) ? turn : null;
  }
  return null;
}

/** Explicit regeneration skips a saved map but still recovers an in-flight call. */
export function graphGenerationDecision({ turn, turns = [], boardId, force = false }) {
  if (!canGenerateGraph(turn) || turn.boardId !== boardId) return { action: 'unavailable' };
  if (!force) {
    const saved = savedGraphForSource(turns, boardId, turn.id);
    if (saved) return { action: 'view', graph: saved };
  }
  const unresolved = unresolvedGraphForSource(turns, boardId, turn.id);
  if (unresolved) return { action: 'resume', turn: unresolved };
  return { action: 'generate', sourceTurn: turn };
}

export function graphSourceForRegeneration(turns, graphTurn, boardId) {
  if (graphTurn?.mode !== 'graph' || graphTurn.boardId !== boardId || !graphTurn.sourceTurnId) return null;
  const source = turns.find(turn => turn.id === graphTurn.sourceTurnId && turn.boardId === boardId);
  return canGenerateGraph(source) ? source : null;
}

/** Only the live request's completed result may trigger one automatic mutation.
 * History, retries after undo, a stopped stream and another board's result cannot
 * quietly put material back on the canvas. Explicit Add remains available.
 */
export function createGraphCompletionGate() {
  const handled = new Set();
  return {
    take({ event, turn, request, aborted = false }) {
      if (event !== 'done' || aborted || request?.mode !== 'graph' || turn?.boardId !== request.boardId || turn.id !== request.requestId || turn.sourceTurnId !== request.sourceTurnId) return null;
      const graph = completedGraph(turn);
      if (!graph?.nodes.length) return null;
      const key = JSON.stringify([request.boardId, request.requestId]);
      if (handled.has(key)) return null;
      handled.add(key);
      return graph;
    },
  };
}
