/* Private subscriptions and their baselines live in the existing IndexedDB research store. */
const watchWork = (() => {
  const day = value => new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date(value));
  const unknown = value => value == null || value === '' || ['未知','未披露','待核实'].includes(value);
  function canonical(value) {
    if (Array.isArray(value)) return value.map(canonical).sort((a,b)=>String(JSON.stringify(a)).localeCompare(String(JSON.stringify(b))));
    if (value && typeof value==='object') return Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])]));
    return value;
  }
  const stable=value=>JSON.stringify(canonical(value));
  function localLink(href) {
    if (typeof href!=='string' || !href) return '';
    try {
      const url=new URL(href,location.href), home=new URL('.',location.href);
      return url.origin===home.origin && url.pathname.startsWith(home.pathname) && /\.html$/.test(url.pathname) ? url.href : '';
    } catch {return '';}
  }
  function validate(snapshot) {
    if (!snapshot || !snapshot.complete || !snapshot.version || !Array.isArray(snapshot.rows)) return false;
    const ids=new Set();
    return snapshot.rows.every(row=>{
      if (!row || typeof row.id!=='string' || !row.id || ids.has(row.id)) return false;
      ids.add(row.id);return true;
    });
  }
  // An absent result is not proof that an entity stopped qualifying.
  function advance(state,snapshot,now) {
    if (!validate(snapshot)) return state;
    const before=state.baseline;
    if (before?.version===snapshot.version && (before.windowStart||'')===(snapshot.windowStart||'')) return state;
    const previous=new Map((before?.rows||[]).map(row=>[row.id,row]));
    const current=new Map(snapshot.rows.map(row=>[row.id,row]));
    const changes=[...(state.changes||[])];
    const seen=new Set(changes.map(change=>change.key));
    const uncertain={...(state.uncertain||{})};
    function emit(row,kind,reason,field='') {
      const key=JSON.stringify([snapshot.version,row.id,kind,field,reason]);
      if (seen.has(key)) return;
      const finance=/^deal:([a-f0-9]{24})$/.test(row.id) && /^\d{4}-\d{2}-\d{2}$/.test(row.date||'');
      const eventKey=row.eventKey || (finance?row.id+':'+row.date:'');
      seen.add(key);changes.push({key,eventKey,entityId:row.id,label:row.label || row.id,href:row.href||'',kind,reason,date:row.date||'',at:now,read:false});
    }
    if (before) {
      for (const [id,row] of current) {
        const old=previous.get(id)||uncertain[id];
        if (!old) {
          const historical=row.date && row.date < day(state.lastSuccess);
          const kind=row.changeKind || (historical?'backfill':'entered');
          emit(row,kind,(historical?'既有资料补收（'+row.date+'） · ':'')+(row.reason || '本次进入已保存条件的结果'));
        } else {
          for (const field of new Set([...Object.keys(old.facts||{}),...Object.keys(row.facts||{})])) {
            const a=old.facts?.[field], b=row.facts?.[field];
            if ((unknown(a)&&unknown(b)) || stable(a)===stable(b)) continue;
            const reason=unknown(a)?'证据补齐':unknown(b)?'原依据缺失，需重新核实':'披露值修订';
            const show=v=>unknown(v)?'未知':typeof v==='object'?JSON.stringify(v):String(v);
            emit(row,unknown(a)?'resolved':unknown(b)?'review':'revised',field+' · '+reason+'（'+show(a)+' → '+show(b)+'）',field);
          }
        }
        delete uncertain[id];
      }
      for (const [id,old] of new Map([...Object.entries(uncertain),...previous])) {
        if (current.has(id)) continue;
        const reason=snapshot.removals?.[id];
        if (reason && ['expired','withdrawn','reclassified','excluded'].includes(reason.kind) && reason.reason) {
          if (reason.kind!=='expired') emit(old,reason.kind,reason.reason);
          delete uncertain[id];
        } else if (snapshot.windowStart && /^\d{4}-\d{2}-\d{2}$/.test(old.date||'') && old.date < snapshot.windowStart) {
          // The calendar changed, the investment did not. Only advance the baseline.
          delete uncertain[id];
        } else if (!Object.hasOwn(uncertain,id)) {
          emit(old,'review','本次完整索引未返回该对象，退出原因待核实');uncertain[id]=old;
        }
      }
    }
    const baseline={version:snapshot.version,windowStart:snapshot.windowStart||'',rows:[...current.values()].sort((a,b)=>a.id.localeCompare(b.id))};
    if (before && stable(before)===stable(baseline) && changes.length===(state.changes||[]).length && stable(uncertain)===stable(state.uncertain||{})) return state;
    return {...state,baseline,changes,uncertain,lastSuccess:now};
  }
  function node(tag,text) {const el=document.createElement(tag);el.textContent=text||'';return el;}
  function control(label,act) {
    const b=node('button',label);b.type='button';
    b.onclick=async()=>{b.disabled=true;try{await act();}catch(error){const status=node('span',error.message||'本机写入失败');status.setAttribute('role','alert');b.after(status);}finally{b.disabled=false;}};
    return b;
  }
  let evidenceScript;
  async function requireEvidence() {
    if (typeof investorEvidence!=='undefined') return;
    if (!evidenceScript) evidenceScript=new Promise((resolve,reject)=>{
      const script=document.createElement('script');script.src='investor-evidence.js';
      script.onload=resolve;script.onerror=()=>{evidenceScript=null;script.remove();reject(Error('未能读取证据索引工具'));};
      document.head.append(script);
    });
    await evidenceScript;
  }
  async function objectSnapshot(target,capital,tracking) {
    if(target.type==='sector' && target.id.startsWith('topic-')){
      return await window.answerWorkEvaluate?.({mode:'concept',conditions:{id:target.id}});
    }
    if (['fund','lp'].includes(target.type)) {
      const rows=await capital();
      const item=rows.find(row=>row.kind===target.type && row.id===target.id);
      if (!item) return null;
      if (tracking?.baseline?.version===item.evidenceVersion) return {...tracking.baseline,complete:true};
      const file=await fetch('records/capital-'+target.type+'-'+target.id.slice(0,2)+'.json');
      if (!file.ok) throw Error('资金档案读取失败');
      const detail=(await file.json())[target.id];
      if (!detail) return null;
      const facts={};
      for(const fact of detail.statusFacts||[])facts[fact.date+' · '+fact.label]=[fact.asOf,fact.paidStatus,fact.source].filter(Boolean).join(' · ');
      const amounts={sizeCny:'披露规模（人民币元）',sizeUsd:'披露规模（美元）',disclosedContributionCny:'披露出资（人民币元）',
        disclosedPaidCny:'披露实缴（人民币元）',disclosedCommitmentUsd:'披露承诺出资（美元）',disclosedPercent:'披露比例（%）',
        paidCny:'实缴（人民币元）',fundedCny:'到位资金（人民币元）',investedCny:'已投成本（人民币元）'};
      for (const v of detail.versions || []) {
        const label=(target.type==='lp'?v.fundName+' · ':'')+v.source.date+' '+v.source.issuer;
        facts[label+' · 口径']=v.capitalBasis||v.basis;
        for (const [key,title] of Object.entries(amounts)) if (v[key]!=null) facts[label+' · '+title]=v[key];
        for (const p of v.partners || [v.partner].filter(Boolean)) {
          if(p.commitmentReview)facts[label+' · '+p.name+' · 认缴复核']=p.commitmentReview.date+' · '+p.commitmentReview.url;
          facts[label+' · '+p.name+' · 出资披露']='已披露';
          for (const [key,title] of Object.entries(amounts)) if (p[key]!=null) facts[label+' · '+p.name+' · '+title]=p[key];
        }
        for (const stat of v.publishedStatistics || []) for (const [key,title] of Object.entries(amounts)) {
          if (stat[key]!=null) facts[stat.asOf+' · '+title]=stat[key];
        }
      }
      const terms={obligor:'义务主体',basis:'返投基数',multiple:'返投倍数',territory:'地域',activity:'认定行为',
        validDuring:'适用期',authority:'认定主体',exceptions:'例外',progress:'履行进度',investmentPeriod:'投资期',strategy:'策略'};
      for (const term of detail.terms||[]) for (const [key,title] of Object.entries(terms)) {
        if (term[key]!=null) facts[term.lpName+' · '+term.version+' · '+title]=term[key];
      }
      return {version:item.evidenceVersion,complete:true,rows:[{id:item.id,label:item.name,href:item.href,date:item.disclosedOn,facts}]};
    }
    if (target.type==='research') {
      const response=await fetch('records/answer-research.json');
      if (!response.ok) return null;
      const report=(await response.json())[target.id];
      if(!report)return null;
      const rows=(report.events||[]).map(e=>({id:e.id||e.anchor||target.id+'-'+e.title,label:e.title,
        date:e.date||report.published||'',href:target.href,facts:{'证据摘要':e.summary||null,'来源':e.sources||[]}}));
      rows.push({id:target.id,label:report.title,date:report.backfilled?report.week:report.published||'',href:target.href,facts:{'研究摘要':report.summary||null}});
      const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(stable(rows)));
      return {version:Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join(''),complete:true,rows};
    }
    await requireEvidence();
    const data=await investorEvidence.loadRelated({watches:[{target}]});
    if (!['ready','empty'].includes(data.status) || !data.coverage?.snapshotAt) return null;
    if ([data.coverage.ledgerCheck,data.coverage.dotsCheck].some(check=>['failed','partial','error','unavailable'].includes(check?.status))) return null;
    const fundRows=[];
    if(target.type==='institution'){
      const response=await fetch('records/institution-roles-'+target.id.slice(0,2)+'.json');
      if(!response.ok)return null;
      const roles=(await response.json())[target.id]||{};
      for(const fund of [...(roles.managed||[]),...(roles.related||[])]){
        for(const fact of fund.statusFacts||[]){
          fundRows.push({id:'fund:'+fund.id+':'+fact.id,eventKey:'fund:'+fund.id+':'+fact.id,
            label:fund.name+' · '+fact.label,date:fact.date,href:'capital.html?kind=fund&id='+fund.id,
            facts:{'最新核对日期':fact.asOf,'披露状态':fact.paidStatus||fact.label,'来源':fact.source}});
        }
      }
    }
    return {version:fundRows.length?data.coverage.snapshotAt+':'+stable(fundRows):data.coverage.snapshotAt,complete:true,windowStart:data.coverage.from,
      rows:fundRows.concat(data.items.filter(item=>!['text','historical'].includes(item.kind)).map(item=>({
        id:item.signalId,eventKey:item.id ? 'deal:'+item.id+':'+item.changeDate : 'signal:'+item.signalId,label:item.title,href:investorEvidence.detailUrl(item),date:item.changeDate,changeKind:item.kind,
        reason:[investorEvidence.differenceText(item)||item.impact||'请核对来源',...(item.sources||[]).slice(0,1).flatMap(source=>{
          try{return [new URL(source.url).hostname];}catch{return [];}
        })].join(' · '),
        facts:Object.fromEntries((item.differences||[]).map(diff=>[diff.field,diff.after]))})))};
  }
  function capitalReader(){
    let promise;
    return ()=>promise??=fetch('records/capital-index.json').then(async r=>{if(!r.ok)throw Error('资金索引不可用');return r.json();});
  }
  async function initial(target) {
    try{return advance({},await objectSnapshot(target,capitalReader()),new Date().toISOString());}
    catch{return {};}
  }
  function button(target) {
    const host=node('span'),status=node('small'); status.setAttribute('role','status');
    const id=target.type+':'+target.id;
    let row;
    async function read(){row=await faStore.getResearch('watch',id);b.textContent=row?'已关注':'关注';b.setAttribute('aria-pressed',String(!!row));}
    const b=control('关注',async()=>{
      if(row) {
        await faStore.removeResearch('watch',id,row.revision);
        await read();status.textContent=' 已取消关注';
        return;
      }
      const created=await faStore.saveResearch('watch',{id,target,tracking:{}});
      await read();status.textContent=' 已保存到本机';
      // Navigation may interrupt baseline hydration. The next home refresh resumes it.
      const tracking=await initial(target);
      if(tracking.baseline){
        try{await faStore.saveResearch('watch',{...created,tracking},created.revision);}
        catch{/* A concurrent edit, removal or home refresh takes precedence. */}
      }
    });
    host.append(b,status);b.disabled=true;read().then(()=>{b.disabled=false;}).catch(()=>{status.textContent='本机存储不可用';});
    return host;
  }
  async function queryKey(spec) {
    const fields=[spec.mode,spec.question,spec.conditions,spec.timeRange,spec.mode==='evidence'?[]:spec.targets,spec.verificationPoints];
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(stable(fields)));
    return Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('').slice(0,32);
  }
  async function saved(id) {return (await faStore.getResearch('watch','query:'+id))?.spec;}
  function queryButton(spec,snapshot) {
    const host=node('span'),status=node('small');status.setAttribute('role','status');
    let id,row;
    async function read() {id=await queryKey(spec);row=await faStore.getResearch('watch','query:'+id);b.textContent=row?'已保存 · 取消':'保存并关注';b.setAttribute('aria-pressed',String(!!row));}
    const b=control('保存并关注',async()=>{
      if(row) await faStore.removeResearch('watch',row.id,row.revision);
      else {
        const target={type:'query',id,name:spec.question||spec.conditions?.q||'保存查询',href:'answer-work.html?saved='+id};
        await faStore.saveResearch('watch',{id:'query:'+id,target,spec:{...spec,version:1,href:target.href},
          tracking:advance({},snapshot,new Date().toISOString())});
      }
      await read();status.textContent=row?' 已保存到本机':' 已取消';
    });
    host.append(b,status);b.disabled=true;read().then(()=>{b.disabled=false;}).catch(()=>{status.textContent='本机存储不可用';});
    return host;
  }
  async function refresh() {
    const watches=await faStore.listResearch('watch'), failed=[], capital=capitalReader();
    for (const watch of watches) {
      try {
        const snapshot=watch.spec ? await window.answerWorkEvaluate?.(watch.spec,watch.tracking?.baseline) : await objectSnapshot(watch.target,capital,watch.tracking);
        if (!validate(snapshot)) {failed.push(watch.id);continue;}
        const state=watch.tracking||{};
        const updated=advance(state,snapshot,new Date().toISOString());
        if (updated!==state) await faStore.saveResearch('watch',{...watch,tracking:updated},watch.revision,{trackingOnly:true});
      } catch {failed.push(watch.id);}
    }
    return {failed,watches:await faStore.listResearch('watch')};
  }
  function anchor(text,href) {
    const link=node('a',text),safe=localLink(href);
    if(safe) {
      link.href=safe;
      if(typeof investorEvidence !== 'undefined')investorEvidence.resolveCitation(link,href);
    }
    return link;
  }
  function groupChanges(watches,{excludeCapitalUpdates=false}={}) {
    const groups=new Map();
    for (const w of watches) for(const change of w.tracking?.changes||[]){
      // Skip existing expiry notices before event grouping and unread counts. Keep
      // the user's stored changes intact, including explicit withdrawals and corrections.
      if (change.kind==='expired') continue;
      const start=w.tracking?.baseline?.windowStart;
      if (change.kind==='entered' && start && /^\d{4}-\d\d-\d\d$/.test(change.date||'') && change.date<start) continue;
      if (excludeCapitalUpdates && (
        ['fund','lp'].includes(w.target?.type) || w.spec?.mode==='capital' ||
        [change.entityId,change.eventKey].some(id=>/^(fund|lp):/.test(id||'')) ||
        /(?:^|\/)capital\.html(?:[?#]|$)/.test(change.href||'')
      )) continue;
      const signal=/^changes\.html\?signal=([a-f0-9]{24})$/.exec(change.href||'');
      const key=change.eventKey || (signal ? 'signal:'+signal[1]+':'+change.date : w.id+':'+change.key);
      const group=groups.get(key)||{members:[],change:{...change}};
      group.members.push({w,change});
      if(change.at>group.change.at)group.change.at=change.at;
      if(group.change.kind==='source' && change.kind!=='source')Object.assign(group.change,{kind:change.kind,label:change.label,href:change.href});
      group.change.read=group.members.every(m=>m.change.read);groups.set(key,group);
    }
    return [...groups.values()].sort((a,b)=>b.change.at.localeCompare(a.change.at)||Number(a.change.kind==='source')-Number(b.change.kind==='source'));
  }
  async function panel(host,options={}) {
    const token=Symbol();host.watchToken=token;
    let failed,watches,judgments;
    try {
      [{failed,watches},judgments]=await Promise.all([refresh(),faStore.listResearch('judgment')]);
    } catch {
      if (host.watchToken===token) host.replaceChildren(node('p','本机关注记录暂时无法读取。'),control('重新读取',()=>panel(host,options)));
      return;
    }
    if(host.watchToken!==token)return;
    const displayName = w => w.target.name;
    const updates=groupChanges(watches,options);
    const list=node('ul'),details=node('details'),status=node('p');
    details.open=(options.manage||host).querySelector(':scope > details')?.open??!options.foldObjects;
    details.append(node('summary',(options.manage?'管理关注 · ':'关注对象 · ')+watches.length));
    function render(includeRead=false,limit=5,maintenance=false){
      host.replaceChildren();list.replaceChildren();
      const pending=updates.filter(({change})=>includeRead||!change.read);
      const isEdit=({change})=>options.groupEdits&&['review','correction','source','text','backfill','historical'].includes(change.kind);
      const edits=pending.filter(isEdit);
      const visible=maintenance?edits:pending.filter(row=>!isEdit(row));
      for(const {members,change} of visible.slice(0,limit)){
        const w=members[0].w;
        const li=node('li'),copy=node('div'),title=anchor(change.label,change.href||w.target.href);
        li.className='watch-notice';
        copy.append(title);
        for(const reason of new Set(members.map(m=>m.change.reason)))copy.append(node('p',reason));
        const labels=[...new Set(members.map(({w})=>(w.spec?'保存的问题 · ':'关注 · ')+displayName(w)))];
        copy.append(node('small',[...labels,change.date].filter(Boolean).join('　/　')));
        const proofs=new Map(members.filter(m=>m.change.href && m.change.href!==change.href).map(m=>[m.change.href,m.change.label]));
        if(proofs.size){
          const list=node('details');list.append(node('summary','相关证据 '+proofs.size));
          for(const [href,name] of proofs)list.append(anchor(name,href));copy.append(list);
        }
        li.append(copy);
        const relations=members.flatMap(({w})=>[w.target,...(w.spec?.targets||[])]);
        for(const j of judgments.filter(j=>j.targets?.some(t=>relations.some(target=>t.type===target.type&&t.id===target.id)))) {
          copy.append(anchor('复核判断「'+j.title+'」'+(j.trigger?' · '+j.trigger:''),'judgments.html?judgment='+encodeURIComponent(j.id)));
        }
        if(!change.read)li.append(control('标为已读',async()=>{
          await faStore.markWatchChangesRead(members.map(m=>({id:m.w.id,key:m.change.key})));
          await panel(host,options);
        }));
        list.append(li);
      }
      if(visible.length)host.append(list);
      else if(!edits.length&&!options.hideEmpty)host.append(node('p',watches.length?'暂无新的关注变化。':'关注公司、方向或保存查询后，相关变化会出现在这里。'));
      if(visible.length>limit)host.append(control('查看其余 '+(visible.length-limit)+' 条',()=>render(includeRead,limit+25,maintenance)));
      if(edits.length)host.append(control(maintenance?'返回关注动态':'资料更正与补充 · '+edits.length,()=>render(includeRead,5,!maintenance)));
      if(updates.some(row=>row.change.read))host.append(control(includeRead?'收起已读':'查看已读',()=>render(!includeRead,5,maintenance)));
      if(failed.length){status.textContent=failed.length+' 项暂未获得完整结果，保留上次成功基准。';host.append(status,control('重新检查',()=>panel(host,options)));}
      if(options.manage){
        options.manage.replaceChildren(...(watches.length?[details]:[]));
      }else if(watches.length)host.prepend(details);
      options.onDisplay?.({watches,failed,updates,judgments});
    }
    const ul=node('ul');details.append(ul);
    for(const w of watches){
      if (!w.target?.name) continue;
      const li=node('li');li.append(anchor(displayName(w),w.target.href));

      const prefs=node('details'),label=node('label','我主要关心什么'),input=node('input');
      prefs.append(node('summary',w.focus?'关注重点 · '+w.focus:'添加关注重点'));
      input.value=w.focus||'';input.maxLength=240;label.append(input);
      prefs.append(label,control('保存重点',async()=>{
        const current=await faStore.getResearch('watch',w.id);
        if(!current)throw Error('此关注已取消');
        if((current.focus||'')!==(w.focus||''))throw Error('其他标签已修改重点，请刷新核对');
        await faStore.saveResearch('watch',{...current,focus:input.value.trim()},current.revision);await panel(host,options);
      }));li.append(prefs);
      li.append(control('取消关注',async()=>{await faStore.removeResearch('watch',w.id,w.revision);await panel(host,options);}));ul.append(li);
    }
    render();
  }
  return {button,queryButton,saved,panel,refresh,advance,groupChanges};
})();
if(typeof window!=='undefined')window.watchWork=watchWork;
if(typeof module!=='undefined'&&module.exports)module.exports=watchWork;
