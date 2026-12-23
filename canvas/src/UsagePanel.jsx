import React, { useCallback, useEffect, useRef, useState } from 'react';
import { X, RefreshCw, LoaderCircle, ExternalLink, ChevronDown } from 'lucide-react';
import { useDismissibleLayer } from './useDismissibleLayer.js';
import { getUsageSummary, usageCount, usageMoney, usagePeriodLabel } from './usageApi.js';
import { modelLabel } from './researchSources.js';
import './usagePanel.css';

const PERIODS = [['month', '本月'], ['30d', '近 30 天'], ['all', '全部']];

function KnownMetric({ label, value, known, measured, empty = false }) {
  const hasKnown = Number.isSafeInteger(known) && known > 0;
  return <div><dt>{label}</dt><dd>{hasKnown || empty ? usageCount(value) : '未记录'}{hasKnown && known < measured && <small>部分记录</small>}</dd></div>;
}

export default function UsagePanel({ open, onClose }) {
  const [period, setPeriod] = useState('month');
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const contentRef = useRef(null);
  const requestRef = useRef(null);
  const versionRef = useRef(0);
  useDismissibleLayer({ open, onDismiss: onClose, contentRef, modal: true, autoFocus: true });

  const refresh = useCallback(async () => {
    requestRef.current?.abort();
    const controller = new AbortController();
    requestRef.current = controller;
    const version = ++versionRef.current;
    setLoading(true); setError('');
    try {
      const data = await getUsageSummary(period, controller.signal);
      if (!controller.signal.aborted && versionRef.current === version) setResult(data);
    } catch (reason) {
      if (!controller.signal.aborted && versionRef.current === version) setError(reason.message || '用量暂时无法读取。');
    } finally {
      if (!controller.signal.aborted && versionRef.current === version) setLoading(false);
    }
  }, [period]);

  useEffect(() => {
    if (!open) return;
    setResult(null);
    refresh();
    return () => { ++versionRef.current; requestRef.current?.abort(); };
  }, [open, refresh]);

  useEffect(() => {
    if (!open || !result?.requests.pending) return;
    const timer = window.setInterval(refresh, 15000);
    return () => window.clearInterval(timer);
  }, [open, result?.requests.pending, refresh]);

  if (!open) return null;
  const usage = result?.period.key === period ? result : null;
  const coverage = usage?.coverage || {};
  const hasEstimate = typeof usage?.cost.estimatedUsd === 'number';
  const countNote = usage?.requests.pending ? `${usageCount(usage.requests.pending)} 次进行中` : usage?.requests.unmeasured ? `${usageCount(usage.requests.unmeasured)} 次未返回用量` : '按 API 返回值统计';

  return <div className="usage-overlay">
    <section className="usage-panel" ref={contentRef} role="dialog" aria-modal="true" aria-labelledby="usage-panel-title" aria-describedby="usage-panel-scope" tabIndex={-1}>
      <header className="usage-header">
        <div><h2 id="usage-panel-title">用量与费用</h2><p id="usage-panel-scope">我在观势的使用记录</p></div>
        <button type="button" className="usage-icon-button" aria-label="关闭用量与费用" onClick={onClose}><X size={19} /></button>
      </header>
      <div className="usage-toolbar">
        <div className="usage-periods" role="group" aria-label="统计时间">{PERIODS.map(([key, label]) => <button type="button" key={key} aria-pressed={period === key} onClick={() => setPeriod(key)}>{label}</button>)}</div>
        <button type="button" className="usage-icon-button" aria-label="刷新用量" title="刷新用量" disabled={loading} onClick={refresh}><RefreshCw size={16} className={loading ? 'spin' : ''} /></button>
      </div>
      <div className="usage-body" aria-busy={loading}>
        {error && <div className="usage-error" role="alert"><span>{error}</span><button type="button" disabled={loading} onClick={refresh}>重试</button></div>}
        {!usage && loading && <div className="usage-loading" role="status"><LoaderCircle size={19} className="spin" />正在读取使用记录</div>}
        {usage && <>
          <p className="usage-date">{usagePeriodLabel(usage.period)}</p>
          <div className="usage-metrics">
            <div className="usage-cost"><span>估算费用 <small>USD</small></span><strong>{hasEstimate && <small>≈</small>}{usageMoney(usage.cost.estimatedUsd)}</strong><p>{hasEstimate ? '按公开费率估算' : usage.requests.total ? '暂无足够的计费信息' : '还没有使用记录'}</p></div>
            <div><span>已记录 tokens</span><strong>{usageCount(usage.tokens.total)}</strong><p>输入与生成合计</p></div>
            <div><span>研究请求</span><strong>{usageCount(usage.requests.total)}</strong><p>{countNote}</p></div>
          </div>
          {(usage.requests.unmeasured > 0 || usage.cost.unpricedRequests > 0) && <p className="usage-coverage">{usage.requests.unmeasured > 0 ? `${usageCount(usage.requests.unmeasured)} 次请求未返回完整用量，未计入 tokens。` : ''}{usage.cost.unpricedRequests > 0 ? `${usageCount(usage.cost.unpricedRequests)} 次请求的模型费用未计入估算。` : ''}</p>}
          <details className="usage-breakdown">
            <summary>查看用量明细<ChevronDown size={16} /></summary>
            <dl className="usage-token-details">
              <div><dt>输入 tokens</dt><dd>{usageCount(usage.tokens.input)}</dd></div>
              <KnownMetric label="其中缓存读取" value={usage.tokens.cachedInput} known={coverage.cacheDetailsKnownRequests} measured={usage.requests.measured} empty={usage.requests.total === 0} />
              <KnownMetric label="其中缓存写入" value={usage.tokens.cacheWrite} known={coverage.cacheDetailsKnownRequests} measured={usage.requests.measured} empty={usage.requests.total === 0} />
              <div><dt>生成 tokens</dt><dd>{usageCount(usage.tokens.output)}</dd></div>
              <KnownMetric label="其中推理" value={usage.tokens.reasoning} known={coverage.reasoningKnownRequests} measured={usage.requests.measured} empty={usage.requests.total === 0} />
              <KnownMetric label="网页检索调用" value={usage.tools?.webSearchCalls} known={coverage.searchKnownRequests} measured={usage.requests.total} empty={usage.requests.total === 0} />
            </dl>
            {usage.models.length > 0 && <div className="usage-models"><h3>按模型</h3>{usage.models.map(item => <div className="usage-model-row" key={item.model}><span title={item.model}>{modelLabel(item.model)}<small>{usageCount(item.requests)} 次请求</small></span><span>{usageMoney(item.estimatedUsd)}</span></div>)}</div>}
          </details>
          <div className="usage-balance"><div><strong>账户余额与赠送额度</strong><p>打开后，选择本网站 API 密钥所属组织。</p></div><a href={usage.links.billing} target="_blank" rel="noopener noreferrer">查看余额<ExternalLink size={14} /></a></div>
          <details className="usage-explanation"><summary>统计与估算说明<ChevronDown size={14} /></summary><div><p>当前调用由网站配置的 API 账户计费，个人用量按登录用户分别统计。</p><p>当前密钥无法读取账户余额，请到官方账单查看剩余额度与有效期。</p>{usage.cost.notes.map((note, index) => <p key={index}>{note}</p>)}<p>费率核对于 {usage.cost.pricingAsOf}。推理包含在生成 tokens 内，不重复计费。</p></div></details>
          <footer className="usage-footer"><a href={usage.links.usage} target="_blank" rel="noopener noreferrer">官方用量<ExternalLink size={12} /></a><a href={usage.links.pricing} target="_blank" rel="noopener noreferrer">计价规则<ExternalLink size={12} /></a><span>更新于 {new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', hour: '2-digit', minute: '2-digit' }).format(new Date(usage.updatedAt))}</span></footer>
        </>}
      </div>
    </section>
  </div>;
}
