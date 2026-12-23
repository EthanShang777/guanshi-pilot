const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const base='https://ethanshang777.github.io/guanshi-pilot/',local=process.argv[2]!=='online';
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  for(const width of [1366,390,320,375,760,761,830,1024]){
   const p=await browser.newPage({viewport:{width,height:920},reducedMotion:width===375?'reduce':'no-preference'});
   p.setDefaultTimeout(12000);
   const errors=[];p.on('pageerror',e=>errors.push(e.message));
   if(local)await p.route(base+'**',r=>{
    const file=path.join('public',decodeURIComponent(new URL(r.request().url()).pathname).slice('/guanshi-pilot/'.length));
    return fs.existsSync(file)?r.fulfill({path:file}):r.fulfill({status:404});
   });
   const fit=async name=>{
    assert.equal(await p.evaluate(()=>Math.max(0,document.documentElement.scrollWidth-innerWidth)),0,name+' '+width);
    assert.equal(await p.locator('header.top nav a[href="papers.html"]').count(),1,name);
    assert.deepEqual(errors,[]);
   };
   const load=async name=>{
    const response=await p.goto(base+name,{waitUntil:'domcontentloaded'});
    assert(response.ok(),name);await fit(name);
   };
   const shot=async id=>{if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,id+width+'.png')});};
   await load('papers.html');
   await p.waitForSelector('#experiment text');
   await shot('papers');
   const count=await p.locator('#shelf a').count();assert(count>=5);
   if([320,390,1366].includes(width)){
    for(const link of await p.locator('#shelf a').evaluateAll(as=>as.map(a=>a.search))){
     await load('papers.html'+link);
     const read=p.locator('#readout'),before=await read.textContent();
     for(const i of [0,1,2]){
      await p.locator('[data-step="'+i+'"]').click();
      assert(await p.locator('#experiment text').count()>0);
     }
     if(await p.locator('figure:has(#experiment) .knobs input').count())await p.locator('figure:has(#experiment) .knobs input').press('End');
     else await p.locator('[data-pick="1"]').click();
     assert.notEqual(await read.textContent(),before);
     await fit(link);
     assert(await p.locator('#study section').count()>=4);
     if(link.includes('j-space')){
      for(let i=0;i<4;i++){
       await p.locator('[data-pick="'+i+'"]').click();
       assert((await read.innerText()).includes(['100%（n=8）','100%（n=4）','13%（n=8）','13%（n=8）'][i]));
      }
      assert.equal(await p.locator('.benchmark table').count(),3);
      assert.equal(await p.locator('.citations').count(),13);
      if(process.env.SHOTS)await p.locator('figure').first().screenshot({path:path.join(process.env.SHOTS,'language'+width+'.png')});
      const slider=p.locator('#swap-strength');
      for(let i=0;i<10;i++)await slider.press('ArrowRight');
      assert.match(await p.locator('#swap-data').innerText(),/2.2, 1.6, 3/);
      assert.match(await p.locator('#score-bars').innerText(),/0.15/);
      await p.locator('[data-benchmark="1"]').click();
      assert.match(await p.locator('#score-bars').innerText(),/0.08/);
      if(process.env.SHOTS)for(let i=0;i<2;i++)await p.locator('.jlab').nth(i).screenshot({path:path.join(process.env.SHOTS,'lab'+i+'-'+width+'.png')});
     }
     if(!link.includes('j-space')){
      const count=await p.locator('#study section').count();
      assert(count>=12);
      assert.equal(await p.locator('.citations').count(),count);
      assert.equal(await p.locator('.benchmark table').count(),2);
      const slider=p.locator('#lab-x');
      await slider.press('Home');
      const start=await p.locator('#lab-result').innerText();
      await slider.press('End');
      assert.notEqual(await p.locator('#lab-result').innerText(),start);
      assert(!/NaN|Infinity/.test(await p.locator('#curve path').first().getAttribute('d')));
      const before=await p.locator('#pairs').innerText();
      await p.locator('[data-pair="1"]').click();
      assert.notEqual(await p.locator('#pairs').innerText(),before);
      await fit(link+' lab');
      if(process.env.SHOTS)for(const key of ['sensitivity','pair-lab']){
       const id=new URLSearchParams(link).get('id');
       await p.locator('.'+key).screenshot({path:path.join(process.env.SHOTS,id+key+width+'.png')});
      }
     }
     if(link.includes('oversight')){
      for(const key of ['Home','End']){
       await p.locator('figure:has(#experiment) input').press(key);
       for(const i of [0,1,2]){
        await p.locator('[data-step="'+i+'"]').click();
        assert.match(await read.innerText(),/异议 1 .* 10/);
       }
       assert.match(await p.locator('#experiment').textContent(),/理解率未知/);
      }
     }
     if(link.includes('helix')){
      for(const [j,term] of ['实测','少一件','教学假设'].entries()){
       await p.locator('[data-step="'+j+'"]').click();
       assert((await read.innerText()).includes(term));
      }
     }
     if(link.includes('moe')){
      for(const [j,expected] of [['5.08','3.98'],['8.34','7.10'],['6.04','5.40']].entries()){
       await p.locator('[data-pick="'+j+'"]').click();
       for(let n=0;n<2;n++){
        await p.locator('[data-variant="'+n+'"]').click();
        assert((await read.innerText()).endsWith(expected[n]));
       }
      }
      await p.locator('[data-variant="0"]').click();
      await p.locator('[data-pick="0"]').click();
      assert.match(await read.innerText(),/5\.08/);
      await p.locator('[data-variant="1"]').click();
      assert.match(await read.innerText(),/3\.98/);
      await shot('moe');
     }
     if(link.includes('rt2')){
      for(let i=0;i<4;i++)await p.locator('figure:has(#experiment) .knobs input').press('ArrowLeft');
      const target=p.locator('figure:has(#experiment) .knobs input');
      assert.equal(await target.inputValue(),'6');
      for(const [i,moved] of [0,0.8,2].entries()){
       await p.locator('[data-variant="'+i+'"]').click();
       const mm=((6+moved-5.9765625)*10).toFixed(3);
       assert.equal((await read.innerText()).replace(/\s+/g,' '),'第 204 格 · 量化误差 0.234 mm 执行总偏差 '+mm+' mm');
      }
      await shot('rt2');
      await target.press('End');
      assert.match(await read.innerText(),/第 255 格/);
      const ticks=await p.locator('#experiment text').allTextContents();
      assert(ticks.includes('12')&&ticks.includes('拍摄 10 cm　→　执行 12.0 cm'));
     }
     await p.locator('summary').last().click();
    }
    await p.locator('[data-track="具身"]').click();
    await p.selectOption('#lib-company',{label:'Figure'});
    assert((await p.locator('#shelf a').count())>=1);
    await p.selectOption('#lib-topic',{label:'专家路由'});
    await p.locator('.none button').click();
    await p.selectOption('#lib-company',{label:'DeepSeek'});
    await load('papers.html?id=moe');
    await p.locator('.authors a').first().click();
    await p.waitForSelector('#unpin');
    await p.locator('#unpin').click();
    await p.fill('#lib-find','dai damai');
    assert((await p.locator('.person h2').allTextContents()).includes('代达劢'));
    await p.fill('#lib-find','');
    await p.selectOption('#lib-role',{label:'通讯作者'});
    assert.match(await p.locator('.person').first().textContent(),/通讯作者/);
   }
   await load('briefings.html');
   assert.deepEqual(await p.locator('.lib-tools nav a').allTextContents(),['论文','报告','人才']);
   await p.selectOption('#report-kind','');
   await p.fill('#report-q','global workspace');
   assert.equal(await p.locator('.entry a[href="papers.html?id=j-space"]').count(),1);
   await fit('reports-j-space');
   await p.fill('#report-q','Undercurrents');
   assert(await p.locator('.entry').count()>=1);
   assert.match(await p.locator('.entry .read-primary').first().getAttribute('href'),/translate.google.com/);
   await p.selectOption('#report-company','DeepSeek');
   await p.fill('#report-q','DeepSeek-V3');
   assert(await p.locator('.entry').count()>=1);
   await fit('reports');
   await load('talent.html');await shot('talent');
   const people=await p.locator('.person').count();assert(people>=15);
   await p.selectOption('#lib-practice',{label:'代码贡献'});
   await p.fill('#lib-find','Faiss');
   assert((await p.locator('.person h2').allTextContents()).includes('Chengqi Deng'));
   await fit('practice');
   for(const name of ['index','reports','innovation','canvas','sectors'])await load(name+'.html');
   console.log(width,count,people,'OK');
   await p.close();
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
