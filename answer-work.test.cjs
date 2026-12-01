const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');
const {test} = require('node:test');

function browser(records, watches = []) {
  const window = {};
  const scope = {
    window, location: {search:''}, URLSearchParams, Intl, Date, document:{getElementById:()=>null},
    fetch:async path=>{
      const key=path.replace(/^records\//,'').replace(/\.json$/,'');
      return {ok:key in records,json:async()=>records[key]};
    },
    faStore:{listResearch:async()=>watches}
  };
  runInNewContext(readFileSync(__dirname+'/answer-work.js','utf8'),scope);
  return window.answerWorkEvaluate;
}
const common = {'answer-taxonomy':{roots:{robot:'机器人与自动化'},branches:{robotics:['robot','机器人']},facets:{}},'answer-version':{version:'isolated-test'}};
test('资金交集同时要求管理人历史案例、已披露募集和原币，未知与相反披露独立', async()=>{
  const f={kind:'fund',currency:'CNY',name:'隔离基金',managerId:'m',managerName:'隔离管理人',raisingDate:'2020-01-01',href:'capital.html?id=f'};
  const evaluate=browser({...common,'institution-directory':{rows:[['隔离管理人','m',0,'',[],1,'',[0]]],scopePaths:[['机器人与自动化','',['robotics']]]},
    'capital-index':[{...f,id:'a'},{...f,id:'b',currency:'USD'},{...f,id:'c',raisingDate:''}]});
  const result=await evaluate({mode:'capital',conditions:{sector:'机器人',currency:'CNY',raising:true}});
  assert.equal(result.rows.length,1);assert.equal(result.rows[0].entityId,'a');assert.equal(result.unknown,1);
  assert.equal(result.removals['fund:b'].kind,'excluded');
});
test('失败的资金索引使快照不完整，缺失记录不视为退出',async()=>{
  const evaluate=browser(common);
  const result=await evaluate({mode:'capital',conditions:{sector:'机器人'}});
  assert.equal(result.complete,false);assert.equal(result.rows.length,0);assert.equal(Object.keys(result.removals).length,0);
});
test('在同一赛道内仅有明确更新后的分类可作为重分类依据',async()=>{
  const evaluate=browser({...common,'answer-players-robot':[['a','隔离玩家','工业机器人','',[]],['b','方向待补','','',[]]]});
  const result=await evaluate({mode:'sector',conditions:{sector:'robot',sub:'灵巧手'}},{rows:[{id:'company:a'},{id:'company:b'},{id:'company:c'}]});
  assert.equal(result.removals['company:a'].kind,'reclassified');
  assert.equal(Object.keys(result.removals).length,1);
});
test('关注范围为空时不会把全站客户报道作为关注公司的进展',async()=>{
  const evaluate=browser({...common,'answer-research':{weekly:{title:'客户',events:[]}}});
  const result=await evaluate({mode:'evidence',conditions:{q:'关注的灵巧手公司客户验证',focus:'灵巧手'}},{rows:[{id:'research:old',facts:{关联公司:'lost'}}]});
  assert.equal(result.rows.length,0);assert.equal(result.removals['research:old'].kind,'excluded');
});
