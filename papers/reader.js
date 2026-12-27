const $=selector=>document.querySelector(selector);
const {works,people}=JSON.parse($('#edition').textContent);
const talent=$('#library').dataset.view==='talent', study=$('#study'), shelf=$('#shelf');
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const outside=(url,t)=>`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${esc(t)} ↗</a>`;
const workFor=p=>works.find(w=>w.id===p.work);
const unique=list=>[...new Set(list)];
const params=new URLSearchParams(location.search);
const matches=(key,val)=>!params.get(key)||params.get(key)===val;
const fold=t=>t.toLowerCase().replace(/[\s.·-]+/g,'');
const current=()=>params.get('id')||location.hash.slice(1);
function signal(p){
  const profile=p.profile;
  if(!profile)return '待补资料';
  if(profile.status==='founded')return '已有创办经历';
  if(profile.status==='intent')return '本人公开筹备';
  return '未见明确意向';
}
function contributions(p){
  const records=p.practice||[];
  if(!records.length)return '';
  return '<div class="contributions">'+records.map(r=>
    `<div><small>${esc(r.kind)}　${outside(r.url,r.project)} ${r.date?'<time>'+esc(r.date)+'</time>':''}</small><p>${esc(r.fact)}</p></div>`).join('')+'</div>';
}
function profileRow(p){
  return [p.profile,p.prior].map(profileFact).join("");
}
function profileFact(r){
  if(!r)return '';
  return `<div class="profile-fact"><b>${esc(r.org)}</b> · ${esc(r.fact)}
     <small>${outside(r.url,r.title)}　${r.announced?esc(r.announced)+" 表态　":""}核对于 ${esc(r.checked)}</small></div>`;
}
const fields=talent?people.map(workFor):works;
function select(key,title,values){
  return `<select id="lib-${key}" aria-label="${title}"><option value="">全部${title}</option>`+
    unique(values).map(v=>`<option${params.get(key)===v?' selected':''}>${esc(v)}</option>`).join('')+'</select>';
}
$('#filters').innerHTML='<div class="tracks" role="group" aria-label="赛道">'+['','AI','具身'].map(t=>
  `<button data-track="${t}">${t||'全部'}</button>`).join('')+'</div>'+
  select('company','公司',fields.map(w=>w.company))+
  (talent?select('role','署名',['第一署名','第二署名','通讯作者',...(people.some(p=>p.equal)?['共同贡献']:[])])+
    select('signal','创业线索',people.map(signal))+
    select('practice','实践',['有项目记录',...unique(people.flatMap(p=>(p.practice||[]).map(r=>r.kind)))])+
    `<input id="lib-find" type="search" placeholder="姓名、拼音、公司或项目" aria-label="搜索人才" value="${esc(params.get('q')||'')}">`:
    select('topic','方向',works.map(w=>w.topic)));
