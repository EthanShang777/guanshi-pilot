// Use this same synchronous form setup during parsing and in unbundled snapshots.
function setupArchiveForm(form){
  if(form.elements.days)return;
  document.body.classList.add('flow-finance');
  const span=document.createElement('label');span.textContent='披露时间';
  const range=document.createElement('select');range.name='days';
  for(const d of ['',7,30,90,180,365])range.add(new Option(d?'近 '+d+' 天':'全部时间',String(d)));
  const given=new URLSearchParams(location.search).get('days');
  if(given&&/^[1-9]\d{0,2}$/.test(given)&&Number(given)<=730&&![...range.options].some(o=>o.value===given))range.add(new Option('近 '+given+' 天',given));
  span.append(range);form.elements.year.closest('label').before(span);
  range.addEventListener('input',()=>{form.elements.year.value='';});
  form.elements.year.addEventListener('input',()=>{range.value='';});
  for(const k of ['company','investor'])form.elements[k].placeholder=k==='company'?'公司名称':'投资机构名称';
  form.querySelector('button[type="reset"]').textContent='清除';
  const args=new URLSearchParams(location.search);
  const extra=document.createElement('details'),label=document.createElement('summary');
  label.textContent='更多条件';extra.append(label);
  const advanced=['year','sub','stage','mode'];
  for(const key of advanced)extra.append(form.elements[key].closest('label'));
  form.append(extra);extra.open=advanced.some(k=>args.get(k));
}
// End synchronous form setup
(async()=>{
  const form=document.querySelector('#archive-form'), count=document.querySelector('#match-count'),list=document.querySelector('#matches');
  const keys=['company','investor','sector','year','stage','sub','mode','view'];
  const load=async (name,version='')=>{const res=await fetch('records/'+name+'.json'+(version?'?v='+version:''));if(!res.ok)throw Error();return res.json();};
  if(typeof faMatching!=='undefined' && new URLSearchParams(location.search).has('project')){
    await faMatching.start({form,count,list,load});
    return;
  }
  const compare=typeof investorCompare==='undefined'?null:investorCompare;
  compare?.mountTray(form);
  try{
    const work=typeof researchWorkspace!=='undefined'?researchWorkspace:null;
    const browse=!work&&location.pathname.endsWith('search.html');
    let cutoff='',through='';
    if(browse){
      setupArchiveForm(form);
      keys.push('days');
    }
    const args=work?.args||new URLSearchParams(location.search),cache=new Map();
    if(browse)await sectorFilter.prepare?.(args);
    const versionId=window.companySearch?.version;
    const seed=browse&&!keys.some(k=>k!=='days'&&args.get(k))&&window.guanshiPreview;
    if(seed)through=seed.through;
    const [meta,relations,primary]=seed?[seed.meta,seed.brands,seed.primary]:await Promise.all([
      load('manifest'), browse?load('institution-brands',versionId).catch(()=>({})): {},
      browse?load('answer-primary',versionId):null
    ]);
    const brandMap=data=>new Map(Object.values(data).map(([name,brand])=>[name,brand]));
    let brands=brandMap(relations),expanded,month;
    if(!work&&!browse){
      const extra=document.createElement('details'),label=document.createElement('summary');label.textContent='更多条件';extra.append(label);
      const advanced=['sub','stage','mode'];
      for(const key of advanced)extra.append(form.elements[key].closest('label'));
      form.append(extra);extra.open=advanced.some(k=>args.get(k));
    }
    // Preserve the original archive for explicit legacy filters and FA projects.
    const requested=args.get('sector');
    const useCurrent=primary&&(!requested||Object.hasOwn(primary.subs,requested))&&
      (!args.get('sub')||primary.subs[requested]?.includes(args.get('sub')));
    if(useCurrent){meta.sectors=Object.keys(primary.subs);meta.subs=primary.subs;}
    const excluded=work?await work.prepare(meta):new Set();
    const route=work?'workspace.html':'search.html';
    for(const [key,items] of [['year',meta.years],['sector',meta.sectors]])for(const s of items)form.elements[key].add(new Option(s,s));
    function directions(sector){
      const select=form.elements.sub;
      const options=sector ? meta.subs[sector]||[] : [...new Set(Object.values(meta.subs).flat())].sort();
      select.replaceChildren(new Option('全部方向',''),...options.map(n=>new Option(n,n)));
    }
    const legacyProject = work && args.get('client') && args.get('sector') === '机器人' && !args.get('sub') && !args.get('adjacent');
    const initial=sectorFilter.resolve(legacyProject?'机器人与自动化':args.get('sector')||'',args.get('sub')||'',useCurrent);
    directions(initial.sector);
    const nameKey=s=>s.normalize('NFKC').replace(/\s/g,'').toLowerCase();
    const aliases=meta.institutionAliases||{};
    const matchesInvestor=(name,query)=>nameKey(name).includes(query)||
      (brands.has(name)&&nameKey(brands.get(name)).includes(query))||
      (Object.hasOwn(aliases,name)&&aliases[name].some(alias=>nameKey(alias).includes(query)));
    form.elements.sector.addEventListener('input',()=>directions(form.elements.sector.value));
    const table=list.closest('table'), headings=table.tHead.rows[0], original=headings.cloneNode(true);
    const columns=document.createElement('colgroup');
    for(let i=0;i<4;i++)columns.append(document.createElement('col'));
    if(work)table.parentElement.setAttribute('aria-busy','true');
    const normalize=s=>s.toLowerCase().replace(/series|轮|融资|[\s-]/g,'');
    const family=s=>normalize(s).replace(/^pre/,'').replace(/[+0-9]+$/,'');
    function matchRound(value, query, mode){
      if(!query)return true;
      if(!mode&&query==='定增'&&globalThis.isPlacement)return globalThis.isPlacement(value);
      if(mode==='exact')return normalize(value)===normalize(query);
      if(mode==='family')return family(value)===family(query);
      return value.toLowerCase().includes(query);
    }
    function anchor(title,href){const a=document.createElement('a');a.textContent=title;a.href=href;return a;}
    // Same public key as publish_master. Only hash distinct names on the visible page.
    async function institutionId(name){
      const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode('institution'+name));
      return Array.from(new Uint8Array(digest).slice(0,12),v=>v.toString(16).padStart(2,'0')).join('');
    }
    function renderParties(cell,names,ids){
      if(!names.length)return;
      const append=(host,n,label)=>{
        const id=ids.get(n);
        host.append(id?anchor(label,'institution.html?id='+id):document.createTextNode(label));
      };
      cell.replaceChildren();
      const extra=document.createElement('details'), toggle=document.createElement('summary'), rest=document.createElement('div');
      names.forEach((n,i)=>{
        const host=i<2?cell:rest;
        if(i!==0&&i!==2)host.append('、');
        append(host,n,brands.has(n)?brands.get(n)+' · '+n:n);
      });
      if(names.length>2){
        toggle.textContent='另 '+(names.length-2)+(names.slice(2).some(n=>!ids.has(n))?' 项':' 家');
        extra.append(toggle,rest);cell.append(extra);
      }
    }
    function latestCase(cell,row){
      cell.className='latest-case';
      const link=anchor(row[1],row[11]);
      link.className='case-name';cell.append(link);
      const facts=document.createElement('small');facts.className='case-facts';
      if(row[3]){
        const day=document.createElement('time');day.className='case-date';day.textContent=row[3];
        if(/^\d{4}(?:-\d{2}){0,2}$/.test(row[3]))day.dateTime=row[3];
        facts.append(day);
      }
      const stage=anchor(row[5]||'事件详情','deal.html?id='+row[0]);
      stage.className='case-round';facts.append(stage);
      if(facts.childElementCount)cell.append(facts);
    }
    function formatMoney(cell){
      const text=cell.textContent;
      const amount=/(?:[A-Z]{0,3}[$€£¥]\s*)?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?: *万亿| *[亿万千])?(?: *(?:人民币|美元|欧元|日元|港元|港币|英镑|韩元|加元|澳元|元|million|billion))?/gi;
      let pos=0;
      cell.replaceChildren();cell.className='money';
      for(const match of text.matchAll(amount)){
        const unit=document.createElement('span');unit.textContent=match[0];
        cell.append(text.slice(pos,match.index),unit);
        pos=match.index+match[0].length;
      }
      cell.append(text.slice(pos));
    }
    keys.filter(k=>!['sector','sub'].includes(k)).forEach(k=>form.elements[k].value=args.get(k)||'');
    sectorFilter.setValue(form.elements.sector,initial.sector);
    sectorFilter.setValue(form.elements.sub,initial.sub);
    let page=Math.max(1,parseInt(args.get('page'))||1),version=0,timer;
    async function show(){
      const seq=++version, values=keys.map(k=>form.elements[k].value.trim().toLowerCase());
      const [company,investor,sector,year,stage,sub,mode,view]=values;
      const directory=window.companySearch;
      const companyQuery=nameKey(directory?.headlineCompany(company)||company);
      const days=browse?Number(form.elements.days.value):0;
      const filtering=values.some(Boolean), found=[];
      let pending=0;
      const scope=sectorFilter.resolve(form.elements.sector.value,form.elements.sub.value,useCurrent);
      const investorQuery=nameKey(investor);
      const adjacent=work?.scope({...scope,view,hasConditions:Boolean(company||investor||scope.sector||scope.sub||year||stage)});
      if(work)table.parentElement.setAttribute('aria-busy','true');
      count.textContent='正在检索…';
      try{
        const preview=useCurrent&&!filtering&&!days&&page===1&&Object.keys(primary.preview||{}).length;
        let recent=null;
        if(seed?.recent&&days>0&&days<=30&&!year&&!investor){
          try{
            month??=fetch('delivery/month.json?v='+seed.recent).then(async response=>{
              if(!response.ok)throw Error();
              const data=await response.json();
              if(data.revision!==seed.recent||data.through!==through||!data.rows?.every(row=>data.paths[row[11].split('?id=')[1]]))throw Error();
              return data;
            }).catch(error=>{month=null;throw error;});
            recent=await month;
          }catch{/* Fall back to annual archives. */}
          if(seq!==version)return;
        }
        if(seed&&!preview&&!recent){
          // Broader queries and pagination need complete aliases and brand coverage.
          expanded??=Promise.all([load('manifest'),load('institution-brands',versionId)])
            .catch(e=>{expanded=null;throw e;});
          const [full,allBrands]=await expanded;
          if(seq!==version)return;
          Object.assign(aliases,full.institutionAliases||{});
          brands=brandMap(allBrands);
        }
        if(days){
          if(!through)through=(await load('today')).through;
          if(seq!==version)return;
          cutoff=new Date(Date.parse(through)-(days-1)*86400000).toISOString().slice(0,10);
        }
        const slices=browse&&!year&&globalThis.archiveSlices;
        const lookup=slices&&(slices.terms.includes(investorQuery)?'roles':
          !mode&&(stage==='定增'||stage==='定向增发'||stage==='定向发行')?'placements':'');
        function cached(key,revision){
          if(!cache.has(key))cache.set(key,load(key,revision).catch(e=>{cache.delete(key);throw e;}));
          return cache.get(key);
        }
        // Old snapshots or a temporarily unavailable slice still have the complete annual archive.
        let subset=preview&&seed?seed.rows:recent?.rows;
        if(lookup&&!subset){
          try{subset=await cached('archive-'+lookup,slices.versions[lookup]);}catch{}
          if(seq!==version)return;
        }
        let years=year?[form.elements.year.value]:meta.years;
        if(!subset&&!year&&companyQuery.length>=2&&directory?.version){
          try{
            const matches=await directory.matchingNames(companyQuery);
            if(matches){
              const eligible=new Set(matches.flatMap(r=>r[3]));
              years=years.filter(y=>eligible.has(String(y)));
            }
          }catch{/* Fall back to all annual files if the optional company index is unavailable. */}
          if(seq!==version)return;
        }
        const direct=recent?.paths||primary?.preview;
        let index=useCurrent&&!preview&&!recent?await cached('primary-index',primary.revision):null;
        if(seq!==version)return;
        const selected=subset?[null]:years.filter(y=>!days||(y>=cutoff.slice(0,4)&&y<=through.slice(0,4)));
        for(const [position,y] of selected.entries()){
          // Read ahead only for exhaustive filters. Keep the original archive order.
          if(filtering&&!subset)for(const next of selected.slice(position,position+4)){
            cached('search-'+next,directory?.version).catch(()=>{});
          }
          const rows=subset||await cached('search-'+y,directory?.version);if(seq!==version)return;
          for(const source of rows){
            let r=source;
            if(preview&&found.length>=24)break;
            if(useCurrent){
              const k=source[11].split('?id=')[1];
              if(!index&&!direct[k])index=await cached('primary-index',primary.revision);
              const v=index?index.paths[index.lookup[k]]:direct[k];
              if(!v)throw Error('行业索引需要刷新');
              if(scope.sector&&v[1]!==scope.sector){
                if(v[1]==='待归类'&&!view&&(!days||(/^\d{4}-\d\d-\d\d$/.test(r[3])&&r[3]>=cutoff&&r[3]<=through))&&
                   (!companyQuery||[r[1],...r[2]].some(n=>nameKey(n).includes(companyQuery)))&&
                   (!investorQuery||r[7].some(n=>matchesInvestor(n,investorQuery)))&&matchRound(r[5]||'',stage,mode))pending++;
                continue;
              }
              r=source.slice();r[4]=v[1];r[9]=v[2]==='待细分'?'':v[2];r[12]=[];
              if(r[9] && v[3] && v[3]!==r[9] && v[3]!==r[4])r.currentLeaf=v[3];
            }
            if(days&&(!/^\d{4}-\d\d-\d\d$/.test(r[3])||r[3]<cutoff||r[3]>through))continue;
            if(companyQuery && ![r[1],...r[2]].some(n=>nameKey(n).includes(companyQuery)) ||
               investorQuery && !r[7].some(n=>matchesInvestor(n,investorQuery)) ||
               !sectorFilter.matches(scope,r[4],r[9]||'',r[12]) || !matchRound(r[5]||'',stage,mode))continue;
            if(adjacent && (!r[9]||r[9]===adjacent))continue;
            found.push(r);
          }
          if(!filtering && found.length>=page*24)break;
        }
        const grouped=new Map();
        if(view)for(const r of found){
          const parties=view==='companies'?[[r[11],r[1]]]:r[7].map(n=>[n,n]);
          for(const [key,name] of parties){
            if(view==='institutions' && (globalThis.isInvestorRole?.(name) || excluded.has(name) || investorQuery && !matchesInvestor(name,investorQuery)))continue;
            if(!grouped.has(key))grouped.set(key,{name,key,rows:[],companies:new Set()});
            const group=grouped.get(key);group.rows.push(r);group.companies.add(r[11]);
          }
        }
        const groups=[...grouped.values()].sort((a,b)=>b.companies.size-a.companies.size||b.rows.length-a.rows.length);
        const n=view?groups.length:filtering?found.length:meta.events,pages=Math.max(1,Math.ceil(n/24));page=Math.min(page,pages);
        const q=new URLSearchParams();for(const k of keys)if(form.elements[k].value)q.set(k,form.elements[k].value);
        if(work)for(const key of ['question','client','adjacent'])if(args.has(key))q.set(key,args.get(key));
        if(page>1)q.set('page',page);history.replaceState(history.state,'',route+(q.size?'?'+q:''));
        const type=view==='companies'?'公司':view==='institutions'?'机构':'交易';
        const filters=keys.filter(k=>!['view','mode'].includes(k)).map(k=>k==='days'&&days?cutoff+' 至 '+through:form.elements[k].value).filter(Boolean).join(' · ');
        const resultText=(n ? n.toLocaleString()+(view?' 家'+type:' 笔交易')+' · 第 '+page+' / '+pages+' 页' : '没有匹配的'+type)+(!work&&filters?'　'+filters:'');
        const visible=view?[]:found.slice((page-1)*24,page*24);
        const names=[...new Set(visible.flatMap(r=>r[7]))].filter(n=>!globalThis.isInvestorRole?.(n));
        const ids=new Map(await Promise.all(names.map(async n=>[n,globalThis.crypto?.subtle?await institutionId(n):null])));
        if(seq!==version)return;
        list.replaceChildren();
        if(browse)table.classList.toggle('flow-group',!!view);
        if(work){
          table.classList.toggle('grouped-results',!!view);
          if(view)table.prepend(columns);else columns.remove();
        }
        headings.replaceChildren(...[...original.cells].map(c=>c.cloneNode(true)));
        if(view){
          headings.replaceChildren();
          for(const title of [view==='companies'?'公司':'机构','匹配交易','最近案例',...(work?['清单']:[])]){
            const th=document.createElement('th');th.scope='col';th.textContent=title;headings.append(th);
          }
          for(const g of groups.slice((page-1)*24,page*24)){
            const r=g.rows[0];
            let href=g.key;
            if(view==='institutions'){
              const id=await institutionId(g.name);
              if(seq!==version)return;
              href='institution.html?'+new URLSearchParams({id,sector:form.elements.sector.value,sub:form.elements.sub.value});
            }
            const tr=list.insertRow(), nameCell=document.createElement('th');
            nameCell.scope='row';
            if(view==='institutions'&&brands.has(g.name)){
              nameCell.append(document.createTextNode(brands.get(g.name)+' · '));
            }
            nameCell.append(anchor(g.name,href));tr.append(nameCell);
            if(compare && view==='companies')nameCell.append(compare.button(href,g.name));
            if(work && view==='companies')work.evidence(nameCell,href);
            const matches=tr.insertCell();matches.textContent=g.rows.length+' 笔';
            if(view==='institutions'){
              if(work){
                const companyCount=document.createElement('span');companyCount.textContent=g.companies.size+' 家公司';matches.append(companyCount);
              }else matches.append(' · '+g.companies.size+' 家公司');
            }
            const latest=tr.insertCell();
            latestCase(latest,r);
            if(work)tr.insertCell().append(work.pick({name:g.name,href,reason:[r[9],r[1],r[5],r[3]].filter(Boolean).join(' · ')}));
          }
        }else for(const r of visible){
          const tr=document.createElement('tr'), company=document.createElement('th'), a=document.createElement('a');
          company.scope='row';a.href=r[11];a.textContent=r[1];company.append(a);tr.append(company);
          if(compare)company.append(compare.button(r[11],r[1]));
          for(const value of [r[10],r[3],r[5],r[6],r[7].join('、'),r[8],[r[4],r[9]].filter(Boolean).join(' / ')]){
            tr.insertCell().textContent=value||'未记录';
          }
          tr.cells[3].replaceChildren(anchor(r[5]||'轮次待核实','deal.html?id='+r[0]));
          if(work){
            formatMoney(tr.cells[4]);formatMoney(tr.cells[6]);
            if(r[7].length)tr.cells[5].replaceChildren(...r[7].map((name,index)=>{
              const party=ids.get(name)?anchor(name,'institution.html?id='+ids.get(name)):document.createElement('span');
              party.className='party-name';
              party.textContent=name+(index===r[7].length-1?'':'、');return party;
            }));
          }
          if(browse){
            const parts=tr.cells[5];
            globalThis.researchUpdates?.matches('deal',r[0]).then(items=>{
              if(!items.length||!company.isConnected)return;
              const ref=anchor('研究进展',items[0].href);
              ref.className='flow-profile';ref.title=items[0].title;company.append(ref);
            });
            if(!r[7].length)parts.textContent='投资方待核实';
            renderParties(parts,r[7],ids);
            tr.cells[4].textContent=r[6]||'金额待核实';
            tr.cells[2].textContent=r[3]||'日期未披露';
          }
          if(r[9]){
            const next=new URLSearchParams(q);next.delete('page');next.set('sector',r[4]);next.set('sub',r[9]);
            tr.lastElementChild.replaceChildren(document.createTextNode(r[4]+' / '),anchor(r[9],route+'?'+next));
            if(r.currentLeaf)tr.lastElementChild.append(' / '+r.currentLeaf);
          }
          list.append(tr);
        }
        if(browse)for(const tr of list.rows){
          Array.from(tr.cells).forEach((cell,i)=>{cell.dataset.label=headings.cells[i].textContent;if([1,6].includes(i)&&cell.textContent==='未记录')cell.classList.add('flow-empty');});
        }
        document.querySelector('#prev').disabled=page<=1;document.querySelector('#next').disabled=page>=pages;
        count.textContent=resultText;
        if(browse&&pending&&!n){
          const unknown=new URLSearchParams(q);
          unknown.set('sector','待归类');unknown.delete('page');unknown.delete('sub');
          count.append('　',anchor('另有 '+pending+' 笔行业待归类，查看全部',route+'?'+unknown));
        }
        if(browse&&view==='companies')count.append('　',anchor('浏览公司档案','companies.html'));
        if(browse&&!view&&visible.length&&visible.every(r=>!r[8]||r[8]==='未记录')){
          const toggle=document.createElement('button');toggle.type='button';toggle.className='valuation-toggle';
          const col=[headings.cells[6],...Array.from(list.rows,r=>r.cells[6])];
          let expanded=false;
          const change=()=>{
            for(const el of col)el.hidden=!expanded;
            toggle.textContent=expanded?'收起估值列':'本页估值未记录 · 展开';
            toggle.setAttribute('aria-expanded',String(expanded));
          };
          change();toggle.onclick=()=>{expanded=!expanded;change()};count.append('　',toggle);
        }
        if(browse&&history.state?.financeOffset>0){
          const y=history.state.financeOffset;
          history.replaceState({...history.state,financeOffset:0},'');
          requestAnimationFrame(()=>window.scrollTo(0,y));
        }
        if(work)table.parentElement.hidden=!n;
      }catch{if(seq===version)count.textContent='数据加载失败，请刷新重试。';}
      finally{if(work&&seq===version)table.parentElement.setAttribute('aria-busy','false');}
    }
    if(browse)window.addEventListener('pagehide',()=>history.replaceState({...history.state,financeOffset:window.scrollY},''));
    function update(){page=1;version++;clearTimeout(timer);timer=setTimeout(show,200);}
    form.oninput=update;form.onreset=()=>{
      const display=form.elements.view.value;
      setTimeout(()=>{if(work)form.elements.view.value=display;directions('');update();});
    };form.onsubmit=e=>{e.preventDefault();update();};
    async function flip(delta){page+=delta;await show();if(browse)count.scrollIntoView({block:'start'});}
    document.querySelector('#prev').onclick=()=>flip(-1);document.querySelector('#next').onclick=()=>flip(1);
    show();
  }catch{count.textContent='索引加载失败，请刷新重试。';}
})();
