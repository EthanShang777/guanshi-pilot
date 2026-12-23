export const CONTINUATION_PROMPT = '请接着完成这轮尚未写完的研究。沿用原问题、已保存的正文与来源，从中断处继续，把尚未展开的论证和结论写完整；不要重新复述已经写出的部分，不新增未经核验的事实或来源。';

const CONTINUABLE_ERRORS = new Set([
  'AI_TIMEOUT', 'AI_IDLE_TIMEOUT', 'AI_TOTAL_TIMEOUT', 'STREAM_INTERRUPTED',
  'OUTPUT_LIMIT', 'STOPPED', 'RESEARCH_STORAGE_TIMEOUT',
]);

// Unknown failures and provider content-filter stops are never treated as a
// request to bypass the failure. An explicit saved partial is required.
export function canContinueResearch(turn) {
  return Boolean(turn?.mode === 'discuss' && turn.status === 'interrupted'
    && typeof turn.answer === 'string' && turn.answer.trim()
    && CONTINUABLE_ERRORS.has(turn.error?.code));
}
