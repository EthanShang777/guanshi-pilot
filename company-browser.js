(()=>{
  const {el,link,timeline}=companyHistory;
  const root=document.querySelector('.company-catalog'),input=root.querySelector('input');
  const [select,basis]=root.querySelectorAll('select'),sub=root.querySelector('[list]'),options=root.querySelector('datalist');
  const list=root.querySelector('#company-results'),status=root.querySelector('[role=status]');
  const [prev,next]=root.querySelectorAll('nav button'),cache=new Map();
  if(window.guanshiFirst)cache.set('company-summary-0',Promise.resolve(window.guanshiFirst));
  const compare=typeof investorCompare==='undefined'?null:investorCompare;
  compare?.mountTray(root.querySelector('.company-tools'));
  if(compare)list.querySelectorAll('.company-entry header').forEach(header=>{
    const name=header.querySelector('h2 a');
    if(name)header.append(compare.button(name.href,name.textContent));
  });
  const params=new URLSearchParams(location.search);
  input.value=params.get('q')||'';
  let choices,current;
  const historical=()=>basis.value==='historical';
  basis.value=params.get('basis')==='historical'?'historical':'current';
  sub.value=params.get('sub')||'';
  let page=Math.max(1,Number.parseInt(params.get('page'))||1),version=0,timer;
  const normalize=value=>value.normalize('NFKC').trim().toLowerCase();
  function load(name){
    if(!cache.has(name))cache.set(name,fetch('records/'+name+'.json?v='+root.dataset.revision).then(r=>{if(!r.ok)throw Error();return r.json();}).catch(e=>{cache.delete(name);throw e;}));
    return cache.get(name);
  }
  const names=new Map();
  async function candidates(q){
    const k=q.codePointAt(0)%256,revision=window.guanshiNames?.[k];
    if(!revision)return null;
    if(!names.has(k))names.set(k,fetch('delivery/directory-'+k+'.json?v='+revision).then(async res=>{
      const payload=res.ok&&await res.json();
      if(payload.revision!==revision||!Array.isArray(payload.data))throw Error();
      return payload.data;
    }).catch(()=>{names.delete(k);return null;}));
    return names.get(k);
  }
  function card([key,name,area,sector,day,stage,amount,parties,count,url,coverage]){
    const a=el('article');a.className='company-entry';
    const header=el('header'),h=el('h2');h.append(link('company.html?id='+key,name));header.append(h,el('small',[area,sector,coverage].filter(Boolean).join(' · ')));
    if(compare)header.append(compare.button(key,name));
    const main=el('div'),deal=url?link(url,[day,stage,amount].filter(Boolean).join(' · ')||'交易信息未列明'):el('p','档案暂无已收录融资');deal.className='company-deal';main.append(deal);
    if(parties.length){const p=el('p','投资方　');parties.forEach(([n,u],i)=>{if(i)p.append('、');p.append(link(u,n));});main.append(p);}
    const details=el('details');details.dataset.company=key;details.append(el('summary','交易记录 · '+count+' 笔'));a.append(header,main,details);return a;
  }
  list.addEventListener('toggle',async e=>{
    const d=e.target;if(!d.open||!d.dataset.company||d.dataset.busy)return;
    d.dataset.busy='1';const msg=el('p','正在读取…');d.append(msg);
    try{const k=d.dataset.company;const row=(await load('company-'+k.slice(0,2)))[k];msg.replaceWith(timeline(row));}
    catch{msg.textContent='读取失败，收起后可重试。';delete d.dataset.busy;d.addEventListener('toggle',()=>msg.remove(),{once:true});}
  },true);
  function directions(){
    const data=choices[basis.value],sector=select.value;
    const values=sector?(data[sector]||[]):[...new Set(Object.values(data).flat())];
    const term=normalize(sub.value);
    const shown=values.filter(n=>!term||normalize(n).includes(term)).slice(0,120);
    options.replaceChildren(...shown.map(n=>new Option(n,n)));
  }
  function industries(value){
    select.replaceChildren(new Option('全部赛道',''),...Object.keys(choices[basis.value]).sort().map(n=>new Option(n,n)));
    if(value)sectorFilter.setValue(select,value);
    directions();
  }
  async function start(){
    for(const el of [input,sub,select,basis,next])el.disabled=true;
    try{
      const initial=normalize(input.value);
      if(initial&&!historical())candidates(initial);
      if(!historical()&&(initial||page>1||params.has('sector')||sub.value))load('directory-current').catch(()=>{});
      [choices]=await Promise.all([load('directory-choices'),sectorFilter.prepare?.(params)]);
      const requested=params.get('sector')||'';
      if(requested&&!params.has('basis')&&!Object.hasOwn(choices.current,requested)&&Object.hasOwn(choices.historical,requested))basis.value='historical';
      industries(requested);
      for(const el of [input,sub,select,basis,next])el.disabled=false;
      if(input.value||requested||sub.value||page>1||historical())show();
      else next.disabled=Number(root.dataset.total)<=30;
    }catch{status.textContent='行业目录暂时无法读取，请刷新重试。';}
  }
  async function show(){
    const seq=++version,q=normalize(input.value),s=select.value,d=normalize(sub.value),old=historical();
    const request=sectorFilter.resolve(s,sub.value.trim());
    try{
      const [paths,subset]=await Promise.all([old?null:load('directory-current'),q&&!old?candidates(q):null]);
      if(!old)current=paths;
      if(seq!==version)return;
      const pathAt=i=>current.paths[current.lookup[i]];
      let ids,total=Number(root.dataset.total);
      if(q||s||d){
        const index=(old||q&&!subset)?await load('company-lookup'):null;
        ids=[];
        for(let j=0;j<(subset?subset.length:total);j++){
          const i=subset?subset[j][0]:j;
          if(q&&!(subset?subset[j][1].some(n=>n.includes(q)):[index[i][0],...index[i][1]].some(n=>normalize(n).includes(q))))continue;
          if(old){
            if((s||d)&&!index[i][3].some(path=>sectorFilter.matches(request,...path)||
               ((!s||path[0]===s)&&d&&normalize(path[1]).includes(d))))continue;
          }else{
            const [industry,...parts]=pathAt(i);
            if(s&&industry!==s||d&&!parts.some(v=>normalize(v).includes(d)))continue;
          }
          ids.push(i);
        }
        total=ids.length;
      }
      if(seq!==version)return;
      const pages=Math.max(1,Math.ceil(total/30));page=Math.min(page,pages);
      const start=(page-1)*30,selection=ids?ids.slice(start,start+30):Array.from({length:Math.min(30,total-start)},(_,i)=>start+i);
      const rows=await Promise.all(selection.map(async i=>(await load('company-summary-'+Math.floor(i/30)))[i%30]));
      if(seq!==version)return;
      list.replaceChildren(...rows.map((r,i)=>{
        const copy=r.slice();copy[3]=old?'最近披露时 · '+(r[3]||'待归类'):pathAt(selection[i]).join(' / ');
        return card(copy);
      }));status.textContent=total?total.toLocaleString()+' 份档案 · 最近交易优先':'没有匹配的公司';
      prev.disabled=page<=1;next.disabled=page>=pages;
      const url=new URLSearchParams();if(old)url.set('basis','historical');if(q)url.set('q',input.value.trim());if(s)url.set('sector',s);if(d)url.set('sub',sub.value.trim());if(page>1)url.set('page',page);
      history.replaceState(null,'','companies.html'+(url.size?'?'+url:''));
    }catch{if(seq===version)status.textContent='加载失败，请刷新重试。';}
  }
  function filter(){page=1;version++;clearTimeout(timer);timer=setTimeout(show,150);}
  input.oninput=filter;sub.oninput=()=>{directions();filter();};
  select.onchange=()=>{sub.value='';directions();filter();};
  basis.onchange=()=>{sub.value='';industries('');filter();};
  prev.onclick=()=>{page--;show();root.scrollIntoView();};next.onclick=()=>{page++;show();root.scrollIntoView();};
  start();
})();
