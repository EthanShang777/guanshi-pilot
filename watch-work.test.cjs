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
test('unknown, zero, revision, withdrawal, reclassification, and explicit exits remain visible while the window advances quietly',()=>{
  const old=[row('unknown',{出资:null}),row('rev',{币种:'CNY'}),row('exit'),row('tax'),row('out'),row('expired')];
  const first=advance({},snap('v1',old),date);
  const next=snap('v2',[row('unknown',{出资:0}),row('rev',{币种:'USD'}),row('new',{}, {date:'2026-12-01'}),row('older')],{
    windowStart:'2026-11-30',removals:{exit:{kind:'withdrawn',reason:'公告撤回'},tax:{kind:'reclassified',reason:'来源分类已修订'},out:{kind:'excluded',reason:'披露币种变为美元'}}});
  const second=advance(first,next,'2026-12-01T03:00:00Z');
  assert.deepEqual(second.changes.map(c=>c.kind).sort(),['resolved','revised','entered','backfill','withdrawn','reclassified','excluded'].sort());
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

test('one dated independent event retains multiple watch hits, reasons and read state; unfollow removes only that relation',()=>{
  const {groupChanges}=require('./watch-work.js');
  const group=(id,changes)=>({id,target:{id},tracking:{changes}});
  const same={eventKey:'deal:actual-id:2026-12-01',key:'proof-a',at:date,date:'2026-12-01',read:false,kind:'disclosure'};
  const one=group('company',[same]),two=group('sector',[{...same,read:true,key:'proof-b'}]);
  const independent=group('sector2',[{...same,eventKey:'deal:another-id:2026-12-01'}]);
  const combined=groupChanges([one,two,independent]);assert.equal(combined.length,2);
  assert.equal(combined[0].members.length,2);assert.equal(combined[0].change.read,false);
  assert.equal(groupChanges([two])[0].change.read,true);
  assert.equal(groupChanges([]).length,0);
});

test('an older browser keeps the audit history but shows neither expiry nor outdated arrivals',()=>{
  const {groupChanges}=require('./watch-work.js');
  const rows=['expired','entered','withdrawn','revised'].map((kind,i)=>({
    key:String(i),kind,date:'2026-11-16',read:false,at:date,reason:'原始信息',eventKey:'event-'+i
  }));
  const watch={id:'older',tracking:{changes:rows,baseline:{windowStart:'2026-11-17'}}};
  assert.deepEqual(groupChanges([watch]).map(x=>x.change.kind).sort(),['revised','withdrawn']);
  assert.equal(rows.length,4);
  const initial=advance({},snap('first',[row('old')]),date);
  const after=advance(initial,snap('second',[],{removals:{old:{kind:'expired',reason:'仅日期变化'}}}),date);
  assert.deepEqual(after.changes,[]);
  assert.deepEqual(after.baseline.rows,[]);
});
