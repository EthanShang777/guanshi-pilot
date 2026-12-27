import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { publicMaterial } from '../src/publicMaterial.js';
import { addCandidate, isCandidateAccepted } from '../src/canvasState.js';

test('resolve a public reference with an exact shard, ID and canonical href', async t => {
  const key='product:'+'a'.repeat(20);
  const id=createHash('sha256').update(key).digest('hex').slice(0,24);
  const row={id,title:'Example',href:'innovation.html#'+key.slice(8)};
  t.mock.method(globalThis,'fetch',async path=>{
    assert.equal(path,'records/answer-material-'+id[0]+'.json');
    return {ok:true,json:()=>({[id]:row})};
  });
  assert.equal(await publicMaterial(key),row);
  row.href='https://invalid.example/';
  await assert.rejects(publicMaterial(key),/未收录/);
  await assert.rejects(publicMaterial('paper:../../x'),/无效/);
  const candidate={id:'material-'+id,claim:'Example',kind:'source',evidence:'E'};
  const next=addCandidate({nodes:[]},candidate);
  assert.equal(next.nodes[0].data.kind,'source');
  assert(isCandidateAccepted(next,candidate));
  assert.equal(addCandidate(next,candidate),next);
});
test('shared disclosures never become a single-company attribution',async t=>{
  const key='b'.repeat(24);
  const deal={key,company:'X',companyHref:'company.html?id='+'a'.repeat(24)};
  t.mock.method(globalThis,'fetch',async path=>({ok:path==='records/deal-bb.json',json:()=>({[key]:deal})}));
  const one=await publicMaterial('deal:'+key);
  assert.equal(one.targets.length,1);
  deal.sharedBrand='X Group';
  assert.equal((await publicMaterial('deal:'+key)).targets.length,0);
});
