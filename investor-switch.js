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
  if(['company.html','company-research.html'].includes(filename) && (filename==='company.html'||objectOnly&&!location.hash) && /^[a-f0-9]{24}$/.test(id||'')){
    const dest=new URL('answer-work.html',directory);
    dest.search=parameters;dest.searchParams.set('type','company');dest.searchParams.delete('view');dest.hash=location.hash;
    if(filename==='company-research.html')dest.hash='business';
    location.replace(dest.href);return;
  }
  remember();draw();window.addEventListener('pagehide',remember);
  const menu=slot.closest('details');
  menu.addEventListener('toggle',()=>{if(menu.open){remember();draw();}});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&menu.open){menu.open=false;menu.querySelector('summary').focus();}});
})();
