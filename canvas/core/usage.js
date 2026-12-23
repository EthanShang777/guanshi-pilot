import { StoreError, RESEARCH_STALE_MS } from './store.js';

// Published standard-tier USD rates, verified 2026-12-14. Estimates deliberately
// do not claim to be invoices or account credit balances. Keep the public source
// beside the versioned prices so future model changes can be reviewed explicitly.
const PRICING_AS_OF = '2026-12-14';
const PRICING_URL = 'https://developers.openai.com/api/docs/pricing';
const ASTRA_RATES = Object.freeze({
  input: 8, cached: 0.4, cacheWrite30m: 10, cacheWrite12h: 20, output: 40,
  longInput: 16, longCached: 0.8, longCacheWrite30m: 20, longCacheWrite12h: 40, longOutput: 60, longThreshold: 272000,
});
const SOL_RATES = Object.freeze({
  input: 2, cached: 0.1, cacheWrite30m: 2.5, cacheWrite12h: 5, output: 10,
  longInput: 4, longCached: 0.2, longCacheWrite30m: 5, longCacheWrite12h: 10, longOutput: 15, longThreshold: 272000,
});
const MODEL_RATES = Object.freeze({ 'gpt-6.3-astra': ASTRA_RATES, 'gpt-6.2-astra': ASTRA_RATES, 'gpt-6.2-sol': SOL_RATES });
const WEB_SEARCH_USD = 0.01;
const integer = value => Number.isSafeInteger(value) && value >= 0;
const parse = value => { try { const result = JSON.parse(value); return result && typeof result === 'object' && !Array.isArray(result) ? result : null; } catch { return null; } };
const round = value => Math.round(value * 1e9) / 1e9;

/** Retain provider usage only when the billed input/output counts are valid. */
export function normalizeResponseUsage(response) {
  const value = response?.usage;
  if (!value || !integer(value.input_tokens) || !integer(value.output_tokens)) return undefined;
  const total = value.input_tokens + value.output_tokens;
  if (!integer(total)) return undefined;
  const usage = {
    inputTokens: value.input_tokens, outputTokens: value.output_tokens,
    totalTokens: integer(value.total_tokens) ? value.total_tokens : total,
  };
  const details = value.input_tokens_details;
  for (const [field, number] of [
    ['cachedInputTokens', details?.cached_tokens],
    ['cacheWriteTokens', details?.cache_write_tokens],
    ['cacheWrite30mTokens', details?.cache_write_tokens_details?.ttl_30m_tokens],
    ['cacheWrite12hTokens', details?.cache_write_tokens_details?.ttl_12h_tokens],
    ['reasoningTokens', value.output_tokens_details?.reasoning_tokens],
  ]) if (integer(number)) usage[field] = number;
  // Do not reflect arbitrary upstream strings into the UI or saved metadata.
  if (['auto', 'default', 'flex', 'priority', 'scale', 'fast'].includes(response.service_tier)) usage.serviceTier = response.service_tier;
  return usage;
}

export function usagePeriod(key = 'month', now = new Date()) {
  if (!['month', '30d', 'all'].includes(key)) throw new StoreError(400, 'INVALID_USAGE_PERIOD', '请选择本月、近 30 天或全部记录。');
  const time = now.getTime();
  if (!Number.isFinite(time)) throw new TypeError('Invalid usage timestamp');
  const local = new Date(time + 8 * 60 * 60 * 1000);
  let start = null;
  if (key === 'month') start = new Date(Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), 1) - 8 * 60 * 60 * 1000).toISOString();
  // Include today and the preceding 29 calendar days, in the displayed timezone.
  if (key === '30d') start = new Date(Date.UTC(local.getUTCFullYear(), local.getUTCMonth(), local.getUTCDate() - 29) - 8 * 60 * 60 * 1000).toISOString();
  return { key, label: { month: '本月', '30d': '近 30 天', all: '全部记录' }[key], timeZone: 'Asia/Shanghai', start, end: now.toISOString() };
}

function knownUsage(value) {
  return value && integer(value.inputTokens) && integer(value.outputTokens) && integer(value.inputTokens + value.outputTokens);
}

/** A public-price estimate, not an account charge. Missing historical cache
 * fields are an explicit assumption; contradictory known fields are unpriced. */
