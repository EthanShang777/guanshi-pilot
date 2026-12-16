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
const loader=new Map();
const isBot=()=>sector==='embodied';
const params=new URLSearchParams(location.search);
if((params.get('sector')||'embodied')==='embodied'&&!['days','round','page'].some(k=>params.has(k))&&params.get('view')!=='list'){
 const host=document.getElementById('assembly');
 root.hidden=true;host.hidden=false;
 document.title='具身智能 · 赛道 · 观势';
 const data=meta.roots.find(r=>r[0]==='embodied');
 Promise.all([import('./'+meta.explorer),fetch('records/sector-view-embodied.json?v='+data[3]).then(r=>{
  if(!r.ok)throw Error('data unavailable');
  return r.json();
 })]).then(([app,rows])=>app.mount(host,meta,rows)).catch(err=>{
  console.warn(err);host.replaceChildren('载入图谱失败。',link('查看公司列表','sectors.html?view=list'),btn('重新加载',()=>location.reload()));
 });
 return;
}
function serialize(replace=false){
 const u=new URL(location.href);
 for(const [k,val] of Object.entries({sector,part,leaf,days:period,round:stage,q:term,page:page>1?page:0})){
  if(val)u.searchParams.set(k,val);else u.searchParams.delete(k);
 }
 if(u.href!==location.href)history[replace?'replaceState':'pushState'](null,'',u);
}
// All chart points are dated disclosures for the current set of firms.
function trend(){
 const bars=$('bars'),end=meta.through;
 const days=period===30||period===90;
 const start=days||period===365?since(period):new Date(Date.UTC(+end.slice(0,4),+end.slice(5,7)-12,1)).toISOString().slice(0,10);
 const iso=d=>new Date(d).toISOString().slice(0,10),date=d=>d.slice(5).replace('-','.');
 const buckets=new Map();
 const stamp=Date.parse(start);
 for(let i=0;stamp+i*86400000<=Date.parse(end);i++){
  const key=days?Math.floor(i/(period===30?1:3)):iso(stamp+i*86400000).slice(0,7);
  if(!buckets.has(key))buckets.set(key,{start:iso(stamp+i*86400000),n:0});
  buckets.get(key).end=iso(stamp+i*86400000);
 }
 let total=0;
 for(const row of selected){
  for(const [d] of row.events){
   if(!valid(d)||d<start||d>end)continue;
   const key=days?Math.floor((Date.parse(d)-stamp)/86400000/(period===30?1:3)):d.slice(0,7);
   if(buckets.has(key)){buckets.get(key).n++;total++}
  }
 }
 const points=Array.from(buckets.values()),peak=Math.max(1,...points.map(pt=>pt.n));
 const display=(period?('近 '+period+' 天'):'近 12 个月')+' · '+total+' 笔';
 $('history-title').textContent=(part?label(part)+' · ':'')+'融资走势';
 $('history-total').textContent=display;
 const read=pt=>{ $('history-total').textContent=pt?pt.text:display };
 bars.replaceChildren();bars.classList.toggle('by-day',days);
 for(const [i,pt] of points.entries()){
  const span=days?date(pt.start)+(pt.end===pt.start?'':'–'+date(pt.end)):pt.start.slice(0,7).replace('-','.');
  pt.text=span+' · '+pt.n+' 笔';
  const label=days?((i%7===0)?date(pt.start):''):String(+pt.start.slice(5,7))+'月';
  const bar=elem('div',null,'sm-bar-unit');
  bar.setAttribute('aria-label',pt.text);bar.setAttribute('role','img');
  bar.style.setProperty('--weight',pt.n/peak);bar.classList.toggle('blank',!pt.n);
  bar.append(elem('i'),elem('span',label));
  bar.onpointerenter=()=>read(pt);bar.onpointerleave=()=>read(null);
  bar.onpointerdown=()=>read(pt);bars.append(bar);
 }
 let cursor=-1;
 bars.tabIndex=0;
 bars.onkeydown=ev=>{
  if(!['ArrowLeft','ArrowRight','Home','End'].includes(ev.key))return;
  ev.preventDefault();
  if(cursor>=0)bars.children[cursor].classList.remove('sm-peek');
  cursor=ev.key==='Home'?0:ev.key==='End'?points.length-1:
    cursor<0?(ev.key==='ArrowLeft'?points.length-1:0):Math.max(0,Math.min(points.length-1,cursor+(ev.key==='ArrowLeft'?-1:1)));
  bars.children[cursor].classList.add('sm-peek');read(points[cursor]);
 };
 bars.onblur=()=>{if(cursor>=0)bars.children[cursor].classList.remove('sm-peek');read(null)};
}
const symbol=id=>{
 const ns='http://www.w3.org/2000/svg';
 const svg=document.createElementNS(ns,'svg'),use=document.createElementNS(ns,'use');
 svg.setAttribute('class','sm-icon');svg.setAttribute('aria-hidden','true');
 use.setAttribute('href','#gs-'+id);svg.append(use);return svg;
};
const rootIcon={embodied:'Boxes',ai:'BrainCircuit','robotics-automation':'Bot','chips-computing':'Cpu',
 health:'Activity','software-enterprise':'AppWindow',industrial:'Factory','auto-mobility':'Car',
 'energy-environment':'Zap','consumer-retail':'ShoppingBag','materials':'FlaskConical','media':'PlaySquare',
 finance:'Landmark','communications-electronics':'RadioTower','property-construction':'Building2',
 'education-talent':'GraduationCap','agriculture-food':'Sprout',aerospace:'Orbit','internet-it':'Globe',
 logistics:'Truck','tourism-hospitality':'Plane',other:'Layers',frontier:'Telescope','energy-materials':'BatteryCharging'};
