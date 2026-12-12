const capitalWork = (() => {
  'use strict';
  const main = document.querySelector('#capital-work');
  const query = new URLSearchParams(location.search);

  const element = (tag, text='', cls='') => {
    const node = document.createElement(tag);
    node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  function link(text, href) {
    const anchor = element('a', text);
    if (/^https:\/\//i.test(href)) {
      anchor.href = href; anchor.target = '_blank'; anchor.rel = 'noopener noreferrer';
    } else if (/^[a-z-]+\.html(?:[?#]|$)/.test(href)) {
      const target = new URL(href,location.href);
      for (const key of ['project','from','candidate']) if (query.has(key) && !target.searchParams.has(key)) target.searchParams.set(key,query.get(key));
      anchor.href = target.href;
    }
    return anchor;
  }
  const route = (kind,id) => 'capital.html?'+new URLSearchParams({kind,id});
  const yuan = n => '人民币 '+n.toLocaleString('zh-CN')+' 元';
  const usd = n => n.toLocaleString('zh-CN')+' 美元';
  function source(s) {
    return link([s.issuer||'披露原件',s.date,s.pages?'第 '+s.pages+' 页':''].filter(Boolean).join(' · ')+' ↗',s.url);
  }
  function section(parent,title) {
    const block = element('section');block.append(element('h2',title));parent.append(block);return block;
  }
  async function load(file) {
    const result = await fetch('records/'+file+'.json');
    if (!result.ok) throw Error('资料分片读取失败');
    return result.json();
  }
  const row = (parent,...cells) => {
    const line = element('div','','cap-row');
    for (const cell of cells) line.append(typeof cell==='string'?element('span',cell):cell);
    parent.append(line);
  };
  function contribution(p,basis) {
    const amounts = [];
    if (Number.isFinite(p.disclosedContributionCny)) {
      const label = /未区分/.test(basis)?'披露出资（口径待核）':/拟/.test(basis)?'拟出资':/认缴|承诺/.test(basis)?'认缴':/实缴/.test(basis)&&!/未区分/.test(basis)?'实缴':'披露出资';
      amounts.push(label+' '+yuan(p.disclosedContributionCny));
    }
    if (Number.isFinite(p.disclosedCommitmentUsd)) {
      amounts.push((p.signedOn?p.signedOn+' 认缴 ':'承诺 ')+usd(p.disclosedCommitmentUsd));
      if(p.commitmentReview)amounts.push(p.commitmentReview.date+' 复核 · '+(p.paidUsd==null?'实际缴付未披露':'实缴 '+usd(p.paidUsd)));
    }
    return amounts.join(' / ')||'认缴或实缴金额待披露';
  }
  function registeredInterest(interest) {
    const evidence=element('div','','cap-meta');
    if (!interest) return evidence;
    evidence.append(link('登记出资比例 '+interest.percent+'% · '+interest.observedOn+' ↗',interest.source));
    if (interest.region) evidence.append(' · ',link('登记地 '+interest.region+' ↗',interest.regionSource));
    if (interest.stateCapital) evidence.append(' · ',link(interest.stateCapital+' ↗',interest.stateCapitalSource));
    return evidence;
  }
  function partnerIdentity(identity) {
    const evidence=element('div','','cap-meta');
    const links=[
      [identity.region && '登记地 '+identity.region,identity.regionSource],
      [identity.stateCapital,identity.stateCapitalSource],
      [identity.affiliation,identity.affiliationSource],
    ].filter(([label,href])=>label&&href);
    links.forEach(([label,href],index)=>{
      if(index)evidence.append(' · ');
      evidence.append(link(label+' ↗',href));
    });
    return evidence;
  }
  function participation(parent,p,version,anchor) {
    const description = element('div',contribution(p,version.basis||version.capitalBasis));
    if (p.disclosedPercent!=null) description.append(element('small',' · '+p.disclosedPercent+'%'));
    const evidence=element('div');
    evidence.append(link('出资依据 ↗',p.source||version.source.url));
    if(p.commitmentReview)evidence.append(link(p.commitmentReview.date+' 季报复核 ↗',p.commitmentReview.url));
    const paid=p.disclosedPaidCny??p.paidCny;
    if (Number.isFinite(paid)) {
      evidence.append(element('p',(p.paidBasis||'披露实缴')+' '+yuan(paid)+' · '+(p.paidKnownBy||version.source.date)),link('实缴依据 ↗',p.paidEvidence||p.source||version.source.url));
    }
    if(p.registeredInterest)description.append(registeredInterest(p.registeredInterest));
    if(p.partnerIdentity)description.append(partnerIdentity(p.partnerIdentity));
    row(parent,anchor,description,evidence);
  }
  function showTerms(parent,terms) {
    const block=section(parent,'返投条款');
    if (!terms.length) {block.append(element('p','收录的披露中尚无核实到本基金及具体出资关系的返投条款。'));return;}
    for (const term of terms) {
      block.append(element('h3',term.territory+' · '+term.multiple+' 倍'),element('p',term.obligor+'在'+term.validDuring+'，'+term.activity+'，最低金额按'+term.basis+'的 '+term.multiple+' 倍计算。'));
      row(block,element('span',term.lpName),term.version,link('协议来源 ↗',term.source));
      block.append(element('p','认定主体、已核实例外与履行进度：'+[term.authority,term.exceptions,term.progress].map(x=>x||'未披露').join(' / '),'cap-meta'));
    }
  }
  const statFields={
    paidInCny:'实缴规模',fundedCny:'已募集',investedCny:'已投',targetCny:'目标规模',subscribedCny:'认缴',committedCny:'承诺',
    registeredCapitalCny:'注册资本',reportedContributionCny:'披露出资额',
    plannedFirstPaidCny:'拟首期实缴',grossAssetsUsd:'总资产',minimumCommitmentUsd:'最低认缴',offeredUsd:'发售总额',
    soldUsd:'已售',offeringRemainingUsd:'尚未售出',minimumAcceptedUsd:'已接受最低额'
  };
  const yen = amount => amount.toLocaleString('zh-CN')+' 日元';
  function fundSize(version) {
    if(Number.isFinite(version.sizeCny)) return yuan(version.sizeCny);
    if(Number.isFinite(version.sizeUsd)) return usd(version.sizeUsd);
    if(Number.isFinite(version.sizeJpy)) return yen(version.sizeJpy);
    return '金额未披露';
  }
  function fundVersion(parent,v,selectPartner) {
    const block=section(parent,'募集与投资证据');
    block.classList.add('cap-evidence');
    row(block,v.capitalBasis||'规模口径待核',fundSize(v),source(v.source));
    for (const s of v.publishedStatistics||[]) {
      if (s.firstSaleOn) row(block,'首次销售',s.firstSaleOn,link('申报原件 ↗',s.source));
      if (s.scope) row(block,'披露事项',s.scope,link(s.asOf+' ↗',s.source));
      for (const [key,label] of Object.entries(statFields)) {
        if (Number.isFinite(s[key])) row(block,key==='fundedCny'?s.fundedBasis||label:label,key.endsWith('Usd')?usd(s[key]):yuan(s[key]),link((s.asOf||'日期待核')+' ↗',s.source));
      }
      for(const [key,label] of [['initialCapitalJpy','启动披露出资'],['targetJpy','目标规模']]){
        if(Number.isFinite(s[key])) row(block,label,yen(s[key]),link(s.asOf+' ↗',s.source));
      }
    }
    const e=v.source;
    for (const [label,value] of [['基金备案号',e.filingCode||e.fundRegistration||e.registrationCode],['基金备案日期',e.fundFilingDate||e.filingDate],['基金成立日期',e.fundFormationDate||e.fundEstablishedDate],['披露的登记状态',e.registeredOperatingStatus]]){
      if(typeof value==='string' && value) row(block,label,value,link('披露依据 ↗',typeof e.registrationSource==='string' && e.registrationSource.startsWith('https://')?e.registrationSource:e.fundAssociationUrl||e.url));
    }
    for (const p of e.generalPartners||[]) {
      const name=typeof p==='string'?p:p.name;
      if (!name) continue;
      const holder=p.existingInstitution?link(name,'institution.html?id='+p.existingInstitution):element('span',name);
      const amounts=element('div');
      if (Number.isFinite(p.disclosedContributionCny)) amounts.append(element('span',contribution(p,v.capitalBasis)));
      if (p.disclosedPercent!=null) amounts.append(element('small',' · '+p.disclosedPercent+'%'));
      const value=element('div');
      value.append(holder,amounts);
      row(block,p.role||'普通合伙人',value,p.source?link('关系来源 ↗',p.source):source(e));
    }
    for (const rel of e.entityRelationships||[]) row(block,rel.name,rel.role+' · '+rel.relatedName,link('关系来源 ↗',rel.source));
    for (const allocation of v.reviewedInvestments||[]) {
      const value=Number.isFinite(allocation.amountFen)?yuan(allocation.amountFen/100):Number.isFinite(allocation.amountUsdCents)?usd(allocation.amountUsdCents/100):'金额未披露';
      row(block,link('企业投资事件', 'deal.html?id='+allocation.eventId),allocation.basis+' · '+value,link('金额依据 ↗',allocation.source));
    }
    const balance=v.reportedBalance;
    if (balance) row(block,'可用于新投资的额度',yuan(balance.amountCny),link(balance.asOf+' ↗',balance.source));
    else if(!window.capitalCash)block.append(element('p','可用于新投资的额度未披露。','cap-meta'));
    const registeredGps=(e.generalPartners||[]).filter(p=>p.registeredInterest);
    if(registeredGps.length){
      const gpBlock=section(parent,'执行事务合伙人');
      for(const p of registeredGps)row(gpBlock,link(p.name,'institution.html?id='+p.existingInstitution),registeredInterest(p.registeredInterest));
    }
    const hasPending=v.partners.some(p=>p.role==='合伙人类别待核');
    if(!selectPartner&&!v.partners.length)return;
    const partners=section(parent,hasPending?'已披露的合伙人':'已披露的有限合伙人');
    if(e.lpScope||selectPartner)partners.append(element('p',e.lpScope||'仅列本次来源中可对应的出资关系。','cap-meta'));
    if(!selectPartner)parent.insertBefore(partners,block);
    for (const p of v.partners) {
      const identity=element('div');
      if(selectPartner){
        const button=element('button',p.name,'iw-inline');button.type='button';button.dataset.lp=p.id;
        button.onclick=()=>selectPartner(p,v,button);identity.append(button);
      }else{
        identity.append(link(p.name,'institution.html?id='+(p.existingInstitution||p.id)+'&view=capital&role=lp'));
      }
      if(hasPending)identity.append(element('small',' · '+(p.role||'有限合伙人')));
      participation(partners,p,v,identity);
    }
    if (!v.partners.length) partners.append(element('p','本次披露未列具名 LP。'));
  }
  async function projectAction(parent,record,v,id) {
    const projects=await faStore.listProjects();
    if (!projects.length) {parent.append(link('新建融资项目','projects.html?new=1'));return;}
    const select=element('select'); select.setAttribute('aria-label','选择融资项目');
    for (const p of projects) select.add(new Option(p.title,p.id));
    if (projects.some(p=>p.id===query.get('project'))) select.value=query.get('project');
    const save=element('button','将基金加入项目'),reason=element('input'),status=element('span');
    reason.setAttribute('aria-label','入选理由');reason.placeholder='补充入选理由（可选）';status.setAttribute('role','status');
    parent.append(select,reason,save,status);
    save.onclick=async()=>{
      save.disabled=true;
      try {
        const p=await faStore.getProject(select.value);
        const result=await faStore.saveCandidate(p.id,{entityType:'fund',entityId:id,name:record.name,
          funds:[{id,name:record.name,source:v.source.url}],systemReason:'由具体基金的公开出资档案加入。',userReason:reason.value,
          concerns:'当前接洽意愿、可投余额及本项目适用条件待确认。',status:'待联系',selection:{sector:p.sector,sub:p.sub,stage:p.stage,ticket:p.ticket,region:p.region,keyword:p.keywords,
            ticketPriority:p.ticketPriority||'',regionPriority:p.regionPriority||'',projectConditionFields:['sector','sub','stage','ticket','region','keyword','ticketPriority','regionPriority'],source:'基金档案',evidenceAsOf:v.source.date,termVersions:record.terms.map(t=>t.version)}},p.revision);
        status.replaceChildren(link(result.removedAt?'已移出，查看项目记录':'已存入项目清单','projects.html?project='+p.id+'&tab=saved#candidate-'+id));
      }catch(error){status.textContent=error.message||'保存失败，请重试。';}finally{save.disabled=false;}
    };
  }
  async function redirectLegacy(){
    const id=query.get('id'),kind=query.get('kind');
    if(!/^[a-f0-9]{24}$/.test(id)||!['manager','fund','lp'].includes(kind))throw Error('旧链接缺少有效的资金主体。');
    const target=new URL('institution.html',location.href);
    target.search=location.search;target.searchParams.delete('kind');target.searchParams.set('view','capital');
    if(kind==='lp'){
      const canonical=(await load('institution-roles-'+id.slice(0,2)))[id]?.redirect||id;
      target.searchParams.set('id',canonical);target.searchParams.set('role','lp');
    }
    if(kind==='fund'){
      let record;
      try{record=(await load('capital-fund-'+id.slice(0,2)))[id];}catch(err){
        if(!(await load('institution-'+id.slice(0,2)))[id])throw err;
      }
      if(record){
        const manager=record.versions.at(-1).managerId||id;
        target.searchParams.set('id',manager);target.searchParams.set('fund',id);
      }
    }
    target.hash=location.hash;location.replace(target);
  }
  async function renderFund(parent,id,{selectedLp,onSelect,hostId,inline=false}){
    const record=(await load('capital-fund-'+id.slice(0,2)))[id];
    if(!record)throw Error('本版没有这只基金的披露。');
    const v=record.versions.at(-1);
    const header=element('div','','iw-fund-head');
    if(!inline)header.append(element('small','具体基金'),element('h2',record.name),element('p',[
      v.capitalBasis,fundSize(v),v.source.date].filter(Boolean).join(' · ')));
    if(!inline)parent.append(header);
    const tools=element('div','','cap-actions');
    if(typeof watchWork!=='undefined')tools.append(watchWork.button({type:'fund',id,name:record.name,href:route('fund',id)}));
    if(!inline)tools.append(source(v.source));parent.append(tools);
    const t=record.terms.at(-1);if(t&&[t.strategy,t.investmentPeriod,t.stage].some(Boolean))parent.append(element('p',[t.strategy,t.investmentPeriod,t.stage].filter(Boolean).join(' · ')));
    const facts=record.statusFacts||[];
    if(facts.length){
      const history=element('details');history.append(element('summary','状态与披露时间线'));
      for(const f of facts){
        const line=element('p');line.append(link(f.date+' · '+f.label,f.originalSource||f.source));
        if(f.paymentTerms)line.append(' · '+f.paymentTerms);
        if(f.asOf!==f.date)line.append('　',link(f.asOf+' 再次披露',f.source));
        history.append(line);
      }
      const current=facts[0];
      if(!inline)parent.append(element('p',[current.label,current.paidStatus].filter(Boolean).join(' · ')));
      parent.append(history);
    }
    const cash=element('div');if(!inline)cash.id='fund-cash';parent.append(cash);
    if(window.capitalCash)await capitalCash.mount(cash,{kind:'fund',id,name:record.name,record,compact:inline}).catch(()=>{cash.append(element('small','资金资料暂时无法读取。'));});
    const focus=element('section','','iw-relation');focus.hidden=true;focus.tabIndex=-1;
    parent.append(focus);
    function show(p,version,button,move=true){
      focus.hidden=false;focus.replaceChildren(element('small',p.role==='合伙人类别待核'?'合伙人类别待核':'本基金出资关系'),element('h3',p.name));
      const who=p.existingInstitution||p.id;
      const pieces=[contribution(p,version.capitalBasis),p.disclosedPercent!=null?'占比 '+p.disclosedPercent+'%':'',p.signedOn?'签署 '+p.signedOn:''].filter(Boolean);
      focus.append(element('p',pieces.join(' · ')),link('出资依据 ↗',p.source||version.source.url),'　',link('查看机构档案','institution.html?id='+who+'&view=capital&role='+(p.role==='合伙人类别待核'?'partner':'lp')));
      if(p.registeredInterest)focus.append(registeredInterest(p.registeredInterest));
      if(p.partnerIdentity)focus.append(partnerIdentity(p.partnerIdentity));
      for(const term of record.terms.filter(x=>x.lpId===p.id))showTerms(focus,[term]);
      if(move){onSelect(p.id,button);focus.focus();focus.scrollIntoView({block:'nearest'});}
    }
    const body=element('div');parent.append(body);
    fundVersion(body,v,inline?null:show);
    if(record.terms.length)showTerms(body,record.terms);
    if(record.versions.length>1){
      const history=element('details');history.append(element('summary','较早披露 · '+(record.versions.length-1)+' 份'));
      for(const previous of record.versions.slice(0,-1).reverse())fundVersion(history,previous,inline?null:show);
      body.append(history);
    }
    if(selectedLp){
      for(const ver of [...record.versions].reverse()){
        const p=ver.partners.find(x=>x.id===selectedLp||x.existingInstitution===selectedLp);
        if(p){show(p,ver,null,false);break;}
      }
    }
    const project=element('details');project.append(element('summary','关联融资项目'));body.append(project);
    let initialized=false;
    project.ontoggle=async()=>{if(!project.open||initialized)return;initialized=true;
      try{await projectAction(project,record,v,id);}catch{project.append(element('p','本机项目暂时无法读取。'));}};
  }
  if(main)redirectLegacy().catch(error=>{
    main.replaceChildren(element('h1','资金链接暂时无法打开'),element('p',error.message),link('返回今日','index.html'));
    const retry=element('button','重试');retry.onclick=()=>location.reload();main.append(retry);
  });
  return {renderFund,contribution,registeredInterest,partnerIdentity,source,yuan,usd,yen};
})();
