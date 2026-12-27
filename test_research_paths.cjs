const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const tax={roots:{ai:'人工智能'},branches:{},activity:{ai:['具身智能','内容工具']},facets:{ai:{}}};
const one='a'.repeat(24),two='b'.repeat(24),cid='c'.repeat(24);
const act=(inst,deal,stage,day)=>[inst,'机构 '+inst,day,'具身智能',[],'deal.html?id='+deal,'同名公司',stage,'',0,cid];
const data={'answer-version':{version:'test'},'answer-taxonomy':tax,today:{through:'2026-12-25'},
 'answer-activity-topic-embodied':[act(one,'1','天使轮','2026-11-30'),act(one,'2','天使+轮','2026-12-02'),
 act(one,'3','种子轮','2026-12-15'),act(two,'1','Angel','2026-11-30'),act(two,'4','Pre-A轮','2026-12-18')]};
const window={};
vm.runInNewContext(fs.readFileSync('answer-work.js','utf8'),{window,URLSearchParams,location:{search:''},document:{getElementById:()=>null},fetch:async key=>{const r=data[key.split('?')[0].slice(8,-5)];return {ok:!!r,json:()=>r}}});
test('精确轮次先于机构去重，保留联投和来源链接',async()=>{
 const spec=(await window.answerWorkResolve('近一年投过具身智能天使轮的机构')).spec;
 assert.equal(spec.conditions.days,365);assert.equal(spec.conditions.sector,'具身智能');
 assert.equal(spec.conditions.roundGroup,'angel');assert.equal(spec.conditions.memberScope,'research');
 const result=await window.answerWorkEvaluate(spec);
 assert.equal(result.rows.length,2);assert(result.complete);
 for(const r of result.rows){assert.equal(r.evidenceHref,'deal.html?id=1');assert.equal(r.companyHref,'company.html?id='+cid)}
 spec.conditions.roundGroup='early';assert.deepEqual([...(await window.answerWorkEvaluate(spec)).rows.map(x=>x.stage)],['Pre-A轮','种子轮']);
 spec.conditions.roundGroup='angelPlus';assert.equal((await window.answerWorkEvaluate(spec)).rows[0].stage,'天使+轮');
 spec.conditions.roundGroup='angel';spec.conditions.days=7;assert.equal((await window.answerWorkEvaluate(spec)).rows.length,0);
});
test('完整标签、不同轮次和未识别方向',async()=>{
 const parse=window.answerWorkParse;
 for(const [label,key] of [['天使轮','angel'],['Pre-A轮','preA'],['A轮','aExact'],['种子轮','seed'],['天使+轮','angelPlus']]){
  const s=parse('近30天投过具身智能'+label+'的机构');assert.equal(s.conditions.sector,'具身智能');assert.equal(s.conditions.roundGroup,key);
 }
 assert.equal((await window.answerWorkResolve('投过内容工具的机构')).spec.conditions.sector,'内容工具');
 assert.equal((await window.answerWorkEvaluate(parse('近一年投过未核实方向的机构'))).unrecognized,'未核实');
});
test('同名项目保留不同材料类型，精确产品名可直达',async()=>{
 const row=['Galbot ET1',[],'product','p','CES','innovation.html#p'];
 data['answer-suggest-103']=[row];
 const result=await window.answerWorkResolve('Galbot ET1');
 assert.equal(result.mode,'direct');
 assert.equal(result.options[0].href,row[5]);
 data['answer-suggest-103'].push([row[0],[],'paper','p','AI','papers.html?id=p']);
 const multi=await window.answerWorkResolve('Galbot ET1');
 assert.equal(multi.mode,'ambiguous');
 assert.equal(multi.options.length,2);
});
