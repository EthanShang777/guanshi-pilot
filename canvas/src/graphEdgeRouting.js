import { getSmoothStepPath } from '@xyflow/react';
import { wrapGraphCaption } from './graphCaptions.js';

const intersects = (a, b, padding = 0) => a.right > b.left - padding && a.left < b.right + padding && a.bottom > b.top - padding && a.top < b.bottom + padding;
const glyphWidth = text => [...text].reduce((width, character) => width + (character.codePointAt(0) > 255 ? 1 : .56), 0);

/** Move only a SmoothStep bend when a wrapped peer obscures its line or caption. */
export function routeGraphEdge({ sourceId, targetId, caption = '', pathOptions = {}, ...geometry }) {
  const cards = pathOptions.obstacles || [];
  const obstacles = cards.filter(card => card.id !== sourceId && card.id !== targetId);
  const base = { sourcePosition: 'bottom', targetPosition: 'top', ...geometry, offset: pathOptions.offset ?? 32 };
  const initialStep = Number.isFinite(pathOptions.stepPosition) ? Math.max(0, Math.min(1, pathOptions.stepPosition)) : .5;
  const lines = wrapGraphCaption(caption);
  const labelWidth = lines.length ? Math.max(...lines.map(glyphWidth)) * 16 + 16 : 0;
  const labelHeight = lines.length ? lines.length * 16 * 1.3 + 12 : 0;
  const clear = stepPosition => {
    // Zero-radius geometry exposes the same orthogonal legs. The margin also
    // protects the rounded corners used for display.
    const [outline, x, y] = getSmoothStepPath({ ...base, stepPosition, borderRadius: 0 });
    const coordinates = (outline.match(/-?(?:\d*\.?\d+)(?:e[+-]?\d+)?/gi) || []).map(Number);
    for (let index = 2; index < coordinates.length; index += 2) {
      const leg = { left: Math.min(coordinates[index - 2], coordinates[index]), right: Math.max(coordinates[index - 2], coordinates[index]), top: Math.min(coordinates[index - 1], coordinates[index + 1]), bottom: Math.max(coordinates[index - 1], coordinates[index + 1]) };
      if (obstacles.some(card => intersects(leg, card, 18))) return false;
    }
    if (labelWidth) {
      const label = { left: x - labelWidth / 2, right: x + labelWidth / 2, top: y - labelHeight / 2, bottom: y + labelHeight / 2 };
      if (cards.some(card => intersects(label, card, 8))) return false;
    }
    return true;
  };
  let stepPosition = initialStep;
  if (cards.length && !clear(initialStep)) {
    // Prefer the smallest departure from the existing path. If no clear bend
    // exists, keep it rather than silently changing endpoints or graph layout.
    const candidates = Array.from({ length: 21 }, (_, index) => index / 20).sort((a, b) => Math.abs(a - initialStep) - Math.abs(b - initialStep));
    const candidate = candidates.find(clear);
    if (candidate !== undefined) stepPosition = candidate;
  }
  const [path, labelX, labelY] = getSmoothStepPath({ ...base, stepPosition, borderRadius: pathOptions.borderRadius ?? 18 });
  return { path, labelX, labelY, stepPosition };
}
