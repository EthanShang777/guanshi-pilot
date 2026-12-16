/* Independent of the private watch store. Only open the selected sector's records. */
(() => {
'use strict';
const $=id=>document.getElementById('sm-'+id);
const root=document.getElementById('sector-app');
if(!root)return;
const meta=JSON.parse(document.getElementById('sector-data').textContent);
const names=new Map(meta.roots.map(a=>[a[0],a[1]]));
const PENDING='待细分';
const label=key=>meta.parts[key]||(key==='pending'?PENDING:key);
const numeral=n=>n.toLocaleString('zh-CN');
const elem=(tag,content,cls)=>{
 const n=document.createElement(tag);
 if(content!=null)n.textContent=content;
 if(cls)n.className=cls;
 return n;
};
const link=(text,url,cls)=>{const a=elem('a',text,cls);a.href=url;return a};
const btn=(text,fn,cls)=>{const b=elem('button',text,cls);b.type='button';b.onclick=fn;return b};
const pressed=(n,v)=>n.setAttribute('aria-pressed',String(Boolean(v)));
const clean=s=>String(s||'').normalize('NFKC').toLowerCase().replace(/\s/g,'');
const valid=d=>/^\d{4}-\d\d-\d\d$/.test(d);
const since=days=>new Date(Date.parse(meta.through)-(days-1)*86400000).toISOString().slice(0,10);
const month=since(30);
const countEvents=list=>list.reduce((sum,r)=>sum+r.events.length,0);
const recent=list=>list.reduce((sum,r)=>sum+r.events.filter(e=>valid(e[0])&&e[0]>=month).length,0);
const dealID=e=>'deal.html?id='+encodeURIComponent(e[3]);
const dealTitle=e=>e[4]===0?'查看融资档案，暂缺外部来源':e[4]?'查看融资详情和 '+e[4]+' 条来源':'查看融资详情';
function round(s){
 const bucket=window.industryLayout.stageColumn(s);
 const standard={'种子/天使':'seed','Pre-A/A':'a','B':'b','C 及以后':'c'}[bucket];
 if(standard)return standard;
 if(/战略/.test(s))return 'strategic';
 if(/PRE[ -]?IPO|上市前/i.test(s))return 'c';
 return 'other';
}
let sector='',part='',leaf='',period=0,stage='',term='',page=1,request=0;
let rows=[],base=[],selected=[],parts=new Map();
const perPage=7;
const loader=new Map(),pins=new Map(),wires=new Map();
const isBot=()=>sector==='embodied';
const placement=[
 ['brain',0,.073],['control',0,.242],['arm',0,.416],['body',0,.59],['parts',0,.798],
 ['sensors',1,.073],['world',1,.242],['hand',1,.416],['compute',1,.59],['data',1,.838]
];
let coords={"control":[0.40074,0.18935],"brain":[0.44311,0.06221],"sensors":[0.53794,0.13105],"compute":[0.49664,0.39936],"body":[0.39686,0.48106],"arm":[0.25472,0.32136],"parts":[0.35166,0.73104],"hand":[0.83082,0.26187],"world":[0.82817,0.17685],"data":[0.67694,0.91638]},engine=null,booting=null,textureReady=false;
const initialCoords=coords;
const shot=$('stage').querySelector('img');
const canvas=$('model');
const fallback=()=>{
 canvas.style.opacity='0';shot.style.opacity='1';textureReady=false;
 $('tip').textContent='点选部位查看公司';
 root.querySelector('.sm-controls').hidden=true;
};
function lines(data){
 if(data)coords=data;
 if(!isBot()||$('chart').hidden||!$('board').offsetWidth)return;
 const stageBox=$('stage').getBoundingClientRect(),board=$('board').getBoundingClientRect();
 const w=board.width,h=board.height;
 $('wires').setAttribute('viewBox','0 0 '+w+' '+h);
 for(const [key,side] of placement){
  const pin=pins.get(key),[x,y]=coords[key],a=pin.getBoundingClientRect();
  const endX=stageBox.left-board.left+stageBox.width*x,endY=stageBox.top-board.top+stageBox.height*y;
  const x0=(side?a.left:a.right)-board.left+(side?-2:2), y0=a.top-board.top+a.height*.5;
  const b=x0+(side?-1:1)*Math.max(5,Math.abs(x0-endX)*.31);
  const bend=endX+(side?1:-1)*Math.min(20,Math.abs(endX-x0)*.27);
  const {path,point,ring}=wires.get(key);
  path.setAttribute('d','M'+x0+' '+y0+' H'+b+' L'+bend+' '+endY+' H'+endX);
  for(const c of [point,ring]){c.setAttribute('cx',endX);c.setAttribute('cy',endY)}
 }
}
function focus(key=''){
 const active=key||part;
 engine?.setFocus(active);
 for(const [id,pin] of pins){
  pin.classList.toggle('is-hot',id===active);
  wires.get(id).group.classList.toggle('is-hot',id===active);
 }
}
async function boot(){
 if(booting)return booting;
 booting=(async()=>{
  if(!window.WebGL2RenderingContext){fallback();return}
  try{
   const {createRobot}=await import('./'+meta.model);
   engine=createRobot(canvas,pose=>{
    lines(pose);
    if(!textureReady){shot.style.opacity='0';canvas.style.opacity='1';textureReady=true}
   });
   engine.setFocus(part);
  }catch{fallback()}
 })();
 return booting;
}
function initModel(){
 const svg=name=>document.createElementNS('http://www.w3.org/2000/svg',name);
 for(const [id,side,y] of placement){
  const n=btn('',()=>choose(id),'sm-pin '+(side?'sm-east':'sm-west'));
  n.dataset.part=id;n.style.top='var(--pin-y,'+y*100+'%)';
  n.append(elem('span',label(id)),elem('b'),elem('small'));
  n.onpointerenter=e=>{if(e.pointerType==='mouse')focus(id)};
  n.onpointerleave=()=>focus();
  n.onfocus=()=>focus(id);n.onblur=()=>focus();
  pins.set(id,n);$('pins').append(n);
  const group=svg('g'),path=svg('path'),point=svg('circle'),ring=svg('circle');
  ring.setAttribute('r',6);point.setAttribute('r',3);ring.setAttribute('class','halo');
  group.append(path,ring,point);$('wires').append(group);wires.set(id,{group,path,point,ring});
 }
 const fit=new ResizeObserver(()=>{lines();if(isBot()&&canvas.offsetWidth)engine?.resize()});
 fit.observe($('board'));fit.observe($('stage'));
 let drag;
 canvas.onpointerdown=e=>{
  if(e.button!==0||!e.isPrimary)return;
  drag={start:e.clientX,last:e.clientX,y:e.clientY,id:e.pointerId};
  canvas.setPointerCapture(e.pointerId);canvas.classList.add('dragging');boot();
 };
 canvas.onpointermove=e=>{
  if(!drag||e.pointerId!==drag.id)return;
  const delta=e.clientX-drag.last;drag.last=e.clientX;
  engine?.move(delta*.009);
 };
 const stop=()=>{drag=null;canvas.classList.remove('dragging')};
 canvas.onpointercancel=canvas.onlostpointercapture=stop;
 canvas.onpointerup=e=>{
  if(!drag||drag.id!==e.pointerId)return;
  if(Math.hypot(e.clientX-drag.start,e.clientY-drag.y)<6){
   const box=canvas.getBoundingClientRect();
   const x=(e.clientX-box.left)/box.width,y=(e.clientY-box.top)/box.height;
   const nearest=Object.keys(coords).map(k=>[k,Math.hypot((coords[k][0]-x)*box.width,(coords[k][1]-y)*box.height)]).sort((a,b)=>a[1]-b[1])[0];
   const k=nearest[1]<17?nearest[0]:engine?.hit(x,y)||(!engine&&nearest[1]<45?nearest[0]:'');
   if(k)choose(k);
  }
  stop();
 };
 canvas.addEventListener('webglcontextlost',()=>{
  engine=null;coords=initialCoords;
  fallback();lines();
 });
 $('left').onclick=async()=>{await boot();engine?.move(-.31)};
 $('right').onclick=async()=>{await boot();engine?.move(.31)};
 $('reset').onclick=async()=>{await boot();engine?.home()};
}
function serialize(replace=false){
 const u=new URL(location.href);
 for(const [k,val] of Object.entries({sector,part,leaf,days:period,round:stage,q:term,page:page>1?page:0})){
  if(val)u.searchParams.set(k,val);else u.searchParams.delete(k);
 }
 if(u.href!==location.href)history[replace?'replaceState':'pushState'](null,'',u);
}
function directory(){
 for(const [key,title,count] of meta.roots){
  const a=link('', 'sectors.html?sector='+encodeURIComponent(key));
  a.dataset.root=key;
  a.append(elem('span',title),elem('small',numeral(count)));
  if(key==='embodied')a.className='sm-emphasis';
  a.onclick=e=>{if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();openSector(key)};
  $('roots').append(a);$('select').append(new Option(title,key));
 }
 $('select').onchange=()=>openSector($('select').value);
 $('through').textContent='资料截至 '+meta.through.replaceAll('-','.');
}
function choose(id){
 part=part===id?'':id;leaf='';page=1;paint();serialize();
 if(part&&matchMedia('(max-width:900px)').matches){
  const heading=$('heading').getBoundingClientRect();
  if(heading.top>innerHeight*.4||heading.top<0)window.scrollBy({top:heading.top-Math.min(innerHeight*.2,110),behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
 }
}
function showPage(n){
 page=n;renderRows();serialize();
 const title=$('heading');if(title.getBoundingClientRect().top<0)title.scrollIntoView({block:'start'});
}
function detail(row){
 const d=elem('details',null,'sm-extra'),s=elem('summary');
 s.setAttribute('aria-label',row.name+'的归类依据与融资历史');s.title='归类依据与融资历史';
 s.append(elem('span','查看记录'));
 d.append(s);
 d.ontoggle=()=>{
  if(!d.open||d.childElementCount>1)return;
  const paths=elem('div',null,'sm-basis'),seen=new Map();
  for(const [g,sub,why,url] of row.paths.slice().sort((a,b)=>Number(b[0]===part)-Number(a[0]===part))){
   const text=[label(g),sub===PENDING?'':sub].filter(Boolean).join(' / ');
   const cite=why?JSON.stringify([why,url]):text;
   if(seen.has(cite)){seen.get(cite).append(elem('b',text));continue}
   const p=elem('p'),directions=elem('div');
   directions.append(elem('b',text));seen.set(cite,directions);p.append(directions);
   if(why)p.append(elem('span',why));
   if(url&&/^(https:\/\/|deal\.html\?id=)/.test(url)){
    const a=link('依据 ↗',url);if(url.startsWith('https://')){a.target='_blank';a.rel='noreferrer'}p.append(a);
   }
   paths.append(p);
  }
  d.append(paths);
  const n=row.events.length;
  if(n){
   const count=row.events.filter(e=>e[4]).length;
   d.append(elem('h4','融资披露 · '+n+' 笔'+(count===n?' · 均附来源':count?' · '+count+' 笔附来源':'')));
  }
  for(const e of row.events){
   const a=link('',dealID(e),'sm-history');
   a.append(elem('time',e[0]||'日期待核'),elem('span',e[1]||'轮次未披露'),elem('b',e[2]||'金额未披露'));
   a.title=dealTitle(e);
   if(e[4]===0)a.append(elem('small','仅档案'));
   d.append(a);
  }
 };
 return d;
}
function renderRows(){
 const out=$('rows'),total=selected.length;
 out.replaceChildren();
 page=Math.max(1,Math.min(Math.ceil(total/perPage),page));
 for(const row of selected.slice((page-1)*perPage,page*perPage)){
  const box=elem('article',null,'sm-company'),e=row.events[0];
  const name=link(row.name,'company.html?id='+encodeURIComponent(row.id),'sm-name');
  const show=row.paths.find(p=>(!part||p[0]===part)&&(!leaf||p[1]===leaf))||row.paths[0];
  const primary=show[1]||label(show[0]);
  const tags=elem('span',primary,'sm-direction');
  if(part&&row.paths.length>1)tags.title=row.paths.map(p=>label(p[0])+' / '+(p[1]||'')).join('、');
  const title=elem('div',null,'sm-company-header');
  title.append(name,tags);box.append(title);
  if(row.hint)box.append(elem('p',row.hint,'sm-identity'));
  if(e){
   const a=link('',dealID(e),'sm-deal');
   a.title=dealTitle(e);
   const t=elem('time',e[0]?e[0].replaceAll('-','.'):'日期待核');
   if(valid(e[0])&&e[0]>=month)t.classList.add('sm-new');
   a.append(t,elem('span',e[1]||'轮次未披露'),elem('b',e[2]||'金额未披露'));
   box.append(a);
  }else box.append(elem('p','暂无符合口径的融资披露','sm-empty-note'));
  box.append(detail(row));out.append(box);
 }
 if(!total){
  const empty=elem('div',null,'sm-empty');
  empty.append(elem('p',term?'当前筛选下没有匹配的公司。':'所选范围内暂无融资披露。'),btn('清除筛选',()=>{clearInputs();paint();serialize()}));
  out.append(empty);
 }
 $('pages').hidden=total<=perPage;
 $('page').textContent=page+' / '+Math.ceil(total/perPage);
 $('prev').disabled=page===1;$('next').disabled=page*perPage>=total;
 $('heading').textContent=part?label(part):'公司融资';
 $('count').hidden=!part;
 $('clear').textContent=part&&!term&&!stage&&!period?'全部公司':'清除筛选';
 $('count').textContent=numeral(total)+' 家 · '+numeral(countEvents(selected))+' 笔';
 $('clear').hidden=!part&&!term&&!stage&&!period;
}
function leaves(){
 const host=$('leaves');host.replaceChildren();host.hidden=true;
 if(!part||part==='pending')return;
 const sub=new Map();
 for(const r of base){
  for(const t of new Set(r.paths.filter(p=>p[0]===part&&p[1]).map(p=>p[1])))sub.set(t,(sub.get(t)||0)+1);
 }
 if(!sub.size&&!leaf)return;
 if(leaf&&!sub.has(leaf))sub.set(leaf,0);
 const options=[...sub].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],'zh-CN'));
 host.hidden=false;
 if(options.length>7){
  const menu=elem('select');menu.setAttribute('aria-label','三级产品');
  menu.append(new Option('全部产品',''));
  for(const [k,n] of options)menu.append(new Option(k+' · '+n,k));
  menu.value=leaf;menu.onchange=()=>{leaf=menu.value;page=1;paint();serialize()};host.append(menu);
 }else{
  for(const [k,n] of options){
   const b=btn(k+' '+n,()=>{leaf=leaf===k?'':k;page=1;paint();serialize()});
   pressed(b,k===leaf);host.append(b);
  }
 }
}
function paint(){
 const cutoff=period?since(period):'',q=clean(term);
 base=[];
 for(const r of rows){
  if(q&&!r.index.includes(q))continue;
  const events=period||stage?r.events.filter(e=>(!period||valid(e[0])&&e[0]>=cutoff)&&(!stage||round(e[1])===stage)):r.events;
  if(!events.length&&(period||stage))continue;
  base.push({...r,events});
 }
 base.sort((a,b)=>(b.events[0]?.[0]||'').localeCompare(a.events[0]?.[0]||'')||a.id.localeCompare(b.id));
 parts=new Map();
 for(const r of base)for(const group of new Set(r.paths.map(p=>p[0]))){
   if(!parts.has(group))parts.set(group,[]);parts.get(group).push(r);
 }
 if(part&&!parts.has(part)&&!rows.some(r=>r.paths.some(p=>p[0]===part)))part='';
 if(leaf&&!rows.some(r=>r.paths.some(p=>p[0]===part&&p[1]===leaf)))leaf='';
 selected=(part?(parts.get(part)||[]):base).filter(r=>!leaf||r.paths.some(p=>p[0]===part&&p[1]===leaf));
 $('total').replaceChildren(elem('span',numeral(base.length)+' 家公司'),elem('span',numeral(countEvents(base))+' 笔融资'));
 root.querySelectorAll('[data-range]').forEach(b=>pressed(b,+b.dataset.range===period));
 const service=parts.get('service')||[];
 $('service').textContent='部署与运营 '+service.length+' 家';pressed($('service'),part==='service');$('service').hidden=!service.length;
 const dynamic=parts.get('pending')||[];
 $('pending').textContent='待细分 '+dynamic.length+' 家';pressed($('pending'),part==='pending');$('pending').hidden=!dynamic.length;
 if(isBot()){
  $('changes').textContent='近 30 天披露 '+recent(base)+' 笔';
  for(const [id,pin] of pins){
   const members=parts.get(id)||[],n=recent(members);
   pin.children[1].textContent=members.length+' 家';
   pin.children[2].textContent=n?'+'+n+' 笔':'';
   pin.children[2].classList.toggle('has-news',!!n);
   pin.classList.toggle('is-empty',!members.length);
   pin.setAttribute('aria-label',label(id)+'，'+members.length+' 家公司，近 30 天 '+n+' 笔融资');
   pressed(pin,id===part);
  }
  focus();lines();
 }else{
  const list=$('groups');list.replaceChildren();
  const rank=k=>k===PENDING?2:/待核|待归类/.test(k)?1:0;
  const header=elem('header');header.append(elem('h2','细分方向'),link('产业矩阵 ↗','answer-work.html?type=sector&id='+encodeURIComponent(sector)));list.append(header);
  for(const [id,members] of [...parts].sort((a,b)=>rank(a[0])-rank(b[0])||b[1].length-a[1].length)){
   const b=btn('',()=>choose(id),'sm-group');pressed(b,part===id);
   b.append(elem('span',id),elem('b',numeral(members.length)+' 家'),elem('small','近 30 天 '+recent(members)+' 笔'));
   list.append(b);
  }
  if(!parts.size)list.append(elem('p','暂无匹配方向。'));
 }
 leaves();renderRows();
}
function clearInputs(){
 part='';term='';leaf='';page=1;period=0;stage='';$('search').value='';$('stage-filter').value='';
}
async function openSector(key,restore=false){
 if(!names.has(key))key='embodied';
 const v=++request;
 if(!restore){clearInputs();sector=key;serialize()}
 sector=key;
 document.title=names.get(key)+' · 赛道 · 观势';
 $('select').value=key;$('title').textContent=names.get(key);
 $('search').value=term;$('stage-filter').value=stage;
 for(const a of $('roots').children){
  if(a.dataset.root===key)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
 }
 $('info').hidden=false;$('info').textContent='正在读取公司与融资档案…';
 $('total').textContent='';
 const grid=root.querySelector('.sm-grid');grid.hidden=true;
 try{
  if(!loader.has(key)){
   const version=meta.roots.find(r=>r[0]===key)[3];
   loader.set(key,fetch('records/sector-view-'+encodeURIComponent(key)+'.json?v='+version).then(r=>{
    if(!r.ok)throw Error('unavailable');return r.json()
   }).then(data=>data.map(([id,name,paths,events,raw,hint])=>({
     id,name,paths,events,hint,index:clean([name,raw,hint,...paths.flatMap(([p,d,why])=>[label(p),d,why])].join(' '))
   }))).catch(e=>{loader.delete(key);throw e}));
  }
  const data=await loader.get(key);
  if(v!==request)return;
  rows=data;
  grid.hidden=false;$('info').hidden=true;$('groups').hidden=isBot();$('chart').hidden=!isBot();
  root.classList.toggle('sm-generic',!isBot());
  paint();
  if(isBot()){
   lines();engine?.resize();
   if(!window.matchMedia('(prefers-reduced-data: reduce)').matches&&!navigator.connection?.saveData){
    if(window.requestIdleCallback)requestIdleCallback(()=>isBot()&&boot(),{timeout:1400});else setTimeout(()=>isBot()&&boot(),150);
   }
  }
 }catch(e){
  if(v!==request)return;
  grid.hidden=true;$('info').hidden=false;
  $('info').replaceChildren('本次赛道数据读取失败。',btn('重新载入',()=>openSector(key,true)));
 }
}
function restore(){
 const p=new URLSearchParams(location.search);
 period=[30,90,365].includes(Number(p.get('days')))?Number(p.get('days')):0;
 part=p.get('part')||'';leaf=p.get('leaf')||'';term=(p.get('q')||'').slice(0,80);page=parseInt(p.get('page'))||1;
 stage=[...$('stage-filter').options].some(o=>o.value===p.get('round'))?p.get('round'):'';
 openSector(p.get('sector')||'embodied',true);
}
$('clear').onclick=()=>{
 const goBack=part&&matchMedia('(max-width:900px)').matches;
 clearInputs();paint();serialize();
 if(goBack)root.scrollIntoView({block:'start'});
};
$('pending').onclick=()=>choose('pending');
$('service').onclick=()=>choose('service');
$('search').oninput=e=>{term=e.target.value;page=1;paint();serialize(true)};
$('stage-filter').onchange=e=>{stage=e.target.value;page=1;paint();serialize()};
$('prev').onclick=()=>showPage(page-1);$('next').onclick=()=>showPage(page+1);
root.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{period=+b.dataset.range;page=1;paint();serialize()});
window.addEventListener('popstate',restore);
directory();initModel();restore();
})();
