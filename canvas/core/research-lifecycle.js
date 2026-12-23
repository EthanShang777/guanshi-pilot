export const RESEARCH_IDLE_TIMEOUT_MS = 5 * 60 * 1000;
export const RESEARCH_TOTAL_TIMEOUT_MS = 30 * 60 * 1000;
// A live request must stop before its 5-minute database lease can be considered
// stale. This watchdog is renewed only by a confirmed successful checkpoint.
export const RESEARCH_PERSISTENCE_TIMEOUT_MS = 3 * 60 * 1000;
export const RESEARCH_HEARTBEAT_MS = 10 * 1000;

/** Watch model progress and durable ownership separately from the browser link.
 * Downstream keep-alives do not prove that the model is still progressing.
 */
export function createResearchLifecycle({
  onTimeout,
  now = Date.now,
  setTimer = setTimeout,
  clearTimer = clearTimeout,
  idleTimeoutMs = RESEARCH_IDLE_TIMEOUT_MS,
  totalTimeoutMs = RESEARCH_TOTAL_TIMEOUT_MS,
  persistenceTimeoutMs = RESEARCH_PERSISTENCE_TIMEOUT_MS,
} = {}) {
  const startedAt = now();
  const timers = new Map();
  let reason = null, endedAt = null;
  const finish = () => {
    if (endedAt === null) endedAt = now();
    for (const timer of timers.values()) clearTimer(timer);
    timers.clear();
  };
  const arm = (kind, delay) => {
    if (endedAt !== null) return;
    if (timers.has(kind)) clearTimer(timers.get(kind));
    timers.set(kind, setTimer(() => {
      if (endedAt !== null) return;
      reason = kind;
      finish();
      onTimeout?.(kind);
    }, delay));
  };
  arm('idle', idleTimeoutMs);
  arm('total', totalTimeoutMs);
  arm('persistence', persistenceTimeoutMs);
  return {
    activity() { arm('idle', idleTimeoutMs); },
    checkpointSucceeded() { arm('persistence', persistenceTimeoutMs); },
    finish,
    get reason() { return reason; },
    get elapsedMs() { return Math.max(0, (endedAt ?? now()) - startedAt); },
  };
}
