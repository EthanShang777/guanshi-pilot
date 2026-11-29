const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {test} = require('node:test');

const evidence = vm.runInNewContext(fs.readFileSync('investor-evidence.js','utf8')+'\ninvestorEvidence');

test('observation times distinguish evidence published on the day a judgment was saved', () => {
  const saved = '2026-11-28T17:27:00Z';
  const sameDay = {changeDate:'2026-11-29'};
  assert.equal(evidence.timing({...sameDay,observedAt:'2026-11-29T00:08:13Z'},saved),'new');
  assert.equal(evidence.timing({...sameDay,observedAt:'2026-11-28T16:30:57Z'},saved),'earlier');
  assert.equal(evidence.timing(sameDay,saved),'same-day');
  assert.equal(evidence.timing({changeDate:'2026-11-28'},saved),'earlier');
  assert.equal(evidence.timing({changeDate:'2026-11-30'},saved),'new');
});
