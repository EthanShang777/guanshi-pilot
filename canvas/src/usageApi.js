import { localRequest } from '../core/local.js';
const PERIODS = new Set(['month', '30d', 'all']);

export async function getUsageSummary(period = 'month', signal) {
  if (!PERIODS.has(period)) throw new Error('请选择有效的统计时间。');
  const response = await localRequest(`/api/research/usage?period=${period}`, {
    credentials: 'same-origin', cache: 'no-store', signal,
  });
  let result;
  try { result = await response.json(); }
  catch { throw new Error('用量暂时无法读取，请稍后重试。'); }
  if (!response.ok || result?.error) throw new Error(result?.error?.message || '用量暂时无法读取，请稍后重试。');
  if (result?.scope !== 'current_user_site' || !result.requests || !result.tokens || !result.cost || result.period?.key !== period) {
    throw new Error('用量数据尚未完整返回，请刷新重试。');
  }
  return result;
}

export function usageCount(value) {
  return Number.isSafeInteger(value) && value >= 0 ? value.toLocaleString('zh-CN') : '—';
}

export function usageMoney(value) {
  if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return '—';
  if (value > 0 && value < 0.0001) return '< $0.0001';
  return new Intl.NumberFormat('en-US', {
    style: 'currency', currency: 'USD', minimumFractionDigits: 2,
    maximumFractionDigits: value > 0 && value < 0.01 ? 4 : 2,
  }).format(value);
}

export function usagePeriodLabel(period) {
  if (!period?.start) return '全部已保存记录 · 北京时间';
  const start = new Date(period.start);
  if (!Number.isFinite(start.getTime())) return '北京时间';
  const label = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', month: 'long', day: 'numeric' }).format(start);
  return `${label}至今 · 北京时间`;
}
