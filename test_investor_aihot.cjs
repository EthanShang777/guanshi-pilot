// Run against a built home page. No network calls or stored real feed content.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const root=path.resolve(process.env.GUANSHI_PAGES_FIXTURE || 'public');
const base='https://localhost/';
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  const p=await browser.newPage({timezoneId:'America/Los_Angeles',viewport:{width:390,height:844}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(6000);
  await p.clock.setFixedTime(new Date('2026-12-22T15:45:00Z'));
  const q=id=>p.locator('#ai-'+id),tabs=q('days').locator('button'),rows=q('stream').locator('details');
  const sent=[];
  let fail=true,limited=false;
  const data=Array.from({length:110},(_,i)=>({
    id:'item'+i,title:'第 '+i+' 条 · 研发团队发布多模态模型新进展',
    summary:'在这里直接阅读摘要。<img src=x onerror=alert(1)>',reason:i%2?'':'这里是推荐理由。',
    publishedAt:i===1 ? null : new Date(Date.parse('2026-12-22T15:40:00Z')-2400000*i).toISOString(),
    discoveredAt:'2026-12-22T15:30:00Z',source:{name:'测试来源'},selected:i!==2,
    links:{original:i?'https://example.org/p':'javascript:alert(1)'}
  }));
  await p.route('**/*',async r=>{
    const u=new URL(r.request().url());
    if(u.origin==='https://aihot.news'){
      assert.equal(u.pathname,'/api/v1/items');
      assert.equal(u.searchParams.get('mode'),'selected');
      assert.equal(u.searchParams.get('limit'),'50');
      assert.equal(u.searchParams.get('by'),'published');
      assert(!r.request().headers().cookie && !r.request().headers().referer);
      const cursor=u.searchParams.get('cursor');
      sent.push(cursor);
      const idx=cursor?Number(cursor.split('+')[1]):0;
      if(idx && fail){fail=false;return r.abort();}
      if(limited)return r.fulfill({status:429,headers:{'Retry-After':'120','Access-Control-Allow-Origin':'*'}});
      return r.fulfill({json:{items:data.slice(idx,idx+50),
         page:{hasMore:idx+50<data.length,nextCursor:'next+'+(idx+49)}}});
    }
    const file=path.resolve(root,'.'+u.pathname);
    if(u.origin!==new URL(base).origin || !file.startsWith(root+path.sep) || !fs.existsSync(file))return r.fulfill({status:404});
    return r.fulfill({path:file});
  });
  await p.goto(base+'index.html#ai-news');
  assert.equal(sent.length,0);
  await q('enable').click();
  const status=async text=>q('state').filter({hasText:text}).waitFor();
  await status('共 35 条');
  assert.equal(await rows.count(),35);
  assert.equal(await q('select').count(),0);
  assert.equal(await rows.filter({hasText:'第 2 条'}).count(),0);
  assert.deepEqual(sent,[null]);
  await rows.first().locator('summary').click();
  assert.equal(await rows.first().locator('a,img').count(),0);
  assert(await rows.first().getByText('这里是推荐理由。',{exact:false}).isVisible());
  assert((await rows.nth(1).textContent()).includes('收录'));
  await q('expand').click();assert(await q('wide').isVisible());
  await q('stream').evaluate(e=>{e.scrollTop=900});
  await p.waitForFunction(()=>document.getElementById('ai-stream').scrollTop>800);
  await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
  await p.keyboard.press('Escape');
  await p.locator('#ai-news > #ai-reader').waitFor();
  assert(await p.evaluate(()=>document.activeElement.matches('#ai-stream summary')));
  assert(await q('days').evaluate(e=>e.getBoundingClientRect().top>=0));
  await tabs.nth(1).click();await status('未加载完');
  assert.equal(await rows.count(),14);
  await q('refresh').click();await status('共 36 条');
  assert.deepEqual(sent,[null,'next+49','next+49']);
  await tabs.nth(2).click();await status('12.20　共 36 条');
  assert.equal(await rows.count(),36);
  assert((await rows.last().textContent()).includes('00:20'));
  await tabs.first().click();await status('共 35 条');
  assert.equal(sent.length,4);
  for(const width of [320,390,768,1366]){
    await p.setViewportSize({width,height:844});
    await q('news').evaluate(e=>e.scrollIntoView());
    if(width>960){
      const lead=await p.locator('#brief-leads').boundingBox(),hot=await q('news').boundingBox();
      assert(hot.width>=lead.width*.9);
      const funding=await p.locator('#flow-funding').boundingBox();
      assert(funding.x>=lead.x+lead.width-1);
      assert(funding.y+funding.height<=hot.y+1);
      assert.equal(await p.locator('#flow-latest>div').count(),3);
    }
    assert(await q('stream').evaluate(e=>e.clientHeight===e.scrollHeight));
    for(const mode of ['normal','wide']){
      if(mode==='wide')await q('expand').click();
      assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      if(process.env.DESK_SCREENSHOTS)await p.screenshot({path:path.join(process.env.DESK_SCREENSHOTS,mode+width+'.png')});
      if(mode==='wide')await q('expand').click();
    }
  }
  await p.clock.setFixedTime(new Date('2026-12-22T16:01:00Z'));
  await tabs.first().click();await status('12.23　暂无精选');
  limited=true;await p.reload();await status('暂时限流');
  assert(await q('refresh').isDisabled());
  const count=sent.length;
  await tabs.nth(1).click();await q('disable').click();await p.reload();
  assert.equal(sent.length,count);
  assert(await q('enable').isVisible());
  assert.deepEqual(errors,[]);
  console.log('Personal reader passed: no background calls before opt-in, partial retry, calendar days, selected only, safe summaries, midnight, rate limit, opt-out.');
 } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
