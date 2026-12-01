const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const os=require('node:os');
const path=require('node:path');
const {performance}=require('node:perf_hooks');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const origin='http://localhost/guanshi-pilot/';
const fixtures=process.env.GUANSHI_OUTPUTS;
const before=process.env.GUANSHI_BEFORE;
const after=process.env.GUANSHI_PAGES_FIXTURE;
const report='report-2026-11-09-embodied-intelligence.html';
const company='f47ef648ab8c198592a47f10';
const boden='425f5f73cb6fa761f0c452d5';
const mime={'.html':'text/html','.js':'text/javascript','.css':'text/css','.json':'application/json'};
const proof=[];
async function suite(root,tag,width,height,zoom,save) {
  const profile=await fs.mkdtemp(path.join(os.tmpdir(),'guanshi-layout-'));
  const preferences=path.join(profile,'Default','Preferences');
  await fs.mkdir(path.dirname(preferences));
  await fs.writeFile(preferences,JSON.stringify({partition:{default_zoom_level:{x:Math.log(zoom)/Math.log(1.2)}}}));
  const context=await chromium.launchPersistentContext(profile,{channel:'chrome',viewport:{width,height}});
  let bytes=0,requests=0;
  const errors=[];
  try {
    await context.route(origin+'**',async route=>{
      const name=new URL(route.request().url()).pathname.slice('/guanshi-pilot/'.length);
      try {
        const body=await fs.readFile(path.join(root,name));
        bytes+=body.length;requests++;
        await route.fulfill({body,contentType:mime[path.extname(name)]||'application/json'});
      } catch {await route.fulfill({status:404});}
    });
    const page=context.pages()[0];
    page.on('pageerror',error=>errors.push(error.message));
    await page.goto(origin+'projects.html');
    const project=await page.evaluate(async ({company,boden})=>{
      await faStore.saveResearch('draft',{id:'active-comparison',companies:[{id:company,name:'硅心科技'},{id:boden,name:'博登智能'}]});
      const record=await faStore.createProject({companyId:boden,companyName:'博登智能',title:'博登智能 · 融资项目布局验收',stage:'B轮',sector:'机器人与自动化'});
      await faStore.saveResearch('watch',{id:'company:'+boden,target:{type:'company',id:boden,name:'博登智能'}});
      return record.id;
    },{company,boden});
    const routes=[
      ['工作台','index.html','#workbench-changes .workbench-feed'],
      ['比较','compare.html','.cmp-scroll[aria-busy=false] tbody tr'],
      ['公司研究台','company-research.html?view=full&id='+company,'#api-study:not([hidden])'],
      ['FA匹配','workspace.html?project='+project,'#matches tr'],
      ['机构详情','institution.html?id=af2cb0b1e5e9e1dcd85e8d63&project='+project,'#inst-app h1'],
      ['周报',report,'.report-card'],
      ['赛道画布','landscape.html?scope=robotics-automation','.atlas-node'],
    ];
    for (const [key,route,ready] of routes) {
      bytes=0;requests=0;
      const start=performance.now();
      await page.goto(origin+route);
      await page.locator(ready).first().waitFor();
      const metrics=await page.evaluate(()=>{
        const root=document.documentElement;
        const scroller=document.querySelector('.cmp-scroll');
        return {viewport:innerWidth,rootWidth:root.clientWidth,bodyWidth:root.scrollWidth,
          ratio:devicePixelRatio,tableWidth:scroller?.clientWidth,tableContent:scroller?.scrollWidth};
      });
      const millis=Math.round(performance.now()-start);
      if (zoom!==1) assert.ok(Math.abs(metrics.ratio-zoom)<.03 || Math.abs(metrics.viewport-width/zoom)<3,
        'Native zoom did not apply '+tag+' '+JSON.stringify(metrics));
      proof.push({tag,page:key,...metrics,ms:millis,uncompressedBytes:bytes,requests});
      if (save) await page.screenshot({path:path.join(fixtures,tag+'-'+key+'.png')});
      if (tag!=='修改前') assert.ok(metrics.bodyWidth<=metrics.rootWidth+1,key+' viewport overflow '+JSON.stringify(metrics));
      if (tag==='390') {
        if (key==='比较') assert.ok(metrics.tableWidth<metrics.tableContent);
        if (key==='FA匹配') {
          const stage=page.locator('[name=stage]');
          await stage.press('ControlOrMeta+a');
          await stage.press('Backspace');
          await stage.pressSequentially('A轮').catch(()=>stage.fill('A轮'));
          if (!(await stage.inputValue()).match(/A轮/)) await stage.fill('A轮');
          await page.getByText('目标轮次 · 项目 B轮，当前探索 A轮').waitFor();
          const restore=page.getByRole('button',{name:'恢复项目条件'});
          await restore.press('Enter');
          await page.waitForFunction(()=>document.querySelector('[name=stage]').value==='B轮');
        }
      }
      if (tag==='1440' && key==='比较') {
        const open=page.getByRole('button',{name:'查看证据'}).first();
        await open.press('Enter');
        await page.getByRole('dialog').waitFor();
        await page.keyboard.press('Escape');
        await page.getByRole('dialog').waitFor({state:'hidden'});
        await page.waitForFunction(()=>document.activeElement.textContent==='查看证据');
        const save=page.getByRole('button',{name:'保存比较'});
        await save.press('Enter');
        await page.getByText('比较已保存。',{exact:true}).waitFor();
      }
      if (tag==='1440' && key==='赛道画布') {
        await page.locator('.atlas-node:not(.atlas-focus)').first().press('Enter');
        await page.waitForFunction(()=>new URL(location.href).searchParams.has('node'));
        const focus=new URL(page.url()).searchParams.get('node');
        await page.getByRole('button',{name:'关系列表'}).press('Enter');
        await page.locator('#atlas-items tr').first().waitFor();
        await page.getByRole('button',{name:'关系图'}).press('Enter');
        await page.locator('.atlas-focus').waitFor();
        assert.equal(new URL(page.url()).searchParams.get('node'),focus);
      }
    }
    assert.deepEqual(errors,[]);
  } finally {
    await context.close();
    await fs.rm(profile,{recursive:true,force:true});
    await fs.writeFile(path.join(fixtures,'视口测试.json'),JSON.stringify(proof,null,2));
  }
}
(async()=>{
  await suite(before,'修改前',1440,900,1,true);
  await suite(after,'1440',1440,900,1,true);
  await suite(after,'1280',1280,800,1,false);
  await suite(after,'390',390,844,1,true);
  await suite(after,'125%',1280,800,1.25,false);
  await suite(after,'200%',1280,800,2,false);
  console.log('42 viewports/pages recorded, no unexpected overflow after changes and keyboard paths passed.');
})().catch(error=>{console.error(error);process.exitCode=1;});
