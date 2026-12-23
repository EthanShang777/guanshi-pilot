export const LAYOUT_STORAGE_KEY = 'guanshi.knowhow.layout.v1';
export const DESKTOP_MIN = 1121;
export const SIDEBAR_MIN = 180;
export const SIDEBAR_MAX = 360;
export const RESEARCH_MIN = 360;
export const CANVAS_MIN = 320;
export const RAIL_WIDTH = 48;

const clamp = (value, min, max) => Math.min(Math.max(value, min), Math.max(min, max));
const finite = value => typeof value === 'number' && Number.isFinite(value);

export function layoutPreferences(value) {
  return {
    sidebar: finite(value?.sidebar) ? Math.round(clamp(value.sidebar, SIDEBAR_MIN, SIDEBAR_MAX)) : null,
    research: finite(value?.research) ? Math.round(clamp(value.research, RESEARCH_MIN, 8192)) : null,
  };
}

export function readLayoutPreferences(storage) {
  try { return layoutPreferences(JSON.parse(storage?.getItem(LAYOUT_STORAGE_KEY) || 'null')); }
  catch { return layoutPreferences(null); }
}

export function saveLayoutPreferences(storage, value) {
  const next = layoutPreferences(value);
  try {
    if (next.sidebar === null && next.research === null) storage?.removeItem(LAYOUT_STORAGE_KEY);
    else storage?.setItem(LAYOUT_STORAGE_KEY, JSON.stringify({ version: 1, ...next }));
  } catch { /* Layout remains usable when browser storage is unavailable. */ }
  return next;
}

// Fit a saved preference to the current window without overwriting it. Reopening
// a pane or widening the window restores the user's preferred dimensions.
export function fitStudioLayout(width, preferences, { sidebarOpen = true, chatOpen = true, viewportWidth = width } = {}) {
  const total = finite(width) ? Math.max(0, Math.round(width)) : 1280;
  const preferred = layoutPreferences(preferences);
  const desktop = (finite(viewportWidth) ? viewportWidth : total) >= DESKTOP_MIN;
  const firstDivider = desktop && sidebarOpen ? 1 : 0;
  const secondDivider = desktop && chatOpen ? 1 : 0;
  const sidebar = !desktop ? 0 : sidebarOpen ? preferred.sidebar ?? 220 : RAIL_WIDTH;
  const remaining = Math.max(0, total - sidebar - firstDivider - secondDivider);
  const researchMax = Math.max(RESEARCH_MIN, remaining - CANVAS_MIN);
  const research = chatOpen ? Math.round(clamp(preferred.research ?? clamp(total * .36, 420, 640), RESEARCH_MIN, researchMax)) : 0;
  return {
    desktop, sidebar, research, firstDivider, secondDivider,
    canvas: Math.max(0, remaining - (desktop ? research : 0)),
    sidebarMin: SIDEBAR_MIN,
    sidebarMax: Math.max(SIDEBAR_MIN, Math.min(SIDEBAR_MAX, total - research - CANVAS_MIN - firstDivider - secondDivider)),
    researchMin: RESEARCH_MIN, researchMax,
  };
}

export function resizeStudioPane(kind, value, current, fitted) {
  const next = layoutPreferences(current);
  if (!fitted.desktop || !finite(value)) return next;
  const min = kind === 'sidebar' ? fitted.sidebarMin : fitted.researchMin;
  const max = kind === 'sidebar' ? fitted.sidebarMax : fitted.researchMax;
  return { ...next, [kind]: Math.round(clamp(value, min, max)) };
}

export function keyboardPaneWidth(key, value, min, max, shiftKey = false) {
  if (key === 'Home') return min;
  if (key === 'End') return max;
  if (key === 'ArrowLeft') return clamp(value - (shiftKey ? 40 : 12), min, max);
  if (key === 'ArrowRight') return clamp(value + (shiftKey ? 40 : 12), min, max);
  return null;
}
