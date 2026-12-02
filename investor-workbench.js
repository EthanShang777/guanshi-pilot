(() => {
  const root=document.querySelector('#investor-workbench');
  if(!root)return;
  const el=(tag,text,cls)=>{
    const node=document.createElement(tag);
    if(text)node.textContent=text;
    if(cls)node.className=cls;
    return node;
  };
  const $=id=>root.querySelector('#'+id);
  const link=(label,href,cls)=>{
    const node=el('a',label,cls);node.href=href;return node;
  };
  const oid=/^[a-f\d-]{36}$/i;
  const chinaDay=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'});
  const when=value=>typeof value!=='string'||!value?'':value.includes('T')&&Number.isFinite(Date.parse(value))
    ? chinaDay.format(new Date(value)) : value.slice(0,10);
  const message=(host,text,href,label)=>{
    const p=el('p',text,'task-state');
    if(href)p.append(' ',link(label,href));
    host.replaceChildren(p);
  };
  const cache=new Map();
  async function load(name){
    if(!cache.has(name))cache.set(name,fetch('records/'+name+'.json').then(r=>{
      if(!r.ok)throw Error('无法读取公开索引');return r.json();
    }).catch(error=>{cache.delete(name);throw error;}));
    return cache.get(name);
  }
  const list=(host,rows)=>{
    const ul=el('ul','','workbench-list');
    for(const row of rows)ul.append(row);
    host.replaceChildren(ul);
  };
  function task(title,href,description,date){
    const row=el('li','','workbench-task');
    const name=el('strong');name.append(link(title,href));
    row.append(name);
    if(description)row.append(el('p',description));
    if(date)row.append(el('time',date));
    return row;
  }
  function sorted(rows){
    return rows.sort((a,b)=>String(b.date||'').localeCompare(String(a.date||''))).slice(0,6);
  }
  function readWatches(rows){
    const host=$('workbench-watches');
    if(!rows.length){message(host,'尚未关注对象。可选择赛道，或在公司和机构详情点击关注。');return;}
    const readable=rows.flatMap(row=>{
      const focus=row.target;
      const item=focus&&investorActions.watchTarget(focus.type,focus.id,focus.name);
      if(!item)return [];
      const li=el('li','','watch-row');
      li.append(link(item.name,item.href),el('small',{company:'公司',institution:'机构与基金',sector:'赛道'}[item.type]));
      const manage=el('button','取消关注');manage.type='button';
      manage.setAttribute('aria-label','取消关注 '+item.name);
      manage.onclick=async()=>{
        manage.disabled=true;
        try{await faStore.removeResearch('watch',row.id,row.revision);$('workbench-watch-status').textContent='已取消关注 '+item.name;}
        catch(error){$('workbench-watch-status').textContent=error.message;manage.disabled=false;}
      };
      li.append(manage);return [li];
    });
    list(host,readable);
  }
  function renderContinue(projects,comparisons,judgments,candidates){
    const host=$('workbench-continue');
    const items=sorted([
      ...projects.filter(p=>oid.test(p.id)).map(p=>({title:p.title,href:'workspace.html?project='+p.id,summary:`融资项目 · ${p.companyName}`,date:p.activityAt||p.updatedAt,project:p.id})),
      ...comparisons.filter(p=>oid.test(p.id)).map(p=>({title:p.name||'公司比较',href:'compare.html?id='+p.id,summary:(p.companies||[]).map(company=>company.name).filter(Boolean).join('、'),date:p.updatedAt})),
      ...judgments.filter(p=>oid.test(p.id)).map(p=>({title:p.title||'研究判断',href:'judgments.html?judgment='+p.id,summary:'研究判断',date:p.updatedAt})),
    ]);
    if(!items.length){message(host,'保存比较、研究判断或融资项目后，可以在这里继续。','compare.html','比较公司');return;}
    const counts=new Map();
    for(const row of candidates)counts.set(row.projectId,(counts.get(row.projectId)||0)+1);
    list(host,items.map(p=>{
      const row=task(p.title,p.href,p.summary,when(p.date));
      if(counts.has(p.project))row.append(link('候选清单 · '+counts.get(p.project)+' 家','projects.html?project='+p.project+'&tab=saved','task-resume'));
      return row;
    }));
  }
  let taskPanel, names=new Map();
  function renderNext(projects,candidates,judgments){
    names=new Map([...projects.map(row=>['project:'+row.id,row.title]),
      ...judgments.map(row=>['judgment:'+row.id,row.title]),
      ...candidates.map(row=>['candidate:'+row.projectId+':'+row.entityId,row.name])]);
    if (!taskPanel) taskPanel=investorTasks.mount($('workbench-next'),{
      parentName:owner=>names.get(owner.type+':'+owner.id+(owner.entityId?':'+owner.entityId:'')),
    });
    taskPanel.refresh();
  }
  function safeSource(url){
    try{const value=new URL(url);return /^https?:$/.test(value.protocol)&&!value.username&&!value.password ? value : null;}catch{return null;}
  }
  function changeRow(item,personal){
    const li=el('li','','workbench-change');
    const time=el('div','','change-date');
    const days=item.kind==='correction' ? [['更正',item.correctedAt],['披露',item.disclosureDate]] :
      [['披露',item.disclosureDate],['事件',item.eventDate],['入库',item.firstSeenAt]];
    for(const [label,value] of days.filter(([,value])=>value).slice(0,1))time.append(el('span',`${label} ${when(value)}`));
    if(!time.childElementCount)time.append(el('span','日期未列明'));
    const main=el('div','','change-detail');
    const meta=el('span',item.label,'state-label');
    const title=el('strong');
    const id=item.signalId ? investorEvidence.detailUrl(item) : '';
    const name=(item.title||'').split(' · ').filter(part=>part!==item.label)
      .map(part=>part===item.companyName ? faStore.companyName(item.companyId)||part : part).join(' · ');
    title.append(id?link(name,id):document.createTextNode(name));
    if (item.signalId && investorEvidence.isRead(item.signalId)) meta.append(' · 已读');
    main.append(meta,title);
    const difference=investorEvidence.differenceText(item);
    if (difference) main.append(el('p',difference));
    if(personal&&item.reason)main.append(el('p',(item.reasons?.length?item.reasons:[item.reason]).join(' · '),'change-reason'));
    const sources=[...new Set((item.sources||[]).map(s=>safeSource(s.url)?.href).filter(Boolean))];
    if(sources.length){
      const refs=el('details','','desk-sources');refs.append(el('summary','来源 '+sources.length));
      for(const href of sources){const a=link(new URL(href).hostname,href,'source-link');a.target='_blank';a.rel='noreferrer';refs.append(a);}
      main.append(refs);
    }
    li.append(time,main);return li;
  }
  let moreChanges=new URLSearchParams(location.search).get('changes')==='all' ? 25 : 4;
  function changeGroups(items) {
    const groups=new Map();
    for (const item of items) {
      const key=item.kind==='historical' ? [item.kind,item.companyId,item.changeDate].join(':') : item.signalId;
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(item);
    }
    return [...groups.values()];
  }
  async function showChanges(context,version){
    const host=$('workbench-changes');
    const personal=context.watches?.length>0 || investorEvidence.hasRelations(context);
    const heading=$('workbench-change-title');
    heading.textContent=personal?'与我有关的变化':'本周新披露';
    message(host,'正在读取已发布的变化…');
    const items=await (personal?investorEvidence.loadRelated(context):investorEvidence.loadPublic());
    if(version!==renderVersion)return;
    const section=el('div','','workbench-feed');
    if(items.coverage?.scope){
      const dates=[['融资日更',items.coverage.ledgerThrough],['日扫回执',items.coverage.dotsThrough],
        ['历史批次',items.coverage.historicalBatchThrough]].filter(([,date])=>date).map(([label,date])=>label+' '+when(date));
      const note=el('details');
      note.append(el('summary','覆盖与时间口径'),el('p',[items.coverage.scope,...dates].join(' · '),'workbench-coverage'),
        el('p',items.coverage.notes,'workbench-coverage'));
      section.append(note);
    }
    if(items.status==='error'){
      const retry=el('button','重试');
      retry.type='button';retry.onclick=()=>showChanges(context,version);
      section.append(el('p','证据索引暂时无法读取。','task-state is-error'),retry);
    }
    else if(items.status==='unavailable')section.append(el('p','当前资料没有足够的时间或来源口径来判断变化。','task-state'));
    else if(!items.items?.length)section.append(el('p',personal?'在已检查的公开证据范围内，暂无与你当前关注相关的变化。':'在已检查的公开证据范围内，暂无可展示的变动。','task-state'));
    else {
      const rows=el('ul','','workbench-list');
      const relevant=items.items.filter(item=>item.kind==='disclosure' ||
        (personal && item.kind==='correction' && investorEvidence.differenceText(item)));
      const today=chinaDay.format(new Date());
      const start=new Date(today+'T00:00:00Z');
      start.setUTCDate(start.getUTCDate()-(start.getUTCDay()+6)%7);
      const monday=start.toISOString().slice(0,10);
      const groups=changeGroups(personal ? relevant : relevant.filter(item=>
        item.disclosureDate>=monday && item.disclosureDate<=today));
      if (!groups.length) section.append(el('p','当前覆盖范围内暂无需要重新判断的实质变化。','task-state'));
      const visibleGroups=groups.slice(0,moreChanges);
      await faStore.loadCompanyNames(visibleGroups.flat().map(item=>item.companyId));
      if(version!==renderVersion)return;
      for (const group of visibleGroups) {
        if (group.length===1) {rows.append(changeRow(group[0],personal));continue;}
        const li=el('li','','workbench-change-group'), unfold=el('details'), groupRows=el('ul','','workbench-list');
        unfold.append(el('summary',(faStore.companyName(group[0].companyId)||group[0].companyName)+' · '+group.length+' 条历史资料补充'),groupRows);
        groupRows.append(...group.map(item=>changeRow(item,personal)));
        li.append(unfold);rows.append(li);
      }
      section.append(rows);
      if (groups.length>moreChanges) {
        if (moreChanges===4) section.append(link('查看全部相关变化 · '+groups.length+' 组','index.html?changes=all#workbench-changes'));
        else {
          const more=el('button','再显示 25 组 · 剩余 '+(groups.length-moreChanges)+' 组');
          more.type='button';more.onclick=()=>{moreChanges+=25;showChanges(context,version);};
          section.append(more);
        }
      }
    }
    const coverage=section.querySelector(':scope > details');
    if(coverage)section.append(coverage);
    host.replaceChildren(section);
  }
  let renderVersion=0;
  async function render(){
    const version=++renderVersion;
    try{
      const [watches,comparisons,judgments,projects,draft]=await Promise.all([
        faStore.listResearch('watch'),faStore.listResearch('comparison'),faStore.listResearch('judgment'),faStore.listProjects(),faStore.getResearch('draft','active-comparison'),
      ]);
      const candidates=(await Promise.all(projects.map(p=>faStore.listCandidates(p.id)))).flat();
      if(version!==renderVersion)return;
      const hasWork=Boolean(projects.length || comparisons.length || judgments.length || draft?.companies?.length);
      $('workbench-continue').closest('section').hidden=!hasWork;
      $('workbench-next').closest('section').hidden=!hasWork;
      readWatches(watches);renderContinue(projects,comparisons,judgments,candidates);
      if(draft?.companies?.length){
        const line=el('p');line.append(link('继续未保存的比较 · '+draft.companies.map(c=>c.name).join('、'),'compare.html'));
        $('workbench-continue').prepend(line);
      }
      renderNext(projects,candidates,judgments);
      await showChanges({watches,projects,candidates,judgments,comparisons},version).catch(()=>{
        if(version===renderVersion)message($('workbench-changes'),'证据索引暂时无法读取。','changes.html','查看证据追踪');
      });
    }catch{
      if(version!==renderVersion)return;
      for(const id of ['workbench-changes','workbench-continue','workbench-next','workbench-watches']) {
        message($(id),'浏览器记录暂时无法读取。刷新可重试。');
      }
    }
  }
  root.addEventListener('click',event=>{
    const trigger=event.target.closest('[data-open-workbench]');
    if(trigger)$(trigger.dataset.openWorkbench).open=true;
  });
  if(location.hash==='#workbench-watch')$('workbench-watch').open=true;
  const watchForm=$('workbench-watch-form');
  let sectors=[];
  load('investor-sectors').then(items=>{
    sectors=items;watchForm.elements.sector.append(...items.map(s=>new Option(s.name,s.id)));
  }).catch(()=>{$('workbench-watch-status').textContent='暂时无法读取赛道目录。';});
  watchForm.onsubmit=async event=>{
    event.preventDefault();
    const sector=sectors.find(s=>s.id===watchForm.elements.sector.value);
    if(!sector)return;
    const status=$('workbench-watch-status'), id='sector:'+sector.id;
    try{
      if(await faStore.getResearch('watch',id)){status.textContent='已关注 '+sector.name;return;}
      await faStore.saveResearch('watch',{id,target:investorActions.watchTarget('sector',sector.id,sector.name)});
      status.textContent='已关注 '+sector.name;
    }catch(error){status.textContent=error.message;}
  };
  const backupStatus=$('workbench-backup-status');
  $('workbench-export').onclick=async()=>{
    try{
      const backup=await faStore.exportBackup();
      const blob=new Blob([JSON.stringify(backup,null,2)],{type:'application/json'});
      const address=URL.createObjectURL(blob);
      const a=link('下载备份',address);a.download='观势浏览器备份-'+when(backup.exportedAt)+'.json';a.click();
      setTimeout(()=>URL.revokeObjectURL(address),500);
      backupStatus.textContent='已生成包含私有工作记录的本机备份。';
    }catch(error){backupStatus.textContent=error.message;}
  };
  $('workbench-import').onchange=async event=>{
    const input=event.target,file=input.files[0];
    if(!file)return;
    try{
      const counts=await faStore.importBackup(await file.text());
      backupStatus.textContent=`已恢复 ${counts.research} 条关注或研究记录、${counts.projects} 个项目。${counts.conflicts ? '保留 '+counts.conflicts+' 条冲突的本机记录。' : ''}`;
    }catch(error){backupStatus.textContent=error.message;}
    finally{input.value='';}
  };
  faStore.subscribe(()=>render());
  window.addEventListener('pageshow',event=>{if(event.persisted)render();});
  window.addEventListener('storage',event=>{if(event.key?.startsWith('guanshi-change-read:'))render();});
  render();
})();
