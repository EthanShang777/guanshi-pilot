/* Statements are generated at publication time from reviewed public source references. */
window.capitalCash=(()=>{
  let loading;
  const node=(tag,text)=>Object.assign(document.createElement(tag),{textContent:text||''});
  const amount=(value,currency)=>new Intl.NumberFormat('zh-CN',{style:'currency',currency,currencyDisplay:'code'}).format(value/100);
  function sourceLink(source){
    const a=node('a',source.label);a.href=source.url;a.target='_blank';a.rel='noopener noreferrer';return a;
  }
  function load(){
    return loading??=fetch('records/capital-cash.json').then(r=>{if(!r.ok)throw Error();return r.json();}).catch(error=>{loading=null;throw error;});
  }
  function budgetView(host,budget){
    const ready=budget.low!=null && budget.high!=null;
    host.append(node('h4',ready?(budget.status==='range'?'新项目可投预算（估算区间）':'新项目可投预算（测算）'):'新项目投资预算待核'));
    if(ready)host.append(node('strong',amount(budget.low,budget.currency)+(budget.low===budget.high?'':' 至 '+amount(budget.high,budget.currency))));
    const component=budget.facts.find(f=>/实缴|到位/.test(f.label))||budget.facts[0];
    if(!ready && component && budget.cash?.value==null)host.append(node('p',component.label+'　'+amount(component.value,component.currency)+' · '+component.date));
    const detail=node('details');detail.append(node('summary','预算依据与待核材料'));
    detail.append(node('p','不受限现金 ＋ 可用于新投资的未调用承诺 ＋ 期限内可回收的已调用未到账款 − 已承诺未付款投资 − 后续轮预留 − 未来费用及其他准备 − 到期偿债。'));
    if(ready && budget.low<0)host.append(node('small','资金覆盖存在缺口'));
    if(budget.budgetThrough)detail.append(node('p','资金截至 '+budget.asOf+' · 预算至 '+budget.budgetThrough));
    for(const part of budget.parts)detail.append(node('p',part.label+'　'+amount(part.low,budget.currency)+(part.high===part.low?'':' 至 '+amount(part.high,budget.currency))));
    for(const f of budget.facts){
      const line=node('p');line.append(sourceLink({url:f.source,label:f.date+' · '+f.label+' '+amount(f.value,f.currency)}));detail.append(line);
    }
    for(const s of budget.sources)detail.append(sourceLink({url:s.url,label:s.label||s.id}));
    for(const line of [...budget.conflicts,...(budget.assumptions||[]),...budget.missing])detail.append(node('p',line));
    host.append(detail);
  }
  async function mount(host,entity){
    const token=Symbol();host.cashToken=token;
    try {
      const budget=entity.record?.budget;
      if(budget){host.replaceChildren();if(!entity.compact||(budget.low!=null&&budget.high!=null))budgetView(host,budget);if(!budget.cash)return;}
      const data=budget?[budget.cash]:await load();
      if(host.cashToken!==token)return;
      const selected=data.filter(r=>r.kind===entity.kind&&r.id===entity.id).sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
      if(!budget)host.replaceChildren();
      if(!selected){if(entity.compact)return;host.append(node('small','可动用金额未披露'));return;}
      if(selected.value==null){
        if(entity.compact)return;
        host.append(node('small','可动用金额未披露 · '+selected.asOf));
        const details=node('details');details.append(node('summary','计算说明'));
        for(const reason of selected.missing)details.append(node('p',reason));
        for(const source of selected.sources)details.append(sourceLink(source));
        host.append(details);return;
      }
      host.append(node('h4',selected.label),node('strong',amount(selected.value,selected.currency)),
        node('small','　'+selected.status+' · '+selected.asOf));
      const basis=selected.basis;
      const opening=basis.find(r=>r.role==='opening');
      const brief=selected.level==='cash'&&opening
        ? [opening,{label:'当期净变动',value:selected.value-opening.value}]
        : selected.level==='available' ? [basis[0],{label:'已留足义务',value:basis[0].value-selected.value}] : basis.slice(0,2);
      const parts=brief.filter(Boolean).map(r=>r.label+' '+amount(r.value,selected.currency)).join('　·　');
      if(parts)host.append(node('p',parts));
      if(selected.scope)host.append(node('small',selected.scope));
      const detail=node('details');detail.append(node('summary','计算说明'),node('p',selected.name+' · '+selected.formula));
      const list=node('dl');
      for(const r of selected.basis)list.append(node('dt',r.label),node('dd',amount(r.value,selected.currency)));
      detail.append(list);
      for(const text of Object.values(selected.clearances||{}))detail.append(node('p',text));
      for(const reason of [selected.negative,...selected.missing].filter(Boolean))detail.append(node('p',reason));
      for(const source of selected.sources)detail.append(sourceLink(source));
      host.append(detail);
    }catch {
      if(host.cashToken!==token)return;
      const retry=node('button','重试');retry.type='button';retry.onclick=()=>mount(host,entity);
      host.replaceChildren(node('small','资金资料暂时无法读取'),retry);
    }
  }
  return {mount};
})();
