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
    else if(/^(?:institution|capital|deal|company)\.html\?/.test(href))a.href=href;
    return a;
  }
  const clean=s=>String(s).normalize('NFKC').toLowerCase().replace(/\s+/g,'');
  const fmt=n=>n.toLocaleString('zh-CN');
  const params=new URLSearchParams(location.search);
  const scope=sectorFilter.resolve(params.get('sector')||'',params.get('sub')||'',true);
  const phases=['全部阶段','早期','中期','后期'];
  const groups=[
    ['basis','币种依据',[['case','参投案例'],['paid','单家出资'],['fund','基金披露']]],
    ['currency','币种',[['','全部'],['dual','双币'],['usd','美元'],['rmb','人民币']]],
    ['role','机构类型',[['','全部'],['state','国资'],['industrial','产投'],['0','创投与股权'],['3','金融机构'],['2','政府与引导基金']]],
    ['phase','投资阶段',[['','全部'],['early','早期'],['middle','中期'],['late','后期']]],
    ['sample','交易范围',[['regular','不含定增'],['placed','只看定增'],['all','全部交易']]]
  ];
  const filters={};
  const captions={state:'国资',industrial:'产投',rmb:'人民币',usd:'美元'};
  const short=['创投与股权','企业投资方','政府与引导基金','金融机构','参投记录','基金主体'];
  const stageLabel=['全部阶段','种子至 A 轮','B、C 轮','D 至 H 轮及 Pre-IPO'];
  let data,full,version=0,page=Math.max(1,parseInt(params.get('page'))||1),typing;
  const pageSize=20;
  f.q.value=params.get('q')||'';
  f.verified.checked=params.get('verified')==='1';
  const old=params.get('type')||'';
  const oldRole=params.get('role')||old;
  const legacyScope=['currency','basis','role','type','q','proof','phase','sector','sub','page','letter'].some(k=>params.has(k));
  const originalSample=params.get('sample')||(legacyScope?'all':'regular');
  const who=params.get('entity')||({'4':'other','5':'vehicle'})[oldRole]||'';
  if([...f.entity.options].some(o=>o.value===who))f.entity.value=who;
  f.industry.checked=params.get('industry')==='1';
  for(const [key,title,values] of groups){
    // A saved currency filter predating case coverage always meant disclosed funds.
    const value=(key==='sample'?originalSample:params.get(key))||(key==='basis'?(params.get('currency')?'fund':'case'):'')||(key==='role'&&/^[0-5]$/.test(old)?old:'');
    if(value==='1'&&key==='role')values.push(['1','原企业投资方']);
    filters[key]=values.some(([v])=>v===value)?value:values[0][0];
    const group=el('div',null,'id-set');group.setAttribute('role','group');group.setAttribute('aria-label',title);
    group.append(el('strong',title));
    const opts=el('div');
    for(const [v,label] of values){
      const b=button(label,()=>{filters[key]=v;refresh()});
      b.dataset.key=key;b.value=v;opts.append(b);
    }
    group.append(opts);facets.append(group);
    if(key==='role')opts.append(f.industry.parentElement,f.verified.parentElement);
    if(key==='basis'){
      const label=el('label',null,'id-explicit'),input=el('input');
      input.type='checkbox';input.name='explicit';input.checked=params.get('explicit')==='1';
      input.onchange=refresh;label.append(input,'仅明示币种');opts.append(label);
    }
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
  const eligible=()=>['state','industrial','0','3'].includes(filters.role);
  const inSample=(mask,i)=>filters.sample==='all'||(mask?.[i]||'0')===(filters.sample==='placed'?'1':'0');
  const explicit=()=>filters.basis==='case'&&f.explicit.checked;
  const currencyOf=(unit,strict)=>unit==='u'?'usd':unit==='r'||(unit==='y'&&!strict)?'rmb':'';
  const scopeCodes=row=>row[filters.basis==='paid'?9:8]||'';
  const fundCode=tags=>tags.includes('rmb')?(tags.includes('usd')?'dual':'rmb'):tags.includes('usd')?'usd':'';
  const fundLabel=key=>key?({dual:'双币',rmb:'人民币',usd:'美元'})[key]+'基金':'';
  function sync(){
    const q=new URLSearchParams();
    f.explicit.parentElement.hidden=filters.basis!=='case';
    if(explicit())q.set('explicit','1');
    f.industry.parentElement.hidden=filters.role!=='2';
    if(filters.role!=='2')f.industry.checked=false;
    if(f.industry.checked)q.set('industry','1');
    f.verified.parentElement.hidden=!eligible();
    if(!eligible())f.verified.checked=false;
    if(eligible()&&f.verified.checked)q.set('verified','1');
    for(const [key,value] of Object.entries({...filters,entity:f.entity.value,q:f.q.value.trim(),sector:f.sector.value,sub:f.sub.value,letter:f.letter.value,page:page>1?page:0}))
      if(value&&!(key==='basis'&&value==='case'&&!filters.currency))q.set(key,value);
    if(q.size===1&&q.get('sample')==='regular')q.delete('sample');
    history.replaceState(history.state,'','institutions.html'+(q.size?'?'+q:''));
    for(const b of facets.querySelectorAll('button'))b.setAttribute('aria-pressed',String(filters[b.dataset.key]===b.value));
  }
  const historyFor=new Map();
  async function readShard(key,id){
    if(!historyFor.has(key))historyFor.set(key,load(key).catch(e=>{historyFor.delete(key);throw e}));
    return (await historyFor.get(key))[id];
  }
  async function proof(host,row,matched){
    if(!host.open||host.childElementCount>1)return;
    const [name,id,,,,,,packed]=row;
    const paid=filters.basis==='paid',units=scopeCodes(row),strict=explicit();
    const box=el('div',null,'id-proof');host.append(box);
    const sources=data.sources[id]||[];
    for(const [label,url] of sources)box.append(url?anchor(label+' ↗',url):el('span',label));
    if(!sources.length&&row[2]===4)box.append(el('span','现有披露可核对参投记录，尚缺机构类型依据。'));
    if(!sources.length&&row[2]!==4)box.append(el('span','原目录 · '+data.types[row[2]]));
    if(!matched.length){
      if(!sources.length&&row[2]!==4)box.append(el('span','暂无可核对的具名参投或基金披露'));
      return;
    }
    const label=el('strong','正在核对具名参投…');box.append(label);
    const key=id.slice(0,2);
    // Show a recent example of each matching currency before the rest of the timeline.
    const first=new Set();
    for(const unit of ['rmb','usd']){
      const index=matched.find(i=>currencyOf(units[i],strict)===unit);
      if(index!==undefined)first.add(index);
    }
    const order=[...first,...matched.filter(i=>!first.has(i))];
    try{
      const [profile,facts]=await Promise.all([readShard('institution-'+key,id),paid?readShard('investor-facts-'+key,id):null]);
      const seen=new Set();
      const events=profile.events.filter(e=>{
        if(!e[0]||!e[7]||seen.has(e[0])||['股权转让','介绍上市','拟增资','股改折股','资产作价','多轮汇总','母公司上市','架构调整','持股披露'].includes(e[3]))return false;
        seen.add(e[0]);return true;
      }).sort((a,b)=>a[2]===b[2]?0:(b[2]||'')>(a[2]||'')?1:-1);
      if(events.length!==packed.length||name!==profile.name)throw Error();
      label.textContent=(paid?'单家出资':'参投案例')+' · '+matched.length+' 笔';
      if(paid&&order.some(i=>facts?.payments[i]?.[0]!==events[i][0]||facts.payments[i][1]!==units[i]))throw Error();
      let n=0;
      function more(){
        for(const index of order.slice(n,n+5)){
          const e=events[index];
          const deal=el('div','','id-deal');
          let amount=e[4]||'金额未披露',source='';
          if(paid){
            const [,,cents,basis,url]=facts.payments[index];
            amount=basis+' '+(cents/100).toLocaleString('zh-CN',{maximumFractionDigits:2})+(units[index]==='r'?' 元人民币':' 美元');
            source=url;
          }else if(units[index]==='y')amount+='（人民币推定）';
          deal.dataset.unit=units[index]||'-';
          const name=el('b'),terms=el('span');
          name.append(anchor(e[1],e[7]));terms.append(anchor(e[3]||'事件详情',e[0]),' · '+amount);
          deal.append(el('time',e[2]||'日期待核'),name,terms);
          box.append(deal);
          if(source)box.append(anchor('查看出资原件 ↗',source));
        }
        n+=5;
        if(matched.length>n){const b=button('查看更多',()=>{b.remove();more()});box.append(b);}
      }
      more();
    }catch{label.textContent='暂时无法核对，请打开机构档案查看。';}
  }
  function selected(unit){
    if(filters.basis==='fund'||(!filters.currency&&filters.basis==='case'))return true;
    return unit&&(filters.currency===''||filters.currency==='dual'||unit===filters.currency);
  }
  function showRow({row,counts,rmb,usd,inferredYuan},phase,valid){
    const [name,id,kind,,,sectors,tags,packed]=row;
    const node=el('article',null,'id-line');
    const entry=el('div',null,'id-name');
    const nameLink=anchor(name,'institution.html?id='+id);entry.append(nameLink);
    const labels=[];
    for(const t of ['state','industrial'])if(tags.includes(t))labels.push(captions[t]);
    const policy=data.policies[id],vehicle=data.vehicles[id];
    if(policy)labels.push(policy);
    if(vehicle&&!(vehicle==='基金主体'&&fundCode(tags)))labels.push(vehicle);
    else if(!vehicle&&!policy&&(kind!==4||!labels.length&&!fundCode(tags))&&!(kind===1&&tags.includes('industrial')))labels.push(short[kind]);
    const fund=fundLabel(fundCode(tags));
    if(fund)labels.push(fund);
    const details=el('details',null,'id-details');
    const inferred=(data.sources[id]||[]).some(([text,url])=>!url&&text.includes('标识'));
    const why=el('summary',labels.join(' · ')+(inferred?'（名称线索）':''));why.setAttribute('aria-label',name+' 分类依据与参投记录');
    details.append(why);
    const units=scopeCodes(row),strict=explicit(),mask=data.placements[id];
    details.ontoggle=()=>proof(details,row,packed.map((n,i)=>
      inSample(mask,i)&&(!valid||valid.has(n>>2))&&(!phase||n%4===phase)&&selected(currencyOf(units[i],strict))?i:-1).filter(i=>i>=0));
    entry.append(details);node.append(entry);
    const sectorsCell=el('span',sectors||'—','id-field');
    sectorsCell.title='全部参投案例中最常见的已归类赛道';
    if(row[10])sectorsCell.append(el('small','另有 '+row[10]+' 笔待归类','pending-sectors'));
    node.append(sectorsCell);
    const money=el('div',null,'id-money');
    const metric=filters.basis==='paid'?'出资':'案例';
    money.append(el('small',metric));
    for(const [key,caption,num] of [['rmb','人民币',rmb],['usd','美元',usd]]){
      const value=el('span',null,filters.currency===key||filters.currency==='dual'?'chosen':'');
      value.append(el('small',caption),el('b',num?fmt(num):'—'));
      value.setAttribute('aria-label',caption+metric+' '+num+' 笔');
      if(key==='rmb'&&inferredYuan)value.title='其中 '+inferredYuan+' 笔按境内「元」推定';
      money.append(value);
    }
    node.append(money);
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
    if(params.get('proof')===id){params.delete('proof');details.open=true;}
  }
  function draw(){
    const req=sectorFilter.resolve(f.sector.value,f.sub.value,true);
    const valid=req.sector||req.sub?new Set(data.paths.flatMap((path,i)=>sectorFilter.matches(req,...path)?[i]:[])):null;
    const q=clean(f.q.value),letter=f.letter.value,{currency,role}=filters;
    const phase=['','early','middle','late'].indexOf(filters.phase);
    const exactOnly=explicit(),{basis,sample}=filters,entity=f.entity.value;
    const list=[];
    for(const row of data.rows){
      const [name,,type,initial,aliases,,tags,codes]=row;
      if(letter&&initial!==letter)continue;
      if(basis==='fund'){
        const fund=fundCode(tags);
        if(!fund||currency&&fund!=='dual'&&currency!==fund)continue;
      }
      const id=row[1],policy=data.policies[id],mask=data.placements[id];
      if(sample==='placed'&&!mask)continue;
      if(entity){
        const bucket=type===5?'vehicle':type===4&&!policy&&!tags.some(t=>t==='state'||t==='industrial')?'other':'org';
        if(bucket!==entity)continue;
      }
      if(role){
        if(role==='2'){
          if(!policy||f.industry.checked&&policy!=='产业引导基金')continue;
        }else if(/^\d$/.test(role)?type!==Number(role):!tags.includes(role))continue;
      }
      if(eligible()&&f.verified.checked&&!data.verified[id]?.includes(({'0':'vc','3':'financial'})[role]||role))continue;
      if(q&&![name,...aliases].some(k=>clean(k).includes(q)))continue;
      const units=scopeCodes(row);
      const counts=[0,0,0,0];let sum=0,rmb=0,usd=0,inferredYuan=0;
      for(let i=0;i<codes.length;i++){
        const code=codes[i],stage=code%4;
        if(!inSample(mask,i)||valid&&!valid.has(code>>2))continue;
        const raw=units[i],unit=currencyOf(raw,exactOnly);
        if(!phase||phase===stage){
          if(unit==='rmb'){rmb++;if(raw==='y')inferredYuan++;}
          if(unit==='usd')usd++;
        }
        if(selected(unit)){counts[stage]++;sum++;}
      }
      if(!sum&&(valid||sample==='placed'||sample==='regular'&&codes.length)||phase&&!counts[phase])continue;
      if(basis!=='fund'){
        if(currency==='dual'&&!(rmb&&usd))continue;
        if((currency||basis==='paid')&&!sum)continue;
      }
      const exact=q&&clean(name)===q;
      list.push({row,counts,rmb,usd,inferredYuan,weight:(exact?1e7:0)+(phase?counts[phase]:sum)});
    }
    if(sample!=='all'||phase||valid||q||basis==='paid'||currency&&basis==='case')list.sort((a,b)=>b.weight-a.weight);
    const total=data.count??list.length,max=Math.max(1,Math.ceil(total/pageSize));
    page=Math.min(page,max);sync();
    const criteria=[currency?({dual:'双币',usd:'美元',rmb:'人民币'})[currency]+({case:'案例',paid:'出资',fund:'基金'})[basis]:basis==='paid'?'仅列单家明细':basis==='fund'?'有基金币种披露':'',phase?stageLabel[phase]:'',phase?'按'+phases[phase]+'笔数排序':basis==='paid'||currency&&basis==='case'?'按匹配笔数排序':'按参投笔数排序',[req.sector,req.sub].filter(Boolean).join(' / ')||'截至 '+data.through].filter(Boolean);
    const caption=el('span');
    for(const item of criteria)caption.append(el('span',item));
    if(sample==='placed'){
      const deals=el('a','查定增披露 →');deals.href='search.html?stage=定增';caption.append(deals);
    }
    header.replaceChildren(el('b',fmt(total)+' 个主体'),caption);
    results.replaceChildren();pages.replaceChildren();
    if(list.length){
      const keys=el('div',null,'id-line id-cols');
      for(const [i,t] of ['机构与分类依据','主要赛道',basis==='paid'?'出资笔数':'案例笔数','早期','中期','后期','未分阶段','合计'].entries())keys.append(el('span',t,i===phase+2&&phase?'chosen':''));
      results.append(keys);
      for(const v of list.slice((page-1)*pageSize,page*pageSize))showRow(v,phase,valid);
      if(max>1){
        const change=d=>{page+=d;render(true)};
        const prev=button('上一页',()=>change(-1)),next=button('下一页',()=>change(1));
        prev.disabled=page===1;next.disabled=page===max;
        pages.append(prev,el('span',page+' / '+max),next);
      }
    }else{
      results.append(el('p','没有同时满足这些条件的记录。'));
      if(sample!=='all')results.append(button('查全部交易',()=>{filters.sample='all';refresh()}));
      results.append(button('清除筛选',()=>form.reset()));
    }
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
      const filtered=[...params.keys()].some(k=>['basis','explicit','currency','sample','entity','industry','q','role','phase','sector','sub','letter','page','type'].includes(k));
      data=!filtered&&window.guanshiInstitutions||await load(filtered?'investor-directory':'investor-start');
      for(const e of form.elements)e.disabled=false;
      setup(data);draw();
      const expand=app.querySelector('#id-expand');
      const more=value=>{
        expand.setAttribute('aria-expanded',String(value));
        expand.textContent=value?'收起':'更多筛选';
        expand.parentElement.classList.toggle('id-expanded',value);
      };
      more(Boolean(f.sector.value||f.sub.value||f.entity.value||f.letter.value));
      expand.onclick=()=>more(expand.getAttribute('aria-expanded')!=='true');
      f.verified.onchange=refresh;f.industry.onchange=refresh;f.entity.onchange=refresh;
      form.onsubmit=e=>{e.preventDefault();refresh();};
      form.onreset=e=>{
        e.preventDefault();more(false);f.verified.checked=false;f.explicit.checked=false;f.industry.checked=false;
        for(const [k,,values] of groups)filters[k]=values[0][0];
        for(const k of ['q','entity','sector','sub','letter'])f[k].value='';directions();refresh();
      };
      f.sector.onchange=()=>{directions();refresh()};f.sub.onchange=refresh;f.letter.onchange=refresh;
      f.q.oninput=e=>{if(!e.isComposing){clearTimeout(typing);typing=setTimeout(refresh,175);}};
      f.q.oncompositionend=refresh;
    }catch{failure();}
  }
  start();
})();
