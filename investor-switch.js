(() => {
  const slot=document.querySelector('[data-work-recent]');

  const key='guanshi-work-recent-v1';
  const directory=new URL('.',location.href);
  function allowed(path) {
    try {const u=new URL(path,directory);return u.origin===directory.origin && new URL('.',u).pathname===directory.pathname && /\.html$/.test(u.pathname);}catch{return false;}
  }
  function load(){try{return JSON.parse(localStorage.getItem(key)||'[]').filter(x=>allowed(x.path));}catch{return [];}}
  function save(rows){try{localStorage.setItem(key,JSON.stringify(rows.slice(0,6)));}catch{}}
  let closed='';
  const current=()=>location.pathname.split('/').pop()+location.search+location.hash;
  // Keep deep links intact but distinguish the task and view in recent work.
  function describe(row){
    const u=new URL(row.path,directory),params=u.searchParams;
    const page=u.pathname.split('/').pop();
    const info={
      'deal.html':row.stage||'融资详情','company.html':'公司档案',
      'institution.html':params.get('view')==='capital'?'基金与 LP':params.get('mode')==='company'?'投资布局':'投资事件',
      'institutions.html':'机构库','search.html':'融资检索','projects.html':'融资项目','judgments.html':'研究判断',
      'reports.html':u.hash==='#archive'?'全部周报':'本期周报'
    }[page];
    const filters=['sector','sub','stage','company','investor','year','days','currency','role','phase','q'].map(key=>params.get(key)).filter(Boolean);
    if(page==='institution.html'&&params.get('time'))filters.push('近 '+params.get('time')+' 天');
    if(page==='institution.html'&&!filters.length&&info!=='基金与 LP')filters.push('全部赛道');
    return [info,...filters].filter(v=>v&&v!==row.title).join(' · ');
  }
  function recentKey(path){
    const u=new URL(path,directory);
    u.searchParams.delete('via');
    if(u.searchParams.get('mode')==='event')u.searchParams.delete('mode');
    u.searchParams.sort();return u.href;
  }
  function draw(){
    if(!slot)return;
    // Keep saved history intact. Hide retired routes only when rendering the list.
    const rows=load().filter(row=>!/\/(?:landscape(?:-[a-z0-9-]+)?|changes)\.html$/.test(new URL(row.path,directory).pathname));
    slot.closest('details').hidden=!rows.length;
    slot.replaceChildren();
    for(const row of rows){
      const line=document.createElement('div'),a=document.createElement('a'),button=document.createElement('button');
      const label=describe(row);
      a.href=row.path;
      const page=new URL(row.path,directory).pathname.split('/').pop();
      a.textContent=page==='reports.html'&&row.title==='研究周报'?'周报':
        page==='canvas.html'&&row.title==='研究画布'?'画布':row.title;
      if(label){const meta=document.createElement('small');meta.textContent=label;a.append(meta);}
      button.type='button';button.textContent='×';button.setAttribute('aria-label','关闭 '+[a.firstChild?.textContent,label].filter(Boolean).join(' · '));
      button.onclick=()=>{if(row.path===current())closed=row.path;save(load().filter(x=>x.path!==row.path));draw();};
      line.append(a,button);slot.append(line);
    }
  }
  function remember(){
    const path=current();
    if(path.startsWith('answer-work.html') && !document.querySelector('#aw-result h1'))return;
    if(path!==closed&&!path.startsWith('index.html')&&allowed(path)){
      const title=(document.querySelector('main h1')?.textContent || document.title).split(' · 观势')[0];
      if(!title||title.startsWith('正在')||['机构档案','融资详情','公司档案'].includes(title))return;
      const stage=document.querySelector('.deal-summary')?.dataset.stage;
      save([{path,title:title.slice(0,90),stage},...load().filter(x=>recentKey(x.path)!==recentKey(path))]);
    }
  }
  const filename=location.pathname.split('/').pop(), id=new URLSearchParams(location.search).get('id');
  if(filename==='lookup.html' && location.search){
    const dest=new URL('answer-work.html',directory);dest.search=location.search;location.replace(dest);return;
  }
  const parameters=new URLSearchParams(location.search);
  const objectOnly=[...parameters.keys()].every(key=>key==='id');
  if((filename==='answer-work.html'&&parameters.get('type')==='company'||filename==='company-research.html'&&objectOnly&&!location.hash)&&/^[a-f0-9]{24}$/.test(id||'')){
    const dest=new URL('company.html',directory);
    dest.search=parameters;dest.searchParams.delete('type');dest.hash=location.hash;
    location.replace(dest.href);return;
  }
  remember();draw();window.addEventListener('pagehide',remember);
  if(slot)slot.closest('details').addEventListener('toggle',event=>{if(event.target.open)draw();});
  window.addEventListener('pageshow',draw);
})();

/* Company, investor and deal connections are generated once from sourced records.
   The browser never joins on a company name or on keywords. */
(() => {
  let cache;
  async function matches(kind,id){
    if(!/^[a-f0-9]{24}$/.test(id))return [];
    cache??=fetch('records/research-relations.json').then(r=>r.ok?r.json():{}).catch(()=>({}));
    const items=(await cache)[kind+':'+id]||[];
    return items.filter(r=>/^report-\d{4}-\d{2}-\d{2}-[a-z0-9-]+\.html#update-[a-f0-9]{18}$/.test(r.href));
  }
  async function show(after,kind,id){
    const items=await matches(kind,id);
    if(!items.length||!after.isConnected||after.nextElementSibling?.classList.contains('proof-object'))return;
    const block=document.createElement('aside');
    block.className='proof-object';block.setAttribute('aria-label','关联研究');
    for(const row of items.slice(0,3)){
      const p=document.createElement('p'),title=document.createElement('span'),a=document.createElement('a');
      title.textContent=(kind==='institution'?'参投公司 · '+row.name:'相关研究')+'　'+row.date.slice(5).replace('-','.');
      a.textContent=row.title+' →';a.href=row.href;p.append(title,a);block.append(p);
    }
    after.after(block);
  }
  window.researchUpdates={show,matches};
})();
