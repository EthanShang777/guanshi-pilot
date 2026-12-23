(async function () {
  const root = document.querySelector('#inst-app');
  const params = new URLSearchParams(location.search);
  const nonFinancing = new Set(['股权转让','介绍上市','拟增资', '股改折股', '资产作价','多轮汇总','母公司上市','架构调整','持股披露']);
  let activeProject;
  const compare = new Intl.Collator('zh-CN-u-co-pinyin', {numeric:true});
  function el(tag, text, cls) {
    const item = document.createElement(tag);
    if (text != null) item.textContent = text;
    if (cls) item.className = cls;
    return item;
  }
  function link(label, href) {
    const a = el('a', label);
    a.href = activeProject ? faNavigation.contextHref(href,activeProject) : href;
    return a;
  }
  function button(label, action) {
    const b = el('button',label);
    b.onclick = action;
    return b;
  }
  async function load(key) {
    const response = await fetch('records/'+key+'.json');
    if (!response.ok) throw Error();
    return response.json();
  }
  const profileUrl = id => 'institution.html?id='+id;
  const norm = s => s.normalize('NFKC').replace(/\s/g,'').toLowerCase();
  const groups = (items, key) => {
    const result = new Map();
    for (const item of items) {
      const value = key(item);
      if (!result.has(value)) result.set(value,[]);
      result.get(value).push(item);
    }
    return result;
  };
  function directionLookup(controls, sector, sub, names, apply) {
    const details=el('details'), input=el('input'), hints=el('datalist'), note=el('small');
    hints.id='institution-direction-hints';
    input.setAttribute('list',hints.id);input.setAttribute('aria-label','查找原始细分方向');
    input.placeholder='输入具体业务方向';note.setAttribute('role','status');
    details.append(el('summary','查找细分方向'),input,hints,note);
    controls.append(details);
    function options(){
      const word=norm(input.value);
      const pool=sector.value?names():[];
      const selected=word?pool.filter(n=>norm(n).includes(word)).slice(0,24):[];
      hints.replaceChildren(...selected.map(n=>new Option(n,n)));
      note.textContent=!sector.value?'请先选择赛道':word&&!selected.length?'本赛道无对应方向':'';
    }
    input.oninput=options;
    input.onchange=()=>{
      if(names().includes(input.value)){sectorFilter.setValue(sub,input.value);apply();}
    };
    sector.addEventListener('change',()=>{input.value='';options();});
    details.addEventListener('toggle',()=>{if(details.open)options();});
  }
  function directory({types,rows,directions,scopePaths}) {
    document.title='机构总览 · 观势';
    const search=el('input'), nav=el('nav'), letters=el('nav'), results=el('div');
    search.type='search'; search.placeholder='搜索机构惯用名、全称或别名';
    search.setAttribute('aria-label',search.placeholder);
    search.value=params.get('q')||'';
    const controls=el('div',null,'inst-filters'), sector=el('select'), sub=el('select');
    const initial=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'');
    sector.setAttribute('aria-label','行业赛道');sub.setAttribute('aria-label','细分方向');
    sector.append(new Option('全部赛道',''),...Object.keys(directions).sort(compare.compare).map(n=>new Option(n,n)));
    sectorFilter.setValue(sector,initial.sector);
    function showDirections(value=''){
      const names=[...new Set((scopePaths||[]).filter(path=>sector.value && path[0]===sector.value).flatMap(path=>(path[2]||[]).map(sectorFilter.branchLabel)).filter(Boolean))].sort(compare.compare);
      sub.disabled=!sector.value;
      sub.replaceChildren(new Option('全部方向',''),...names.map(n=>new Option(n,n)));
      sectorFilter.setValue(sub,value);
    }
    showDirections(initial.sub);
    controls.append(search,sector,sub);
    let type=Number(params.get('type')??-1), letter=params.get('letter')||'', limit=Math.max(24,Number(params.get('limit'))||24);
    rows.sort((a,b)=>compare.compare(a[0],b[0]));
    function render() {
      const query=norm(search.value), scope=sectorFilter.resolve(sector.value,sub.value);
      const target=new URL(location.href);
      for(const [key,value] of Object.entries({q:search.value.trim(),sector:scope.sector,sub:scope.sub,type:type>=0?String(type):'',letter,limit:limit>24?String(limit):''})){
        if(value)target.searchParams.set(key,value);else target.searchParams.delete(key);
      }
      history.replaceState(null,'',target);
      nav.replaceChildren(); letters.replaceChildren(); results.replaceChildren();
      ['全部类型',...types].forEach((label,i)=>{
        const b=button(label,()=>{type=i-1;letter='';limit=24;render();});
        b.setAttribute('aria-pressed',type===i-1); nav.append(b);
      });
      const matches=rows.filter(r=>(type<0||r[2]===type)&&(!query||[r[0],...r[4]].some(n=>norm(n).includes(query)))&&
        (!scope.sector&&!scope.sub||r[7].some(code=>sectorFilter.matches(scope,...scopePaths[code]))));
      const initials=[...new Set(matches.map(r=>r[3]))].sort();
      for(const l of ['',...initials]){
        const b=button(l||'全部字母',()=>{letter=l;limit=24;render();});
        b.setAttribute('aria-pressed',l===letter);letters.append(b);
      }
      let more=false;
      for(const [i,label] of types.entries()){
        const items=matches.filter(r=>r[2]===i&&(!letter||r[3]===letter));
        if(!items.length)continue;
        items.sort((a,b)=>a[3].localeCompare(b[3])||compare.compare(a[0],b[0]));
        const section=el('section',null,'inst-group');
        section.append(el('h2',label+' · '+items.length));
        for(const [initial,list] of groups(items.slice(0,limit),r=>r[3])){
          section.append(el('h3',initial));
          const grid=el('div',null,'inst-grid');
          for(const [name,id,,,,count,sectors] of list){
            const destination=new URL(profileUrl(id),location.href);
            if(scope.sector)destination.searchParams.set('sector',scope.sector);
            if(scope.sub)destination.searchParams.set('sub',scope.sub);
            const a=link(name,destination.href);
            const countLabel=(scope.sector||scope.sub?'全部融资案例 ':'')+count+' 家公司';
            a.append(el('small',[sectors,countLabel].filter(Boolean).join(' · ')));grid.append(a);
          }
          section.append(grid);
        }
        more ||= items.length>limit;
        results.append(section);
      }
      if(!results.children.length)results.append(el('p','没有匹配的机构。'));
      if(more)results.append(button('显示更多机构',()=>{limit+=48;render();}));
    }
    const update=()=>{letter='';limit=24;render();};
    search.oninput=update;sub.onchange=update;sector.onchange=()=>{showDirections();update();};
    directionLookup(controls,sector,sub,()=>directions[sector.value]||[],update);
    root.replaceChildren(el('h1','机构总览'),controls,nav,letters,results);render();
  }
  async function profile(id) {
    const shard=await load('institution-'+id.slice(0,2));
    const row=shard[id];
    if(!row)throw Error();
    if(row.redirect){
      if(!/^[0-9a-f]{24}$/.test(row.redirect)||row.redirect===id)throw Error();
      const target=new URL(location.href);
      target.searchParams.set('id',row.redirect);
      location.replace(target.href);
      return;
    }
    activeProject = typeof faNavigation==='undefined'?null:await faNavigation.currentProject();
    const projectFilters=activeProject?.view?.overrides;
    const hasRouteScope=params.has('sector')||params.has('sub');
    const position=hasRouteScope
      ? sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'')
      : activeProject ? sectorFilter.resolve(projectFilters?.sector??activeProject.sector??'',
                                            projectFilters?.sub??activeProject.sub??'') : sectorFilter.resolve();
    const name=row.name;
    const events=[...row.events].sort((a,b)=>(b[2]||'').localeCompare(a[2]||''));
    const sector=e=>e[5]||'待归类';
    const companyCount=list=>new Set(list.map(e=>e[7])).size;
    document.title=name+' · 机构档案 · 观势';
    root.replaceChildren(activeProject?faNavigation.projectBar(activeProject):link('← 机构总览','institutions.html'),el('h1',name));
    if(typeof watchWork!=='undefined')root.append(await watchWork.button({type:'institution',id,name,href:profileUrl(id)}));
    if(row.fundDisclosures?.length){
      const entries=new Map(row.fundDisclosures.map(f=>[f.fundId,f]));
      const section=el('section','','profile-records');section.append(el('h2','具体基金与出资关系'));
      for(const f of entries.values()){const p=el('p');p.append(link(f.fundName,'capital.html?kind=fund&id='+f.fundId));section.append(p);}
      root.append(section);
    }
    if(activeProject)root.append(faNavigation.institutionSelection(activeProject,id,row,position));
    if (activeProject) {
      const scope=el('section','', 'inst-project-cases');
      scope.append(el('h2','项目相关历史案例'));
      const matches=(position.sector || position.sub) ? events.filter(row=>sectorFilter.matches(position,row[5],row[6],row[8])) : [];
      for (const [url,company,day,stage,,,,profile] of matches.slice(0,4)) {
        const line=el('p');line.append(link(company,profile),' · ',link([day,stage].filter(Boolean).join(' · ')||'事件详情',url));scope.append(line);
      }
      if (!matches.length) scope.append(el('p','当前项目范围内暂无可引用的同方向案例。'));
      scope.append(el('p','当前意向、单家票面与落地要求待核。','inst-meta'));
      root.append(scope);
    }
    const registryOnly = row.registrationDisclosures?.length && !events.length;
    const summary = registryOnly ? '0 笔收录交易' : [row.evidenceOnly?'原始交易参与描述 · '+row.evidenceOnly:row.directoryType,companyCount(events)+' 家公司',events.length+' 笔收录交易','最近收录 '+(events[0]?.[2]||'日期未列明')].filter(Boolean).join('　·　');
    root.append(el('p',summary,'inst-meta'));
    if(row.aliases?.length){
      const info=el('details');info.append(el('summary','原始名称与别名'),el('p',row.aliases.join('、')));
      if(row.aliasSource)info.append(link('别名依据 ↗',row.aliasSource));
      root.append(info);
    }
    if(row.relatedInstitutions?.length){
      const info=el('details');info.append(el('summary','关联机构与投资主体'));
      for(const [name,href,source,relation] of row.relatedInstitutions){
        const item=el('p');item.append(link(name,href),' · '+relation, ' · ',link('关系来源 ↗',source));info.append(item);
      }
      root.append(info);
    }
    if (row.registrationDisclosures?.length) {
      const details = el('details','');
      details.className = 'profile-records';
      details.append(el('summary','公司登记'));
      for (const registration of row.registrationDisclosures) {
        const line = el('p','');
        const date=registration.observedOn?'页面核验 '+registration.observedOn:'成立 '+registration.date;
        line.append([registration.jurisdiction,'公司注册编号 '+registration.registrationNumber,date].join(' · '),' ',link('来源 ↗',registration.source));
        details.append(line);
      }
      root.append(details);
    }
    for (const [heading, observations] of [
      ['披露的持股', row.shareholdingDisclosures],
      ['披露的投资案例', row.portfolioDisclosures],
    ]) {
      if (!observations?.length) continue;
      const details = el('details','');
      details.className = 'profile-records';
      details.append(el('summary',heading));
      for (const observation of observations) {
        const line = el('p','');
        const date = observation.observedOn
            ? [observation.asOf && '截至 '+observation.asOf, observation.observedOn+' 页面核验'].filter(Boolean).join(' · ')
            : observation.asOf ? '截至 '+observation.asOf : observation.publishedOn+' 披露';
        const amount = observation.reportedAmount && [observation.amountBasis, observation.reportedAmount,
          observation.reportedCurrency === 'CNY' ? '元人民币' : observation.reportedCurrency].join(' ');
        const facts = [observation.percent && observation.percent+'%', amount, date].filter(Boolean).join(' · ');
        line.append(link(observation.name,observation.href),' · '+facts+' ',link('来源 ↗',observation.source));
        details.append(line);
      }
      root.append(details);
    }
    if(row.advisoryEvents?.length){
      const section=el('details','', 'profile-records');
      const heading = row.advisoryEvents.every(event => event.role.includes('顾问'))
        ? '披露的财务顾问记录' : '历史披露记录';
      section.append(el('summary',heading));
      for(const event of row.advisoryEvents){
        const line=el('p','');
        const label=[event.day,event.role].filter(Boolean).join(' · ');
        line.append(link(event.company,event.companyHref),' · ',link(label||'事件详情',event.href),' ',link('来源 ↗',event.source));
        section.append(line);
      }
      root.append(section);
    }
    const detail=shard[id];
    const yuan=fen=>(fen/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 元';
    const dollars=amount=>amount.toLocaleString('zh-CN',{maximumFractionDigits:2})+' 美元';
    const yen=amount=>amount.toLocaleString('zh-CN')+' 日元';
    const contributionAmount=value=>(value.amountIsApproximate?'约 ':'')+(Number.isSafeInteger(value.amountUsdCents)
      ? dollars(value.amountUsdCents/100) : yuan(value.amountFen));
    const hrefLink=(url,label)=>link(label,url);
    const fund=detail?.fundDisclosures?.find(item=>item.fundId===id);
    const coverage=detail?.fundCoverage;
    if(fund && coverage){
      const section=el('section','');
      section.className='profile-records';
      section.append(el('h2','基金规模与出资'));
      const size = Number.isFinite(fund.sizeUsd) ? dollars(fund.sizeUsd)
        : Number.isFinite(fund.sizeCny) ? yuan(fund.sizeCny*100)
        : Number.isFinite(fund.sizeJpy) ? yen(fund.sizeJpy) : '';
      const basis=el('p',fund.capitalBasis+(size ? ' '+size+' · '+fund.source.date : ' · 待披露'));
      if(size) basis.append(el('span','　'),hrefLink(fund.source.url,'来源 ↗'));
      section.append(basis,el('p','已收录 '+coverage.totalEvents+' 笔投资，'+coverage.disclosedEvents+' 笔有本基金出资金额'));
      const evidence=fund.source;
      if(evidence.jurisdiction) section.append(el('p','注册属地 · '+evidence.jurisdiction));
      for(const ref of fund.regulatoryReferences||[]){
        const p=el('p',[ref.authority+' '+ref.number,ref.registeredOn&&'登记 '+ref.registeredOn,
          '披露 '+ref.publishedOn].filter(Boolean).join(' · '));
        p.append(' ',hrefLink(ref.source,'来源 ↗'));
        section.append(p);
      }
      for(const adviser of fund.advisers||[]){
        const p=el('p','');
        p.append(hrefLink(profileUrl(adviser.id),'申报投资顾问 · '+adviser.name+' →'),
                 ' · '+adviser.filedOn+' ',hrefLink(adviser.source,'来源 ↗'));
        section.append(p);
      }
      if(/^https:\/\//.test(evidence.fundAssociationUrl||'')){
        const registry=el('p','');
        const fields=[evidence.fundRegistration,
          evidence.establishedDate&&evidence.establishedDate!==evidence.fundFormationDate&&'工商成立 '+evidence.establishedDate,
          evidence.fundFormationDate&&'基金成立 '+evidence.fundFormationDate,
          evidence.fundFilingDate&&'备案 '+evidence.fundFilingDate,
          evidence.fundCustodian&&'托管 '+evidence.fundCustodian];
        registry.append(fields.filter(Boolean).join(' · '),' ',hrefLink(evidence.fundAssociationUrl,'中基协公示 ↗'));
        section.append(registry);
      }
      for(const [label,total] of Object.entries(coverage.totalsFen)){
        if(total) section.append(el('p','已核实'+label+' '+yuan(total)));
      }
      for(const stat of fund.publishedStatistics){
        const metrics=[];
        if(Number.isFinite(stat.targetCny)) metrics.push('协议规模 '+yuan(stat.targetCny*100));
        if(Number.isFinite(stat.targetJpy)) metrics.push('目标规模 '+yen(stat.targetJpy));
        if(Number.isFinite(stat.initialCapitalJpy)) metrics.push('启动披露出资 '+yen(stat.initialCapitalJpy));
        if(Number.isFinite(stat.subscribedCny) && stat.subscribedCny!==stat.targetCny)
          metrics.push('协议认缴 '+yuan(stat.subscribedCny*100));
        if(Number.isFinite(stat.plannedFirstPaidCny)) metrics.push('计划首期实缴 '+yuan(stat.plannedFirstPaidCny*100));
        if(Number.isFinite(stat.fundedCny)) metrics.push('已募集 '+yuan(stat.fundedCny*100));
        if(Number.isFinite(stat.paidInCny)) metrics.push('实缴规模 '+yuan(stat.paidInCny*100));
        if(Number.isFinite(stat.investedCny)) metrics.push('已投放 '+yuan(stat.investedCny*100));
        if(Number.isInteger(stat.investments)) metrics.push('已投 '+stat.investments+' 个项目');
        for(const [key,label] of Object.entries({grossAssetsUsd:'申报总资产',minimumCommitmentUsd:'常规最低认缴门槛',
          offeredUsd:'申报发行额',soldUsd:'申报已售额',offeringRemainingUsd:'申报待售额',minimumAcceptedUsd:'最低接受投资'})){
          if(Number.isFinite(stat[key])) metrics.push(label+' '+dollars(stat[key]));
        }
        if(Number.isInteger(stat.approximateBeneficialOwners)) metrics.push('约 '+stat.approximateBeneficialOwners+' 位受益所有人');
        if(Number.isInteger(stat.investorCount)) metrics.push('申报投资者 '+stat.investorCount+' 位');
        if(stat.firstSaleOn) metrics.push('首次销售 '+stat.firstSaleOn);
        if(stat.firstSaleYetToOccur) metrics.push('尚未首次销售');
        if(!metrics.length) continue;
        const p=el('p',(stat.dateKind||'截至')+' '+stat.asOf+'，'+metrics.join('，'));
        p.append(el('span','　'),hrefLink(stat.source,'历史披露 ↗'));
        section.append(p);
      }
      if(evidence.lifecycle?.status && /^https:\/\//.test(evidence.lifecycle.url||'')){
        const lifecycle=el('p',evidence.lifecycle.status+' · '+evidence.lifecycle.asOf+' ');
        lifecycle.append(hrefLink(evidence.lifecycle.url,'来源 ↗'));
        section.append(lifecycle);
      }
      const balance = fund.reportedBalance;
      const available = el('p',balance
        ? '披露可投额度 '+yuan(balance.amountCny*100)+' · '+balance.asOf
        : '剩余可投额度 · 待披露');
      if(balance) available.append(el('span','　'),hrefLink(balance.source,'来源 ↗'));
      section.append(available);
      if(coverage.cases.length){
        const cases=el('details','');
        const profiles=new Map(row.events.map(e=>[e[0],e[7]]));
        cases.append(el('summary','查看已核实出资'));
        for(const c of coverage.cases){
          const p=el('p','');
          p.append(profiles.has(c.href)?link(c.company,profiles.get(c.href)):c.company,' · ',hrefLink(c.href,c.day||'事件详情'),el('span','　'+c.basis+' '+contributionAmount(c)+'　'),hrefLink(c.source,'来源 ↗'));
          cases.append(p);
        }
        section.append(cases);
      }
      root.append(section);
    }
    for(const [records,label] of [[detail?.lpFundRelations,'作为 LP 出资的基金'],
                                   [detail?.fundPartnerRelations,'合伙类别待核的基金']]){
      if(!records?.length) continue;
      const section=el('section','');
      section.className='profile-records';
      const details=el('details','');
      details.append(el('summary',label));
      for(const f of records){
        const p=el('p','');
        p.append(hrefLink('institution.html?id='+f.fundId,f.fundName+' →'),
                 el('span','　'+[Number.isFinite(f.disclosedCommitmentUsd)?'认缴 '+dollars(f.disclosedCommitmentUsd):'',
                   Number.isFinite(f.disclosedCommitmentCny)?'认缴 '+yuan(f.disclosedCommitmentCny*100):'',
                   Number.isFinite(f.disclosedPaidCny)?'实缴 '+yuan(f.disclosedPaidCny*100):'',
                   Number.isFinite(f.disclosedPercent)?f.disclosedPercent+'%':'',f.paidKnownBy||f.signedOn||f.source.date].filter(Boolean).join(' · ')));
        if(f.commitmentSource) p.append(' ',hrefLink(f.commitmentSource,'来源 ↗'));
        if(f.paidEvidence&&f.paidEvidence!==f.commitmentSource) p.append(' ',hrefLink(f.paidEvidence,'实缴依据 ↗'));
        details.append(p);
      }
      section.append(details);
      root.append(section);
    }
    if(row.advisedFundRelations?.length){
      const section=el('section','');
      section.className='profile-records';
      section.append(el('h2','申报投资顾问的基金'));
      const filings = new Set();
      for(const adviser of row.advisedFundRelations){
        if(!filings.has(adviser.source)){
          filings.add(adviser.source);
          const filing=el('p','CRD '+adviser.crd+' · SEC 豁免申报号 '+adviser.secNumber+' · '+adviser.filedOn+' ');
          filing.append(link('申报来源 ↗',adviser.source));
          section.append(filing);
        }
        const line=el('p','');
        line.append(link(adviser.fundName+' →',profileUrl(adviser.fundId)),' · '+adviser.filedOn);
        section.append(line);
      }
      root.append(section);
    }
    if(row.gpFundRelations?.length){
      const section=el('section','');section.className='profile-records';
      section.append(el('h2','担任普通合伙人的基金'));
      for(const gp of row.gpFundRelations){
        const line=el('p','');
        line.append(link(gp.fundName+' →',profileUrl(gp.fundId)),' · '+(gp.role||'普通合伙人')+' · ',
                    gp.establishedOn?'成立 '+gp.establishedOn+' · ':'',link('来源 ↗',gp.source));
        if(Number.isFinite(gp.disclosedPaidCny)) {
          line.append(' · 认缴 '+yuan(gp.disclosedContributionCny*100)+' · 实缴 '+yuan(gp.disclosedPaidCny*100)+' ',link(gp.paidKnownBy+' 实缴依据 ↗',gp.paidEvidence));
        }
        section.append(line);
      }
      root.append(section);
    }
    if(row.saleEvents?.length){
      const section=el('section','');section.className='profile-records';
      section.append(el('h2','出让记录'));
      for(const sale of row.saleEvents){
        const line=el('p','');
        line.append(hrefLink(sale.companyHref,sale.company),' · ',hrefLink(sale.href,sale.day||'事件详情'),
                    ' · '+[...sale.roles,sale.amount].filter(Boolean).join(' · '),' ',hrefLink(sale.source,'来源 ↗'));
        section.append(line);
      }
      root.append(section);
    }
    if (registryOnly && !detail.fundDisclosures?.length) return;
    const currentBusiness=el('details',null,'inst-case');
    currentBusiness.append(el('summary','被投公司的当前档案分类'));
    const contents=el('div');currentBusiness.append(contents);root.append(currentBusiness);
    let businessLoad;
    async function showCurrent(){
      contents.replaceChildren(el('p','正在读取公司档案分类…'));
      try{
        const byCompany=(await load('portfolio-class-'+id.slice(0,2)))[id]||{};
        const labels=new Map(events.map(e=>[e[7],e[1]]));
        contents.replaceChildren(el('p','按当前版本的公司档案去重，每家公司计一次。分类来自企业档案，具体依据可进入公司核对。','inst-meta'));
        for(const [main,items] of [...groups(Object.entries(byCompany),entry=>entry[1][0])].sort((a,b)=>b[1].length-a[1].length)){
          const row=el('details');
          row.append(el('summary',main+' · '+items.length+' 家公司'));
          row.ontoggle=()=>{
            if(!row.open || row.childElementCount>1)return;
            for(const [href,classification] of items){
              const line=el('p');line.append(link(labels.get(href)||'公司档案',href),' · '+(classification[1]||'细分待核'));row.append(line);
            }
          };
          contents.append(row);
        }
        if(!Object.keys(byCompany).length)contents.append(el('p','当前没有可对应到公司档案的分类。'));
      }catch{
        contents.replaceChildren(el('p','公司分类暂时无法读取。'),button('重试',()=>{businessLoad=showCurrent();}));
      }
    }
    currentBusiness.ontoggle=()=>{if(currentBusiness.open)businessLoad??=showCurrent();};
    const filters=el('div',null,'inst-filters'), layout=el('section'), cases=el('section');
    function select(title,values,initial=''){
      const control=el('select');control.setAttribute('aria-label',title);
      control.append(new Option(title,''));
      for(const v of values)control.append(new Option(v,v));
      sectorFilter.setValue(control,initial);control.onchange=render;filters.append(control);return control;
    }
    const options=fn=>[...new Set(events.map(fn).filter(Boolean))].sort(compare.compare);
    const initial=position;
    const selected=select('全部赛道',options(sector),initial.sector);
    const sub=select('全部细分方向',[],initial.sub);
    function showDirections(value=''){
      const values=new Set();
      for(const e of events){
        if(selected.value && sector(e)!==selected.value)continue;
        if(!selected.value)continue;
        for(const branch of e[8]||[])values.add(sectorFilter.branchLabel(branch));
      }
      sub.disabled=!selected.value;
      sub.replaceChildren(new Option('全部细分方向',''),...[...values].sort(compare.compare).map(n=>new Option(n,n)));
      sectorFilter.setValue(sub,value);
    }
    showDirections(initial.sub);
    selected.onchange=()=>{showDirections();render();};
    const stage=select('全部参与轮次',options(e=>e[3]),params.get('stage')||'');
    const time=select('全部时间',['近两年'],params.get('time')||'');
    directionLookup(filters,selected,sub,()=>[...new Set(events.filter(e=>sector(e)===selected.value).map(e=>e[6]).filter(Boolean))].sort(compare.compare),render);
    const cutoff=new Date();cutoff.setFullYear(cutoff.getFullYear()-2);
    const earliest=cutoff.toISOString().slice(0,10), today=new Date().toISOString().slice(0,10);
    function render(){
      const scope=sectorFilter.resolve(selected.value,sub.value);
      const filtered=events.filter(e=>(!time.value||(e[2]>=earliest&&e[2]<=today))&&(!stage.value||stage.value===e[3])&&
        (!scope.sector&&!scope.sub||!nonFinancing.has(e[3])&&sectorFilter.matches(scope,sector(e),e[6],e[8])));
      const target=new URL(location.href);
      for(const [key,value] of Object.entries({sector:scope.sector,sub:scope.sub,stage:stage.value,time:time.value})){
        if(value)target.searchParams.set(key,value);else target.searchParams.delete(key);
      }
      history.replaceState(history.state,'',target);
      const investments=filtered.filter(e=>!nonFinancing.has(e[3]));
      layout.replaceChildren(el('h2','历史投资布局'),el('p',(time.value||'全部收录期间')+' · 按事件当时的分类，按公司档案与事件链接分别去重。交叉方向有重叠。','inst-meta'));
      for(const [s,list] of [...groups(investments,sector)].sort((a,b)=>companyCount(b[1])-companyCount(a[1]))){
        const group=el('details',null,'inst-case');
        group.open=Boolean(scope.sector)||investments.length<40;
        group.append(el('summary',s+'　'+companyCount(list)+' 家公司 / '+new Set(list.map(e=>e[0])).size+' 笔事件'));
        const branches=new Map();
        for(const event of list){
          const names=(event[8]||[]).map(sectorFilter.branchLabel).filter(Boolean);
          for(const direction of new Set(names.length?names:[event[6]||'细分待归类'])){
            if(!branches.has(direction))branches.set(direction,[]);
            branches.get(direction).push(event);
          }
        }
        const ordered=[...branches].sort((a,b)=>companyCount(b[1])-companyCount(a[1]));
        function showBatch(start){
          for(const [direction,bucket] of ordered.slice(start,start+8)){
            const line=el('div',null,'inst-sector');
            const label=direction==='细分待归类'?el('b',direction):button(direction,()=>{
              selected.value=s;showDirections(direction);render();
            });
            line.append(label,el('span',companyCount(bucket)+' 家 / '+new Set(bucket.map(e=>e[0])).size+' 笔'));
            const latest=bucket[0];line.append(link(latest[1],latest[7]),el('small',latest[2]||'日期未列明'));group.append(line);
          }
          if(start+8<ordered.length){
            const more=button('其他方向（'+(ordered.length-start-8)+'）',()=>{more.remove();showBatch(start+8);});group.append(more);
          }
        }
        showBatch(0);
        layout.append(group);
      }
      const portfolio=[...groups(filtered,e=>e[7]).values()];
      const hasOther=filtered.some(e=>nonFinancing.has(e[3]));
      cases.replaceChildren(el('h2',(hasOther?'相关披露':'投资案例')+' · '+portfolio.length+' 家'));
      if(!portfolio.length)cases.append(el('p','当前筛选下没有收录案例。'));
      let shown=0;
      function next(){
        for(const list of portfolio.slice(shown,shown+40)){
          const e=list[0], first=list.at(-1), block=el('details',null,'inst-case'), summary=el('summary'), line=el('span',null,'inst-row');
          const title=el('b');title.append(link(e[1],e[7]));line.append(title);
          for(const [label,value] of [['细分方向',e[6]||e[5]],[hasOther?'范围内首次披露':'范围内首次轮次',first[3]],[hasOther?'范围内最近披露':'范围内最近轮次',e[3]],['最近日期',e[2]]]){
            const cell=el('span');cell.append(el('small',label),value||'未列明');line.append(cell);
          }
          summary.append(line);block.append(summary);
          for(const event of list){
            const label=event[3]==='股权转让'?'转让对价':nonFinancing.has(event[3])?'披露金额':'本轮融资额';
            const p=el('p');p.append(link(event[2]||'日期未列明',event[0]),'　'+(event[3]||'轮次未列明')+'　'+label+'　'+(event[4]||'未列明'));block.append(p);
          }
          cases.append(block);
        }
        shown+=40;if(shown<portfolio.length){const more=button('查看更多案例',()=>{more.remove();next();});cases.append(more);}
      }
      next();
    }
    root.append(filters,layout,cases);render();
      if(shard[id]?.fundDisclosures?.length){
        const funds=el('section','');
        funds.className='profile-records';
        const disclosures=shard[id].fundDisclosures;
        const hasPending=disclosures.some(fund=>fund.partners.some(p=>p.role==='合伙人类别待核'));
        const own=disclosures.some(fund=>fund.fundId===id);
        funds.append(el('h2',(own?'':'旗下基金的')+(hasPending?'披露合伙人':'有限合伙人（LP）')));
        for(const fund of disclosures){
          const details=el('details','');
          const heading=fund.fundId===id?'查看公开披露':fund.fundName;
          const count=fund.partners.length+(fund.otherLpCount ?? 0);
          const pending=fund.partners.filter(p=>p.role==='合伙人类别待核').length;
          const countLabel=(fund.otherLpCount===null?'已披露 ':'')+count+(pending?' 位合伙人':' 位 LP');
          details.append(el('summary',heading+' · '+countLabel));
          if(fund.fundId!==id){
            details.append(link('基金档案 →',profileUrl(fund.fundId)));
          }
          if(fund.fundId===id && fund.managerId && fund.managerId!==id
              && !(fund.gpPartners||[]).some(gp=>gp.existingInstitution===fund.managerId && gp.role==='普通合伙人兼管理主体')){
            details.append(link('管理人 · '+fund.managerName+' →',profileUrl(fund.managerId)));
          }
          if(fund.fundId===id){
            for(const gp of fund.gpPartners||[]){
              const line=el('p','');
              const amount=Number.isFinite(gp.disclosedContributionCny)
                ? fund.capitalBasis+' '+yuan(gp.disclosedContributionCny*100) : '';
              line.append(link((gp.role||'普通合伙人')+' · '+gp.name+' →',profileUrl(gp.existingInstitution)),
                          ' · '+[amount,gp.disclosedPercent==null?'':gp.disclosedPercent+'%'].filter(Boolean).join(' · ')+' ',
                          gp.establishedOn?'成立 '+gp.establishedOn+' · ':'',link('来源 ↗',gp.source));
              if(gp.contributionSource) line.append(' ',link('认缴来源 ↗',gp.contributionSource));
              if(Number.isFinite(gp.disclosedPaidCny)) line.append(' · 实缴 '+yuan(gp.disclosedPaidCny*100)+' ',link(gp.paidKnownBy+' 实缴依据 ↗',gp.paidEvidence));
              details.append(line);
            }
          }
          const list=el('ul','');
          for(const partner of fund.partners){
            const item=el('li','');
            item.append(partner.existingInstitution
              ? link(partner.name,profileUrl(partner.existingInstitution))
              : el('span',partner.name));
            const amounts=[];
            if(Number.isFinite(partner.disclosedContributionCny)){
              const amount=(partner.disclosedContributionCny/10000).toLocaleString('zh-CN',{maximumFractionDigits:4});
              amounts.push(fund.capitalBasis+' '+amount+' 万元');
            }
            if(Number.isFinite(partner.disclosedCommitmentUsd)) amounts.push('认缴 '+dollars(partner.disclosedCommitmentUsd));
            if(Number.isFinite(partner.disclosedPaidCny)) amounts.push('实缴 '+yuan(partner.disclosedPaidCny*100));
            if(partner.signedOn) amounts.push('签署 '+partner.signedOn);
            if(partner.role==='合伙人类别待核') amounts.push(partner.role);
            if(partner.disclosedPercent)amounts.push(partner.disclosedPercent+'%');
            if(amounts.length)item.append(el('small',' · '+amounts.join(' · ')));
            if(partner.source) item.append(' ',link('来源 ↗',partner.source));
            list.append(item);
          }
          details.append(list);
          if(fund.otherLpCount)details.append(el('p','另有 '+fund.otherLpCount+' 位个人 LP，见原始披露。'));
          if(fund.otherLpCount===null && fund.source.lpScope)details.append(el('p',fund.source.lpScope));
          const citation=el('p','');
          citation.append(link(fund.source.issuer+' ↗',fund.source.url),el('small',' · '+fund.source.dateKind+' '+fund.source.date));
          details.append(citation);
          for(const supporting of fund.source.supportingDisclosures||[]){
            const p=el('p','');
            p.append(link(supporting.issuer+' ↗',supporting.url),el('small',' · '+supporting.date));
            details.append(p);
          }
          funds.append(details);
        }
        root.append(funds);
      }

  }
  try{
    await sectorFilter.prepare?.(params);
    if(root.dataset.mode==='directory')directory(await load('institution-directory'));
    else {
      const id=params.get('id');
      if(!id){location.replace(root.dataset.default||'institutions.html');return;}
      if(!/^[0-9a-f]{24}$/.test(id))throw Error();
      if(params.get('detail')==='archive'&&globalThis.isInvestorRole?.((await load('institution-'+id.slice(0,2)))[id]?.name)){
        await institutionWork.open(root,id);
      }else if(root.dataset.mode==='institution' && params.get('detail')!=='archive'){
        await institutionWork.open(root,id);
      }else await profile(id);
    }
  }catch{root.replaceChildren(el('p','机构资料暂时无法读取。'),button('重试',()=>location.reload()),link('返回机构总览','institutions.html'));}
})();
