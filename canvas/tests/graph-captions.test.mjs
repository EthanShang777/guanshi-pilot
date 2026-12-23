import test from 'node:test';
import assert from 'node:assert/strict';
import { wrapGraphCaption } from '../src/graphCaptions.js';

test('relation captions wrap all text instead of clipping a long mechanism', () => {
  for (const original of ['降低新增客户的交付成本', '验证周期较长时收入兑现仍取决于认证和复购', 'Browserbase 的完整部署成本仍需胜过云端内置方案', '界'.repeat(40)]) {
    const lines = wrapGraphCaption(original);
    assert.equal(lines.join('').replace(/\s/g, ''), original.replace(/\s/g, ''));
    assert.ok(lines.every(line => [...line].reduce((sum, character) => sum + (character.codePointAt(0) > 255 ? 1 : .56), 0) <= 10.000001));
  }
  assert.deepEqual(wrapGraphCaption('支持'), ['支持']);
  assert.deepEqual(wrapGraphCaption('  '), []);
});