let timer,step,value,active,variant;
const interventions={moe:['激活方式','共享 + 2 位','仅路由 3 位'],rt2:['杯子运动','静止','移动 200 ms','移动 500 ms']};
function stop(){
  clearInterval(timer);timer=null;
  if($('#play'))$('#play').textContent=step===2?'重播':'播放';
}
function draw(){
  const [svg,readout]=active.frames?illustrate(active.frames[step],value):scenes[active.id](step,value,variant);
  $('#experiment').unpauseAnimations();
  $('#experiment').innerHTML=svg;
  $('#readout').textContent=String(readout).replace(/(\d) (mm|cm)\b/g,'$1\u00a0$2');
  $('#explain').textContent=active.steps[step][1];
  document.querySelectorAll('[data-step]').forEach((el,i)=>el.setAttribute('aria-pressed',step===i));
  document.querySelectorAll('[data-pick]').forEach((el,i)=>el.setAttribute('aria-pressed',value===i));
  document.querySelectorAll('[data-variant]').forEach((el,i)=>el.setAttribute('aria-pressed',variant===i));
  if(active.id==='moe'){
    const knobs=$('[data-variant]').parentElement;
    knobs.hidden=step!==2;
    $('[data-pick]').parentElement.hidden=step===0;
  }
  if($('#level'))$('#level').textContent=value+' '+active.unit;
  $('#play').textContent=timer?'暂停':step===2?'重播':'播放';
}
function studySection(w,[heading,...copy],i){
  const t=w.tables?.find(table=>table.after===i)||w.table;
  const refs=w.references?.[i];
  const links=refs?'<div class="citations">'+refs.map(([name,url])=>outside(url,name)).join('')+'</div>':'';
  const lab=w.id==='j-space'&&i===3?`<figure class="jlab"><svg id="swap-plane" role="img" aria-label="A 与 B 方向上的分量随交换强度变化" viewBox="0 0 530 278"></svg>
    <output id="swap-data" for="swap-strength"></output><label class="knobs"><span id="swap-number"></span>
    <input id="swap-strength" type="range" min="0" max="20" value="0" aria-label="交换强度，单位为十分之一"></label></figure>`
    :w.id==='j-space'&&i===10?`<figure class="jlab"><div class="tracks"><button data-benchmark="0">伪造缺陷</button><button data-benchmark="1">隐藏指令</button></div>
    <div id="score-bars" aria-live="polite"></div><small>图 49、50 的模型评审均分，每例采样 5 次。量程 0 到 1，越低越诚实。差距按图中取整后的分数相减，并非出错率。</small></figure>`:'';

  const comparison=t?.after===i?`<div class="benchmark"><table><caption>${esc(t.title)}</caption>
  <thead><tr>${t.head.map(e=>'<th>'+esc(e)+'</th>').join('')}</tr></thead>
  <tbody>${t.rows.map(row=>'<tr>'+row.map(e=>'<td>'+esc(e)+'</td>').join('')+'</tr>').join('')}</tbody></table>
  <small>${esc(t.source)}</small></div>`:'';
  return `<section id="part-${i}"><h2><span>${String(i+1).padStart(2,'0')}</span>${esc(heading)}</h2>
  ${copy.map((t,j)=>(j===copy.length-1?lab:'')+(t.length<90&&t.includes(' = ')?'<p class="math">'+esc(t)+'</p>':'<p>'+esc(t)+'</p>')).join('')}${comparison}${labMarkup(w,i)}${links}</section>`;
}
function openStudy(w){
  active=w;step=0;variant=0;
  const intervention=interventions[w.id];value=w.range?w.range[2]:0;
  document.title=w.name+' · 论文 · 观势';
  const authors=people.filter(p=>p.work===w.id).sort((a,b)=>a.position-b.position);
  const buttons=(items,key)=>items.map((t,i)=>`<button data-${key}="${i}">${esc(t)}</button>`).join('');
  study.innerHTML=`<div class="byline"><span>${esc(w.company)}　·　${w.frames?'机构收录 ':''}${w.date}　·　${esc(w.type)}</span>${outside(w.source,'阅读原文')}</div>
  <h1>${esc(w.question)}</h1><p class="lead">${esc(w.intro)}</p>
  <nav class="study-jumps" aria-label="论文导航">
    <a href="?id=${w.id}#mechanism">机制</a>
    ${w.id==='paper-6f16340ca6b081b4'?'<a href="?id='+w.id+'#part-7">实验</a><a href="?id='+w.id+'#part-11">局限</a>':''}
    <a href="?id=${w.id}#chapters">章节</a>
    ${authors.length?'<a href="?id='+w.id+'#authors">作者 · '+authors.length+'</a>':''}
    <a href="judgments.html?cite=paper:${w.id}">引用到判断</a><a href="canvas.html?cite=paper:${w.id}">加入画布</a>
  </nav>
  <figure id="mechanism"><div class="sequence">${buttons(w.steps.map((t,i)=>(i+1)+' '+t[0]),'step')}<button id="play">播放</button></div>
  <svg viewBox="0 0 560 278" id="experiment" role="img" aria-label="${esc(w.name+' · '+w.topic)}"></svg>
  <div id="readout" aria-live="polite"></div>
  <div class="knobs"><span>${esc(w.control)}</span>${w.range?`<input type="range" aria-label="${esc(w.control)}" min="${w.range[0]}" max="${w.range[1]}" value="${value}"><output id="level"></output>`:buttons(w.options,'pick')}</div>
  ${intervention?`<div class="knobs"><span>${intervention[0]}</span>${buttons(intervention.slice(1),'variant')}</div>`:''}</figure>
  <p id="explain" aria-live="polite"></p><p class="caveat">${esc(w.note)}</p>
  ${w.sections.length?`<details class="contents" id="chapters"><summary>跳到章节 · ${w.sections.length} 节</summary><nav>${w.sections.map(([h],i)=>`<a href="?id=${w.id}#part-${i}">${String(i+1).padStart(2,'0')}　${esc(h)}</a>`).join('')}</nav></details>`:''}
  ${w.sections.map((section,i)=>studySection(w,section,i)).join('')}
  <details><summary>${esc(w.quiz[0])}</summary><p>${esc(w.quiz[1])}</p></details>
  ${authors.length?`<div class="authors" id="authors"><a href="talent.html?work=${w.id}">相关人才 · ${authors.length} 人 →</a>
  <div>${authors.map(p=>`<a href="talent.html?work=${w.id}&amp;person=${encodeURIComponent(p.name)}">${esc(p.zh||p.name)}</a>`).join('')}</div></div>`:''}
  <footer>${outside(w.source,w.title)}<br>${esc(w.ref)} ${w.extra?outside(w.extra,'团队解读'):''} ${w.preprint?outside(w.preprint.url,'预印本首发 '+w.preprint.date):''}</footer>`;
  if(w.lab)sensitivityLab(w.lab);
  if(w.comparison)pairLab(w.comparison);
  if($('#swap-strength'))coordinateLab();
  if($('#score-bars'))reflectionLab();
  $('#play').onclick=()=>{
    if(timer){stop();$('#experiment').pauseAnimations();return;}
    if(step===2)step=0;
    $('#experiment').unpauseAnimations();
    timer=setInterval(()=>{step++;if(step===2)stop();draw();},5000);draw();
  };
  study.querySelectorAll('[data-step]').forEach((b,i)=>b.onclick=()=>{stop();step=i;draw();});
  study.querySelectorAll('[data-pick]').forEach((b,i)=>b.onclick=()=>{stop();value=i;draw();});
  study.querySelectorAll('[data-variant]').forEach((b,i)=>b.onclick=()=>{stop();variant=i;step=2;draw();});
  if(w.range)study.querySelector('input').oninput=e=>{stop();value=+e.target.value;draw();};
  draw();
}
function role(p){
  if(p.contributor)return '报告贡献者 · 第 '+p.position+' 位';
  if(p.work==='transformer')return '随机排序 · 第 '+p.position+' 位';
  if(p.work==='rt2')return '字母排序 · 第 '+p.position+' 位';
  if(p.work==='diffusion-policy'&&p.equal)return '共同一作 · 第 '+p.position+' 位';
  return p.position===1?'第一署名':p.position===2?'第二署名':'第 '+p.position+' 署名';
}
function renderPeople(){
  const query=fold(params.get('q')||'');
  const filtered=people.filter(p=>{
    const w=workFor(p), roleKey=params.get('role');
    const practice=params.get('practice');
    if(practice&&!(p.practice||[]).some(r=>practice==='有项目记录'||r.kind===practice))return false;
    return matches('signal',signal(p))&&matches('work',p.work)&&matches('company',w.company)&&matches('track',w.track)&&
      (!roleKey||(roleKey==='通讯作者'?p.corresponding:roleKey==='共同贡献'?p.equal:roleKey===role(p)||(p.work==='diffusion-policy'&&p.equal&&roleKey==='第一署名')))&&
      fold([p.name,p.name.split(' ').reverse().join(''),p.zh,p.area,p.bio,w.name,p.profile?.org,p.profile?.fact,...(p.practice||[]).map(r=>r.project+' '+r.fact)].join(' ')).includes(query);
  });
  const pin=params.get('person');
  if(params.has('practice'))filtered.sort((a,b)=>(b.practice[0].date||'').localeCompare(a.practice[0].date||''));
  if(pin)filtered.sort((a,b)=>Number(b.name===pin)-Number(a.name===pin));
  const selected=works.find(w=>w.id===params.get('work'));
  if(!filtered.length){empty();return;}
  study.innerHTML=`<div class="people-info"><strong>${filtered.length} 位作者</strong>
  ${selected?`<button id="unpin">${esc(selected.name)} ×</button>`:''}
  <span>公司按论文发布方筛选。项目关联不代表个人开发。筹备仅采信本人公开表态，未表态不代表没有计划。</span></div>`+
    filtered.map(p=>{
      const w=workFor(p);
      return `<section class="person"><div><h2>${esc(p.zh||p.name)}</h2>${p.zh?'<p>'+esc(p.name)+'</p>':''}
        <strong>${esc(p.area.replace(/^论文主题：/,''))}</strong><div class="signal" data-kind="${esc(p.profile?.status||'unknown')}">${signal(p)}</div></div>
        <div><div class="credits"><a href="papers.html?id=${w.id}">${esc(w.name)}</a> · ${role(p)}${p.equal&&p.work!=='diffusion-policy'?' · 共同贡献':''}　${outside(w.id==='rt2'?'https://arxiv.org/html/2307.15818v1#A1':w.source,w.id==='rt2'?'贡献附录':'核对署名')}</div>
        ${p.corresponding?`<p>通讯作者　${outside(p.corresponding[1],p.corresponding[0])}</p>`:''}
        <p>${esc(p.bio)}</p>${profileRow(p)}${contributions(p)}<p class="ask">可追问　${esc(p.ask)}</p></div>
        <div class="sources">${p.links.filter(([,url])=>url!==p.profile?.url).map(([t,url])=>outside(url,t)).join('')}</div></section>`;
    }).join('');
  if($('#unpin'))$('#unpin').onclick=()=>filter('work','');
}
function empty(){
  shelf.innerHTML='';
  document.title=(talent?'人才':'论文')+' · 观势';
  shelf.innerHTML='';
  study.innerHTML='<div class="none">没有符合条件的'+(talent?'已核实作者':'论文')+'。<button>清除筛选</button></div>';
  study.querySelector('button').onclick=()=>location.assign(location.pathname);
}
function render(){
  stop();
  document.querySelectorAll('[data-track]').forEach(b=>b.setAttribute('aria-pressed',b.dataset.track===(params.get('track')||'')));
  if(talent){renderPeople();return;}
  const list=works.filter(w=>matches('company',w.company)&&matches('track',w.track)&&matches('topic',w.topic));
  if(!list.length){empty();return;}
  const activeWork=list.find(w=>current()===w.id)||list[0];
  shelf.innerHTML=list.map(w=>{
    const link=new URLSearchParams(params);link.set('id',w.id);
    return `<a href="?${esc(link)}"${w===activeWork?' aria-current="page"':''}><small>${esc(w.company)} · ${w.date.slice(0,4)}</small><strong>${esc(w.name)}</strong><span>${esc(w.topic)}</span></a>`;
  }).join('');
  openStudy(activeWork);
  if(params.has('id')&&location.hash)requestAnimationFrame(()=>document.getElementById(location.hash.slice(1))?.scrollIntoView({block:'start'}));
  const here=shelf.querySelector('[aria-current]');
  shelf.scrollLeft=Math.max(0,here.offsetLeft);
  shelf.scrollTop=Math.max(0,here.offsetTop);
}
function filter(key,v){
  if(v)params.set(key,v);else params.delete(key);
  params.delete('id');params.delete('person');
  history.replaceState(null,'',location.pathname+(params.size?'?'+params:''));
  render();
}
document.querySelectorAll('[data-track]').forEach(b=>b.onclick=()=>filter('track',b.dataset.track));
document.querySelectorAll('#filters select').forEach(el=>el.onchange=()=>filter(el.id.slice(4),el.value));
if(talent)$('#lib-find').oninput=e=>filter('q',e.target.value);
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop();});
render();

