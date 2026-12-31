const {test}=require('node:test');
const assert=require('node:assert/strict');
const {productFacts,productDirection,productSources,classify,companyClassification,matchingPaths,classificationLabel}=require('./industry-layout');

test('核准的多项产品各自筛选，技术与场景不能跨产品凑条件',()=>{
  const base={root:'人工智能',rootId:'ai',group:'待细分',direction:'',raw:'原有复合描述',technology:[],scenarios:[]};
  const evidence=[{id:'e1',url:'https://example.com/product'},{id:'e2',url:'https://example.com/pipeline'}];
  const products=[
    {id:'p1',rootId:'ai',group:'应用软件与智能体',direction:'药物研发软件',productName:'设计平台',description:'我们提供药物设计软件。',pathVerified:true,factsVerified:true,evidenceRefs:['e1'],technology:['分子生成'],scenarios:['药物设计']},
    {id:'p2',rootId:'ai',group:'自研资产与研发服务',direction:'自研药物资产',productName:'自研管线',description:'我们拥有自主研发的药物管线。',pathVerified:true,factsVerified:true,evidenceRefs:['e2'],technology:['抗体设计'],scenarios:['临床开发']}
  ];
  const entry={status:'multi_business',products,evidence,verifiedAt:'2026-12-13T00:00:00Z'};
  const map={roots:{ai:'人工智能'},companyClassifications:{a:entry}};
  const row=companyClassification(map,'a',base);
  assert.equal(row.group,'多项业务');assert.equal(row.raw,base.raw);assert.equal(row.businessPaths.length,2);
  assert.equal(matchingPaths(row,{tech:'分子生成',scene:'临床开发'}).length,0);
  assert.equal(matchingPaths(row,{group:'自研资产与研发服务',scene:'临床开发'}).length,1);
  const facts=productFacts(row,null,null,{archive:'error',brief:'error'});
  assert.equal(facts.business.items.length,2);assert.equal(facts.commercial.state,'error');
  assert.deepEqual(facts.business.items.map(p=>p.sources[0].url),evidence.map(e=>e.url));
  const chosen=matchingPaths(row,{group:'应用软件与智能体'});
  const archive={research:{fields:{business:[
    {classificationProductId:'p2',text:'B产品面向临床医院客户。',sources:[evidence[1].url]},
    {text:'公司另一业务面向医院客户。',sources:[evidence[1].url]}],
    technology:[{text:'B产品采用抗体设计技术。',sources:[evidence[1].url]}]}}};
  const chosenFacts=productFacts({...row,businessPaths:chosen,technology:chosen[0].technology,scenarios:chosen[0].scenarios},archive);
  assert.equal(chosenFacts.business.items.length,1);
  assert.deepEqual(chosenFacts.technology.sources.map(s=>s.url),[evidence[0].url]);
  assert.deepEqual(chosenFacts.customers.sources.map(s=>s.url),[evidence[0].url]);
  assert.equal(chosenFacts.technology.text,'分子生成');
  assert.equal(chosenFacts.customers.text,'药物设计');
  const failed={...entry,status:'fetch_error',usingLastVerified:true};
  assert.match(classificationLabel(failed),/沿用已核资料.*来源读取失败/);
  assert.equal(productFacts({...row,automaticClassification:failed}).business.items.length,2);
  assert.equal(base.group,'待细分');
});

test('产品列表保留原业务描述，缺少研究不从融资阶段推断客户或商业化',()=>{
  const row={raw:'AI视频生成',group:'视觉与内容工具',direction:'',stage:'C轮',latest:'2026-12-01',name:'某某工业大模型'};
  assert.deepEqual(productDirection(row),{text:'AI视频生成',label:'原业务标签'});
  const facts=productFacts(row,{},null);
  for(const field of ['business','customers','technology','commercial'])assert.equal(facts[field].state,'missing');
});

