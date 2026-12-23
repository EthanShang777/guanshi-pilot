import test from 'node:test';
import assert from 'node:assert/strict';
import { applyBoardManagement, boardSummary, createBoardActionRunner, detachedDraft, parsePendingManagement, upsertBoard } from '../src/boardManagement.js';
import { cleanBoard, emptyBoard } from '../src/canvasState.js';

const payload = (action = 'trash') => ({ boardId: 'board-a', action, expectedRevision: 4, mutationId: 'manage-once', ...(action === 'rename' ? { title: '新的研究名称' } : {}) });
const result = (revision = 5, deletedAt = '2026-12-07T12:00:00.000Z') => ({ board: { ...emptyBoard('board-a', '研究 A'), revision }, deletedAt });

test('management waits for the final save before capturing its revision and rejects overlapping work', async () => {
  let finishSave;
  const save = new Promise(resolve => { finishSave = resolve; });
  const calls = [];
  const runner = createBoardActionRunner({ request: async request => { calls.push(request); return result(8); } });
  const action = runner.run(async () => { await save; return { ...payload(), expectedRevision: 7 }; });
  assert.equal(calls.length, 0);
  await assert.rejects(runner.run(async () => payload()), { code: 'MANAGEMENT_BUSY' });
  finishSave();
  await action;
  assert.equal(calls.length, 1);
  assert.equal(calls[0].expectedRevision, 7);
  assert.equal(runner.pending, null);
});

test('a failed save prevents a management request and leaves no misleading pending mutation', async () => {
  let requests = 0;
  const runner = createBoardActionRunner({ request: async () => { requests++; return result(); } });
  await assert.rejects(runner.run(async () => { throw new Error('save failed'); }), /save failed/);
  assert.equal(requests, 0);
  assert.equal(runner.pending, null);
  assert.equal(runner.running, false);
});

test('an uncertain write reuses the exact request after retry or page recovery', async () => {
  const calls = [];
  let stored;
  const request = async input => { calls.push(input); if (calls.length === 1) throw new TypeError('response lost'); return result(5, null); };
  const runner = createBoardActionRunner({ request, onPending: input => { stored = input ? JSON.stringify(input) : null; } });
  await assert.rejects(runner.run(async () => payload('rename')), /response lost/);
  const saved = stored;
  await assert.rejects(runner.run(async () => ({ ...payload('rename'), title: '另一次编辑' })), { code: 'MANAGEMENT_PENDING' });
  await runner.run(() => { throw new Error('must not prepare a replacement'); }, true);
  assert.strictEqual(calls[0], calls[1]);
  assert.equal(stored, null);
  const recoveredCalls = [];
  const recovered = createBoardActionRunner({ request: async input => { recoveredCalls.push(input); return result(5, null); } });
  recovered.restore(JSON.parse(saved));
  await recovered.run(() => { throw new Error('must not change the request'); }, true);
  assert.deepEqual(recoveredCalls[0], calls[0]);
});

test('definite conflicts release the request, but a malformed success remains recoverable', async () => {
  const conflict = createBoardActionRunner({ request: async () => { throw Object.assign(new Error('changed elsewhere'), { status: 409, code: 'REVISION_CONFLICT' }); } });
  await assert.rejects(conflict.run(async () => payload()), { code: 'REVISION_CONFLICT' });
  assert.equal(conflict.pending, null);
  const unknown = createBoardActionRunner({ request: async () => ({ board: { id: 'wrong-board', revision: 7 }, deletedAt: null }) });
  await assert.rejects(unknown.run(async () => payload()), { code: 'UNKNOWN_MANAGEMENT_RESULT' });
  assert.deepEqual(unknown.pending, payload());
  assert.equal(parsePendingManagement({ ...payload('rename'), title: '' }), null);
});

test('trash and restore move summaries without allowing an old replay to resurrect or rename a newer board', () => {
  const original = { active: [boardSummary(result(4).board)], trash: [] };
  const deleted = applyBoardManagement(original, result());
  assert.equal(deleted.active.length, 0);
  assert.equal(deleted.trash[0].revision, 5);
  const restored = applyBoardManagement(deleted, result(6, null));
  assert.equal(restored.active[0].id, 'board-a');
  assert.equal(restored.trash.length, 0);
  assert.strictEqual(applyBoardManagement(restored, result(5)), restored);
  assert.strictEqual(applyBoardManagement(deleted, result(4, null)), deleted);
  assert.equal(upsertBoard(restored.active, boardSummary(emptyBoard('new-board', '新研究')))[0].id, 'new-board');
});

test('a 410 recovery becomes an independent document while preserving layout, sources and candidate identity', () => {
  const original = {
    ...emptyBoard('trashed-id', '有未同步编辑'), revision: 9,
    question: '研究问题', viewport: { x: 120, y: -50, zoom: 0.72 },
    nodes: [{ id: 'card-a', type: 'research', position: { x: 45, y: 68 }, style: { width: 310, height: 220 }, data: { kind: 'insight', text: '修改后的结论', sourceCandidateId: 'candidate-original', sources: [{ id: 'source-real', title: '真实来源', url: 'https://example.com/paper' }] } }],
    edges: [{ id: 'edge-1', source: 'card-a', target: 'card-b', label: '前提' }],
  };
  const clean = cleanBoard(original);
  const copy = detachedDraft(clean, 'brand-new-id');
  assert.equal(copy.id, 'brand-new-id');
  assert.equal(copy.revision, 0);
  assert.equal(copy.updatedAt, '');
  assert.deepEqual(copy.nodes, clean.nodes);
  assert.deepEqual(copy.edges, clean.edges);
  assert.deepEqual(copy.viewport, clean.viewport);
  assert.equal(copy.nodes[0].data.sourceCandidateId, 'candidate-original');
  copy.nodes[0].data.sources[0].title = '副本改写';
  assert.equal(original.nodes[0].data.sources[0].title, '真实来源');
  assert.equal(clean.nodes[0].data.sources[0].title, '真实来源');
  assert.equal(Object.hasOwn(copy, 'pending'), false);
});
