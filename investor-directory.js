(() => {
  const app=document.getElementById('investor-directory');
  if(!app)return;
  const find=s=>app.querySelector(s), form=find('form'), f=form.elements, header=find('h2');
  const results=find('#id-results'), pages=find('#id-pages'), facets=find('#id-facets');
  const el=(tag,text,cls)=>Object.assign(document.createElement(tag),{textContent:text??'',className:cls||''});
  function button(text,click){
    const b=el('button',text);b.type='button';b.onclick=click;return b;
  }
  function anchor(name,href){
    const a=el('a',name);
    if(/^https:\/\//.test(href)){a.target='_blank';a.rel='noreferrer';a.href=href;}
    else if(/^(?:institution|capital|deal)\.html\?/.test(href))a.href=href;
    return a;
  }
  const clean=s=>String(s).normalize('NFKC').toLowerCase().replace(/\s+/g,'');
  const fmt=n=>n.toLocaleString('zh-CN');
  const params=new URLSearchParams(location.search);
  const scope=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'');
  const phases=['全部阶段','早期','中期','后期'];
  const groups=[
    ['currency','基金币种',[['','全部'],['dual','双币'],['usd','美元'],['rmb','人民币']]],
    ['role','机构类型',[['','全部'],['state','国资'],['industrial','产投'],['0','创投与股权'],['3','金融机构'],['2','政策平台'],['5','具体基金'],['4','类型待核']]],
    ['phase','投资阶段',[['','全部'],['early','早期'],['middle','中期'],['late','后期']]]
  ];
  const filters={};
  const captions={state:'国资',industrial:'产投',rmb:'人民币',usd:'美元'};
  const short=['创投与股权','企业投资方','政策平台','金融机构','类型待核','具体基金'];
  const stageLabel=['全部阶段','种子至 A 轮','B、C 轮','D 至 H 轮及 Pre-IPO'];
  let data,full,version=0,page=Math.max(1,parseInt(params.get('page'))||1),typing;
  const pageSize=20;
  f.q.value=params.get('q')||'';
  f.verified.checked=params.get('verified')==='1';
  const old=params.get('type')||'';
  for(const [key,title,values] of groups){
    const value=params.get(key)||(key==='role'&&/^[0-5]$/.test(old)?old:'');
    if(value==='1'&&key==='role')values.push(['1','原企业投资方']);
    filters[key]=values.some(([v])=>v===value)?value:'';
    const group=el('div',null,'id-set');group.setAttribute('role','group');group.setAttribute('aria-label',title);
    group.append(el('strong',title));
    const opts=el('div');
    for(const [v,label] of values){
      const b=button(label,()=>{filters[key]=v;refresh()});
      b.dataset.key=key;b.value=v;opts.append(b);
    }
    group.append(opts);facets.append(group);
  }
  const load=async name=>{
    const response=await fetch('records/'+name+'.json');
    if(!response.ok)throw Error();
    return response.json();
  };
  function setup(data){
    for(const sector of Object.keys(data.directions).sort((a,b)=>a.localeCompare(b,'zh')))f.sector.add(new Option(sector,sector));
    for(const letter of 'ABCDEFGHIJKLMNOPQRSTUVWXYZ#')f.letter.add(new Option(letter,letter));
    sectorFilter.setValue(f.sector,scope.sector);
    directions(scope.sub);f.letter.value=params.get('letter')||'';
  }
  function directions(initial=''){
    const values=data?.directions[f.sector.value]||[];
    f.sub.replaceChildren(new Option('全部方向',''),...values.map(n=>new Option(n,n)));
    sectorFilter.setValue(f.sub,initial);f.sub.disabled=!f.sector.value&&!initial;
  }
  const eligible=()=>['state','industrial'].includes(filters.role);
  function sync(){
    const q=new URLSearchParams();
    f.verified.parentElement.hidden=!eligible();
    if(!eligible())f.verified.checked=false;
    if(eligible()&&f.verified.checked)q.set('verified','1');
    for(const [key,value] of Object.entries({...filters,q:f.q.value.trim(),sector:f.sector.value,sub:f.sub.value,letter:f.letter.value,page:page>1?page:0}))
      if(value)q.set(key,value);
    history.replaceState(history.state,'','institutions.html'+(q.size?'?'+q:''));
    for(const b of facets.querySelectorAll('button'))b.setAttribute('aria-pressed',String(filters[b.dataset.key]===b.value));
  }
  const historyFor=new Map();
  async function proof(host,row,matched){
    if(!host.open||host.childElementCount>1)return;
    const [name,id,,,,,tags,packed]=row;
    const box=el('div',null,'id-proof');host.append(box);
    const sources=data.sources[id]||[];
    for(const [label,url] of sources)box.append(url?anchor(label+' ↗',url):el('span',label));
    if(!sources.length)box.append(el('span','原目录 · '+data.types[row[2]]+'，暂无基金币种依据。'));
    if(!matched.length)return;
    const label=el('strong','正在核对具名参投…');box.append(label);
    const key='institution-'+id.slice(0,2);
    try{
      if(!historyFor.has(key))historyFor.set(key,load(key).catch(e=>{historyFor.delete(key);throw e}));
      const profile=(await historyFor.get(key))[id],seen=new Set();
      const events=profile.events.filter(e=>{
        if(!e[0]||!e[7]||seen.has(e[0])||['股权转让','介绍上市','拟增资','股改折股','资产作价'].includes(e[3]))return false;
        seen.add(e[0]);return true;
      }).sort((a,b)=>a[2]===b[2]?0:(b[2]||'')>(a[2]||'')?1:-1);
      if(events.length!==packed.length||name!==profile.name)throw Error();
      label.textContent='匹配记录 · '+matched.length+' 笔';
      let n=0;
      function more(){
        for(const index of matched.slice(n,n+5)){
          const e=events[index];
          const deal=anchor('',e[0]);deal.className='id-deal';
          deal.append(el('time',e[2]||'日期待核'),el('b',e[1]),el('span',[e[3]||'轮次未披露',e[4]].filter(Boolean).join(' · ')));
          box.append(deal);
        }
        n+=5;
        if(matched.length>n){const b=button('查看更多',()=>{b.remove();more()});box.append(b);}
      }
      more();
    }catch{label.textContent='暂时无法核对，请打开机构档案查看。';}
  }
  function showRow(row,counts,phase,valid){
    const [name,id,kind,,,sectors,tags,packed]=row;
    const node=el('article',null,'id-line');
    const entry=el('div',null,'id-name');
    const nameLink=anchor(name,'institution.html?id='+id);entry.append(nameLink);
    const labels=tags.includes('rmb')&&tags.includes('usd')?['双币']:tags.filter(t=>t==='usd'||t==='rmb').map(t=>captions[t]);
    for(const t of tags)if(['state','industrial'].includes(t))labels.push(captions[t]);
    if((kind!==4||!labels.length)&&!(kind===1&&tags.includes('industrial')))labels.push(short[kind]);
    const details=el('details',null,'id-details');
    const inferred=(data.sources[id]||[]).some(([text,url])=>!url&&text.includes('标识'));
    const why=el('summary',labels.join(' · ')+(inferred?'（名称线索）':''));why.setAttribute('aria-label',name+' 分类依据与参投记录');
    details.append(why);
    details.ontoggle=()=>proof(details,row,packed.map((n,i)=>(!valid||valid.has(n>>2))&&(!phase||n%4===phase)?i:-1).filter(i=>i>=0));
    entry.append(details);node.append(entry);
    const sectorsCell=el('span',sectors||'—','id-field');
    sectorsCell.title='该机构全部参投公司中最常见的赛道';
    node.append(sectorsCell);
    const all=counts.reduce((a,b)=>a+b,0);
    for(const i of [1,2,3,0,4]){
      const n=i===4?all:counts[i];
      const cell=el('span',null,'id-num'+(i&&phase===i?' chosen':''));
      const label=i===4?'合计':i?phases[i]:'未分';
      cell.append(el('small',label),el('b',n?fmt(n):'—'));
      cell.setAttribute('aria-label',label+' '+n+' 笔');
      if(i!==4&&n)cell.style.setProperty('--share',(n/all*100).toFixed(1)+'%');
      node.append(cell);
    }
    results.append(node);
  }
  function draw(){
    const req=sectorFilter.resolve(f.sector.value,f.sub.value);
    const valid=req.sector||req.sub?new Set(data.paths.flatMap((path,i)=>sectorFilter.matches(req,...path)?[i]:[])):null;
    const q=clean(f.q.value),letter=f.letter.value,{currency,role}=filters;
    const phase=['','early','middle','late'].indexOf(filters.phase);
    const list=[];
    for(const row of data.rows){
      const [name,,type,initial,aliases,,tags,codes]=row;
      if(letter&&initial!==letter)continue;
      if(currency&&(currency==='dual'?!(tags.includes('usd')&&tags.includes('rmb')):!tags.includes(currency)))continue;
      if(role){
        const matches=role==='4'&&!old ? type===4&&!tags.length :
          /^\d$/.test(role) ? type===Number(role) : tags.includes(role);
        if(!matches)continue;
      }
      if(eligible()&&f.verified.checked&&!data.verified[row[1]]?.includes(role))continue;
      if(q&&![name,...aliases].some(k=>clean(k).includes(q)))continue;
      const counts=[0,0,0,0];let sum=0;
      for(const code of codes)if(!valid||valid.has(code>>2)){counts[code%4]++;sum++;}
      if(valid&&!sum||phase&&!counts[phase])continue;
      const exact=q&&clean(name)===q;
      list.push({row,counts,weight:(exact?1e7:0)+(phase?counts[phase]:sum)});
    }
    if(phase||valid||q)list.sort((a,b)=>b.weight-a.weight);
    const total=data.count??list.length,max=Math.max(1,Math.ceil(total/pageSize));
    page=Math.min(page,max);sync();
    header.replaceChildren(el('b',fmt(total)+' 家'),el('span',[phase?stageLabel[phase]:'',phase?'按'+phases[phase]+'笔数排序':'按参投笔数排序',[req.sector,req.sub].filter(Boolean).join(' / ')||'截至 '+data.through].filter(Boolean).join(' · ')));
    results.replaceChildren();pages.replaceChildren();
    if(list.length){
      const keys=el('div',null,'id-line id-cols');
      for(const [i,t] of ['机构与分类依据','主要赛道','早期','中期','后期','未分阶段','合计'].entries())keys.append(el('span',t,i===phase+1&&phase?'chosen':''));
      results.append(keys);
      for(const v of list.slice((page-1)*pageSize,page*pageSize))showRow(v.row,v.counts,phase,valid);
      if(max>1){
        const change=d=>{page+=d;render(true)};
        const prev=button('上一页',()=>change(-1)),next=button('下一页',()=>change(1));
        prev.disabled=page===1;next.disabled=page===max;
        pages.append(prev,el('span',page+' / '+max),next);
      }
    }else results.append(el('p','没有同时满足这些条件的机构。'),button('清除筛选',()=>form.reset()));
    results.setAttribute('aria-busy','false');
  }
  async function render(scroll=false){
    const id=++version;
    sync();header.textContent='正在筛选…';results.setAttribute('aria-busy','true');
    try{
      if(!data||data.count!=null){
        full??=load('investor-directory').catch(e=>{full=null;throw e;});
        const index=await full;
        if(id!==version)return;
        data=index;directions(f.sub.value);
      }
      draw();
      if(scroll)header.scrollIntoView({block:'start'});
    }catch{if(id===version)failure();}
  }
  function failure(){
    results.setAttribute('aria-busy','false');pages.replaceChildren();
    header.textContent='机构资料暂时无法读取';results.replaceChildren(button('重试',()=>location.reload()));
  }
  function refresh(){clearTimeout(typing);page=1;render();}
  async function start(){
    try{
      for(const e of form.elements)e.disabled=true;
      const filtered=[...params.keys()].some(k=>['currency','q','role','phase','sector','sub','letter','page','type'].includes(k));
      data=await load(filtered?'investor-directory':'investor-start');
      for(const e of form.elements)e.disabled=false;
      setup(data);draw();
      f.verified.onchange=refresh;
      form.onsubmit=e=>{e.preventDefault();refresh();};
      form.onreset=e=>{
        e.preventDefault();f.verified.checked=false;for(const k of Object.keys(filters))filters[k]='';
        for(const k of ['q','sector','sub','letter'])f[k].value='';directions();refresh();
      };
      f.sector.onchange=()=>{directions();refresh()};f.sub.onchange=refresh;f.letter.onchange=refresh;
      f.q.oninput=e=>{if(!e.isComposing){clearTimeout(typing);typing=setTimeout(refresh,175);}};
      f.q.oncompositionend=refresh;
    }catch{failure();}
  }
  start();
})();
