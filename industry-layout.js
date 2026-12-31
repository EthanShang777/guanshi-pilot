/* Current company identity and historical labels have separate lookup paths. */
const industryLayout = (() => {
  'use strict';
  const requests=new Map();
  const mounts=new WeakMap();
  function load(key){
    if(!requests.has(key))requests.set(key,fetch('records/'+key+'.json').then(r=>{
      if(!r.ok)throw Error('分类资料暂不可用');return r.json();
    }).catch(error=>{requests.delete(key);throw error;}));
    return requests.get(key);
  }
  const mapping=()=>load('industry-taxonomy');
  function classify(map,source,raw=''){
    const rootId=Object.hasOwn(map.roots,source)?source:Object.keys(map.sourceRoots).find(key=>map.sourceRoots[key]===source)||'unknown';
    const values=map.rows[rootId]||{};
    const result=Object.hasOwn(values,raw||'')?values[raw||'']:[map.roots[rootId]||'待归类','待细分','',[]];
    const [root,group,direction,tags,technology=[],scenarios=[]]=result;return {root,group,direction,tags,technology,scenarios,rootId,raw:raw||'',legacyGroup:map.legacyGroups?.[rootId]?.[raw||'']||''};
  }
  function classificationLabel(value){
    const labels={queued:'等待自动核查',verified:'产品资料已核',multi_business:'多项业务已核',taxonomy_gap:'产品已核，细分类待补',rule_unmatched:'产品归类待核',taxonomy_ambiguous:'细分归属待核',evidence_gap:'产品依据待补',identity_conflict:'公司主体待核',source_conflict:'来源存在冲突',fetch_error:'来源读取失败',service_blocked:'核查服务待恢复'};
    const label=labels[value?.status]||'归类待核';
    return value?.usingLastVerified?'沿用已核资料 · '+label:label;
  }
  const businessPaths=row=>row.businessPaths?.length?row.businessPaths:[row];
  function summarizePaths(base,paths){
    if(!paths.length)return base;
    const distinct=key=>[...new Set(paths.map(p=>p[key]).filter(Boolean))];
    const groups=distinct('group'),directions=distinct('direction'),roots=distinct('root');
    return {...base,businessPaths:paths,root:roots.length===1?roots[0]:base.root,
      group:groups.length===1?groups[0]:'多项业务',direction:directions.length===1?directions[0]:'',
      ...Object.fromEntries(['technology','scenarios','forms','models'].map(key=>[key,[...new Set(paths.flatMap(p=>p[key]||[]))]]))};
  }
  function companyClassification(map,id,base,topic=false){
    const entry=map.companyClassifications?.[id];
    // Current-company evidence must never leak into dated event or topic filters.
    const detail=!topic && map.levelPaths?.[map.companyLevels?.[id]];
    if(detail && detail[0]===base.rootId && detail[1]===base.raw){
      base={...base,group:detail[2],direction:detail[3]};
    }
    if(!entry)return base;
    const result={...base,automaticClassification:entry};
    const paths=(entry.products||[]).filter(p=>topic?p.topicVerified&&p.topicGroup&&p.topicDirection:
      p.pathVerified&&p.group&&p.direction).map(p=>({...base,
        root:topic?'具身智能':map.roots[p.rootId]||base.root,rootId:p.rootId||base.rootId,
        group:topic?p.topicGroup:p.group,direction:topic?p.topicDirection:p.direction,
        technology:p.technology||[],scenarios:p.scenarios||[],forms:p.forms||[],models:p.models||[],productId:p.id}));
    return summarizePaths(result,paths);
  }
  function matchingPaths(row,filters){
    return businessPaths(row).filter(path=>(!filters.domain||path.root===filters.domain)&&
      (!filters.group||path.group===filters.group||path.legacyGroup===filters.group)&&
      (!filters.dir||path.direction===filters.dir)&&
      (!filters.tech||path.technology?.includes(filters.tech))&&
      (!filters.scene||path.scenarios?.includes(filters.scene))&&
      (!filters.form||path.forms?.includes(filters.form))&&
      (!filters.model||path.models?.includes(filters.model)));
  }
  // Investment theme and product form are separate axes. Never change historical events.
  function investmentPath(product, industry, raw) {
    const v=product;
    if (!v || v[0]==='unknown') return v;
    if (v[0]==='ai') return ['ai','人工智能',v[2],v[3]];
    if (v[0]!=='software-enterprise') return v;
    const leaf=v[3]||'', term=String(raw||'');
    const app=/(?:(?:^|[^A-Za-z])AI(?:GC)?(?![A-Za-z])|人工智能|生成式|大模型|智能体|数字员工|\bAgent(?:ic|s)?\b|Copilot)/i;
    const business=/(?:效率.*工具|写作工具|协作工具|AI代理|AI软件$|AI开发工具|AI药物研发软件|图像视频处理|AI鉴定|AI主播|AI教评|伴侣|陪伴|客服|助理|助手|员工|生成|智能体|Agent|Copilot|创作|编辑|营销|销售|设计|编码|编程|搜索|翻译|办公|个人应用|企业应用|应用软件|AI应用|诊断|预测|科研|问答|招聘|投研|培训|内容创作|图像增强|绘画)/i;
    const infra=/(?:训练数据|语料|模型训练|模型开发|智能体开发|开发框架|智能体构建|推理引擎|算力|服务器|芯片(?!设计智能体)|操作系统|数据库|基础软件|数据标注|系统集成|集成服务|外包|硬件(?!研发智能体)|网关|一体机|零部件|机器人整机|非AI|非人工智能)/i;
    if (infra.test(term+' '+leaf)) return v;
    const strong=t=>app.test(t)&&business.test(t)&&!/^人工智能应用软件开发$/.test(t);
    const confirmed=['行业软件','个人应用','企业应用'].includes(v[2]);
    // Require the same user task in the industry description and the product form.
    const aligned = industry==='ai' && leaf && [
      [/代码生成|辅助编程/,/代码生成|编程助[手理]/],
      [/坐席|客服/,/坐席软件|客服机器人/],
      [/供应链决策|工业决策|运营决策/,/决策(软件|系统|整体方案)/],
      [/声纹/,/声纹.*识别系统/],
      [/文档识别|文档解析/,/文本结构化|文档解析/],
      [/内容审核|风险治理/,/内容安全风险识别/],
      [/内容真实性/,/真实性检测/],
      [/化学合成/,/合成路线工具/],
      [/电力系统/,/电力系统/],
      [/机器人应用软件/,/机器人交互/]
    ].some(([purpose,form])=>purpose.test(term)&&form.test(leaf));
    const dialogue = industry==='ai' && v[2]==='企业应用' && /^(?:聊天机器人|智能语音交互技术)$/.test(leaf) && /^(?:AI|人工智能)$/.test(term);
    if ((aligned || dialogue) && ['企业应用','行业软件','安全与网络软件'].includes(v[2]) &&
        !/人工坐席|传统软件|非智能|规则引擎|基础平台|仅供参考|不支持|不包含|未涉及|代销|经销|不提供|停用|非主营|曾用|拟开发|计划|不涉及|培训|代工|未上线|拟推出/.test(term+leaf))
      return ['ai','人工智能','AI应用',dialogue ? leaf : term];
    // A broad industry code alone cannot move a company into AI.
    if (!(strong(leaf) && (industry==='ai'||confirmed) ||
        (industry==='ai' && strong(term) && (!leaf||confirmed)))) return v;
    const focus=strong(leaf)?leaf:term;
    const direction=/(?:情感陪伴|AI伴侣|AI陪伴|陪伴应用)/i.test(focus)?'情感陪伴':focus;
    return ['ai','人工智能','AI应用',direction];
  }
  async function companyPaths(ids,projection,axis="investment"){
    const groups=new Map();for(const id of new Set(ids)){if(!/^[a-f0-9]{24}$/.test(id))continue;
      if(!groups.has(id[0]))groups.set(id[0],[]);groups.get(id[0]).push(id);}
    const output=new Map(),map=projection?.map||await mapping();
    await Promise.all([...groups].map(async ([prefix,keys])=>{
      const [shard,primary]=projection?[projection.companies,projection.primary]:
        await Promise.all([load('industry-company-'+prefix),map.primaryVersion?load('primary-'+prefix):{}]);
      for(const key of keys){const tuple=shard[key];if(tuple){const [root,raw,name,registeredName,location]=tuple;const old=classify(map,root,raw),product=primary[key];
        const v=axis==='product'?product:investmentPath(product,root,raw);
        const current=v?{...old,rootId:'v2-'+v[0],root:v[1],group:v[2],direction:v[3],raw:v[2],legacyGroup:''}:companyClassification(map,key,old);
        output.set(key,{...current,name,registeredName,location,
          productForm:product?{root:product[1],group:product[2],direction:product[3]}:null});}}
    }));return output;
  }
  const node=(tag,text,cls)=>{const el=document.createElement(tag);if(text!=null)el.textContent=text;if(cls)el.className=cls;return el;};
  const command=(label,fn,cls)=>{const b=node('button',label,cls);b.type='button';b.onclick=fn;return b;};
  const collate=new Intl.Collator('zh-CN',{numeric:true});
  const columns=['种子/天使','Pre-A/A','B','C 及以后','其他','未披露'];
  function stageColumn(raw){
    const s=String(raw||'').normalize('NFKC').trim().toUpperCase();
    const matches=new Set();
    if(/天使|种子|\bSEED\b|ANGEL/.test(s))matches.add(0);
    const re=/(?:^|[^A-Z])(?:PRE[ -]*)?(?:SERIES\s*)?([A-Z])(?:[+\d-]*)(?=轮|系列|融资|阶段|[\s),/+]|$)/g;
    for(const m of s.matchAll(re))matches.add(m[1]==='A'?1:m[1]==='B'?2:3);
    if(matches.size===1)return columns[[...matches][0]];
    if(!s||/未披露|不详|待核|未知|未透露/.test(s)||/^(?:新一轮融资|融资|官方披露)$/.test(s))return columns[5];
    return columns[4];
  }
  function prepare(rows,mode){
    const companies=new Map(),entries=new Map();
    for(const r of rows){
      if(!r.id)continue;
      const previous=companies.get(r.id);
      if(!previous)companies.set(r.id,{...r});
      else if(previous.root!==r.root||previous.group!==r.group){
        if(previous.root!==r.root)previous.root='业务方向待定位';
        previous.group='业务方向待定位';previous.direction='';
      }
      if(mode==='event')for(const e of r.events||[]){
        if(!e.id||entries.has(e.id))continue;
        entries.set(e.id,{...r,root:e.root||r.root,group:e.group||r.group,stage:e.stage,selectedEvent:e});
      }
    }
    return [...(mode==='event'?entries:companies).values()];
  }
  function identityHints(rows){
    const groups=new Map(),result=new Map();
    for(const row of rows){
      const name=String(row.name||'').normalize('NFKC').trim().toLowerCase();
      if(!groups.has(name))groups.set(name,new Map());
      groups.get(name).set(row.id,row);
    }
    for(const entities of groups.values()){
      if(entities.size<2)continue;
      const labels=new Map();
      for(const row of entities.values()){
        const text=[row.registeredName,row.location].filter(Boolean).join(' · ')||row.direction||'主体待核';
        if(!labels.has(text))labels.set(text,[]);
        labels.get(text).push(row.id);
      }
      for(const [label,ids] of labels){
        for(const id of ids)result.set(id,label);
      }
    }
    return result;
  }
  function render(host,{rows,scopeKey='industry',sortLabel,mode='company',detail,byRoot=false,endDate,startDate}){
    mounts.get(host)?.abort();
    const controller=new AbortController(),{signal}=controller;mounts.set(host,controller);
    const params=new URLSearchParams(location.search);
    for(const key of ['selected','cell','recent'])params.delete(key);
    const key=scopeKey+'|'+mode+'|'+params,state={...(history.state?.industryMatrix?.[key]||{})};
    function remember(){history.replaceState({...history.state,industryMatrix:{...history.state?.industryMatrix,[key]:state}},'');}
    const end=endDate||new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date());
    const start=startDate||new Date(Date.parse(end+'T00:00:00Z')-89*86400000).toISOString().slice(0,10);
    const entries=prepare(rows,mode),hints=identityHints(entries),groups=new Map(),lookup=new Map();
    const recentIds=new Set(),occupied=new Set(),topicOrder=['具身模型与控制软件','数据与开发工具','机器人整机','核心硬件与部件','应用方案与系统交付','业务待确认'];
    for(const r of entries){
      const major=r.topicClassification?r.group:r.root||'待归类';
      const minor=r.topicClassification?(r.direction||''):byRoot?'':r.group||'待细分';
      const path=JSON.stringify([major,minor]),index=columns.indexOf(stageColumn(r.stage));
      if(!groups.has(path))groups.set(path,{major,minor,path,buckets:columns.map(()=>new Map()),ids:new Set()});
      const group=groups.get(path),cell=group.buckets[index];group.ids.add(r.id);occupied.add(index);
      if(!cell.has(r.id)){
        const changes=(r.changes||[]).filter(e=>/^\d{4}-\d{2}-\d{2}$/.test(e.date)&&e.date>=start&&e.date<=end&&e.href);
        if(changes.length)recentIds.add(r.id);
        cell.set(r.id,{...r,changes,cellEvents:[]});
      }
      if(r.selectedEvent)cell.get(r.id).cellEvents.push(r.selectedEvent);
    }
    const box=node('div',null,'industry-layout'),toolbar=node('div',null,'industry-toolbar');
    const toggleRecent=command('看最近变化',()=>{
      const url=new URL(location.href);
      if(url.searchParams.has('recent'))url.searchParams.delete('recent');else url.searchParams.set('recent','1');
      history.pushState({...history.state},'',url);updateRecent();
    },'industry-recent');
    const info=node('details',null,'industry-method'),summary=node('summary','口径');
    info.append(summary,node('p',(sortLabel||'按融资阶段归列')+'。各格按最近披露日期降序，同日与日期缺失项按名称排序。空格表示当前收录范围没有记录。'));
    const period=node('span',null,'industry-range');
    toolbar.append(toggleRecent,period,info);
    let businessRead=false;
    function addBusinessChanges(){
      if(businessRead)return;
      businessRead=true;
      load('industry-business-changes').then(data=>{
        if(signal.aborted)return;
        for(const [id,items] of Object.entries(data)){
          const updates=items.filter(e=>e.date>=start&&e.date<=end).map(e=>({...e,kind:'业务披露'}));
          if(!updates.length||!lookup.has(id))continue;
          recentIds.add(id);
          for(const cell of lookup.get(id)){
            const r=cell.bucket.get(id);r.changes.push(...updates);r.changes.sort((a,b)=>b.date.localeCompare(a.date));
            const entry=cell.td.querySelector('[data-company-id="'+id+'"]')?.closest('.industry-entry');entry?.classList.add('has-changes');
          }
          if(id===activeId&&active&&panelRow){
            const panel=panelRow.querySelector('.industry-detail');
            const existing=panel.querySelector('.industry-changes');
            const list=existing||node('details',null,'industry-changes');
            if(!existing){list.append(node('summary'));panel.append(list);}
            list.querySelector('summary').textContent='期间变化 · '+active.bucket.get(id).changes.length+' 笔';
            updates.forEach(e=>appendChange(list,e));
          }
        }
        updateRecent();
      }).catch(()=>{businessRead=false;if(box.classList.contains('show-changes'))period.textContent+=' · 业务披露暂不可用';});
    }
    function updateRecent(){
      const on=new URL(location.href).searchParams.get('recent')==='1';box.classList.toggle('show-changes',on);
      toggleRecent.setAttribute('aria-pressed',String(on));period.textContent=start+' — '+end+' · '+recentIds.size+' 家';period.style.visibility=on?'visible':'hidden';if(on)addBusinessChanges();
    }
    const scroller=node('div',null,'industry-scroll'),table=node('table',null,'industry-matrix');
    table.setAttribute('aria-label','业务方向与融资阶段矩阵');
    const colgroup=node('colgroup');colgroup.append(node('col',null,'industry-row-col'));
    columns.forEach((_,index)=>colgroup.append(node('col',null,occupied.has(index)?'':'industry-unused-col')));table.append(colgroup);
    const head=table.createTHead().insertRow();
    for(const label of ['业务方向',...columns]){const h=node('th',label);h.scope='col';head.append(h);}
    let body=table.createTBody(),previousMajor='';const cells=[];
    let active=null,panelRow=null,openedAt=null,activeId='';
    function change(item,cell){
      const url=new URL(location.href);
      if(item){openedAt=window.scrollY;url.searchParams.set('selected',item.id);if(mode==='event')url.searchParams.set('cell',cell.key);}
      else{url.searchParams.delete('selected');url.searchParams.delete('cell');}
      history.pushState({...history.state},'',url);sync(true);
    }
    function appendChange(list,e){
      const line=node('div'),link=node('a',e.date+' · '+e.kind+' · '+e.label);link.href=e.href;line.append(link);list.append(line);
      if(e.report){const research=node('a','研究依据');research.href='answer-work.html?type=research&id='+encodeURIComponent(e.report);line.append(document.createTextNode('　'),research);}
    }
    function showPanel(cell,r){
      const tr=node('tr',null,'industry-detail-row'),td=node('td');td.colSpan=columns.length+1;tr.append(td);
      const panel=node('section',null,'industry-detail');td.append(panel);
      const close=command('关闭详情',()=>change(null,cell),'industry-close');
      panel.setAttribute('aria-label',r.name+'详情');panel.append(close,node('h3',r.name));
      const reviewedBusiness=r.topicClassification?.status==='产品资料已核'?r.topicClassification.basis:'';
      const description=node('p',reviewedBusiness||[r.group,r.direction].filter(Boolean).join(' · ')||'业务资料待补','industry-description');panel.append(description);
      if(!r.members)Promise.all([load('company-'+r.id.slice(0,2)),load('answer-briefs')]).then(([shard,briefs])=>{
        const archive=shard[r.id],business=archive?.research?.fields?.business?.[0]?.text||briefs[r.id]?.business;
        if(business)description.textContent=business.split(/(?<=[。！？])\s*/u)[0];
        else if(archive&&!reviewedBusiness)description.textContent=[archive.sub||archive.primary,archive.location].filter(Boolean).join(' · ')||'业务资料待补';
      }).catch(()=>{description.textContent+=' · 公司资料暂时无法读取';});
      detail?.(panel,r);
      if(r.changes.length){
        const list=node('details',null,'industry-changes');list.append(node('summary','期间变化 · '+r.changes.length+' 笔'));
        r.changes.forEach(e=>appendChange(list,e));
        list.open=box.classList.contains('show-changes');
        panel.append(list);
      }
      cell.tr.after(tr);return tr;
    }
    function sync(focus=false){
      const p=new URL(location.href).searchParams,id=p.get('selected');
      const old=active,oldId=activeId;
      active=(lookup.get(id)||[]).find(c=>!p.has('cell')||c.key===p.get('cell'))||null;activeId=active?id:'';
      if(old){old.tr.classList.remove('is-selected');old.draw();}
      panelRow?.remove();panelRow=null;
      for(const c of cells)c.td.classList.toggle('is-column',!!active&&active.index===c.index);
      [...head.cells].forEach((h,i)=>{const current=!!active&&i===active.index+1;h.classList.toggle('is-column',current);if(current)h.setAttribute('aria-current','true');else h.removeAttribute('aria-current');});
      if(active){active.tr.classList.add('is-selected');active.draw();panelRow=showPanel(active,active.bucket.get(id));}
      if(focus){
        const target=panelRow?.querySelector('.industry-close')||old?.td.querySelector('[data-expand-id="'+oldId+'"]');
        target?.focus({preventScroll:true});
        if(panelRow)target.scrollIntoView({block:'nearest'});else if(openedAt!=null)window.scrollTo(0,openedAt);
      }
    }
    function compareGroup(a,b){
      if(entries[0]?.topicClassification){const diff=topicOrder.indexOf(a.major)-topicOrder.indexOf(b.major);if(diff)return diff;}
      return collate.compare(a.major,b.major)||collate.compare(a.minor,b.minor);
    }
    for(const g of [...groups.values()].sort(compareGroup)){
      const topic=Boolean(entries[0]?.topicClassification);
      if(topic&&g.major!==previousMajor){
        body=table.createTBody();previousMajor=g.major;const band=body.insertRow();band.className='industry-group-row';
        const title=node('th');title.scope='rowgroup';title.colSpan=columns.length+1;
        const ids=new Set();for(const group of groups.values())if(group.major===g.major)for(const id of group.ids)ids.add(id);
        title.append(node('strong',g.major),node('span',ids.size+' 家','industry-group-count'));band.append(title);
      }
      const tr=body.insertRow(),th=node('th');th.scope='row';tr.append(th);
      if(!topic&&g.minor&&g.minor!==g.major)th.append(node('small',g.major));
      th.append(node('strong',g.minor||g.major),node('span',g.ids.size+' 家','industry-group-count'));
      const rowCells=[],hidden=new Set();
      for(const [index,bucket] of g.buckets.entries()){
        const td=tr.insertCell(),relevant=r=>mode==='event'?r.cellEvents.map(e=>e.date||'').sort().at(-1):r.latest||'';
        const items=[...bucket.values()].sort((a,b)=>String(relevant(b)||'').localeCompare(String(relevant(a)||''))||collate.compare(a.name,b.name)||a.id.localeCompare(b.id));
        const cap=items.length>8?5:items.length;
        items.slice(cap).forEach(r=>hidden.add(r.id));
        const cell={index,tr,td,bucket,key:g.path+'|'+index,draw};rowCells.push(cell);cells.push(cell);
        for(const r of items){if(!lookup.has(r.id))lookup.set(r.id,[]);lookup.get(r.id).push(cell);}
        td.dataset.stage=columns[index];td.classList.toggle('is-empty',!items.length);
        function draw(){
          td.replaceChildren();
          if(active===cell)cell.last=activeId;
          for(const [i,r] of items.entries()){
            if(!state[g.path]&&i>=cap&&r.id!==cell.last)continue;
            const selected=active===cell&&activeId===r.id,entry=node('div',null,'industry-entry');
            const a=node('a',r.name,'industry-company');a.href=r.href||'company.html?id='+encodeURIComponent(r.id);a.dataset.companyId=r.id;
            const button=command(selected?'收起':'详情',()=>change(selected?null:r,cell),'industry-toggle');
            button.dataset.expandId=r.id;button.setAttribute('aria-expanded',String(selected));
            const hint=hints.get(r.id);
            button.setAttribute('aria-label',(selected?'收起':'展开')+r.name+(hint?'，'+hint:''));
            entry.append(a,button);if(hint){a.setAttribute('aria-label',r.name+'，'+hint);entry.append(node('small',hint,'industry-identity'));}
            entry.classList.toggle('has-changes',!!r.changes.length);entry.classList.toggle('is-current',selected);td.append(entry);
          }
        }
        draw();
      }
      if(hidden.size){
        const more=command('',()=>{
          const y=more.getBoundingClientRect().top;state[g.path]=!state[g.path];remember();
          rowCells.forEach(c=>c.draw());label();window.scrollBy(0,more.getBoundingClientRect().top-y);
        },'industry-expand');
        function label(){more.textContent=state[g.path]?'收起名单':'还有 '+hidden.size+' 家';more.setAttribute('aria-expanded',String(!!state[g.path]));}
        label();th.append(more);
      }
    }
    scroller.append(table);box.append(toolbar,scroller);
    if(!entries.length)box.append(node('p','当前筛选没有已收录公司。','industry-empty'));
    host.replaceChildren(box);sync();updateRecent();
    box.addEventListener('click',e=>{if(e.target.closest('a'))remember();});
    window.addEventListener('pagehide',remember,{once:true,signal});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&box.isConnected&&active&&!document.querySelector('dialog[open]')&&!e.defaultPrevented){e.preventDefault();change(null,active);}},{signal});
    window.addEventListener('popstate',()=>{if(!box.isConnected)return;updateRecent();if((new URL(location.href).searchParams.get('selected')||'')!==activeId||mode==='event')sync(true);},{signal});
  }
  function productSources(items){
    const sources=new Map(),base=typeof location!=='undefined'?location.href:'https://guanshi.invalid/';
    for(const item of Array.isArray(items)?items:[]){
      const entry=typeof item==='string'?{url:item}:item;
      if(!entry?.url)continue;
      try{
        const url=new URL(entry.url,base);
        if(!['https:','http:'].includes(url.protocol)||url.username||url.password)continue;
        sources.set(url.href,{url:url.href,title:entry.title||(/^(?:https?:)?\/\//i.test(entry.url)?url.hostname:'档案依据')});
      }catch{}
    }
    return [...sources.values()];
  }
  function productDirection(row,archive){
    const valid=value=>typeof value==='string'&&value.trim()&&!/^(?:待归类|待细分|业务待确认|业务方向待定位|未知|未分类|其他)$/.test(value.trim());
    if(valid(row.direction))return {text:row.direction,label:'产品方向'};
    const raw=valid(row.raw)?row.raw:valid(archive?.sub)?archive.sub:'';
    return {text:raw,label:raw?'原业务标签':''};
  }
  // Claims remain verbatim. A scenario, a technology label and a financing stage
  // describe different dimensions and must not be promoted into each other.
  function productFacts(row,archive,brief,states={archive:'ready',brief:'ready'}){
    const fields=archive?.research?.fields||{},classification=row.topicClassification,automatic=row.automaticClassification||archive?.classification;
    const first=items=>(Array.isArray(items)?items:[]).find(item=>typeof item?.text==='string'&&item.text.trim());
    const claim=(item,label,date)=>item&&({state:'ready',text:item.text.trim(),label,
      sources:productSources(item.sources),date:item.asOf||item.date||date||'',status:item.status||'',kind:item.kind||'',
      limits:Array.isArray(item.limits)?item.limits.filter(Boolean):item.limits?[String(item.limits)]:[]});
    const missing=(...dependencies)=>({state:dependencies.some(key=>states[key]==='error')?'error':dependencies.some(key=>states[key]==='loading')?'loading':'missing'});
    const reviewed=classification?.status==='产品资料已核'&&classification.basis?
      claim({text:classification.basis,sources:classification.sources},'产品归类依据',classification.asOf):null;
    const selectedProducts=new Set((row.businessPaths||[]).map(p=>p.productId).filter(Boolean));
    const scopedFields=key=>(Array.isArray(fields[key])?fields[key]:[]).filter(item=>
      !selectedProducts.size||selectedProducts.has(item?.classificationProductId));
    const evidence=new Map((automatic?.evidence||[]).map(e=>[e.id,e]));
    const selected=(automatic?.products||[]).filter(p=>p.factsVerified&&
      (!selectedProducts.size||selectedProducts.has(p.id)));
    const selectedEvidence=[...new Set(selected.flatMap(p=>p.evidenceRefs||[]))].map(id=>evidence.get(id)).filter(Boolean);
    const productClaims=selected.map(p=>{
        const sources=(p.evidenceRefs||[]).map(id=>evidence.get(id)).filter(Boolean);
        return sources.length&&claim({text:p.description,sources,status:classificationLabel(automatic)},
          [p.productName,p.direction||p.topicDirection].filter(Boolean).join(' · ')||'产品原文',automatic.verifiedAt?.slice(0,10));
      }).filter(Boolean);
    const automaticBusiness=productClaims.length?{...productClaims[0],text:productClaims.map(p=>p.text).join('\n'),items:productClaims}:null;
    const briefClaim=typeof brief?.business==='string'&&brief.business.trim()?
      claim({text:brief.business,sources:[brief.source]},'公司摘要',brief.asOf):null;
    const note=row.linked?.note;
    const proof=(text,label)=>text&&claim({text,sources:[{title:note.source,url:note.url}],limits:note.limit},label,note.date);
    const business=proof(note?.business,note?.stage)||automaticBusiness||claim(first(fields.business),'研究资料',archive?.research?.asOf)||reviewed||briefClaim||missing('archive','brief');
    const facets=(key,label)=>{
      const values=[...new Set((Array.isArray(row[key])?row[key]:classification?.tags?.[key]||[]).filter(v=>typeof v==='string'&&v.trim()))];
      return values.length?{state:'ready',text:values.join(' / '),label,
        sources:productSources(automatic?.products?.length?selectedEvidence:classification?.sources),date:automatic?.verifiedAt?.slice(0,10)||classification?.asOf||'',
        status:automatic?.products?.length?classificationLabel(automatic):classification?.status||'原业务标签',limits:[]}:null;
    };
    const customerPattern=/客户|面向|服务于|服务对象|应用于|用于|应用场景|目标用户|工位/u;
    const customerCandidates=[...productClaims.map(p=>({text:p.text,sources:p.sources,asOf:p.date,status:p.status})),
      ...scopedFields('business'),...scopedFields('commercial'),
      ...(!selectedProducts.size&&reviewed?[{text:reviewed.text,sources:reviewed.sources,asOf:reviewed.date}]:[]),
      ...(!selectedProducts.size&&briefClaim?[{text:briefClaim.text,sources:briefClaim.sources,asOf:briefClaim.date}]:[])];
    let customers=null;
    for(const item of customerCandidates){
      const sentence=String(item?.text||'').split(/(?<=[。！？])\s*/u).find(text=>customerPattern.test(text));
      if(sentence){customers=claim({...item,text:sentence},'客户与任务原文',archive?.research?.asOf);break;}
    }
    const scenarios=facets('scenarios','场景标签');
    customers=proof(note?.customer,'公司层面 · 服务对象与任务')||customers||scenarios||missing('archive','brief');
    if(customers!==scenarios&&scenarios)customers={...customers,facets:scenarios};
    const technology=(selectedProducts.size?facets('technology','技术标签'):null)||
      claim(first(scopedFields('technology')),'技术资料',archive?.research?.asOf)||facets('technology','技术标签')||missing('archive');
    const commercial=proof(note?.milestone,note?.stage)||claim(row.linked?.commercial||first(fields.commercial),'商业化资料',archive?.research?.asOf)||missing('archive');
    return {direction:productDirection(row,archive),business,customers,technology,commercial,
      classification:automatic?{text:automatic.status==='service_blocked'?'自动核查服务暂不可用，已保存的资料继续显示。':automatic.reason||'',status:classificationLabel(automatic),sources:productSources(automatic.evidence),
        date:automatic.verifiedAt?.slice(0,10)||'',reviewedOn:automatic.checkedAt?.slice(0,10)||''}:classification?{text:classification.basis||'',status:classification.status||'归类待核',
        sources:productSources(classification.sources),date:classification.asOf||'',reviewedOn:classification.reviewedOn||''}:null};
  }
  function renderProducts(host,{rows,compact=false,scopeKey='sector',pageSize=20}={}){
    mounts.get(host)?.abort();
    const controller=new AbortController(),{signal}=controller;mounts.set(host,controller);
    const params=new URLSearchParams(location.search);
    for(const name of ['selected','cell','recent','layout'])params.delete(name);
    const key=scopeKey+'|'+params,state={...(history.state?.industryProducts?.[key]||{})};
    const size=[15,20].includes(pageSize)?pageSize:20;
    const topicOrder=['具身模型与控制软件','数据与开发工具','机器人整机','核心硬件与部件','应用方案与系统交付','业务待确认'];
    const groupOf=row=>({major:row.group||row.root||'业务待确认',minor:productDirection({direction:row.direction}).text});
    const pending=value=>/待确认|待定位|待归类|待细分|待核/.test(value);
    const all=prepare(rows||[],'company').sort((a,b)=>{
      const left=groupOf(a),right=groupOf(b);
      if(pending(left.major)!==pending(right.major))return pending(left.major)?1:-1;
      if(a.topicClassification&&b.topicClassification){
        const ai=topicOrder.indexOf(left.major),bi=topicOrder.indexOf(right.major);
        if(ai>=0&&bi>=0&&ai!==bi)return ai-bi;
      }
      return collate.compare(left.major,right.major)||collate.compare(left.minor,right.minor)||collate.compare(a.name||'',b.name||'')||a.id.localeCompare(b.id);
    });
    const hints=identityHints(all),totals=new Map();
    const withProof=all.filter(row=>row.linked?.note?.milestone||row.linked?.commercial);
    const entries=compact&&state.proof&&withProof.length?withProof:all;
    for(const row of entries){const group=groupOf(row),path=JSON.stringify(group);totals.set(path,(totals.get(path)||0)+1);}
    const pages=Math.max(1,Math.ceil(entries.length/size));
    state.page=Math.min(pages,Math.max(1,Math.floor(Number(state.page)||1)));
    function remember(){history.replaceState({...history.state,industryProducts:{...history.state?.industryProducts,[key]:{page:state.page,detailed:state.detailed,proof:state.proof}}},'');}
    const box=node('div',null,'industry-layout industry-products'),toolbar=node('div',null,'industry-toolbar');
    const range=node('span',null,'industry-product-range'),method=node('details',null,'industry-method');
    method.append(node('summary','资料口径'),node('p','按业务类型与产品方向分组，同组按公司名称排序。已核产品按来源归类，多项业务分别列示；尚待核查的公司保留原档案标签。技术与场景分别列示，产品披露不等于收入或性能已验证。'));
    const simple=compact&&!state.detailed;
    toolbar.append(range);
    if(compact){
      const toggle=(label,field)=>{
        const b=command(label,()=>{
          state[field]=!state[field];
          if(field==='proof')state.page=1;
          remember();
          const outer=toolbar.parentElement;
          // The sector screen moves the toolbar alongside filters after mount.
          if(outer!==box)toolbar.remove();
          renderProducts(host,{rows,compact,scopeKey,pageSize});
          if(outer!==box)outer.append(host.querySelector('.industry-toolbar'));
          (outer===box?host:outer).querySelector('[data-switch="'+field+'"]')?.focus({preventScroll:true});
        });
        b.dataset.switch=field;b.setAttribute('aria-pressed',String(!!state[field]));
        toolbar.append(b);
      };
      if(withProof.length)toggle('仅看应用与合作依据 · '+withProof.length+' 家','proof');
      toggle(simple?'对照客户、技术与商业化':'返回简表','detailed');
      method.append(node('p','进展取公司层面有出处的应用与合作，包含实训和试用。产品展示、融资和技术资料不作为交付依据，收入需要单独核实。'));
    }
    toolbar.append(method);
    const notice=node('div',null,'industry-product-notice');notice.setAttribute('role','status');
    const scroller=node('div',null,'industry-product-scroll'),pagination=node('nav',null,'industry-product-pagination');
    pagination.setAttribute('aria-label','公司与产品分页');
    box.append(toolbar,notice,scroller,pagination);host.replaceChildren(box);
    let revision=0;
    function evidenceMeta(parent,fact){
      const parts=[...new Set([fact.label,fact.kind,fact.status,fact.date&&'截至 '+fact.date].filter(Boolean))];
      if(!parts.length&&!fact.sources?.length)return;
      const meta=node('div',null,'industry-product-meta');
      if(parts.length)meta.append(node('span',parts.join(' · ')));
      if(fact.sources?.length){
        const sources=node('details',null,'industry-product-sources');sources.append(node('summary','依据 '+fact.sources.length));
        const list=node('div');
        fact.sources.forEach((source,index)=>{const a=node('a',(index+1)+'. '+source.title);a.href=source.url;a.target='_blank';a.rel='noopener noreferrer';list.append(a);});
        sources.append(list);meta.append(sources);
      }else if(fact.state==='ready'&&fact.label!=='原业务标签')meta.append(node('span','来源未收录'));
      parent.append(meta);
    }
    function paintFact(cell,fact,missingLabel='未收录'){
      cell.replaceChildren();
      if(fact.state!=='ready'){
        const labels={loading:'正在读取…',error:'读取失败',missing:missingLabel};
        cell.append(node('span',labels[fact.state]||labels.missing,'industry-product-empty is-'+fact.state));return;
      }
      if(fact.items?.length>1){
        for(const item of fact.items){
          const section=node('div',null,'industry-product-business-line');
          section.append(node('strong',item.label),node('p',item.text,'industry-product-text'));
          evidenceMeta(section,{...item,label:''});cell.append(section);
        }
        return;
      }
      cell.append(node('p',fact.text,'industry-product-text'));
      if(fact.limits?.length)cell.append(node('p',fact.limits.join(' '),'industry-product-limits'));
      evidenceMeta(cell,fact);
      if(fact.facets){
        const facets=node('div',null,'industry-product-facets');
        facets.append(node('p',fact.facets.label+' · '+fact.facets.text));
        evidenceMeta(facets,{...fact.facets,label:''});cell.append(facets);
      }
    }
    function paintRow(item,archive,brief,states){
      const facts=productFacts(item.row,archive,brief,states);
      for(const field of ['business','customers','technology','commercial'])paintFact(item.cells[field],facts[field],field==='business'&&(facts.direction.text||item.row.raw)?'业务说明未收录':'未收录');
      const business=item.cells.business;
      if(facts.direction.text){
        const direction=node('div',null,'industry-product-direction');
        direction.append(node('small',facts.direction.label),node('strong',facts.direction.text));business.prepend(direction);
      }
      if(item.row.raw&&item.row.raw!==facts.direction.text){
        const raw=node('p','原记录 · '+item.row.raw,'industry-product-raw');
        const direction=business.querySelector('.industry-product-direction');
        if(direction)direction.after(raw);else business.prepend(raw);
      }
      if(facts.classification){
        const fact=facts.classification,classification=node('details',null,'industry-product-classification');
        classification.append(node('summary','归类依据 · '+fact.status));
        if(fact.text)classification.append(node('p',fact.text));
        evidenceMeta(classification,{...fact,label:'',status:'',state:'ready'});
        if(fact.reviewedOn&&fact.reviewedOn!==fact.date)classification.append(node('small','核验 '+fact.reviewedOn));
        business.append(classification);
      }
    }
    function compactRow(row,cells){
      const {note,commercial,products=[]}=row.linked||{};
      const product=row.topicClassification;
      const text=note?.business||(product?.status==='产品资料已核'&&product.basis)||productDirection(row).text||row.raw||'业务待核';
      const a=(name,href)=>{const link=node('a',name);link.href=href;return link;};
      cells.business.append(node('p',text,'industry-product-text'));
      if(note)cells.business.append(a(note.source+' ↗',note.url));
      else if(product?.status==='产品资料已核'&&product.basis)evidenceMeta(cells.business,{sources:productSources(product.sources),date:product.asOf,label:product.status});
      for(const p of products)cells.business.append(a(p.name+' · '+p.source,p.href));
      const stage=cells.progress;
      if(note?.milestone){
        stage.append(node('strong',note.stage),node('p',note.milestone),a(note.date+' · 原文 ↗',note.url),node('small',note.limit));
      }else if(commercial)paintFact(stage,{...commercial,state:'ready',sources:productSources(commercial.sources)});
      else if(note)stage.append(node('span',note.stage),node('small',note.limit));
      else if(row.scenarios?.length)stage.append(node('small','场景标签'),node('p',row.scenarios.join(' / ')));
      else stage.append(node('span','—'));
      const e=row.lastEvent;
      if(e)cells.latest.append(a(e[2]+' · '+(e[3]||'轮次未披露'),'deal.html?id='+e[0]));
      else cells.latest.append(node('span','—'));
    }
    async function draw(){
      const current=++revision,start=(state.page-1)*size,visible=entries.slice(start,start+size),items=[];
      range.textContent=entries.length?'共 '+entries.length+' 家 · 当前 '+(start+1)+'–'+(start+visible.length)+' 家':'0 家公司';
      notice.replaceChildren();scroller.replaceChildren();pagination.replaceChildren();
      if(!visible.length){scroller.append(node('p','当前筛选没有已收录公司。','industry-empty'));return;}
      const table=node('table',null,'industry-product-table');table.setAttribute('aria-label',simple?'产品、场景与最近披露':'公司产品、客户、技术与商业化对照');
      const fields=simple?['business','progress','latest']:['business','customers','technology','commercial'];
      if(simple)table.classList.add('industry-compact');
      const cols=node('colgroup');['company',...fields].forEach(field=>cols.append(node('col',null,'industry-product-col-'+field)));table.append(cols);
      const head=table.createTHead().insertRow();
      const headings=simple?['公司','产品与业务','场景与进展','最近披露']:['公司','产品与业务','客户与任务','技术路线','商业化证据'];
      for(const title of headings){const th=node('th',title);th.scope='col';head.append(th);}
      let body,lastPath='';
      for(const row of visible){
        const group=groupOf(row),path=JSON.stringify(group);
        if(path!==lastPath){
          body=table.createTBody();lastPath=path;
          const band=body.insertRow();band.className='industry-product-group';
          const title=node('th');title.scope='rowgroup';title.colSpan=headings.length;
          title.append(node('strong',[group.major,group.minor&&group.minor!==group.major?group.minor:''].filter(Boolean).join(' / ')),node('span',totals.get(path)+' 家'));
          band.append(title);
        }
        const tr=body.insertRow();tr.dataset.companyId=row.id;
        const identity=node('th',null,'industry-product-company');identity.scope='row';
        const link=node('a',row.name||'名称未收录');link.title='查看公司档案';link.href='company.html?id='+encodeURIComponent(row.id);
        identity.append(link);
        if(hints.has(row.id))identity.append(node('small',hints.get(row.id),'industry-identity'));
        const view=node('a','查看公司');view.href=link.href;view.className='industry-product-view';if(!simple)identity.append(view);tr.append(identity);
        const cells={};
        fields.forEach((field,index)=>{
          const td=tr.insertCell();td.dataset.label=headings[index+1];cells[field]=td;
        });
        if(simple){compactRow(row,cells);continue;}
        const item={row,cells};items.push(item);paintRow(item,null,null,{archive:'loading',brief:'loading'});
      }
      scroller.append(table);
      function changePage(next){state.page=next;remember();draw();scroller.scrollIntoView?.({block:'start'});}
      const previous=command('上一页',()=>changePage(state.page-1)),next=command('下一页',()=>changePage(state.page+1));
      previous.disabled=state.page===1;next.disabled=state.page===pages;
      const position=node('span',state.page+' / '+pages+' 页');position.setAttribute('aria-live','polite');
      pagination.append(previous,position,next,node('small','每页 '+size+' 家'));
      if(simple)return;
      notice.append(node('span','正在补充本页产品资料…'));
      const prefixes=[...new Set(visible.map(row=>row.id).filter(id=>/^[a-f0-9]{24}$/.test(id)).map(id=>id.slice(0,2)))];
      const keys=[...prefixes.map(prefix=>'company-'+prefix),'answer-briefs'];
      const results=await Promise.allSettled(keys.map(load));
      if(signal.aborted||current!==revision)return;
      const resolved=new Map(keys.map((name,index)=>[name,results[index]])),briefResult=resolved.get('answer-briefs');
      for(const item of items){
        const archiveResult=resolved.get('company-'+item.row.id.slice(0,2));
        paintRow(item,archiveResult?.status==='fulfilled'?archiveResult.value?.[item.row.id]:null,
          briefResult.status==='fulfilled'?briefResult.value?.[item.row.id]:null,
          {archive:archiveResult?.status==='rejected'?'error':'ready',brief:briefResult.status==='rejected'?'error':'ready'});
      }
      notice.replaceChildren();
      if(results.some(result=>result.status==='rejected'))notice.append(node('span','部分补充资料读取失败。'),command('重试',()=>draw()));
    }
    box.addEventListener('click',event=>{if(event.target.closest('a'))remember();});
    window.addEventListener('pagehide',remember,{once:true,signal});
    const ready=draw();return {ready};
  }
  return {mapping,classify,investmentPath,companyClassification,classificationLabel,businessPaths,summarizePaths,matchingPaths,companyPaths,render,renderProducts,stageColumn,prepare,columns,identityHints,productSources,productDirection,productFacts};
})();
if(typeof window!=='undefined')window.industryLayout=industryLayout;
if(typeof module!=='undefined')module.exports=industryLayout;
