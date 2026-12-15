(() => {
  const host = document.getElementById('today-edition');
  if (!host) return;
  const element = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
  const link = (text, href) => Object.assign(element('a',text), {href});
  const editionGroups = [['融资','融资事件','deals'],['研究','研究与产品进展','research']];
  const editionKinds = new Set(editionGroups.map(([kind])=>kind));
  const format = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'});
  const today = format.format(new Date());
  const title=document.querySelector('main>.hero');
  const edition=document.getElementById('brief-leads')?.dataset.edition;
  const label=edition ? (edition===today?'':'上次更新 ')+edition.slice(5).replace('-',' 月 ')+' 日':'按披露日期整理';
  if(title){const date=element('time',label);date.className='desk-day';date.hidden=document.getElementById('investor-workbench')?.classList.contains('show-watches');title.append(date);}
  const midnight = new Date(today+'T00:00:00Z');
  const range = document.getElementById('today-range');
  range.prepend(new Option('近 7 天','7'));
  const requested=new URLSearchParams(location.search).get('range');
  range.value=['week','30'].includes(requested)?requested:'7';
  const readBox=document.getElementById('edition-read');
  const prior=history.state?.edition||{};
  let version=0,onlyRelated=!!prior.onlyRelated,limits=prior.limits||{};
  readBox.checked=!!prior.read;
  const remember=()=>history.replaceState({...history.state,edition:{read:readBox.checked,onlyRelated,limits,y:scrollY}},'');
  window.addEventListener('pagehide',remember);
  let restore=performance.getEntriesByType('navigation')[0]?.type==='back_forward'?prior.y:0;
  const cache = new Map();
  function load(path) {
    if (!cache.has(path)) cache.set(path, fetch('records/'+path+'.json').then(r=>{
      if (!r.ok) throw Error(r.status);
      return r.json();
    }).catch(error=>{cache.delete(path);throw error;}));
    return cache.get(path);
  }
  async function rangeRows(days,manifest,token){
    // Keep the first screen on the bundled response. Bound fan-out for longer intervals.
    let next=0;
    const rows=new Array(days.length);
    async function worker(){
      while(next<days.length && token===version){
        const index=next++,day=days[index];
        if(manifest.week?.[day]){rows[index]=manifest.week[day];continue;}
        try{rows[index]=await load('today-'+day);}
        catch(error){
          if(token!==version || error.message==='404')throw error;
          rows[index]=await load('today-'+day);
        }
      }
    }
    await Promise.all(Array.from({length:Math.min(4,days.length)},worker));
    return rows;
  }
  function financingRows(list, rows, refresh, isRead) {
    const table=element('table');table.className='edition-financing';
    const head=table.createTHead().insertRow();
    const fields=['公司','轮次','本轮融资额','投资方','日期'];
    for(const label of fields){const th=element('th',label);th.scope='col';head.append(th);}
    const body=table.createTBody();
    for(const row of rows){
      const tr=body.insertRow();tr.dataset.event=row.id;
      function cell(index, content){
        const td=tr.insertCell();td.dataset.label=fields[index];td.append(content);return td;
      }
      const name=cell(0,link(row.title,row.objectHref));
      const details=element('details');details.append(element('summary','事件与来源'),link('融资档案',row.href));
      for(const [index,url] of row.sources.entries()){
        try{const source=new URL(url);if(!['http:','https:'].includes(source.protocol))continue;
          const a=link('来源 '+(index+1)+' · '+source.hostname,source.href);a.target='_blank';a.rel='noreferrer';details.append(a);
        }catch{}
      }
      if(row.business)details.append(element('p',row.business));
      if(row.pending?.length)details.append(element('p','未归入具名机构的披露 · '+row.pending.join('、')));
      if(!isRead(row)){
        const button=element('button','标为已读');button.onclick=()=>{investorEvidence.markRead('today-'+row.kind+'-'+row.id);refresh();};details.append(button);
      }
      const taxonomy=row.industry||{};
      const direction=[taxonomy.root||row.section,taxonomy.group,taxonomy.direction]
        .filter(v=>v&&!/^(待归类|待细分|未知|未分类|其他)$/.test(v));
      if(direction.length){
        const sub=element('small');sub.append(link([...new Set(direction)].join(' / '),row.industryHref||row.href));name.append(sub);
      }
      name.append(details);
      const value=v=>!v||/^(未披露|未单列|未公开|轮次未披露|金额未披露)$/.test(v)?'—':v;
      cell(1,link(value(row.stage)==='—'?'查看事件':row.stage,row.href));cell(2,value(row.amount));
      const parties=cell(3,'');
      const links=new Map(row.parties||[]);
      for(const investor of row.investors||[]){
        if(parties.textContent)parties.append('、');
        const url=links.get(investor);
        parties.append(/^institution\.html\?id=[a-f0-9]{24}$/.test(url)?link(investor,url):investor);
        if(row.roles?.[investor]?.length)parties.append(element('span',' '+row.roles[investor].join(' / ')));
      }
      if(!parties.textContent)parties.append(row.pending?.length?'未确认具名机构':'—');
      if(row.related)name.prepend(element('small','关注相关'));
      const date=cell(4,element('time',row.day));
      if(row.dateKind)date.append(element('small',row.dateKind.replace(/日期$/,'日')));

    }
    list.append(table);
  }
  function renderGroup(list, rows, type, showRead) {
    let limit=limits[type]||(type==='融资'?6:3);
    const read = row => investorEvidence.isRead('today-'+row.kind+'-'+row.id);
    function draw() {
      list.replaceChildren();
      const filtered = rows.filter(row=>showRead || !read(row));
      if (!filtered.length) {
        list.append(element('p', rows.length ? '这个范围内的条目均已读。' : '所选期间暂无已收录的'+type+'披露。'));
        return;
      }

      if(type==='融资'){
        financingRows(list,filtered.slice(0,limit),draw,read);
      }else for (const row of filtered.slice(0,limit)) {

        const item=element('article'), meta=element('small',[row.day,row.dateKind,row.related?'与你的关注相关':'',read(row)?'已读':''].filter(Boolean).join(' · '));
        item.append(link(row.title,row.objectHref || row.href),meta);
        if(row.business)item.append(element('p',row.business));
        if(row.kind==='研究' && row.detail.length>90){
          const notes=element('details');notes.className='edition-abstract';
          notes.append(element('summary',row.detail.slice(0,84)+'…'),element('p',row.detail));item.append(notes);
        }else if(row.detail&&row.detail!==row.business&&row.detail!==row.title)item.append(element('p',row.detail));
        if(row.objectHref&&row.href!==row.objectHref)item.append(link('查看披露',row.href));
        if (row.sources.length) {
          const details=element('details');details.append(element('summary','来源 '+row.sources.length));
          for(const source of row.sources){
            try {const u=new URL(source); if(['http:','https:'].includes(u.protocol)) {
              const a=link(row.sourceLabels?.[source] || u.hostname,u.href);a.rel='noreferrer';a.target='_blank';details.append(a);
            }}catch{}
          }
          item.append(details);
        }
        if(!read(row)){
          const button=element('button','标为已读');button.onclick=()=>{investorEvidence.markRead('today-'+row.kind+'-'+row.id);draw();};item.append(button);
        }
        list.append(item);
      }
      if(filtered.length>limit){const more=element('button','查看更多（'+(filtered.length-limit)+'）');more.onclick=()=>{limit+=10;limits[type]=limit;remember();draw();};list.append(more);}
    }
    draw();
  }
  async function render() {
    const token=++version;
    const back = range.value==='30'?29:range.value==='7'?6:(midnight.getUTCDay()+6)%7;
    const first=new Date(midnight.getTime()-back*86400000).toISOString().slice(0,10);
    document.getElementById('edition-date').textContent=first.slice(5)+' 至 '+today.slice(5);
    try {
      const personal=faStore.listResearch('watch').then(async watches=>{
        const topics=watches.filter(w=>w.target?.type==='sector' && /^topic-[a-z0-9-]+$/.test(w.target.id));
        const concepts=await Promise.all(topics.map(w=>load('answer-concept-'+w.target.id.slice(6)).catch(()=>null)));
        return {watches,concepts};
      }).catch(()=>({watches:[],concepts:[]}));
      const manifest=await load('today');
      const days=manifest.days.filter(d=>d>=first && d<=today);
      const daily=await rangeRows(days,manifest,token);
      if(token!==version)return;
      // A restored watch-only view must never briefly show unrelated records.
      const ready=onlyRelated?await personal:await Promise.race([personal,Promise.resolve(null)]);
      if(token!==version)return;
      drawEdition(daily,days,manifest,ready||{watches:[],concepts:[]});
      if(!ready){
        const resolved=await personal;
        if(token===version&&resolved.watches.length)drawEdition(daily,days,manifest,resolved);
      }
    }catch {
      if(token!==version)return;
      const retry=element('button','重试');retry.onclick=render;
      document.getElementById('edition-through').textContent='';
      host.replaceChildren(element('p','公开索引暂时无法完整读取。'),retry);
    }
  }
  function drawEdition(daily,days,manifest,{watches,concepts}){
      const ids=new Set(watches.map(w=>w.target?.id).filter(Boolean));
      const conceptEvents=new Set(concepts.flatMap(c=>c?.events?.map(row=>row[0])||[]));
      const conceptReports=new Set(concepts.flatMap(c=>c?.reports||[]));
      // Filter before computing counts and watch relevance, including older cached snapshots.
      const rows=daily.flatMap((items,i)=>items.filter(item=>editionKinds.has(item.kind)).map(item=>({...item,day:days[i],related:item.targets.some(id=>ids.has(id)) || (item.kind==='融资' && conceptEvents.has(item.id)) || (item.kind==='研究' && conceptReports.has(item.id))})));
      rows.sort((a,b)=>Number(b.related)-Number(a.related)||b.day.localeCompare(a.day)||String(a.section).localeCompare(String(b.section),'zh'));
      const expanded=new Set([...host.querySelectorAll('tr[data-event] details[open]')].map(d=>d.closest('tr').dataset.event));
      host.replaceChildren();
      const counts=document.getElementById('desk-counts');
      counts.replaceChildren();
      counts.closest('section').hidden=true;
      document.getElementById('desk-pulse-title').textContent=range.value==='30'?'近 30 天速览':range.value==='7'?'近 7 天速览':'本周速览';
      const related=rows.filter(r=>r.related);
      window.investorBrief?.edition({related,first:document.getElementById('edition-date').textContent});
      document.querySelector('#funding-edition h2').textContent=rows.some(row=>row.kind==='研究')?'融资与研究记录':'融资披露';
      const latestHost=document.getElementById('flow-latest');
      if(latestHost){
        const fresh=rows.filter(r=>r.kind==='融资').sort((a,b)=>b.day.localeCompare(a.day));
        latestHost.replaceChildren();
        for(const r of fresh.slice(0,3)){
          const item=link('',r.href);
          item.append(element('strong',r.title),element('small',[r.stage,r.amount].filter(Boolean).join(' · ')||'金额未披露'),element('time',r.day.slice(5).replace('-','.')));
          latestHost.append(item);
        }
        document.getElementById('flow-funding').hidden=!fresh.length;
      }
      const summary=element('nav');summary.className='edition-summary';summary.setAttribute('aria-label','本期速览');
      host.append(summary);
      if(related.length){
        const toggle=element('button','关注相关 '+related.length);
        toggle.setAttribute('aria-pressed',String(onlyRelated));
        toggle.onclick=()=>{onlyRelated=!onlyRelated;limits={};remember();render();};
        summary.append(toggle);
      }else onlyRelated=false;
      const visible=onlyRelated?related:rows;
      const latest=visible.reduce((day,r)=>r.kind==='融资'&&r.day>day?r.day:day,'');
      if(latest && latest<today)summary.append(element('span','最近融资披露 · '+latest.slice(5)));
      const sectors=new Map();
      for(const r of visible)if(r.kind==='融资'&&r.section&&!/待归类|未知|其他/.test(r.section))sectors.set(r.section,(sectors.get(r.section)||0)+1);
      const top=[...sectors].sort((a,b)=>b[1]-a[1])[0];
      if(top?.[1]>=2)summary.append(element('span',top[0]+' · '+top[1]+' 笔融资'));
      for(const [kind,title,sectionId] of editionGroups){
        const selected=visible.filter(row=>row.kind===kind);
        if(!selected.length)continue;
        if(kind==='融资')selected.sort((a,b)=>b.day.localeCompare(a.day)||a.title.localeCompare(b.title,'zh'));
        const col=element('section'),list=element('div');
        col.id='edition-'+sectionId;
        summary.append(link(title+' '+selected.length,'#'+col.id));
        if(kind==='融资'){
          const active=new Set(selected.flatMap(row=>(row.parties||[]).map(p=>p[1])));
          if(active.size)summary.append(element('span','具名机构 '+active.size+' 家'));
        }
        col.dataset.empty=String(selected.length===0);
        col.append(element('h3',title+' · '+selected.length),list);host.append(col);

        renderGroup(list,selected,kind,document.getElementById('edition-read').checked);
      }
      for(const tr of host.querySelectorAll('tr[data-event]'))if(expanded.has(tr.dataset.event))tr.querySelector('details').open=true;
      if(!visible.length)host.append(element('p','所选期间暂无已收录的融资与研究更新。'));
      if(restore){const y=restore;restore=0;requestAnimationFrame(()=>scrollTo(0,y));}
      document.getElementById('edition-through').textContent='公开快照截至 '+(manifest.at ? new Date(manifest.at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}) : manifest.through)+'（北京时间）';
  }
  range.onchange=()=>{limits={};remember();const u=new URL(location.href);u.searchParams.set('range',range.value);history.replaceState(history.state,'',u);render();};
  readBox.onchange=()=>{remember();render();};
  faStore.subscribe(change=>{if((change?.recordKind==='watch' && !change.trackingOnly)||change?.kind==='import')render();});
  render();
  function startTracking(){
    if(!window.watchWork)return;
    const tracking=document.getElementById('today-tracking');
    const update=()=>watchWork.panel(tracking,{
      excludeCapitalUpdates:true,groupEdits:true,foldObjects:true,hideEmpty:true,
      onDisplay:state=>window.investorBrief?.changes(state),
    }).catch(()=>{
      const retry=element('button','重新读取');retry.onclick=update;
      tracking.replaceChildren(element('p','关注记录暂时无法读取。'),retry);
    });
    update();
    let refreshTimer;
    faStore.subscribe(change=>{
      if(change.trackingOnly || (change.recordKind!=='watch' && change.kind!=='import'))return;
      clearTimeout(refreshTimer);refreshTimer=setTimeout(update,200);
    });
    window.addEventListener('pageshow',event=>{if(event.persisted)update();});
  }
  if(document.readyState==='complete')startTracking();
  else document.addEventListener('DOMContentLoaded',startTracking,{once:true});
})();
