const {chromium} = require(process.env.PLAYWRIGHT_MODULE);
const assert = require('node:assert/strict');
const crypto = require('node:crypto');
const base = 'https://ethanshang777.github.io/guanshi-pilot/';
const co = '2a75787510071485a549cd22', deal = '83d2b9d62f2c245603d6a709';
const fund = '67606dab710f930db2f665e4', brand = 'e65ea8be29f79df5385f2e01';

const probePath = process.env.ISSUER_BROWSER_PROBE;
const probe = probePath ? JSON.parse(require('node:fs').readFileSync(probePath, 'utf8')) : null;

// The directory loads results and fonts independently. Measure a stable layout,
// including the final frame, without clipping content or changing the width limit.
async function overview(request, cid, wait = ms => new Promise(resolve => setTimeout(resolve,ms))) {
  assert.match(cid,/^[a-f0-9]{24}$/);
  const shard='records/company-overview-'+cid.slice(0,2)+'.json';
  for (const delay of [0,1000,3000]) {
    if (delay) await wait(delay);
    const response=await request.get(base+shard,{timeout:30000});
    if (response.ok()) return response;
    const status=response.status();
    console.error('Overview GET',shard,status);
    if (![500,502,503,504].includes(status) || delay===3000)
      throw new Error(shard+' HTTP '+status);
  }
}

async function checkWidth(page, url, width) {
  if (url === 'institutions.html') {
    await page.waitForFunction(() => document.fonts.status === 'loaded', null, {timeout: 5000});
    const observations = await page.evaluate(async () => {
      const samples = [];
      for (let i = 0; i < 4; i++) {
        await new Promise(resolve => requestAnimationFrame(resolve));
        samples.push([document.documentElement.scrollWidth, innerWidth]);
        if (i < 3) await new Promise(resolve => setTimeout(resolve, 75));
      }
      return samples;
    });
    if (observations.some(([doc,view]) => doc > view + 1)) {
      console.log('Directory width samples', width, JSON.stringify(observations));
    }
    assert(observations.slice(-3).every(([doc,view]) => doc <= view + 1),
           url+' '+width+'px '+JSON.stringify(observations));
  }
  const [doc, view] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
  assert(doc <= view + 1, url+' '+width+'px document='+doc+' viewport='+view);
}

