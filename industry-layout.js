/* Current company identity and historical labels have separate lookup paths. */
const industryLayout = (() => {
  'use strict';
  const requests=new Map();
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
      for(const key of keys){const tuple=shard[key];if(tuple){const [root,raw,name]=tuple;output.set(key,{...classify(map,root,raw),name});}}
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
  function render(host,{rows,scopeKey='industry',onEvents,onCompany,sortLabel,mode='company'}){
    const filters=new URLSearchParams(location.search);
    for(const param of ['companyHistory','companyEvents','eventRoot','eventGroup','eventDirection','showEvent','eventStage','eventColumn'])filters.delete(param);
    const key=scopeKey+'|'+mode+'|'+filters,state={...(history.state?.industryMatrix?.[key]||{})};
    function remember(){history.replaceState({...history.state,industryMatrix:{...history.state?.industryMatrix,[key]:state}},'');}
    const entries=prepare(rows,mode),groups=new Map();
    for(const r of entries){
      const root=r.root||'待归类',group=r.group||'待细分';
      if(!groups.has(root))groups.set(root,new Map());
      if(!groups.get(root).has(group))groups.get(root).set(group,columns.map(()=>[]));
      groups.get(root).get(group)[columns.indexOf(stageColumn(r.stage))].push(r);
    }
    const box=node('div',null,'industry-layout'),caption=node('p',sortLabel||'按公司名称排序','industry-caption');
    const scroller=node('div',null,'industry-scroll');scroller.tabIndex=0;scroller.setAttribute('role','region');scroller.setAttribute('aria-label','业务方向与融资阶段矩阵');
    const table=node('table',null,'industry-matrix'),thead=table.createTHead(),head=thead.insertRow();
    for(const label of ['业务方向',...columns]){const th=node('th',label);th.scope='col';head.append(th);}
    const body=table.createTBody();
    const ordered=map=>[...map].sort(([a],[b])=>(a==='待细分')-(b==='待细分')||collate.compare(a,b));
    for(const [root,sectors] of ordered(groups)){
      let first=true;
      for(const [group,cells] of ordered(sectors)){
        const tr=body.insertRow(),th=node('th');th.scope='row';th.append(node('small',root),node('strong',group));
        if(first){tr.className='industry-root-start';first=false;}tr.append(th);
        cells.forEach((items,index)=>{
          const td=tr.insertCell(),id=JSON.stringify([root,group,index]);
          if(!items.length){td.append(node('span','—','industry-empty'));return;}
          if(mode==='event'){
            const byCompany=new Map();for(const row of items){
              if(!byCompany.has(row.id))byCompany.set(row.id,{...row,cellEvents:[]});
              byCompany.get(row.id).cellEvents.push(row.selectedEvent);
            }items=[...byCompany.values()];
          }
          items.sort((a,b)=>collate.compare(a.name,b.name)||a.id.localeCompare(b.id));
          function draw(focus){
            td.replaceChildren();const limit=state[id]||2;
            for(const r of items.slice(0,limit)){
              const entry=node('div',null,'industry-entry');
              const open=mode==='event'?onEvents:onCompany||onEvents;
              const item=mode==='event'?{...r,events:r.cellEvents,selectedEvent:undefined}:r;
              const link=open?command(r.name,()=>{state.scroll=[scroller.scrollLeft,scroller.scrollTop,window.scrollY];remember();open(item,link);},'industry-company'):node('a',r.name);
              link.dataset.companyId=r.id;
              if(!open)link.href=r.href||'answer-work.html?type=company&id='+encodeURIComponent(r.id);
              entry.append(link);
              const count=mode==='event'?r.cellEvents.length:r.events?.length;
              if(count>1)entry.append(node('small',count+'笔','industry-count'));
              if(r.noFinancing)entry.append(node('small','暂无融资记录','industry-count'));
              td.append(entry);
            }
            if(items.length>2){
              const rest=items.length-limit,toggle=command(rest>0?'+'+rest+' 家':'收起',()=>{state[id]=rest>0?Math.min(items.length,limit+30):2;remember();draw(true);},'industry-expand');td.append(toggle);if(focus)toggle.focus({preventScroll:true});
            }
          }
          draw(false);
        });
      }
    }
    scroller.append(table);box.append(caption,scroller);host.replaceChildren(box);
    if(state.scroll){requestAnimationFrame(()=>{scroller.scrollLeft=state.scroll[0];scroller.scrollTop=state.scroll[1];window.scrollTo(0,state.scroll[2]);});}
  }
  return {mapping,classify,companyPaths,render,stageColumn,latestStage,prepare,columns};
})();
if(typeof window!=='undefined')window.industryLayout=industryLayout;
if(typeof module!=='undefined')module.exports=industryLayout;
