// Launch an optional public projection during parsing. Unavailable or mismatched
// files always use the normal, independently versioned archive readers.
(()=>{
  const spec=/* VIEW_SPEC */ null;
  const params=new URLSearchParams(location.search),id=params.get('id');
  if(!spec||!/^[0-9a-f]{24}$/.test(id||'')||params.get('detail')==='archive')return;
  if(!spec.keys.includes('.'+id.slice(0,6)+'.'))return;
  const slot=id.slice(0,2)+(spec.split?parseInt(id[2],16)%4:'');
  const revision=spec.chunks[slot];
  if(!revision)return;
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),8000);
  window.guanshiOpening=fetch('delivery/open-'+spec.name+'-'+slot+'.json?v='+revision,
    {signal:controller.signal,priority:'high'}).then(async response=>{
    if(!response.ok)return null;
    const {revision:seen,data}=await response.json();
    if(seen!==revision)return null;
    const institution=spec.name==='institution';
    const entry=(institution?data.entries:data)?.[id];
    if(!entry?.row||entry.row.redirect)return null;
    if(institution&&(!data.projection||!Object.hasOwn(entry,'roles')||!Object.hasOwn(entry,'facts')))return null;
    if(spec.name==='company'&&(!entry.primary||!entry.overview||!Object.hasOwn(entry,'brief')||!Object.hasOwn(entry,'linked')||!Object.hasOwn(entry,'weekly')))return null;
    if(spec.name==='deal'&&(entry.row.key!==id||!entry.brands||!Object.hasOwn(entry,'context')))return null;
    if(spec.name==='deal'&&entry.row.companyHref&&(!entry.context?.company||!entry.context.primary))return null;
    return {...entry,id,projection:data.projection};
  }).catch(()=>null).finally(()=>clearTimeout(timer));
})();