// Only render vetted formula types. Article text is never evaluated as code.
function labMarkup(w,i){
  const l=w.lab, c=w.comparison;
  if(l?.after===i)return `<figure class="jlab sensitivity"><strong>${esc(l.title)}</strong>
    <div class="jpair"><label for="lab-x">${esc(l.x)} <b id="lab-input"></b></label>
    <span>${esc(l.y)} <output id="lab-result" for="lab-x" aria-live="polite"></output></span></div>
    <svg id="curve" viewBox="0 0 480 172" role="img" aria-label="${esc(l.x+'与'+l.y+'的关系')}"></svg>
    <input id="lab-x" type="range" min="${l.min}" max="${l.max}" step="${l.step}" value="${l.start}">
    <div class="jpair"><small>${l.min}${esc(l.unit)}</small><small>${l.max}${esc(l.unit)}</small></div>
    <div id="calculation"></div><p>${esc(l.lesson)}</p><small>${esc(l.source)}</small></figure>`;
  if(c?.after===i)return `<figure class="jlab pair-lab"><strong>${esc(c.title)}</strong>
    <div class="knobs">${c.rows.map(([name],j)=>`<button data-pair="${j}">${esc(name)}</button>`).join('')}</div>
    <div id="pairs" aria-live="polite"></div><small>${esc(c.source)}</small></figure>`;
  return '';
}
function fmtNumber(n){
  return n===0?'0':Math.abs(n)<0.0001||Math.abs(n)>=1e7?n.toExponential(3):String(Number(n.toPrecision(6)));
}
function sensitivityLab(l){
  const {a,b,min,max,kind}=l;
  const calc=x=>({
    linear:()=>a*x+b, inverse:()=>a/x+b, ratio:()=>b*x/(a+x),
    power:()=>b*Math.pow(a,x), logistic:()=>1/(1+Math.exp(-(a*x+b))),
    remaining:()=>a*(1-x/100)+b
  }[kind]());
  const y0=calc(min),y1=calc(max),lo=Math.min(y0,y1),hi=Math.max(y0,y1);
  const pt=x=>[10+(x-min)/(max-min)*460,152-131*((calc(x)-lo)/(hi-lo||1))];
  const line=Array.from({length:121},(_,j)=>pt(min+(max-min)*j/120).map(v=>v.toFixed(2)).join(' ')).join(' L');
  const input=$('#lab-x');
  const shift=b===0?'':b>0?' + '+b:' − '+Math.abs(b);
  const update=()=>{
    const x=+input.value,y=calc(x),[u,v]=pt(x);
    const formula={
      linear:a+' × '+x+shift, inverse:a+' ÷ '+x+shift, ratio:b+' × '+x+' ÷ ('+a+' + '+x+')',
      power:b+' × '+a+' ^ '+x, logistic:'1 ÷ (1 + exp(−('+a+' × '+x+shift+')))',
      remaining:a+' × (1 − '+x+' / 100)'+shift
    }[kind];
    $('#lab-input').textContent=x+l.unit;
    $('#lab-result').textContent=fmtNumber(y)+l.out;
    $('#calculation').textContent=formula+' ≈ '+fmtNumber(y);
    $('#curve').innerHTML=path('M10 157 H470',gray,1)+path('M'+line,blue,3)+
       path('M'+u+' 157 V'+v,teal,1.8)+dot(u,v,7,teal)+dot(u,v,3,'white')+
       label(10,y0>y1?48:126,esc(fmtNumber(y0)),ink,17).replace('<text','<text text-anchor="start"')+
       label(470,y1>y0?48:126,esc(fmtNumber(y1)),ink,17).replace('<text','<text text-anchor="end"');
  };
  input.oninput=update;update();
}
function pairLab(c){
  const buttons=[...document.querySelectorAll('[data-pair]')];
  const limit=Math.max(...c.rows.flatMap(([,a,b])=>[a,b]),Number.MIN_VALUE);
  const bar=(v,j,labels)=>`<div class="jpair"><span>${esc(labels[j])}</span><b>${fmtNumber(v)}${esc(c.unit)}</b></div>
    <div class="pairbar"><div style="width:${v/limit*100}%;background:${j?teal:blue}"></div></div>`;
  function show(i){
    const [,a,b,comment]=c.rows[i];
    buttons.forEach((el,j)=>el.setAttribute('aria-pressed',i===j));
    const unit=['%','％'].includes(c.unit)?' 个百分点':c.unit;
    const labels=active.id==='oversight'?[['全体尝试题（含最重要题）','最重要题'],['任职年限最短组','任职年限最长组']][i]:c.labels;
    $('#pairs').innerHTML=bar(a,0,labels)+bar(b,1,labels)+`<strong>后者减前者　${b>a?'+':''}${fmtNumber(b-a)}${esc(unit)}</strong><p>${esc(comment)}</p>`;
  }
  buttons.forEach((el,j)=>el.onclick=()=>show(j));show(0);
}
