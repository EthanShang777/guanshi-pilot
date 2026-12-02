const {test}=require('node:test'),assert=require('node:assert/strict');
const {stageColumn,prepare}=require('./industry-layout');
test('轮次保留真实阶段、多轮合计与未披露',()=>{
  for(const [raw,expected] of Object.entries({'天使+轮':'种子/天使','Pre-Seed轮':'种子/天使','Pre-A+轮':'Pre-A/A','A轮战略投资':'Pre-A/A','B2轮':'B','Pre-C轮':'C 及以后','IPO':'其他','多轮合计':'其他','上市后融资':'其他','':'未披露'}))assert.equal(stageColumn(raw),expected,raw);
});
test('公司和事件分别按稳定ID去重',()=>{
const rows=[{id:'x',events:[{id:'1',stage:'A轮'}]},{id:'x',events:[{id:'1',stage:'A轮'},{id:'2',stage:'B轮'}]}];assert.equal(prepare(rows,'company').length,1);assert.deepEqual(prepare(rows,'event').map(e=>e.stage),['A轮','B轮']);
});
test('叙述次序、后段轮次与跨段合计',()=>{
for(const [raw,expected] of [['战略投资（A轮）','Pre-A/A'],['J轮','C 及以后'],['Pre-A轮、A轮两轮合计','Pre-A/A'],['A轮、B轮合计','其他']])assert.equal(stageColumn(raw),expected);
});
test('主方向出现冲突需明确待定位',()=>{
const paths=[{id:'a',root:'制造',group:'装备'},{id:'a',root:'制造',group:'材料'}];assert.equal(prepare(paths,'company')[0].group,'业务方向待定位');assert.deepEqual(prepare(paths,'company'),prepare(paths.reverse(),'company'));
});
test('无日期和同日不同轮次不能推断最近轮',()=>{
const {latestStage}=require('./industry-layout'),events=[['','','2026-01-01','A轮'],['','','','B轮']];
assert.equal(latestStage(events)[1],'未披露');events[1][2]='2026-01-01';assert.equal(latestStage(events.reverse())[1],'未披露');events[0][2]='2026-01-02';assert.equal(latestStage(events)[1],'B轮');
});
test('同一矩阵内按独立档案消歧，唯一名与同一公司多次参与无副标签',()=>{
  const {identityHints}=require('./industry-layout');
  const rows=[{id:'a1111',name:'甲',registeredName:'公司甲',location:'上海市'},{id:'a1112',name:'甲'},
    {id:'b1111',name:'乙'},{id:'b1111',name:'乙'},{id:'c1111',name:'丙'},{id:'c1112',name:'丙'}];
  assert.deepEqual([...identityHints(rows)],[['a1111','公司甲 · 上海市'],['a1112','主体待核'],['c1111','主体待核 · 档案 c1111'],['c1112','主体待核 · 档案 c1112']]);
});
