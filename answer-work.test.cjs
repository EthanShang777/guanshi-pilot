const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');
const {test} = require('node:test');

function browser(records, watches = [], industryLayout) {
  const window = {};
  const scope = {
    window, location: {search:''}, URLSearchParams, Intl, Date, document:{getElementById:()=>null},
    fetch:async path=>{
      const key=path.replace(/^records\//,'').replace(/\.json$/,'');
      return {ok:key in records,json:async()=>records[key]};
    },
    faStore:{listResearch:async()=>watches},industryLayout:industryLayout?{...require('./industry-layout'),...industryLayout}:industryLayout
  };
  runInNewContext(readFileSync(__dirname+'/answer-work.js','utf8'),scope);
  return Object.assign(window.answerWorkEvaluate,{parse:window.answerWorkParse,intent:window.answerWorkIntent,resolve:window.answerWorkResolve});
}
const common = {'answer-taxonomy':{roots:{robot:'机器人与自动化'},branches:{robotics:['robot','机器人']},facets:{}},'answer-version':{version:'isolated-test'}};
test('旧产业分组链接继续命中迁移后的公司，新产品分组保持独立',async()=>{
  const map={roots:{ai:'人工智能'},sourceRoots:{ai:'人工智能'},rows:{ai:{
    '基础大模型':['人工智能','基础与专用模型','基础大模型',[],[],[]],
    '端侧模型部署平台':['人工智能','模型工程与运行','模型部署',[],[],[]],
    'AI编程工具':['人工智能','应用软件与智能体','编程工具',[],[],[]]
  }},legacyGroups:{ai:{'基础大模型':'模型与计算平台','端侧模型部署平台':'模型与计算平台'}}};
  const evaluate=browser({...common,'answer-players-ai':[
    ['a','模型公司','基础大模型','',[]],['b','工程公司','端侧模型部署平台','',[]],['c','工具公司','AI编程工具','',[]]
  ],'industry-current-events-ai':[]},[],{mapping:async()=>map,classify:require('./industry-layout').classify});
  const old=await evaluate({mode:'industry',conditions:{id:'ai',group:'模型与计算平台'}});
  assert.equal(old.complete,true);assert.deepEqual(Array.from(old.rows,r=>r.entityId),['a','b']);
  const current=await evaluate({mode:'industry',conditions:{id:'ai',group:'模型工程与运行'}});
  assert.deepEqual(Array.from(current.rows,r=>r.entityId),['b']);
});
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

test('关注证据问题保留未识别的客户条件并区分滚动披露窗口',async()=>{
  const evaluate=browser({...common,'answer-research':{}});
  const spec=evaluate.parse('关注的灵巧手公司近七天出现了哪些新的客户验证证据，仅限苏州试点？');
  assert.equal(spec.conditions.days,7);assert.equal(spec.conditions.focus,'灵巧手');
  assert.equal(spec.conditions.residual,'仅限苏州试点');
  const snapshot=await evaluate(spec);assert.match(snapshot.windowStart,/^\d{4}-\d{2}-\d{2}$/);
  assert.equal(evaluate.parse('关注的灵巧手公司出现了哪些新的客户验证证据').conditions.residual,'');
});
test('旧细分链接匹配两个同义原词，保留复合方向与旧结果事实',async()=>{
  const tax={...common['answer-taxonomy'],equivalents:{robot:{'机器人灵巧手':'灵巧手'}}};
  const evaluate=browser({...common,'answer-taxonomy':tax,'answer-players-robot':[
    ['a','原公司','机器人灵巧手','',[]],['b','第二家公司','灵巧手','',[]],['c','复合公司','机器人灵巧手与执行器','',[]]]});
  const spec={mode:'sector',conditions:{sector:'robot',sub:'机器人灵巧手'}};
  const result=await evaluate(spec,{version:'old-catalog',rows:[{id:'company:a'}]});
  assert.deepEqual(Array.from(result.rows,r=>r.entityId),['a','b']);
  assert.equal(result.rows[0].facts.业务方向,'机器人灵巧手');
  assert.equal(result.rows[1].changeKind,'reclassified');
  assert.equal(Object.keys(result.removals).length,0);
});

test('直接路由按精确身份消歧，概念优先于名称包含，文章提及不进入消歧',()=>{
  const {intent}=browser(common);
  const rows=[['公司甲',['别名甲'],'company','one','城市甲',''],['公司甲分公司',[],'company','two','',''],
    ['技术进展',['technical-progress'],'sector','topic-technical','研究赛道',''],['技术进展科技',[],'company','three','',''],
    ['公司甲投资报告',[],'research','report','','']];
  assert.equal(intent('别名甲',rows).options[0].id,'one');
  assert.equal(intent('公司甲商业模式',rows).options[0].href,'company.html?id=one#business');
  assert.equal(intent('技术进展',rows).options[0].id,'topic-technical');
  assert.equal(intent('公司甲',rows).options.length,1);
  assert.equal(intent('公司甲',[...rows,['另一法人',['公司甲'],'company','four','城市乙','']]).mode,'ambiguous');
  assert.equal(intent('公司',rows).mode,'unknown');
});
test('同一管理与出资机构只返回统一机构页，直接定位出资身份',()=>{
  const {intent}=browser(common);
  const same=[['出资方',[],'institution','one','创投机构',''],['出资方',[],'institution','one','基金出资方','institution.html?id=one&view=capital&role=lp']];
  const r=intent('出资方',same);assert.equal(r.mode,'direct');assert.equal(r.options.length,1);assert.match(r.options[0].href,/role=lp/);
});
test('中英文名、工商名和带引号的融资标题都指向同一档案，保留同名消歧',async()=>{
  const row=['极目天舒GEMTRIX',['极目天舒','GEMTRIX','上海极目天舒科技有限公司'],'company','same','机器人',''];
  const input={...common};
  for(const k of [1,10,103])input['answer-suggest-'+k]=[row];
  const app=browser(input);
  for(const q of ['极目天舒','上海极目天舒科技有限公司','ＧＥＭＴＲＩＸ','gemtrix']){
    const r=await app.resolve(q);assert.equal(r.mode,'direct');assert.equal(r.options[0].href,'company.html?id=same');
  }
  const headline='复旦系物理 AI 公司「极目天舒」获数千万元天使投资，纯视觉端侧大脑开辟规模化落地新路径';
  for(const q of ['极目天舒融资','GEMTRIX 融资',headline]){
    assert.equal((await app.resolve(q)).options[0].href,'company.html?id=same#financing');
  }
  input['answer-suggest-1']=[row,['极目天舒',[],'company','other','医疗','']];
  assert.equal((await browser(input).resolve(headline)).mode,'ambiguous');
});
test('名称中段只作候选，按公司去重并排除同一分片的无关名称',async()=>{
  const term='星云科技', bucket=(term.codePointAt(0)*31+term.codePointAt(1))%256;
  const input={...common,['answer-suggest-'+(term.codePointAt(0)%128)]:[],
    ['answer-terms-'+bucket]:[['x','上海星云科技有限公司','',['2026']],['x','上海星云科技有限公司','星云科技旧称',[]],
      ['y','云图','深圳星云科技有限公司',['2024']],['z','无关公司','',['2024']]]};
  for(const q of [term,term+'融资']){
    const result=await browser(input).resolve(q);
    assert.equal(result.mode,'unknown');
    assert.deepEqual(Array.from(result.options,o=>o.id),['x','y']);
    assert.equal(result.options[1].href.endsWith('#financing'),q!==term);
  }
});
test('历史投资集合必须有范围内具名案例和对应投资事件，不能按当前基金的募集额推断',async()=>{
  const today=new Date().toISOString().slice(0,10);
  const evaluate=browser({...common,'answer-activity-robot':[['i','投资方',today,'',['robotics'],'deal.html?id=d','公司乙'],['out','旧投资方','2010-01-01','',['robotics'],'deal.html?id=old','公司甲']]});
  const spec=evaluate.parse('近一年投过机器人的机构');assert.equal(spec.mode,'portfolio');assert.equal(spec.conditions.sector,'机器人');
  const snapshot=await evaluate(spec);assert.equal(snapshot.rows.length,1);assert.equal(snapshot.rows[0].evidenceHref,'deal.html?id=d');
});
test('机构简称和带角色的疑似同名记录可并列选择，不合并ID',()=>{
  const {intent}=browser(common);
  const rows=['石药国方','石药国方基金领投','石药国方医药基金'].map((name,i)=>[name,[],'institution',String(i),'','']);
  assert.equal(intent('石药国方',rows).mode,'ambiguous');
  assert.equal(intent('石药国方',rows).options.length,2);
  assert.equal(intent('石药国方医药基金',rows).mode,'direct');
});
test('按方向反查机构，跨行业去重并保留最近披露，排除相邻行业',async()=>{
  const evaluate=browser({...common,'answer-taxonomy':{roots:{air:'航空航天',other:'工业'},branches:{},
    facets:{air:{商业运载火箭:1,无人机:1,卫星测运控:1},other:{商业航天:1}}},
    'answer-activity-air':[['a','甲','2020-01-01','商业运载火箭',[],'old','火箭公司'],['b','乙','2022-01-02','无人机',[],'other','飞行公司'],['c','丙','2021-01-01','卫星测运控',[],'sat','测控公司']],
    'answer-activity-other':[['a','甲','2023-01-01','商业航天',[],'new','航天公司']]});
  for(const q of ['商业航天方向的投资机构有哪些？','哪些机构投过商业航天','商业航天','商业航天投资机构']){
    const {spec}=await evaluate.resolve(q);
    assert.equal(spec.conditions.sector,'商业航天');
    assert.deepEqual(Array.from((await evaluate(spec)).rows,r=>r.evidenceHref),['new','sat']);
  }
  assert.deepEqual(Array.from((await evaluate(evaluate.parse('测运控领域的机构'))).rows,r=>r.evidenceHref),['sat']);
});
test('方向问法支持语序变化、时间、口语与精确基金名称',async()=>{
  const name='产业发展基金';
  const evaluate=browser({...common,['answer-suggest-'+(name.codePointAt(0)%128)]:[[name,[],'institution','i','','']]});
  for(const q of ['谁投过商业航天？','商业航天有哪些机构在投','帮我找一下投过商业航天的基金','商业航天 机构','商业航天谁在看','请问哪些VC布局了商业航天赛道']){
    assert.equal(evaluate.parse(q).conditions.sector,'商业航天',q);
  }
  assert.equal(evaluate.parse('近半年哪些机构投过卫星通信').conditions.days,183);
  assert.equal((await evaluate.resolve(name)).mode,'direct');
});
test('先按参投轮次筛选，再取机构最近案例，债务和战略融资单列',async()=>{
  const evaluate=browser({...common,'answer-activity-robot':['天使++轮','Pre-A+轮','A3轮','B轮','Series D','债务融资','战略轮',''].map((stage,i)=>
    ['inst','同一机构','2025-01-0'+(i+1),'',['robotics'],'deal.html?id='+i,'公司',stage])});
  for(const [roundGroup,stage] of [['early','Pre-A+轮'],['a','A3轮'],['b','B轮'],['late','Series D'],['strategic','战略轮'],['debt','债务融资'],['other','未披露'],['','未披露']]){
    const spec=evaluate.parse('哪些机构投过机器人');
    spec.conditions.roundGroup=roundGroup;
    const result=await evaluate(spec);
    assert.equal(result.rows[0].stage,stage);
    assert.equal(result.rows.length,1);
  }
});
test('轮次多选取并集，同一机构只取最新匹配案例，清空恢复不限',async()=>{
  const evaluate=browser({...common,'answer-activity-robot':[
    ['x','甲','2025-01-01','',['robotics'],'early','公司甲','天使轮'],
    ['x','甲','2025-02-01','',['robotics'],'a','公司乙','A轮'],
    ['x','甲','2025-03-01','',['robotics'],'late','公司丙','D轮'],
    ['y','乙','2025-01-01','',['robotics'],'seed','公司丁','种子轮']]});
  const spec=evaluate.parse('哪些机构投过机器人');
  for(const [key,expected] of [['early,a',['a','seed']],['a,early,a',['a','seed']],['a',['a']],['',['late','seed']]]){
    spec.conditions.roundGroup=key;
    assert.deepEqual(Array.from((await evaluate(spec)).rows,r=>r.evidenceHref),expected);
  }
});

test('融资问句保留方向与时间，不能把未识别的其他条件当作已处理',async()=>{
  const work=browser({...common,'answer-suggest-0':[]});
  for (const [q,days] of [['最近一个月有哪些具身智能公司融资？',30],['近 7 天具身智能融资',7],['具身智能过去90天有哪些公司获投',90]]){
    const r=await work.resolve(q);
    assert.equal(r.mode,'funding');assert.equal(r.sector,'topic-embodied-intelligence');assert.equal(r.days,days);
  }
  assert.equal((await work.resolve('近一个月机器人与自动化有哪些公司融资？')).sector,'robot');
  assert.equal((await work.resolve('近30天有哪些公司融资？')).options[0].href,'search.html?days=30');
  assert.equal((await work.resolve('融资交叉检索')).options[0].href,'search.html');
  assert.equal((await work.resolve('全部周报')).options[0].href,'reports.html#archive');
  const other='近30天上海具身智能公司融资';
  const app=browser({...common,['answer-suggest-'+(other.codePointAt(0)%128)]:[]});
  assert.notEqual((await app.resolve(other)).mode,'funding');
});

test('deal overview and investor filters use only the current company sector, keeping disclosure evidence', async()=>{
  const id='a'.repeat(24), cid='b'.repeat(24);
  const source=readFileSync('master-detail.js','utf8');
  for (const state of ['unknown','verified','unavailable']) {
    const element=tag=>({tag,dataset:{},textContent:'',children:[],attributes:{},
      setAttribute(name,value){this.attributes[name]=String(value);},
      append(...kids){this.children.push(...kids);}});
    const root=element('section');
    root.dataset.kind='deal';
    const row={key:id,company:'样本',companyHref:'company.html?id='+cid,sector:'原行业',sub:'原方向',
      sectorEvidence:{primary:'原行业',secondary:'原方向'},parties:[['机构','institution.html?id='+'c'.repeat(24)]],
      sources:[],reports:[],day:'2026-12-21'};
    const records={'deal-aa':{[id]:row},'company-bb':{[cid]:{registeredName:'样本有限公司'}},
      'company-overview-bb':{[cid]:{recentBusiness:{text:'生产部件。'}}},
      'primary-b':{[cid]:state==='unknown'?['unknown','待归类','待细分','']:['test','工业','零部件','驱动器']}};
    const heading=element('h1');
    const document={createElement:element,querySelector:s=>s==='#record'?root:s==='h1'?heading:null};
    await runInNewContext(source,{document,URL,URLSearchParams,location:{href:'https://example.org/deal.html?id='+id,search:'?id='+id},
      fetch:async path=>{
        const key=path.slice(8,-5);
        if((state==='unavailable' && key==='primary-b')||key==='answer-briefs')throw Error('network');
        return {ok:key in records,json:async()=>records[key]};
      }});
    function text(node){return typeof node==='string'?node:node.textContent+node.children.map(text).join('');}
    const visible=root.children.filter(n=>n.tag!=='details').map(text).join('');
    assert.equal(heading.children[0].href,row.companyHref);
    assert.equal(text(heading),row.company);
    assert.doesNotMatch(visible,/原行业|原方向|加载失败/);
    assert.ok(root.children.some(n=>n.tag==='nav'&&n.attributes['aria-label']==='引用本次披露'));
    assert.match(visible,/生产部件/);
    assert.match(text(root.children.find(n=>n.tag==='details')),/原行业.*原方向/);
    if(state==='verified')assert.match(visible,/工业 · 零部件 · 驱动器.*只看工业/);
    else {
      assert.doesNotMatch(visible,/只看/);
      assert.match(visible,state==='unknown'?/待归类/:/赛道暂不可用/);
    }
  }
});

test('商业航天用机构索引实际方向，排除航空和混合组',async()=>{
  const rows=['航天被动热控材料','可回收火箭','卫星平台','消防无人机','航空航天','航空发动机'].map((d,i)=>
    [String(i),'机构'+i,'2026-12-'+(17+i),d,[],'deal'+i,'公司'+i,'天使轮',i===5?'飞行与在轨服务':'']);
  const evaluate=browser({...common,'answer-taxonomy':{roots:{aerospace:'航空航天'},branches:{},facets:{},
    activity:{aerospace:rows.map(e=>e[3])}},'answer-activity-aerospace':rows});
  const result=await evaluate(evaluate.parse('商业航天'));
  assert.equal(result.complete,true);
  assert.deepEqual(Array.from(result.rows,r=>r.evidenceHref),['deal2','deal1','deal0']);
});

test('当前赛道、组名与历史同名方向在反查中保留完整名称和对应范围',async()=>{
  const tax={roots:{finance:'金融',media:'文娱传媒'},primary:{'v2-finance':'金融与保险','v2-media':'内容娱乐与社交'},
    branches:{},facets:{},activity:{media:['在线教育','金融','内容制作与发行'],finance:['投资与财富管理']}};
  const evaluate=browser({...common,'answer-taxonomy':tax,
    'answer-activity-media':[['a','甲','2026-12-01','在线教育',[],'a','甲公司','A轮','内容制作与发行'],
      ['b','乙','2026-12-02','金融',[],'b','乙公司','种子轮','',1]],
    'answer-activity-finance':[['c','丙','2026-12-03','投资与财富管理',[],'c','丙公司','B轮','投资与财富管理']]});
  for(const [name,ids] of [['内容娱乐与社交','ba'],['内容制作与发行','a'],['在线教育','a'],['投资与财富管理','c'],['金融','cb'],['金融与保险','c']]){
    for(const query of [name+'投资机构',name+'方向的投资机构','哪些机构投过'+name]){
      const {spec}=await evaluate.resolve(query);
      assert.equal(spec.conditions.sector,name,query);
      assert.equal((await evaluate(spec)).rows.map(e=>e.entityId).join(''),ids,query);
    }
  }
});
