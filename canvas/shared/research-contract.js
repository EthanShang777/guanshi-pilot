/** Shared research limits and semantic roles; keep the server and canvas aligned. */
export const MAX_EXTRACT_CANDIDATES = 30;
export const MAX_GRAPH_NODES = 64;
export const MAX_GRAPH_EDGES = 96;
export const MAX_GRAPH_SECTIONS = 12;

export const RESEARCH_ROLES = Object.freeze([
  'structure', 'player', 'economics', 'mechanism', 'shift',
  'opportunity', 'boundary', 'gap', 'general',
]);

export const RESEARCH_ROLE_LABELS = Object.freeze({
  structure: '市场结构',
  player: '玩家定位',
  economics: '价值归属',
  mechanism: '关键机制',
  shift: '变化拐点',
  opportunity: '投资机会',
  boundary: '成立边界',
  gap: '信息缺口',
  general: '要点',
});

export const GRAPH_RELATIONS = Object.freeze([
  '支持', '前提', '制约', '导致', '对比', '递进', '验证', '反馈',
  '竞争', '替代', '协同', '价值转移', '相关',
]);

export const COVERAGE_DIMENSIONS = Object.freeze([
  'market', 'players', 'economics', 'mechanisms', 'timing', 'opportunities',
]);
export const COVERAGE_STATUSES = Object.freeze(['covered', 'partial', 'not_covered']);
export const COVERAGE_DIMENSION_LABELS = Object.freeze({
  market: '市场结构',
  players: '玩家与位置',
  economics: '价值与利润',
  mechanisms: '关键机制',
  timing: '变化与拐点',
  opportunities: '机会与条件',
});
