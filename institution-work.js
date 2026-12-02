const institutionWork = (() => {
  'use strict';
  const ID=/^[a-f0-9]{24}$/;
  const prohibited=new Set(['股权转让','介绍上市','拟增资']);
  const dayCompare=(a,b)=>String(b||'').localeCompare(String(a||''));
  function node(tag,text='',cls=''){
    const result=document.createElement(tag);result.textContent=text;if(cls)result.className=cls;return result;
  }
  function anchor(text,href,cls=''){
    const a=node('a',text,cls);
    if(/^https:\/\//i.test(href)){a.href=href;a.target='_blank';a.rel='noopener noreferrer';}
    else if(/^[a-z-]+\.html[?#]?/.test(href)){
      const url=new URL(href,location.href), here=new URL(location.href);
      for(const key of ['project','from','candidate'])if(here.searchParams.has(key)&&!url.searchParams.has(key))url.searchParams.set(key,here.searchParams.get(key));
      a.href=url.href;
    }
    return a;
  }
  function button(label,fn,cls=''){const b=node('button',label,cls);b.type='button';b.onclick=fn;return b;}
  async function load(name){
    const r=await fetch('records/'+name+'.json');if(!r.ok)throw Error('公开资料暂时无法读取');return r.json();
  }
  const uniq=list=>[...new Set(list.filter(Boolean))];
  function groups(items,fn){const m=new Map();for(const x of items){const k=fn(x);if(!m.has(k))m.set(k,[]);m.get(k).push(x);}return [...m];}
  function local(params){
    const url=new URL(location.href);for(const [key,value] of Object.entries(params))if(value)url.searchParams.set(key,value);else url.searchParams.delete(key);url.hash='';return url.pathname.split('/').pop()+url.search;
  }
  function card(grid,title,id){
    const section=node('section','','iw-card research-card '+(['layout','activity'].includes(id)?'card-major':'card-minor'));section.id=id;section.tabIndex=-1;section.append(node('h2',title));grid.append(section);return section;
  }
  function more(parent,all,draw,label,max=5){
    const key=parent.id?(parent.id+'|'+label):'';
    let offset=Math.max(max,key?Number(history.state?.iwListCounts?.[key])||0:0);
    for(const r of all.slice(0,offset))draw(parent,r);
    if(all.length<=offset)return;
    const control=button(label+'（'+(all.length-offset)+'）',()=>{
      control.remove();
      for(const r of all.slice(offset,offset+20))draw(parent,r);
      offset+=20;if(key)history.replaceState({...history.state,iwListCounts:{...history.state?.iwListCounts,[key]:offset}},'');
      if(offset<all.length){control.textContent=label+'（'+(all.length-offset)+'）';parent.append(control);}
    },'iw-more');parent.append(control);
  }
  function recordLine(host,title,meta,aside){
    const line=node('div','','iw-line');const first=node('div');
    first.append(title);if(meta)first.append(node('small',meta));line.append(first);if(aside)line.append(typeof aside==='string'?node('span',aside):aside);host.append(line);
  }
  function metrics(parent,pairs){
    const band=node('div','','iw-metrics');
    for(const [value,label] of pairs){const m=node('div');m.append(node('strong',String(value)),node('span',label));band.append(m);}parent.append(band);
  }
  function citations(section,entries){
    const links=new Map();for(const [name,href] of entries)if(href&&!links.has(href))links.set(href,name);
    if(!links.size)return;
    const info=node('details','','iw-sources');info.append(node('summary','来源 '+links.size));
    const list=node('ul');for(const [url,name] of links){const li=node('li');li.append(anchor(name,url));list.append(li);}info.append(list);section.append(info);
  }
  async function open(main,id){
    const params=new URLSearchParams(location.search);
    const [archiveRead,rolesRead]=await Promise.allSettled([load('institution-'+id.slice(0,2)),load('institution-roles-'+id.slice(0,2))]);
    const missing=[];
    if(archiveRead.status==='rejected')missing.push('投资记录');
    if(rolesRead.status==='rejected')missing.push('基金关系');
    const row=archiveRead.value?.[id], roles=rolesRead.value?.[id]||{};
    const redirect=row?.redirect||roles.redirect;
    if(redirect&&redirect!==id&&ID.test(redirect)){location.replace(local({id:redirect}));return;}
    if(!row&&!roles.name)throw Error('当前发布中未收录这个机构。');
    const name=row?.name||roles.name;
    const managed=roles.managed||[], affiliated=roles.related||[], lpKeys=roles.lpKeys||[];
    const lpReads=await Promise.allSettled(lpKeys.map(async key=>(await load('capital-lp-'+key.slice(0,2)))[key]));
    const lpRecords=lpReads.map(result=>result.value);
    if(lpReads.some(result=>result.status==='rejected'))missing.push('出资披露');
    const permissions=lpRecords.flatMap((r,i)=>(r?.versions||[]).map(v=>({...v,lpId:lpKeys[i]}))).sort((a,b)=>dayCompare(a.source.date,b.source.date));
    const deposits=groups(permissions,v=>v.fundId).map(([,versions])=>versions[0]);
    const events=groups((row?.events||[]).filter(e=>!prohibited.has(e[3])),e=>e[0]).map(([,g])=>g[0]).sort((a,b)=>dayCompare(a[2],b[2]));
    let ownedFund=roles.fund;
    const showFund=(fund,lp='')=>local({detail:'',view:'capital',fund,lp:lp||null});
    let opener=null;
    function fundLink(label,fund,lp=''){
      const a=anchor(label,showFund(fund,lp),'iw-open-fund');
      a.onclick=e=>{if(e.button||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();opener=a;
        history.pushState({...history.state,iwFund:true},'',a.href);syncDrawer();};
      return a;
    }
    main.classList.add('iw-shell');main.replaceChildren();document.title=name+' · 机构 · 观势';
    const title=node('header','','iw-identity object-heading'),identity=node('div'),actions=node('div','','iw-actions');
    const roleLabels=[];
    if(managed.length)roleLabels.push('基金管理');if(deposits.length)roleLabels.push('基金出资');if(affiliated.length&&!managed.length)roleLabels.push('关联基金');if(ownedFund)roleLabels.push('具体基金');
    if(!roleLabels.length&&row?.directoryType)roleLabels.push(row.directoryType);
    identity.append(node('h1',name),node('p',[...roleLabels,events.length?'最近投资披露 '+events[0][2]:''].filter(Boolean).join('　·　')));
    title.append(identity,actions);main.append(title);
    if(missing.length){const note=node('p',missing.join('、')+'暂时无法读取。 ','iw-muted');note.append(button('重试',()=>location.reload()));main.append(note);}
    const watchId=!events.length&&!managed.length&&lpKeys.length?lpKeys[0]:id;
    const watchType=watchId!==id||(!events.length&&!managed.length&&lpKeys.length)?'lp':'institution';
    if(typeof watchWork!=='undefined')actions.append(watchWork.button({type:watchType,id:watchId,name,href:'institution.html?id='+id+(watchType==='lp'?'&view=capital&role=lp':'')}));
    const extra=node('details','','iw-options');extra.append(node('summary','更多'));
    if(typeof investorActions!=='undefined')extra.append(investorActions.judgmentLink('institution',id));
    if(row)extra.append(anchor('完整档案与历史记录',local({detail:'archive',fund:null,lp:null})));
    if(row?.aliases?.length)extra.append(node('p','别名　'+row.aliases.join('、')));
    if(row?.aliasSource)extra.append(anchor('名称依据',row.aliasSource));
    if(watchType==='institution'&&lpKeys.length&&typeof watchWork!=='undefined'){
      const lpFollow=node('div','出资关系　');lpFollow.append(watchWork.button({type:'lp',id:lpKeys[0],name,href:'institution.html?id='+id+'&view=capital&role=lp'}));extra.append(lpFollow);
    }
    if(typeof faNavigation!=='undefined'){
      const project=await faNavigation.currentProject();
      if(project){extra.append(faNavigation.projectBar(project));if(row)extra.append(faNavigation.institutionSelection(project,id,row,sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'')));}
    }
    if(extra.childElementCount>1)actions.append(extra);
    const grid=node('div','','iw-grid research-grid');main.append(grid);
    const layout=card(grid,events.length?'投资布局':'基金配置','layout');
    const capital=card(grid,'基金与资金','capital');
    const recent=card(grid,'近期交易','activity');
    const research=card(grid,'研究要点','insights');
    const relatedFunds=[...managed,...affiliated];
    function managedRows(owner,items){
      more(owner,[...items].sort((a,b)=>dayCompare(a.date,b.date)),(host,f)=>{
        const value=Number.isFinite(f.sizeCny)?capitalWork.yuan(f.sizeCny):Number.isFinite(f.sizeUsd)?capitalWork.usd(f.sizeUsd):'规模未披露';
        recordLine(host,fundLink(f.name,f.id),[f.relation,f.currency==='USD'?'美元':f.currency==='CNY'?'人民币':'币种待核',f.stage||'募资状态待核'].filter(Boolean).join(' · '),[f.basis,value].filter(Boolean).join(' '));
      },'更多基金',3);
    }
    if(ownedFund&&!relatedFunds.some(f=>f.id===ownedFund))capital.append(fundLink('查看本基金的出资与条款',ownedFund));
    if(managed.length){capital.append(node('h3','管理的基金'));managedRows(capital,managed);}
    if(affiliated.length){capital.append(node('h3','关联基金与投资主体'));managedRows(capital,affiliated);}
    if(deposits.length){
      const out=node('div');out.id='outbound';out.tabIndex=-1;out.append(node('h3','出资的基金'));capital.append(out);
      more(out,deposits,(host,v)=>recordLine(host,fundLink(v.fundName,v.fundId,v.lpId),v.managerName||'管理人待核',capitalWork.contribution(v.partner,v.basis)),'更多出资',3);
    }
    const pending=roles.pending||[];
    if(pending.length||row?.fundPartnerRelations?.length){
      const pendingSection=node('div');pendingSection.id='partner-relations';pendingSection.tabIndex=-1;
      pendingSection.append(node('h3','合伙人类别待核'));capital.append(pendingSection);
      const listed=new Set(pending.map(v=>v.fundId));
      const retained=(row?.fundPartnerRelations||[]).filter(v=>!listed.has(v.fundId)).map(v=>({
        fundId:v.fundId,fundName:v.fundName,date:v.source.date,partner:{id,disclosedContributionCny:v.disclosedCommitmentCny},basis:'认缴'}));
      more(pendingSection,[...pending,...retained],(host,v)=>recordLine(host,fundLink(v.fundName,v.fundId,v.partner.id),v.date,capitalWork.contribution(v.partner,v.basis)),'更多待核关系');
    }
    const cash=node('div');cash.id='institution-cash';capital.append(cash);
    if(window.capitalCash)await capitalCash.mount(cash,{kind:'institution',id,name,record:lpRecords[0]||row}).catch(()=>{cash.append(node('small','资金资料暂时无法读取。'));});
    if(!managed.length&&!affiliated.length&&!deposits.length&&!ownedFund&&!pending.length&&!row?.fundPartnerRelations?.length)capital.append(node('p','尚无可关联到具体基金的出资披露。','iw-muted'));
    const top=groups(events,e=>e[5]||'待归类').sort((a,b)=>b[1].length-a[1].length);
    const scope=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'');
    const scoped=events.filter(e=>sectorFilter.matches(scope,e[5],e[6],e[8]||[])&&(!params.get('stage')||e[3]===params.get('stage')));
    if(events.length){
      const toolbar=node('div','','iw-filter');
      const sel=node('select');sel.setAttribute('aria-label','赛道');sel.add(new Option('全部赛道',''));for(const [s] of top)sel.add(new Option(s,s));
      if(scope.sector&&!Array.from(sel.options).some(o=>o.value===scope.sector))sel.add(new Option(scope.sector,scope.sector));
      sel.value=scope.sector;sel.onchange=()=>location.assign(local({sector:sel.value,sub:null,fund:null}));
      toolbar.append(sel);if(scope.sub)toolbar.append(anchor(scope.sub+' ×',local({sub:null})));layout.append(toolbar);
      const scopes=groups(scoped,e=>e[5]||'待归类').sort((a,b)=>b[1].length-a[1].length);
      metrics(layout,[[uniq(scoped.map(e=>e[7])).length,'被投公司'],[scoped.length,'投资事件']]);
      const tableHead=node('div','','iw-layout-head');
      tableHead.append(node('span','细分方向 / 赛道'),node('span','公司 / 事件'),node('span','最近案例'));layout.append(tableHead);
      const directions=[];
      for(const [sector,list] of scopes){
        const by=groups(list,e=>e[6]||(e[8]||[]).map(sectorFilter.branchLabel).filter(Boolean).join('、')||'细分未列明').sort((a,b)=>b[1].length-a[1].length);
        for(const [direction,group] of by)directions.push({sector,direction,group});
      }
      directions.sort((a,b)=>Number(a.direction==='细分未列明')-Number(b.direction==='细分未列明')||b.group.length-a.group.length);
      more(layout,directions,(host,{sector,direction,group})=>{
        const entry=node('details','','iw-layout-row'),summary=node('summary');
        const col=node('span');col.append(node('b',direction),node('small',sector));summary.append(col,node('span',uniq(group.map(e=>e[7])).length+' 家 / '+group.length+' 笔'),node('span',group[0][1]));
        entry.append(summary);
        const groupKey=sector+'|'+direction;
        entry.open=Boolean(history.state?.iwDirections?.[groupKey]);
        entry.addEventListener('toggle',()=>{
          history.replaceState({...history.state,iwDirections:{...history.state?.iwDirections,[groupKey]:entry.open}},'');
          if(!entry.open||entry.childElementCount>1)return;
          more(entry,group,(h,e)=>recordLine(h,anchor(e[1],e[7]),e[3],anchor(e[2]||'事件档案',e[0])),'更多事件');
        });host.append(entry);
      },'更多细分方向');
      if(!scoped.length)layout.append(node('p','该范围暂无收录的投资事件。'),anchor('查看全部布局',local({sector:null,sub:null,stage:null})));
      const current=node('details','','iw-extra');current.append(node('summary','按公司当前业务分类查看'));layout.append(current);
      current.ontoggle=async()=>{if(!current.open||current.childElementCount>1)return;
        try{const names=new Map(scoped.map(e=>[e[7],e[1]]));const classes=(await load('portfolio-class-'+id.slice(0,2)))[id]||{};
          const grouped=groups(Object.entries(classes).filter(([href])=>names.has(href)),e=>e[1][0]||'待归类').sort((a,b)=>b[1].length-a[1].length);
          for(const [label,entities] of grouped){const subgroup=node('details');subgroup.append(node('summary',label+' · '+entities.length+' 家'));
            subgroup.ontoggle=()=>{if(subgroup.open&&subgroup.childElementCount===1)more(subgroup,entities,(h,[href,category])=>recordLine(h,anchor(names.get(href),href),category[1],''),'更多公司');};current.append(subgroup);}
          if(!grouped.length)current.append(node('p','该范围缺少当前业务分类。'));
        }catch{current.append(node('p','公司分类读取失败，请刷新。'));}};
    }else if(deposits.length||managed.length||affiliated.length){
      metrics(layout,[[deposits.length||relatedFunds.length,deposits.length?'已披露出资基金':'已关联基金'],[deposits.length?uniq(deposits.map(v=>v.managerId)).length:relatedFunds.length,deposits.length?'已识别管理主体':'可查基金档案']]);
      const allocations=groups(deposits,v=>v.managerName||'管理人待核').sort((a,b)=>b[1].length-a[1].length);
      if(allocations.length)more(layout,allocations,(h,[label,vs])=>recordLine(h,node('b',label),vs[0].fundName,vs.length+' 只基金'),'更多配置',3);
      else managedRows(layout,relatedFunds.slice(0,3));
    }else layout.remove();
    const observations=[...scoped.map(e=>({date:e[2],name:e[1],label:'企业投资 · '+(e[3]||'轮次未披露'),href:e[0]})),
      ...deposits.map(v=>({date:v.source.date,name:v.fundName,label:'出资披露',fund:v.fundId,lp:v.lpId,href:v.partner.source||v.source.url})),
      ...relatedFunds.map(f=>({date:f.date,name:f.name,label:'基金披露',fund:f.id,href:f.source}))].sort((a,b)=>dayCompare(a.date,b.date));
    if(observations.length)more(recent,observations,(h,e)=>recordLine(h,e.fund?fundLink(e.name,e.fund,e.lp):anchor(e.name,e.href),e.label,e.date||'日期待核'),'更早记录');
    else recent.remove();
    const findings=[];
    if(top.length){const [s,c]=top[0];findings.push([s+'有 '+uniq(c.map(e=>e[7])).length+' 家被投公司、'+c.length+' 笔投资，是收录事件最多的方向。',c[0][1]+' · '+c[0][2],c[0][0]]);}
    if(deposits.length){const v=deposits[0];findings.push(['最近一份出资披露涉及'+v.fundName+'。',v.source.issuer||v.fundName,v.partner.source||v.source.url]);}
    const f=relatedFunds[0];if(f)findings.push([f.name+'的公开关系为“'+f.relation+'”。',f.name,f.source]);
    if(!findings.length&&row?.portfolioDisclosures?.length){const p=row.portfolioDisclosures[0];findings.push(['已披露投资案例包括'+p.name+'。',p.name,p.source]);}
    for(const [text] of findings.slice(0,3))research.append(node('p',text));
    citations(research,findings.slice(0,3).map(v=>v.slice(1)));
    if(!findings.length)research.remove();
    const dialog=node('dialog','','iw-dialog');dialog.setAttribute('aria-label','具体基金与出资关系');
    const close=button('关闭',closeDialog,'iw-dismiss');dialog.append(close);main.append(dialog);
    let sequence=0;
    function closeDialog(){
      if(history.state?.iwFund)history.back();
      else{history.replaceState(history.state,'',local({fund:null,lp:null}));syncDrawer();}
    }
    dialog.addEventListener('cancel',e=>{e.preventDefault();closeDialog();});
    dialog.addEventListener('click',e=>{if(e.target===dialog)closeDialog();});
    function syncDrawer(){
      const token=++sequence, p=new URLSearchParams(location.search),fund=p.get('fund');
      if(!ID.test(fund||'')){
        if(dialog.open){dialog.close();opener?.focus();}return;
      }
      const body=node('div','','iw-fund-body');body.append(node('p','读取基金披露…'));dialog.replaceChildren(close,body);
      if(!dialog.open)dialog.showModal();close.focus();
      const fragment=document.createDocumentFragment();
      capitalWork.renderFund(fragment,fund,{selectedLp:p.get('lp'),hostId:id,onSelect:lp=>{
        history.replaceState(history.state,'',local({lp}));}}).then(()=>{
        if(token!==sequence)return;body.replaceChildren(fragment);
        if(p.get('lp'))body.querySelector('.iw-relation:not([hidden])')?.scrollIntoView({block:'nearest'});
      }).catch(()=>{if(token===sequence)body.replaceChildren(node('p','该基金披露暂时无法读取。'),button('重试',syncDrawer));});
    }
    window.addEventListener('popstate',syncDrawer);syncDrawer();
    if(!params.has('fund')&&(params.get('view')==='capital'||scope.sub||scope.sector))requestAnimationFrame(()=>{
      const target=params.get('view')==='capital'?(params.get('role')==='partner'?document.getElementById('partner-relations')||capital:params.get('role')==='lp'?document.getElementById('outbound')||capital:capital):layout;
      target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});
    });
  }
  return {open};
})();