test('研究原句、限制、来源和日期保留，技术与场景独立',()=>{
  const business={text:'开发编程工具。面向软件团队提供代码审查。',sources:['https://example.com/product'],limits:['客户数量未披露']};
  const technology={text:'基于检索增强生成，仍在研发。',sources:[{url:'https://example.com/technology',title:'技术说明'}],status:'研发中'};
  const commercial={text:'披露了测试客户，未披露收费收入。',sources:['https://example.com/customer'],limits:['试用不等于付费'],kind:'企业披露',date:'2026-11-18'};
  const facts=productFacts({scenarios:['代码审查'],technology:['检索增强生成']},{research:{asOf:'2026-11-20',fields:{business:[business],technology:[technology],commercial:[commercial]}}});
  assert.equal(facts.business.text,business.text);
  assert.equal(facts.customers.text,'面向软件团队提供代码审查。');
  assert.deepEqual(facts.customers.limits,business.limits);
  assert.equal(facts.customers.facets.text,'代码审查');
  assert.equal(facts.technology.text,technology.text);
  assert.equal(facts.technology.status,'研发中');
  assert.equal(facts.technology.date,'2026-11-20');
  assert.deepEqual(facts.technology.sources,technology.sources);
  assert.deepEqual(facts.commercial.limits,['试用不等于付费']);
  assert.equal(facts.commercial.text,commercial.text);
  assert.equal(facts.commercial.kind,'企业披露');
  assert.equal(facts.commercial.date,'2026-11-18');
});

test('已核归类在补充读取失败时仍可用，读取失败与未收录分开',()=>{
  const row={raw:'具身智能',topicClassification:{status:'产品资料已核',basis:'向制造客户提供柔性工业工作站，实现质检和分拣。',asOf:'2026-12-02',reviewedOn:'2026-12-03',sources:['https://example.com/workstation'],tags:{technology:['多模态感知'],scenarios:['工业','质检','分拣']}}};
  const failed=productFacts(row,null,null,{archive:'error',brief:'ready'});
  assert.equal(failed.business.text,row.topicClassification.basis);
  assert.equal(failed.customers.facets.text,'工业 / 质检 / 分拣');
  assert.equal(failed.technology.text,'多模态感知');
  assert.equal(failed.commercial.state,'error');
  assert.equal(failed.classification.reviewedOn,'2026-12-03');
  assert.equal(productFacts(row,{},{}).commercial.state,'missing');
  assert.equal(productFacts({},null,null,{archive:'loading',brief:'loading'}).business.state,'loading');
});

test('证据链接过滤危险协议、带凭证URL，保留本地档案来源',()=>{
  const sources=productSources(['javascript:alert(1)','data:text/html,a','https://user:secret@example.com','https://example.com/evidence','https://example.com/evidence','deal.html?id=abc']);
  assert.equal(sources.length,2);
  assert.equal(sources[0].url,'https://example.com/evidence');
  assert.match(sources[1].url,/\/deal\.html\?id=abc$/);
});

test('分类保留旧产品组用于旧筛选链接兼容',()=>{
  const map={roots:{ai:'人工智能'},sourceRoots:{},rows:{ai:{AI编程:['人工智能','开发者工具','AI编程',[]]}},legacyGroups:{ai:{AI编程:'待细分'}}};
  assert.equal(classify(map,'ai','AI编程').legacyGroup,'待细分');
  assert.equal(classify(map,'ai','未知方向').legacyGroup,'');
});

