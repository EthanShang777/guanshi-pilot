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
const query='最近一个月有哪些具身智能公司融资？';
const counts=days=>{
 const to=record('today').through,from=new Date(Date.parse(to)-(days-1)*86400000).toISOString().slice(0,10);
 const s=record('answer-concept-embodied-intelligence').currentEvents.filter(r=>r[2]>=from&&r[2]<=to);
 return [new Set(s.map(r=>r[8])).size,s.length];
};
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
 assert.equal(await p.locator('.flow-shortcuts,#flow-guide,#flow-funding header a').count(),0);
 await p.locator('#ai-news').waitFor();
 assert.equal(await header.locator('nav>a').count(),9);
 assert(await header.locator('nav').evaluate(n=>n.offsetHeight<63),'nav wrapping');
 await snap('home');
 if(width<=760){
 const c=p.locator('details.brief-item[open] .flow-inspect');
 await c.click();await p.locator('details.brief-item[open] .brief-check').waitFor();await c.click();
 }
 assert.equal(await p.locator('.brief-library,#brief-weekly,#proof-review').count(),0);
 await header.locator('nav>a[href="reports.html"]').click();
 await p.locator('.wr-browse').click();await role(p,'searchbox','搜索周报').waitFor();
 await role(p,'searchbox','搜索周报').fill('华源智因');
 await p.locator('.wr-week li:visible').first().waitFor();await snap('archive');
 const bar=role(p,'searchbox','搜索对象或问题');
 await bar.fill(query);await bar.press('Enter');
 await p.locator('.flow-funding').waitFor();
 const labels=async d=>{const [co,total]=counts(d);assert.equal(await p.locator('.flow-funding h2').textContent(),co+' 家公司　'+total+' 笔披露')};
 await labels(30);await snap('question');
 for(const d of [7,90]){
  await role(p,'link','近 '+d+' 天').click();
  await p.waitForURL('**&days='+d);await p.locator('.flow-funding h2').waitFor();await labels(d);
 }
 await go('company.html?id='+firm);
 await p.locator('.flow-reading article a').first().waitFor();await snap('company');
 const proof=p.locator('a[href*="report-2026-12-14-ai4s.html#evidence-"]').first();
 await proof.click();await p.locator('.wr-entry:target').waitFor();await snap('proof');
 await p.locator('.wr-entry:target .wr-save a').click();await p.locator('.flow-citation').waitFor();await snap('write');
 assert(await p.locator('textarea[name=opinion]').isVisible());
 await go('deal.html?id=d946d948a0ae050a9893e3cb');
 const a=p.locator('.counterparties a[href*="'+key+'"]').first();await a.waitFor();
 const dest=new URL(await a.evaluate(n=>n.href));assert(!dest.searchParams.has('sector'));assert(!dest.searchParams.has('sub'));
 await a.click();await p.locator('.flow-origin').waitFor();await snap('institution');
 const sector=role(p,'combobox','赛道');
 assert.equal(await sector.inputValue(),'');
 await sector.selectOption({label:'待归类'});await p.locator('.flow-scope').waitFor();await snap('scoped');
 await role(p,'link','清除筛选').click();await p.locator('.flow-origin').waitFor();assert.equal(await sector.inputValue(),'');
 await role(p,'link','我的关注').click();await p.locator('#watch-reading .wr-subject').waitFor();
 await p.locator('#watch-history summary').click();await p.locator('[data-work-recent] small').first().waitFor();await snap('menu');
 await role(p,'link','融资').click();const first=p.locator('#matches tr').first();await first.waitFor();
 assert.match(await first.locator('th>a').first().getAttribute('href'),/^company\.html\?id=[a-f0-9]{24}$/);
 assert.match(await first.locator('td:nth-child(4)>a').getAttribute('href'),/^deal\.html\?id=[a-f0-9]{24}$/);
 assert.equal(await first.getByRole('link',{name:'公司档案',exact:true}).count(),0);
 await snap('finance');
 assert(await p.locator('.finance-scroll').evaluate(n=>n.scrollWidth<=n.clientWidth+1));
 if(width<=390)assert((await first.locator('td').nth(3).boundingBox()).y<height);
 await p.locator('[name=days]').selectOption('7');
 await p.waitForURL(/days=7/);await first.waitFor();await snap('week');
 const dates=await p.locator('#matches tr td:nth-child(3)').allTextContents();
 const max=Date.parse(record('today').through);
 assert(dates.length>0&&dates.every(d=>Date.parse(d)<=max&&Date.parse(d)>=max-6*86400000),'7-day dates');
 await p.locator('[name=view]').selectOption('companies');await p.waitForURL(/view=companies/);await first.waitFor();await snap('grouped');
 await go('lookup.html');await p.locator('.flow-lookup a').first().waitFor();await snap('lookup');
 await go('projects.html');const project=role(p,'link','建立项目');await project.waitFor();await snap('project');
 assert.equal(await project.evaluate(n=>getComputedStyle(n).color),'rgb(255, 255, 255)');
 if(!live){
  await go('compare.html');await role(p,'heading','选择 2–5 家公司').waitFor();assert(!(await role(p,'button','复制结果').isVisible()));
  for(const [i,name] of ['华源智因','深圳晶泰科技有限公司'].entries()){
   const box=role(p,'searchbox','查找公司加入比较');await box.fill(name);await box.press('Enter');
   await p.locator('.cmp-picker-option').filter({hasText:name}).click();await p.getByText('已选 '+(i+1)+' 家',{exact:true}).waitFor();
  }
  await role(p,'button','导出 CSV').waitFor();await snap('compare');
  await go('company.html?id='+firm);await role(p,'button','关注').click();await p.getByText('已保存到本机',{exact:true}).waitFor();
  await role(p,'link','我的关注').click();await p.locator('#watch-reading .wr-deal').waitFor();
  assert.equal(await p.locator('.brief-grid').isVisible(),false);
  assert((await p.locator('#watch-reading .wr-deal').boundingBox()).y<height);
  await p.locator('#watch-reading [href*="report-2026-12-14-ai4s"]').first().waitFor();await snap('following');
 }
 assert.deepEqual(errors,[]);
 console.log('PASS',width,live?'live':'fixture',counts(30));
 }catch(e){console.log('FAILED',width,p.url(),errors);throw e}finally{await p.close()}
}
(async()=>{const b=await chromium.launch({channel:'chrome'});try{
 const sizes=live?[[1280,800],[390,844]]:[[1280,800],[390,844],[834,1024],[320,720]];
 const checks=await Promise.allSettled(sizes.map(s=>verify(b,...s)));
 for(const c of checks)if(c.status==='rejected'){console.error(c.reason);process.exitCode=1;}
}finally{await b.close()}})().catch(e=>{console.error(e);process.exitCode=1;});
