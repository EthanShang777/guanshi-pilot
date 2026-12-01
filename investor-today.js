(() => {
  const host = document.getElementById('today-edition');
  if (!host) return;
  const element = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
  const link = (text, href) => Object.assign(element('a',text), {href});
  const format = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'});
  const today = format.format(new Date());
  const midnight = new Date(today+'T00:00:00Z');
  const range = document.getElementById('today-range');
  range.value = new URLSearchParams(location.search).get('range') === '30' ? '30' : 'week';
  let version = 0;
  const cache = new Map();
  function load(path) {
    if (!cache.has(path)) cache.set(path, fetch('records/'+path+'.json').then(r=>{
      if (!r.ok) throw Error(r.status);
      return r.json();
    }).catch(error=>{cache.delete(path);throw error;}));
    return cache.get(path);
  }
  function renderGroup(list, rows, type, showRead) {
    let limit = 4;
    const read = row => investorEvidence.isRead('today-'+row.kind+'-'+row.id);
    function draw() {
      list.replaceChildren();
      const filtered = rows.filter(row=>showRead || !read(row));
      if (!filtered.length) {
        list.append(element('p', rows.length ? '这个范围内的条目均已读。' : '所选期间暂无已收录的'+type+'披露。'));
        return;
      }
      let last = '';
      for (const row of filtered.slice(0,limit)) {
        const group = [row.section,row.sub].filter(Boolean).join(' / ');
        if (group !== last) { list.append(element('h4',group)); last=group; }
        const item=element('article'), meta=element('small',[row.day,row.dateKind,row.related?'与你的关注相关':'',read(row)?'已读':'未读'].filter(Boolean).join(' · '));
        item.append(meta,link(row.title,row.objectHref || row.href));
        if(row.business)item.append(element('p',row.business));
        if(row.kind==='研究' && row.detail.length>90){
          const notes=element('details');notes.className='edition-abstract';
          notes.append(element('summary',row.detail.slice(0,84)+'…'),element('p',row.detail));item.append(notes);
        }else item.append(element('p',row.detail));
        if(row.objectHref)item.append(link('融资档案',row.href));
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
      if(filtered.length>limit){const more=element('button','查看更多（'+(filtered.length-limit)+'）');more.onclick=()=>{limit+=10;draw();};list.append(more);}
    }
    draw();
  }
  async function render() {
    const token=++version;
    const back = range.value==='30'?29:(midnight.getUTCDay()+6)%7;
    const first=new Date(midnight.getTime()-back*86400000).toISOString().slice(0,10);
    document.getElementById('edition-date').textContent=first+' 至 '+today+' · 北京时间';
    try {
      const manifest=await load('today');
      const days=manifest.days.filter(d=>d>=first && d<=today);
      const [daily,watches] = await Promise.all([Promise.all(days.map(d=>load('today-'+d))),
        faStore.listResearch('watch').catch(()=>[])]);
      if(token!==version)return;
      const ids=new Set(watches.map(w=>w.target?.id).filter(Boolean));
      const rows=daily.flatMap((items,i)=>items.map(item=>({...item,day:days[i],related:item.targets.some(id=>ids.has(id))})));
      rows.sort((a,b)=>Number(b.related)-Number(a.related)||b.day.localeCompare(a.day)||String(a.section).localeCompare(String(b.section),'zh'));
      host.replaceChildren();
      for(const [kind,title] of [['融资','融资事件'],['研究','研究与产品进展'],['资金','基金与 LP 披露']]){
        const col=element('section'),list=element('div');col.append(element('h3',title),list);host.append(col);
        renderGroup(list,rows.filter(row=>row.kind===kind),kind,document.getElementById('edition-read').checked);
      }
      document.getElementById('edition-through').textContent='公开快照截至 '+(manifest.at ? new Date(manifest.at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false}) : manifest.through)+'（北京时间）';
    }catch {
      if(token!==version)return;
      const retry=element('button','重试');retry.onclick=render;
      host.replaceChildren(element('p','公开索引暂时无法完整读取。'),retry);
    }
  }
  range.onchange=()=>{const u=new URL(location.href);u.searchParams.set('range',range.value);history.replaceState(history.state,'',u);render();};
  document.getElementById('edition-read').onchange=render;
  faStore.subscribe(change=>{if(change?.recordKind==='watch')render();});
  render();
  if(window.watchWork){
    const tracking=document.getElementById('today-tracking');
    const update=()=>watchWork.panel(tracking).catch(()=>{
      const retry=element('button','重新读取');retry.onclick=update;
      tracking.replaceChildren(element('p','关注记录暂时无法读取。'),retry);
    });
    update();
    window.addEventListener('pageshow',event=>{if(event.persisted)update();});
  }
})();
