const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const base=process.env.GUANSHI_PREVIEW_URL||'http://127.0.0.1:8873/';
const root='answer-work.html?type=sector&id=topic-embodied-intelligence';
const company='39f911c5b9cf2e0e322fc649',linear='institution.html?id=80e8dbd5613e6f733d64d07b';
const out=process.env.GUANSHI_SCREENSHOTS;
(async()=>{
  const browser=await chromium.launch({channel:'chrome'});
  try{
    const p=await browser.newPage(),errors=[],report={};
    p.on('pageerror',e=>errors.push(e.message));
    async function open(url){await p.goto(base+url);await p.locator('.industry-matrix').waitFor();await p.evaluate(()=>document.fonts.ready);}
    async function capture(name){if(out)await p.screenshot({path:path.join(out,name+'.png')});}
    for(const [size,width,height] of [['桌面',1440,900],['宽屏',1920,1080],['手机',390,844]]){
      await p.setViewportSize({width,height});await open(root);
      const metrics=await p.evaluate(()=>{
        const table=document.querySelector('.industry-matrix'),scroll=table.parentElement;
        return {viewport:innerWidth,width:document.documentElement.scrollWidth,top:Math.round(table.getBoundingClientRect().top),nested:scroll.scrollHeight>scroll.clientHeight+1&&/auto|scroll/.test(getComputedStyle(scroll).overflowY),count:document.querySelector('.object-position')?.textContent};
      });
      assert.equal(metrics.width,width);assert.equal(metrics.nested,false);if(width>=1000)assert.ok(metrics.top<=240,'矩阵首屏起点 '+metrics.top);report[size]=metrics;await capture('产业版图-'+size);
      await open(root+'&selected='+company);
      const panel=p.locator('.industry-detail');await panel.waitFor();assert.match(await panel.innerText(),/穹彻智能/);
      assert.equal(await p.locator('[data-company-id="'+company+'"]').count(),1);
      assert.equal(await panel.locator('xpath=ancestor::td').getAttribute('colspan'),'7');
      await panel.evaluate(el=>window.scrollBy(0,el.getBoundingClientRect().top-(innerHeight*.41)));await capture('公司详情-'+size);
      await open(linear);await capture('机构布局-'+size);
    }
    await p.setViewportSize({width:1440,height:900});await open(root);
    const range=p.locator('.industry-recent'),table=p.locator('.industry-matrix'),panel=p.locator('.industry-detail');
    const geometry=()=>table.evaluate(el=>[...el.rows].map(r=>[r.offsetTop,r.offsetHeight]));
    const watch=p.getByRole('button',{name:'关注',exact:true});await watch.click();
    await p.getByRole('button',{name:'已关注',exact:true}).waitFor();await p.reload();
    await p.getByRole('button',{name:'已关注',exact:true}).click();await watch.waitFor();
    const measures=await table.evaluate(el=>{
      const columns=[...el.tHead.rows[0].cells].map(cell=>cell.getBoundingClientRect());
      const row=[...el.rows].find(row=>row.querySelector('td:not([colspan])'));
      return {aligned:[...row.cells].every((cell,i)=>Math.abs(cell.getBoundingClientRect().left-columns[i].left)<1),
        empty:!!el.querySelector('td.is-empty'),long:[...el.querySelectorAll('.industry-company')].some(a=>a.textContent.length>=10),
        sticky:getComputedStyle(el.tHead.rows[0].cells[1]).position};
    });
    assert.deepEqual(measures,{aligned:true,empty:true,long:true,sticky:'sticky'});
    const before=await geometry();await range.click();await p.waitForLoadState('networkidle');
    assert.equal(await range.getAttribute('aria-pressed'),'true');assert.deepEqual(await geometry(),before);
    const recent=p.locator('.industry-entry.has-changes .industry-toggle').first();await recent.focus();await p.keyboard.press('Enter');
    await panel.waitFor();await panel.locator('.industry-changes a').first().waitFor();assert.match(await panel.innerText(),/\d{4}-\d{2}-\d{2} · (融资披露|业务披露)/);
    const chosen=new URL(p.url()).searchParams.get('selected');await p.keyboard.press('Escape');await panel.waitFor({state:'hidden'});assert.equal(await p.evaluate(()=>document.activeElement.dataset.expandId),chosen);
    await range.click();assert.equal(await range.getAttribute('aria-pressed'),'false');assert.deepEqual(await geometry(),before);
    const more=p.locator('.industry-expand').first();const row=more.locator('xpath=ancestor::tr');const collapsed=await row.locator('.industry-entry').count();await more.click();assert.ok(await row.locator('.industry-entry').count()>collapsed);await more.click();assert.equal(await row.locator('.industry-entry').count(),collapsed);
    await open(root+'&selected=054301664619216863cf1bd4&recent=1');await panel.waitFor();
    await panel.locator('.industry-changes a[href*="bjnews.com.cn"]').first().waitFor({state:'attached'});
    assert.match(await panel.locator('.industry-changes').textContent(),/业务披露/);
    await open(root+'&selected='+company+'&recent=1');await panel.waitFor();await panel.getByRole('link',{name:'查看公司档案'}).click();await p.getByRole('heading',{name:'穹彻智能',exact:true}).waitFor();await p.goBack();await panel.waitFor();assert.equal(await range.getAttribute('aria-pressed'),'true');
    await p.reload();await panel.waitFor();await p.emulateMedia({reducedMotion:'reduce'});assert.equal(await panel.evaluate(el=>getComputedStyle(el).animationName),'none');
    await open(root+'&group='+encodeURIComponent('具身模型与控制软件')+'&selected='+company);await panel.waitFor();assert.equal(await p.locator('select[name=group]').inputValue(),'具身模型与控制软件');
    await p.locator('select[name=group]').selectOption('');await p.locator('.industry-matrix').waitFor();assert.equal(await p.locator('select[name=group]').inputValue(),'');
    await open(root+'&group='+encodeURIComponent('没有此分类'));await p.getByText('当前筛选没有已收录公司。').waitFor();
    await p.route('**/records/answer-concept-embodied-intelligence.json',r=>r.fulfill({status:503,body:'unavailable'}));await p.goto(base+root);await p.waitForLoadState('networkidle');
    assert.match(await p.locator('#aw-result').innerText(),/暂|失败|无法|重试/);
    assert.deepEqual(errors,[]);if(out)fs.writeFileSync(path.join(out,'矩阵浏览器验收.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
  }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
