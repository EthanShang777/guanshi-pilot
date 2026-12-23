const {test}=require('node:test');
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const path=require('node:path');

test('isolated browser query lifecycle, version replay, read state, preserved judgment and private backup',async()=>{
  const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome'});
  try {
    const page=await browser.newPage();
    const prefix='http://localhost/guanshi-pilot/';
    let redirected=false;
    await page.route(prefix+'**',route=>{
      const name=new URL(route.request().url()).pathname.split('/').pop();
      if(name.endsWith('.js'))return route.fulfill({path:path.join(__dirname,name),contentType:'text/javascript'});
      if(name==='identity.json')return route.fulfill({json:{version:1,company:redirected?{'baaaa0000000000000000000':'caaaa0000000000000000000'}:{},deal:{},institution:{}}});
      return route.fulfill({contentType:'text/html',body:'<meta charset="utf-8"><main id="main"></main><aside id="manage"></aside><script src="fa-store.js"></script><script src="watch-work.js"></script>'});
    });
    const target={type:'company',id:'baaaa0000000000000000000',name:'隔离测试对象'};
    const spec={mode:'research',question:'隔离问题：客户验证发生什么变化',conditions:{q:'客户验证'},timeRange:'滚动两天',targets:[target],verificationPoints:['交付回执']};
    const r=(id,facts,date='2026-11-29')=>({id,label:id,date,href:'deal.html?id=baaaa0000000000000000000',facts});
    const initial={version:'fixture-v1',complete:true,rows:[r('A',{客户:null}),r('B',{}),r('C',{}),r('D',{})]};
    await page.goto(prefix+'watch-test.html');
    await page.evaluate(async ({spec,initial})=>{
      document.querySelector('main').append(watchWork.queryButton(spec,initial));
      await faStore.saveResearch('judgment',{id:'1833839c-40aa-48e5-a2b1-08412072aba0',title:'隔离判断',opinion:'暂缓，等待交付',trigger:'交付回执',targets:spec.targets});
    },{spec,initial});
    await page.getByRole('button',{name:'保存并关注'}).click();
    await page.getByRole('button',{name:'已保存 · 取消'}).waitFor();
    await page.reload();
    async function evaluate(s){
      await page.evaluate(async s=>{window.answerWorkEvaluate=async()=>s;await watchWork.panel(document.querySelector('main'),{manage:document.querySelector('#manage'),foldObjects:true});},s);
    }
    await evaluate({...initial,complete:false,rows:[]});
    assert.match(await page.locator('main').innerText(),/保留上次成功基准/);
    const next={version:'fixture-v2',complete:true,rows:[r('A',{客户:'有来源'}),r('E',{},'2026-12-01')],windowStart:'2026-11-30',
      removals:{B:{kind:'withdrawn',reason:'公告撤回'},C:{kind:'reclassified',reason:'分类修订'}}};
    await evaluate(next);
    assert.doesNotMatch(await page.locator('main').innerText(),/本次窗口起点|已早于/);
    assert.match(await page.locator('main').innerText(),/证据补齐/);
    assert.match(await page.locator('main').innerText(),/复核判断「隔离判断」 · 交付回执/);
    await page.getByRole('button',{name:'标为已读'}).first().click();
    await page.getByRole('button',{name:'查看已读'}).waitFor();
    await page.reload();await evaluate(next);
    await page.getByRole('button',{name:'查看已读'}).click();
    const state=await page.evaluate(async()=>{
      const [w]=await faStore.listResearch('watch');
      const [j]=await faStore.listResearch('judgment');
      return {read:w.tracking.changes.filter(c=>c.read).length,count:w.tracking.changes.length,
        original:await watchWork.saved(w.target.id),link:w.target.href,judgment:j.opinion,privateBackup:await faStore.exportBackup(),redacted:await faStore.exportBackup({includePrivate:false})};
    });
    assert.equal(state.count,4);assert.equal(state.read,1);
    assert.equal(state.original.question,spec.question);assert.equal(state.judgment,'暂缓，等待交付');
    assert.ok(!state.link.includes('客户'));assert.ok(!JSON.stringify(state.redacted).includes('隔离'));assert.equal(state.privateBackup.research.length,2);
    await page.getByText('管理关注 · 1').click();
    await page.getByRole('button',{name:'取消关注',exact:true}).click();
    await page.locator('#manage details').first().waitFor({state:'detached'});
    assert.equal(await page.evaluate(async()=>(await faStore.listResearch('watch')).length),0);
    await page.evaluate(target=>faStore.saveResearch('watch',{id:'company:'+target.id,target}),target);
    redirected=true;
    await page.reload();
    const oldWatch=await page.evaluate(async()=>{
      const [watch]=await faStore.listResearch('watch');
      const updated=await faStore.saveResearch('watch',{...watch,tracking:{lastSuccess:'2026-12-01T01:00:00Z'}},watch.revision);
      return {updated,raw:(await faStore.exportBackup()).research.find(w=>w.kind==='watch')};
    });
    assert.equal(oldWatch.updated.target.id,'caaaa0000000000000000000');
    assert.equal(oldWatch.raw.target.id,target.id);
    assert.equal(oldWatch.raw.tracking.lastSuccess,'2026-12-01T01:00:00Z');
  } finally {await browser.close();}
});

test('recent views omit retired routes and preserve the original entries',async()=>{
  const browser=await chromium.launch({channel:process.env.PLAYWRIGHT_CHANNEL||'chrome'});
  try {
    const page=await browser.newPage();
    await page.route('http://localhost/**',r=>r.fulfill({contentType:'text/html',body:'<details open><summary>最近浏览</summary><div data-work-recent></div></details>'}));
    await page.goto('http://localhost/guanshi-pilot/index.html');
    const entries=['changes.html?signal=x','landscape.html?scope=ai','landscape-ai4s.html','reports.html','canvas.html','sectors.html'].map((path,i)=>({path,title:['历史复核','赛道画布','科学智能','研究周报','研究画布','赛道'][i]}));
    await page.evaluate(rows=>localStorage.setItem('guanshi-work-recent-v1',JSON.stringify(rows)),entries);
    await page.addScriptTag({path:path.join(__dirname,'investor-switch.js')});
    assert.deepEqual(await page.locator('[data-work-recent] a').evaluateAll(as=>as.map(a=>a.firstChild.textContent)),['周报','画布','赛道']);
    assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('guanshi-work-recent-v1'))),entries);
  } finally {await browser.close();}
});
