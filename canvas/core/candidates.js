import { StoreError, validateSourceUrl, validateSources } from './store.js';
import { MAX_EXTRACT_CANDIDATES, RESEARCH_ROLES } from '../shared/research-contract.js';

export const nodeKinds = ['insight', 'note', 'source', 'question', 'method'];

export function validateCandidates(value = []) {
  if (!Array.isArray(value) || value.length > MAX_EXTRACT_CANDIDATES) throw new StoreError(400, 'INVALID_ARGUMENTS', '每次可提供 0–30 条候选。');
  return value.map((item, index) => {
    const allowed = ['claim', 'evidence', 'sourceTitle', 'sourceUrl', 'scope', 'kind', 'sources', 'section', 'role'];
    if (!item || typeof item !== 'object' || Array.isArray(item) || Object.keys(item).some(key => !allowed.includes(key))) throw new StoreError(400, 'INVALID_ARGUMENTS', '候选包含无效字段。');
    const normalized = {};
    for (const [key, limit] of [['claim', 20000], ['evidence', 40000], ['sourceTitle', 1000], ['scope', 5000], ['section', 60]]) {
      if (key === 'claim' || key === 'evidence' || Object.prototype.hasOwnProperty.call(item, key)) {
        if (typeof item[key] !== 'string' || item[key].length > limit || item[key].includes('\u0000')) throw new StoreError(400, 'INVALID_ARGUMENTS', `候选 ${index + 1} 的 ${key} 无效。`);
        normalized[key] = item[key];
      }
    }
    if (!normalized.claim.trim()) throw new StoreError(400, 'INVALID_ARGUMENTS', '候选正文不能为空。');
    if (item.sourceUrl !== undefined) normalized.sourceUrl = validateSourceUrl(item.sourceUrl);
    if (item.sources !== undefined) normalized.sources = validateSources(item.sources);
    if (item.role !== undefined) {
      if (!RESEARCH_ROLES.includes(item.role)) throw new StoreError(400, 'INVALID_ARGUMENTS', '候选研究角色无效。');
      normalized.role = item.role;
    }
    const kind = item.kind ?? 'insight';
    if (!nodeKinds.includes(kind)) throw new StoreError(400, 'INVALID_ARGUMENTS', '候选类型无效。');
    return { ...normalized, kind };
  });
}

export async function candidatesWithIds(value) {
  return Promise.all(validateCandidates(value).map(async candidate => {
    const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(candidate)));
    const id = 'candidate-' + Array.from(new Uint8Array(hash).slice(0, 12), byte => byte.toString(16).padStart(2, '0')).join('');
    return { id, ...candidate };
  }));
}
