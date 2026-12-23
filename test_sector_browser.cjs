// Test the actual public data + first view, interactive plate and detail routes.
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
 const data=p.waitForResponse(r=>r.url().includes('sector-view-embodied.json'));
 await p.goto(site);await q('#pins .pin').first().waitFor();
 const meta=await q('#sector-data').evaluate(n=>JSON.parse(n.textContent)),rows=await (await data).json();
 const all=rows.flatMap(r=>r[3]);assert.equal(rows.length,meta.roots[0][2]);
 assert.equal(new Set(rows.map(r=>r[0])).size,rows.length);assert.equal(new Set(all.map(e=>e[3])).size,all.length);
 assert.equal(await q('#preview img').evaluate(async e=>{await e.decode();return e.naturalWidth}),1254);
 assert(!requests.some(u=>u.includes('sector-anatomy.bin')));
 assert.equal(await q('#stats b').first().textContent(),''+rows.length);
 await capture('original');
 const keys=await q('#preview button').evaluateAll(a=>a.map(b=>b.dataset.target));assert.equal(new Set(keys).size,33);
 const check=async (k,l='')=>{
   const members=rows.filter(r=>r[2].some(a=>a[0]===k&&(!l||a[1]===l)));
   assert.deepEqual((await q('#stats b').allTextContents()).slice(0,2),[String(members.length),String(members.flatMap(r=>r[3]).length)],k);
   assert.equal(await q('#rows .row').count(),members.length)
 };
 assert.equal(await q('#views,#model,#isolate,#concept,#spread').count(),0);
 assert.equal(await q('#pins .pin').count(),9);
 const sections={visor:['sensors','视觉与空间感知'],hand:['hand','多指灵巧手']};
 for(const a of ['upper','fore','shoulder'])sections[a]=['arm'];
 for(const a of ['shell','shin','thigh'])sections[a]=['parts','结构件与底盘'];
 for(const a of ['hip','kneeUnit','elbowUnit','socket','wrist','ankle','waist'])sections[a]=['parts','关节与执行器'];
 for(const key of keys){
  await click('[data-target="'+key+'"]');await check(...(sections[key.replace(/^(left|right)_/,'')]||['body']));
 }
 for(const b of await q('#pins button').all()){
  const key=await b.getAttribute('data-key');await b.click();
  await check(...sections[key.replace(/^(left|right)_/,'')]);
  assert.equal(await q('#pins button.sel').count(),1);
  if(key==='right_hand'||key==='left_kneeUnit')await capture(key);
 }
 await click('#source');await q('#sources').waitFor();await p.keyboard.press('Escape');
 await click('[data-key=right_hand]');await click('#list');await check(...sections.hand);
 await click('#diagram');await check(...sections.hand);
 assert.equal(new URL(p.url()).searchParams.get('spot'),'right_hand');
 await p.reload();await q('#pins .pin.sel').waitFor();await check(...sections.hand);
 await click('#clear');assert(!new URL(p.url()).searchParams.has('spot'));
 console.log('PASS',keys.length,'regions, 9 labels and list');
 const cats=await q('#systems .entry').evaluateAll(a=>a.map(b=>b.dataset.name));
 for(const k of cats){await click('[data-name="'+k+'"] > button');await check(k)}
 await click('[data-name=arm] button');await click('#events');await click('#find');await q('#query').fill('星海图');
 assert(await q('#rows .row').count()>0);assert.match(await q('#rows .row strong a').first().getAttribute('href'),/company\.html\?id=/);
 assert.match(await q('#rows .row small a').first().getAttribute('href'),/deal\.html\?id=/);
 await click('#firms');await click('#rows .row button');
 assert.match(await q('.more:not([hidden]) a').first().getAttribute('href'),/deal\.html\?id=/);
 await click('#find');
 for(const w of [1920,1440,1280,1100,1060,960,866,845,768,430,390,360,320]){
  await p.setViewportSize({width:w,height:884});await p.waitForTimeout(90);
  const bad=await p.evaluate(()=>{
   const r=document.querySelector('#assembly').shadowRoot,f=s=>r.querySelector(s).getBoundingClientRect();
   const stage=f('#stage');
   const clips=Array.from(r.querySelectorAll('.pin')).some(el=>{const b=el.getBoundingClientRect();return b.left<stage.left||b.right>stage.right||b.top<stage.top||b.bottom>stage.bottom});
   return [document.documentElement.scrollWidth-innerWidth,Number(clips)*40,Number(/NaN/.test(r.querySelector('#wire').innerHTML))*40];
  });
  if([390,960].includes(w))await capture('width-'+w);
  assert(Math.max(...bad)<3,w+' '+bad)
 }
 await click('[data-target=right_hand]');await check(...sections.hand);await capture('mobile-hand');
 await p.setViewportSize({width:1440,height:951});await click('[data-name=arm] button');await click('#filterLink');
 const ready=()=>q('.sm-company').first().waitFor();await ready();
 await q('#sm-leaves button').filter({hasText:'工业与通用机械臂'}).click();
 await q('#sm-search').fill('星海图');assert.equal(await q('.sm-company').count(),1);
 await click('.sm-extra summary');assert.match(await q('.sm-basis').innerText(),/A1XY/);
 await p.reload();await ready();assert.equal(await q('#sm-search').inputValue(),'星海图');
 await click('#sm-clear');await click('#sm-next');assert.match(await q('#sm-page').innerText(),/^2 /);
 await q('#sm-stage-filter').selectOption('seed');assert.match(await q('.sm-deal').first().innerText(),/天使|种子|Seed|Angel/i);
 await click('[data-root=ai]');await q('.sm-group').first().waitFor();await click('.sm-group');await ready();
 assert(!requests.some(u=>/sector-anatomy|sector-robot/.test(u)));
 assert.deepEqual(errors,[]);
 console.log('PASS',meta.through,rows.length,'companies',all.length,'events',cats.length,'categories, 13 widths, direct filters, zero 3D requests');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