async function verify(browser, width) {
  const page = await browser.newPage({viewport:{width,height:844}});
  page.setDefaultTimeout(30000);
  const metrics = {width};
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  await page.addInitScript(()=>{
    window.shiftSum = 0;
    new PerformanceObserver(list=>{
      for (const entry of list.getEntries()) if(!entry.hadRecentInput) window.shiftSum += entry.value;
    }).observe({type:'layout-shift', buffered:true});
  });
  async function visit(url,selector) {
    const response = await page.goto(base+url,{waitUntil:'domcontentloaded'});
    assert(response.ok(),url);
    await page.locator(selector).first().waitFor();
    await checkWidth(page, url, width);
  }
  for(const name of ['cold','warm']){
    const start=Date.now();
    await visit('','#flow-latest a, #flow-latest[data-empty="true"]');
    metrics[name+'Ms']=Date.now()-start;
    await page.waitForTimeout(600);
    metrics[name+'Shift']=await page.evaluate(()=>window.shiftSum);
  }
  assert.equal(await page.locator('#funding-edition,.edition-financing,.work-switch,#flow-guide,.flow-shortcuts,#flow-funding header a').count(),0);
  assert.equal(await page.locator('header.top nav a[href="papers.html"]').count(),1);
  await visit('papers.html?id=moe','#experiment text');
  assert.match(await page.locator('#experiment').textContent(),/4 选 2 有 6 种组合/);
  await page.click('[data-step="2"]');
  assert.match(await page.locator('#readout').innerText(),/5\.08/);
  await page.click('[data-pick="1"]');
  assert.match(await page.locator('#readout').innerText(),/8\.34/);
  await visit('talent.html?q=damai','.person h2');
  assert.match(await page.locator('.person h2').first().innerText(),/代达劢/);
  await visit('institutions.html','#id-results article');
  assert((await page.locator('#id-results article').count())>0);
  await visit('index.html#today-tracking','#watch-reading .wr-subject');
  await visit('search.html?days=30','#matches tr');
  assert.equal(await page.locator('select[name="days"]').inputValue(),'30');
  const pageRows=await page.locator('#matches tr').evaluateAll(rows=>rows.map(row=>[
    row.querySelector('th>a')?.getAttribute('href'),row.cells[3].querySelector('a')?.getAttribute('href')
  ]));
  for(const [profile,disclosure] of pageRows){
    assert.match(profile,/^company\.html\?id=[a-f0-9]{24}$/);
    assert.match(disclosure,/^deal\.html\?id=[a-f0-9]{24}$/);
  }
  await visit('company.html?id='+co,'#financing tbody tr');
  const box=page.locator('#financing');
  assert((await box.innerText()).includes('2026-12-11'));
  for(const id of [deal,fund]) assert(await box.locator('a[href*="'+id+'"]').count());
  await visit('deal.html?id='+deal,'.counterparties');
  assert((await page.locator('body').textContent()).includes('石药国方基金领投'));
  assert(await page.locator('a[href*="'+co+'"]').count());
  for(const id of ['c9917b169bf59581e2ca3d6f',fund,brand]){
    await visit('institution.html?id='+id,'.iw-section-links');
    assert.equal(new URL(page.url()).searchParams.get('id'),id===brand?brand:fund);
    if(id===brand)continue;
    await page.locator('.iw-activity summary').click();
    // New deals can push this fixed co-investor past the first five.
    const peers=page.locator('.iw-activity');
    const investor=peers.getByRole('link',{name:'芯能创投',exact:true});
    const more=peers.getByRole('button',{name:/^更多共同投资方/});
    await investor.or(more).first().waitFor();
    for(let i=0;i<10 && !await investor.isVisible() && await more.isVisible();i++)await more.click();
    await investor.waitFor();
    assert.match(await investor.getAttribute('href'),/ff96cd1b77bac8a375a426d6/);
    const group=investor.locator('..');
    for(const ref of [co,deal])assert(await group.locator('a[href*="'+ref+'"]').count());
  }
  const recentResponse=await page.request.get(base+'records/recent-financing-company-audit.json');
  assert(recentResponse.ok(),'recent financing receipt');
  const recent=await recentResponse.json();
  assert.equal(recent.linkageErrors,0);
  const candidates=Object.entries(recent.items).filter(([,x])=>x.status==='verified'||x.status==='event-only');
  const latest=candidates.sort((a,b)=>b[1].latest.localeCompare(a[1].latest)).slice(0,1);
  for(const [cid,entry] of latest){
    const response=await overview(page.request,cid);
    const fact=(await response.json())[cid].recentBusiness;
    assert(fact?.text&&fact.eventId===entry.evidenceEvent);
    await visit('deal.html?id='+fact.eventId,'.deal-company-context');
    assert((await page.locator('.deal-company-context').innerText()).includes(fact.text));
    assert(await page.locator('.deal-company-context a[href*="'+cid+'"]').count());
    await visit('company.html?id='+cid,'#financing tbody tr');
    assert((await page.locator('body').innerText()).includes(fact.text));
    assert(await page.locator('#financing a[href*="'+fact.eventId+'"]').count());
  }
  await visit('institutions.html','#id-results article');
  const search=page.locator('#site-query');
  await search.fill('石药国方');
  const start=Date.now();
  await search.press('Enter');
  await page.locator('.aw-suggestions a').nth(1).waitFor();
  metrics.searchMs=Date.now()-start;
  const links=await page.locator('.aw-suggestions a').evaluateAll(els=>els.map(e=>e.href));
  for(const id of [fund,brand])assert(links.some(url=>url.includes(id)));
  if (probe) await require('./issuer_probe.cjs')(page,visit,probe);
  console.log(JSON.stringify(metrics));
  assert.deepEqual(errors,[]);
  await page.close();
}

(async()=>{
  const browser=await chromium.launch({channel:'chrome'});
  try {
    const context=await browser.newContext();
    async function manifest(){
      const response=await context.request.get(base+'records/manifest.json?check='+Date.now());
      assert(response.ok());
      return crypto.createHash('sha256').update(await response.body()).digest('hex');
    }
    const before=await manifest();
    if(process.env.MANIFEST_SHA)assert.equal(before,process.env.MANIFEST_SHA);
    const results=await Promise.allSettled([320,390,1280].map(w=>verify(browser,w)));
    for(const result of results)if(result.status==='rejected')throw result.reason;
    assert.equal(await manifest(),before);
    if (probe) {
      const output = require('node:path').join(require('node:path').dirname(probePath),'issuer-browser.json');
      require('node:fs').writeFileSync(output,JSON.stringify({run:probe.run,proof:probe.proof,widths:[320,390,1280]}),{flag:'wx'});
    }
    console.log('Verified manifest',before);
  } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