export function estimateModelCost(model, usage) {
  const baseModel = typeof model === 'string' ? model.replace(/-\d{4}-\d{2}-\d{2}$/, '') : '';
  const rates = Object.hasOwn(MODEL_RATES, baseModel) ? MODEL_RATES[baseModel] : null;
  if (!knownUsage(usage) || !rates) return null;
  // Fast replaced the former Priority name; both returned values identify the
  // 2x tier for these models. Other paid tiers require their own verified rates.
  if (['flex', 'scale'].includes(usage.serviceTier)) return null;
  const multiplier = ['fast', 'priority'].includes(usage.serviceTier) ? 2 : 1;
  const input = usage.inputTokens;
  const cached = integer(usage.cachedInputTokens) ? usage.cachedInputTokens : 0;
  const writes = integer(usage.cacheWriteTokens) ? usage.cacheWriteTokens : 0;
  if (cached + writes > input) return null;
  const long = input > rates.longThreshold;
  let writeCost = 0;
  if (writes > 0) {
    // A write TTL is material to price. Do not silently turn it into a cache
    // hit or invent its retention period when the provider did not report it.
    if (!integer(usage.cacheWrite30mTokens) || !integer(usage.cacheWrite12hTokens)
      || usage.cacheWrite30mTokens + usage.cacheWrite12hTokens !== writes) return null;
    writeCost = usage.cacheWrite30mTokens * (long ? rates.longCacheWrite30m : rates.cacheWrite30m)
      + usage.cacheWrite12hTokens * (long ? rates.longCacheWrite12h : rates.cacheWrite12h);
  } else if ((integer(usage.cacheWrite30mTokens) && usage.cacheWrite30mTokens > 0) || (integer(usage.cacheWrite12hTokens) && usage.cacheWrite12hTokens > 0)) return null;
  const amount = ((input - cached - writes) * (long ? rates.longInput : rates.input)
    + cached * (long ? rates.longCached : rates.cached) + writeCost
    + usage.outputTokens * (long ? rates.longOutput : rates.output)) / 1e6;
  return {
    usd: round(amount * multiplier),
    approximate: !integer(usage.cachedInputTokens) || !integer(usage.cacheWriteTokens)
      || !['default', 'fast', 'priority'].includes(usage.serviceTier),
  };
}

