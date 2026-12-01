/* Public lookup and local query re-evaluation share the same predicates. */
(() => {
  'use strict';
  const params = new URLSearchParams(location.search);
  const cache = new Map();
  const normalize = value => String(value || '').normalize('NFKC').trim().toLowerCase();
  const objectId = /^[a-f0-9]{24}$/;
  const record = key => {
    if (!cache.has(key)) cache.set(key, fetch('records/'+key+'.json').then(response => {
      if (!response.ok) throw Error('公开数据暂时无法读取：'+key);
      return response.json();
    }).catch(error => {cache.delete(key); throw error;}));
    return cache.get(key);
  };
  const url = values => 'answer-work.html?'+new URLSearchParams(Object.entries(values).filter(([,v]) => v != null && v !== ''));
  const route = (type,id,extra={}) => url({type,id,...extra});
  const tokens = text => {
    const found = normalize(text).split(/(?:的|出现了哪些|有哪些|怎么样|如何|竞争格局|商业模式|技术瓶颈|有没有|是怎样|是什么|请分析|分析一下|解释|最近|关注|公司|新的|[\s、，,？?]+)/u).filter(t => t.length>1);
    return [...new Set(found.length ? found : [normalize(text)])].filter(Boolean);
  };
  function parse(question) {
    const q = question.trim();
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
    const aliases=tax.equivalents?.[root]||{};
    return Object.hasOwn(aliases,value)?aliases[value]:value;
  }
  function queryTopic(question) {
    if(/商业模式|收费/u.test(question))return /收费|付费|订阅|收入|商业模式|计费|复购|定价/u;
    if(/竞争|竞对/u.test(question))return /竞争|竞品|替代|对照|差异|对比/u;
    if(/技术瓶颈/u.test(question))return /技术|瓶颈|限制|可靠|误差|失败|性能/u;
    return null;
  }
  function inWindow(date,days) {
    if (!days) return true;
    const today = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date());
    const start = new Date(Date.parse(today)-Number(days-1)*86400000).toISOString().slice(0,10);
    return date>=start && date<=today;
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
            if(events.length&&(!c.days||r.published&&inWindow(r.published,c.days)))out.push({...row('research',key+':'+t.id,r.title,route('research',key),company.name+' · '+events[0].summary,{关联公司:t.id,证据:events.map(e=>[e.title,e.summary,e.sources])},r.published),sourceList:events[0].sources});
          }
          for(const [i,claim] of (company.research?.fields?.commercial||[]).entries()){
            if(/待验证|未披露|待核实/u.test([claim.kind,claim.status].join(' ')) || !claim.sources?.length || (c.days&&(!claim.date||!inWindow(claim.date,c.days))))continue;
            out.push({...row('research',t.id+':commercial:'+i,company.name+' · 商业化证据',route('company',t.id),claim.text,{关联公司:t.id,证据:claim.text,来源:claim.sources},claim.date||''),sourceList:claim.sources});
          }
        }
        return out;
      });return result;
    }
    if (mode==='report') {
      await source('研究原期',async()=>{
        const r=(await record('answer-research'))[c.id];return r?[row('research',c.id,r.title,route('research',c.id),'',{结论:r.summary,证据:r.events.map(e=>[e.title,e.summary,e.sources])},r.published)]:[];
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
      return data.rows.filter(([name,,,,aliases])=>match(q,name,...aliases)).map(([name,id,t,,,count,domain])=>
        row('institution',id,name,'institution.html?id='+id,[data.types[t],domain].filter(Boolean).join(' · '),{cases:count}));
    }));
    if((include('fund')||include('lp'))&&mode!=='research') jobs.push(source('基金与 LP',async()=>(await record('capital-index'))
      .filter(f=>include(f.kind)&&match(q,f.name,...(f.aliases||[]))).map(f=>row(f.kind,f.id,f.name,f.href,f.context,{manager:f.managerName||null,currency:f.currency||null}))));
    if(include('sector')&&mode!=='research') {
      for(const [id,name] of Object.entries(tax.roots)){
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
        {published:r.published||null,summary:r.summary,events:r.events.map(e=>[e.title,e.summary,e.sources])},r.published));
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
  window.answerWorkEvaluate=evaluate;
  window.answerWorkParse=parse;
  const host=document.getElementById('aw-result');
  function installSuggestions(input) {
    if(!input || input.dataset.suggestionsInstalled)return;
    input.dataset.suggestionsInstalled='1';
    const form=input.form;if(!form)return;
    const list=document.createElement('ul');list.id='aw-suggestions-'+input.id;list.className='aw-suggestions';list.hidden=true;
    list.setAttribute('aria-label','匹配对象');if(input.id==='site-query')form.append(list);else form.after(list);
    let generation=0,timer;
    function close(){generation++;list.hidden=true;list.replaceChildren();}
    input.addEventListener('input',()=>{
      clearTimeout(timer);close();const q=normalize(input.value);if(!q)return;
      const current=generation;
      timer=setTimeout(async()=>{
        try{
          const items=await record('answer-suggest-'+(q.codePointAt(0)%128));
          if(current!==generation||document.activeElement!==input)return;
          const options=items.filter(([name,aliases])=>[name,...aliases].some(v=>normalize(v).startsWith(q))).sort((a,b)=>Number(normalize(b[0])===q)-Number(normalize(a[0])===q));
          const labels={company:'公司',institution:'机构',fund:'基金',lp:'LP',sector:'赛道',research:'研究'};
          for(const [name,,kind,id,context,href] of options.slice(0,8)){
            const li=document.createElement('li'),a=document.createElement('a'),meta=document.createElement('small');
            a.href=href||(kind==='institution'?'institution.html?id='+id:route(kind,id));a.textContent=name;
            meta.textContent=[labels[kind],context].filter(Boolean).join(' · ');a.append(meta);li.append(a);list.append(li);
          }
          list.hidden=!list.childElementCount;
        }catch{/* Full search retains explicit error/retry feedback. */}
      },160);
    });
    input.addEventListener('keydown',e=>{if(e.key==='Escape')close();if(e.key==='ArrowDown'&&!list.hidden){e.preventDefault();list.querySelector('a')?.focus();}});
    list.addEventListener('keydown',e=>{
      const links=[...list.querySelectorAll('a')],i=links.indexOf(document.activeElement);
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
    const list=make('div',null,'aw-sources');
    for(const [i,s] of (items||[]).entries()){
      const href=typeof s==='string'?s:s.url;
      if(href)list.append(anchor(typeof s==='string'?'来源 '+(i+1):s.title||'查看原始来源',href));
    }
    if(list.children.length){
      if(typeof investorCompare!=='undefined'&&investorCompare.createEvidence){
        if(!drawer){drawer=investorCompare.createEvidence();document.body.append(drawer.drawer);}
        const b=make('button','查看证据 · '+list.children.length);b.type='button';
        b.onclick=()=>drawer.open({name:document.querySelector('#aw-result h1')?.textContent||'研究'},['','来源','按原始出处核对该条资料。'],
          {lines:[],detail:[],sources:[...list.children].map(a=>({url:a.href,title:a.textContent}))});
        parent.append(b);
      }else parent.append(list);
    }
  }
  function heading(type,name,meta){
    host.replaceChildren(make('small',type,'aw-eyebrow'),make('h1',name));
    document.title=name+' · 观势';if(meta)host.append(make('small',meta));
  }
  function actions(type,id,name,href){
    const bar=make('div',null,'aw-actions');
    if(window.watchWork)bar.append(watchWork.button({type,id,name,href}));
    if(type==='company'&&typeof investorCompare!=='undefined')bar.append(investorCompare.button(id,name),anchor('打开比较','compare.html'));
    if(['company','sector','institution'].includes(type))bar.append(anchor('记录判断','judgments.html?'+new URLSearchParams({type,id})));
    if(type==='company')bar.append(anchor('为项目找资金','projects.html?company='+id),anchor('继续补证','company-research.html?id='+id));
    host.append(bar);
  }
  function paged(parent,items,render,key,size=12){
    const list=make('div');parent.append(list);
    let count=Math.max(size,Number(history.state?.[key])||0);
    const button=make('button','显示更多');button.type='button';
    const draw=()=>{list.replaceChildren(...items.slice(0,count).map(render));button.hidden=count>=items.length;};
    button.onclick=()=>{count+=size;history.replaceState({...history.state,[key]:count},'');draw();};
    parent.append(button);draw();
  }
  async function company(id){
    if(!objectId.test(id))throw Error('公司 ID 无效');
    const row=(await record('company-'+id.slice(0,2)))[id];
    if(!row)throw Error('该公司档案当前未收录，请按名称重新查找。');
    if(row.redirect){
      if(!objectId.test(row.redirect)||row.redirect===id)throw Error('历史身份待核实');
      location.replace(route('company',row.redirect));return;
    }
    const brief=(await record('answer-briefs'))[id];
    const display=brief?.name||row.name;
    heading('公司档案',display,[row.location,row.primary,row.sub,row.research?.asOf].filter(Boolean).join(' · '));
    const names=details('主体名称与来源');paragraph(names,[row.registeredName||(brief&&row.name!==display?row.name:'法定全称待核'),...(row.aliases||[])].join(' · '));refs(names,row.nameSources||[]);host.append(names);
    actions('company',id,display,route('company',id));
    const fields=row.research?.fields||{}, docs=row.research?.documents||[];
    const blocks=[['business','业务、客户与收费','还需核实具体买方、采购方式及收费口径。'],['technology','产品与技术','尚缺具名产品、技术说明及对照验证。'],['commercial','商业化与发展阶段','尚缺可核对的客户验收、合同或交付证据。'],['difference','竞争与替代方案','尚缺同一买方、场景与产品能力的可比依据。']];
    for(const [field,title,gap] of blocks){
      const s=section(title);const claims=[...(fields[field]||[])];
      if(field==='business'&&brief)claims.unshift({text:brief.business,kind:'公开业务披露',date:brief.asOf,sources:[brief.source]});
      for(const claim of claims){s.append(make('small',[claim.kind,claim.date].filter(Boolean).join(' · ')));paragraph(s,claim.text);refs(s,claim.sources);
        if(claim.limits?.length){const d=details('证据边界');claim.limits.forEach(l=>paragraph(d,l));s.append(d);}}
      if(!claims.length){if(field==='business'&&row.sub)paragraph(s,'融资档案归类为「'+row.sub+'」。');paragraph(s,gap);}
      if(field==='difference'&&row.sub)s.append(anchor('查看同方向玩家',route('sector',row.primaryId,{sub:row.sub})));
    }
    const ask=section('下一步验证');const questions=[...new Set([...docs.map(d=>d.question),row.profile?.question].filter(Boolean))];
    for(const q of questions.length?questions:['核对真实客户的采购、使用和续约情况。'])paragraph(ask,q);
    for(const d of docs)ask.append(anchor(d.name+' · '+(d.date||'研究原文'),d.href),' ');
    const excluded=new Set(['股权转让','拟增资','介绍上市']);
    const events=[...new Map(row.events.filter(e=>!excluded.has(e[2])).map(e=>[e[0],e])).values()];
    const capital=section('历史融资 · '+events.length+' 笔');
    if(!events.length)paragraph(capital,'现有档案未收录独立融资事件。');
    paged(capital,events,e=>{
      const item=make('article',null,'aw-row');item.append(anchor([e[1]||'日期待核',e[2]||'轮次待核',e[3]||'金额未披露'].join('　'),e[0]));
      if(e[4]?.length)item.append(make('small',e[4].map(p=>p[0]).join('、')));
      refs(item,e[5]);return item;
    },'awEvents',6);
    const updates=section('近期实质变化');
    if(typeof investorEvidence!=='undefined'){
      const data=await investorEvidence.loadRelated({watches:[{target:{type:'company',id,name:row.name}}]});
      const items=(data.items||[]).filter(i=>['disclosure','source','conflict'].includes(i.kind));
      if(items.length)items.slice(0,3).forEach(i=>updates.append(investorEvidence.renderItem({...i,reason:''})));
      else paragraph(updates,investorEvidence.statusText(data.status,true)||'当前证据窗口没有新的业务披露。');
    }
    const privatePanel=section('已有判断与项目');
    try{
      const [judgments,projects]=await Promise.all([faStore.listResearch('judgment'),faStore.listProjects()]);
      const matches=judgments.filter(j=>j.targets?.some(t=>t.type==='company'&&t.id===id)).map(j=>anchor(j.title,'judgments.html?judgment='+encodeURIComponent(j.id)));
      matches.push(...projects.filter(p=>p.companyId===id).map(p=>anchor(p.title||p.name,'projects.html?project='+encodeURIComponent(p.id))));
      if(!matches.length)paragraph(privatePanel,'此浏览器尚无关联记录。');else for(const a of matches)privatePanel.append(a,' ');
    }catch{paragraph(privatePanel,'暂时无法读取此浏览器的私人记录。');}
  }
  async function sector(id){
    const tax=await record('answer-taxonomy'), name=tax.roots[id];if(!Object.hasOwn(tax.roots,id))throw Error('赛道标识不存在');
    const sub=params.get('sub')||'', branch=params.get('scope')==='branch';
    const subName=branch?tax.branches[sub]?.[1]:canonicalDirection(tax,id,sub);
    const type=params.get('view')||'players', extra={sub,scope:branch?'branch':''};
    heading('赛道研究',name,subName?'已选范围 · '+subName:'按当前公司方向与历史交易分别统计');
    const currentHref=route('sector',id,extra);
    if(!sub)actions('sector',id,name,currentHref);
    const picker=section('业务方向');
    if(sub&&!branch){
      const raw=Object.entries(tax.equivalents?.[id]||{}).filter(([,v])=>v===subName).map(([k])=>k);
      if(raw.length)paragraph(picker,'同义归类 · '+[subName,...raw].join('、')+'；复合方向单列，档案保留来源原词。');
    }
    const form=make('form',null,'aw-filters');form.action='answer-work.html';
    for (const [key,value] of Object.entries({type:'sector',id,view:type})){const h=make('input');h.type='hidden';h.name=key;h.value=value;form.append(h);}
    const field=make('input');field.type='search';field.name='sub';field.placeholder='筛选具体方向';field.setAttribute('aria-label','筛选具体方向');field.value=subName||'';field.setAttribute('list','aw-directions');
    const datalist=make('datalist');datalist.id='aw-directions';const dirs=Object.entries(tax.facets[id]||{}).sort((a,b)=>b[1]-a[1]);
    const suggestions=()=>{const choices=dirs.filter(([d])=>!field.value||normalize(d).includes(normalize(field.value))).slice(0,16);
      datalist.replaceChildren(...choices.map(([d])=>{const o=make('option');o.value=d;return o;}));};
    field.addEventListener('input',suggestions);suggestions();
    form.append(field,datalist,make('button','应用'));picker.append(form);
    const children=make('div',null,'aw-actions');children.append(anchor('全部',route('sector',id,{view:type})));
    for(const [key,[parent,label]] of Object.entries(tax.branches))if(parent===id)
      children.append(anchor(label,route('sector',id,{sub:key,scope:'branch',view:type})));
    for(const [label] of dirs.filter(([n])=>!Object.values(tax.branches).some(([,v])=>v===n)).slice(0,6))
      children.append(anchor(label,route('sector',id,{sub:label,view:type})));
    picker.append(children);
    const tabs=make('nav',null,'aw-actions aw-tabs');
    for(const [key,label] of [['players','公司分布'],['events','融资'],['institutions','投资机构'],['research','研究证据']]){
      const a=anchor(label,route('sector',id,{...extra,view:key}));if(type===key)a.setAttribute('aria-current','page');tabs.append(a);}
    host.append(tabs);
    const matches=(dir,bs)=>!sub || (branch?bs.includes(sub):canonicalDirection(tax,id,dir)===subName);
    if(type==='players'){
      const players=(await record('answer-players-'+id)).filter(p=>matches(p[2],p[4]));
      const group=section('公司分布 · '+players.length+' 家');paragraph(group,'按档案当前采用的业务分类展示，每个公司 ID 计一次。');
      paged(group,players,([key,label,dir,area])=>{const item=make('div',null,'aw-row');item.append(anchor(label,route('company',key)),make('small',[dir||'具体方向待补',area].filter(Boolean).join(' · ')));return item;},'awPlayers');
    }else if(type==='events'){
      const events=(await record('answer-events-'+id)).filter(e=>matches(e[5],e[6]));
      const group=section('历史融资 · '+events.length+' 笔');paragraph(group,'按事件披露时的分类筛选，每个融资事件 ID 计一次。');
      paged(group,events,e=>{const item=make('div',null,'aw-row');item.append(anchor(e[1],'deal.html?id='+e[0]),make('small',[e[2]||'日期未披露',e[3],e[4]||'金额未披露',e[7].join('、')].filter(Boolean).join(' · ')));return item;},'awDeals');
    }else if(type==='institutions'){
      const directory=await record('institution-directory');const rows=directory.rows.filter(r=>r[7].some(code=>{const [sector,dir,bs]=directory.scopePaths[code];return sector===name&&matches(dir,bs);}));
      const s=section('有历史投资记录 · '+rows.length+' 个机构档案');
      paged(s,rows,r=>{
        const item=make('div',null,'aw-row');
        const hits=r[7].map(code=>directory.scopePaths[code]).filter(([sector,dir,bs])=>sector===name&&matches(dir,bs));
        const rawDirections=sub&&!branch?[...new Set(hits.map(([,dir])=>dir))]:[subName||''];
        item.append(make('strong',r[0]),make('small',directory.types[r[2]]));
        for(const dir of rawDirections)item.append(anchor(dir||'查看赛道案例','institution.html?'+new URLSearchParams({id:r[1],sector:name,sub:dir})),' ');
        return item;
      },'awInstitutions');
    }else if(type==='research'){
      const reports=await record('answer-research');const words=subName?[subName,...Object.entries(tax.equivalents?.[id]||{}).filter(([,v])=>v===subName).map(([raw])=>raw)]:[name,...Object.values(tax.branches).filter(([parent])=>parent===id).map(([,label])=>label)];
      const rows=Object.entries(reports).filter(([,r])=>reportMatches(r,words));
      const s=section('提及所选方向的研究 · '+rows.length+' 期');if(!rows.length)paragraph(s,'现有周报中尚未检索到该方向。');
      paged(s,rows,([key,r])=>{const item=make('div',null,'aw-row');item.append(anchor(r.title,route('research',key)),make('small',r.published));return item;},'awResearch');
    }
    if(sub&&window.watchWork){
      const spec={question:name+' / '+(branch?subName:sub),mode:'sector',conditions:{kind:'sector',sector:id,sub,branch},href:currentHref,timeRange:'当前公开档案',targets:[{type:'sector',id,name}],verificationPoints:[]};
      picker.append(watchWork.queryButton(spec,await evaluate(spec)));
    }
  }
  async function research(id){
    const reports=await record('answer-research');if(!Object.hasOwn(reports,id))throw Error('研究期次未收录');
    const r=reports[id];heading('研究周报',r.title,[r.published,r.updated?'修订 '+r.updated:'本期未登记修订'].join(' · '));
    if(window.watchWork){
      const spec={question:r.title,mode:'report',conditions:{kind:'research',id},targets:[],verificationPoints:[],timeRange:'该期后续修订',href:route('research',id)};
      host.append(watchWork.queryButton(spec,await evaluate(spec)));
    }
    paragraph(section('研究判断'),r.summary);const s=section('事件与证据');
    for(const e of r.events||[]){const article=make('article',null,'aw-row');article.append(make('small',e.sub||r.week),make('h3',e.title));paragraph(article,e.summary);refs(article,e.sources);s.append(article);}
    host.append(anchor('阅读完整原期与修订记录','report-'+id+'.html'));refs(host,r.sources);
  }
  const types={company:'公司',institution:'机构',fund:'基金',lp:'LP',sector:'赛道与方向',research:'研究'};
  function criteria(spec){
    const form=make('form',null,'aw-filters');form.action='answer-work.html';
    if(params.has('saved')) {const id=make('input');id.type='hidden';id.name='saved';id.value=params.get('saved');form.append(id);}
    else {const q=make('input');q.type='hidden';q.name='q';q.value=spec.question;form.append(q);}
    function selector(label,name,choices,value){
      const l=make('label',label+'　'),sel=make('select');sel.name=name;
      for(const [key,text] of choices)sel.add(new Option(text,key,false,String(value)===key));l.append(sel);form.append(l);
    }
    if(spec.mode==='capital'){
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
    if(form.querySelector('select')){form.append(make('button','应用条件'));host.append(form);}
  }
  async function search(spec){
    if(!spec){heading('统一搜索','查对象或研究问题');paragraph(host,'输入公司简称、机构全称、基金、LP、赛道方向或想核实的问题。');return;}
    const q=spec.question;
    for(const k of ['kind','sector','currency','days','focus'])if(params.has(k)){
      const value=params.get(k);if(k==='days'&&!/^\d{1,3}$/.test(value))continue;
      spec.conditions[k]=k==='days'?Number(value):value;
    }
    if(spec.mode==='evidence'||spec.mode==='capital')spec.timeRange=spec.conditions.days?'滚动 '+spec.conditions.days+' 个上海自然日':'当前已收录证据';
    document.getElementById('aw-q').value=q;
    heading(['evidence','research'].includes(spec.mode)?'研究问题':spec.mode==='capital'?'资金查找':'统一搜索',q);
    criteria(spec);
    const result=await evaluate(spec);
    if(result.errors.length)paragraph(host,'部分索引读取失败：'+result.errors.join('、')+'。请刷新重试。');
    if(!spec.timeRange)spec.timeRange=spec.conditions.days?'滚动 '+spec.conditions.days+' 个上海自然日':'当前公开档案';
    spec.targets??=[];spec.verificationPoints??=spec.mode==='research'?[q]:[];
    const bar=make('div',null,'aw-actions');host.append(bar);
    if(window.watchWork&&result.complete)bar.append(watchWork.queryButton(spec,result));
    if(spec.mode==='capital')paragraph(host,'按具体基金及对应管理人的历史案例交叉筛选。关键条件缺失 '+result.unknown+' 只；当前投资策略、可投余额与接洽意愿需另行核实。');
    if(spec.mode==='evidence')paragraph(host,'仅核对已关注公司的商业化资料和具名研究证据。已关注公司 '+spec.targets.length+' 家；具体方向 '+(spec.conditions.focus||'不限')+'。时间范围：'+spec.timeRange+'。首次检索列出现有证据，保存后区分新增、修订与历史补录。');
    if(spec.mode==='research')paragraph(host,'已有研究按主题「'+tokens(q).join('、')+'」检索；公司研究按问题选取商业、竞争或技术依据。周报保留原期判断和证据。');
    const rows=result.rows;
    if(!rows.length){const s=section('暂无可核实结果');paragraph(s,'可以修改名称或可见条件重新检索。');return;}
    for(const [type,title] of Object.entries(types)){
      const matches=rows.filter(r=>r.type===type);if(!matches.length)continue;
      const s=section(title+' · '+matches.length);
      paged(s,matches,r=>{
        const item=make('article',null,'aw-row');item.append(anchor(r.label,r.href));
        if(r.details)item.append(make('small',r.details));if(r.sourceList)refs(item,r.sourceList);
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
  async function run(){
    const type=params.get('type'),id=params.get('id');
    if(type==='company')await company(id);
    else if(type==='sector')await sector(id);
    else if(type==='research')await research(id);
    else if(params.has('saved')){
      const spec=await watchWork.saved(params.get('saved'));if(!spec)throw Error('此浏览器找不到这份保存查询。可从统一搜索重新建立。');
      if(spec.mode==='report')await research(spec.conditions.id);
      else if(spec.mode==='sector'){location.replace(spec.href.startsWith('answer-work.html?saved=')?route('sector',spec.conditions.sector,{sub:spec.conditions.sub,scope:spec.conditions.branch?'branch':''}):spec.href);}
      else await search(spec);
    }else await search(params.get('q')?.trim()?parse(params.get('q')):null);
  }
  run().catch(e=>{heading('读取状态','暂时无法打开');paragraph(host,e.message);const b=make('button','重新读取');b.onclick=()=>location.reload();host.append(b);});
})();
