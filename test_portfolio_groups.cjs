const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {layoutRows}=require('node:vm').runInNewContext(fs.readFileSync(require.resolve('./institution-portfolio.js'),'utf8')+';institutionPortfolio');
const rows=[
  ['a1ca10cbe90ea103401d3c83','Sand.ai','Sandai Holdings Limited'],
  ['f6f858a17e7c5ccdf501a2ce','Sand AI','北京三呆科技有限公司']
].map(([id,name,registeredName],i)=>{
  const events=[{id:'deal'+i,date:'2026-01-01',stage:'A'}];
  return {id,href:'company.html?id='+id,name,registeredName,root:'待归类',group:'待细分',history:events,events};
});
const input={rows,mode:'company',end:'2026-12-31'};
test('A group preserves both legal records, event identities and deep links',()=>{
  const original=JSON.stringify(input);
  for(const {id} of rows){
    const result=layoutRows(input,id);
    assert.equal(result.length,1);
    assert.equal(result[0].id,id);
    assert.equal(result[0].members.length,2);
    assert.deepEqual(Array.from(result[0].events,e=>e.id),['deal0','deal1']);
  }
  assert.equal(JSON.stringify(input),original);
});
test('No grouping on missing or different identity, event overlap, alternate axes or sector conflict',()=>{
  for(const o of [{historic:true},{productAxis:true},{mode:'event'}])assert.equal(layoutRows({...input,...o}).length,2);
  for(const o of [{registeredName:''},{registeredName:'other'},{name:'other'},{href:'bad'},{history:rows[1].history},{root:'other'},{group:'other'}]){
    assert.equal(layoutRows({...input,rows:[{...rows[0],...o},rows[1]]}).length,2);
  }
});

test('Shanghai and Beijing subsidiaries can occur without the holding company',()=>{
  const id='f9d0a3641200475b9c54efff',name='上海三呆科技有限公司';
  const shanghai={...rows[0],id,href:'company.html?id='+id,name,registeredName:name};
  const both=[rows[1],shanghai];
  assert.equal(layoutRows({...input,rows:both})[0].members.length,2);
  assert.equal(layoutRows({...input,rows:[...both,{...rows[0],root:'other'}]}).length,2);
});
