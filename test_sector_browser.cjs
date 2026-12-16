// Test the actual public data + first view, WebGL, keyboard, fallback and detail routes.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict'),path=require('node:path'),fs=require('node:fs');
const base=process.env.GUANSHI_PREVIEW_URL||'http://127.0.0.1:48287/';
const out=process.env.GUANSHI_SCREENSHOTS;
const site=base+'sectors.html';
(async()=>{
 const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome'});
 try{
 const p=await browser.newPage({viewport:{width:1480,height:974},locale:'zh-CN',reducedMotion:'reduce'});
 const errors=[],requests=[];
 p.on('pageerror',e=>{console.error(e);errors.push(e.message)});
 p.on('response',r=>{requests.push(r.url());if(r.status()>=400&&r.url().startsWith(base))errors.push(r.status()+' '+r.url())});
 const q=s=>p.locator(s),click=async s=>q(s).first().click({timeout:7500});
 const capture=async file=>{if(out){await p.mouse.move(1,1);await p.waitForTimeout(146);fs.mkdirSync(out,{recursive:true});await p.screenshot({path:path.join(out,file+'.png')})}};
 const state=(mode,part='')=>p.waitForFunction(([m,k])=>document.getElementById('assembly')?.shadowRoot?.getElementById('model')?.dataset.state?.startsWith(m+'|'+k+'|'),[mode,part],{timeout:25000});
 const tab=v=>click('[data-mode="'+v+'"]');
 const data=p.waitForResponse(r=>r.url().includes('sector-view-embodied.json'));
 await p.goto(site);await state(3);
 const meta=await q('#sector-data').evaluate(n=>JSON.parse(n.textContent)),rows=await (await data).json();
 const all=rows.flatMap(r=>r[3]);assert.equal(rows.length,meta.roots[0][2]);
 assert.equal(new Set(rows.map(r=>r[0])).size,rows.length);assert.equal(new Set(all.map(e=>e[3])).size,all.length);
 assert.equal(await q('#preview img').evaluate(async e=>{await e.decode();return e.naturalWidth}),1254);
 assert(!requests.some(u=>u.includes('sector-anatomy.bin')));
 assert.equal(await q('#stats b').first().textContent(),''+rows.length);
 await capture('original');
 const keys=await q('#preview button').evaluateAll(a=>a.map(b=>b.dataset.target));assert.equal(new Set(keys).size,33);
 const check=async k=>{
   const members=rows.filter(r=>r[2].some(a=>a[0]===k));
   assert.deepEqual((await q('#stats b').allTextContents()).slice(0,2),[String(members.length),String(members.flatMap(r=>r[3]).length)],k)
 };
 for(const key of keys){
  const k=/visor/.test(key)?'sensors':/hand/.test(key)?'hand':/upper|fore|shoulder/.test(key)?'arm':/socket|wrist|elbowUnit|hip|kneeUnit|ankle|waist/.test(key)?'parts':'body';
  await click('[data-target="'+key+'"]');await state(2,k);await check(k);
  assert(await q('#model').isVisible(),key);
  if(['shell','right_hand','right_thigh','right_upper','visor','left_hip'].includes(key))await capture(key);
  if(key==='right_hand'){
    const box=await q('#model').boundingBox(),x=box.x+box.width*.5,y=box.y+box.height*.48;
    const prev=await q('#model').getAttribute('data-state');
    await p.mouse.move(x,y);await p.mouse.down();await p.mouse.move(x+96,y+30,{steps:4});await p.mouse.up();
    await p.waitForTimeout(240);assert.notEqual(await q('#model').getAttribute('data-state'),prev);
    await click('#in');await click('#out');await click('#reset');
  }
  await tab(3);await state(3,k)
 }
 console.log('PASS',keys.length,'plate regions');
 await click('#all');await tab(1);await state(1);await capture('assembly');
 const bb=await q('#model').boundingBox();
 await p.mouse.click(bb.x+bb.width*.5,bb.y+bb.height*.076);await state(2,'sensors');
 await tab(0);await state(0,'sensors');await click('#all');await state(0);await capture('whole');
 await q('#spread').fill('55');await state(1);assert.equal(await q('#number').innerText(),'55%');
 await click('#apart');await click('#source');assert.equal(await q('#sources a').count(),4);
 await p.keyboard.press('Escape');await click('#concept');await q('#reference img').evaluate(e=>e.decode());await p.keyboard.press('Escape');
 const cats=await q('#systems .entry').evaluateAll(a=>a.map(b=>b.dataset.name));
 for(const k of cats){await click('[data-name="'+k+'"] > button');await check(k)}
 await click('[data-name=arm] button');await click('#events');await click('#find');await q('#query').fill('星海图');
 assert(await q('#rows .row').count()>0);await click('#firms');await click('#rows .row');
 assert.match(await q('.more:not([hidden]) a').first().getAttribute('href'),/company\.html\?id=/);
 await click('#find');await tab(3);
 for(const w of [1920,1440,1280,1100,1060,960,866,845,768,430,390,360,320]){
  await p.setViewportSize({width:w,height:884});await p.waitForTimeout(90);
  const bad=await p.evaluate(()=>{
   const r=document.querySelector('#assembly').shadowRoot,f=s=>r.querySelector(s).getBoundingClientRect();
   return [document.documentElement.scrollWidth-innerWidth,f('#views').right-f('.mini').left,Number(/NaN/.test(r.querySelector('#wire').innerHTML)) * 40];
  });
  if([390,960].includes(w))await capture('width-'+w);
  assert(Math.max(...bad)<3,w+' '+bad)
 }
 await click('[data-target=right_hand]');await state(2,'hand');await capture('mobile-hand');
 await p.setViewportSize({width:1440,height:951});await tab(3);await click('[data-name=arm] button');await click('#filterLink');
 const ready=()=>q('.sm-company').first().waitFor();await ready();
 await q('#sm-leaves button').filter({hasText:'工业与通用机械臂'}).click();
 await q('#sm-search').fill('星海图');assert.equal(await q('.sm-company').count(),1);
 await click('.sm-extra summary');assert.match(await q('.sm-basis').innerText(),/A1XY/);
 await p.reload();await ready();assert.equal(await q('#sm-search').inputValue(),'星海图');
 await click('#sm-clear');await click('#sm-next');assert.match(await q('#sm-page').innerText(),/^2 /);
 await q('#sm-stage-filter').selectOption('seed');assert.match(await q('.sm-deal').first().innerText(),/天使|种子|Seed|Angel/i);
 await click('[data-root=ai]');await q('.sm-group').first().waitFor();await click('.sm-group');await ready();
 await p.addInitScript(()=>{window.WebGL2RenderingContext=undefined});
 await p.goto(site);await state(3);await click('[data-target=right_hand]');await check('hand');assert.equal(await q('#model').isVisible(),false);
 assert.deepEqual(errors,[]);
 console.log('PASS',meta.through,rows.length,'companies',all.length,'events',cats.length,'categories, 13 widths, 3D, detail filters and fallback');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