// A small DOM fixture exercises fetch boundaries and pagination without a browser
// or third-party package. It deliberately omits layout and styling assertions.
class Element{
  constructor(tag){this.tagName=tag;this.children=[];this.dataset={};this.attributes={};this.className='';this.parentNode=null;this.ownText='';}
  get textContent(){return this.ownText+this.children.map(child=>child.textContent).join('');}
  set textContent(value){this.ownText=String(value);this.children=[];}
  append(...children){for(const child of children){const el=typeof child==='string'?Object.assign(new Element('text'),{ownText:child}):child;if(el.parentNode)el.parentNode.children=el.parentNode.children.filter(item=>item!==el);el.parentNode=this;this.children.push(el);}}
  prepend(...children){this.append(...children);this.children=[...children,...this.children.filter(child=>!children.includes(child))];}
  replaceChildren(...children){this.children=[];this.ownText='';this.append(...children);}
  after(child){const parent=this.parentNode;if(!parent)return;child.parentNode=parent;parent.children.splice(parent.children.indexOf(this)+1,0,child);}
  setAttribute(key,value){this.attributes[key]=String(value);}
  addEventListener(){}
  scrollIntoView(){}
  createTHead(){const child=new Element('thead');this.append(child);return child;}
  createTBody(){const child=new Element('tbody');this.append(child);return child;}
  insertRow(){const child=new Element('tr');this.append(child);return child;}
  insertCell(){const child=new Element('td');this.append(child);return child;}
  all(predicate){return [...(predicate(this)?[this]:[]),...this.children.flatMap(child=>child.all(predicate))];}
  querySelector(selector){return this.all(el=>selector.startsWith('.')?el.className.split(' ').includes(selector.slice(1)):el.tagName===selector)[0]||null;}
}
function environment(t,fetch){
  const keys=['document','window','location','history','fetch'],saved=new Map(keys.map(key=>[key,Object.getOwnPropertyDescriptor(globalThis,key)]));
  Object.assign(globalThis,{document:{createElement:tag=>new Element(tag)},window:{addEventListener(){}},location:new URL('https://example.com/answer-work.html?type=sector&id=ai'),history:{state:null,replaceState(state){this.state=state;}},fetch});
  t.after(()=>{for(const key of keys){const old=saved.get(key);if(old)Object.defineProperty(globalThis,key,old);else delete globalThis[key];}});
  delete require.cache[require.resolve('./industry-layout')];
  return require('./industry-layout');
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
test('分页只加载可见前缀并复用缓存，稳定ID去重，失败允许重试',async t=>{
  const calls=[],rows=Array.from({length:21},(_,index)=>({id:(index<20?'aa':'bb')+String(index).padStart(22,'0'),name:'公司'+String(index).padStart(2,'0'),group:'开发者工具',direction:'AI编程',raw:'企业代码审查软件'}));
  rows[0]={...rows[0],direction:'',raw:'面向工程团队的原始业务描述'};
  rows[1]={...rows[1],direction:'',raw:'面向开发者的另一段原始业务描述'};
  let fail=true;
  const api=environment(t,async url=>{calls.push(url);return {ok:!(url==='records/company-bb.json'&&fail),json:async()=>({})};});
  const host=new Element('div');
  await api.renderProducts(host,{rows:[...rows,rows[0]],scopeKey:'test'}).ready;
  assert.deepEqual(calls,['records/company-aa.json','records/answer-briefs.json']);
  assert.equal(host.all(el=>el.dataset.companyId).length,20);
  assert.match(host.textContent,/共 21 家/);
  assert.match(host.textContent,/原记录 · 企业代码审查软件/);
  assert.match(host.textContent,/业务说明未收录/);
  assert.deepEqual(host.all(el=>el.className==='industry-product-group').map(el=>el.children[0].children[0].textContent),['开发者工具','开发者工具 / AI编程']);
  host.all(el=>el.tagName==='button'&&el.textContent==='下一页')[0].onclick();await flush();
  assert.deepEqual(calls,['records/company-aa.json','records/answer-briefs.json','records/company-bb.json']);
  assert.equal(host.all(el=>el.dataset.companyId).length,1);
  assert.match(host.textContent,/读取失败/);
  fail=false;host.all(el=>el.tagName==='button'&&el.textContent==='重试')[0].onclick();await flush();
  assert.equal(calls.filter(url=>url==='records/company-bb.json').length,2);
  assert.doesNotMatch(host.textContent,/读取失败/);
  assert.match(host.textContent,/未收录/);
  host.all(el=>el.tagName==='button'&&el.textContent==='上一页')[0].onclick();await flush();
  assert.equal(calls.filter(url=>url==='records/company-aa.json').length,1);
});

test('旧挂载的延迟请求不会覆盖切换后的产品视图',async t=>{
  let finish;
  const delayed=new Promise(resolve=>{finish=resolve;});
  const api=environment(t,async url=>url==='records/company-dd.json'?delayed:{ok:true,json:async()=>({})});
  const host=new Element('div'),first=api.renderProducts(host,{rows:[{id:'dd'+'1'.repeat(22),name:'旧公司',raw:'旧标签'}]});
  await api.renderProducts(host,{rows:[{id:'ee'+'2'.repeat(22),name:'新公司',raw:'新标签'}]}).ready;
  finish({ok:false});await first.ready;
  assert.match(host.textContent,/新公司/);
  assert.doesNotMatch(host.textContent,/旧公司|读取失败/);
});

test('二三级只用于相同公司、主赛道及原标签的现行筛选，保留专题和历史口径',()=>{
  const map={roots:{health:'医疗健康'},rows:{health:{生物技术:['医疗健康','待细分','',[]]}},
    companyLevels:{a:0},levelPaths:[['health','生物技术','生物技术','基因编辑平台']]};
  const base=classify(map,'health','生物技术');
  const row=companyClassification(map,'a',base);
  assert.equal(matchingPaths(row,{group:'生物技术',dir:'基因编辑平台'}).length,1);
  assert.equal(companyClassification(map,'b',base).group,'待细分');
  assert.equal(companyClassification(map,'a',{...base,raw:'医药'}).direction,'');
  assert.equal(companyClassification(map,'a',{...base,rootId:'ai'}).direction,'');
  assert.equal(companyClassification(map,'a',base,true).direction,'');
  assert.equal(classify(map,'health','生物技术').direction,'');
  map.companyClassifications={a:{products:[{pathVerified:true,rootId:'health',group:'药品与生物制品',direction:'疫苗'}]}};
  assert.equal(companyClassification(map,'a',base).direction,'疫苗');
});

test('Investment themes preserve the product axis and reject incidental AI text',()=>{
  const theme=require('./industry-layout.js').investmentPath;
  const personal=leaf=>Object.freeze(['software-enterprise','软件与信息服务','个人应用',leaf]);
  const product=personal('AI伴侣产品');
  const strict=require('node:assert/strict');
  strict.deepEqual(theme(product,'ai','AI伴侣'),['ai','人工智能','AI应用','情感陪伴']);
  strict.equal(theme(personal('AIGC应用软件'),'ai','AIGC应用软件')[2],'AI应用');
  for(const label of ['Email营销平台','Retail营销系统','AI训练数据','AI服务器','非AI陪伴','AI伴侣机器人整机','AI基础软件','AI系统集成']){
    const original=personal(label);
    strict.equal(theme(original,'ai',label),original,label);
  }
  const pending=Object.freeze(['unknown','待归类','待细分','']);
  strict.equal(theme(pending,'ai','AI伴侣'),pending);
});

test('AI investment requires coherent software purpose without conflicting scope',()=>{
  const classify=require('./industry-layout.js').investmentPath;
  const eq=require('node:assert/strict').equal;
  const x=['software-enterprise','软件与信息服务','企业应用','聊天机器人'];
  eq(classify(x,'ai','AI')[2],'AI应用');
  eq(classify(x,'software-enterprise','AI'),x);
  const y=[...x.slice(0,3),'智能坐席软件'];
  eq(classify(y,'ai','金融智能坐席')[2],'AI应用');
  eq(classify(y,'ai','人工坐席'),y);
  eq(classify(y,'ai','文档识别'),y);
});
