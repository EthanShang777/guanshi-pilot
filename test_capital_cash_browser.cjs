const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');

test('published cash statements, concept watch, missing shard, fresh financing and research, cancel',async()=>{
  const publicRoot=path.join(__dirname,'public');
  assert.ok(fs.existsSync(path.join(publicRoot,'records/capital-cash.json')),'build public views before this test');
  const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome'});
  const prefix='http://localhost/guanshi-pilot/';
  let phase='baseline';
  const conceptName='records/answer-concept-embodied-intelligence.json';
  const concept=JSON.parse(fs.readFileSync(path.join(publicRoot,conceptName),'utf8'));
  try {
    const page=await browser.newPage({viewport:{width:1440,height:900}});
    await page.context().route(prefix+'**',route=>{
      const name=new URL(route.request().url()).pathname.slice('/guanshi-pilot/'.length);
      const file=path.resolve(publicRoot,name);
      if(!file.startsWith(publicRoot+path.sep) || !fs.existsSync(file))return route.fulfill({status:404,body:'not found'});
      if(name===conceptName&&phase==='missing')return route.fulfill({status:503,body:'temporary failure'});
      if(name===conceptName&&phase==='baseline')return route.fulfill({json:{...concept,events:concept.events.slice(1),reports:concept.reports.slice(1)}});
      if(name==='records/answer-version.json'&&phase==='baseline')return route.fulfill({json:{version:'isolated-before-real-entries'}});
      return route.fulfill({path:file});
    });
    await page.goto(prefix+'institution.html?id=4229f74b388c52f11eb53879&view=capital&role=lp');
    const cash=page.locator('#institution-cash');
    await cash.getByText(/7,188,682.98/).first().waitFor();
    await cash.getByText('计算说明').click();
    assert.match(await cash.innerText(),/汇率变动影响/);
    if(process.env.GUANSHI_CAPTURE_DIR)await cash.screenshot({path:path.join(process.env.GUANSHI_CAPTURE_DIR,'机构-母公司现金勾稽.png')});
    await page.goto(prefix+'institution.html?id=43455316b55210b6cea59a89&view=capital&fund=226c19cb0200e58250143238');
    const fund=page.locator('#fund-cash');
    await fund.getByText(/1,313,160,000.00/).first().waitFor();
    await fund.getByText('计算说明').click();assert.match(await fund.innerText(),/项目与子基金累计实缴/);
    if(process.env.GUANSHI_CAPTURE_DIR)await fund.screenshot({path:path.join(process.env.GUANSHI_CAPTURE_DIR,'基金-实到账与实付.png')});
    await page.goto(prefix+'answer-work.html?type=sector&id=topic-embodied-intelligence');
    await page.getByRole('button',{name:'关注',exact:true}).first().click();
    await page.getByRole('button',{name:'已关注',exact:true}).waitFor();
    const first=await page.evaluate(async()=>(await faStore.listResearch('watch'))[0]);
    assert.equal(first.tracking.baseline.rows.length,concept.players.length+concept.events.length+concept.reports.length-2);
    phase='missing';await page.goto(prefix+'index.html');
    const panel=page.locator('#today-tracking');
    await panel.getByText(/保留上次成功基准/).waitFor();
    const unchanged=await page.evaluate(async()=>(await faStore.listResearch('watch'))[0]);
    assert.deepEqual(unchanged.tracking,first.tracking);
    phase='latest';await page.reload();
    await panel.getByRole('button',{name:'标为已读'}).first().waitFor();
    const after=await page.evaluate(async()=>(await faStore.listResearch('watch'))[0]);
    assert.deepEqual(after.tracking.changes.map(c=>c.entityId).sort(),['deal:'+concept.events[0][0],'research:'+concept.reports[0]].sort());
    if(process.env.GUANSHI_CAPTURE_DIR)await panel.locator('..').screenshot({path:path.join(process.env.GUANSHI_CAPTURE_DIR,'首页-已关注方向与研究更新.png')});
    await panel.getByText('管理关注 · 1').click();
    await panel.getByRole('button',{name:'取消关注',exact:true}).click();
    await panel.getByText('管理关注 · 0').waitFor();
    assert.equal(await panel.getByRole('button',{name:'标为已读'}).count(),0);
    await page.reload();
    await panel.getByText('管理关注 · 0').waitFor();
  } finally {await browser.close();}
});
