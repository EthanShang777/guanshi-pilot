  // Keep the local, validated edition usable even if the public feed is offline.
  const snapshot=data;
  try {
    const response=await fetch('https://raw.githubusercontent.com/EthanShang777/guanshi-pilot/main/innovation/catalog.json',{
      signal:AbortSignal.timeout(2200),credentials:'omit',referrerPolicy:'no-referrer'
    });
    if(response.ok){
      const live=await response.json();
      const dated=/^\d{4}-\d{2}-\d{2}$/;
      if(live.version===1 && dated.test(live.checked) && live.checked>=snapshot.checked && live.sources?.CES?.count &&
        Array.isArray(live.products) && live.products.length>=live.sources.CES.count &&
        live.products.every(p=>typeof p.name==='string'&&Array.isArray(p.signals)&&p.signals.length&&p.signals.every(s=>Array.isArray(s.tags)&&Array.isArray(s.awards)))){
        const prior=new Map(snapshot.products.map(p=>[p.id,p]));
        const archived=new Map(snapshot.products.filter(p=>p.archive).map(p=>[p.company,p.archive]));
        for(const p of live.products){
          const old=prior.get(p.id);
          p.cover=old?.cover;
          p.archive=old?.archive||archived.get(p.company);
          if(p.archive)p.companyId=p.archive.id;
        }
        data=live;
      }
    }
  }catch{}
