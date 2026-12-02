(() => {
  const host = document.getElementById('today-edition');
  if (!host) return;
  const element = (tag, text) => Object.assign(document.createElement(tag), {textContent:text || ''});
  const link = (text, href) => Object.assign(element('a',text), {href});
  const format = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'});
  const today = format.format(new Date());
  const title=document.querySelector('main>.hero');
  if(title)title.append(element('time',new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'long',day:'numeric',weekday:'long'}).format(new Date())));
  if(title?.lastElementChild)title.lastElementChild.className='desk-day';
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
  function financingRows(list, rows, refresh, isRead) {
    const table=element('table');table.className='edition-financing';
    const head=table.createTHead().insertRow();
    const fields=['公司','细分赛道','轮次','本轮融资额','投资方','披露日'];
    for(const label of fields){const th=element('th',label);th.scope='col';head.append(th);}
    const body=table.createTBody();
    for(const row of rows){
      const tr=body.insertRow();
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
      if(!isRead(row)){
        const button=element('button','标为已读');button.onclick=()=>{investorEvidence.markRead('today-'+row.kind+'-'+row.id);refresh();};details.append(button);
      }
      name.append(details);
      const taxonomy=row.industry||{};
      const direction=[taxonomy.root||row.section,taxonomy.group||'待细分',taxonomy.direction].filter(Boolean);
      cell(1,link([...new Set(direction)].join(' / '),row.industryHref||row.href));
      cell(2,row.stage||'未披露');cell(3,row.amount||'未披露');
      cell(4,row.investors?.join('、')||'未披露');
      const date=cell(5,'');
      if(/^(?:原始|公开|公司|主体|公告|融资|发行人)?(?:公开)?(?:披露|报道)(?:日期|日)?$|^公告(?:日|（来源当地）)?$/.test(row.dateKind||'')){
        date.append(element('time',row.day));
      }else{
        date.append('未单列',element('small',(row.dateKind||'原档日期')+' '+row.day));
      }
    }
    list.append(table);
  }
  function renderGroup(list, rows, type, showRead) {
    let limit = 3;
    const read = row => investorEvidence.isRead('today-'+row.kind+'-'+row.id);
    function draw() {
      list.replaceChildren();
      const filtered = rows.filter(row=>showRead || !read(row));
      if (!filtered.length) {
        list.append(element('p', rows.length ? '这个范围内的条目均已读。' : '所选期间暂无已收录的'+type+'披露。'));
        return;
      }
      let last = '';
      if(type==='融资'){
        financingRows(list,filtered.slice(0,limit),draw,read);
      }else for (const row of filtered.slice(0,limit)) {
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
      const concepts=await Promise.all(watches.filter(w=>w.target?.type==='sector' && /^topic-[a-z0-9-]+$/.test(w.target.id))
        .map(w=>load('answer-concept-'+w.target.id.slice(6)).catch(()=>null)));
      if(token!==version)return;
      const conceptEvents=new Set(concepts.flatMap(c=>c?.events?.map(row=>row[0])||[]));
      const conceptReports=new Set(concepts.flatMap(c=>c?.reports||[]));
      const rows=daily.flatMap((items,i)=>items.map(item=>({...item,day:days[i],related:item.targets.some(id=>ids.has(id)) || (item.kind==='融资' && conceptEvents.has(item.id)) || (item.kind==='研究' && conceptReports.has(item.id))})));
      rows.sort((a,b)=>Number(b.related)-Number(a.related)||b.day.localeCompare(a.day)||String(a.section).localeCompare(String(b.section),'zh'));
      host.replaceChildren();
      const counts=document.getElementById('desk-counts');
      counts.replaceChildren();
      document.getElementById('desk-pulse-title').textContent=range.value==='30'?'近 30 天速览':'本周速览';
      for(const [kind,title] of [['融资','融资事件'],['研究','研究与产品进展'],['资金','基金与 LP 披露']]){
        const selected=rows.filter(row=>row.kind===kind);
        if(kind==='融资')selected.sort((a,b)=>b.day.localeCompare(a.day)||a.title.localeCompare(b.title,'zh'));
        const col=element('section'),list=element('div');
        col.id='edition-'+({'融资':'deals','研究':'research','资金':'funds'}[kind]);
        col.dataset.empty=String(selected.length===0);
        col.append(element('h3',title),list);host.append(col);
        const count=link('', '#'+col.id);count.append(element('strong',String(selected.length)),element('span',{'融资':'融资事件','研究':'研究发布','资金':'资金披露'}[kind]));counts.append(count);
        renderGroup(list,selected,kind,document.getElementById('edition-read').checked);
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
  faStore.subscribe(change=>{if(change?.recordKind==='watch' && !change.trackingOnly)render();});
  render();
  if(window.watchWork){
    const tracking=document.getElementById('today-tracking');
    const update=()=>watchWork.panel(tracking).catch(()=>{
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
})();
