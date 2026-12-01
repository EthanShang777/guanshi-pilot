const test=require('node:test');
const assert=require('node:assert/strict');
const {advance}=require('./watch-work.js');
const date='2026-11-29T16:30:00Z';
const row=(id,facts={},extra={})=>({id,label:id,date:'2026-11-29',facts,...extra});
const snap=(version,rows,extras={})=>({version,rows,complete:true,...extras});

test('a partial collection cannot advance the baseline or create exits; order and replay are idempotent',()=>{
  const first=advance({},snap('v1',[row('b'),row('a')]),date);
  assert.deepEqual(first.changes,[]);
  assert.equal(advance(first,snap('partial',[],{complete:false}),date),first);
  assert.equal(advance(first,snap('v1',[row('a'),row('b')]),date),first);
  assert.equal(advance(first,snap('bad',[row('a'),row('a')]),date),first);
  const newVersion=advance(first,snap('v2',[row('a'),row('b')]),date);
  assert.deepEqual(newVersion.changes,[]);
});
test('unknown, zero, revision, withdrawal, reclassification, explicit exits and expiry retain different reasons',()=>{
  const old=[row('unknown',{出资:null}),row('rev',{币种:'CNY'}),row('exit'),row('tax'),row('out'),row('expired')];
  const first=advance({},snap('v1',old),date);
  const next=snap('v2',[row('unknown',{出资:0}),row('rev',{币种:'USD'}),row('new',{}, {date:'2026-12-01'}),row('older')],{
    windowStart:'2026-11-30',removals:{exit:{kind:'withdrawn',reason:'公告撤回'},tax:{kind:'reclassified',reason:'来源分类已修订'},out:{kind:'excluded',reason:'披露币种变为美元'}}});
  const second=advance(first,next,'2026-12-01T03:00:00Z');
  assert.deepEqual(second.changes.map(c=>c.kind).sort(),['resolved','revised','entered','backfill','withdrawn','reclassified','excluded','expired'].sort());
  assert.match(second.changes.find(c=>c.kind==='resolved').reason,/未知 → 0/);
  const read={...second,changes:second.changes.map(c=>({...c,read:true}))};
  assert.equal(advance(read,next,date),read);
});
test('an unproven absence asks for review once; source recovery does not present old facts as new',()=>{
  const base=advance({},snap('v1',[row('old')]),date);
  const missing=advance(base,snap('v2',[]),date);
  assert.deepEqual(missing.changes.map(c=>c.kind),['review']);
  const stillMissing=advance(missing,snap('v3',[]),date);
  const recovered=advance(stillMissing,snap('v4',[row('old')]),date);
  assert.deepEqual(recovered.changes,missing.changes);
  assert.deepEqual(recovered.uncertain,{});
});
