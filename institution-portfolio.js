/* Institution participation stays keyed to the named legal investor and independent deal ID. */
const institutionPortfolio = (() => {
  const excluded=new Set(['股权转让','介绍上市','拟增资']);
  const keyOf=href=>/[?&]id=([a-f0-9]{24})(?:&|$)/.exec(href||'')?.[1]||'';
  const validDate=date=>/^\d{4}-\d{2}-\d{2}$/.test(date||'');
  function daysEarlier(day,count){
    const time=new Date(day+'T00:00:00Z');time.setUTCDate(time.getUTCDate()-count);
    return time.toISOString().slice(0,10);
  }
  const promises=new Map();
  function load(key){
    if(!promises.has(key))promises.set(key,fetch('records/'+key+'.json').then(r=>{
      if(!r.ok)throw Error('无法读取公开资料');return r.json();
    }).catch(err=>{promises.delete(key);throw err;}));
    return promises.get(key);
  }
  const legalRows=record=>{
    const map=new Map();
    if(!record?.evidenceOnly)for(const e of record?.events||[]){
      const id=keyOf(e[0]), companyId=keyOf(e[7]);
      if(id&&companyId&&!excluded.has(e[3])&&!map.has(id)){
        map.set(id,{id,companyId,name:e[1],href:e[7],eventHref:e[0],date:e[2],stage:e[3],total:e[4],
          historicRoot:e[5],historicSub:e[6],historicBranches:e[8]||[]});
      }
    }
    return [...map.values()].sort((a,b)=>String(b.date||'').localeCompare(a.date||'')||a.id.localeCompare(b.id));
  };
  const currentShanghaiDay=()=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short'}).format(new Date());
  async function scope(id,archive,roles,params){
    const funds=[...(roles.managed||[]),...(roles.related||[])].filter(f=>f.id!==id);
    const selected=params.get('vehicle')||'';
    const fund=funds.find(f=>f.id===selected);
    const legalId=fund?.id||id;
    const unsupported=Boolean(selected&&!fund);
    const raw=unsupported?null:fund?(await load('institution-'+legalId.slice(0,2)))[legalId]:archive;
    const all=legalRows(raw), ids=[...new Set(all.map(e=>e.companyId))];
    const historic=params.get('classification')==='historical';
    const [paths,map]=all.length?await Promise.all([industryLayout.companyPaths(ids),industryLayout.mapping()]):[new Map(),null];
    const today=currentShanghaiDay();
    const range=params.get('time')||'';
    const days=({'90':90,'365':365,'730':730,'近两年':730})[range];
    const invalidPeriod=Boolean(range&&!days);
    const start=days?daysEarlier(today,days-1):'';
    const requested=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'');
    const stage=params.get('stage')||'';
    const roots=new Set(), rows=new Map(), scoped=[];
    for(const event of all){
      const current=paths.get(event.companyId)||{};
      event.historicSub ||= map?.eventDirections?.[event.id]||'';
      const path=historic?industryLayout.classify(map,event.historicRoot,event.historicSub):current;
      const root=path?.root||'待归类', group=path?.group||'待细分',direction=path?.direction||'';
      event.name=current.name||event.name;
      Object.assign(event,{root,group,direction,raw:path?.raw||'',tags:path?.tags||[]});
      if(invalidPeriod||start&&(!validDate(event.date)||event.date<start||event.date>today)||stage&&stage!==event.stage)continue;
      roots.add(root);
      if(requested.sector&&requested.sector!==root)continue;
      if(requested.sub&&![group,direction,event.raw,...event.tags].includes(requested.sub)&&
        !(historic&&sectorFilter.matches(requested,event.historicRoot,event.historicSub,event.historicBranches)))continue;
      scoped.push(event);
      // Historical classification may differ across the same company's financing events.
      const key=[event.companyId,root,group,direction].join('|');
      if(!rows.has(key))rows.set(key,{id:event.companyId,name:event.name,href:event.href,root,group,direction,
        events:[],latest:event.date,stage:event.stage});
      rows.get(key).events.push(event);
    }
    return {funds,selected,legalId,legalName:fund?.name||archive?.name||roles.name,unsupported,missingFund:!!fund&&!raw,
      requested,historic,range,start,today,stage,roots:[...roots].sort(),all,scoped,rows:[...rows.values()],fund};
  }
  function filters(host,s,local){
    const fields=document.createElement('div');fields.className='iw-portfolio-filters';
    function select(label,key,items,selected,clear={}){
      const box=document.createElement('label');box.textContent=label;
      const input=document.createElement('select');input.setAttribute('aria-label',label);
      if(selected&&!items.some(([v])=>v===selected))items.push([selected,selected]);
      for(const [v,name] of items)input.add(new Option(name,v));
      input.value=selected;input.onchange=()=>location.assign(local({...clear,[key]:input.value,companyEvents:null,showEvent:null}));
      box.append(input);fields.append(box);
    }
    select('分类口径','classification',[['','当前业务'],['historical','事件发生时']],s.historic?'historical':'',{sub:null,sector:null});
    select('投资时间','time',[['','全部时间'],['90','近90天'],['365','近一年'],['730','近两年']],s.range==='近两年'?'730':s.range);
    if(s.funds.length||s.selected)select('参与主体','vehicle',[['','本机构具名'],...s.funds.map(f=>[f.id,f.name])],s.selected);
    select('赛道','sector',[['','全部赛道'],...s.roots.map(n=>[n,n])],s.requested.sector,{sub:null});
    host.append(fields);
  }
  function formatAllocation(deal,id){
    if((deal.allocationConflicts||[]).includes(id))return '来源口径冲突，待核实';
    const a=(deal.partyAllocations||[]).find(r=>r.institutionId===id);
    if(!a)return '未披露';
    const value=Number.isFinite(a.amountFen)?'人民币 '+(a.amountFen/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 元':
      Number.isFinite(a.amountUsdCents)?(a.amountUsdCents/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+' 美元':'';
    return value?[a.basis,(a.amountIsApproximate?'约 ':'')+value].join(' · '):'未披露';
  }
  async function details(event){return (await load('deal-'+event.id.slice(0,2)))[event.id];}
  async function signals(s,relatedFunds){
    const results=[];
    const inScope=relatedFunds.filter(f=>!s.selected||f.id===s.selected);
    if(!s.requested.sector&&!s.requested.sub&&!s.stage&&!s.unsupported){
      const candidates=inScope.flatMap(f=>(f.statusFacts||[]).filter(x=>x.kind==='lp-commitment'&&validDate(x.date)&&x.date>=daysEarlier(s.today,180)&&x.date<=s.today&&(!s.start||x.date>=s.start)).map(x=>({fund:f,fact:x}))).sort((a,b)=>b.fact.date.localeCompare(a.fact.date));
      if(candidates.length){
        const {fund,fact}=candidates[0];
        results.push({title:'具名 LP 签署认缴',fact:fund.name+'：'+[fact.label,fact.paidStatus].filter(Boolean).join('，')+'。',date:fact.date,
          meaning:'该协议提供了核实本期募集进度的依据。',next:'向 GP 核实首关、已调用及实缴金额，再判断本轮的资金窗口。',
          links:[[fact.date+' 签约披露',fact.originalSource||fact.source],[fact.asOf+' 最近佐证',fact.source]],fundId:fund.id});
      }
    }
    const within=s.scoped.filter(e=>validDate(e.date)&&e.date>=daysEarlier(s.today,89)&&e.date<=s.today);
    for(const last of within){
      const earlier=s.scoped.find(other=>other.companyId===last.companyId&&validDate(other.date)&&other.date<last.date&&other.stage&&last.stage&&other.stage!==last.stage);
      if(!earlier)continue;
      const [a,b]=await Promise.all([details(last),details(earlier)]);
      const participates=d=>d?.parties?.some(([,href])=>keyOf(href)===s.legalId)&&d.sources?.length;
      if(!participates(a)||!participates(b))continue;
      results.push({title:'同一公司再次出现具名投资',date:last.date,
        fact:s.legalName+'参与'+last.name+'的'+earlier.stage+'（'+earlier.date+'）和'+last.stage+'（'+last.date+'）。',
        meaning:'两次记录指向同一家公司，可作为跟进既有项目的线索。',next:'核实此次参与金额，以及同方向新项目的预算是否单列。',
        links:[[earlier.date+' '+earlier.stage,earlier.eventHref],[last.date+' '+last.stage,last.eventHref],['最近事件原始来源',a.sources[0]]],events:[earlier,last]});
      break;
    }
    return results;
  }
  return {scope,filters,details,signals,formatAllocation,keyOf,legalRows};
})();
