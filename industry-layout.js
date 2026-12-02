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
  function latestStage(events){
    let latest='',stage=null;const undated=new Set();
    for(const e of events){
      const date=e[2]||'',round=e[3]||'未披露';
      if(!/^\d{4}-\d{2}-\d{2}$/.test(date)){undated.add(round);continue;}
      if(date>latest){latest=date;stage=round;}
      else if(date===latest&&stage!==round)stage='未披露';
    }
    if(stage!==null)undated.add(stage);
    return [latest,undated.size===1?[...undated][0]:'未披露'];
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
        const text=[row.registeredName,row.location].filter(Boolean).join(' · ')||'主体待核';
        if(!labels.has(text))labels.set(text,[]);
        labels.get(text).push(row.id);
      }
      for(const [label,ids] of labels){
        let length=4;
        while(new Set(ids.map(id=>id.slice(0,length))).size<ids.length)length++;
        for(const id of ids)result.set(id,ids.length===1?label:label+' · 档案 '+id.slice(0,length));
      }
    }
    return result;
  }
  function render(host,{rows,scopeKey='industry',sortLabel,mode='company',detail,byRoot=false}){
    mounts.get(host)?.abort();
    const controller=new AbortController(),signal=controller.signal;
    mounts.set(host,controller);
    const filters=new URLSearchParams(location.search);
    filters.delete('selected');filters.delete('cell');
    const key=scopeKey+'|'+mode+'|'+filters,state={...(history.state?.industryMatrix?.[key]||{})};
    function remember(){history.replaceState({...history.state,industryMatrix:{...history.state?.industryMatrix,[key]:state}},'');}
    const entries=prepare(rows,mode),hints=identityHints(entries),groups=new Map();
    for(const r of entries){
      const path=JSON.stringify([r.root||'待归类',byRoot?'':r.group||'待细分']);
      if(!groups.has(path))groups.set(path,columns.map(()=>new Map()));
      const cell=groups.get(path)[columns.indexOf(stageColumn(r.stage))];
      if(!cell.has(r.id))cell.set(r.id,{...r,cellEvents:[]});
      if(r.selectedEvent)cell.get(r.id).cellEvents.push(r.selectedEvent);
    }
    const box=node('div',null,'industry-layout'),caption=node('p',sortLabel,'industry-caption');
    const scroller=node('div',null,'industry-scroll');scroller.tabIndex=0;scroller.setAttribute('role','region');scroller.setAttribute('aria-label','业务方向与融资阶段矩阵');
    const table=node('table',null,'industry-matrix'),head=table.createTHead().insertRow();
    for(const label of ['业务方向',...columns]){const th=node('th',label);th.scope='col';head.append(th);}
    const body=table.createTBody(),cells=[],lookup=new Map();
    let active=null;
    function change(item,cell){
      const url=new URL(location.href);
      if(item){url.searchParams.set('selected',item.id);if(mode==='event')url.searchParams.set('cell',cell.key);}
      else{url.searchParams.delete('selected');url.searchParams.delete('cell');}
      history.pushState({...history.state},'',url);sync(true);
    }
    function sync(focus=false){
      const params=new URLSearchParams(location.search),id=params.get('selected');
      const old=active;active=(lookup.get(id)||[]).find(c=>!params.has('cell')||params.get('cell')===c.key)||null;
      if(old){old.tr.classList.remove('is-selected');old.draw();}

      for(const c of cells)c.td.classList.toggle('is-column',!!active&&active.index===c.index);
      for(const [i,h] of [...head.cells].entries()){const current=!!active&&i===active.index+1;h.classList.toggle('is-column',current);if(current)h.setAttribute('aria-current','true');else h.removeAttribute('aria-current');}
      if(active){active.tr.classList.add('is-selected');active.draw(id);}
      if(focus){const target=active?.td.querySelector('.industry-close')||old?.td.querySelector('[data-expand-id="'+old.selectedId+'"]');target?.focus({preventScroll:true});target?.scrollIntoView({block:'nearest',inline:'nearest'});}
    }
    const rootCount=new Set([...groups.keys()].map(key=>JSON.parse(key)[0])).size;
    for(const [path,buckets] of [...groups].sort(([a],[b])=>collate.compare(a,b))){
      const [root,group]=JSON.parse(path),tr=body.insertRow(),th=node('th');th.scope='row';
      if(group&&rootCount>1)th.append(node('small',root));
      th.append(node('strong',group||root));tr.append(th);
      buckets.forEach((bucket,index)=>{
        const td=tr.insertCell(),items=[...bucket.values()].sort((a,b)=>collate.compare(a.name,b.name)||a.id.localeCompare(b.id));
        td.dataset.stage=columns[index];const cell={index,tr,td,key:path+'|'+index,draw};cells.push(cell);
        for(const item of items){if(!lookup.has(item.id))lookup.set(item.id,[]);lookup.get(item.id).push(cell);}
        function draw(selected){
          td.replaceChildren();td.classList.toggle('is-empty',!items.length);
          if(!items.length)return;
          const limit=state[cell.key]||3;
          if(selected)cell.lastVisible=selected;
          for(const [n,r] of items.entries()){
            if(n>=limit&&r.id!==cell.lastVisible)continue;
            const entry=node('div',null,'industry-entry'),profile=node('a',r.name,'industry-company');
            profile.href=r.href||'answer-work.html?type=company&id='+encodeURIComponent(r.id);profile.dataset.companyId=r.id;
            const toggle=command(r.id===selected?'−':'+',()=>change(r.id===selected?null:r,cell),'industry-toggle');
            toggle.dataset.expandId=r.id;toggle.setAttribute('aria-expanded',String(r.id===selected));toggle.setAttribute('aria-label',(r.id===selected?'收起':'展开')+r.name);
            entry.append(profile,toggle);
            const hint=hints.get(r.id);
            if(hint){
              entry.classList.add('has-identity');
              const note=node('small',hint,'industry-identity');entry.append(note);
              profile.setAttribute('aria-label',r.name+'，'+hint);
              toggle.setAttribute('aria-label',toggle.getAttribute('aria-label')+'，'+hint);
            }
            td.append(entry);
            if(r.id===selected){
              cell.selectedId=r.id;
              const panel=node('section',null,'industry-detail'),close=command('收起',()=>change(null,cell),'industry-close');
              panel.setAttribute('aria-label',r.name+'详情');panel.append(close,node('strong',r.name));
              const description=node('p',[r.group,r.direction].filter(Boolean).join(' · ')||'主营业务待核实');panel.append(description);
              Promise.all([load('company-'+r.id.slice(0,2)),load('answer-briefs')]).then(([shard,briefs])=>{
                const archive=shard[r.id],business=archive?.research?.fields?.business?.[0]?.text||briefs[r.id]?.business;
                if(!business&&archive)description.textContent=[archive.sub||archive.primary,archive.location].filter(Boolean).join(' · ')||'主营业务待核实';
                if(business)description.textContent=business.split(/(?<=[。！？])\s*/u)[0];
              }).catch(()=>{});
              detail?.(panel,r);td.append(panel);
              panel.onkeydown=e=>{if(e.key==='Escape'){e.stopPropagation();e.preventDefault();change(null,cell);}};
            }
          }
          const remaining=items.slice(limit).filter(r=>r.id!==cell.lastVisible).length;
          if(items.length>3){const toggle=command(remaining?'+'+remaining+' 家':'收起列表',()=>{state[cell.key]=remaining?limit+30:3;if(!selected)cell.lastVisible='';remember();draw(selected);td.querySelector('.industry-expand')?.focus({preventScroll:true});},'industry-expand');td.append(toggle);}
        }
        draw();
      });
    }
    scroller.append(table);box.append(caption,scroller);host.replaceChildren(box);sync();
    scroller.scrollLeft=state.scrollLeft||0;
    scroller.addEventListener('scroll',()=>{state.scrollLeft=scroller.scrollLeft;},{passive:true});
    box.addEventListener('click',event=>{if(event.target.closest('a'))remember();});
    window.addEventListener('pagehide',remember,{once:true,signal});
    document.addEventListener('keydown',event=>{
      if(event.key==='Escape'&&box.isConnected&&active&&!document.querySelector('dialog[open]')&&!event.defaultPrevented){event.preventDefault();change(null,active);}
    },{signal});
    window.addEventListener('popstate',()=>{if(box.isConnected)sync(true);},{signal});
  }
  return {mapping,classify,companyPaths,render,stageColumn,latestStage,prepare,columns,identityHints};
})();
if(typeof window!=='undefined')window.industryLayout=industryLayout;
if(typeof module!=='undefined')module.exports=industryLayout;
