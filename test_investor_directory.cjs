// Run against a published build using an isolated, ephemeral browser.
// The public readback option follows links without editing personal data.
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const live=process.env.GUANSHI_DESK_LIVE==='1';
const base=live?'https://ethanshang777.github.io/guanshi-pilot/':'http://localhost/';
const root=path.resolve(process.env.GUANSHI_PAGES_FIXTURE||'public');
const output=process.env.DESK_SCREENSHOTS;
const record=name=>JSON.parse(fs.readFileSync(path.join(root,'records',name+'.json')));
const role=(p,k,name)=>p.getByRole(k,{name,exact:true});
const firm='fcfcc894aadcae85b231c56b',key='7fb9981574b2f15a4cb5f728';
async function verify(browser,width,height){
 const errors=[],p=await browser.newPage({viewport:{width,height},timezoneId:'Asia/Shanghai',locale:'zh-CN'});
 p.setDefaultTimeout(live?25000:8000);
 p.on('pageerror',e=>errors.push(e.message));
 if(!live)await p.route('**/*',r=>{
  const u=new URL(r.request().url()),file=path.resolve(root,'.'+decodeURIComponent(u.pathname));
  if(u.origin!=='http://localhost'||!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return r.fulfill({status:404});
  return r.fulfill({path:file});
 });
 const snap=async n=>{
  await p.evaluate(()=>document.fonts.ready);
  assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),n+' overflow '+width);
  if(output)await p.screenshot({path:path.join(output,(live?'live-':'qa-')+n+'-'+width+'.jpg'),type:'jpeg',quality:90});
 };
 const go=async url=>{const r=await p.goto(base+url,{waitUntil:'domcontentloaded'});assert(r.ok(),url)};
 const header=p.locator('.top[data-investor-shell]');
 try{
 await go('index.html');
 await p.locator('#flow-latest a').first().waitFor();
 assert.strictEqual(await p.locator('#today-edition,#funding-edition,.work-switch').count(),0);
 assert.equal(await header.locator('nav>a').count(),5);
 await snap('daily');
 await role(p,'link','我的关注').click();
 const view=p.locator('#watch-reading');
 await view.locator('.wr-measure').waitFor();
 assert(!await p.locator('.brief-grid').isVisible());
 assert.equal(await p.locator('.wr-select button').count(),6);
 const pulse=record('watch-pulse'),watch=p.locator('#watch-selection');
 const choose=async name=>watch.locator('button').filter({hasText:name}).first().click();
 await choose('具身智能');
 await view.getByRole('heading',{name:'具身智能',exact:true}).waitFor();
 await view.locator('.wr-idea').first().waitFor();
 const stats=pulse.scope['topic-embodied-intelligence'];
 assert.deepEqual(await view.locator('.wr-series b').allTextContents(),[stats.count+' 笔',stats.previous+' 笔']);
 await snap('overview');
 await choose('递归自我改进');await view.getByRole('heading',{name:'递归自我改进',exact:true}).waitFor();await view.locator('.wr-idea').first().waitFor();await snap('quiet');
 await choose('具身智能');await view.locator('.wr-feed').first().waitFor();
 if(!live){
  await view.getByText('关注这个方向',{exact:true}).click();
  await p.locator('#watch-manage summary').first().waitFor();await view.locator('.wr-idea').first().waitFor();await snap('topic');
  await p.reload();await view.locator('.wr-feed').first().waitFor();
  assert.equal(await p.locator('.wr-select button').count(),1);
  await role(p,'link','数据与备份').click();await p.locator('dialog[open]').waitFor();await p.keyboard.press('Escape');await p.locator('dialog[open]').waitFor({state:'hidden'});
  await go('institution.html?id='+key);await role(p,'button','关注').first().click();
  await role(p,'button','已关注').first().waitFor();
  await role(p,'link','我的关注').click();await choose('华盖资本');
  await view.locator('.wr-feed a[href*="deal.html"]').first().waitFor();await p.getByText('管理关注 · 2').waitFor();await snap('watched');
  await go('company.html?id='+firm);await role(p,'button','关注').click();await p.getByText('已保存到本机',{exact:true}).waitFor();
  await role(p,'link','我的关注').click();await choose('华源智因');
  await view.locator('.wr-deal').first().waitFor();await view.locator('a[href*="report-"]').first().waitFor();await p.getByText('管理关注 · 3').waitFor();await snap('personal');
  const manage=p.locator('#watch-manage');
  await manage.getByText('管理关注 · 3').click();
  await manage.getByText('添加关注重点',{exact:true}).first().click();await manage.locator('input:visible').first().fill('临床验收');
  await manage.getByText('保存重点',{exact:true}).first().click();await manage.getByText('关注重点 · 临床验收').waitFor();
  await manage.getByText('取消关注',{exact:true}).first().click();await manage.getByText('管理关注 · 2').waitFor();
 }
 await role(p,'link','机构').click();
 const root=p.locator('#investor-directory'),list=p.locator('#id-results'),lines=list.locator('article');
 const button=(label)=>root.getByRole('button',{name:label,exact:true}).first();
 const done=async()=>{await p.locator('#id-results[aria-busy="false"]').waitFor();};
 await done();assert.equal(await lines.count(),20);
 const registry=record('investor-directory'),rows=registry.rows;
 const check=async items=>{
  await done();
  assert.equal(await root.locator('h2 b').textContent(),items.length.toLocaleString('zh-CN')+' 个主体');
  assert.equal(await lines.count(),Math.min(items.length,20));
  if(items.length){
   assert.equal(await lines.first().locator('.id-name>a').textContent(),items[0][0]);
  }
 };
 const moreFilters=async()=>{
  const toggle=p.locator('#id-expand');
  if(await toggle.isVisible()&&await toggle.getAttribute('aria-expanded')!=='true')await toggle.click();
 };
 const mask=r=>registry.placements[r[1]]||'0'.repeat(r[7].length);
 const n=(r,s)=>mask(r).split(s).length-1;
 const regular=rows.filter(r=>!r[7].length||n(r,'0')).sort((a,b)=>n(b,'0')-n(a,'0'));
 const placements=rows.filter(r=>n(r,'1')).sort((a,b)=>n(b,'1')-n(a,'1'));
 await check(regular);
 assert(!rows.some(r=>['员工','在册员工','核心员工','不公开的投资者'].includes(r[0])));
 assert(!(await p.evaluate(()=>performance.getEntriesByType('resource').some(e=>e.name.endsWith('/investor-directory.json')))));
 await snap('directory');
 await button('下一页').click();await done();
 assert.equal(await lines.first().locator('.id-name>a').textContent(),regular[20][0]);
 await button('只看定增').click();await check(placements);
 await lines.first().locator('summary').click();
 await lines.first().locator('.id-deal').first().waitFor();
 for(const text of await lines.first().locator('.id-deal span').allTextContents())assert.match(text,/定向增发|定向发行|定增/);
 await snap('placements');await p.reload();await check(placements);
 await button('全部交易').click();await check(rows);
 await button('政府与引导基金').click();await check(rows.filter(r=>registry.policies[r[1]]));
 await role(p,'checkbox','仅产业引导基金').check();
 const guided=rows.filter(r=>registry.policies[r[1]]==='产业引导基金');
 await check(guided);await p.reload();await check(guided);await snap('guide');
 await button('清除筛选').click();await check(regular);await button('全部交易').click();
 const vehicles=rows.filter(r=>r[2]===5);
 await moreFilters();await role(p,'combobox','主体范围').selectOption('vehicle');await check(vehicles);
 const vehicle=vehicles.slice(0,20).findIndex(r=>registry.sources[r[1]].some(([name])=>name.startsWith('管理人 · ')));
 assert(vehicle>=0);
 await lines.nth(vehicle).locator('summary').click();
 await lines.nth(vehicle).locator('.id-proof a').filter({hasText:'管理人 · '}).first().waitFor();
 await snap('vehicle');await role(p,'combobox','主体范围').selectOption('');
 await check(rows);
 await button('双币').click();const dual=rows.filter(r=>r[6].includes('rmb')&&r[6].includes('usd'));
 const bothUnits=(column,stage=0,strict=false,sector='')=>{
  const matches=rows.map(r=>{
   const units=Array.from(r[column]).filter((u,i)=>(u==='r'||u==='u'||!strict&&u==='y')&&
     (!stage||r[7][i]%4===stage)&&(!sector||registry.paths[r[7][i]>>2][0]===sector));
   return {r,units};
  }).filter(m=>m.units.includes('u')&&m.units.some(u=>u!=='u'));
  return matches.sort((a,b)=>b.units.length-a.units.length).map(m=>m.r);
 };
 const mixed=bothUnits(8);await check(mixed);
 assert(mixed.length>dual.length);
 assert.equal(new URL(p.url()).searchParams.get('basis'),'case');
 await snap('cases');
 const checkProof=async paid=>{
  await lines.first().locator('summary').click();
  const deals=lines.first().locator('.id-proof a.id-deal');
  await deals.nth(1).waitFor();
  assert(['r','y'].includes(await deals.first().getAttribute('data-unit')));
  assert.equal(await deals.nth(1).getAttribute('data-unit'),'u');
  if(paid)assert((await lines.first().locator('.id-proof a[href^="https"]').filter({hasText:'出资原件'}).count())>=2);
  await snap(paid?'receipts':'case-proof');
 };
 await checkProof(false);
 const explicit=role(p,'checkbox','仅明示币种');
 await explicit.check();await check(bothUnits(8,0,true));
 await p.reload();await check(bothUnits(8,0,true));assert(await explicit.isChecked());
 await button('早期').click();await check(bothUnits(8,1,true));
 await moreFilters();await role(p,'combobox','投资赛道').selectOption({label:'机器人与自动化'});
 await check(bothUnits(8,1,true,'机器人与自动化'));
 await button('清除筛选').click();await button('全部交易').click();await button('单家出资').click();await button('双币').click();
 await check(bothUnits(9));await checkProof(true);
 await button('基金披露').click();await check(dual);
 await go('institutions.html?currency=dual');await check(dual);
 assert.equal(await button('基金披露').getAttribute('aria-pressed'),'true');
 const count=(r,i)=>r[7].filter(n=>n%4===i).length;
 await button('早期').click();await check(dual.filter(r=>count(r,1)).sort((a,b)=>count(b,1)-count(a,1)));
 await snap('dual');await lines.first().locator('summary').click();await lines.first().locator('.id-proof a[href*="deal.html"]').first().waitFor();await snap('evidence');
 await button('清除筛选').click();await button('全部交易').click();await check(rows);
 await button('国资').click();await button('中期').click();
 const state=rows.filter(r=>r[6].includes('state')&&count(r,2)).sort((a,b)=>count(b,2)-count(a,2));await check(state);
 await moreFilters();await role(p,'combobox','投资赛道').selectOption({label:'机器人与自动化'});
 const cross=r=>r[7].filter(n=>n%4===2&&registry.paths[n>>2][0]==='机器人与自动化').length;
 const both=state.filter(cross).sort((a,b)=>cross(b)-cross(a)||b[7].length-a[7].length);
 await check(both);await snap('state');
 await p.reload();await check(both);
 const evidence=role(p,'checkbox','仅看机构类型有公开来源的结果');
 await evidence.check();await check(both.filter(r=>registry.verified[r[1]]?.includes('state')));
 await p.reload();await done();assert(await evidence.isChecked());
 await evidence.uncheck();await check(both);
 await button('清除筛选').click();await button('全部交易').click();
 await button('产投').click();await button('后期').click();
 await check(rows.filter(r=>r[6].includes('industrial')&&count(r,3)).sort((a,b)=>count(b,3)-count(a,3)));
 await evidence.check();
 await check(rows.filter(r=>registry.verified[r[1]]?.includes('industrial')&&count(r,3)).sort((a,b)=>count(b,3)-count(a,3)));
 await button('清除筛选').click();await button('全部交易').click();await button('基金披露').click();await button('美元').click();await check(rows.filter(r=>r[6].includes('usd')));
 await button('人民币').click();await check(rows.filter(r=>r[6].includes('rmb')));
 await button('清除筛选').click();await button('全部交易').click();
 const box=role(p,'searchbox','搜索机构惯用名、全称或别名');await box.fill('华盖资本');await box.press('Enter');await done();
 await lines.first().locator('.id-name>a').click();await p.locator('.iw-section-links').waitFor();
 assert.equal(new URL(p.url()).searchParams.get('id'),key);
 await p.goBack();await done();assert.equal(await box.inputValue(),'华盖资本');
 await box.fill('不匹配的筛选00z');await box.press('Enter');await check([]);
 await snap('nomatch');
 await go('institution.html?id='+mixed[0][1]);
 const signal=p.locator('.iw-currency');await signal.locator('summary').click();
 await snap('currency-profile');
 await signal.getByText('核对参投案例',{exact:true}).click();await done();
 await lines.first().locator('.id-proof .id-deal').first().waitFor();
 assert.equal(await lines.first().locator('.id-name>a').textContent(),mixed[0][0]);
 await go('deal.html?id=093f5c674ee78fb77a351a60');
 await p.locator('.counterparties').getByText('员工（披露称谓）',{exact:true}).waitFor();
 assert.equal(await p.locator('.counterparties a[href*="0fb293e70baf068301c1052f"]').count(),0);
 await go('institution.html?id=0fb293e70baf068301c1052f');
 await p.getByText('查看含此称谓的融资披露').waitFor();
 assert.equal(await p.locator('.iw-metrics').count(),0);
 if(!live){
  await go('search.html?stage=定增');
  await p.locator('#matches tr').first().waitFor();
  const placements=record('manifest').years.flatMap(y=>record('search-'+y)).filter(r=>/定向增发|定向发行|定增/.test(r[5]));
  assert((await p.locator('#match-count').textContent()).replace(/,/g,'').startsWith(String(placements.length)));
  assert.deepEqual(record('archive-placements'),placements);
  const resources=()=>p.evaluate(()=>performance.getEntriesByType('resource').map(r=>r.name));
  const annual=s=>/\/search-(?:[0-9]+|%[A-F0-9]+).*\.json/.test(s);
  assert((await resources()).some(s=>s.includes('/archive-placements.json?v=')));
  assert(!(await resources()).some(annual));
  await go('search.html?view=institutions&investor=员工');
  await p.locator('#match-count').filter({hasText:/机构/}).waitFor();
  assert((await resources()).some(s=>s.includes('/archive-roles.json?v=')));
  assert(!(await resources()).some(annual));
  assert(!(await p.locator('#matches th a').allTextContents()).some(n=>['员工','在册员工','核心员工'].includes(n)));
 }
 assert.deepEqual(errors,[]);
 console.log('PASS',width,live?'live':'fixture',stats.count,dual.length,both.length);
 }catch(e){console.log('FAILED',width,p.url(),errors);throw e}finally{await p.close()}
}
(async()=>{const b=await chromium.launch({channel:'chrome'});try{
 const sizes=live?[[1280,800],[390,844]]:[[1280,800],[390,844],[834,1024],[320,720]];
 const checks=await Promise.allSettled(sizes.map(s=>verify(b,...s)));
 for(const c of checks)if(c.status==='rejected'){console.error(c.reason);process.exitCode=1;}
}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1;});
