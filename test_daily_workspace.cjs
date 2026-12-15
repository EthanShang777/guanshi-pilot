const { chromium }=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const assert=require('node:assert/strict');
(async()=>{
 const base=process.env.GUANSHI_VERIFY_ORIGIN||'http://localhost/';
 const browser=await chromium.launch({channel:'chrome'});
 try{
 const page=await browser.newPage({viewport:{width:1350,height:950}}),errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(8000);
 if(!process.env.GUANSHI_VERIFY_ORIGIN){
  const path=require('node:path'),fs=require('node:fs');
  const root=path.resolve(process.env.GUANSHI_PAGES_FIXTURE||'public');
  await page.route('**/*',r=>{
   const u=new URL(r.request().url()),file=path.resolve(root,'.'+decodeURIComponent(u.pathname));
   if(u.origin!=='http://localhost'||!file.startsWith(root+path.sep)||!fs.existsSync(file)||!fs.statSync(file).isFile())return r.fulfill({status:404});
   return r.fulfill({path:file});
  });
 }
 await page.goto(base+'index.html');await page.locator('#flow-latest a').first().waitFor();
 const timings=await page.evaluate(()=>({elapsedMs:Math.round(performance.now()),requests:performance.getEntriesByType('resource').length,bytes:performance.getEntriesByType('resource').reduce((s,r)=>s+r.encodedBodySize,0)}));
 await page.locator('#site-query').fill('Atomni');await page.locator('.aw-suggestions a').first().click();
 await page.getByRole('heading',{name:'Atomni',exact:true}).waitFor();
 const company=page.url();
 await page.getByRole('button',{name:'关注',exact:true}).click();
 await page.getByText('已保存到本机',{exact:true}).waitFor();
 await page.goto(base+'index.html#today-tracking');await page.locator('#watch-manage details').first().waitFor();
 await page.locator('#watch-manage details').first().locator('summary').first().click();
 await page.locator('#watch-manage').getByRole('link',{name:'Atomni'}).waitFor();
 await page.locator('#watch-history summary').click();
 const recent=page.locator('[data-work-recent]');await recent.getByRole('link',{name:'Atomni'}).click();
 assert.equal(page.url(),company);
 await page.goBack();await page.goForward();assert.equal(page.url(),company);await page.reload();await page.getByRole('heading',{name:'Atomni'}).waitFor();
 await page.goto(base+'index.html#today-tracking');await page.locator('#watch-history summary').click();await page.locator('[data-work-recent] button').first().click();
 await page.goto(base+'index.html#today-tracking');await page.locator('#watch-reading .wr-subject').waitFor();
 assert.equal(await recent.getByRole('link',{name:'Atomni'}).count(),0);
 await page.goto(base+'index.html');
 await page.locator('#flow-latest a').first().waitFor();
 console.log(JSON.stringify({base,timings,errors,ok:true}));assert.deepEqual(errors,[]);
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1});
