const institutionWork = (() => {
  'use strict';
  const ID=/^[a-f0-9]{24}$/;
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
  function activity(host,scope){
    const {scoped,all,end}=scope;
    const box=node('details','','iw-activity');
    box.append(node('summary','投资偏好与共同投资'));
    host.append(box);
    box.ontoggle=()=>{
      if(!box.open||box.childElementCount>1)return;
      const day=/^\d{4}-\d{2}-\d{2}$/;
      const cutoff=new Date(end+'T00:00:00Z');
      cutoff.setUTCFullYear(cutoff.getUTCFullYear()-1);
      const boundary=cutoff.toISOString().slice(0,10);
      const dated=all.filter(e=>day.test(e.date)&&e.date<=end);
      box.append(node('h3','主体全部记录 · 截至 '+end));
      for(const [label,items] of [['近12个月',dated.filter(e=>e.date>boundary)],['此前',dated.filter(e=>e.date<=boundary)]]){
        const top=key=>groups(items.filter(e=>e[key]&&!/待归类|未披露/.test(e[key])),e=>e[key])
          .sort((a,b)=>b[1].length-a[1].length).slice(0,3).map(([name,list])=>name+' '+list.length+' 笔').join('、');
        box.append(node('p',[label+' '+items.length+' 笔',top('root'),top('stage')].filter(Boolean).join('　')));
      }
      box.append(node('small','仅统计有完整日期的具名融资披露。重复参与按本站已收录的更早披露判断。'));
      const earlier=new Map();
      for(const e of dated)if(!earlier.has(e.companyId)||earlier.get(e.companyId)>e.date)earlier.set(e.companyId,e.date);
      const repeats=scoped.filter(e=>day.test(e.date)&&earlier.get(e.companyId)<e.date);
      const first=scoped.filter(e=>earlier.get(e.companyId)===e.date);
      box.append(node('h3','筛选范围 · 首次披露 '+first.length+' 笔 · 再次参与 '+repeats.length+' 笔'));
      const panel=node('div','正在读取共同投资…','iw-co-investors');
      box.append(panel);
      async function showPeers(){
        const index=await institutionPortfolio.peersFor(scope);
        panel.replaceChildren();
        const peers=new Map();
        for(const e of scoped)for(const [name,href] of index[e.eventHref]||[]){
          if(globalThis.isInvestorRole?.(name)||institutionPortfolio.keyOf(href)===scope.legalId)continue;
          if(!peers.has(href))peers.set(href,{name,href,events:new Map()});
          peers.get(href).events.set(e.id,e);
        }
        const ranked=[...peers.values()].sort((a,b)=>b.events.size-a.events.size);
        if(!ranked.length)panel.append(node('p','当前范围没有可列出的具名共同投资方。'));
        else more(panel,ranked,(list,p)=>{
          const group=node('div');group.append(anchor(p.name,p.href),node('span','　共同参与 '+p.events.size+' 笔　'));
          more(group,[...p.events.values()],(target,e)=>target.append(anchor(e.name,e.href),' · ',anchor(e.date||'事件详情',e.eventHref)),'展开其余项目',3);
          list.append(group);
        },'更多共同投资方',5);
      }
      const retry=()=>showPeers().catch(()=>panel.replaceChildren(button('共同投资暂不可用，重试',retry)));
      retry();
    };
  }
  function local(params){
    const url=new URL(location.href);if(Object.keys(params).some(key=>['mode','sector','time','vehicle','classification','stage'].includes(key))){url.searchParams.delete('selected');url.searchParams.delete('cell');}for(const [key,value] of Object.entries(params))if(value)url.searchParams.set(key,value);else url.searchParams.delete(key);url.hash='';return url.pathname.split('/').pop()+url.search;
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
    const legacyTarget=location.hash.slice(1);
    const capitalPage=params.get('view')==='capital'||['capital','outbound','partner-relations'].includes(legacyTarget);
    const layoutPage=params.get('mode')==='company'||params.has('selected')||['layout','disclosed-investments','disclosed-holdings','disclosed-portfolio'].includes(legacyTarget);
    const page=capitalPage?'capital':layoutPage?'company':'event';
    params.set('mode',page==='company'?'company':'event');
    const opened=await globalThis.guanshiOpening;
    const [archiveRead,rolesRead,signalsRead]=await Promise.allSettled(opened?.id===id
      ? [opened.row,opened.roles,opened.facts].map(value=>({[id]:value}))
      : [load('institution-'+id.slice(0,2)),load('institution-roles-'+id.slice(0,2)),load('investor-facts-'+id.slice(0,2))]);
    const missing=[];
    if(archiveRead.status==='rejected')missing.push('投资记录');
    if(rolesRead.status==='rejected')missing.push('基金关系');
    const row=archiveRead.value?.[id], roles=rolesRead.value?.[id]||{};
    const redirect=row?.redirect||roles.redirect;
    if(redirect&&redirect!==id&&ID.test(redirect)){location.replace(local({id:redirect}));return;}
    if(!row&&!roles.name)throw Error('当前发布中未收录这个机构。');
    const name=row?.name||roles.name;
    if(globalThis.isInvestorRole?.(name)){
      document.title='参与方称谓 · 观势';
      main.classList.add('iw-shell');
      main.replaceChildren(node('h1',name),node('p','这是融资披露中的参与方称谓，各公司的记录不能合并为一家投资机构。'),
        anchor('查看含此称谓的融资披露','search.html?investor='+encodeURIComponent(name)),node('p',''),anchor('返回机构库','institutions.html'));
      return;
    }
    const managed=roles.managed||[], affiliated=roles.related||[], lpKeys=roles.lpKeys||[];
    const [scope,lpReads]=await Promise.all([
      institutionPortfolio.scope(id,row,roles,params,opened?.id===id?opened.projection:null),
      Promise.allSettled(lpKeys.map(async key=>(await load('capital-lp-'+key.slice(0,2)))[key]))
    ]);
    const lpRecords=lpReads.map(result=>result.value);
    if(lpReads.some(result=>result.status==='rejected'))missing.push('出资披露');
    const permissions=lpRecords.flatMap((r,i)=>(r?.versions||[]).map(v=>({...v,lpId:lpKeys[i]}))).sort((a,b)=>dayCompare(a.source.date,b.source.date));
    const deposits=groups(permissions,v=>v.fundId).map(([,versions])=>versions[0]);

    const events=scope.all,scoped=scope.scoped;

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
    if(managed.length)roleLabels.push('基金管理');if(deposits.length)roleLabels.push('基金出资');if(affiliated.length&&!managed.length)roleLabels.push('关联基金');if(ownedFund)roleLabels.push('基金主体');
    const facts=signalsRead.value?.[id],tags=facts?.tags||[];
    if(facts?.policy)roleLabels.push(facts.policy);
    if(!ownedFund&&facts?.vehicle)roleLabels.push(facts.vehicle);
    if(tags.includes('state'))roleLabels.push('国资');
    if(tags.includes('industrial'))roleLabels.push('产投');
    if(tags.includes('vc')&&!roleLabels.length)roleLabels.push('创投与股权投资机构');
    if(!roleLabels.length){
      const type=({0:'创投与股权投资机构',2:'政府与引导基金',3:'金融机构及投资平台',4:'待识别主体'})[facts?.kind]||row?.directoryType;
      if(type&&type!=='待识别主体')roleLabels.push(type);
    }
    if(facts?.sources.some(([label,url])=>!url&&label.includes('标识')))roleLabels.push('含名称线索');
    if(tags.includes('rmb'))roleLabels.push(tags.includes('usd')?'双币基金':'人民币基金');
    else if(tags.includes('usd'))roleLabels.push('美元基金');
    if(facts?.placements)roleLabels.push('含定增 '+facts.placements+' 笔'+(events.length>=facts.placements?' · 不含定增 '+(events.length-facts.placements).toLocaleString('zh-CN')+' 笔':''));
    identity.append(node('h1',name),node('p',[...roleLabels,events.length?'最近投资披露 '+events[0].date:''].filter(Boolean).join('　·　')));
    if(facts){
      const [r,y,u]=facts.counts;
      const summary=[r+y?'人民币 '+(r+y)+' 笔':'',u?'美元 '+u+' 笔':''].filter(Boolean);
      const paymentCount=Object.keys(facts.payments).length;
      const info=node('details','','iw-sources iw-currency');
      info.append(node('summary',summary.length?'参投案例　'+summary.join('　'):facts.placements?'参投明细':'分类依据'));
      if(facts.placements)info.append(anchor('单独核对定增记录','institutions.html?sample=placed&q='+encodeURIComponent(name)+'&proof='+id));
      if(y)info.append(node('p','其中 '+y+' 笔按境内披露的「元」推定为人民币。'));
      if(summary.length)info.append(node('p','案例币种按整轮融资金额统计，不能据此推断该机构的出资或基金币种。'));
      for(const [caption,url] of facts.sources){
        const item=node('div');item.append(url?anchor(caption+' ↗',url):node('span',caption));info.append(item);
      }
      const query=encodeURIComponent(name);
      if(summary.length)info.append(anchor('核对参投案例','institutions.html?basis=case&q='+query+'&proof='+id));
      if(paymentCount)info.append(anchor('　单家出资 '+paymentCount+' 笔','institutions.html?basis=paid&q='+query+'&proof='+id));
      identity.append(info);
    }
    title.append(identity,actions);main.append(title);
    globalThis.researchUpdates?.show(title,'institution',id);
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
    if(extra.childElementCount>1){
      const menu=node('div','','iw-menu');
      menu.append(...Array.from(extra.children).slice(1));
      extra.append(menu);actions.append(extra);
      extra.addEventListener('keydown',event=>{
        if(event.key==='Escape'&&extra.open){
          extra.open=false;extra.firstElementChild.focus();
        }
      });
      document.addEventListener('click',event=>{
        if(extra.open&&!extra.contains(event.target))extra.open=false;
      });
      extra.addEventListener('focusout',event=>{
        if(event.relatedTarget&&!extra.contains(event.relatedTarget))extra.open=false;
      });
    }
    const dialog=node('dialog','','iw-dialog');dialog.setAttribute('aria-label','具体基金与出资关系');
    const close=button('关闭',closeDialog,'iw-dismiss');dialog.append(close);main.append(dialog);
    let sequence=0;
    const sections=node('nav','','iw-section-links');sections.setAttribute('aria-label','机构页面');
    for(const [key,label] of [['event','投资事件'],['capital','基金与 LP'],['company','投资布局']]){
      const link=anchor(label,local({mode:key==='capital'?null:key,view:key==='capital'?'capital':null,
        showEvent:null,companyEvents:null,fund:null,lp:null,role:null,selected:null,cell:null}));
      if(key===page)link.setAttribute('aria-current','page');
      sections.append(link);
    }
    const grid=node('div','','iw-grid research-grid iw-page');main.append(sections,grid);
    const panel=card(grid,sections.querySelector('[aria-current]').textContent,page==='capital'?'capital':'layout');
    if(page==='capital'){
      const capital=panel;
      const relatedFunds=[...managed,...affiliated];
      const shown=new Map();
      function inlineFund(host,fundId,label,relation=''){
        if(shown.has(fundId)){
          const a=node('a',label);a.href='#'+shown.get(fundId);recordLine(host,a,relation);return;
        }
        const article=node('article','','iw-inline-fund');article.id='fund-'+fundId;
        shown.set(fundId,article.id);article.append(node('h4',label));
        if(relation)article.append(node('p',relation,'cap-meta'));
        const body=node('div');article.append(body);host.append(article);
        const loadDetail=()=>{body.textContent='正在读取基金披露…';
          const content=document.createDocumentFragment();
          capitalWork.renderFund(content,fundId,{inline:true}).then(()=>body.replaceChildren(content))
            .catch(()=>body.replaceChildren(node('span','基金披露暂时无法读取。'),button('重试',loadDetail)));
        };
        loadDetail();
      }
      function managedRows(owner,items){
        more(owner,[...items].sort((a,b)=>dayCompare(a.date,b.date)),(host,f)=>inlineFund(host,f.id,f.name,f.relation),'更多基金',4);
      }
      if(ownedFund&&!relatedFunds.some(f=>f.id===ownedFund))inlineFund(capital,ownedFund,name);
      if(managed.length){capital.append(node('h3','管理的基金'));managedRows(capital,managed);}
      if(affiliated.length){capital.append(node('h3','关联基金与投资主体'));managedRows(capital,affiliated);}
      if(deposits.length){
        const out=node('div');out.id='outbound';out.tabIndex=-1;out.append(node('h3','出资的基金'));capital.append(out);
        more(out,deposits,(host,v)=>inlineFund(host,v.fundId,v.fundName,[v.managerName,capitalWork.contribution(v.partner,v.basis)].filter(Boolean).join(' · ')),'更多出资',3);
      }
      const pending=roles.pending||[];
      if(pending.length||row?.fundPartnerRelations?.length){
        const pendingSection=node('div');pendingSection.id='partner-relations';pendingSection.tabIndex=-1;
        pendingSection.append(node('h3','合伙人类别待核'));capital.append(pendingSection);
        const listed=new Set(pending.map(v=>v.fundId));
        const retained=(row?.fundPartnerRelations||[]).filter(v=>!listed.has(v.fundId)).map(v=>({
          fundId:v.fundId,fundName:v.fundName,date:v.source.date,partner:{id,disclosedContributionCny:v.disclosedCommitmentCny},basis:'认缴'}));
        more(pendingSection,[...pending,...retained],(host,v)=>inlineFund(host,v.fundId,v.fundName,[v.date,capitalWork.contribution(v.partner,v.basis)].join(' · ')),'更多待核关系');
      }
      const cash=node('div');cash.id='institution-cash';capital.append(cash);
      if(window.capitalCash)await capitalCash.mount(cash,{kind:'institution',id,name,compact:true,record:lpRecords[0]||row}).catch(()=>{cash.append(node('small','资金资料暂时无法读取。'));});
      if(!managed.length&&!affiliated.length&&!deposits.length&&!ownedFund&&!pending.length&&!row?.fundPartnerRelations?.length)capital.append(node('p','尚无可关联到具体基金的出资披露。','iw-muted'));
    }else{
      const layout=panel;layout.classList.add('iw-layout-wide');
      const origin=events.find(e=>e.id===params.get('via'));
      if(origin)layout.append(anchor('返回 '+origin.name+' · '+(origin.stage||'融资披露'),origin.eventHref,'flow-origin'));
      institutionPortfolio.filters(layout,scope,local);
      if(scope.requested.sector||scope.requested.sub||scope.stage||scope.start||params.has('end')||params.has('time')){
        const bar=node('div','','flow-scope');
        const subset=[scope.requested.sector,scope.requested.sub,scope.stage,scope.start,params.has('end')&&scope.end].filter(Boolean);
        bar.append(node('span',subset.join(' · ')+'　筛选后 '+scoped.length+' 笔 / 全部 '+events.length+' 笔'),
          anchor('清除筛选',local({sector:null,sub:null,stage:null,start:null,end:null,time:null,selected:null,recent:null})));
        layout.append(bar);
      }
      const visible=scope.mode==='company'?institutionPortfolio.layoutRows(scope,params.get('selected')):scope.rows;
      const grouped=visible.length<scope.rows.length;
      metrics(layout,[[grouped?visible.length:uniq(scoped.map(e=>e.companyId)).length,grouped?'被投公司（同集团合列）':'被投公司'],[scoped.length,'具名参与事件']]);
      const range=scope.start?' · '+scope.start+' 至 '+scope.end:'';
      layout.append(node('p',(scope.historic?'事件发生时分类':scope.productAxis?'产品形态':'投资赛道')+(scope.legalName&&scope.legalName!==name?' · '+scope.legalName:'')+range,'iw-scope-note'));
      if(scope.requested.sub)layout.append(anchor(scope.requested.sub+' ×',local({sub:null})));
      const host=node('div','','iw-grouped');layout.append(host);
      if(scope.mode==='event' && scoped.length){
        const ledger=node('div','','iw-event-ledger');ledger.id='event-ledger';
        const header=node('div','','iw-event-head');
        for(const title of ['披露日期','被投公司','轮次','本轮融资额'])header.append(node('span',title));
        activity(host,scope);
        ledger.append(header);host.append(ledger);
        more(ledger,[...scoped].sort((a,b)=>dayCompare(a.date,b.date)),(list,event)=>{
          const line=node('article','','iw-event-row');
          const company=node('div');
          company.append(anchor(event.name,event.href),node('small',[event.root,event.direction||event.group].filter(v=>v&&!/^(待归类|待细分|未知)$/.test(v)).join(' · ')));
          line.append(anchor(event.date||'日期未披露',event.eventHref),company,anchor(event.stage||'事件详情',event.eventHref),node('span',event.total||'金额未披露'));
          list.append(line);
        },'更多投资事件',20);
      }else if(scope.rows.length){
        const rows=visible.map(r=>({...r,changes:r.events.map(e=>({date:e.date,kind:'具名参与',label:e.stage||'阶段未披露',href:e.eventHref}))}));
        industryLayout.render(host,{rows,startDate:scope.start,endDate:scope.end,mode:scope.mode,scopeKey:'institution:'+id,byRoot:!scope.requested.sector,
          sortLabel:scope.mode==='event'?'各笔具名参与事件的融资阶段':'按本主体首次已知参与阶段归列',detail:(panel,item)=>{
            if(item.members){
              panel.append(anchor('集团关系依据',item.source));
              for(const m of item.members){
                panel.append(node('h4',m.legal),anchor('查看公司档案',m.href));
                const details=node('details');
                const history=scope.all.filter(e=>e.companyId===m.id);
                details.append(node('summary','参与历史 · '+history.length+' 笔'));
                details.ontoggle=()=>{if(details.open&&details.childElementCount===1){
                  const content=node('div');details.append(content);
                  eventPanel(content,history,{ids:new Set(m.events.map(e=>e.id))},true);
                }};
                panel.append(details);
              }
              return;
            }
            const history=scope.all.filter(event=>event.companyId===item.id);
            const first=scope.rows.find(row=>row.id===item.id);
            panel.append(node('p','首次已知参与　'+(first?.firstDate||'日期待核')+' · '+(first?.stage||'轮次未披露')),
              anchor('查看公司档案',item.href));
            const origin=history.filter(e=>first?.firstDate&&e.date===first.firstDate);
            for(const e of origin)panel.append(anchor('参与事件与来源 · '+e.date,e.eventHref));
            const list=node('details');list.append(node('summary','参与历史 · '+history.length+' 笔'));panel.append(list);
            list.ontoggle=()=>{if(list.open&&list.childElementCount===1){const content=node('div');list.append(content);eventPanel(content,history,item.cellEvents.length?{ids:new Set(item.cellEvents.map(e=>e.id))}:null,true);}};
          }});
        }
      if(scope.rows.length){
        const period=node('footer','','industry-period');
        period.append(node('span',scope.start?scope.start+' — '+scope.end:'截至 '+scope.end));layout.append(period);
      }else{
        const empty=scope.unsupported?'此主体没有该基金的已核实关联。':scope.missingFund?'此基金尚无可对应的企业投资档案。':'当前范围暂无具名投资事件。';
        host.append(node('p',empty,'iw-muted'),anchor('查看本机构全部记录',local({sector:null,sub:null,stage:null,time:null,vehicle:null,classification:null})));
      }
    }
    const disclosureGroups=[
      {id:'disclosed-holdings',heading:'披露的持股',entries:row?.shareholdingDisclosures,expand:'更多持股'},
      {id:'disclosed-portfolio',heading:'披露的投资案例',entries:row?.portfolioDisclosures,expand:'更多投资案例'},
    ].filter(group=>group.entries?.length);
    if(page==='company'&&disclosureGroups.length){
      const title=disclosureGroups.length===1?disclosureGroups[0].heading:'披露的持股与投资';
      const evidence=card(panel,title,'disclosed-investments');
      for(const group of disclosureGroups){
        const list=node('div');
        list.id=group.id;
        if(disclosureGroups.length>1)list.append(node('h3',group.heading));
        evidence.append(list);
        more(list,group.entries,(host,item)=>{
          const date=item.observedOn
            ? [item.asOf&&'截至 '+item.asOf,item.observedOn+' 页面核验'].filter(Boolean).join(' · ')
            : item.asOf?'截至 '+item.asOf:item.publishedOn+' 披露';
          const amount=item.reportedAmount?[item.amountBasis,item.reportedAmount,
            item.reportedCurrency==='CNY'?'元人民币':item.reportedCurrency].filter(Boolean).join(' '):'';
          const terms=[item.percent&&item.percent+'%',amount,date].filter(Boolean).join(' · ');
          recordLine(host,anchor(item.name,item.href),terms,anchor('来源',item.source));
        },group.expand);
      }
    }
    function eventPanel(body,records,cell,inline=false){
      const first=records[0];
      const visibleIds=new Set(scoped.map(e=>e.id));
      if(!first){body.replaceChildren(node('p','当前筛选范围内找不到该参与记录。'));return;}
      if(!inline)body.replaceChildren(node('small',scope.legalName+' · 具名参与'),node('h2',first.name+'的投资记录'),anchor('查看公司档案',first.href),node('p','全部具名参与 '+records.length+' 笔 · 当前筛选 '+records.filter(e=>visibleIds.has(e.id)).length+' 笔'));
      if(inline)body.append(node('p','全部具名参与 '+records.length+' 笔 · 当前筛选 '+records.filter(e=>visibleIds.has(e.id)).length+' 笔'));
      for(const event of records){
        const section=node('section');section.dataset.event=event.id;section.append(node('small',visibleIds.has(event.id)?(cell&&(cell.ids?.has(event.id)||cell.root===event.root&&cell.group===event.group&&cell.column===industryLayout.stageColumn(event.stage))?'当前单元格 · 当前筛选范围内':'当前筛选范围内'):'历史参与 · 当前筛选范围外'),node('h3',(event.stage||'轮次未披露')+' · '+(event.date||'日期未披露')));
        const money=node('p','本轮融资额　'+(event.total||'未披露'));const amount=node('p','本主体出资　读取中…');section.append(money,amount);body.append(section);
        institutionPortfolio.details(event).then(detail=>{
          if(!detail)throw Error();
          amount.textContent='本主体出资　'+institutionPortfolio.formatAllocation(detail,scope.legalId);
          const meta=node('small',[detail.dateKind,event.historicRoot,event.historicSub].filter(Boolean).join(' · '));
          section.append(meta);
          const allocation=detail.partyAllocations?.find(a=>a.institutionId===scope.legalId);
          const sources=uniq([allocation?.source,...(detail.sources||[])]);
          citations(section,sources.map(url=>{const u=new URL(url);return [u.hostname,url];}));
          section.append(anchor('完整事件档案',event.eventHref));
        }).catch(()=>{amount.textContent='本主体出资资料暂时无法读取';section.append(anchor('查看事件档案',event.eventHref));});
      }
    }
    function closeDialog(){
      if(history.state?.iwFund||history.state?.iwEvent)history.back();
      else{history.replaceState(history.state,'',local({fund:null,lp:null,companyEvents:null,showEvent:null,eventRoot:null,eventGroup:null,eventDirection:null,eventColumn:null}));syncDrawer();}
    }
    dialog.addEventListener('cancel',e=>{e.preventDefault();closeDialog();});
    dialog.addEventListener('click',e=>{if(e.target===dialog)closeDialog();});
    function syncDrawer(){
      const token=++sequence, p=new URLSearchParams(location.search),fund=p.get('fund');
      const companyId=p.get('companyEvents'),single=p.get('showEvent');
      if(ID.test(companyId||'')||ID.test(single||'')){
        const body=node('div','','iw-fund-body');dialog.replaceChildren(close,body);dialog.setAttribute('aria-label','机构参与事件');
        if(!opener&&history.state?.iwOrigin){
          const origin=history.state.iwOrigin;
          const cell=main.querySelector('.industry-matrix')?.rows[origin.row]?.cells[origin.col];
          opener=Array.from(cell?.querySelectorAll('[data-company-id]')||[]).find(b=>b.dataset.companyId===origin.id);
        }
        if(!dialog.open)dialog.showModal();close.focus();
        const company=companyId||scope.all.find(e=>e.id===single)?.companyId;
        const records=scope.all.filter(e=>e.companyId===company);
        eventPanel(body,records,p.has('eventColumn')?{root:p.get('eventRoot'),group:p.get('eventGroup'),column:p.get('eventColumn')}:null);
        if(single)body.querySelector('[data-event="'+single+'"]')?.scrollIntoView({block:'nearest'});
        return;
      }
      dialog.setAttribute('aria-label','具体基金与出资关系');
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
    if(!params.has('fund')&&params.has('role'))requestAnimationFrame(()=>{
      const target=params.get('view')==='capital'?(params.get('role')==='partner'?document.getElementById('partner-relations')||panel:params.get('role')==='lp'?document.getElementById('outbound')||panel:panel):panel;
      target.focus({preventScroll:true});target.scrollIntoView({block:'nearest'});
    });
  }
  return {open};
})();