function setupStudio(){
 $('fold').onclick=()=>{
  const small=root.classList.toggle('sm-narrow');
  $('fold').setAttribute('aria-expanded',String(!small));
  $('fold').title=small?'展开赛道栏':'收起赛道栏';
  $('fold').setAttribute('aria-label',$('fold').title);
  $('fold').replaceChildren(symbol(small?'PanelLeftOpen':'PanelLeftClose'));
 };
}
function directory(){
 for(const [key,title,count] of meta.roots){
  const a=link('', 'sectors.html?sector='+encodeURIComponent(key));
  a.dataset.root=key;
  a.title=title;a.setAttribute('aria-label',title+' · '+count+' 家');
  a.append(symbol(rootIcon[key]||'Layers'),elem('span',title),elem('small',numeral(count)));
  if(key==='embodied'){
   a.className='sm-emphasis';a.querySelector('span').textContent='具身智能专题';
  }
  a.onclick=e=>{if(key==='embodied'||e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return;e.preventDefault();openSector(key)};
  if(key==='embodied')$('roots').append(elem('h3','专题图谱'));
  if(key===meta.roots[1]?.[0])$('roots').append(elem('h3','主行业'));
  if(key==='unknown')$('roots').append(elem('h3','待核实'));
  $('roots').append(a);$('select').append(new Option(title+(key==='embodied'?'专题':''),key));
 }
 $('select').onchange=()=>$('select').value==='embodied'?location.assign('sectors.html'):openSector($('select').value);
 $('through').textContent='资料截至 '+meta.through.replaceAll('-','.');
}
function choose(id){
 part=part===id?'':id;leaf='';page=1;paint();serialize();
}
function showPage(n){
 page=n;renderRows();serialize();
 const title=$('heading');root.querySelector('.sm-results').scrollTop=0;if(title.getBoundingClientRect().top<0)title.scrollIntoView({block:'start'});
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
 const stat=(n,unit)=>{const tag=elem('span');tag.append(elem('strong',numeral(n)),' '+unit);return tag};
 $('total').replaceChildren(stat(base.length,'家公司'),stat(countEvents(base),'笔融资'));
 root.querySelectorAll('[data-range]').forEach(b=>pressed(b,+b.dataset.range===period));
 {
  const list=$('groups');list.replaceChildren();
  const rank=k=>k===PENDING?2:/待核|待归类/.test(k)?1:0;
  const header=elem('header');header.append(elem('h2','细分方向'),...(isBot()?[link('返回产业图谱','sectors.html')]:[]),link('产业矩阵 ↗','answer-work.html?type=sector&id='+encodeURIComponent(isBot()?'topic-embodied-intelligence':(meta.unified?'v2-':'')+sector)));list.append(header);
  for(const [id,members] of [...parts].sort((a,b)=>rank(a[0])-rank(b[0])||b[1].length-a[1].length)){
   const b=btn('',()=>choose(id),'sm-group');pressed(b,part===id);b.dataset.part=id;
   b.append(elem('span',isBot()?label(id):id),elem('b',numeral(members.length)+' 家'),elem('small','近 30 天 '+recent(members)+' 笔'));
   list.append(b);
  }
  if(!parts.size)list.append(elem('p','暂无匹配方向。'));
 }
 root.querySelector('.sm-results').scrollTop=0;
 leaves();renderRows();trend();
}
function clearInputs(){

 part='';term='';leaf='';page=1;period=0;stage='';$('search').value='';$('stage-filter').value='';
}
async function openSector(key,restore=false){
 if(!names.has(key))key=({consumer:'consumer-retail','consumer-services':'consumer-retail','consumer-lifestyle':'consumer-retail',transport:'auto-mobility','energy-materials':'energy-environment'})[key]||'unknown';
 if(!names.has(key))key='embodied';
 const v=++request;
 if(!restore){clearInputs();sector=key;serialize()}
 sector=key;
 document.title=names.get(key)+' · 赛道 · 观势';
 $('select').value=key;$('title').textContent=names.get(key)+(key==='embodied'?'专题':'');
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
  grid.hidden=false;$('info').hidden=true;$('groups').hidden=false;
  root.classList.add('sm-generic');paint();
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
$('search').oninput=e=>{term=e.target.value;page=1;paint();serialize(true)};
$('stage-filter').onchange=e=>{stage=e.target.value;page=1;paint();serialize()};
$('prev').onclick=()=>showPage(page-1);$('next').onclick=()=>showPage(page+1);
root.querySelectorAll('[data-range]').forEach(b=>b.onclick=()=>{period=+b.dataset.range;page=1;paint();serialize()});
window.addEventListener('popstate',restore);
setupStudio();directory();restore();
})();
