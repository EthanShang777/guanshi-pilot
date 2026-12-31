/* Institution participation stays keyed to the named legal investor and independent deal ID. */
const institutionPortfolio = (() => {
  const excluded=new Set(['股权转让','介绍上市','拟增资', '股改折股', '资产作价','多轮汇总','母公司上市','架构调整','持股披露']);
  const keyOf=href=>/[?&]id=([a-f0-9]{24})(?:&|$)/.exec(href||'')?.[1]||'';
  const validDate=date=>/^\d{4}-\d{2}-\d{2}$/.test(date||'');
  function dateBounds(date){
    if(validDate(date))return [date,date];
    if(/^\d{4}-\d{2}$/.test(date||'')){
      const [year,month]=date.split('-').map(Number);
      if(month>=1&&month<=12)return [date+'-01',new Date(Date.UTC(year,month,0)).toISOString().slice(0,10)];
    }
    if(/^\d{4}$/.test(date||''))return [date+'-01-01',date+'-12-31'];
    return ['','9999-12-31'];
  }
  function firstParticipation(history,end){
    const eligible=history.filter(e=>dateBounds(e.date)[0]<=end);
    if(!eligible.length)return {};
    const earliestEnd=eligible.map(e=>dateBounds(e.date)[1]).sort()[0];
    const possible=eligible.filter(e=>dateBounds(e.date)[0]<=earliestEnd);
    const dates=new Set(possible.map(e=>e.date)),stages=new Set(possible.map(e=>e.stage||''));
    return {firstDate:dates.size===1?[...dates][0]:'',stage:stages.size===1?[...stages][0]:''};
  }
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
  async function scope(id,archive,roles,params,opening){
    const funds=[...(roles.managed||[]),...(roles.related||[])].filter(f=>f.id!==id);
    const selected=params.get('vehicle')||'';
    const fund=funds.find(f=>f.id===selected);
    const legalId=fund?.id||id;
    const unsupported=Boolean(selected&&!fund);
    const raw=unsupported?null:fund?(await load('institution-'+legalId.slice(0,2)))[legalId]:archive;
    const all=legalRows(raw), ids=[...new Set(all.map(e=>e.companyId))];
    const historic=params.get('classification')==='historical';
    const productAxis=params.get('classification')==='product';
    // Published views contain only the companies referenced by this institution shard.
    // Old snapshots, mixed caches and incomplete views use the full archive.
    const version=document.querySelector('meta[name="portfolio-version"]')?.content;
    let projection;
    if(version&&legalId===id&&opening?.revision===version&&opening.map?.revision===version&&
       ids.every(k=>opening.companies?.[k]&&opening.primary?.[k]))projection=opening;
    if(all.length&&version&&!projection){
      try{
        const read=async key=>{
          const response=await fetch('delivery/'+key+'.json?v='+encodeURIComponent(version));
          if(!response.ok)throw Error();
          return response.json();
        };
        const [map,part]=await Promise.all([read('classification'),read('portfolio-'+legalId.slice(0,2))]);
        if(map.revision===version&&part.revision===version&&ids.every(k=>part.companies[k]&&part.primary[k])){
          projection={map,...part};
        }
      }catch{/* Network failure: fall back to the complete classification. */}
    }
    const [paths,map]=all.length?await Promise.all([industryLayout.companyPaths(ids,projection,productAxis?'product':'investment'),projection?.map||industryLayout.mapping()]):[new Map(),null];
    const today=currentShanghaiDay();
    const mode=params.get('mode')==='event'?'event':'company';
    const end=validDate(params.get('end'))&&params.get('end')<today?params.get('end'):today;
    const range=params.get('time')||'';
    const days=({'90':90,'365':365,'730':730,'近两年':730})[range];
    const invalidPeriod=Boolean(range&&!days);
    const start=validDate(params.get('start'))?params.get('start'):days?daysEarlier(end,days-1):'';
    const requested=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'',!historic&&map?.primaryVersion);
    const stage=params.get('stage')||'';
    const roots=new Set(), rows=new Map(), histories=new Map(),scoped=[];
    for(const event of all){
      const current=paths.get(event.companyId)||{};
      event.historicSub ||= map?.eventDirections?.[event.id]||'';
      const past=industryLayout.classify(map,event.historicRoot,event.historicSub);
      const path=historic?past:current;
      const root=path?.root||'待归类', group=path?.group||'待细分',direction=path?.direction||'';
      event.name=current.name||event.name;
      Object.assign(event,{root,group,direction,raw:path?.raw||'',tags:path?.tags||[]});
      const [dateStart,dateEnd]=dateBounds(event.date);
      if(dateStart>end)continue;
      if(!histories.has(event.companyId))histories.set(event.companyId,[]);
      histories.get(event.companyId).push(event);
      if(invalidPeriod||start&&dateStart<start||(start||params.has('end'))&&dateEnd>end||stage&&stage!==event.stage)continue;
      roots.add(root);
      if(requested.sector&&requested.sector!==root)continue;
      if(requested.sub&&![group,direction,event.raw,...event.tags].includes(requested.sub)&&
        !(historic&&sectorFilter.matches(requested,event.historicRoot,event.historicSub,event.historicBranches)))continue;
      scoped.push(event);
      const key=event.companyId;
      if(!rows.has(key))rows.set(key,{id:event.companyId,name:event.name,href:event.href,root,group,direction,
        registeredName:current.registeredName,location:current.location,events:[],latest:event.date,stage:event.stage});
      rows.get(key).events.push(event);
    }
    for(const row of rows.values()){
      const history=histories.get(row.id);
      row.history=history;
      Object.assign(row,firstParticipation(history,end));
      if(historic){
        const paths=new Set(row.events.map(e=>[e.root,e.group,e.direction].join('|')));
        if(paths.size>1){row.root=new Set(row.events.map(e=>e.root)).size===1?row.root:'待归类';row.group='主方向待定位';row.direction='';}
      }
    }
    if(mode==='company'&&!historic&&!productAxis)await confirmGroupNames(rows,version);
    return {funds,selected,legalId,hasCoInvestors:raw?.hasCoInvestors,legalName:fund?.name||archive?.name||roles.name,unsupported,missingFund:!!fund&&!raw,
      requested,historic,productAxis,range,start,end,today,mode,stage,roots:[...roots].sort(),all,scoped,rows:[...rows.values()],fund};
  }
  function filters(host,s,local){
    const fields=document.createElement('div');fields.className='iw-portfolio-filters';
    const advanced=document.createElement('details'),summary=document.createElement('summary');
    summary.textContent='更多筛选'+([s.historic?'事件发生时':s.productAxis?'产品形态':'',s.selected?s.legalName:''].filter(Boolean).map(v=>' · '+v).join(''));advanced.append(summary);
    function select(label,key,items,selected,clear={},parent=fields){
      const box=document.createElement('label');box.textContent=label;
      const input=document.createElement('select');input.setAttribute('aria-label',label);
      if(selected&&!items.some(([v])=>v===selected))items.push([selected,selected]);
      for(const [v,name] of items)input.add(new Option(name,v));
      input.value=selected;input.onchange=()=>location.assign(local({...clear,[key]:input.value,companyEvents:null,showEvent:null}));
      box.append(input);parent.append(box);
    }
    select('分类口径','classification',[['','投资赛道'],['product','产品形态'],['historical','事件发生时']],s.historic?'historical':s.productAxis?'product':'',{sub:null,sector:null},advanced);
    select('投资时间','time',[['','全部时间'],['90','近90天'],['365','近一年'],['730','近两年']],s.range==='近两年'?'730':s.range,{start:null,end:null});
    if(s.funds.length||s.selected)select('参与主体','vehicle',[['','本机构具名'],...s.funds.map(f=>[f.id,f.name])],s.selected,{},advanced);
    select('赛道','sector',[['','全部赛道'],...s.roots.map(n=>[n,n])],s.requested.sector,{sub:null});
    fields.append(advanced);host.append(fields);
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
  const peersFor = s=>s.hasCoInvestors?load('co-investors-'+s.legalId.slice(0,2)):Promise.resolve({});
  // Reviewed control relationships only. Never rewrite company IDs or deal ownership.
  const controlGroups=[
    ['Sand.ai', 'https://disc.static.szse.cn/download/disc/disk03/finalpage/2026-10-19/a2baa593-b66e-4bd9-b92b-fd9c6ef7729a.PDF#page=4',
      [['a1ca10cbe90ea103401d3c83','Sand.ai','Sandai Holdings Limited'],['f6f858a17e7c5ccdf501a2ce','Sand AI','北京三呆科技有限公司'],
       ['f9d0a3641200475b9c54efff','上海三呆科技有限公司','上海三呆科技有限公司']]],
    ['中国石化集团','https://ssc.sinopec.com/sosc/content_file/tzzgx/lsbg/2026/6/1519987152111271936_file_2.pdf#page=7',
      [['343fa4d3e45c01321619abc0','中国石油化工集团有限公司','中国石油化工集团有限公司'],['675afa1763b7fbd2807f33c1','中国石化','中国石油化工股份有限公司']]]
  ];
  function matchingGroup(keys,rows){
    const paths=new Map();
    for(const key of keys){
      const [id,name,legal]=key,r=rows.get(id);
      if(!r||r.name!==name||keyOf(r.href)!==id||(r.registeredName&&r.registeredName!==legal))continue;
      const path=JSON.stringify([r.root,r.group]);
      if(!paths.has(path))paths.set(path,[]);
      paths.get(path).push(key);
    }
    return [...paths.values()].find(group=>group.length>=2)||[];
  }
  async function confirmGroupNames(rows,version){
    const checks=[];
    for(const [,,keys] of controlGroups){
      for(const [id,name,legal] of matchingGroup(keys,rows)){
        const row=rows.get(id);
        if(row.registeredName)continue;
        checks.push((async()=>{
          try{
            const response=await fetch('records/company-'+id.slice(0,2)+'.json?v='+encodeURIComponent(version||''),{signal:AbortSignal.timeout(4000)});
            if(!response.ok)return;
            const co=(await response.json())[id];
            if(co&&!co.redirect&&!co.identityWarning&&co.name===name&&(co.registeredName||co.name)===legal)row.registeredName=legal;
          }catch{/* Preserve separate company rows when ownership cannot be checked. */}
        })());
      }
    }
    await Promise.all(checks);
  }
  function layoutRows(scope,selected){
    const {rows,mode,historic,productAxis,end}=scope;
    if(mode!=='company'||historic||productAxis||rows.length<2)return rows;
    const byId=new Map(rows.map(r=>[r.id,r]));
    for(const [label,source,keys] of controlGroups){
      const members=matchingGroup(keys,byId).map(([id,name,legal])=>{
        const r=byId.get(id);
        return r&&r.name===name&&r.registeredName===legal&&keyOf(r.href)===id?{...r,legal}:null;
      }).filter(Boolean);
      if(members.length<2||members.some(r=>r.root!==members[0].root||r.group!==members[0].group))continue;
      const history=members.flatMap(r=>r.history),events=members.flatMap(r=>r.events);
      if(new Set(history.map(e=>e.id)).size!==history.length)continue;
      const first=firstParticipation(history,end);
      const leader=members.find(r=>r.id===selected)||members[0];
      for(const m of members)byId.delete(m.id);
      byId.set(leader.id,{...leader,...first,history,events,members,source,name:label+'（集团）',
        latest:members.map(m=>m.latest).sort().at(-1),registeredName:'',location:'',
        direction:members.every(r=>r.direction===leader.direction)?leader.direction:''});
    }
    return [...byId.values()];
  }
  return {layoutRows,scope,filters,details,signals,peersFor,formatAllocation,keyOf,legalRows};
})();
