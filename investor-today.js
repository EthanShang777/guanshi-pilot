// The complete event list lives in search.html. Keep this preview public and bounded.
(() => {
  const host = document.getElementById('flow-latest');
  if (!host) return;
  const element = (tag,text) => Object.assign(document.createElement(tag),{textContent:text||''});
  const link = (text,href) => Object.assign(element('a',text),{href});
  const format = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'});
  const today = format.format(new Date());
  const title=document.querySelector('main>.hero');
  const edition=document.getElementById('brief-leads')?.dataset.edition;
  const label=edition ? (edition===today?'':'上次更新 ')+edition.slice(5).replace('-',' 月 ')+' 日':'按披露日期整理';
  if(title){const date=element('time',label);date.className='desk-day';date.hidden=document.getElementById('investor-workbench')?.classList.contains('show-watches');title.append(date);}

  function legacy(){
    if(!['#funding-edition','#edition-deals','#edition-research'].includes(location.hash))return;
    const days=new URLSearchParams(location.search).get('range')==='30'?30:7;
    location.replace(location.hash==='#edition-research'?'reports.html#archive':'search.html?days='+days);
  }
  legacy();window.addEventListener('hashchange',legacy);
  async function preview(){
    try {
      const read=async key=>{
        const response=await fetch('records/'+key+'.json');
        if(!response.ok)throw Error();
        return response.json();
      };
      const manifest=await read('today');
      const start=new Date(Date.parse(manifest.through)-6*86400000).toISOString().slice(0,10);
      const days=manifest.days.filter(d=>d>=start&&d<=manifest.through).sort().reverse();
      const week=await Promise.all(days.map(d=>manifest.week?.[d]||read('today-'+d)));
      const rows=week.flatMap((items,i)=>items.filter(r=>r.kind==='融资').map(r=>({...r,day:days[i]})));
      host.replaceChildren();
      for(const row of rows.slice(0,3)){
        const item=link('',row.href);
        item.append(element('strong',row.title),element('small',[row.stage,row.amount].filter(Boolean).join(' · ')||'金额未披露'),
          element('time',row.day.slice(5).replace('-','.')));
        host.append(item);
      }
      host.dataset.empty=String(!rows.length);
      if(!rows.length)host.append(element('p','近 7 天暂无已收录的融资披露。'));
      window.investorBrief?.edition(rows);
    }catch{
      const retry=element('button','重新读取');
      retry.onclick=preview;host.replaceChildren(element('p','最新融资暂时无法读取。'),retry);
    }
  }
  preview();
  function startTracking(){
    if(!window.watchWork)return;
    const tracking=document.getElementById('today-tracking');
    const update=()=>watchWork.panel(tracking,{
      manage:document.getElementById("watch-manage"),groupEdits:true,foldObjects:true,hideEmpty:true,
      onDisplay:state=>window.investorBrief?.changes(state),
    }).catch(()=>{
      const retry=element('button','重新读取');retry.onclick=update;
      tracking.replaceChildren(element('p','关注记录暂时无法读取。'),retry);
    });
    update();
    let refreshTimer;
    faStore.subscribe(change=>{
      if(change.trackingOnly || (!['watch','judgment'].includes(change.recordKind) && change.kind!=='import'))return;
      clearTimeout(refreshTimer);refreshTimer=setTimeout(update,200);
    });
    window.addEventListener('pageshow',event=>{if(event.persisted)update();});
  }
  if(document.readyState==='complete')startTracking();
  else document.addEventListener('DOMContentLoaded',startTracking,{once:true});
})();