export function summarizeUsage(rows, period, now = new Date()) {
  const requests = { total: rows.length, measured: 0, unmeasured: 0, pending: 0 };
  const tokens = { input: 0, output: 0, total: 0, cachedInput: 0, cacheWrite: 0, reasoning: 0 };
  const coverage = { cacheDetailsKnownRequests: 0, reasoningKnownRequests: 0, searchKnownRequests: 0 };
  const costs = { modelUsd: 0, webSearchUsd: 0, pricedRequests: 0, unpricedRequests: 0, approximateRequests: 0 };
  const models = new Map();
  let webSearchCalls = 0, unknownSearchRequests = 0, unknownTierRequests = 0, fastTierRequests = 0;
  for (const row of rows) {
    const usage = parse(row.usage_json);
    let model = models.get(row.model);
    if (!model) { model = { model: row.model, requests: 0, inputTokens: 0, outputTokens: 0, estimatedUsd: 0, pricedRequests: 0 }; models.set(row.model, model); }
    model.requests += 1;
    if (row.status === 'streaming') requests.pending += 1;
    const measured = knownUsage(usage);
    if (measured) {
      requests.measured += 1;
      tokens.input += usage.inputTokens; tokens.output += usage.outputTokens;
      tokens.total += integer(usage.totalTokens) ? usage.totalTokens : usage.inputTokens + usage.outputTokens;
      model.inputTokens += usage.inputTokens; model.outputTokens += usage.outputTokens;
      if (integer(usage.cachedInputTokens) && integer(usage.cacheWriteTokens) && usage.cachedInputTokens + usage.cacheWriteTokens <= usage.inputTokens) coverage.cacheDetailsKnownRequests += 1;
      if (integer(usage.cachedInputTokens) && usage.cachedInputTokens <= usage.inputTokens) tokens.cachedInput += usage.cachedInputTokens;
      if (integer(usage.cacheWriteTokens) && usage.cacheWriteTokens <= usage.inputTokens) tokens.cacheWrite += usage.cacheWriteTokens;
      if (integer(usage.reasoningTokens) && usage.reasoningTokens <= usage.outputTokens) { tokens.reasoning += usage.reasoningTokens; coverage.reasoningKnownRequests += 1; }
      if (!usage.serviceTier || usage.serviceTier === 'auto') unknownTierRequests += 1;
      else if (['fast', 'priority'].includes(usage.serviceTier)) fastTierRequests += 1;
      const price = estimateModelCost(row.model, usage);
      if (price) {
        costs.modelUsd += price.usd; costs.pricedRequests += 1; model.estimatedUsd += price.usd; model.pricedRequests += 1;
        if (price.approximate) costs.approximateRequests += 1;
      } else costs.unpricedRequests += 1;
    } else if (row.status !== 'streaming') requests.unmeasured += 1;
    const searchCount = integer(row.web_search_calls) && row.web_search_complete === 1 ? row.web_search_calls
      : row.web_search_used === 0 && row.status === 'completed' ? 0 : null;
    if (searchCount !== null) {
      coverage.searchKnownRequests += 1;
      webSearchCalls += searchCount;
      const toolCost = searchCount * WEB_SEARCH_USD;
      costs.webSearchUsd += toolCost; model.estimatedUsd += toolCost;
    } else if (row.web_search_used === 1) unknownSearchRequests += 1;
  }
  const notes = ['仅统计当前登录账号在观势的调用，含已移到最近删除的画布；不含同一 API Key 在其他产品里的用量。', '费用按 2026-12-14 的公开价格估算，包含可确认的网页搜索调用；实际金额以 OpenAI 账单为准，未扣除优惠或赠送额度。'];
  if (requests.unmeasured) notes.push(`${requests.unmeasured} 轮未收到完整用量，未计入 tokens 和模型费用；这不代表没有产生费用。`);
  if (requests.pending) notes.push(`${requests.pending} 轮仍在生成，用量将在收到服务端结果后更新。`);
  if (requests.measured > coverage.cacheDetailsKnownRequests) notes.push(`${requests.measured - coverage.cacheDetailsKnownRequests} 轮缺少完整缓存明细，未报告的部分暂按普通输入估算。`);
  if (costs.unpricedRequests) notes.push(`${costs.unpricedRequests} 轮的模型价格、服务等级或缓存明细无法确认，模型费用未计入估算。`);
  if (unknownSearchRequests) notes.push(`${unknownSearchRequests} 轮历史检索未保存调用次数，检索费用未计入估算。`);
  if (fastTierRequests) notes.push(`${fastTierRequests} 轮有明确的 Fast 服务记录，模型费用已按对应的 Fast 价估算。`);
  if (unknownTierRequests) notes.push('部分记录未确认实际服务等级，这部分按标准价估算。');
  const anyPrice = costs.pricedRequests > 0 || requests.total === 0;
  return {
    scope: 'current_user_site', period, updatedAt: now.toISOString(), requests, tokens, coverage,
    tools: { webSearchCalls, unknownSearchRequests },
    cost: { currency: 'USD', estimatedUsd: anyPrice ? round(costs.modelUsd + costs.webSearchUsd) : null,
      modelUsd: anyPrice ? round(costs.modelUsd) : null, webSearchUsd: round(costs.webSearchUsd),
      pricedRequests: costs.pricedRequests, unpricedRequests: costs.unpricedRequests, approximateRequests: costs.approximateRequests,
      basis: 'published', pricingAsOf: PRICING_AS_OF, notes },
    models: [...models.values()].map(model => ({ ...model, estimatedUsd: model.pricedRequests ? round(model.estimatedUsd) : null })).sort((a, b) => b.requests - a.requests || a.model.localeCompare(b.model)),
    balance: { available: false, amount: null, message: 'API 余额和赠送额度请到 OpenAI 账单页查看。站内用量无法反推出整个账户的剩余额度。' },
    links: { usage: 'https://platform.openai.com/usage', billing: 'https://platform.openai.com/settings/organization/billing/overview', pricing: PRICING_URL },
  };
}

export async function getResearchUsage(db, userId, key = 'month', now = new Date()) {
  if (!db || typeof db.prepare !== 'function') throw new StoreError(503, 'STORAGE_UNAVAILABLE', '用量记录暂时无法读取，请稍后重试。');
  const period = usagePeriod(key, now);
  // Read only the small accounting fields; never load conversations, documents,
  // source URLs or other owners' rows into the usage endpoint.
  const fields = `model, CASE WHEN status = 'streaming' AND updated_at < ? THEN 'interrupted' ELSE status END AS status, usage_json,
    CASE WHEN json_valid(research_meta_json) THEN json_extract(research_meta_json, '$.webSearchUsed') END AS web_search_used,
    CASE WHEN json_valid(research_meta_json) THEN json_extract(research_meta_json, '$.webSearchCalls') END AS web_search_calls,
    CASE WHEN json_valid(research_meta_json) THEN json_extract(research_meta_json, '$.webSearchCallsComplete') END AS web_search_complete`;
  const query = `SELECT ${fields} FROM kh_research_turns WHERE owner_id = ? AND created_at <= ?${period.start ? ' AND created_at >= ?' : ''}`;
  const staleBefore = new Date(now.getTime() - RESEARCH_STALE_MS).toISOString();
  const values = period.start ? [staleBefore, userId, period.end, period.start] : [staleBefore, userId, period.end];
  const result = await db.prepare(query).bind(...values).all();
  return summarizeUsage(result.results || [], period, now);
}
