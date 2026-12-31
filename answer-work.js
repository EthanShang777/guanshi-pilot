/* Public lookup and local query re-evaluation share the same predicates. */
(() => {
  'use strict';
  const params = new URLSearchParams(location.search);
  const cache = new Map();
  const normalize = value => String(value || '').normalize('NFKC').trim().toLowerCase();
  const searchVersion=document.getElementById('site-query')?.dataset?.index;
  const releaseVersion=document.querySelector?.('meta[name="guanshi-release"]')?.content;
  const objectId = /^[a-f0-9]{24}$/;
  const opening=window.guanshiQuery;
  const sliceVersion=document.querySelector?.('meta[name="lookup-version"]')?.content;
  const picks=new Map();
  function suggestions(q){
    const first=q.codePointAt(0),slot=first%1024;
    const fallback=()=>record('answer-suggest-'+(first%128));
    if(!sliceVersion)return fallback();
    if(!picks.has(slot))picks.set(slot,fetch('delivery/pick-'+slot+'.json?v='+sliceVersion).then(async r=>{
      const data=r.ok&&await r.json();
      if(data.revision!==sliceVersion||!Array.isArray(data.rows))throw Error();
      return data.rows;
    }).catch(()=>{picks.delete(slot);return fallback();}));
    return picks.get(slot);
  }
  async function readPublic(url){
    // A truncated or unavailable index must never be reported as an empty list.
    // One retry for a transient transport/server error, never for a missing file.
    for(let attempt=0;attempt<2;attempt++){
      let response;
      try{
        response=await fetch(url,attempt?{cache:'reload'}:{});
        if(response.ok)return await response.json();
      }
      catch(error){if(attempt||globalThis.navigator?.onLine===false)throw error;response=null;}
      if(attempt||response&&![408,500,502,503,504].includes(response.status))throw Error('公开索引暂时无法读取，请重试');
      await new Promise(done=>setTimeout(done,180));
    }
  }
  const record = key => {
    if(opening&&Object.hasOwn(opening,key))return Promise.resolve(opening[key]);
    const release=releaseVersion&&/^(?:company-overview-|company-[a-f0-9]{2}$|primary-|answer-briefs$)/.test(key);
    const revision=release?'?v='+encodeURIComponent(releaseVersion):searchVersion&&/^(?:company-overview-|sector-view-|primary-|answer-(?:topic-map-|source-links|evidence-links|primary|taxonomy|activity-|concept-|version$|players-v2-|events-v2-|terms-|suggest-|companies$))/.test(key)?'?v='+searchVersion:'';
    if (!cache.has(key)) cache.set(key, readPublic('records/'+key+'.json'+revision)
      .catch(error=>{cache.delete(key);throw error;}));
    return cache.get(key);
  };
  const url = values => 'answer-work.html?'+new URLSearchParams(Object.entries(values).filter(([,v]) => v != null && v !== ''));
  const route = (type,id,extra={}) => type==='company'?'company.html?'+new URLSearchParams({id,...extra}):url({type,id,...extra});
  const tokens = text => {
    const found = normalize(text).split(/(?:的|出现了哪些|有哪些|怎么样|如何|竞争格局|商业模式|技术瓶颈|有没有|是怎样|是什么|请分析|分析一下|解释|最近|关注|公司|新的|[\s、，,？?]+)/u).filter(t => t.length>1);
    return [...new Set(found.length ? found : [normalize(text)])].filter(Boolean);
  };
  const sectorKey=value=>normalize(value).replace(/[\s，,？?。！!、：:]+/gu,'');
  const sectorNames=new WeakMap();
  function knownSectors(tax){
    if(!sectorNames.has(tax)){
      const labels=[...Object.values(tax.primary||{}),...Object.values(tax.roots),
        ...Object.values(tax.activity||{}).flat(),...Object.values(tax.branches).map(b=>b[1])];
      sectorNames.set(tax,new Map(labels.map(v=>[sectorKey(v),v])));
    }
    return sectorNames.get(tax);
  }
  const exactStages = [
    ['angel','天使轮'],['angelPlus','天使+轮'],['seed','种子轮'],['preA','Pre-A轮'],
    ['aExact','A轮'],['bExact','B轮'],['cExact','C轮'],['dExact','D轮']
  ];
  function stageKey(text){
    const v=normalize(text).replace(/\s+/g,'').replace(/(?:首次交割|融资)$/u,'').replace(/轮$/u,'');
    return ({'天使':'angel',angel:'angel','天使+':'angelPlus','angel+':'angelPlus',
      '种子':'seed',seed:'seed','pre-a':'preA',prea:'preA','a':'aExact','b':'bExact',
      'c':'cExact','d':'dExact'})[v.replace(/^series-?/,'')]||'';
  }
  function parse(question,names) {
    const q = question.trim();
    const query=sectorKey(q);
    const spanText=query.match(/(?:近|过去|最近)(一年|半年|三个月|六个月|十二个月|[0-9]{1,3}天)/u)?.[0];
    const intent=/投资机构|投资方|投资人|创投机构|风投|机构|基金|谁.*投|投.*谁|谁.*布局|哪些.*投|投过|投了|在投|有哪些资本|谁在看|vc|\bpe\b/u;
    if((intent.test(query)||query==='商业航天')&&!/募集|新募|投资记录|人民币基金|旗下基金|对外出资|投资主线|近期投资|投了哪些公司|投过哪些公司/u.test(query)){
      // Strip one complete intent phrase at a time, preserving the inner industry name.
      const prefix=/^(?:请问|请|帮我|我想|想|查一下|看看|查查|查找|搜索|找一下|找|了解一下|列出|一下|有哪些|哪些|什么|有什么|都有|有谁|谁|有过投资|在|有|都|内|最近|目前|参与过|参与|投资机构|创投机构|投资方|投资人|机构|基金|风投|vc|pe|投资过|投过|投资了|投了|投资|布局了|布局|出手|关注|投|做|看)/u;
      const suffix=/(?:这个|相关|的|方向|领域|赛道|行业|项目|公司有哪些投资机构|投资机构|创投机构|投资方|投资人|机构|基金|风投|vc|pe|有哪些资本|都有哪些|有哪些|都有谁|哪些|有谁|是谁|谁|在投|投过|投了|投资过|布局|出手|在看|名单|列表|呢|吗|啊)$/u;
      let sector=query.replace(spanText||'','');
      let exact='';
      // Only strip a complete round token. Leave product names and unrecognised modifiers intact.
      const round=sector.match(/(?:天使\+?|种子|pre-?a|(?<![a-z0-9+\-])[abcd])轮(?:融资)?/u);
      if(round&&!names?.has(sector)){
        exact=stageKey(round[0]);
        if(exact)sector=sector.replace(round[0],'');
      }
      // Try complete catalog labels before removing words inside a business name.
      let known='';
      if(names){
        for(let left=sector;left;left=left.replace(prefix,'')){
          let candidate=left;
          while(candidate){
            if(candidate!==sector&&names.has(candidate)){known=names.get(candidate);break;}
            if(!suffix.test(candidate))break;
            candidate=candidate.replace(suffix,'');
          }
          if(known||!prefix.test(left))break;
        }
      }
      while(prefix.test(sector))sector=sector.replace(prefix,'');
      while(suffix.test(sector))sector=sector.replace(suffix,'');
      sector=known||sector;
      if((sector.length>=2&&sector!==query)||query==='商业航天'){
        const span=spanText?.replace(/^(?:最近|过去|近)/u,'');
        const days=({'一年':365,'半年':183,'三个月':90,'六个月':183,'十二个月':365})[span]||parseInt(span,10)||0;
        return {question:q,mode:'portfolio',conditions:{kind:'institution',sector,days,...(exact?{roundGroup:exact}:{}),...(sector==='具身智能'?{memberScope:'research'}:{})}};
      }
    }
    const seekingCapital = /(?:机构|基金|资金)/u.test(q) && /(?:投资记录|新募|募集|人民币基金)/u.test(q) && q.length>8;
    if (seekingCapital) {
      const conditions = {kind:'capital',sector:/机器人/u.test(q)?'机器人':'',currency:/人民币/u.test(q)?'CNY':'',
        days:/(最近|近期)/u.test(q)?90:0,raising:/(新募|募集)/u.test(q)};
      const residual = q.replace(/有机器人投资记录|机器人投资记录|最近|近期|披露|新募|募集|人民币|基金|的机构|的|[，,、\s]/gu,'');
      return {question:q,mode:'capital',conditions:{...conditions,q:residual}};
    }
    const research = /(技术瓶颈|竞争格局|商业模式|客户验证|产品进展|研究问题|证据|如何|为什么|解释)/u.test(q);
    if (/关注/u.test(q) && /客户验证/u.test(q)) {
      const focus=q.match(/关注的?(.+?)公司/u)?.[1]||'';
      const span=q.match(/(?:最近|近|过去)\s*(\d{1,3}|[一二两三四五六七八九十]+)\s*[天日]/u);
      const numbers={一:1,二:2,两:2,三:3,四:4,五:5,六:6,七:7,八:8,九:9};
      function dayCount(token){
        if(/^\d+$/.test(token))return Number(token);
        if(token.includes('十')){const [tens,ones]=token.split('十');return (numbers[tens]||1)*10+(numbers[ones]||0);}
        return numbers[token]||0;
      }
      const days=span?dayCount(span[1]):0;
      const residual=q.replace(span&&days?span[0]:'','').replace(/关注的?.+?公司/u,'').replace(/关注的?|出现了哪些|出现了|有哪些|哪些|新的|最新|客户验证|证据|[？?，,、\s]/gu,'');
      return {question:q,mode:'evidence',conditions:{kind:'research',q,focus,days,residual},
        timeRange:days?'滚动 '+days+' 个上海自然日':'现有已披露证据；保存后对比新增或修订',verificationPoints:['客户身份、付费、验收与交付证据'],targets:[]};
    }
    return {question:q,mode:research?'research':'search',conditions:{kind:research?'research':'all',q}};
  }
  const reportMatches = (row, words) => {
    const text = normalize([row.title,row.summary,...(row.events||[]).map(e=>e.title+' '+e.summary)].join(' '));
    return words.some(w=>text.includes(w));
  };
  const row = (type,id,label,href,details='',facts={},date='') => ({type,id:type+':'+id,entityId:id,label,href,details,facts,date});
  const rank = (item,q) => normalize(item.label)===q ? 0 : normalize(item.label).startsWith(q) ? 1 : 2;
  const match = (q,...fields) => fields.some(field=>normalize(field).includes(q));
  function canonicalDirection(tax,root,value) {
    if(root?.startsWith('topic-')){
      const labels=new Set(Object.values(tax.equivalents||{}).filter(map=>Object.hasOwn(map,value)).map(map=>map[value]));
      if(labels.size===1)return [...labels][0];
    }
    const aliases=tax.equivalents?.[root]||{};
    return Object.hasOwn(aliases,value)?aliases[value]:value;
  }
  function queryTopic(question) {
    if(/商业模式|收费/u.test(question))return /收费|付费|订阅|收入|商业模式|计费|复购|定价/u;
    if(/竞争|竞对/u.test(question))return /竞争|竞品|替代|对照|差异|对比/u;
    if(/技术瓶颈/u.test(question))return /技术|瓶颈|限制|可靠|误差|失败|性能/u;
    return null;
  }
  const roundChoices=[['','全部轮次'],['early','种子 / 天使 / Pre-A'],['a','A 轮系列'],['b','B 轮系列'],['late','C 轮及以后 / Pre-IPO'],['strategic','战略投资'],['debt','债务融资'],['other','其他 / 未披露']];
  function selectedRounds(value){
    const keys=new Set(String(value||'').split(','));
    return [...roundChoices,...exactStages].map(([key])=>key).filter(key=>key&&keys.has(key));
  }
  function roundGroup(raw){
    const value=normalize(raw).replace(/\s+/gu,'').replace(/首次交割$/u,'');
    if(/债|贷款|借款|debt|loan/u.test(value))return 'debt';
    if(/战略|strategic/u.test(value))return 'strategic';
    if(/^(?:(?:pre-?)?seed|angel|(?:pre-?)?种子|天使|pre-?(?:series)?a)[0-9+]*轮?(?:融资)?$/u.test(value))return 'early';
    if(/^pre-?ipo轮?(?:融资)?$/u.test(value))return 'late';
    const priced=value.match(/^(?:pre-?)?(?:series)?([a-h])[0-9+]*轮?(?:融资)?$/u);
    return priced?({a:'a',b:'b'}[priced[1]]||'late'):'other';
  }
  function inWindow(date,days) {
    if (!days) return true;
    const today = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date());
    const start = new Date(Date.parse(today)-Number(days-1)*86400000).toISOString().slice(0,10);
    return date>=start && date<=today;
  }
  // Share the atlas's filtered event set. The full dated ledger remains separate.
  async function primaryEvents(id){
    const rows=await record('sector-view-'+id.slice(3));
    return rows.flatMap(([cid,name,,events])=>events.map(([day,stage,amount,key])=>
      [key,name,day,stage,amount,'',[],[],cid,'unknown']));
  }
  async function industryScope(c){
    const {id,group='',dir='',sub='',scope='',domain='',tech='',scene='',form='',model=''}=c,basis=c.basis==='historical'?'historical':'current';
    const concept=/^topic-[a-z0-9-]+$/.test(id);
    const [map,tax,data]=await Promise.all([
      concept?record('answer-topic-map-'+id.slice(6)).catch(()=>industryLayout.mapping()):industryLayout.mapping(),
      concept&&!sub?{}:record('answer-taxonomy'),
      concept?record('answer-concept-'+id.slice(6)):null]);
    let players,events,title;
    if(concept){
      title=data.name;
      players=data.players;events=basis==='historical'?data.events.filter(e=>e[10]==='事件业务标签'):data.currentEvents;
    }else if(tax.primary?.[id]){
      title=tax.primary[id];
      [players,events]=await Promise.all([record('answer-players-'+id),primaryEvents(id)]);
    }else{
      if(!Object.hasOwn(map.roots,id))throw Error('赛道未收录。');
      title=map.roots[id];const roots=Object.keys(map.roots).filter(k=>map.roots[k]===title);
      [players,events]=await Promise.all([
        Promise.all(roots.map(k=>record('answer-players-'+k))).then(rows=>rows.flat()),
        Promise.all(roots.map(k=>basis==='historical'?record('answer-events-'+k):fetchIndustry('industry-current-events-'+k))).then(rows=>rows.flat())]);
    }
    function included(path,branches,deep=true){
      if(sub){if(tax.primary?.[id]&&(sub===path.direction||sub===path.group))return !deep||industryLayout.matchingPaths(path,c).length>0;if(scope==='branch'){if(!branches.includes(sub))return false;}
        else if(canonicalDirection(tax,id,path.raw)!==canonicalDirection(tax,id,sub))return false;}
      return !deep||industryLayout.matchingPaths(path,c).length>0;
    }
    const embodied=id==='topic-embodied-intelligence';
    const current=new Map(players.map(p=>{
      const path=industryLayout.classify(map,p[5]||id,p[2]);
      const topicClassification=embodied?data.classifications?.[p[0]]:null;
      const projection=topicClassification?{root:'具身智能',group:topicClassification.group,direction:topicClassification.direction,...topicClassification.tags,topicClassification}:{};
      const currentPath=tax.primary?.[id]?{...path,root:title,rootId:id,group:p[7],direction:p[8]}:industryLayout.companyClassification(map,p[0],{...path,...projection},embodied);
      return [p[0],{...currentPath,id:p[0],name:p[1],location:p[3],registeredName:p[6],branches:p[4]}];
    }));
    const available=[],rows=[],selected=new Map(),seenEvents=new Set(),filtered=[];
    if(basis==='current'){
      for(const r of current.values())if(included(r,r.branches,false)){
        available.push(...industryLayout.businessPaths(r));if(included(r,r.branches)){
          const shown=industryLayout.summarizePaths(r,industryLayout.matchingPaths(r,c));
          rows.push(shown);selected.set(r.id,shown);
        }
      }
    }
    for(const e of events){
      const history=industryLayout.classify(map,e[9]||id,e[5]),company=e[8];
      let shown;
      if(basis==='historical'){
        if(!included(history,e[6],false))continue;
        const path=embodied?(current.get(company)||{...history,root:'具身智能',group:'业务待确认',direction:'',technology:[],scenarios:[],forms:[],models:[]}):history;
        available.push(path);if(!included(path,e[6]))continue;
        const k=embodied?company:company+'|'+history.root+'|'+history.group+'|'+history.direction;
        if(company&&!selected.has(k)){
          const r={...path,id:company,name:current.get(company)?.name||e[1],location:current.get(company)?.location,registeredName:current.get(company)?.registeredName};rows.push(r);selected.set(k,r);
        }
        shown=path;
      }else{
        shown=selected.get(company);if(!shown)continue;
      }
      if(!seenEvents.has(e[0])){seenEvents.add(e[0]);filtered.push({e,path:shown,history,name:current.get(company)?.name||e[1]});}
    }
    filtered.sort((a,b)=>b.e[2].localeCompare(a.e[2])||a.e[0].localeCompare(b.e[0]));
    return {rows,events:filtered,title,concept,available,reportIds:data?.reports||[],basis,map};
  }
  const industryFiles=new Map();
  function fetchIndustry(name){
    if(!industryFiles.has(name))industryFiles.set(name,fetch('records/'+name+'.json').then(r=>{
      if(!r.ok)throw Error('融资分类资料暂不可用');return r.json();
    }).catch(error=>{industryFiles.delete(name);throw error;}));
    return industryFiles.get(name);
  }
  function financingRow(e,name,details,facts){
    const event='deal.html?id='+e[0];
    return {...row('deal',e[0],name,route('company',e[8]),details,facts,e[2]),evidenceHref:event};
  }
  function industryWatchRows(rows,events){
    const grouped=new Map();for(const r of rows){if(!grouped.has(r.id))grouped.set(r.id,{...row('company',r.id,r.name,route('company',r.id)),facts:{分类:[]}});grouped.get(r.id).facts.分类.push([r.root,r.group,r.direction]);}
    return [...grouped.values(),...events.map(({e,name,path})=>financingRow(e,name,'',{轮次:e[3]||null,金额:e[4]||null,分类:[path.root,path.group,path.direction]}))];
  }
  async function evaluate(spec,previous) {
    const c=spec.conditions||{}, q=normalize(c.q), mode=spec.mode||'search';
    const [version,tax] = await Promise.all([record('answer-version'),record('answer-taxonomy')]);
    const result = {version:version.version,complete:true,rows:[],errors:[],unknown:0,removals:{}};
    async function source(name,fn) {
      try { result.rows.push(...await fn()); } catch { result.complete=false;result.errors.push(name); }
    }
    if(c.days>0){const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date());
      result.windowStart=new Date(Date.parse(today)-(c.days-1)*86400000).toISOString().slice(0,10);}
    if (mode==='evidence') {
      await source('已关注公司的客户验证证据', async()=>{
        const watches=await faStore.listResearch('watch');
        const focused=watches.map(w=>w.target).filter(t=>t?.type==='company'&&objectId.test(t.id));
        const sortedIds=focused.map(t=>t.id).sort();
        result.version+=':watch:'+sortedIds.join('.');
        for(const old of previous?.rows||[]){
          const companyId=old.facts?.关联公司;
          if(companyId&&!sortedIds.includes(companyId))result.removals[old.id]={kind:'excluded',reason:'该公司已从本地关注范围移除'};
        }
        spec.targets=focused;
        const reports=await record('answer-research'),out=[];
        for(const t of focused){
          const company=(await record('company-'+t.id.slice(0,2)))[t.id];
          if(!company || company.redirect){result.complete=false;continue;}
          if(c.focus && !match(c.focus,company.primary,company.sub,company.name,...(company.research?.fields?.business||[]).map(v=>v.text)))continue;
          const mentions=[company.name,...(company.aliases||[])].filter(n=>n.length>=2);
          for(const [key,r] of Object.entries(reports)){
            const events=r.events.filter(e=>mentions.some(n=>[e.company,e.title,e.summary].some(v=>v?.includes(n)))&&/客户|采购|验收|签约|交付|订单/u.test(e.title+' '+e.summary));
            if(events.length&&(!c.days||r.published&&inWindow(r.backfilled?r.week:r.published,c.days)))out.push({...row('research',key+':'+t.id,r.title,route('research',key),company.name+' · '+events[0].summary,{关联公司:t.id,证据:events.map(e=>[e.title,e.summary,e.sources])},r.backfilled?r.week:r.published),sourceList:events[0].sources});
          }
          for(const [i,claim] of (company.research?.fields?.commercial||[]).entries()){
            if(/待验证|未披露|待核实/u.test([claim.kind,claim.status].join(' ')) || !claim.sources?.length || (c.days&&(!claim.date||!inWindow(claim.date,c.days))))continue;
            out.push({...row('research',t.id+':commercial:'+i,company.name+' · 商业化证据',route('company',t.id),claim.text,{关联公司:t.id,证据:claim.text,来源:claim.sources},claim.date||''),sourceList:claim.sources});
          }
        }
        return out;
      });return result;
    }
    if(mode==='industry'){
      await source('布局与融资',async()=>{const data=await industryScope(c);return industryWatchRows(data.rows,data.events);});return result;
    }
    if(mode==='portfolio'){
      const key=sectorKey;
      const term=key(tax.aliases?.[c.sector]||c.sector);
      const same=v=>key(v)===term;
      const space=term==='商业航天';
      const scopes=new Map();
      const topic=term==='具身智能'&&c.memberScope==='research';
      const roots={...tax.roots};
      if(tax.activity)for(const [key,name] of Object.entries(tax.primary||{}))roots[key.replace(/^v2-/,'')]=name;
      const exactRoot=Object.keys(roots).find(id=>same(id)||same(roots[id])||same('v2-'+id));
      if(!topic)for(const id of Object.keys(roots)){
        if(exactRoot&&id!==exactRoot)continue;
        const root=id===exactRoot||same(tax.roots[id]);
        const branches=Object.entries(tax.branches).filter(([key,[r,name]])=>r===id&&(same(key)||same(name))).map(([key])=>key);
        const matches=raw=>space ? /商业航天|商业载人航天|航天推进|运载火箭|可回收火箭|火箭发动机|在轨运输|在轨光通信|星载|卫星(?:研制|通信|制造|发射|遥感|组网|测运控|互联网|星座|宽带)|低轨卫星|商用卫星|天基算力|太空计算/u.test(raw)
          || (id==='aerospace'&&/卫星|^航天器|^航天.*(?:热控|推进|测控|载荷)|^在轨服务/u.test(raw))
          : key(raw).includes(term)||same(canonicalDirection(tax,id,raw))||canonicalDirection(tax,id,raw)===canonicalDirection(tax,id,c.sector);
        const labels=tax.activity?.[id];
        const matched=labels&&!root?new Set(labels.filter(matches)):null;
        const hasLabel=matched?matched.size:Object.keys(tax.facets[id]||{}).some(matches);
        const accepts=matched?v=>matched.has(v):matches;
        if(root||branches.length||hasLabel)scopes.set(id,e=>root||branches.some(k=>e[4].includes(k))||accepts(e[3])||(e[8]&&accepts(e[8])));
      }
      if(topic){
        if(c.days){
          const through=opening?.through||(await record('today')).through;
          result.windowEnd=through;
          result.windowStart=new Date(Date.parse(through)-(c.days-1)*86400000).toISOString().slice(0,10);
        }
        scopes.set('topic-embodied',()=>true);
      }
      if(!scopes.size||!term){result.unrecognized=c.sector;return result;}
      await source('历史投资案例',async()=>{
        const latest=new Map(),rounds=new Set(selectedRounds(c.roundGroup));
        const groups=await Promise.all([...scopes].map(async([id,accept])=>(await record('answer-activity-'+id)).filter(accept)));
        for(const group of groups)for(const e of group){
          if(globalThis.isInvestorRole?.(e[1]))continue;
          if(rounds.size&&!rounds.has(roundGroup(e[7]))&&!rounds.has(stageKey(e[7])))continue;
          const prev=latest.get(e[0]);
          const inside=result.windowEnd?e[2]>=result.windowStart&&e[2]<=result.windowEnd:inWindow(e[2],c.days);
          if(inside&&(!prev||prev[2]<e[2]||(prev[2]===e[2]&&prev[5]<e[5])))latest.set(e[0],e);
        }
        return [...latest.values()].sort((a,b)=>b[2].localeCompare(a[2])).map(e=>({...row('institution',e[0],e[1],'institution.html?id='+e[0],
          [e[6],e[3],e[2]].filter(Boolean).join(' · '),{最近已披露投资:e[6],披露日期:e[2]},e[2]),evidenceHref:e[5],companyHref:objectId.test(e[10])?route('company',e[10]):'',direction:e[3],historical:!!e[9],stage:e[7]||'未披露'}));
      });
      return result;
    }
    if(mode==='concept'){
      const topic=c.id?.replace(/^topic-/,'');
      if(!/^[a-z0-9-]+$/.test(topic||''))throw Error('概念身份无效');
      await source('赛道证据',async()=>{
        const data=await record('answer-concept-'+topic);
        const reports=await record('answer-research');
        const sub=c.sub||'';
        return [...data.players.filter(p=>!sub||p[2]===sub).map(p=>row('company',p[0],p[1],route('company',p[0]),p[2],{业务方向:p[2]||null})),
          ...data.events.filter(e=>!sub||e[5]===sub).map(e=>financingRow(e,e[1],'',{轮次:e[3],金额:e[4]||null})),
          ...data.reports.filter(key=>!sub||reportMatches(reports[key],[sub])).map(key=>row('research',key,reports[key].title,route('research',key),'',{结论:reports[key].summary},reports[key].backfilled?reports[key].week:reports[key].published||reports[key].week))];
      });return result;
    }
    if (mode==='report') {
      await source('研究原期',async()=>{
        const r=(await record('answer-research'))[c.id];return r?[row('research',c.id,r.title,route('research',c.id),'',{结论:r.summary,证据:r.events.map(e=>[e.title,e.summary,e.sources])},r.backfilled?r.week:r.published)]:[];
      });return result;
    }
    if (mode==='sector') {
      if(!Object.hasOwn(tax.roots,c.sector))throw Error('赛道已修订');
      const canonical=canonicalDirection(tax,c.sector,c.sub);
      if(previous?.rows?.length) {
        const oldIds=new Set(previous.rows.map(r=>r.id));
        const current=new Map((await record('answer-players-'+c.sector)).map(r=>['company:'+r[0],r]));
        for(const id of oldIds){const changed=current.get(id);if(c.sub&&!c.branch&&changed&&changed[2]&&canonicalDirection(tax,c.sector,changed[2])!==canonical){
          result.removals[id]={kind:'reclassified',reason:'现行档案方向为「'+changed[2]+'」，原保存方向为「'+c.sub+'」。'};
        }}
      }
      await source('方向公司',async()=>(await record('answer-players-'+c.sector)).filter(p=>!c.sub || (c.branch?p[4].includes(c.sub):canonicalDirection(tax,c.sector,p[2])===canonical))
        .map(([id,name,direction])=>{
          const entry=row('company',id,name,route('company',id),'',{业务方向:direction||null});
          if(c.sub&&!c.branch&&direction!==c.sub&&previous?.version&&!previous.version.startsWith('facet2-')){
            entry.changeKind='reclassified';entry.reason='同义方向展示口径更新：原分类「'+direction+'」归入「'+canonical+'」。';
          }
          return entry;
        }));return result;
    }
    if (mode==='capital') {
      await source('基金募集与机构历史投资',async()=>{
        const [capital,directory]=await Promise.all([record('capital-index'),record('institution-directory')]);
        const managers=new Map(directory.rows.map(i=>[i[1],i]));
        const accepted=[];
        for (const f of capital.filter(x=>x.kind==='fund')) {
          const manager=managers.get(f.managerId);
          const scopes=(manager?.[7]||[]).map(code=>directory.scopePaths[code]);
          const historical=!c.sector || scopes.some(s=>s[0]===c.sector || s[1]===c.sector || (s[2]||[]).some(k=>tax.branches[k]?.[1]===c.sector));
          const unknown=(!manager&&c.sector) || (!f.currency&&c.currency) || (!f.raisingDate&&(c.raising||c.days));
          const identifier='fund:'+f.id;
          if(c.currency&&f.currency&&c.currency!==f.currency){result.removals[identifier]={kind:'excluded',reason:'披露币种 '+f.currency+' 与保存条件 '+c.currency+' 不符'};continue;}
          if (unknown) {result.unknown++;continue;}
          if (!historical || (c.currency && f.currency!==c.currency) || (c.days&&!inWindow(f.raisingDate,c.days))) continue;
          if (c.q && !match(q,f.name,f.managerName,...(f.aliases||[]))) continue;
          accepted.push(row('fund',f.id,f.name,f.href,[f.managerName,c.sector&&c.sector+'历史投资',f.currency,f.raisingDate].filter(Boolean).join(' · '),
            {manager:f.managerName||null,currency:f.currency||null,raisingDate:f.raisingDate||null},f.raisingDate||''));
        }
        return accepted;
      });
      return result;
    }
    if (!q) return result;
    const kind=c.kind||'all';
    const include=k=>kind==='all'||kind===k;
    const jobs=[];
    if(include('company')&&mode!=='research') jobs.push(source('公司',async()=>(await record('answer-companies'))
      .filter(([,name,aliases])=>match(q,name,...aliases)).map(([id,name,,area,domain])=>row('company',id,name,route('company',id),[domain,area].filter(Boolean).join(' · '),{direction:domain||null,area:area||null}))));
    if(include('institution')&&mode!=='research') jobs.push(source('机构',async()=>{
      const data=await record('institution-directory');
      return data.rows.filter(([name,,,,aliases])=>!globalThis.isInvestorRole?.(name)&&match(q,name,...aliases)).map(([name,id,t,,,count,domain])=>
        row('institution',id,name,'institution.html?id='+id,[data.types[t],domain].filter(Boolean).join(' · '),{cases:count}));
    }));
    if((include('fund')||include('lp'))&&mode!=='research') jobs.push(source('基金与 LP',async()=>(await record('capital-index'))
      .filter(f=>include(f.kind)&&match(q,f.name,...(f.aliases||[]))).map(f=>row(f.kind,f.id,f.name,f.href,f.context,{manager:f.managerName||null,currency:f.currency||null}))));
    if(include('sector')&&mode!=='research') {
      for(const [id,name] of Object.entries(tax.primary||tax.roots)){
        if(match(q,name,id))result.rows.push(row('sector',id,name,route('sector',id),'主赛道'));
        const branches=Object.entries(tax.branches).filter(([,v])=>v[0]===id);
        for(const [key,[,label]] of branches)if(match(q,label,key))
          result.rows.push(row('sector',id+'/'+key,label,route('sector',id,{scope:'branch',sub:key}),name+' · 子赛道'));
        for(const label of Object.keys(tax.facets[id]||{}))if((match(q,label)||Object.entries(tax.equivalents?.[id]||{}).some(([raw,val])=>val===label&&match(q,raw))) && !branches.some(([,v])=>v[1]===label))
          result.rows.push(row('sector',id+'/'+label,label,route('sector',id,{sub:label}),name+' · 已披露业务方向'));
      }
    }
    if(include('research')||mode==='research') jobs.push(source('研究',async()=>{
      const reports=await record('answer-research'), words=mode==='research'?tokens(q):[q];
      return Object.entries(reports).filter(([,r])=>reportMatches(r,words)).map(([id,r])=>row('research',id,r.title,route('research',id),r.summary,
        {published:r.published||null,summary:r.summary,events:r.events.map(e=>[e.title,e.summary,e.sources])},r.backfilled?r.week:r.published));
    }));
    if(include('research')||mode==='research') jobs.push(source('公司研究原文',async()=>{
      const docs=await record('answer-profiles'), words=mode==='research'?tokens(q):[q], topic=queryTopic(q);
      return docs.flatMap(d=>{
        const subject=[d.name,d.company,d.domain,d.question].join(' ');
        if(!words.some(w=>normalize(subject).includes(w)))return [];
        const claims=d.claims.filter(c=>c.sources?.length&&(!topic||topic.test(c.text)));
        if(topic&&!claims.length)return [];
        const claim=claims.find(c=>/投资判断|研究判断|分析/u.test(c.text))||claims[0];
        const report=row('research',d.href,d.name+' · 公司研究',d.href,claim?.text||d.question,
          {判断:claim?.text||null,证据边界:claim?.limits||[],待验证:d.question||null},d.date);
        return [{...report,sourceList:claim?.sources||[],limits:claim?.limits||[],question:d.question,companyLink:route('company',d.companyId)}];
      });
    }));
    await Promise.all(jobs);
    result.rows.sort((a,b)=>rank(a,q)-rank(b,q)||b.date.localeCompare(a.date)||a.label.localeCompare(b.label,'zh-CN'));
    return result;
  }
  const kindLabels={company:'公司',institution:'机构',fund:'基金',sector:'赛道',research:'研究专题',product:'产品',paper:'论文',author:'作者',briefing:'报告'};
  function option(value) {
    const [name,aliases,kind,id,context,href]=value;
    return {name,aliases,kind,id,context,href:href||(kind==='institution'?'institution.html?id='+id:route(kind,id))};
  }
  function uniqueOptions(values) {
    const distinct=new Map();
    for(const v of values){
      const roleKey=['institution','fund'].includes(v.kind)?'capital':v.kind;
      const key=roleKey==='sector'?v.href:roleKey+':'+v.id;
      const prior=distinct.get(key);
      if(!prior||v.href.includes('role=lp')||v.kind==='fund')distinct.set(key,v);
    }
    return [...distinct.values()];
  }
  const nameKey=value=>normalize(value).replace(/\s+/gu,'');
  // A headline can point to a company's disclosures. Never infer a new event from it.
  function headlineCompany(text){
    const matches=[...text.matchAll(/[「“《"]([^「」“”《》"]{2,64})[」”》"]\s*(?:宣布|已|近日)?\s*(?:获|完成|拿到|获得)[^，。！？\n]{0,34}(?:融资|投资|注资)/gu)];
    return matches.length===1?matches[0][1].trim():'';
  }
  async function matchingNames(query){
    const term=nameKey(query),[a,b]=term;
    if(!b)return null;
    // Same pair hash as answer_work.company_terms. Always check the complete spelling.
    const bucket=(a.codePointAt(0)*31+b.codePointAt(0))%256;
    const rows=await record('answer-terms-'+bucket);
    return rows.filter(([,name,alias])=>nameKey(alias||name).includes(term));
  }
  window.companySearch={matchingNames,headlineCompany,version:searchVersion};
  async function companyChoices(question,existing){
    const q=normalize(question), term=q.replace(/(?:的)?(?:历史融资|融资历程|融资情况|融资记录|融资)[?？]?$/u,'').trim();
    if(term.length<2||term.length>64||fundingQuestion(q)?.days)return existing;
    const seen=new Set(existing.filter(v=>v.kind==='company').map(v=>v.id)), extra=[];
    let rows;
    try{rows=await matchingNames(term);}catch{
      // Older snapshots have no infix shards. Retain original candidates on errors.
      if(!searchVersion||existing.length)return existing;
      const names=await record('answer-companies');
      rows=names.flatMap(([id,name,aliases])=>[name,...aliases]
        .filter(v=>nameKey(v).includes(nameKey(term))).map(v=>[id,name,v===name?'':v]));
    }
    for(const [id,name,alias] of rows||[]){
      if(seen.has(id))continue;
      seen.add(id);
      extra.push({name,id,kind:'company',context:alias||'',href:route('company',id)+(term!==q?'#financing':'')});
      if(extra.length>=20)break;
    }
    return [...existing,...extra];
  }
  function exactIntent(question,entries) {
    const q=normalize(question);
    const options=entries.map(option), spelling=v=>[v.name,...v.aliases].map(normalize);
    let exact=uniqueOptions(options.filter(v=>spelling(v).includes(q)));
    if(q.length>=3&&exact.some(v=>v.kind==='institution')){
      const stem=s=>s.replace(/(?:独家|共同|联合)?(?:领投|跟投|参投|追投|续投)$/u,'').replace(/基金$/u,'');
      const base=stem(q);
      if(base.length>=3)exact=uniqueOptions([...exact,...options.filter(v=>v.kind==='institution'&&spelling(v).some(n=>stem(n)===base))]);
    }
    const concepts=exact.filter(v=>v.kind==='sector'&&v.id.startsWith('topic-'));
    if(concepts.length)exact=concepts;
    if(exact.length)return {mode:exact.length===1?'direct':'ambiguous',options:exact};
    const withIntent=[];
    for(const opt of options){
      if(!['company','institution','sector'].includes(opt.kind))continue;
      const prefix=spelling(opt).filter(n=>n.length>1&&q.startsWith(n)).sort((a,b)=>b.length-a.length)[0];
      if(!prefix)continue;
      const suffix=q.slice(prefix.length).trim().replace(/^的/u,'').replace(/[？?]$/u,'');
      if(opt.kind==='company'){
        const focus=/^(商业模式|主营业务|如何收费|收费方式|收费模式|如何盈利|做什么|业务|目标客户|产品|技术|研究内容|研究)$/.test(suffix)?'business':
          /^(历史融资|融资历程|融资|融资记录|融资情况)$/.test(suffix)?'financing':/^(竞对|直接竞对|竞争格局|竞争位置|核心差异|替代方案)$/.test(suffix)?'competition':
          /^(最新变化|关键进展|最近进展|商业化进展|客户验证)$/.test(suffix)?'progress':'';
        if(focus)withIntent.push({...opt,href:route('company',opt.id)+'#'+focus,length:prefix.length});
      }else if(opt.kind==='institution'&&/^(基金与资金|旗下基金|对外出资|近期投资|近期交易|投资主线|研究要点|研究内容)$/.test(suffix)){
        const part=/基金|出资/.test(suffix)?'capital':/近期/.test(suffix)?'activity':'insights';
        const extra=part==='capital'?'&view=capital'+(suffix==='对外出资'?'&role=lp':''):'';
        withIntent.push({...opt,href:'institution.html?id='+opt.id+extra+'#'+part,length:prefix.length});
      }else if(opt.kind==='institution'&&/^(.*?)(?:投资)?布局$/.test(suffix)){
        withIntent.push({...opt,scope:suffix.replace(/(?:投资)?布局$/,''),length:prefix.length,href:'institution.html?id='+opt.id+'#layout'});
      }else if(opt.kind==='sector'&&/^(研究|融资|玩家|趋势)$/.test(suffix)){
        withIntent.push({...opt,href:opt.href+'#'+({研究:'research',融资:'financing',玩家:'players',趋势:'research'})[suffix],length:prefix.length});
      }
    }
    if(withIntent.length){const longest=Math.max(...withIntent.map(o=>o.length));exact=uniqueOptions(withIntent.filter(o=>o.length===longest));return {mode:exact.length===1?'direct':'ambiguous',options:exact};}
    return {mode:'unknown',options:uniqueOptions(options.filter(v=>spelling(v).some(n=>n.startsWith(q)))).slice(0,5)};
  }
  // Only resolve a financing question when every material condition is understood.
  const themes=new Map([['具身智能','embodied-intelligence'],['世界模型','world-model'],['ai硬件','ai-hardware'],['ai应用','ai-applications'],['ai基础设施','ai-infra'],['科学智能','ai4s'],['递归自我改进','rsi']]);
  const compact=q=>normalize(q).replace(/[\s,，？?。！!]/gu,'');
  function fundingQuestion(question){
    const raw=compact(question);
    if(!/融资|获投|拿到投资|获得投资/.test(raw)||/投资人|投资方|哪些机构|哪些基金|投过|关注的/.test(raw))return;
    const time=raw.match(/(?:最近|过去|近)(一个月|一月|三个月|半年|一年|一周|两周|[1-9]\d{0,2}(?:个?月|天|周))/);
    const span=time?.[1];
    const days=span?({'一个月':30,'一月':30,'三个月':90,'半年':180,'一年':365,'一周':7,'两周':14}[span]||parseInt(span)*(span.endsWith('月')?30:span.endsWith('周')?7:1)):0;
    if(days>730)return;
    const subject=raw.replace(time?.[0]||'','')
      .replace(/^(?:请问|我想|帮我|查一下|查找|看看|列出|请|内|在)+/u,'')
      .replace(/都有哪些|有哪些|哪些|有什么|什么|多少家|一共|获得了?|拿到(?:了)?|完成(?:了)?|最近的|最新的|最新|发生了|有过|期间|赛道|行业|领域|方向|公司|企业|项目|融资|获投|投资|情况|记录|事件|披露|名单|列表|的|了|内|有|在|吗|呢/gu,'');
    if(!days&&!subject||!days&&subject===raw)return;
    return {days,subject};
  }
  async function fundingIntent(question){
    const parsed=fundingQuestion(question);
    if(!parsed)return;
    const {days,subject}=parsed;
    if(!subject)return {mode:'direct',options:[{href:'search.html?days='+days}]};
    const topic=themes.get(subject);
    const roots=topic?{}:(await record('answer-taxonomy')).roots;
    const sector=topic?'topic-'+topic:Object.keys(roots).find(id=>compact(roots[id])===subject);
    if(sector)return {mode:'funding',days,sector};
  }
  async function resolve(question){
    if(/^https?:[/][/]/i.test(question.trim())){
      const entries=(await record('answer-source-links')).filter(r=>r[1].includes(question.trim()));
      const options=uniqueOptions(entries.map(option));
      return {mode:options.length===1?'direct':options.length?'ambiguous':'unknown',options};
    }
    const headline=headlineCompany(question);
    if(headline)question=headline+'融资';
    const query=compact(question);
    if(['融资检索','融资交叉检索','融资事件','融资披露','融资'].includes(query))return {mode:'direct',options:[{href:'search.html'}]};
    if(['人才','论文作者'].includes(query))return {mode:'direct',options:[{href:'talent.html'}]};
    if(['论文','论文精选','研究论文'].includes(query))return {mode:'direct',options:[{href:'papers.html'}]};
    if(['周报','研究周报','全部周报'].includes(query))return {mode:'direct',options:[{href:'reports.html#archive'}]};
    const funding=await fundingIntent(question);
    if(funding)return funding;
    const q=normalize(question);
    if(!q)return {mode:'unknown',options:[]};
    const pending=suggestions(q);
    // Fetch both independent resources together without hiding an index error.
    pending.catch(()=>{});
    const spec=/投资机构|投过|谁投|机构|基金|投资方|投资人|在投|谁在看|谁.*布局|哪些.*投|投了|有哪些资本|vc|风投/u.test(q)
      ? parse(question,knownSectors(await record('answer-taxonomy'))) : parse(question);
    if(spec.mode==='portfolio'&&spec.conditions.memberScope==='research'&&spec.conditions.sector==='具身智能')
      record('answer-activity-topic-embodied').catch(()=>{});
    if(spec.mode==='portfolio'&&/(基金|风投|vc|pe)$/u.test(q)){
      const named=exactIntent(question,await pending);
      if(named.mode!=='unknown')return named;
    }
    const collection=['capital','portfolio','evidence'].includes(spec.mode);
    const entries=await pending.catch(error=>{if(collection)return [];throw error;});
    if(collection&&!entries.some(([name,aliases,kind])=>['paper','author','briefing','product'].includes(kind)&&[name,...aliases].some(s=>normalize(s)===q)))return {mode:'collection',spec};
    const intent=exactIntent(question,entries);
    for(const v of intent.options)if(v.scope){
      const tax=await record('answer-taxonomy');
      const root=Object.entries(tax.roots).find(([k,n])=>k===v.scope||n===v.scope);
      const branch=Object.entries(tax.branches).find(([k,[,n]])=>k===v.scope||n===v.scope);
      const domain=Object.entries(tax.facets).filter(([,f])=>Object.hasOwn(f,v.scope));
      if(!root&&!branch&&domain.length!==1){return {mode:'unknown',options:[v],unsupported:v.scope};}
      const sector=root?.[1]||tax.roots[branch?.[1][0]||domain[0]?.[0]];
      v.href='institution.html?'+new URLSearchParams({id:v.id,sector,...(!root?{sub:v.scope}:{})})+'#layout';
    }
    if(intent.mode==='unknown'&&spec.mode==='search'&&q.length>=2&&q.length<=24){
      const tax=await record('answer-taxonomy');
      if(Object.values(tax.activity||{}).some(labels=>labels.some(v=>normalize(v).includes(q)))||
          Object.values(tax.facets||{}).some(labels=>Object.keys(labels).some(v=>normalize(v).includes(q))))
        return {mode:'collection',spec:{question,mode:'portfolio',conditions:{kind:'institution',sector:q,days:0}}};
    }
    if(intent.mode==='unknown'&&spec.mode==='research')return {mode:'topic',spec};
    if(intent.mode==='unknown')intent.options=await companyChoices(q,intent.options);
    return intent;
  }
  window.answerWorkResolve=resolve;
  window.answerWorkIntent=exactIntent;
  window.answerWorkEvaluate=evaluate;
  window.answerWorkParse=parse;
  const host=document.getElementById('aw-result');
  function installSuggestions(input) {
    if(!input || input.dataset.suggestionsInstalled)return;
    input.dataset.suggestionsInstalled='1';
    const form=input.form;if(!form)return;
    if(input.id==='site-query'){
      const narrow=matchMedia('(max-width:760px)'),full=input.placeholder;
      const resize=()=>{input.placeholder=narrow.matches?'公司、机构、产品、论文':full;};
      narrow.addEventListener('change',resize);resize();
    }
    const list=document.createElement('ul');list.id='aw-suggestions-'+input.id;list.className='aw-suggestions';list.hidden=true;
    list.setAttribute('aria-label','匹配对象');if(input.id==='site-query')form.append(list);else form.after(list);
    let generation=0,timer;
    form.addEventListener('submit',async event=>{
      if(event.defaultPrevented||!input.value.trim())return;
      event.preventDefault();const question=input.value.trim();close();
      try {
        const result=await resolve(question);
        if(input.value.trim()!==question)return;
        if(result.mode==='direct')location.assign(result.options[0].href);
        else if(['collection','topic','funding'].includes(result.mode)||!result.options?.length)location.assign(url({q:question}));
        else show(result.options,'请选择匹配的对象');
      }catch{show([],'搜索数据暂不可用，请重试');}
    });
    function show(options,message=''){
      list.replaceChildren();
      list.scrollTop=0;
      let offset=0;
      function appendPage(){
        const page=options.slice(offset,offset+5);
        for(const {name,kind,id,context,href} of page){
          const li=document.createElement('li'),a=document.createElement('a'),meta=document.createElement('small');
          a.href=href||(kind==='institution'?'institution.html?id='+id:route(kind,id));a.textContent=name;
          meta.textContent=[kindLabels[kind],context].filter(Boolean).join(' · ');a.append(meta);li.append(a);list.append(li);
          if(id && form.hasAttribute('data-add-source')){
            const add=document.createElement('button');
            add.type='button';add.textContent='加入画布';add.setAttribute('aria-label','将'+name+'加入画布');
            add.onclick=()=>{
              const event=new CustomEvent('guanshi-add-source',{cancelable:true,detail:{name,context:meta.textContent,href:a.href}});
              if(!form.dispatchEvent(event)){input.value='';close();}
            };
            li.append(add);
          }
        }
        offset+=page.length;
        if(offset>=options.length)return;
        const li=document.createElement('li'),more=document.createElement('button');
        more.type='button';more.textContent='显示更多（剩余 '+(options.length-offset)+' 条）';
        more.onclick=()=>{
          const next=offset;
          li.remove();appendPage();
          list.querySelectorAll('a')[next]?.focus();
        };
        li.append(more);list.append(li);
      }
      appendPage();
      if(!list.childElementCount&&message){const li=document.createElement('li');li.textContent=message;li.setAttribute('role','status');list.append(li);}
      list.hidden=!list.childElementCount;
    }
    function close(){generation++;list.hidden=true;list.replaceChildren();}
    input.addEventListener('input',()=>{
      clearTimeout(timer);close();const q=normalize(headlineCompany(input.value)||input.value);if(!q)return;
      const current=generation;
      timer=setTimeout(async()=>{
        try{
          if(/^https?:[/][/]/i.test(q)){
            const {options}=await resolve(input.value);
            if(current===generation&&document.activeElement===input)show(options);
            return;
          }
          const items=await suggestions(q);
          if(current!==generation||document.activeElement!==input)return;
          const matches=items.filter(([name,aliases])=>[name,...aliases].some(v=>normalize(v).startsWith(q))).sort((a,b)=>Number(normalize(b[0])===q)-Number(normalize(a[0])===q));
          const options=uniqueOptions(matches.map(option)).sort((a,b)=>Number(b.id.startsWith('topic-')&&normalize(b.name)===q)-Number(a.id.startsWith('topic-')&&normalize(a.name)===q));
          if(q.length>=2&&parse(q).mode==='search'&&options.some(o=>o.kind==='sector')){
            options.unshift({name:'查投过「'+input.value.trim()+'」的机构',kind:'institution',href:url({q:input.value.trim()+'方向的投资机构'})});
          }
          show(options);
          if(q.length>=2&&options.length<5&&parse(q).mode==='search'&&
              !matches.some(([name,aliases])=>[name,...aliases].some(v=>normalize(v)===q))){
            const more=await companyChoices(q,options);
            if(current===generation&&document.activeElement===input&&more.length>options.length)show(more);
          }
        }catch{/* Full search retains explicit error/retry feedback. */}
      },q.length>1?65:160);
    });
    input.addEventListener('keydown',e=>{if(e.key==='Escape')close();if(e.key==='ArrowDown'&&!list.hidden){e.preventDefault();list.querySelector('a')?.focus();}});
    list.addEventListener('keydown',e=>{
      const links=[...list.querySelectorAll('a,button')],i=links.indexOf(document.activeElement);
      if(e.key==='Escape'){input.focus();close();}
      if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();(links[i+(e.key==='ArrowDown'?1:-1)]||input).focus();}
    });
    document.addEventListener('focusin',e=>{if(e.target!==input&&!list.contains(e.target))close();});
  }
  installSuggestions(document.getElementById('site-query'));
  installSuggestions(document.getElementById('aw-q'));
  if (!host) return;
  const make=(tag,text,cls)=>{
    const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el;
  };
  const anchor=(label,href)=>{
    const a=make('a',label);
    try{const u=new URL(href,location.href);if(['http:','https:'].includes(u.protocol)&&!u.username&&!u.password)a.href=u.href;}catch{}
    return a;
  };
  function section(title,parent=host){const s=make('section');s.append(make('h2',title));parent.append(s);return s;}
  function paragraph(parent,text){parent.append(make('p',text));}
  function details(title){const d=make('details');d.append(make('summary',title));return d;}
  let drawer;
  function refs(parent,items){
    const unique=new Map();
    for(const item of items||[]){
      const entry=typeof item==='string'?{url:item}:item;if(!entry?.url)continue;
      const a=anchor('',entry.url);if(!a.href)continue;
      unique.set(a.href,{url:a.href,title:entry.title||new URL(a.href).hostname});
    }
    if(!unique.size)return;
    if(!drawer){drawer=investorCompare.createEvidence();document.body.append(drawer.drawer);}
    const b=make('button','来源 '+unique.size,'card-source');b.type='button';
    b.onclick=()=>drawer.open({name:host.querySelector('h1')?.textContent||'研究'},['',parent.closest('section')?.querySelector('h2')?.textContent||'来源','原始披露与研究依据'],{lines:[],detail:[],sources:[...unique.values()]});
    parent.append(b);
  }
  const summaryText=(text,limit=1)=>String(text||'').trim().split(/(?<=[。！？])\s*/u).slice(0,limit).join('');
  function matchingStatement(claim,pattern){
    return (claim?.text||'').split(/(?<=[。！？])\s*/u).find(sentence=>pattern.test(sentence))||'';
  }
  function heading(type,name,meta){
    const head=make('header',null,'object-heading'),identity=make('div',null,'object-identity'),bar=make('div',null,'object-actions');
    identity.append(make('small',type,'object-type'),make('h1',name));if(meta)identity.append(make('p',meta,'object-position'));
    head.append(identity,bar);host.replaceChildren(head);document.title=name+' · 观势';return bar;
  }
  function grid(){const g=make('div',null,'research-grid');host.append(g);return g;}
  function card(g,id,title,major=true){
    const s=make('section',null,'research-card '+(major?'card-major':'card-minor'));s.id=id;s.tabIndex=-1;
    const h=make('header',null,'card-head'),body=make('div',null,'card-body');h.append(make('h2',title));s.append(h,body);g.append(s);
    return {s,h,body};
  }
  function footer(body,label,href){const a=anchor(label,href);a.className='card-link';body.append(a);return a;}
  function fact(body,title,text){
    if(!text)return;
    const item=make('div',null,'fact-item');if(title)item.append(make('strong',title));
    item.append(make('p',text));body.append(item);
  }
  function table(parent,headers,rows){
    const t=make('table',null,'record-table'),head=make('thead'),h=make('tr'),b=make('tbody');
    headers.forEach(title=>h.append(make('th',title)));head.append(h);t.append(head,b);
    for(const cells of rows){const tr=make('tr');cells.forEach((content,i)=>{const td=make('td');td.dataset.label=headers[i];if(typeof content==='string')td.textContent=content;else td.append(content);tr.append(td);});b.append(tr);}
    parent.append(t);
  }
  function actions(bar,type,id,name,href,others=[]){
    if(window.watchWork)bar.append(watchWork.button({type,id,name,href}));
    const menu=details('更多');menu.className='object-more';const tools=make('div',null,'object-menu');
    if(type==='company'&&typeof investorCompare!=='undefined')tools.append(investorCompare.button(id,name),anchor('打开比较','compare.html'));
    if(['company','sector','institution'].includes(type)&&!id.startsWith('topic-'))tools.append(anchor('记录判断','judgments.html?'+new URLSearchParams({type,id})));
    if(type==='company')tools.append(anchor('为项目找资金','projects.html?company='+id));
    tools.append(...others);if(tools.children.length){menu.append(tools);bar.append(menu);}return tools;
  }
  function paged(parent,items,render,key,size=12){
    const list=make('div');parent.append(list);let count=Math.max(size,Number(history.state?.[key])||0);
    const button=make('button','显示更多');button.type='button';
    const draw=()=>{list.replaceChildren(...items.slice(0,count).map(render));button.hidden=count>=items.length;};
    button.onclick=()=>{count+=size;history.replaceState({...history.state,[key]:count},'');draw();};parent.append(button);draw();
  }
  function jump(){
    if(!location.hash)return;const target=document.getElementById(location.hash.slice(1));
    if(target){target.scrollIntoView({block:'start'});target.focus({preventScroll:true});}
  }
  function companyWebsite(row,info){
    if(info?.officialSite?.url)return info.officialSite.url;
    const profile=info?.financingProfile;
    if(profile?.website&&profile.sources?.includes(profile.website))return profile.website;
    const c=row.classification;
    if(!['verified','multi_business'].includes(c?.status)||row.namesakes?.length||row.legalCandidates?.length)return;
    const refs=new Set((c.products||[]).filter(p=>p.factsVerified).flatMap(p=>p.evidenceRefs||[]));
    const sites=new Map();
    for(const e of c.evidence||[]){
      if(e.sourceKind!=='official_product'||!refs.has(e.id))continue;
      try{
        const url=new URL(e.url);
        if(url.protocol!=='https:'||url.username||url.password||url.port||/^(blog|news|docs|support)\./i.test(url.hostname))continue;
        sites.set(url.hostname.replace(/^www\./,''),url.origin+'/');
      }catch{}
    }
    if(sites.size===1)return sites.values().next().value;
  }
  function companyHeader(bar,row,primary,info,financing,investment){
    const head=bar.parentElement, identity=head.querySelector('.object-identity');
    const path=make('nav',null,'co-path');
    path.setAttribute('aria-label','赛道定位');
    if(primary && primary[0]!=='unknown'){
      const [slug,title,group,leaf]=primary;
      path.append(anchor(title,'sectors.html?sector='+slug));
      if(group && group!=='待细分'){
        path.append(anchor(group,route('sector',row.primaryId,{group})+'#players'));
        if(leaf)path.append(anchor(leaf,route('sector',row.primaryId,{group,dir:leaf})+'#players'));
      }
    }else path.append(make('span',primary?'主业待核':row.primary||'公司档案'));
    if(investment && investment[1]!==primary?.[1]){
      // Keep product links in the product taxonomy. A theme is not a product route.
      const theme=make('p',['投资赛道',...investment.slice(1,4)].filter(x=>x&&x!=='待细分').join(' · '),'co-legal');
      path.setAttribute('aria-label','产品形态');
      path.prepend(make('span','产品形态'));
      identity.prepend(theme,path);
    }else identity.prepend(path);
    const legal=info?.financingProfile?.disclosedLegal||(!info?.recentBusiness?.eventOnly&&info?.recentBusiness?.declaredName);
    const disclosedName=!row.registeredName&&legal&&legal!==row.name?'融资披露主体 '+legal:'';
    const meta=[row.registeredName!==row.name&&row.registeredName,disclosedName,row.location&&info?.financingProfile?.area===row.location&&info.financingProfile.basis!=='公开披露'?row.location+'（'+info.financingProfile.basis+'）':row.location].filter(Boolean);
    const line=make('p',meta.join('　·　'),'co-legal');
    const site=companyWebsite(row,info);
    if(site&&/^https:\/\/[a-zA-Z0-9.-]+\//.test(site)){
      const domain=new URL(site).hostname.replace(/^www\./,'');
      const link=anchor('官网 '+domain+' ↗',site);
      link.target='_blank';link.rel='noopener noreferrer';
      if(meta.length)line.append('　·　');
      line.append(link);
    }
    if(line.childNodes.length&&line.textContent)identity.append(line);
    if(!financing.length)return;
    const latest=financing.find(e=>e[1])||financing[0];
    const [href,day,stage,amount]=latest;
    const block=make('div',null,'co-latest');
    const sameDay=day&&financing.filter(e=>e[1]===day).length;
    block.append(make('small',day?'最近融资披露　'+day:'融资披露　日期待核'),
      anchor([stage||'轮次未披露',String(amount||'金额未披露').replace(/^(\d+\.\d{4,})(亿|万)/u,(_,n,unit)=>+n>=0.01?'约'+Number(Number(n).toFixed(2))+unit:n+unit)].join('　'),href));
    if(sameDay>1)block.append(anchor('当日共 '+sameDay+' 笔 ↓','#financing'));
    const value=info?.values?.[href];
    if(value)block.append(make('small','披露估值　'+value));
    head.append(block);
  }

  function companyPeers(parent,row,primary,info){
    if(info?.topics?.length){
      const part=card(parent,'co-position','产业链位置');
      part.h.append(anchor('具身智能 ↗','sectors.html?sector=embodied'));
      for(const [group,label,,href] of info.topics){
        const item=make('div',null,'co-layer');
        item.append(make('span',group),make('strong',label));
        if(href)item.append(anchor('依据',href));
        part.body.append(item);
      }
    }
    if(info?.portfolio?.length){
      const panel=card(parent,'co-portfolio','投资方的其他项目');
      for(const [href,name,target,company,day,deal,stage] of info.portfolio){
        const item=make('article',null,'co-peer'),title=make('div',null,'co-pair');
        title.append(anchor(company,route('company',target)));
        item.append(title,anchor([day,stage].filter(Boolean).join(' · '),deal));
        const who=make('small','共同投资方　');
        who.append(brandLink(name,href,info));item.append(who);panel.body.append(item);
      }
    }
    if(!info?.peers?.length)return;
    const [,,group,leaf]=primary;
    const panel=card(parent,'co-peers',info.exact?'同方向公司':leaf?'相邻方向':'同产品线公司');
    const link=route('sector',row.primaryId,{group,dir:info.exact?leaf:''})+'#players';
    panel.h.append(anchor('另有 '+info.count+' 家 ↗',link));
    const note=info.exact?leaf:group;
    panel.body.append(make('small',(leaf&&!info.exact?'暂无同方向样本，参照'+note:note)+' · 按最近披露排序','co-note'));
    for(const p of info.peers){
      const entry=make('article',null,'co-peer'),title=make('div',null,'co-pair');
      title.append(anchor(p.name,route('company',p.id)));
      if(typeof investorCompare!=='undefined')title.append(investorCompare.button(p.id,p.name));
      entry.append(title);
      const label=[!info.exact&&p.direction,p.location,p.legal!==p.name&&p.legal].filter(Boolean);
      if(label.length)entry.append(make('small',label.join(' · ')));
      if(p.last.length){
        const [href,day,stage,amount]=p.last;
        entry.append(anchor([day,stage||'轮次未披露',amount||'金额未披露'].join(' · '),href));
      }
      if(p.common.length)entry.append(make('p','共同投资方　'+p.common.join('、'),'co-common'));
      if(p.investors.length)entry.append(make('small','最近参投　'+p.investors.join('、')));
      panel.body.append(entry);
    }
    const links=make('div',null,'co-shortcuts');
    links.append(anchor('打开比较清单','compare.html'));
    panel.body.append(links);
  }

  function brandLink(name,href,info){
    const m=info?.brands?.[href];
    if(m?.[0]!==name)return anchor(name,href);
    const a=anchor(m[1],m[2]);
    a.title='出资主体 · '+name;
    return a;
  }
  function companyCapital(links,financing,info){
    const investors=new Map();
    for(const event of financing){
      for(const [name,href] of event[4]||[]){
        if(!/^institution\.html\?id=[a-f0-9]{24}$/.test(href)||globalThis.isInvestorRole?.(name))continue;
        if(!investors.has(href))investors.set(href,{name,href,items:[]});
        const items=investors.get(href).items;
        if(items.at(-1)?.[0]!==event[0])items.push(event);
      }
    }
    const repeats=[...investors.values()].filter(i=>i.items.length>1).sort((a,b)=>b.items.length-a.items.length);
    if(!repeats.length)return;
    const panel=card(links.parentElement,'co-repeat','多次参投');
    links.before(panel.s);
    panel.h.append(make('small',repeats.length+' 家 · 按披露笔数'));
    const rest=details('其余 '+(repeats.length-3)+' 家');
    for(const [index,{name,href,items}] of repeats.entries()){
      const entry=make('div',null,'co-repeat-row');
      const title=make('div',null,'co-pair');
      title.append(brandLink(name,href,info),make('strong',items.length+' 笔'));
      const trail=make('div',null,'co-rounds');
      for(const [url,date,stage] of items){
        const a=anchor([date||'日期待核',stage].filter(Boolean).join(' '),url);
        trail.append(a);
      }
      entry.append(title,trail);
      (index<3?panel.body:rest).append(entry);
    }
    if(repeats.length>3)panel.body.append(rest);
  }

  function financingSummary(financing){
    const line=make('div',null,'co-facts');
    const add=(title,value)=>{
      const item=make('div');item.append(make('small',title),make('strong',value));line.append(item);
    };
    const named=new Set(financing.flatMap(e=>e[4].filter(([n,u])=>u&&!globalThis.isInvestorRole?.(n)).map(p=>p[1])));
    add('融资披露',financing.length+' 笔');
    if(named.size)add('具名出资主体',named.size+' 家');
    const dated=financing.filter(e=>e[1]);
    if(dated.length>1)add('最早已知披露',dated.at(-1)[1]);
    const days=[...new Set(dated.map(e=>e[1]))];
    if(days.length>1&&days.slice(0,2).every(d=>/^\d{4}-\d\d-\d\d$/.test(d))){
      const span=(Date.parse(days[0])-Date.parse(days[1]))/86400000;
      if(span>0)add('最近两次披露间隔',span+' 天');
    }
    if(days.length>=3&&days.every(d=>/^\d{4}-\d\d-\d\d$/.test(d))){
      const span=(Date.parse(days[0])-Date.parse(days.at(-1)))/86400000;
      if(span>0)add('披露跨度',span+' 天');
    }
    return line;
  }

  function companyLayout(g,info,primary,row,financing,identity,progress){
    const main=make('div',null,'co-main'),aside=make('aside',null,'co-rail');
    const existing=[...g.children];
    if(primary)companyPeers(aside,row,primary,info);
    const profile=identity.children.length>1?identity:null;
    if(profile)aside.append(profile);
    for(const panel of existing){
      if(panel.classList.contains('peer-panel'))aside.append(panel);
      else main.append(panel);
    }
    if(info?.changes?.length){
      for(const change of info.changes){
        const p=make('p');
        p.append(make('time',change.date+'　'),anchor(change.label,change.href));
        progress.body.append(p);
      }
      if(!progress.s.isConnected)main.prepend(progress.s);
    }
    if(progress.s.parentElement===main){
      main.insertBefore(progress.s,main.querySelector('#financing'));
    }
    const links=main.querySelector('#financing');
    if(links&&financing.length>1)companyCapital(links,financing,info);
    if(!main.querySelector('#business'))main.id='business';
    if(!main.childElementCount&&!progress.s.isConnected){
      const summary=card(main,'co-coverage','收录范围');
      paragraph(summary.body,'当前档案暂未收录融资披露。');
    }
    g.replaceChildren(main);
    if(aside.childElementCount===1&&aside.firstChild===identity)main.append(identity);
    else if(aside.childElementCount)g.append(aside);
    return main;
  }


  function researchBlock(parent,entries){
    if(!entries?.length)return;
    const panel=section('相关周报',parent);
    panel.className='flow-reading';panel.id='related-weekly';
    for(const [i,e] of entries.entries()){
      const card=make('article');
      card.append(make('small',e.week+'　·　'+e.topic),anchor(e.question,e.href));
      card.append(make('p',e.excerpt||e.title));
      if(i===0&&e.check){
        const check=details('下一步核验');
        check.append(make('p',e.check));card.append(check);
      }
      panel.append(card);
    }
  }

  async function fundingScope(id){
    if(!/^topic-[a-z0-9-]+$/.test(id))return industryScope({id});
    // An unfiltered topic already contains its exact dated disclosures. Extra
    // product and classification data is only needed on the sector page.
    const data=await record('answer-concept-'+id.slice(6));
    const members=new Map(data.players.map(r=>[r[0],r[1]])),unique=new Map();
    for(const e of data.currentEvents){
      if(members.has(e[8])&&!unique.has(e[0]))unique.set(e[0],{e,name:members.get(e[8])||e[1]});
    }
    const events=[...unique.values()].sort((a,b)=>b.e[2].localeCompare(a.e[2])||a.e[0].localeCompare(b.e[0]));
    return {title:data.name,events};
  }

  async function fundingAnswer(question,result){
    const id=result.sector;
    const [scope,feed,weekly]=await Promise.all([fundingScope(id),record('today'),record('weekly-companies').catch(()=>null)]);
    const end=feed.through;
    const chosen=params.get('days');
    const days=/^(0|[1-9]\d{0,2})$/.test(chosen||'') && Number(chosen)<=730?Number(chosen):result.days;
    const start=days?new Date(Date.parse(end)-(days-1)*86400000).toISOString().slice(0,10):'';
    const rows=scope.events.filter(({e})=>!days || (/^\d{4}-\d\d-\d\d$/.test(e[2])&&e[2]>=start&&e[2]<=end));
    const firms=new Set(rows.map(r=>r.e[8]));
    const bar=heading(id==='topic-embodied-intelligence'?'研究专题 · 融资检索':'融资检索',scope.title+'融资',days?start+' 至 '+end:'全部时间　·　站内快照截至 '+end);
    bar.append(anchor('查看赛道',route('sector',id)));
    const tools=make('nav',null,'flow-tabs');tools.setAttribute('aria-label','披露时间');
    for(const v of [...new Set([7,30,90,...(days?[days]:[]),0])]){
      const a=anchor(v?'近 '+v+' 天':'全部时间',url({q:question,days:String(v)}));if(v===days)a.setAttribute('aria-current','page');tools.append(a);
    }
    host.append(tools);
    const area=make('section',null,'flow-funding');
    const summary=make('h2',firms.size+' 家公司　'+rows.length+' 笔披露');
    area.append(summary,make('small','按披露日期和当前业务分类统计，公司按档案去重。'));
    host.append(area);
    if(id==='topic-embodied-intelligence'){
      const panel=details('对照产品图谱');
      panel.id='membership';panel.className='topic-diff';area.append(panel);
      const action=anchor('查这些公司的投资机构',url({q:'投过具身智能的机构',memberScope:'research',days:String(days)}));
      area.append(action);
      panel.ontoggle=async()=>{
        if(!panel.open||panel.dataset.ready)return;
        panel.dataset.ready='1';
        const body=make('div','正在核对交易…');panel.append(body);
        try{
          const atlas=await record('sector-view-embodied');
          const left=new Map(rows.map(({e,name})=>[e[0],[e[8],name,e[2]]])),right=new Map();
          for(const [key,name,,deals] of atlas)for(const [day,,,eid] of deals){
            if(!days||(/^\d{4}-\d\d-\d\d$/.test(day)&&day>=start&&day<=end))right.set(eid,[key,name,day]);
          }
          const common=[...left.keys()].filter(k=>right.has(k)).length;
          body.replaceChildren();
          paragraph(body,'研究专题按业务方向、已核主营和周报关联收录。产品图谱按机器人产品与部件收录。按披露 ID 比对，两边共有 '+common+' 笔。');
          for(const [title,a,b] of [['仅研究专题',left,right],['仅产品图谱',right,left]]){
            const diff=[...a].filter(([key])=>!b.has(key)).sort((a,b)=>b[1][2].localeCompare(a[1][2]));
            const line=make('div');line.append(make('strong',title+' '+diff.length+' 笔'));
            if(diff.length)paged(line,diff,([key,[cid,label,date]])=>{
              const r=make('div');r.append(anchor(label,route('company',cid)),'　',anchor(date+' · 披露','deal.html?id='+key));return r;
            },title==='仅研究专题'?'researchDiff':'atlasDiff',6);
            body.append(line);
          }
          body.append(anchor('查看产品图谱','sectors.html?tab=events'+(days===30?'&days=30':'')));
        }catch{body.textContent='无法读取图谱，稍后可刷新重试。';}
      };
      if(params.get('compare')==='1'){
        panel.open=true;requestAnimationFrame(()=>panel.scrollIntoView({block:'center'}));
      }
    }
    if(typeof investorCompare!=='undefined')investorCompare.mountTray(area);
    const body=make('div');area.append(body);
    if(!rows.length)paragraph(body,'这个范围内暂未收录符合条件的融资。可切换时间或查看完整赛道。');
    else paged(body,rows,({e,name})=>{
      const line=make('article',null,'flow-row'),main=make('div'),acts=make('div',null,'flow-links');
      const label=anchor(name,route('company',e[8]));
      main.append(label,make('small',[e[2]||'日期待核',e[3]||'轮次未披露'].join('　·　')));
      acts.append(anchor('事件与来源','deal.html?id='+e[0]));
      if(weekly?.[e[8]]?.length)acts.append(anchor('相关周报',weekly[e[8]][0].href));
      if(typeof investorCompare!=='undefined')acts.append(investorCompare.button(e[8],name));
      line.append(main,make('strong',e[4]||'金额未披露'),acts);return line;
    },'financingMatches',12);
    if(weekly){
      const matches=[...firms].flatMap(key=>weekly[key]||[]).sort((a,b)=>b.week.localeCompare(a.week));
      const distinct=[...new Map(matches.map(v=>[v.href,v])).values()];
      researchBlock(host,distinct.slice(0,3));
    }
    const foot=make('div',null,'flow-links');foot.append(anchor('公司比较','compare.html'));
    host.append(foot);
  }

  async function fallbackLinks(q){
    const norm=compact(q);
    if(norm.length>=2){
      const reports=await record('answer-research').catch(()=>null);
      if(reports){
        const matches=Object.entries(reports).filter(([,r])=>[r.question,r.title].some(t=>t&&compact(t).includes(norm)));
        if(matches.length){
          const block=section('周报中的研究问题');block.className='flow-reading';
          for(const [key,r] of matches.slice(0,4)){
            const item=make('article');item.append(make('small',r.week),anchor(r.question||r.title,'report-'+key+'.html'));
            block.append(item);
          }
        }
      }
    }
    const tools=make('div',null,'flow-links');
    for(const [name,t] of themes)if(compact(q).includes(name)){
      tools.append(anchor('查看'+name.replace(/^ai/,'AI ')+'赛道',route('sector','topic-'+t)));break;
    }
    tools.append(anchor('在周报全文查找','reports.html?'+new URLSearchParams({q})+'#archive'),anchor('按条件找融资','search.html'));
    host.append(tools);
  }
  async function company(id){
    if(!objectId.test(id))throw Error('公司 ID 无效');
    const opened=await window.guanshiOpening;
    const [shard,briefs,weekly,paths,overview,linked]=opened?.id===id
      ? [opened.row,opened.brief,opened.weekly,opened.primary,opened.overview,opened.linked].map(value=>({[id]:value}))
      : await Promise.all([
      record('company-'+id.slice(0,2)),record('answer-briefs'),record('weekly-companies').catch(()=>null),
      record('primary-'+id[0]),record('company-overview-'+id.slice(0,2)).catch(()=>null),record('answer-evidence-links').catch(()=>null)
    ]);
    const row=shard[id], info=overview?.[id], note=linked?.[id]?.note;
    if(!row)throw Error('公司档案尚未收录。');
    if(row.redirect){if(!objectId.test(row.redirect)||row.redirect===id)throw Error('历史身份待核实');location.replace(route('company',row.redirect)+location.hash);return;}
    const brief=briefs[id],display=row.name,fields=row.research?.fields||{},docs=row.research?.documents||[];
    const rawClaims=docs.flatMap(d=>d.claims||[]).filter(c=>c.sources?.length);
    const intro=info?.introUnderReview ? null : info?.intro, recent=info?.recentBusiness;
    const business=note?{text:note.business,sources:[note.url]}:fields.business?.[0]||(brief?.business&&{text:brief.business,sources:[brief.source]})
      ||(intro?.title&&{text:intro.title,sources:[intro.url]})
      ||(recent?.text&&!recent.eventOnly&&{text:recent.text,sources:[recent.url]});
    const classification=row.classification,productEvidence=new Map((classification?.evidence||[]).map(e=>[e.id,e]));
    const verifiedProducts=(classification?.products||[]).filter(p=>p.factsVerified&&p.description&&p.evidenceRefs?.some(id=>productEvidence.has(id)));
    const primary=paths[id];
    const investment=industryLayout.investmentPath?.(primary,row.primaryId,row.sub);
    if(primary){
      const [slug,title,group,leaf,basis]=primary;
      row.sourceIndustry=[row.primary,row.sub].filter(Boolean).join(' / ');
      row.primary=title;row.primaryId='v2-'+slug;
      row.sub=leaf||(group==='待细分'?'':group);
      row.subsector={...row.subsector,group,direction:leaf};
    }
    const bar=heading('公司',display);
    const events=[...new Map(row.events.map(e=>[e[0],e])).values()];
    const included=new Set(info?.events||[]);
    const other=new Set(['股权转让','拟增资','介绍上市','股改折股','资产作价','多轮汇总','母公司上市','架构调整','持股披露']);
    const financing=events.filter(e=>info?included.has(e[0].split('=')[1]):!other.has(e[2]));
    const fundingIds=new Set(financing.map(e=>e[0]));
    companyHeader(bar,row,primary,info,financing,investment);
    bar.parentElement.classList.add('company-heading');
    globalThis.researchUpdates?.show(bar.parentElement,'company',id);
    const more=actions(bar,'company',id,display,route('company',id));
    const identity=details('主体资料');
    if(!row.registeredName&&recent?.declaredName&&!recent.eventOnly)paragraph(identity,'融资披露主体　'+recent.declaredName);
    for(const [label,names] of [['登记主体',[row.registeredName]],['曾用名',row.formerNames],['别名',row.aliases],['涉及主体待核',row.legalCandidates]]){
      const distinct=[...new Set((names||[]).filter(Boolean))];
      if(distinct.length)paragraph(identity,label+'　'+distinct.join('、'));
    }
    if(row.registration)identity.append(anchor(row.registration.creditCode,row.registration.source));
    for(const href of row.nameSources||[])identity.append(anchor('名称来源',href));
    const official=info?.officialSite;
    if(official?.source&&official.source!==official.url)identity.append(anchor('官网依据',official.source));
    if(primary?.[5])identity.append(anchor('产品分类来源',primary[5]));
    if(primary)paragraph(identity,'分类依据 · '+primary[4]+'　原档案 · '+row.sourceIndustry);
    if(row.subsector?.url)identity.append(anchor('细分赛道来源',row.subsector.url));
    identity.className='co-identity';
    if(typeof investorCompare!=='undefined'){
      const compare=more.querySelector('[data-investor-compare-company]');
      if(compare)bar.insertBefore(compare,bar.lastElementChild);
    }
    const g=grid();
    const biz=card(g,'business','业务概览'),fin=card(g,'financing','融资历史'),comp=card(g,'competition','竞争位置'),progress=card(g,'progress','关键进展',false);
    if(info?.introUnderReview && !business?.text)paragraph(biz.body,'原始页面返回异常，主营业务待复核。');
    const productPattern=/提供|支持|产品|部署|交付|研发|开发|服务|模型|平台|工具/u;
    // A model or platform mentioned in an analyst's question is not a delivery claim.
    const insight=fields.technology?.find(c=>matchingStatement(c,productPattern))||
      (!intro&&rawClaims.find(c=>c.text!==business?.text&&matchingStatement(c,productPattern)));
    const delivery=matchingStatement(insight,/部署|交付|集成|交互|销售|服务|采购/u)||matchingStatement(insight,productPattern);

    const summary=info?.topics?.find(t=>t[2]?.startsWith('产品资料已核 · '));
    if(summary&&!business?.text&&!verifiedProducts.length)paragraph(biz.body,summary[2].slice('产品资料已核 · '.length));
    if(business?.text&&(intro?.title||recent?.text||business.text!==delivery)&&!verifiedProducts.some(p=>p.description===business.text))paragraph(biz.body,business.text);
    if(note){
      if(note.milestone)fact(biz.body,note.stage,note.milestone);
      const proof=make('div',null,'co-proof');
      proof.append(anchor([note.source,note.date||'未标日期'].join(' · ')+' ↗',note.url),make('small',note.limit));
      biz.body.append(proof);
    }else if(business?.sources?.length){
      const source=business.sources[0],href=typeof source==='string'?source:source.url;
      if(/^https?:[/][/][^/?# ]+/.test(href||''))biz.body.append(anchor((source.title||'业务依据')+' ↗',href));
    }
    if(delivery&&!summary&&delivery!==business?.text&&!(intro?.title&&delivery.includes(intro.title))){
      fact(biz.body,'技术进展',delivery);
      const source=insight?.sources?.[0],href=typeof source==='string'?source:source?.url;
      if(/^https?:[/][/]/.test(href||''))biz.body.append(anchor('技术依据 ↗',href));
    }
    const products=linked?.[id]?.products;
    if(products?.length){
      const news=make('div',null,'co-products');
      news.append(make('strong','产品动态'));
      for(const p of products)news.append(anchor(p.name+' · '+p.source+(p.day?' · '+p.day+' '+(p.dateKind||'收录'):'')+' →',p.href));
      biz.body.append(news);
    }
    if(recent?.text&&recent.text!==business?.text){
      fact(biz.body,recent.eventOnly?'近期融资报道中的业务':'融资报道原文',recent.text);
      if(recent.eventOnly&&recent.declaredName)paragraph(biz.body,'报道涉及主体　'+recent.declaredName);
      if(recent.eventId)biz.body.append(anchor('对应融资披露 →','deal.html?id='+recent.eventId));
    }
    if(intro?.terms?.length&&!verifiedProducts.length)fact(biz.body,'业务关键词',intro.terms.join('、'));
    for(const product of verifiedProducts){
      fact(biz.body,[product.productName,product.group,product.direction].filter(Boolean).join(' · ')||'已核产品',product.description);
      if(!primary&&product.pathVerified)biz.body.append(anchor('查看同类产品',route('sector',product.rootId,{group:product.group,dir:product.direction})));
    }
    if(classification&&verifiedProducts.length)paragraph(biz.body,industryLayout.classificationLabel(classification)+
      (classification.verifiedAt?' · 核验 '+classification.verifiedAt.slice(0,10):''));
    const price=fields.commercial?.find(c=>/收费|价格|付费|续约/u.test(c.text));
    if(price){const line=price.text.split(/(?<=[。！？])/).find(t=>/收费|价格|付费|续约/u.test(t));fact(biz.body,'商业模式',line);}

    const diff=fields.difference||[];
    if(diff[0]){
      const comparison=diff[0].text.split(/(?<=[。！？])\s*/u).filter(Boolean);
      const common=comparison.find(t=>/两者|双方|共同|均涉及|同样/u.test(t));
      const positions=comparison.filter(t=>t!==common).slice(0,2);
      if(common)fact(comp.body,'可比依据',common);
      positions.forEach(t=>paragraph(comp.body,t));
    }
    if(diff[1])fact(comp.body,'比较重点',summaryText(diff[1].text));
    if(!diff.length){comp.s.remove();g.classList.add('sparse-grid');const adjacent=!primary&&row.sub&&row.primaryId?anchor('同方向公司',route('sector',row.primaryId,{sub:row.sub})):null;
      if(adjacent&&row.sub!=='待细分')more.append(adjacent);}
    if(row.sub&&row.primaryId)footer(comp.body,'查看同方向公司',route('sector',row.primaryId,primary?{group:primary[2],dir:primary[3]}:{sub:row.sub})+'#players');
    refs(biz.h,[info?.intro?.url,recent?.url,...(info?.financingProfile?.sources||[]),summary?.[3],...(business?.sources||[]),...(insight?.sources||[]),...(price?.sources||[]),
      ...verifiedProducts.flatMap(p=>(p.evidenceRefs||[]).map(id=>productEvidence.get(id)?.url).filter(Boolean))]);
    refs(comp.h,diff.flatMap(c=>c.sources||[]));if(!biz.body.childElementCount){
      if(events.length){paragraph(biz.body,'主营业务资料待核');const source=events[0][5]?.[0];if(source)biz.body.append(anchor('查看近期融资原文',source));}
      else biz.s.remove();
    }
    g.classList.add('company-profile');
    function participants(parties,href){
      const names=make('div'),groups=new Map(),originals=[];
      for(const [name,url] of parties||[]){
        const role=row.eventRoles?.[href]?.[name]?.filter(r=>r!=='投资方').join(' / ')||'';
        const mapping=info?.brands?.[url];
        const branded=mapping?.[0]===name;
        const [label,target]=branded?mapping.slice(1):[name,url];
        // Distinct roles, direct investments and related vehicles must not be conflated.
        const key=JSON.stringify([target,label,role,branded]);
        if(!groups.has(key))groups.set(key,{label,target,role,count:0});
        groups.get(key).count++;
        if(branded)originals.push({name,url,label,role});
      }
      for(const {label,target,role,count} of groups.values()){
        if(names.childNodes.length)names.append('、');
        names.append(globalThis.isInvestorRole?.(label)?label:anchor(label,target));
        if(count>1)names.append(make('small','（'+count+' 个主体）'));
        if(role)names.append(make('small',' '+role));
      }
      if(originals.length){
        const panel=details('查看出资主体（'+originals.length+'）');
        panel.className='co-vehicles';
        for(const {name,url,label,role} of originals){
          const line=make('div');
          line.append(make('small',[label,role].filter(Boolean).join(' · ')+'　'),anchor(name,url));
          panel.append(line);
        }
        names.append(panel);
      }
      return names;
    }
    function historyRows(block,items){
      table(block,['披露日期','轮次 / 类型','披露金额','参与方','来源'],items.map(([href,date,stage,amount,parties,sources])=>{
        const names=participants(parties,href),proof=make('span');
        for(const [index,url] of (sources||[]).entries()){
          const source=anchor('原文'+(sources.length>1?' '+(index+1):''),url);
          if(index)proof.append(' ');
          proof.append(source);
        }
        const dateLink=anchor(date||'日期待核',href);
        dateLink.setAttribute('aria-label',(date||'日期待核')+' 事件详情');
        if(row.sharedEvents?.includes(href.split('id=')[1])){
          dateLink.append(make('small','跨档案披露，全站计 1 笔','co-value'));
        }
        const amountCell=make('span',amount||'未披露');
        if(info?.values?.[href])amountCell.append(make('small','估值 '+info.values[href],'co-value'));
        return [dateLink,stage?anchor(stage,href):'—',amountCell,names.childNodes.length?names:'—',proof];
      }));
    }

    if(financing.length){
      if(financing.length>1)fin.body.append(financingSummary(financing));
      const roles=new Set(financing.flatMap(e=>Object.values(row.eventRoles?.[e[0]]||{}).flat()).filter(role=>role!=='投资方'));
      if(roles.size&&financing.length>1){
        const select=make('select');select.setAttribute('aria-label','按参与角色筛选融资事件');
        select.add(new Option('全部角色',''));
        for(const role of roles)select.add(new Option(role,role));
        fin.h.append(select);
        select.onchange=()=>{
          fin.body.querySelector('.record-table')?.remove();
          const list=financing.filter(e=>!select.value||Object.values(row.eventRoles?.[e[0]]||{}).some(items=>items.includes(select.value)));
          historyRows(fin.body,list);
          const summary=fin.body.querySelector('.co-facts');
          if(summary)summary.after(fin.body.lastElementChild);
        };
      }
      historyRows(fin.body,financing);
      if(row.primaryId&&row.primaryId!=='unknown'&&row.sub&&!/待细分|其他|未知/.test(row.sub)){
        const related=make('div',null,'company-research-links');
        related.append(anchor('近一年投过'+row.sub+'的机构',url({q:'近一年投过'+row.sub+'的机构'})),
          anchor('为项目找资金','projects.html?company='+id));
        fin.body.append(related);
      }
    }else fin.s.remove();
    if(row.namesakes?.length){
      const panel=details('其他同名档案（'+row.namesakes.length+'）');
      panel.className='peer-panel';
      for(const [key,legal,date,stage,area,sub] of row.namesakes){
        const item=make('div',null,'peer-row');
        const title=legal||[date,stage].filter(Boolean).join(' · ')||display;
        const meta=[legal?date:'',legal?stage:'',area,sub].filter(Boolean).join(' · ');
        item.append(rowLabel(anchor(title,route('company',key)),meta));
        panel.append(item);
      }
      g.append(panel);
    }
    const others=events.filter(e=>!fundingIds.has(e[0]));
    if(others.length)historyRows(card(g,'other-events','其他交易').body,others);
    for(const [key,title,items] of [['holdings','披露的机构股东',row.shareholdingDisclosures],['portfolio','披露的机构投资',row.portfolioDisclosures]]){
      if(!items?.length)continue;
      const panel=card(g,key,title);
      const latest=new Map(),earlier=[];
      for(const o of [...items].sort((a,b)=>(b.asOf||b.observedOn||b.publishedOn||'').localeCompare(a.asOf||a.observedOn||a.publishedOn||''))){
        const id=o.href||o.name;
        if(key==='holdings'&&latest.has(id))earlier.push(o);
        else latest.set(key==='holdings'?id:o,o);
      }
      const render=(body,list)=>table(body,['机构','持股或金额','披露日期','来源'],list.map(o=>[
        anchor(o.name,o.href),[o.percent&&o.percent+'%',o.reportedAmount&&[o.amountBasis,o.reportedAmount,o.reportedCurrency].filter(Boolean).join(' ')].filter(Boolean).join(' · ')||'—',
        [o.asOf&&'截至 '+o.asOf,o.observedOn&&'核验 '+o.observedOn].filter(Boolean).join(' · ')||o.publishedOn||'—',anchor('原文',o.source)]));
      render(panel.body,[...latest.values()]);
      if(earlier.length){
        const history=details('同一机构的其他披露 · '+earlier.length+' 条');
        render(history,earlier);
        panel.body.append(history);
      }
    }
    if(docs.length||Object.keys(fields).length){
      const article=section('研究资料',g);article.id='reading';
      for(const [key,title] of [['business','产品与客户'],['technology','技术与交付'],['commercial','商业化证据'],['difference','竞争与替代']]){
        const claims=fields[key]||[];if(!claims.length)continue;
        const group=make('article');group.append(make('h3',title));
        for(const c of claims){paragraph(group,c.text);if(c.limits?.length)group.append(make('small',c.limits.join(' ')));refs(group,c.sources);}
        article.append(group);
      }
      for(const doc of docs){const group=make('article');group.append(make('h3',doc.name));
        if(doc.question)fact(group,'跟踪问题',doc.question);
        for(const c of doc.claims||[]){paragraph(group,c.text);refs(group,c.sources);}
        footer(group,doc.date?'原始档案 · '+doc.date:'原始档案',doc.href);article.append(group);}
      if(params.get('panel')==='reading')article.scrollIntoView();
    }
    if(weekly?.[id]?.length){
      researchBlock(g,weekly[id]);
      const research=g.querySelector('.flow-reading');
      if(fin.s.isConnected)g.insertBefore(research,fin.s);
    }
    const lookup=anchor('查找周报提及','reports.html?'+new URLSearchParams({q:display})+'#archive');
    more.append(lookup);
    const advance=fields.technology?.[1]||fields.commercial?.find(c=>!c.status);
    if(advance)fact(progress.body,'公开进展',summaryText(advance.text,2));
    const question=docs.find(d=>d.question)?.question||row.profile?.question;
    if(question)fact(progress.body,advance||info?.changes?.length?'待核实':'',summaryText(question));
    if(question&&!advance&&!info?.changes?.length){
      progress.h.querySelector('h2').textContent='研究问题';
      if(docs.length)progress.h.append(anchor('查看研究资料','#reading'));
    }
    refs(progress.h,advance?.sources||[]);
    if(!advance&&!question&&!info?.changes?.length){
      if(info?.signal){
        fact(progress.body,info.signal.changeDate,info.signal.title);
        refs(progress.h,info.signal.sources||[]);
      }else progress.s.remove();
    }
    const main=companyLayout(g,info,primary,row,financing,identity,progress);
    if(!info&&!advance&&!question&&typeof investorEvidence!=='undefined'){
      investorEvidence.loadRelated({watches:[{target:{type:'company',id,name:row.name}}]}).then(data=>{
        const repeatsFinancing=i=>i.kind==='disclosure'&&i.title?.includes('融资披露')&&
          events.some(e=>e[1]===i.changeDate&&e[2]&&i.title.includes(e[2])&&(!e[3]||i.title.includes(e[3])||i.title.endsWith('· '+e[2])));
        const item=data.items?.find(i=>['disclosure','source','conflict'].includes(i.kind)&&!repeatsFinancing(i));
        if(item){main.append(progress.s);fact(progress.body,item.changeDate,item.title);refs(progress.h,item.sources||[]);}
        else if(['error','unavailable'].includes(data.status))biz.body.append(make('small','近期证据暂不可用','card-meta'));
      }).catch(()=>{biz.body.append(make('small','近期证据暂不可用','card-meta'));});
    }
    if(!info)main.append(make('small','同行和资本关系暂不可用，融资表按原始披露展示。','co-note'));
    if(row.research?.asOf)progress.body.append(make('small','研究截至 '+row.research.asOf,'card-meta'));
    if(typeof faStore!=='undefined')Promise.all([faStore.listResearch('judgment'),faStore.listProjects()]).then(([notes,projects])=>{
      for(const n of notes.filter(n=>n.targets?.some(t=>t.type==='company'&&t.id===id)))more.append(anchor(n.title,'judgments.html?judgment='+n.id));
      for(const p of projects.filter(p=>p.companyId===id))more.append(anchor(p.title,'projects.html?project='+p.id));
    }).catch(()=>{});
    jump();
  }
  function rowLabel(name,desc){const wrapper=make('div',null,'record-label');wrapper.append(name);if(desc)wrapper.append(make('small',desc));return wrapper;}
  async function sectorHistory(panel,company){
    const meta=company.stageMeta||{};
    panel.append(make('p',company.noFinancing?'尚未收录融资':'最新可定位事件　'+(company.latest||'日期待核')+' · '+(company.stage||'阶段未披露')));
    if(meta.known&&(meta.known[0]!==company.latest||meta.known[1]!==company.stage)){
      panel.append(make('p','最近已知阶段　'+meta.known[0]+' · '+meta.known[1]));
    }
    const latestIds=new Set(meta.latest||[]);
    for(const key of latestIds)panel.append(anchor('最新交易依据','deal.html?id='+key),document.createTextNode('　'));
    for(const key of meta.known?.[2]||[])if(!latestIds.has(key))panel.append(anchor('已知轮次依据','deal.html?id='+key),document.createTextNode('　'));
    if(meta.unordered?.length)panel.append(make('p','另有 '+meta.unordered.length+' 笔日期待核记录。'));
    if(meta.status==='tie')panel.append(make('p','同日或日期范围重叠的记录暂无法确定先后。'));
    if(meta.conflicts)panel.append(make('p','同一交易的来源对轮次记载不同，详见事件依据。'));
    const cls=company.topicClassification;
    if(cls){const evidence=make('details');evidence.append(make('summary','产品归类依据'),make('p',cls.basis||'依据待补'));for(const src of cls.sources||[]){const href=typeof src==='string'?src:src.url;if(href)evidence.append(anchor('来源',href),document.createTextNode('　'));}panel.append(evidence);}
    panel.append(anchor('查看公司档案',route('company',company.id)));
    const list=make('details'),body=make('div');list.append(make('summary','完整融资历史'),body);panel.append(list);
    list.ontoggle=async()=>{if(!list.open||body.childNodes.length)return;
    body.textContent='正在读取…';
    try{
      const archive=(await record('company-'+company.id.slice(0,2)))[company.id];
      if(!archive)throw Error('公司档案暂不可用');
      const seen=new Set(),history=(archive.events||[]).filter(e=>{
        if(!e[0]||seen.has(e[0])||['股权转让','拟增资','介绍上市', '股改折股', '资产作价','多轮汇总','母公司上市','架构调整','持股披露'].includes(e[2]))return false;
        seen.add(e[0]);return true;
      }).sort((a,b)=>(b[1]||'').localeCompare(a[1]||''));
      body.replaceChildren();if(!history.length)body.append(make('p','暂无已收录融资记录。'));
      for(const e of history){
        const item=make('article');item.append(anchor((e[1]||'日期未披露')+' · '+(e[2]||'轮次未披露'),e[0]),make('p','本轮融资额　'+(e[3]||'未披露')));
        const bound=meta.bounds?.[e[0].split('id=')[1]];
        if(bound)item.append(anchor('不晚于 '+bound.notAfter+' 已披露',bound.source));
        for(const [i,s] of (e[5]||[]).entries())if(/^https?:/.test(s)){const a=anchor('来源 '+(i+1),s);a.target='_blank';a.rel='noopener noreferrer';item.append(a,document.createTextNode('　'));}
        body.append(item);
      }
    }catch(error){body.textContent=error.message;}
    };
  }
  async function sector(id){
    const c={id,domain:params.get('domain')||'',tech:params.get('tech')||'',scene:params.get('scene')||'',form:params.get('form')||'',model:params.get('model')||'',group:params.get('group')||'',dir:params.get('dir')||'',sub:params.get('sub')||'',scope:params.get('scope')||'',basis:params.get('basis')==='historical'?'historical':'current',layout:params.get('layout')==='financing'||(!params.has('layout')&&params.has('selected'))?'financing':'products'};
    if(id.startsWith('v2-'))c.basis='current';
    const data=await industryScope(c),{rows,events,title,concept,available}=data;
    const link=(change={})=>route('sector',id,{...c,...change});
    const name=[title,c.domain,c.group,c.dir,c.tech,c.scene,c.form,c.model,c.sub&&(!c.group&&!c.dir)?c.sub:''].filter(Boolean).join(' / ');
    const bar=heading(concept?'研究专题':'业务领域',name,new Set(rows.map(r=>r.id)).size+' 家公司　·　'+events.length+' 笔独立融资');
    if(!c.domain&&!c.tech&&!c.scene&&!c.form&&!c.model&&!c.group&&!c.dir&&!c.sub&&c.basis==='current')actions(bar,'sector',id,title,link());
    else if(window.watchWork){
      const spec={question:name+(c.basis==='historical'?' · 历史分类':''),mode:'industry',conditions:c,timeRange:'最新完整公开快照',targets:[{type:'sector',id,name:title}],verificationPoints:[],href:link()};
      bar.append(watchWork.queryButton(spec,{version:(await record('answer-version')).version,complete:true,rows:industryWatchRows(rows,events)}),anchor('全部'+title,route('sector',id)));
    }
    const layout=make('section',null,'industry-main');layout.setAttribute('aria-label','公司与产品');layout.id='structure';host.append(layout);
    const views=make('nav',null,'industry-view-switch');views.setAttribute('aria-label','赛道查看方式');
    for(const [value,label] of [['products','公司与产品'],['financing','融资分布']]){
      const a=anchor(label,link({layout:value})+'#structure');
      if(c.layout===value)a.setAttribute('aria-current','page');views.append(a);
    }
    views.append(anchor('最新融资','#financing'),anchor('研究进展','#research'));
    if(id==='topic-embodied-intelligence'){
      views.append(anchor('研究专题与产品图谱的差异',url({q:'近30天具身智能融资',compare:1})+'#membership'));
    }
    layout.append(views);
    if(c.layout==='products')layout.append(make('p','先按业务类型与产品方向找到同类，再比较技术方向、客户场景和商业化证据。','industry-reading-guide'));
    if(id==='ai'||id==='robotics-automation'){
      const related=make('div',null,'industry-topic-links');related.append(anchor('具身智能专题',route('sector','topic-embodied-intelligence')));layout.append(related);
    }else if(id==='topic-embodied-intelligence'){
      const related=make('div',null,'industry-topic-links');related.append(anchor('全部机器人与自动化',route('sector','robotics-automation')),anchor('人工智能',route('sector','ai')));layout.append(related);
    }
    const filters=make('form',null,'industry-scope');filters.action='answer-work.html';
    for(const [key,value] of Object.entries({type:'sector',id,scope:c.scope,sub:c.sub,layout:c.layout})){
      if(!value)continue;const h=make('input');h.type='hidden';h.name=key;h.value=value;filters.append(h);}
    function select(label,key,opts,value){
      const l=make('label',label+'　'),el=make('select');el.name=key;
      for(const [v,n] of opts)el.add(new Option(n,v,false,v===value));l.append(el);filters.append(l);return el;
    }
    const basis=select('分类口径','basis',[['current','当前业务'],['historical','事件记录']],c.basis);
    if(id.startsWith('v2-'))basis.closest('label').hidden=true;
    const domains=[...new Set(available.map(r=>r.root))].sort((a,b)=>a.localeCompare(b,'zh'));
    const domain=concept&&domains.length>1?select('业务领域','domain',[['','全部'],...domains.map(v=>[v,v])],c.domain):null;
    const target=available.filter(r=>!c.domain||r.root===c.domain);
    const groups=[...new Set(target.map(r=>r.group))].sort((a,b)=>a.localeCompare(b,'zh'));
    const groupOptions=[['','全部'],...groups.map(v=>[v,v])];
    if(c.group&&!groups.includes(c.group)&&target.some(r=>r.legacyGroup===c.group))groupOptions.push([c.group,'原分组：'+c.group]);
    const group=select('业务类型','group',groupOptions,c.group);
    const directions=[...new Set(target.filter(r=>(!c.group||r.group===c.group||r.legacyGroup===c.group)&&r.direction).map(r=>r.direction))].sort((a,b)=>a.localeCompare(b,'zh'));
    const direction=select('产品方向','dir',[['','全部'],...directions.map(v=>[v,v])],c.dir);
    const applied=[['技术方向','tech','technology'],['应用场景','scene','scenarios']];
    if(id==='topic-embodied-intelligence')applied.push(['机器人形态','form','forms'],['商业模式','model','models']);
    for(const [label,key,field] of applied){
      const list=[...new Set(target.flatMap(r=>r[field]||[]))].filter(Boolean).sort((a,b)=>a.localeCompare(b,'zh'));
      if(list.length||c[key]){const el=select(label,key,[['','全部'],...list.map(v=>[v,v])],c[key]);el.onchange=()=>filters.requestSubmit();}
    }
    if(domain)domain.onchange=()=>{group.value='';direction.value='';filters.requestSubmit();};
    group.onchange=()=>{direction.value='';filters.requestSubmit();};basis.onchange=()=>filters.requestSubmit();direction.onchange=()=>filters.requestSubmit();
    const advanced=make('details',null,'industry-advanced');
    const active=[c.basis==='historical'?'事件记录':'',c.form,c.model].filter(Boolean);
    advanced.append(make('summary','更多筛选'+(active.length?' · '+active.join(' / '):'')));
    for(const field of ['basis','form','model']){
      const control=filters.elements.namedItem(field);if(control)advanced.append(control.closest('label'));
    }
    filters.append(advanced);layout.append(filters);
    const matrix=make('div');layout.append(matrix);
    let displayRows=rows;
    if(c.layout==='financing'){
      const stages=Object.assign({},...await Promise.all([...new Set(rows.map(r=>r.id[0]))]
        .map(prefix=>record('industry-latest-'+prefix))));
      const changes=new Map();
      for(const {e} of events){
        if(!changes.has(e[8]))changes.set(e[8],[]);
        changes.get(e[8]).push({date:e[2],kind:'融资披露',label:e[3]||'阶段未披露',href:'deal.html?id='+e[0]});
      }
      displayRows=rows.map(r=>({...r,stage:stages[r.id]?.[1],latest:stages[r.id]?.[0],stageMeta:stages[r.id]?.[2],noFinancing:!stages[r.id],changes:changes.get(r.id)||[]}));
    }
    const evidence=c.layout==='products'?await record('answer-evidence-links').catch(()=>null):null;
    if(c.layout==='products'&&evidence){
      const latest=new Map();
      for(const {e} of events)if(e[2]&&(!latest.has(e[8])||e[2]>latest.get(e[8])[2]))latest.set(e[8],e);
      displayRows=rows.map(r=>({...r,linked:evidence[r.id],lastEvent:latest.get(r.id)}));
    }
    const options={rows:displayRows,compact:!!evidence,scopeKey:'sector:'+id,sortLabel:'按最新可定位融资事件的阶段归列',detail:sectorHistory};
    if(c.layout==='products')industryLayout.renderProducts(matrix,options);else industryLayout.render(matrix,options);
    const tools=make('div',null,'industry-controls industry-layout');layout.insertBefore(tools,filters);tools.append(filters);
    const toolbar=matrix.querySelector('.industry-toolbar');if(toolbar)tools.append(toolbar);
    const g=grid(),fin=card(g,'financing','最新融资'),research=card(g,'research','研究进展',false);
    for(const block of [fin,research]){
      const back=anchor('回到赛道','#structure');back.className='flow-back';block.h.append(back);
    }
    layout.tabIndex=-1;
    const pageSize=10,limit=Math.max(pageSize,Number(history.state?.industryEvents)||pageSize);
    const eventRows=items=>items.map(({e,path,name})=>{
      const number=e[3]||'轮次未披露',category=path.direction||path.group,selected=anchor(category,link({group:path.group,dir:path.direction})+'#structure');
      const a=e[8]?anchor(name,route('company',e[8])):make('span',name);
      return [a,selected,anchor(number,'deal.html?id='+e[0]),e[4]||'未披露',e[2]||'日期待核'];
    });
    if(events.length){let n=limit;function draw(){
      fin.body.replaceChildren();table(fin.body,['公司','细分赛道','轮次','本轮融资额','披露日'],eventRows(events.slice(0,n)));
      if(n<events.length){const more=make('button','更多融资 · 其余 '+(events.length-n)+' 笔','card-link');more.onclick=()=>{n+=25;history.replaceState({...history.state,industryEvents:n},'');draw();};fin.body.append(more);}
    }draw();}else paragraph(fin.body,'当前范围未收录融资记录。');
    const [reports,obj]=await Promise.all([record('answer-research'),record('answer-report-objects')]);
    const ids=new Set(rows.map(r=>r.id));const related=[];
    for(const [key,r] of Object.entries(reports)){
      const terms=(obj[key]||[]).filter(([key])=>ids.has(key));
      if(terms.length)related.push({key,r,terms});else if(concept&&!c.domain&&!c.tech&&!c.scene&&!c.form&&!c.model&&!c.group&&!c.dir&&!c.sub&&data.reportIds.includes(key))related.push({key,r,terms:[]});
    }
    const renderReport=({key,r,terms})=>{const block=make('article',null,'record-label');block.append(anchor(r.title,terms[0]?.[2]||route('research',key)),
      make('small',terms.length?'本范围 · '+[...new Set(terms.map(t=>t[1]))].slice(0,3).join('、'):summaryText(r.reading_lead||r.summary)));return block;};
    if(related.length)paged(research.body,related,renderReport,'industryReports',3);else paragraph(research.body,'暂无可归属于当前范围的研究证据。');
    if(location.hash==='#players')layout.scrollIntoView();else jump();
  }
  async function research(id){
    const [reports,related]=await Promise.all([record('answer-research'),record('answer-report-objects')]);
    if(!Object.hasOwn(reports,id))throw Error('研究期次未收录。');
    const r=reports[id],bar=heading('研究专题',r.title,[r.backfilled?r.week+' 期':r.published||r.week,r.backfilled&&r.backfilled+' 补编',(r.start&&r.end)?r.start+' 至 '+r.end:''].filter(Boolean).join(' · '));
    actions(bar,'research',id,r.title,route('research',id),[anchor('阅读完整原文','report-'+id+'.html')]);
    const g=grid(),insight=card(g,'conclusion','核心结论'),evidence=card(g,'evidence','关键依据',false),linked=card(g,'objects','相关对象'),changes=card(g,'changes','最新变化',false);
    paragraph(insight.body,summaryText(r.reading_lead||r.summary,2));
    for(const e of r.events.slice(0,3))fact(evidence.body,e.title,summaryText(e.summary));
    refs(evidence.h,r.events.slice(0,3).flatMap(e=>e.sources||[]));refs(insight.h,r.sources);
    for(const [key,label] of (related[id]||[]).slice(0,4))linked.body.append(rowLabel(anchor(label,route('company',key)),'公司'));
    linked.body.append(rowLabel(anchor('赛道研究',route('sector','topic-'+r.topic)),r.title.split('｜')[0]));
    const newer=Object.entries(reports).filter(([,x])=>x.topic===r.topic&&x.week>r.week).sort((a,b)=>b[1].week.localeCompare(a[1].week))[0];
    if(r.updated)fact(changes.body,'本期修订',r.updated);if(newer)changes.body.append(rowLabel(anchor(newer[1].title,route('research',newer[0])),'同一赛道后续研究'));
    if(!r.updated&&!newer)paragraph(changes.body,'尚无后续修订。');jump();
  }
  const types={company:'公司',institution:'机构',fund:'基金',sector:'赛道与方向',research:'研究'};
  function criteria(spec){
    const form=make('form',null,'aw-filters');form.action='answer-work.html';
    if(params.has('saved')) {const id=make('input');id.type='hidden';id.name='saved';id.value=params.get('saved');form.append(id);}
    else {const q=make('input');q.type='hidden';q.name='q';q.value=spec.question;form.append(q);}
    function selector(label,name,choices,value){
      const l=make('label',label+'　'),sel=make('select');sel.name=name;
      for(const [key,text] of choices)sel.add(new Option(text,key,false,String(value)===key));l.append(sel);form.append(l);
    }
    if(spec.mode==='portfolio'){
      const area=make('label','投资方向　'),v=make('input');v.name='sector';v.value=spec.conditions.sector;area.append(v);form.append(area);
      if(spec.conditions.sector==='具身智能')selector('匹配范围','memberScope',[['research','研究专题成员'],['direction','投资方向标签']],spec.conditions.memberScope||'direction');
      const picker=make('div',null,'round-picker'),field=make('input');
      picker.setAttribute('role','group');picker.setAttribute('aria-label','参投轮次，可多选');
      picker.append(make('span','参投轮次'));
      field.type='hidden';field.name='roundGroup';form.append(field,picker);
      const selected=new Set(selectedRounds(spec.conditions.roundGroup));
      const exact=make('select');exact.setAttribute('aria-label','精确轮次');
      exact.add(new Option('精确轮次',''));
      for(const [key,label] of exactStages)exact.add(new Option(label,key,false,selected.has(key)));
      exact.onchange=()=>{selected.clear();if(exact.value)selected.add(exact.value);refreshRounds()};
      function refreshRounds(){
        field.value=selectedRounds([...selected].join(',')).join(',');
        for(const button of picker.querySelectorAll('button')){
          button.setAttribute('aria-pressed',String(button.value?selected.has(button.value):!selected.size));
        }
      }
      for(const [key,label] of roundChoices){
        const button=make('button',label);button.type='button';button.value=key;
        button.onclick=()=>{
          if(exact.value){exact.value='';selected.clear();}
          if(!key)selected.clear();
          else if(selected.has(key))selected.delete(key);
          else selected.add(key);
          refreshRounds();
        };
        picker.append(button);
      }
      picker.append(exact);
      refreshRounds();
      selector('披露时间','days',[...new Set([0,7,30,90,183,365,spec.conditions.days||0])].sort((a,b)=>a-b).map(d=>[String(d),d===365?'近一年':d===183?'近半年':d?'近 '+d+' 天':'不限时间']),spec.conditions.days);
    }else if(spec.mode==='capital'){
      selector('投资记录','sector',[['机器人','机器人'],['','全部']],spec.conditions.sector);
      selector('币种','currency',[['CNY','人民币'],['','全部']],spec.conditions.currency);
      selector('募集披露','days',[['90','近 90 天'],['30','近 30 天'],['365','近一年'],['0','不限时间']],spec.conditions.days);
      if(spec.conditions.q)paragraph(form,'仍按名称检索的原文片段「'+spec.conditions.q+'」');
    }else if(spec.mode==='evidence'){
      const l=make('label','公司业务方向　'),f=make('input');f.name='focus';f.value=spec.conditions.focus||'';l.append(f);form.append(l);
      const values=[...new Set([0,7,30,90,spec.conditions.days||0])].sort((a,b)=>a-b);
      selector('证据披露时间','days',values.map(v=>[String(v),v?'近 '+v+' 天':'当前已收录证据']),spec.conditions.days||0);
      if(spec.conditions.residual)paragraph(form,'尚未执行的限定「'+spec.conditions.residual+'」。结果仅依据已列条件，需另核这项要求。');
    }else if(spec.mode==='search'){
      selector('对象类型','kind',[['all','全部'],...Object.entries(types)],spec.conditions.kind);
    }
    if(form.querySelector('select')){
      form.append(make('button','应用条件'));
      if(spec.mode==='portfolio'){
        const c=spec.conditions,selected=selectedRounds(c.roundGroup);
        const names=new Map([...roundChoices,...exactStages]);
        const label=[c.memberScope==='research'&&c.sector==='具身智能'?'专题成员':'按方向',selected.map(k=>names.get(k)).join('、')||'全部轮次',c.days===365?'近一年':c.days?'近 '+c.days+' 天':'不限时间'].join(' · ');
        const panel=details(label+'　调整筛选');
        panel.className='portfolio-options';
        const narrow=matchMedia('(max-width:760px)');
        panel.open=!narrow.matches;
        narrow.addEventListener('change',()=>{panel.open=!narrow.matches});
        panel.append(form);host.append(panel);
      }else host.append(form);
    }
  }
  async function search(spec){
    if(!spec){heading('统一搜索','查对象或研究问题');paragraph(host,'输入公司简称、机构全称、基金、LP、赛道方向或想核实的问题。');return;}
    const q=spec.question;
    for(const k of ['kind','sector','currency','days','focus'])if(params.has(k)){
      const value=params.get(k);if(k==='days'&&!/^\d{1,3}$/.test(value))continue;
      spec.conditions[k]=k==='days'?Number(value):value;
    }
    if(spec.mode==='portfolio'&&spec.conditions.sector==='具身智能'&&(!params.has('saved')||params.has('memberScope')))
      spec.conditions.memberScope=params.get('memberScope')==='direction'?'direction':'research';
    if(spec.mode==='portfolio'&&params.has('roundGroup'))spec.conditions.roundGroup=selectedRounds(params.getAll('roundGroup').join(',')).join(',');
    if(['portfolio','evidence','capital'].includes(spec.mode))spec.timeRange=spec.conditions.days?'滚动 '+spec.conditions.days+' 个上海自然日':'当前已收录证据';
    if(spec.conditions.memberScope==='research'&&spec.conditions.sector==='具身智能'&&spec.conditions.days)spec.timeRange='截至最近披露日的 '+spec.conditions.days+' 天';
    const input=document.getElementById('site-query');if(input)input.value=q;
    if(spec.mode==='portfolio'){
      host.classList.add('portfolio-view');
      host.replaceChildren(make('h1',spec.conditions.sector+' · 投资机构'));
      document.title=spec.conditions.sector+'投资机构 · 观势';
    }else heading(['evidence','research'].includes(spec.mode)?'研究问题':'条件检索',q);
    criteria(spec);
    const result=await evaluate(spec);
    if(result.unrecognized){
      const filter=host.querySelector('.portfolio-options');if(filter)filter.open=true;
      const area=section('请确认投资方向');
      paragraph(area,'没有识别出「'+result.unrecognized+'」。时间和轮次已保留，修改方向后可重新查询。');
      const hints=[...knownSectors(await record('answer-taxonomy')).values()]
        .filter(v=>v.length>=2&&sectorKey(result.unrecognized).includes(sectorKey(v))).sort((a,b)=>b.length-a.length);
      for(const v of hints.slice(0,3)){
        const btn=make('button','改为 '+v);btn.type='button';
        btn.onclick=()=>{const form=host.querySelector('.aw-filters');form.elements.sector.value=v;form.requestSubmit()};
        area.append(btn);
      }
      return;
    }
    if(result.errors.length)paragraph(host,'部分索引读取失败：'+result.errors.join('、')+'。请刷新重试。');
    if(!spec.timeRange)spec.timeRange=spec.conditions.days?'滚动 '+spec.conditions.days+' 个上海自然日':'当前公开档案';
    spec.targets??=[];spec.verificationPoints??=spec.mode==='research'?[q]:[];
    if(spec.mode==='portfolio'){
      const byTopic=spec.conditions.sector==='具身智能'&&spec.conditions.memberScope==='research';
      const rule=byTopic?'按具身智能研究专题内的披露匹配':'按当前行业与方向标签匹配，沿用历史标签时单独标明';
      paragraph(host,rule+'。'+(result.windowStart?(result.windowEnd?result.windowStart+' 至 '+result.windowEnd:'统计自 '+result.windowStart+' 起。'):''));
    }
    const bar=make('div',null,'aw-actions');host.append(bar);
    if(window.watchWork&&result.complete&&!result.unrecognized)bar.append(watchWork.queryButton(spec,result));
    if(spec.mode==='portfolio')host.querySelector('.portfolio-options').after(bar);
    if(spec.mode==='capital')paragraph(host,'按具体基金及对应管理人的历史案例交叉筛选。关键条件缺失 '+result.unknown+' 只；当前投资策略、可投余额与接洽意愿需另行核实。');
    if(spec.mode==='evidence')paragraph(host,'仅核对已关注公司的商业化资料和具名研究证据。已关注公司 '+spec.targets.length+' 家；具体方向 '+(spec.conditions.focus||'不限')+'。时间范围：'+spec.timeRange+'。首次检索列出现有证据，保存后区分新增、修订与历史补录。');
    if(spec.mode==='research')paragraph(host,'已有研究按主题「'+tokens(q).join('、')+'」检索；公司研究按问题选取商业、竞争或技术依据。周报保留原期判断和证据。');
    const rows=result.rows;
    if(!rows.length&&result.errors.length)return;
    if(!rows.length){const s=section('暂无可核实结果');paragraph(s,'可以修改名称或可见条件重新检索。');return;}
    if(spec.mode==='portfolio'){
      const cases=new Map();
      for(const r of rows){
        if(!cases.has(r.evidenceHref))cases.set(r.evidenceHref,[]);
        cases.get(r.evidenceHref).push(r);
      }
      const events=[...cases.values()];
      const caption=make('p',rows.length.toLocaleString('en-US')+' 家机构 · 每家取最近匹配案例，同轮合并','portfolio-count');
      const table=make('table'),head=table.createTHead().insertRow(),body=table.createTBody();
      for(const title of ['披露日期','投资机构','被投公司','参投轮次','细分方向'])head.append(make('th',title));
      const more=make('button','查看更多'),tools=make('div',null,'portfolio-tools');
      const filter=make('input');filter.type='search';filter.placeholder='筛选机构、公司或细分方向';filter.setAttribute('aria-label',filter.placeholder);
      tools.append(caption,filter);host.append(tools,table,more);
      let offset=0,shown=events;
      function next(){
        for(const group of shown.slice(offset,offset+25)){
          const first=group[0],tr=body.insertRow();
          tr.insertCell().append(anchor(first.date,first.evidenceHref));
          const firms=tr.insertCell();
          group.forEach((r,i)=>{if(i)firms.append(make('span','、','co-investor-sep'));firms.append(anchor(r.label,r.href));});
          const company=first.companyHref?anchor(first.facts.最近已披露投资,first.companyHref):make('span',first.facts.最近已披露投资);
          if(first.companyHref)company.title='查看公司档案';const cell=tr.insertCell();cell.append(company);cell.dataset.sector=first.direction||'';
          tr.insertCell().append(anchor(first.stage,first.evidenceHref));
          tr.insertCell().textContent=(first.direction||'—')+(first.historical?'（披露时）':'');
        }
        offset+=25;more.hidden=offset>=shown.length;
        if(!more.hidden)more.textContent='查看更多（剩余 '+(shown.length-offset)+' 组）';
      }
      filter.oninput=()=>{
        const term=normalize(filter.value);
        shown=events.filter(group=>group.some(r=>match(term,r.label,r.facts.最近已披露投资,r.direction)));
        caption.textContent=term?'匹配 '+shown.length+' 组披露':rows.length.toLocaleString('en-US')+' 家机构 · 每家取最近匹配案例，同轮合并';
        offset=0;body.replaceChildren();next();
      };
      more.onclick=next;next();return;
    }
    for(const [type,title] of Object.entries(types)){
      const matches=rows.filter(r=>r.type===type);if(!matches.length)continue;
      const s=section(title+' · '+matches.length);
      paged(s,matches,r=>{
        const item=make('article',null,'aw-row');item.append(anchor(r.label,r.href));
        if(r.details)item.append(make('small',r.details));if(r.evidenceHref)item.append(anchor(r.type==='deal'?(r.facts.轮次||'事件详情'):'投资披露',r.evidenceHref));if(r.sourceList)refs(item,r.sourceList);
        if(r.limits?.length)paragraph(item,'证据边界 · '+r.limits.join(' '));
        if(r.question)paragraph(item,'待验证 · '+r.question);
        if(r.companyLink)item.append(anchor('关联公司档案',r.companyLink));
        if(r.type==='company'&&typeof investorCompare!=='undefined')item.append(investorCompare.button(r.entityId,r.label));
        if(spec.mode==='research'&&r.type==='research'){
          const words=tokens(q);const event=(r.facts.events||[]).find(([t,summary])=>words.some(w=>normalize(t+' '+summary).includes(w)));
          if(event){paragraph(item,event[0]+'　'+event[1]);refs(item,event[2]);}
        }
        return item;
      },'aw'+type,5);
    }
  }
  async function questionTopic(spec){
    const result=await evaluate(spec);const rows=result.rows;
    const bar=heading('研究专题',spec.question);
    if(!rows.length){paragraph(host,result.complete?'现有研究尚未给出可引用的回答。':'部分研究索引暂不可用。');return;}
    if(window.watchWork&&result.complete&&!result.unrecognized)bar.append(watchWork.queryButton({...spec,timeRange:'已发表研究',targets:[],verificationPoints:[spec.question]},result));
    const g=grid(),insight=card(g,'conclusion','核心结论'),basis=card(g,'evidence','关键依据',false),objects=card(g,'objects','相关对象'),changes=card(g,'changes','最新变化',false);
    const first=rows.find(r=>r.sourceList?.length)||rows[0];fact(insight.body,first.label,summaryText(first.details,2));footer(insight.body,'深入阅读',first.href);
    const evidence=rows.slice(0,3);for(const r of evidence)basis.body.append(rowLabel(anchor(r.label,r.href),r.date||'资料日期未列明'));
    refs(basis.h,evidence.flatMap(r=>r.sourceList||r.facts?.events?.[0]?.[2]||[]));
    const byHref=new Map(rows.filter(r=>r.companyLink).map(r=>[r.companyLink,r.label.replace(/ · 公司研究$/,'')]));
    const [reportLinks,reports]=await Promise.all([record('answer-report-objects'),record('answer-research')]);
    for(const r of rows){for(const [id,name] of reportLinks[r.entityId]||[])byHref.set(route('company',id),name);}
    for(const [href,name] of [...byHref].slice(0,5))objects.body.append(rowLabel(anchor(name,href),'公司'));
    if(!byHref.size)paragraph(objects.body,'相关公司身份待核实。');
    const latest=rows.filter(r=>r.date).sort((a,b)=>b.date.localeCompare(a.date))[0];
    if(latest){fact(changes.body,latest.date,latest.label);const report=reports[latest.entityId];if(report?.updated)paragraph(changes.body,report.updated);}
    else paragraph(changes.body,'研究更新日期待核实。');
  }
  async function run(){
    const type=host.dataset.companyEntry?'company':params.get('type'),id=params.get('id');
    if(!id&&host.dataset.default){location.replace(host.dataset.default);return;}
    if(type==='company')await company(id);
    else if(type==='sector')await sector(id);
    else if(type==='research')await research(id);
    else if(params.has('saved')){
      const spec=await watchWork.saved(params.get('saved'));if(!spec)throw Error('此浏览器找不到这份保存查询。可从统一搜索重新建立。');
      if(spec.mode==='report')await research(spec.conditions.id);
      else if(spec.mode==='industry'){location.replace(route('sector',spec.conditions.id,spec.conditions));}
      else if(spec.mode==='concept'){location.replace(route('sector',spec.conditions.id,{sub:spec.conditions.sub}));}
      else if(spec.mode==='sector'){location.replace(spec.href.startsWith('answer-work.html?saved=')?route('sector',spec.conditions.sector,{sub:spec.conditions.sub,scope:spec.conditions.branch?'branch':''}):spec.href);}
      else await search(spec);
    }else{
      const q=params.get('q')?.trim();
      if(!q){heading('搜索','查找对象或研究问题');document.getElementById('site-query')?.focus();return;}
      const input=document.getElementById('site-query');if(input)input.value=q;
      const result=await resolve(q);
      if(result.mode==='direct'){location.replace(result.options[0].href);return;}
      if(result.mode==='funding'){await fundingAnswer(q,result);return;}
      if(result.mode==='collection'){await search(result.spec);return;}
      if(result.mode==='topic'){await questionTopic(result.spec);return;}
      heading('搜索',result.mode==='ambiguous'?'请选择对象':'未找到精确匹配',q);
      if(result.unsupported)paragraph(host,'布局方向「'+result.unsupported+'」尚未识别。');
      const picks=make('div',null,'intent-candidates');
      for(const v of result.options){const a=anchor(v.name,v.href);a.append(make('small',[kindLabels[v.kind],v.context].filter(Boolean).join(' · ')));picks.append(a);}
      host.append(picks);
      if(!result.options.length){
        const parsed=fundingQuestion(q);
        if(parsed?.subject)paragraph(host,'尚不能按「'+parsed.subject+'」完整筛选。请保留需要的条件，或在融资检索中分项选择。');
        else paragraph(host,'可继续查找周报全文，或按融资条件筛选。');
      }
      await fallbackLinks(q);
    }
  }
  run().catch(e=>{heading('读取状态','暂时无法打开');paragraph(host,e.message);const b=make('button','重新读取');b.onclick=()=>location.reload();host.append(b);});
})();
