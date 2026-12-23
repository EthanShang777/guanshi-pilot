import test from 'node:test';
import assert from 'node:assert/strict';
import { CONTINUATION_PROMPT, canContinueResearch, continuationRequest, continuationDecision, researchQuestion } from '../src/researchContinuation.js';

const partial = (patch = {}) => ({ id: 'partial-one', boardId: 'board-one', mode: 'discuss', status: 'interrupted', prompt: '为什么现在出现这个机会？', answer: '先观察供需条件的变化，然后', error: { code: 'AI_TIMEOUT' }, ...patch });

test('only explicit recoverable partial discussions offer continuation', () => {
  for (const code of ['AI_TIMEOUT', 'AI_IDLE_TIMEOUT', 'AI_TOTAL_TIMEOUT', 'STREAM_INTERRUPTED', 'OUTPUT_LIMIT', 'STOPPED', 'RESEARCH_STORAGE_TIMEOUT']) {
    assert.equal(canContinueResearch(partial({ error: { code } })), true, code);
  }
  for (const patch of [
    { error: { code: 'AI_CONTENT_FILTER' } }, { error: { code: 'UNKNOWN_ERROR' } },
    { error: { code: 'AI_CREDIT_EXHAUSTED' } }, { error: null },
    { answer: '' }, { answer: '  \n' }, { answer: 42 },
    { status: 'streaming' }, { status: 'uncertain' }, { status: 'completed' },
    { mode: 'extract' }, { mode: 'graph' },
  ]) assert.equal(canContinueResearch(partial(patch)), false, JSON.stringify(patch));
});

test('continuation resolves a saved turn and cannot transmit current composer selections or edited source text', () => {
  const source = Object.freeze(partial({ attachments: [{ id: 'original-file' }], context: { nodes: [{ text: 'saved card' }] } }));
  const request = continuationRequest({
    boardId: 'board-one', turn: source, requestId: 'continuation-new-id',
    prompt: 'unrelated draft', attachmentIds: ['new-file'], context: { nodes: [{ text: 'new selected card' }] },
  });
  assert.deepEqual(request, {
    boardId: 'board-one', requestId: 'continuation-new-id', prompt: CONTINUATION_PROMPT,
    mode: 'discuss', searchMode: 'off', continueFromTurnId: source.id,
    context: { title: '', question: '', nodes: [] },
  });
  assert.equal(JSON.stringify(request).includes('new-file'), false);
  assert.equal(JSON.stringify(request).includes(source.answer), false, 'the server must load the saved answer');
  assert.equal(source.status, 'interrupted', 'the earlier partial remains a separate record');
});

test('continuation requires the original board and a fresh request identity', () => {
  for (const options of [
    { boardId: 'board-two', turn: partial(), requestId: 'new-id' },
    { boardId: 'board-one', turn: partial(), requestId: 'partial-one' },
    { boardId: 'board-one', turn: partial(), requestId: '' },
    { boardId: 'board-one', turn: partial({ id: '' }), requestId: 'new-id' },
    { boardId: 'board-one', turn: partial({ error: { code: 'AI_CONTENT_FILTER' } }), requestId: 'new-id' },
  ]) assert.throws(() => continuationRequest(options));
});

test('saved or in-flight continuations are viewed instead of starting another paid request', () => {
  const source = partial();
  for (const status of ['completed', 'streaming', 'uncertain']) {
    const next = { id: `next-${status}`, boardId: source.boardId, mode: 'discuss', continueFromTurnId: source.id, status, answer: '' };
    assert.deepEqual(continuationDecision({ boardId: source.boardId, turn: source, turns: [source, next] }), { action: 'view', turn: next });
  }
  const next = partial({ id: 'next-partial', continueFromTurnId: source.id });
  assert.deepEqual(continuationDecision({ boardId: source.boardId, turn: source, turns: [source, next] }), { action: 'view', turn: next });
  assert.equal(continuationDecision({ boardId: next.boardId, turn: next, turns: [source, next] }).action, 'continue', 'a partial continuation can be explicitly continued in its own row');
});

test('empty failed continuations permit an explicit retry; unrelated turns cannot redirect it', () => {
  const source = partial();
  const turns = [
    source,
    { id: 'failed', boardId: source.boardId, mode: 'discuss', continueFromTurnId: source.id, status: 'error', answer: '' },
    { id: 'foreign-board', boardId: 'board-two', mode: 'discuss', continueFromTurnId: source.id, status: 'completed', answer: 'unrelated' },
    { id: 'wrong-mode', boardId: source.boardId, mode: 'extract', continueFromTurnId: source.id, status: 'completed', answer: 'unrelated' },
    { id: 'wrong-parent', boardId: source.boardId, mode: 'discuss', continueFromTurnId: 'elsewhere', status: 'completed', answer: 'unrelated' },
  ];
  assert.deepEqual(continuationDecision({ boardId: source.boardId, turn: source, turns }), { action: 'continue', sourceTurn: source });
  assert.equal(continuationDecision({ boardId: 'board-two', turn: source, turns }).action, 'unavailable');
  const saved = { id: 'saved', boardId: source.boardId, mode: 'discuss', continueFromTurnId: source.id, status: 'completed', answer: 'finished' };
  assert.deepEqual(continuationDecision({ boardId: source.boardId, turn: source, turns: [source, saved, ...turns.slice(1)] }), { action: 'view', turn: saved }, 'an empty later failure must not hide an already saved answer');
});

test('follow-up on a continuation reuses the original question instead of the generic continuation command', () => {
  const source = partial();
  const second = partial({ id: 'second', prompt: CONTINUATION_PROMPT, continueFromTurnId: source.id });
  const third = { ...second, id: 'third', continueFromTurnId: second.id, status: 'completed' };
  const turns = [source, second, third];
  assert.equal(researchQuestion(third, turns, source.boardId), source.prompt);
  assert.equal(researchQuestion(source, turns, source.boardId), source.prompt);
  assert.equal(researchQuestion(third, [second, third], source.boardId), '', 'missing history must not become a fabricated original question');
  assert.equal(researchQuestion(third, [{ ...source, boardId: 'board-two' }, second, third], source.boardId), '');
  assert.equal(researchQuestion(third, [{ ...source, continueFromTurnId: third.id }, second, third], source.boardId), '', 'cycles cannot loop indefinitely');
});
