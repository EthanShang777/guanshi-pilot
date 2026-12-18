'use strict';
(async function () {
  const $=s=>document.querySelector(s);
  const el=(tag,text,cls)=>{
    const n=document.createElement(tag);
    if(text!=null)n.textContent=text;
    if(cls)n.className=cls;
    return n;
  };
  const button=(text,fn,cls)=>{
    const n=el('button',text,cls);n.onclick=fn;return n;
  };
  const external=(label,url)=>{
    if(!/^https:\/\//.test(url))return el('span',label);
    const a=el('a',label+' ↗');a.href=url;a.target='_blank';a.rel='noopener noreferrer';return a;
  };
  const q=$('#query'),source=$('#source'),award=$('#award'),archive=$('#archive'),dialog=$('dialog'),
    detail=$('#detail'),cards=$('#cards'),status=$('#status'),saved=$('#saved'),more=$('#more');
  let data;
  try{
    const r=await fetch($('main').dataset.url);
    if(!r.ok)throw Error();
    data=await r.json();
  }catch{
    status.replaceChildren('暂时无法读取产品。',button('重试',()=>location.reload()));return;
  }
  const storage='guanshi.innovation.v1';
  let favorites=new Set(),track='',limit=24,only=false;
  try{favorites=new Set(JSON.parse(localStorage.getItem(storage)||'[]'));}catch{}
  function bookmark(p,long=false){
    const yes=favorites.has(p.id);
    const b=button(long?(yes?'已收藏':'收藏产品'):(yes?'★':'☆'),()=>{
      if(yes)favorites.delete(p.id);else favorites.add(p.id);
      try{localStorage.setItem(storage,JSON.stringify([...favorites]));}catch{alert('当前浏览器限制存储，收藏仅本次有效。');}
      if(long)b.replaceWith(bookmark(p,true));
      render();
    },long?'save':'star');
    b.setAttribute('aria-label',(yes?'取消收藏 ':'收藏 ')+p.name);
    b.setAttribute('aria-pressed',String(yes));return b;
  }
  const label=s=>s.source==='CES'?'CES 2027 · '+s.awards.map(a=>a==='Honoree'?'创新奖':'最佳创新奖').join(' / '):s.source;
  const image=p=>{
    const box=el('div',null,'image');
    const s=p.signals.find(x=>x.image);
    const fallback=()=>{box.classList.add('empty');box.replaceChildren(el('span',p.name.slice(0,2).toUpperCase()));};
    if(s && /^https:\/\//.test(s.image)){
      const img=el('img');img.alt='';img.loading='lazy';img.onerror=fallback;img.src=p.cover?"data:image/webp;base64,"+p.cover:s.image;box.append(img);
    }else fallback();
    return box;
  };
  function show(...nodes){
    detail.replaceChildren(...nodes);
    if(!dialog.open)dialog.showModal();
    dialog.scrollTop=0;
  }
  const heading=name=>{const n=el('h2',name);n.id='heading';return n;};
  $('.close').onclick=()=>dialog.close();
  dialog.onclick=e=>{if(e.target===dialog && !detail.contains(e.target))dialog.close();};
  dialog.onclose=()=>{if(location.hash)history.replaceState(null,'',location.pathname+location.search);};
  $('#coverage').onclick=()=>{
    show(heading('来源与更新'),el('p','各来源按链接计数，同一产品可有多条记录。众筹与榜单数字为采集时快照。'));
    for(const [src,s] of Object.entries(data.sources)){
      detail.append(el('p',[src,s.count+' 条',s.pages?s.pages+' 页':'',s.asOf,s.ok?'':'自动采集未成功，保留已核实条目'].filter(Boolean).join(' · '),'line'));
    }
    detail.append(el('p','CES 按完整目录核对，其他平台收录公开榜单或项目选集。方向由关键词归类。收藏保存在当前浏览器。'));
  };
  function open(p){
    history.replaceState(null,'','#'+p.id);
    const r=p.archive;
    show(image(p),el('small',[p.track,p.company].filter(Boolean).join('  /  ')),heading(p.name),bookmark(p,true));
    for(const s of p.signals){
      const line=el('section',null,'line');line.append(external(label(s),s.url));
      if(s.website)line.append('　',external('官网',s.website));
      line.append(el('p',[...s.tags,s.area,s.state,s.seen].filter(Boolean).join(' · '),'meta'));
      if(s.summary)line.append(el('p',s.summary));
      if(s.metric)line.append(el('strong',s.metric));
      detail.append(line);
    }
    detail.append(el('h3','公司与融资'));
    if(r){
      const a=el('a',r.name+' · 查看档案 ↗');a.href='company.html?id='+r.id;detail.append(a);
      detail.append(el('p',[r.area,r.sector,r.count?'已收录 '+r.count+' 笔交易':'暂无收录交易'].filter(Boolean).join(' · ')));
      if(r.count)detail.append(el('p',[r.date,r.stage,r.amount,...r.investors].filter(Boolean).join(' · ')));
    }else{
      detail.append(el('p','尚未匹配到观势公司档案，融资情况待核实。'));
      if(p.company){const a=el('a','检索 '+p.company+' ↗');a.href='companies.html?q='+encodeURIComponent(p.company);detail.append(a);}
    }
    const peers=products.filter(x=>x.track===p.track&&x.id!==p.id&&x.companyId!==p.companyId).slice(0,4);
    if(peers.length){detail.append(el('h3','同方向产品'));for(const x of peers)detail.append(button(x.name+' →',()=>open(x),'peer'));}
  }
  const picks=['Relay Q','Aina Ring','Voicebuds:','Galbot ET1','Morpho','Melt Mouse','WIZPR RING','WiCi One'];
  const rank=p=>{const i=picks.findIndex(x=>p.name.startsWith(x));return i<0?100:i;};
  const products=data.products.sort((a,b)=>rank(a)-rank(b)||b.signals[0].firstSeen.localeCompare(a.signals[0].firstSeen)||Number(!!b.archive)-Number(!!a.archive));
  const normalize=s=>s.normalize('NFKC').toLowerCase();
  const index=new Map(products.map(p=>[p.id,normalize([p.name,p.company,p.track,p.archive?.name,...p.signals.flatMap(s=>[s.summary,...s.tags,s.source])].join(' '))]));
  for(const src of Object.keys(data.sources))source.add(new Option(src==='CES'?'CES 2027':src,src));
  for(const t of new Set(['',...products.map(p=>p.track)])){
    const b=button(t||'全部方向',()=>{track=t;refresh();});b.dataset.track=t;$('#tracks').append(b);
  }
  function render(){
    const phrase=normalize(q.value).trim();
    const exact=products.some(p=>normalize(p.name)===phrase);
    const words=phrase.split(/\s+/);
    const rows=products.filter(p=>(!only||favorites.has(p.id))&&(!track||track===p.track)
      &&(!archive.value||(archive.value==='unknown'?!p.archive:archive.value==='linked'?p.archive:p.archive?.count))
      &&p.signals.some(s=>(!source.value||s.source===source.value)&&(!award.value||s.awards.includes(award.value)))
      &&(exact?normalize(p.name)===phrase:words.every(w=>index.get(p.id).includes(w))));
    $('#tracks').querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.track===track)));
    saved.setAttribute('aria-pressed',String(only));saved.textContent='我的收藏'+(favorites.size?' '+favorites.size:'');
    status.textContent=rows.length?rows.length+' 款产品  ·  '+data.checked+' 更新':only?'暂无符合条件的收藏':'没有匹配的产品';
    $('#clear').hidden=!(only||track||source.value||award.value||archive.value||q.value);
    cards.replaceChildren();
    for(const p of rows.slice(0,limit)){
      const s=p.signals.find(x=>source.value===x.source)||p.signals[0];
      const card=el('article'),b=button('',()=>open(p),'product');
      b.append(image(p),el('small',[p.track,label(s)].join('  /  ')),el('strong',p.name),
        el('span',p.archive?.name||p.company||s.summary||s.source,'org'));
      if(s.metric)b.append(el('span',s.metric,'metric'));
      card.append(b,bookmark(p));cards.append(card);
    }
    more.hidden=rows.length<=limit;
  }
  function refresh(){limit=24;render();}
  q.oninput=refresh;archive.onchange=refresh;source.onchange=()=>{if(source.value!=='CES')award.value='';refresh();};
  award.onchange=()=>{if(award.value)source.value='CES';refresh();};
  saved.onclick=()=>{only=!only;refresh();};
  more.onclick=()=>{limit+=24;render();};
  $('#clear').onclick=()=>{only=false;q.value=source.value=archive.value=award.value=track='';refresh();};
  const params=new URLSearchParams(location.search);q.value=params.get('q')||'';source.value=params.get('source')||'';
  render();
  const initial=products.find(p=>p.id===location.hash.slice(1));if(initial)open(initial);
})();
