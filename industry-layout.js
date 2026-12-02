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
  function bucket(rows,attr){
    const m=new Map();for(const r of rows){const key=r[attr]||'待细分';if(!m.has(key))m.set(key,[]);m.get(key).push(r);}
    return [...m].sort((a,b)=>(a[0]==='待细分')-(b[0]==='待细分')||size(b[1])-size(a[1])||collate.compare(a[0],b[0]));
  }
  const size=rows=>new Set(rows.map(r=>r.id)).size;
  function dedupe(rows){
    const out=new Map();
    for(const r of rows){
      const prior=out.get(r.id);
      if(!prior){out.set(r.id,{...r,events:[...(r.events||[])]});continue;}
      const events=new Map(prior.events.map(e=>[e.id||e.href,e]));for(const e of r.events||[])events.set(e.id||e.href,e);
      prior.events=[...events.values()];
      if((r.latest||'')>(prior.latest||'')){prior.latest=r.latest;prior.stage=r.stage;}
    }
    return [...out.values()].sort((a,b)=>collate.compare(a.name,b.name)||a.id.localeCompare(b.id));
  }
  const restored=new WeakSet();
  function render(host,{rows,scopeKey='industry',onEvents,root='',sortLabel}) {
    const key=scopeKey+'|'+location.search;
    const state={...(history.state?.industryLayout?.[key]||{})};
    function remember(){history.replaceState({...history.state,industryLayout:{...history.state?.industryLayout,[key]:state}},'');}
    if(!rows.length){host.replaceChildren(node('p','当前范围未收录可归属的公司。'));return;}
    const roots=bucket(rows,'root'),single=roots.length===1;
    function renderGroup(label,groupRows,parent){
      const unique=dedupe(groupRows),g=node('section',null,'industry-group'),head=node('h4');
      head.append(node('span',label),node('small',unique.length+' 家'));g.append(head);
      const stateId='companies|'+parent+'|'+label,limit=Number(state[stateId])||4;
      const list=node('ul');
      for(const row of unique.slice(0,limit)){
        const li=node('li'),a=node('a',row.name||'名称待核');a.href=row.href||'company.html?id='+encodeURIComponent(row.id);
        a.onclick=()=>{state.scroll=window.scrollY;remember();};
        li.append(a);
        if(onEvents&&row.events?.length){const events=command([row.latest,row.stage,row.events.length+' 笔'].filter(Boolean).join(' · '),()=>onEvents(row,events),'industry-events');events.setAttribute('aria-label',row.name+' · '+events.textContent);li.append(events);}
        else if(row.direction&&row.direction!==label)li.append(node('small',row.direction));
        list.append(li);
      }
      g.append(list);
      if(unique.length>4){
        if(limit<unique.length)g.append(command('展开其余 '+(unique.length-limit)+' 家',()=>{state[stateId]=Math.min(limit+48,unique.length);remember();draw(stateId);},'industry-expand'));
        else g.append(command('收起公司',()=>{state[stateId]=4;remember();draw(stateId);},'industry-expand'));
        g.lastChild.dataset.focus=stateId;
      }
      const levels=bucket(groupRows.filter(r=>r.direction),'direction');
      if(levels.length&&onEvents){const more=node('details',null,'industry-directions'),tag='tertiary|'+parent+'|'+label;more.open=!!state[tag];
        more.append(node('summary','三级方向 · '+levels.length));for(const [n,r] of levels)more.append(node('p',n+' · '+size(r)+' 家'));
        more.ontoggle=()=>{state[tag]=more.open;remember();};g.append(more);}
      return g;
    }
    function draw(focus=''){
      const box=node('div',null,'industry-layout'),caption=node('p',sortLabel||'按公司名称排序，同一分组按公司身份去重。','industry-caption');box.append(caption);
      const columns=node('div',null,'industry-columns'),visible=Number(state.columns)||3;
      if(single){
        const [label,list]=roots[0];const title=node('h3',label+' · '+size(list)+' 家','industry-single');box.append(title);
        for(const [g,rs] of bucket(list,'group').slice(0,state.allGroups?Infinity:6))columns.append(renderGroup(g,rs,label));
        box.append(columns);const cnt=bucket(list,'group').length;
        if(cnt>6)box.append(command(state.allGroups?'收起方向':'其余 '+(cnt-6)+' 个二级方向',()=>{state.allGroups=!state.allGroups;remember();draw('root-groups');},'industry-expand'));if(cnt>6)box.lastChild.dataset.focus='root-groups';
      }else{
        for(const [label,list] of roots.slice(0,visible)){
          const col=node('article',null,'industry-column'),h=node('h3');h.append(node('span',label),node('small',size(list)+' 家'));col.append(h);
          const groups=bucket(list,'group'),k='groups|'+label;
          for(const [g,rs] of groups.slice(0,state[k]?Infinity:3))col.append(renderGroup(g,rs,label));
          if(groups.length>3){const b=command(state[k]?'收起方向':'其余 '+(groups.length-3)+' 个二级方向',()=>{state[k]=!state[k];remember();draw(k);},'industry-expand');b.dataset.focus=k;col.append(b);}
          columns.append(col);
        }
        box.append(columns);
        if(roots.length>3){const b=command(visible<roots.length?'查看其余 '+(roots.length-visible)+' 个领域':'收起领域',()=>{state.columns=visible<roots.length?roots.length:3;remember();draw('columns');},'industry-expand');b.dataset.focus='columns';box.append(b);}
      }
      host.replaceChildren(box);
      if(focus){[...box.querySelectorAll('[data-focus]')].find(n=>n.dataset.focus===focus)?.focus({preventScroll:true});}
    }
    draw();
    if(!restored.has(host)&&state.scroll!=null&&['back_forward','reload'].includes(performance.getEntriesByType('navigation')[0]?.type)){
      restored.add(host);requestAnimationFrame(()=>window.scrollTo(0,state.scroll));
    }
  }
  return {mapping,classify,companyPaths,render};
})();
if(typeof window!=='undefined')window.industryLayout=industryLayout;
