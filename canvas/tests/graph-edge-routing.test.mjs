import test from 'node:test';
import assert from 'node:assert/strict';
import { getSmoothStepPath } from '@xyflow/react';
import { routeGraphEdge } from '../src/graphEdgeRouting.js';

test('a three-input fan-in wrapped into two columns keeps the skip-row line and its mechanism clear', () => {
  const cards = [
    { id: 'top-left', left: 40, right: 368, top: 90, bottom: 238 },
    { id: 'top-right', left: 456, right: 784, top: 90, bottom: 238 },
    { id: 'middle-left', left: 40, right: 368, top: 326, bottom: 474 },
    { id: 'lead', left: 248, right: 576, top: 590, bottom: 758 },
  ];
  const geometry = { sourceX: 204, sourceY: 238, sourcePosition: 'bottom', targetX: 412, targetY: 590, targetPosition: 'top' };
  const input = { ...geometry, sourceId: 'top-left', targetId: 'lead', caption: '前期降本释放交易服务产能', pathOptions: { borderRadius: 18, offset: 32, obstacles: cards } };
  const before = structuredClone(input);
  const original = getSmoothStepPath({ ...geometry, offset: 32, borderRadius: 18 });
  assert.equal(original[2], 414, 'the default label is inside the middle-left peer');
  const route = routeGraphEdge(input);
  assert.ok(route.stepPosition < .5, 'turn before the intermediate peer rather than behind it');
  assert.ok(route.labelY - 27 > 238 + 8);
  assert.ok(route.labelY + 27 < 326 - 8, 'the full two-line caption fits in the inter-row gap');
  const flat = getSmoothStepPath({ ...geometry, offset: 32, borderRadius: 0, stepPosition: route.stepPosition })[0];
  const numbers = flat.match(/-?(?:\d*\.?\d+)(?:e[+-]?\d+)?/gi).map(Number);
  for (let i = 2; i < numbers.length; i += 2) {
    const x1 = numbers[i - 2], y1 = numbers[i - 1], x2 = numbers[i], y2 = numbers[i + 1];
    assert.equal(Math.max(x1, x2) > 40 && Math.min(x1, x2) < 368 && Math.max(y1, y2) > 326 && Math.min(y1, y2) < 474, false, 'no orthogonal leg crosses the intermediate card');
  }
  assert.deepEqual(input, before, 'routing cannot rewrite coordinates, endpoints or metadata');
  assert.equal(routeGraphEdge({ ...input, pathOptions: { borderRadius: 18, offset: 32, obstacles: [] } }).path, original[0], 'unobstructed edges retain their original path');
});
