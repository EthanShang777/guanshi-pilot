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
    const [root,group,direction,tags,technology=[],scenarios=[]]=result;return {root,group,direction,tags,technology,scenarios,rootId,raw:raw||''};
  }
  async function companyPaths(ids){
    const groups=new Map();for(const id of new Set(ids)){if(!/^[a-f0-9]{24}$/.test(id))continue;
      if(!groups.has(id[0]))groups.set(id[0],[]);groups.get(id[0]).push(id);}
    const output=new Map(),map=await mapping();
    await Promise.all([...groups].map(async ([prefix,keys])=>{
      const shard=await load('industry-company-'+prefix);
      for(const key of keys){const tuple=shard[key];if(tuple){const [root,raw,name,registeredName,location]=tuple;output.set(key,{...classify(map,root,raw),name,registeredName,location});}}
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
      Promise.all([load('company-'+r.id.slice(0,2)),load('answer-briefs')]).then(([shard,briefs])=>{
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
            const a=node('a',r.name,'industry-company');a.href=r.href||'answer-work.html?type=company&id='+encodeURIComponent(r.id);a.dataset.companyId=r.id;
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
  return {mapping,classify,companyPaths,render,stageColumn,prepare,columns,identityHints};
})();
if(typeof window!=='undefined')window.industryLayout=industryLayout;
if(typeof module!=='undefined')module.exports=industryLayout;
