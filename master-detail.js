(async()=>{
  const root=document.querySelector('#record'), kind=root.dataset.kind;
  const id=new URLSearchParams(location.search).get('id');
  const releaseVersion=document.querySelector('meta[name="guanshi-release"]')?.content;
  const recordUrl=key=>'records/'+key+'.json'+(releaseVersion?'?v='+encodeURIComponent(releaseVersion):'');
  const el=(tag,text)=>{const n=document.createElement(tag);n.textContent=text;return n;};
  let activeProject;
  const link=(url,text)=>{const a=el('a',text);a.href=activeProject?faNavigation.contextHref(url,activeProject):url;return a;};
  const yuan=fen=>(fen/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 元';
  const contributionAmount=value=>(value.amountIsApproximate?'约 ':'')+(Number.isSafeInteger(value.amountUsdCents)
    ? (value.amountUsdCents/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 美元' : yuan(value.amountFen));
  function context(url,sector,sub){
    const target=new URL(url,location.href);
    if(sector)target.searchParams.set('sector',sector);
    if(sub)target.searchParams.set('sub',sub);
    return activeProject?faNavigation.contextHref(target.href,activeProject):target.href;
  }
  const nonFinancing = new Set(['股权转让','拟增资','介绍上市', '股改折股', '资产作价','多轮汇总','母公司上市','架构调整','持股披露']);
  function companyLead(row,id){
    const lead=el('section','');
    lead.className='fa-company-lead';
    const identity=el('div',''), money=el('div','');
    const sourceClaims=row.profile?.claims?.filter(claim=>claim.sources?.length)||[];
    const business=row.research?.fields?.business?.[0] || sourceClaims.find(claim=>/官方.*(?:产品|企业页)|支持.*部署|提供.*工具|主营|产品为/u.test(claim.text));
    const analysis=sourceClaims.find(claim=>claim!==business);
    const limits=[...new Set(sourceClaims.flatMap(claim=>claim.limits||[]))];
    if(row.registeredName && row.registeredName!==row.name){
      const registered=el('p',row.registeredName);registered.className='fa-company-identity';
      identity.append(registered);
    }
    if(!row.registeredName && !/(?:公司|合伙企业|研究院|研究所|工厂|大学|合作社)$/u.test(row.name)){
      const legal=el('p','法定名称待核');legal.className='fa-company-meta';identity.append(legal);
    }
    if(row.registration){
      const registration=el('p','统一社会信用代码 '+row.registration.creditCode+'　');
      registration.className='fa-company-meta';
      const source=link(row.registration.source,'来源 ↗');
      source.title=row.registration.sourceTitle;
      registration.append(source);
      identity.append(registration);
    }
    if(row.legalCandidates?.length)identity.append(el('p','披露涉及主体（归属待核）　'+row.legalCandidates.join('、')));
    if(row.nameSources?.length || row.archiveEvidence){
      const proof=el('details','');proof.append(el('summary','名称依据'));
      for(const url of row.nameSources||[]){
        if(/^https?:\/\//i.test(url)){const ref=el('p','');ref.append(link(url,new URL(url).hostname));proof.append(ref);}
      }
      if(row.archiveEvidence){
        const {dataset,section,row:line}=row.archiveEvidence;
        proof.append(el('p','《观势 V2 融资全量总表》 · '+dataset+' / '+section+' · 第 '+line+' 行'));
      }
      if(row.nameReviewedOn)proof.append(el('small','名称核对　'+row.nameReviewedOn));
      identity.append(proof);
    }
    if(row.primaryPath){
      const [slug,title,group,leaf,reason]=row.primaryPath;
      const p=el('p','');p.className='fa-company-meta';
      p.append(link('sectors.html?sector='+encodeURIComponent(slug),title),document.createTextNode(' · '+reason));
      if(slug==='unknown'&&row.primaryId!=='unknown')p.append(' · 原归属 '+row.primary);
      identity.append(p);
    }
    if(row.formerNames?.length)identity.append(el('p','曾用工商名称　'+row.formerNames.join('、')));
    if(row.aliases?.length){
      const aliases=el('p','已核名称 '+row.aliases.join('、'));aliases.className='fa-company-meta';identity.append(aliases);
    }
    const path=row.subsector?[row.subsector.group,row.subsector.direction]:[row.sub];
    const heading=row.primaryPath?[row.location,...row.primaryPath.slice(2,4)].filter(Boolean).join(' · '):[row.location,row.primaryId==='unknown'?'赛道待归类':row.primary,...path].filter(Boolean).join(' · ');
    if(heading){const meta=el('p',heading);meta.className='fa-company-meta';identity.append(meta);}
    const summaryLine=business?.text;
    const intro=el('p',summaryLine||(
      row.sub?'融资档案中的业务方向为「'+row.sub+'」。':'公开档案暂无可引用的具体主营说明。'));
    intro.className='fa-company-business';
    const coverage=row.research?.coverage || (row.events.length ? '目前主要覆盖融资' : '研究资料待补');
    identity.append(el('small',[coverage,row.research?.asOf].filter(Boolean).join(' · ')),intro);
    for (const doc of row.research?.documents || []) {
      const archive=el('details','');
      archive.append(el('summary',doc.name+' · 研究资料 '+doc.date),link(doc.href,'查看带来源的研究原文'));
      if (doc.question) archive.append(el('p',doc.question));
      identity.append(archive);
    }
    if(business){
      const evidence=el('p','');
      business.sources.slice(0,2).forEach(source=>evidence.append(link(source.url,source.title+' ↗'),' '));
      identity.append(evidence);
    }
    const actions=el('div','');actions.className='fa-company-actions';
    const chooser='projects.html?'+new URLSearchParams({company:id});
    const initial='为本轮找投资方';
    const primary=link(chooser,initial);primary.className='fa-detail-primary';
    actions.append(primary);
    const create=link(chooser+'&new=1','新建融资项目');
    const adjacentParams=new URLSearchParams({view:'institutions',client:id});
    if(row.primaryId!=='unknown')adjacentParams.set('sector',row.primary);
    if(row.sub && row.primaryId!=='unknown' && row.hasFineDirection!==false)adjacentParams.set('adjacent',row.sub);
    const adjacentUrl='workspace.html?'+adjacentParams;
    const adjacentLink=link(adjacentUrl,'找相邻方向投资方');
    create.hidden=true;
    actions.append(create);
    if(typeof investorCompare!=='undefined')actions.append(investorCompare.button(id,row.name));
    identity.append(actions);
    if(typeof faStore!=='undefined'){
      async function refreshAction(){
        try{
          const own=(await faStore.listProjects()).filter(project=>project.companyId===id);
          const selected=activeProject?.companyId===id?own.find(project=>project.id===activeProject.id):null;
          const direct=selected||(own.length===1?own[0]:null);
          adjacentLink.href=direct?faNavigation.matchUrl(direct.id)+'&scope=adjacent':adjacentUrl;
          if(direct){
            primary.href=faNavigation.matchUrl(direct.id);
            primary.textContent='继续项目';
          }else{
            primary.href=chooser;
            primary.textContent=own.length?'选择融资项目':initial;
          }
          create.hidden=own.length===0;
        }catch{
          primary.href=chooser;
          primary.textContent=initial;
        }
      }
      refreshAction();
      window.addEventListener('pageshow',event=>{if(event.persisted)refreshAction();});
    }
    const usefulLinks=el('nav','');usefulLinks.className='fa-company-links';usefulLinks.setAttribute('aria-label','公司资料');
    if(row.events.some(event=>!nonFinancing.has(event[2])))usefulLinks.append(link('company-research.html?id='+id,'公司研究台'));
    usefulLinks.append(adjacentLink);
    if(row.sub)usefulLinks.append(link(context('workspace.html?view=companies',row.primary,row.sub),'对照同行'));
    identity.append(usefulLinks);

    const financing=row.events.filter(event=>!nonFinancing.has(event[2]));
    money.className='fa-company-financing';
    money.append(el('h2','最近融资'));
    if(financing.length){
      const [href,day,stage,amount]=financing[0];
      const terms=el('p','');terms.append(link(href,[day,stage,amount].filter(Boolean).join(' · ')||'查看交易披露'));
      money.append(terms);
    }else money.append(el('p','档案暂无已收录融资。'));
    const counterparties=new Map();
    financing.forEach(event=>event[4].forEach(([label,href])=>{
      if(!globalThis.isInvestorRole?.(label)&&!counterparties.has(href))counterparties.set(href,label);
    }));
    if(counterparties.size){
      const all=[...counterparties];
      const backers=el('p','历史披露资方　');backers.className='fa-history-backers';
      function addNames(target,names){
        names.forEach(([href,label],i)=>target.append(i?'、':'',link(href,label)));
      }
      addNames(backers,all.slice(0,3));money.append(backers);
      if(all.length>3){
        const more=el('details',''), rest=el('p','');
        more.append(el('summary','其他披露资方 · '+(all.length-3)+' 家'),rest);
        addNames(rest,all.slice(3));money.append(more);
      }
    }else money.append(el('p','历史披露资方待补充。'));
    const gapText=row.research?.fields?.commercial?.[0]?.text || limits[0];
    if (gapText) {
      const gap=el('p',gapText);gap.className='fa-company-gap';money.append(gap);
    }
    if(analysis||row.profile?.question||limits.length>1||business?.text!==summaryLine){
      const item=el('details','');item.className='fa-company-evidence';
      item.append(el('summary','研究判断与待核问题'));
      if(analysis){
        item.append(el('small',row.profile.asof||'档案研究'),el('p',analysis.text));
        analysis.sources.slice(0,2).forEach(source=>item.append(link(source.url,source.title+' ↗'),' '));
      }
      if(business && business.text!==summaryLine)item.append(el('p',business.text));
      if(row.profile?.question)item.append(el('p',row.profile.question));
      for(const limit of limits.slice(1))item.append(el('p',limit));
      money.append(item);
    }
    lead.append(identity,money);
    return lead;
  }
  if(!id && root.dataset.default){location.replace(root.dataset.default);return;}
  try{
    if(!/^[a-f0-9]{24}$/.test(id||''))throw Error();
    const opened=kind==='deal'?await globalThis.guanshiOpening:null;
    const [row,brands]=opened?.id===id?[opened.row,opened.brands]:await Promise.all([
      fetch(recordUrl(kind+'-'+id.slice(0,2))).then(async res=>res.ok?(await res.json())[id]:null),
      kind==='deal'?fetch(recordUrl('institution-brands')).then(r=>r.ok?r.json():{}).catch(()=>({})):{}
    ]);
    if(!row)throw Error();
    if(row.redirect){
      if(!/^[a-f0-9]{24}$/.test(row.redirect)||row.redirect===id)throw Error();
      const destination=new URL(location.href);
      destination.searchParams.set('id',row.redirect);
      if (row.observation && !destination.hash) destination.hash='disclosure-'+id;
      location.replace(destination.href);
      return;
    }
    if(typeof faNavigation!=='undefined'){
      activeProject=await faNavigation.currentProject();
      if(activeProject)root.append(faNavigation.projectBar(activeProject));
    }
    const name=row.sharedBrand||row.company||row.name;
    const heading=document.querySelector('h1');
    document.title=name+' · 观势';
    if(kind==='deal'&&!row.sharedBrand){
      heading.textContent='';
      heading.append(link(row.companyHref,name));
    }else heading.textContent=name;
    if(kind==='deal'){
      const summary=el('section','');summary.className='deal-summary';summary.dataset.stage=row.stage||'';
      const summaryItems=row.stage==='股权转让'
        ? [['转让对价',row.amount],['交易类型',row.stage]]
        : row.stage==='资产作价'
          ? [['作价金额',row.amount],['交易类型',row.stage]]
          : row.stage==='多轮汇总'
            ? [['合计金额',row.amount],['披露类型',row.stage]]
            : row.stage==='母公司上市'
              ? [['母公司新股募资',row.amount],['披露类型',row.stage]]
              : ['架构调整','持股披露','拟增资'].includes(row.stage)
                ? [['披露金额',row.amount],['披露类型',row.stage]]
                : [['披露金额',row.amount],['融资轮次',row.stage],['估值',row.valuation]];
      for(const [label,value] of summaryItems){
        
        const cell=el('div','');cell.append(el('small',label),el('strong',value||'未列明'));summary.append(cell);
      }
      const metadata=el('p','');
      function showMetadata(sectors){
        metadata.textContent=[row.dateKind,row.day||'日期未列明',row.location,...sectors].filter(Boolean).join(' · ');
      }
      // The dated source classification belongs in disclosures, not the current profile.
      showMetadata([]);
      root.append(summary,metadata);
      const tools=el('nav','');tools.className='material-tools';tools.setAttribute('aria-label','引用本次披露');
      tools.append(link('judgments.html?cite=deal:'+row.key,'引用到判断'),link('canvas.html?cite=deal:'+row.key,'加入画布'));
      root.append(tools);
      const reviewed=row.partyAllocations?.length||row.identityDecision?.scopeReviewed;
      if(!row.sharedBrand && reviewed && row.identityDecision?.reason)
        root.append(el('p',row.identityDecision.reason));
      if(row.sharedBrand){
        const profiles=el('section','');
        profiles.className='counterparties';
        profiles.append(el('h2','同轮披露，计 1 笔'),el('p',row.identityDecision.reason));
        for(const [href,label] of row.sharedProfiles){
          const line=el('p','');
          line.append(link(href,label+' →'));
          profiles.append(line);
        }
        root.append(profiles);
      }
      globalThis.researchUpdates?.show(root.lastElementChild,'deal',row.key);
      let filterSector='';
      const cid=/^company\.html\?id=([a-f0-9]{24})$/.exec(row.companyHref||'')?.[1];
      if(cid){
        const get=async key=>{
          try {
            const response=await fetch(recordUrl(key));
            return response.ok?(await response.json())[cid]:null;
          } catch {return null;}
        };
        const packed=opened?.id===id&&opened.context;
        const [company,overview,primary,brief]=packed
          ? [packed.company,packed.overview,packed.primary,packed.brief] : await Promise.all([
          get('company-'+cid.slice(0,2)),get('company-overview-'+cid.slice(0,2)),get('primary-'+cid[0]),get('answer-briefs')
        ]);
        const recent=overview?.recentBusiness, intro=overview?.introUnderReview ? null : overview?.intro;
        const business=company?.research?.fields?.business?.[0] || (brief?.business&&{text:brief.business,sources:[brief.source]})
          || (intro?.title&&{text:intro.title,sources:[intro.url]}) || (recent?.text&&{text:recent.text,sources:[recent.url]});
        const detail=el('section','');detail.className='counterparties deal-company-context';
        detail.append(el('h2',row.sharedBrand?'关联档案 · '+(company?.registeredName||row.company):'公司概览'));
        if(!row.sharedBrand&&(company?.registeredName||(!recent?.eventOnly&&recent?.declaredName)||recent?.eventId===row.key&&recent?.declaredName))detail.append(el('p',company?.registeredName||recent.declaredName));
        if(!primary?.[0]||!primary[1]){
          showMetadata(['赛道暂不可用']);
        }else if(primary[0]==='unknown'){
          showMetadata(['待归类']);
        }else{
          filterSector=primary[1];
          showMetadata(primary.slice(1,4).filter(x=>x!=='待细分'));
          detail.append(el('p',primary.slice(1,4).filter(x=>x&&x!=='待细分').join(' · ')));
        }
        if(business?.text){if(recent?.eventOnly&&business.text===recent.text)detail.append(el('small','本轮融资报道中的业务说明'));detail.append(el('p',business.text));}
        else if(intro?.terms?.length)detail.append(el('p',intro.terms.join('、')));
        else if(overview?.introUnderReview)detail.append(el('p','原始页面返回异常，主营业务待复核。'));
        else detail.append(el('p','主营业务资料待核'));
        const sources=[...new Set([...(business?.sources||[]),overview?.intro?.url,...(overview?.financingProfile?.sources||[])].map(x=>typeof x==='string'?x:x?.url).filter(x=>x&&/^https?:\/\//.test(x)))];
        for(const source of sources)detail.append(link(source,'业务来源 ↗'));
        detail.append(link(row.companyHref,'查看完整公司档案 →'));
        root.append(detail);
      }
      for(const url of row.sources){const p=el('p','');p.append(link(url,'来源 · '+new URL(url).hostname));root.append(p);}
      const parties=el('section','');parties.className='counterparties';parties.append(el('h2',row.stage==='股权转让'?'受让方':row.parties.some(([name])=>globalThis.isInvestorRole?.(name))?'参与方':'参与机构'));
      const allocations = new Map((row.partyAllocations || []).map(p=>[p.institutionId,p]));
      const observations=row.participation||[];
      for(const [n,url] of row.parties){
        if(globalThis.isInvestorRole?.(n)){
          parties.append(el('p',n+'（披露称谓）'));
          continue;
        }
        // An institution name opens its full profile. Preserve the source, not a silent filter.
        const refer=new URL(url,location.href);
        refer.searchParams.set('via',row.key);
        const target=context(refer.href);
        const id=new URL(target).searchParams.get('id'), detail=allocations.get(id);
        const roles=[...new Set(observations.filter(item=>item.name===n).flatMap(item=>item.roles))];
        const line=el('p','');
        const brand=brands[url];
        if(brand?.[0]===n)line.append(link(brand[2],brand[1]),' · 出资主体 ');
        line.append(link(target,[n,...roles,detail&&(detail.basis+' '+contributionAmount(detail))].filter(Boolean).join(' · ')+' →'));
        if(filterSector && filterSector!=='待归类') {
          const same=link(context(refer.href,filterSector),'只看'+filterSector);
          same.className='flow-sector-link';line.append(same);
        }
        if(detail?.source)line.append(' ',link(detail.source,'出资来源 ↗'));
        if(row.allocationConflicts?.includes(id))line.append(' · 出资披露口径待核');
        parties.append(line);
      }
      if(!row.parties.length)parties.append(el('p','未列明具名参与方'));
      root.append(parties);
      if(row.sellers?.length){
        const sellers=el('section','');sellers.className='counterparties';sellers.append(el('h2','转让方'));
        for(const seller of row.sellers){
          const line=el('p','');
          line.append(link(seller.href,seller.name+' →'),' · '+seller.roles.join('、'));
          if(seller.amount)line.append(' · '+seller.amount);
          line.append(' ',link(seller.source,'转让依据 ↗'));
          sellers.append(line);
        }
        root.append(sellers);
      }
      if(observations.length || row.sectorEvidence || row.sector || row.sub){
        const evidence=el('details','');evidence.append(el('summary','原始分类与交易参与披露'));
        const taxonomy=row.sectorEvidence || ((row.sector||row.sub)&&{primary:row.sector,secondary:row.sub});
        if(taxonomy) {
          const labels=[...new Set([taxonomy.primary,taxonomy.secondary,taxonomy.label].filter(Boolean))];
          const field=el('p','来源分类 · '+(labels.join(' / ')||'未列明'));
          if(/^https?:[/][/]/.test(taxonomy.source||''))field.append(' · ',link(taxonomy.source,'分类依据 ↗'));
          else if(taxonomy.source)field.append(' · '+taxonomy.source);
          evidence.append(field);
        }
        for(const item of observations){
          const status=item.status==='原档误列'?'原档误列，核为'+item.name:
            item.status==='公告补充'||item.institutionHref||!item.name?item.status:null;
          const label=[item.rawName,...item.roles,status,item.amount].filter(Boolean).join(' · ');
          const line=el('p','');
          if(item.institutionHref)line.append(link(item.institutionHref,label));
          else line.textContent=label;
          const value=item.contribution;
          if(value && (Number.isSafeInteger(value.amountFen) || Number.isSafeInteger(value.amountUsdCents))){
            line.append(' · 原始出资披露 '+[value.basis,contributionAmount(value)].filter(Boolean).join(' '));
            if(row.sources.includes(value.source))line.append(' ',link(value.source,'披露来源 ↗'));
          }
          const source = item.source || (item.sources?.length === 1 ? item.sources[0] : '');
          if (/^https?:[/][/]/.test(source)) line.append(' ',link(source,'参与披露来源 ↗'));
          evidence.append(line);
        }
        root.append(evidence);
      }
      if (row.observations?.length) {
        const history=el('details','');
        history.id='disclosures';
        history.open=Boolean(location.hash);
        history.append(el('summary','原始融资披露 · '+row.observations.length+' 条'));
        if(!row.sharedBrand&&!reviewed)history.append(el('p',row.identityDecision.reason));
        for (const entry of row.observations) {
          const raw=entry.raw, disclosure=el('article','');
          disclosure.id='disclosure-'+entry.id;
          disclosure.append(el('p',[raw.company_name,raw.round,raw.date,raw.date_kind,raw.amount].filter(Boolean).join(' · ')),
            el('small',entry.id));
          if(row.sharedBrand||reviewed){
            const names=observations.filter(p=>p.observationId===entry.id).map(p=>p.rawName);
            disclosure.append(el('p','原披露投资方　'+names.join('、')));
          }
          for (const href of JSON.parse(raw.sources_json || '[]')) {
            if (/^https?:[/][/]/.test(href)) disclosure.append(' ',link(href,'原始来源 ↗'));
          }
          history.append(disclosure);
        }
        root.append(history);
        if (location.hash.startsWith('#disclosure-')) document.getElementById(location.hash.slice(1))?.scrollIntoView();
      }
      for(const rid of row.reports)root.append(link('report-'+rid+'.html','相关研究 →'));

    }else if(kind==='company'){
      const response=await fetch('records/primary-'+id[0]+'.json');
      if(response.ok)row.primaryPath=(await response.json())[id];
      const lead=companyLead(row,id);
      root.append(lead);
      if(typeof investorCompare!=='undefined')investorCompare.mountTray(lead);
      for (const [heading, observations] of [
        ['披露的机构股东', row.shareholdingDisclosures],
        ['披露的机构投资', row.portfolioDisclosures],
      ]) {
        if (!observations?.length) continue;
        const panel = el('details','');
        panel.className = 'profile-records';
        panel.append(el('summary',heading));
        for (const observation of observations) {
          const line = el('p','');
          const date = observation.observedOn
            ? [observation.asOf && '截至 '+observation.asOf, observation.observedOn+' 页面核验'].filter(Boolean).join(' · ')
            : observation.asOf ? '截至 '+observation.asOf : observation.publishedOn+' 披露';
          const amount = observation.reportedAmount && [observation.amountBasis, observation.reportedAmount,
            observation.reportedCurrency === 'CNY' ? '元人民币' : observation.reportedCurrency].join(' ');
          const facts = [observation.percent && observation.percent+'%', amount, date].filter(Boolean).join(' · ');
          line.append(link(observation.href,observation.name),' · '+facts+' ',link(observation.source,'来源 ↗'));
          panel.append(line);
        }
        root.append(panel);
      }
      root.append(el('h2','交易记录 · '+row.events.length+' 笔'));
      if(row.sharedEvents?.length){
        const note=el('p','与其他档案共同披露的融资，全站只计一次。');
        for(const key of row.sharedEvents){
          const event=row.events.find(e=>e[0]==='deal.html?id='+key);
          if(event)note.append(' ',link(event[7],event[1]),' ',link(event[0],event[2]||'事件详情'));
        }
        root.append(note);
      }
      const find=document.getElementById('local-find');
      if(find){
        const tools=el('details','');tools.className='fa-page-find';
        tools.append(el('summary','页内查找'),find);root.append(tools);
      }
      root.append(companyHistory.timeline(row,context));
    }else{
      const params=new URLSearchParams(location.search),sub=params.get('sub'),sector=params.get('sector');
      const related=row.events.filter(r=>sub?r[6]===sub && (!sector||r[5]===sector):sector && r[5]===sector);
      if(sub||sector){
        const companies=new Map();
        for(const r of related){
          if(!companies.has(r[7]))companies.set(r[7],[]);
          companies.get(r[7]).push(r);
        }
        root.append(el('h2',(sub||sector)+' · '+companies.size+' 家公司 · '+related.length+' 笔'));
        for(const events of companies.values()){
          const section=el('section','');section.append(link(events[0][7],events[0][1]));
          for(const [url,,day,stage,amount] of events){
            const p=el('p','');p.append(link(url,[day,stage,amount].filter(Boolean).join(' · ')));section.append(p);
          }
          root.append(section);
        }
      }
      const fund=row.fundDisclosures?.find(item=>item.fundId===id);
      const coverage=row.fundCoverage;
      if(fund && coverage){
        const section=el('section','');
        section.className='profile-records';
        section.append(el('h2','基金规模与出资'));
        const size=Number.isSafeInteger(fund.sizeUsd) ? contributionAmount({amountUsdCents:fund.sizeUsd*100})
          : Number.isFinite(fund.sizeCny) ? yuan(fund.sizeCny*100)
          : Number.isFinite(fund.sizeJpy) ? fund.sizeJpy.toLocaleString('zh-CN')+' 日元' : '';
        const basis=el('p',fund.capitalBasis+(size?' '+size+' · '+fund.source.date:' · 待披露'));
        if(size)basis.append(el('span','　'),link(fund.source.url,'来源 ↗'));
        section.append(basis,el('p','已收录 '+coverage.totalEvents+' 笔投资，'+coverage.disclosedEvents+' 笔有本基金出资金额'));
        for(const [label,total] of Object.entries(coverage.totalsFen)){
          if(total) section.append(el('p','已核实'+label+' '+yuan(total)));
        }
        for(const stat of fund.publishedStatistics){
          const metrics=[];
          if(Number.isFinite(stat.targetJpy)) metrics.push('目标规模 '+stat.targetJpy.toLocaleString('zh-CN')+' 日元');
          if(Number.isFinite(stat.initialCapitalJpy)) metrics.push('启动披露出资 '+stat.initialCapitalJpy.toLocaleString('zh-CN')+' 日元');
          if(Number.isFinite(stat.fundedCny)) metrics.push('已募集 '+yuan(stat.fundedCny*100));
          if(Number.isFinite(stat.investedCny)) metrics.push('已投放 '+yuan(stat.investedCny*100));
          if(Number.isInteger(stat.investments)) metrics.push('已投 '+stat.investments+' 个项目');
          if(!metrics.length) continue;
          const p=el('p','截至 '+stat.asOf+'，'+metrics.join('，'));
          p.append(el('span','　'),link(stat.source,'历史披露 ↗'));
          section.append(p);
        }
        const balance = fund.reportedBalance;
        const available = el('p',balance
          ? '披露可投额度 '+yuan(balance.amountCny*100)+' · '+balance.asOf
          : '剩余可投额度 · 待披露');
        if(balance) available.append(el('span','　'),link(balance.source,'来源 ↗'));
        section.append(available);
        if(coverage.cases.length){
          const cases=el('details','');
          const profiles=new Map(row.events.map(e=>[e[0],e[7]]));
          cases.append(el('summary','查看已核实出资'));
          for(const c of coverage.cases){
            const p=el('p','');
            p.append(profiles.has(c.href)?link(profiles.get(c.href),c.company):c.company,' · ',link(c.href,c.day||'事件详情'),el('span','　'+c.basis+' '+contributionAmount(c)+'　'),link(c.source,'来源 ↗'));
            cases.append(p);
          }
          section.append(cases);
        }
        root.append(section);
      }
      for(const [records,label] of [[row.lpFundRelations,'作为 LP 出资的基金'],
                                     [row.fundPartnerRelations,'合伙类别待核的基金']]){
        if(!records?.length) continue;
        const section=el('section','');
        section.className='profile-records';
        const details=el('details','');
        details.append(el('summary',label));
        for(const f of records){
          const p=el('p','');
          p.append(link('institution.html?id='+f.fundId,f.fundName+' →'),
                   el('span','　'+[Number.isFinite(f.disclosedCommitmentCny)?'认缴 '+f.disclosedCommitmentCny.toLocaleString('zh-CN')+' 元':'',
                                  Number.isFinite(f.disclosedPercent)?f.disclosedPercent+'%':'',f.source.date].filter(Boolean).join(' · ')));
          if(f.commitmentSource) p.append(' ',link(f.commitmentSource,'来源 ↗'));
          details.append(p);
        }
        section.append(details);
        root.append(section);
      }
      if(row.fundDisclosures?.length){
        const funds=el('section','');
        funds.className='profile-records';
        const hasPending=row.fundDisclosures.some(fund=>fund.partners.some(p=>p.role==='合伙人类别待核'));
        const own=row.fundDisclosures.some(fund=>fund.fundId===id);
        funds.append(el('h2',(own?'':'旗下基金的')+(hasPending?'披露合伙人':'有限合伙人（LP）')));
        for(const fund of row.fundDisclosures){
          const details=el('details','');
          const count=fund.partners.length+(fund.otherLpCount ?? 0);
          const pending=fund.partners.some(p=>p.role==='合伙人类别待核');
          const countLabel=(fund.otherLpCount===null?'已披露 ':'')+count+(pending?' 位合伙人':' 位 LP');
          const heading=fund.fundId===id?'查看公开披露':fund.fundName;
          details.append(el('summary',heading+' · '+countLabel));
          if(fund.fundId!==id){
            details.append(link('institution.html?id='+fund.fundId,'基金档案 →'));
          }
          if(fund.fundId===id && fund.managerId!==id){
            details.append(link('institution.html?id='+fund.managerId,'管理人 · '+fund.managerName+' →'));
          }
          const list=el('ul','');
          for(const partner of fund.partners){
            const item=el('li','');
            item.append(partner.existingInstitution
              ? link('institution.html?id='+partner.existingInstitution,partner.name)
              : el('span',partner.name));
            const amounts=[];
            if(Number.isFinite(partner.disclosedContributionCny)){
              const amount=(partner.disclosedContributionCny/10000).toLocaleString('zh-CN',{maximumFractionDigits:4});
              amounts.push(fund.capitalBasis+' '+amount+' 万元');
            }
            if(Number.isFinite(partner.disclosedPercent))amounts.push(partner.disclosedPercent+'%');
            if(partner.role==='合伙人类别待核') amounts.push(partner.role);
            if(amounts.length)item.append(el('small',' · '+amounts.join(' · ')));
            list.append(item);
          }
          details.append(list);
          if(fund.otherLpCount)details.append(el('p','另有 '+fund.otherLpCount+' 位个人 LP，见原始披露。'));
          if(fund.otherLpCount===null && fund.source.lpScope)details.append(el('p',fund.source.lpScope));
          const citation=el('p','');
          citation.append(link(fund.source.url,fund.source.issuer+' ↗'),el('small',' · '+fund.source.dateKind+' '+fund.source.date));
          details.append(citation);
          funds.append(details);
        }
        root.append(funds);
      }
      root.append(el('h2','全部投资记录 · '+row.events.length+' 笔'));
      for(const [url,company,day,stage,amount,,,profile] of row.events){
        const line=el('div','');line.className='directory-row';
        line.append(link(profile,company),el('small',day||'日期未列明'),link(url,stage||'事件详情'),el('span','披露金额　'+(amount||'未记录')));root.append(line);
      }
    }
  }catch{root.append(el('p','档案加载失败，请刷新重试。'),link('search.html','返回融资检索'));}
})();
