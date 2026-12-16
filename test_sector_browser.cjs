// Use an isolated browser with GUANSHI_PREVIEW_URL pointing to a built or published site.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const path=require('node:path'),fs=require('node:fs');
const site=process.env.GUANSHI_PREVIEW_URL||'http://127.0.0.1:8873/';
const out=process.env.GUANSHI_SCREENSHOTS;
const url=x=>new URL(x,site).href;
const local=site.startsWith('http://127.0.0.1:');
(async()=>{
 const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome'});
 try{
  const p=await browser.newPage({viewport:{width:1440,height:920},locale:'zh-CN',timezoneId:'Asia/Shanghai'});
  p.setDefaultTimeout(local?9000:26000);
  const errors=[];
  p.on('pageerror',e=>{console.error(e);errors.push(e.message)});
  p.on('response',r=>{if(r.status()>=400&&r.url().startsWith(site))errors.push(r.status()+' '+r.url())});
  const capture=async file=>{if(out){fs.mkdirSync(out,{recursive:true});await p.screenshot({path:path.join(out,file+'.png')})}};
  const ready=()=>p.locator('.sm-company').first().waitFor();
  const part=id=>p.locator('[data-part="'+id+'"]');
  const dataset=p.waitForResponse(r=>r.url().includes('sector-view-embodied.json'));
  await p.goto(url('sectors.html'),{waitUntil:'domcontentloaded'});
  await ready();
  const meta=await p.locator('#sector-data').evaluate(n=>JSON.parse(n.textContent));
  const rows=await (await dataset).json();
  const recent=new Date(Date.parse(meta.through)-29*86400000).toISOString().slice(0,10);
  const all=rows.flatMap(r=>r[3]),news=all.filter(e=>e[0]&&e[0]>=recent);
  assert.equal(rows.length,meta.roots[0][2]);
  assert.equal(new Set(rows.map(row=>row[0])).size,rows.length);
  assert.equal(new Set(all.map(e=>e[3])).size,all.length);
  assert.equal(await p.locator('header.top a[aria-current=page]').first().innerText(),'赛道');
  assert.equal(await p.locator('#sm-roots a').count(),meta.roots.length);
  assert.equal(await p.locator('.sm-pin').count(),10);
  assert.match(await p.locator('#sm-changes').innerText(),new RegExp(news.length+' 笔'));
  await p.waitForFunction(()=>document.querySelector('#sm-model').style.opacity==='1');
  const metrics=await p.evaluate(()=>({data:performance.getEntriesByType('resource').filter(e=>/sector-view|sector-map|sector-robot/.test(e.name)).map(e=>[e.name.split('/').pop().split('?')[0],e.encodedBodySize,Math.round(e.duration)]),firstPaint:performance.getEntriesByName('first-contentful-paint')[0]?.startTime}));
  console.log('source',meta.through,rows.length,all.length,news.length,meta.roots.length,JSON.stringify(metrics));
  assert.equal(metrics.data.filter(i=>i[0].startsWith('sector-view-')&&!i[0].includes('embodied')).length,0);
  await capture('overview');
  const checkTrend=async(events,days=0)=>{
   const start=new Date(meta.through+'T00:00:00Z');
   if(days)start.setUTCDate(start.getUTCDate()-days+1);
   else {start.setUTCDate(1);start.setUTCMonth(start.getUTCMonth()-11)}
   const dates=events.filter(e=>/^\d{4}-\d\d-\d\d$/.test(e[0])&&e[0]>=start.toISOString().slice(0,10)).map(e=>e[0]);
   const bars=await p.locator('#sm-bars .sm-bar-unit').evaluateAll(nodes=>nodes.map(n=>n.getAttribute('aria-label')));
   assert.equal(bars.reduce((sum,s)=>sum+Number(s.split(' · ')[1].split(' ')[0]),0),dates.length);
   if(!days||days===365){
    for(const bar of bars){
     const [month,n]=bar.split(' · ');
     assert.equal(n,dates.filter(d=>d.startsWith(month.replace('.','-'))).length+' 笔');
    }
   }
   assert.match(await p.locator('#sm-history-total').textContent(),new RegExp(' · '+dates.length+' 笔$'));
  };
  await checkTrend(all);
  const x=await p.locator('#sm-wires g:first-child circle').first().getAttribute('cx');
  await p.locator('#sm-fold').click();assert.equal(await p.locator('#sm-fold').getAttribute('aria-expanded'),'false');
  await p.locator('#sm-fold').click();
  const board=p.locator('#sm-board'),pose=p.locator('#sm-pose');
  const waitForSite=key=>p.waitForFunction(key=>{
    const el=document.querySelector('#sm-board');
    return el.dataset.site===key&&!el.classList.contains('sm-changing')&&(key||+el.dataset.scale>8);
  },key);
  const span=async()=>+(await board.getAttribute('data-scale'));
  const angle=async()=>+(await board.getAttribute('data-angle'));
  const overview=await span(),startingAngle=await angle();
  assert(overview>8);
  await pose.click();await waitForSite('chest');
  assert.equal(await pose.getAttribute('aria-pressed'),'true');
  assert(await span()<overview/2);
  await capture('close-up');
  await pose.click();await waitForSite('');
  // Click the model surface itself (no label or dot), including opposite limbs.
  // Each pair selects one sector but must have two independent orbit centres.
  const canvas=await p.locator('#sm-model').boundingBox();
  for(const [u,v,key,name] of [
    [.325,.45,'nearFore','机械臂'],[.698,.427,'farFore','机械臂'],
    [.341,.532,'nearHand','灵巧手'],[.682,.523,'farHand','灵巧手'],
    [.333,.363,'nearElbow','零部件'],[.687,.364,'farElbow','零部件'],
    [.447,.715,'nearKnee','零部件'],[.56,.712,'farKnee','零部件']
  ]){
   await p.mouse.click(canvas.x+canvas.width*u,canvas.y+canvas.height*v);
   await p.waitForTimeout(30);
   try{await waitForSite(key)}catch(e){
    throw Error(key+' got '+await board.getAttribute('data-site')+' / '+await p.locator('#sm-heading').textContent());
   }
   assert.equal(await p.locator('#sm-heading').textContent(),name);
   assert(await span()<overview*.4);
   assert(Math.abs((await angle())-startingAngle)>.3);
   if(key==='nearHand'){
    await capture('hand');
    const current=await span();
    await p.locator('#sm-in').click();
    await p.waitForFunction(s=>+document.querySelector('#sm-board').dataset.scale<s-.01,current);
    await p.locator('#sm-out').click();
    await p.waitForFunction(s=>Math.abs(+document.querySelector('#sm-board').dataset.scale-s)<.005&&!document.querySelector('.sm-changing'),current);
   }
   if(key==='farKnee')await capture('knee');
   await pose.click();await waitForSite('');
   assert.equal(await p.locator('#sm-heading').textContent(),name);
  }
  await p.locator('#sm-clear').click();await waitForSite('');
  await p.locator('#sm-max').click();assert.equal(await p.locator('#sm-max').getAttribute('aria-pressed'),'true');
  await p.keyboard.press('Escape');assert.equal(await p.locator('#sm-max').getAttribute('aria-pressed'),'false');
  // Escape may resolve before the resize observer has projected the small stage.
  // Compare against the normal view captured before expanding, never the outgoing frame.
  await p.waitForFunction(x=>document.querySelector('#sm-wires circle').getAttribute('cx')===x,x);
  await p.locator('#sm-right').click();
  await p.waitForFunction(x=>document.querySelector('#sm-wires circle').getAttribute('cx')!==x,x);
  await p.locator('#sm-reset').click();
  await p.waitForFunction(x=>document.querySelector('#sm-wires circle').getAttribute('cx')===x,x);
  const dot=await p.locator('#sm-wires circle').first().boundingBox();
  await p.mouse.click(dot.x+dot.width/2,dot.y+dot.height/2);
  assert.equal(await p.locator('#sm-heading').textContent(),'大脑');
  await waitForSite('crown');
  const zoomedAngle=await angle(),zoomedHeight=await span();
  const rect=await p.locator('#sm-model').boundingBox();
  await p.mouse.move(rect.x+rect.width/2,rect.y+rect.height/2);
  await p.mouse.down();await p.mouse.move(rect.x+rect.width*.7,rect.y+rect.height/2,{steps:5});await p.mouse.up();
  await p.waitForFunction(x=>document.querySelector('#sm-wires circle').getAttribute('cx')!==x,x);
  assert(Math.abs(await angle()-zoomedAngle)>.2);
  assert.equal(await span(),zoomedHeight);
  await p.locator('#sm-reset').click();await waitForSite('');
  await p.locator('#sm-clear').click();
  for(const [key,title] of Object.entries(meta.parts)){
   const members=rows.filter(r=>r[2].some(g=>g[0]===key));
   const n=members.flatMap(r=>r[3]).filter(e=>e[0]&&e[0]>=recent).length;
   const pin=key==='service'?p.locator('#sm-service'):part(key);
   if(key!=='service'){
    assert.equal(await pin.locator('b').textContent(),members.length+' 家');
    assert.equal(await pin.locator('small').textContent(),n?'+'+n+' 笔':'');
   }else if(!members.length)continue;
   await pin.click();
   await checkTrend(members.flatMap(r=>r[3]));
   if(key==='arm'){
    await p.mouse.move(5,5);await waitForSite('nearUpper');await capture('arm-mode');
    for(const days of [30,90,365,0]){
     await p.locator('[data-range="'+days+'"]').click();
     await checkTrend(members.flatMap(r=>r[3]),days);
    }
   }
   assert.equal(await p.locator('#sm-heading').textContent(),title);
   assert.equal(await p.locator('#sm-count').innerText(),members.length+' 家 · '+members.flatMap(r=>r[3]).length+' 笔');
  }
  await part('arm').click();
  await p.locator('#sm-leaves button').filter({hasText:'工业与通用机械臂'}).click();
  await p.locator('#sm-search').fill('星海图');
  assert.equal(await p.locator('.sm-company').count(),1);
  await p.locator('.sm-extra summary').first().click();
  assert.match(await p.locator('.sm-basis').innerText(),/A1XY/);
  assert.match(await p.locator('.sm-basis a').first().getAttribute('href'),/galaxea-ai/);
  assert.equal(await p.locator('.sm-basis a[href*="galaxea-ai"]').count(),1);
  await capture('arm');
  await p.reload();await ready();
  assert.equal(await p.locator('#sm-search').inputValue(),'星海图');
  assert.equal(await part('arm').getAttribute('aria-pressed'),'true');
  assert.match(await p.locator('#sm-leaves [aria-pressed=true]').innerText(),/机械臂/);
  await p.locator('.sm-name').first().click();
  await p.locator('#aw-result').getByText(/星海图/).first().waitFor();
  await p.goBack();await ready();await p.locator('#sm-clear').click();
  await p.locator('[data-range="30"]').click();
  assert.match(await p.locator('#sm-total').innerText(),new RegExp(news.length+' 笔融资'));
  await checkTrend(all,30);
  const firstName=await p.locator('.sm-name').first().innerText();
  await p.locator('.sm-deal').first().click();
  await p.locator('#record a[href^=http]').first().waitFor();
  assert.equal(await p.locator('h1').first().textContent(),firstName);
  console.log('deal',firstName,await p.locator('#record a[href^=http]').filter({hasText:'来源'}).count());
  await p.goBack();await ready();await p.locator('#sm-clear').click();
  await p.locator('#sm-next').click();assert.match(await p.locator('#sm-page').innerText(),/^2 /);
  await p.locator('#sm-stage-filter').selectOption('seed');
  assert.match(await p.locator('.sm-deal').first().innerText(),/天使|种子|Seed|Angel/i);
  await checkTrend(all.filter(e=>require('./industry-layout').stageColumn(e[1])==='种子/天使'));
  await p.locator('#sm-search').fill('xx-non-existing-robot-xx');
  await p.locator('.sm-empty button').click();await ready();
  await p.locator('[data-root=ai]').click();await p.locator('.sm-group').first().waitFor();
  await p.locator('.sm-group').first().click();await ready();await capture('ai');
  await p.locator('[data-root=embodied]').click();await ready();
  for(const width of [1440,1280,1100,1024,901,834,760,680,430,390,360,320]){
   await p.setViewportSize({width,height:width>=1000?900:844});
   await p.waitForTimeout(130);
   const failed=await p.evaluate(()=>{
    const bad=Array.from(document.querySelectorAll('.sm-pin,.sm-range button,.sm-controls,header.top nav')).filter(e=>e.scrollWidth>e.clientWidth+2);
    const names=bad.map(e=>e.className+':'+e.textContent.trim().slice(0,12));
    if(document.documentElement.scrollWidth>innerWidth+1)names.push('page overflow');
    if(Array.from(document.querySelectorAll('#sm-wires path')).some(el=>!el.getAttribute('d')||/NaN/.test(el.getAttribute('d'))))names.push('broken link');
    return names;
   });
   assert.deepEqual(failed,[],width+' '+failed);
   if(width===390||width===320)await capture('mobile-'+width);
  }
  await part('brain').click();await waitForSite('crown');
  assert((await p.locator('.sm-name').first().boundingBox()).y<844);
  await capture('mobile-selection');
  await p.locator('#sm-select').selectOption('robotics-automation');
  await p.locator('.sm-group').first().waitFor();
  assert.equal(await p.locator('#sm-chart').isVisible(),false);
  await p.addInitScript(()=>Object.defineProperty(window,'WebGL2RenderingContext',{value:undefined}));
  await p.goto(url('sectors.html'));await ready();
  await p.locator('.sm-controls').waitFor({state:'hidden'});
  await part('hand').click();assert.equal(await p.locator('#sm-heading').textContent(),'灵巧手');
  assert.deepEqual(errors,[]);
  console.log('PASS model, 8 limb targets, focus, rotation, zoom, return, monthly and daily aggregates, parts, evidence, archive, sources, round, days, pagination, mobile, fallback');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
