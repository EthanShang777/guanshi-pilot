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
      root.querySelector('.workbench-layout').hidden=!hasWork;
      $('workbench-continue').closest('section').hidden=!hasWork;
      $('workbench-next').closest('section').hidden=!hasWork;
      renderContinue(projects,comparisons,judgments,candidates);
      if(draft?.companies?.length){
        const line=el('p');line.append(link('继续未保存的比较 · '+draft.companies.map(c=>c.name).join('、'),'compare.html'));
        $('workbench-continue').prepend(line);
      }
      if(hasWork)renderNext(projects,candidates,judgments);
      if(hasWork)$('workbench-continue').append(link('查看工作相关证据','changes.html'));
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
  const backup=$('workbench-backup');
  const backupLink=document.querySelector('a[href="index.html#workbench-backup"]');
  function showBackup(){
    if(!backup.open)backup.showModal();
  }
  backupLink?.addEventListener('click',event=>{
    if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
    event.preventDefault();showBackup();
  });
  function routeBackup(){
    if(location.hash==='#workbench-backup')showBackup();
    else if(backup.open)backup.close();
  }
  backup.addEventListener('close',()=>{
    if(location.hash==='#workbench-backup')history.replaceState(history.state,'',location.pathname+location.search);
    backupLink?.focus({preventScroll:true});
  });
  window.addEventListener('hashchange',routeBackup);
  routeBackup();
  $('watch-rail').append($('workbench-watch'));
  $('watch-files').append(root.querySelector('.workbench-layout'));
  $('workbench-changes').closest('section').hidden=true;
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
      window.watchReader?.pick(id);
      await faStore.saveResearch('watch',{id,target:investorActions.watchTarget('sector',sector.id,sector.name)});
      status.textContent='已关注 '+sector.name;
      $('workbench-watch').open=false;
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
