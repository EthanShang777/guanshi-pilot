(() => {
  const slot=document.querySelector('[data-work-recent]');
  if(!slot)return;
  const key='guanshi-work-recent-v1';
  const directory=new URL('.',location.href);
  function allowed(path) {
    try {const u=new URL(path,directory);return u.origin===directory.origin && new URL('.',u).pathname===directory.pathname && /\.html$/.test(u.pathname);}catch{return false;}
  }
  function load(){try{return JSON.parse(localStorage.getItem(key)||'[]').filter(x=>allowed(x.path));}catch{return [];}}
  function save(rows){try{localStorage.setItem(key,JSON.stringify(rows.slice(0,6)));}catch{}}
  let closed='';
  const current=()=>location.pathname.split('/').pop()+location.search+location.hash;
  function draw(){
    slot.replaceChildren();
    for(const row of load()){
      const line=document.createElement('div'),a=document.createElement('a'),button=document.createElement('button');
      a.href=row.path;a.textContent=row.title;
      button.type='button';button.textContent='×';button.setAttribute('aria-label','关闭 '+row.title);
      button.onclick=()=>{if(row.path===current())closed=row.path;save(load().filter(x=>x.path!==row.path));draw();};
      line.append(a,button);slot.append(line);
    }
  }
  function remember(){
    const path=current();
    if(path.startsWith('answer-work.html') && !document.querySelector('#aw-result h1'))return;
    if(path!==closed&&!path.startsWith('index.html')&&allowed(path)){
      const title=(document.querySelector('main h1')?.textContent || document.title).split(' · 观势')[0];
      save([{path,title:title.slice(0,90)},...load().filter(x=>x.path!==path)]);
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
  const menu=slot.closest('details');
  menu.addEventListener('toggle',()=>{if(menu.open){remember();draw();}});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus();}});
})();

/* Keep all original issue links and topic maps accessible without script. */
(() => {
  const directory=document.querySelector('.report-reader .report-week');
  const nav=document.querySelector('.top nav>a[href="reports.html"]');
  if(nav && /\/reports?[-.]/.test(location.pathname))nav.setAttribute('aria-current','page');
  if (!directory)return;
  const topics=document.querySelector('.report-actions[aria-label="研究方向"]');
  if(!topics)return;
  const map=new Map([...topics.querySelectorAll('a')].map(a=>[a.getAttribute('href').slice(10,-5),a]));
  const groups=[...document.querySelectorAll('.report-week')];
  const filters=document.createElement('div'),info=document.createElement('p');
  filters.className='topic-bar';filters.setAttribute('role','group');filters.setAttribute('aria-label','按主题筛选周报');
  info.className='topic-context';info.setAttribute('role','status');
  const buttons=new Map();
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
  const gap=document.createElement('p');gap.className='topic-context';
  function filter(){
    const value=new URLSearchParams(location.search).get('topic');
    const chosen=map.has(value)?value:'';
    let count=0,dates=[];
    for(const [key,btn] of buttons)btn.setAttribute('aria-pressed',String(key===chosen));
    for(const group of groups){
      let has=false;
      for(const li of group.querySelectorAll('.report-links li')){
        const href=li.querySelector('a')?.getAttribute('href')||'';
        li.hidden=!!chosen&&!href.endsWith('-'+chosen+'.html');
        if(!li.hidden){has=true;count++;}
      }
      group.hidden=!has;
      if(has)dates.push(group.querySelector('h2').textContent);
    }
    info.textContent=dates.length?dates.length+' 期 · '+count+' 篇　最近一期 '+dates.sort().at(-1):'本主题暂无已收录周报。';
    const missing=[],known=new Set(dates),step=7*86400000;
    // The issue date is a Monday. Do not infer that a report was never written.
    const earliest=Date.parse(dates[0]),limit=Date.parse(today);
    if(new Date(earliest).getUTCDay()===1){
      for(let d=earliest+step;d<limit;d+=step){
        const stamp=new Date(d).toISOString().slice(0,10);
        if(!known.has(stamp))missing.push(stamp);
      }
    }
    gap.hidden=!missing.length;
    gap.textContent=missing.length?'按周一统计，目录未列 '+missing.slice(-6).map(d=>
      (d.slice(0,4)===today.slice(0,4)?d.slice(5):d).replaceAll('-','.')).join('、')+
      (missing.length>6?' 等 '+missing.length+' 期':' 期'):'';
    if(chosen){
      const path=map.get(chosen).cloneNode(true);path.textContent='查看赛道';info.append(path);
    }
  }
  for(const [key,label] of [['','全部'],...[...map].map(([k,a])=>[k,a.textContent])]){
    const b=document.createElement('button');b.textContent=label;b.type='button';
    b.onclick=()=>{
      const url=new URL(location.href);
      if(key)url.searchParams.set('topic',key);else url.searchParams.delete('topic');
      history.pushState(history.state,'',url);filter();
    };
    filters.append(b);buttons.set(key,b);
  }
  topics.replaceWith(filters,info,gap);filter();
  window.addEventListener('popstate',filter);
})();
