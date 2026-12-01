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
  async function mount(host,entity){
    const token=Symbol();host.cashToken=token;
    try {
      const data=await load();
      if(host.cashToken!==token)return;
      const selected=data.filter(r=>r.kind===entity.kind&&r.id===entity.id).sort((a,b)=>b.asOf.localeCompare(a.asOf))[0];
      host.replaceChildren();
      if(!selected){host.append(node('small','可动用金额未披露'));return;}
      if(selected.value==null){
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
