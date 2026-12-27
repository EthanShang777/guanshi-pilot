// Regression coverage for a generated local Pages snapshot. Test writes stay in an
// ephemeral browser context. No external articles, feeds, or services are fetched.
const assert=require('node:assert/strict');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const path=require('node:path'),fs=require('node:fs');
const root=path.resolve(process.env.GUANSHI_PAGES_FIXTURE||'public');
const base='http://localhost/', output=process.env.DESK_SCREENSHOTS;
const read=key=>JSON.parse(fs.readFileSync(path.join(root,'records',key+'.json')));
const gala='63a9047349bcd2d1dc7c6eee',deal='05121aa414309c9235fb4743';
async function walk(browser,width,height){
 const page=await browser.newPage({viewport:{width,height},locale:'zh-CN',timezoneId:'Asia/Shanghai'});
 const errors=[],requests=[];
 page.setDefaultTimeout(10000);
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{
   const url=new URL(route.request().url()),file=path.resolve(root,'.'+decodeURIComponent(url.pathname));
   if(url.origin!==new URL(base).origin||!file.startsWith(root+path.sep)||!fs.existsSync(file))return route.fulfill({status:404});
   requests.push([url.pathname,fs.statSync(file).size]);
   return route.fulfill({path:file});
 });
 const find=s=>page.locator(s).first(), go=async(p,s)=>{await page.goto(base+p);await find(s).waitFor();};
 const snap=async name=>{
   await page.evaluate(()=>document.fonts.ready);
   const excess=await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth);
   assert(excess<=1,name+' overflow '+width+' '+excess);
   if(output)await page.screenshot({path:path.join(output,name+'-'+width+'.jpg'),quality:85});
 };
 const search=async(q,s)=>{await find('#site-query').fill(q);await find('#site-query').press('Enter');await find(s).waitFor();};
 try{
   const start=Date.now();
   await go('index.html','#flow-latest a');
   const first=await find('#flow-latest a').boundingBox();
   assert(first.y+first.height<=height,JSON.stringify(first));
   assert.equal(await find('#funding-through').getAttribute('datetime'),read('today').through);
   console.log({width,ms:Date.now()-start,first,requests:requests.length,bytes:requests.reduce((n,r)=>n+r[1],0)});
   await snap('home');
   if(width<761){
     const proof=find('#brief-leads details[open] .flow-inspect');
     await proof.click();await find('#brief-leads details[open] .brief-check').waitFor();await proof.click();
   }
   await find('header.top a[href$="#today-tracking"]').click();await find('#watch-reading .wr-subject').waitFor();
   assert((await find('#watch-files').boundingBox()).y<height/2);
   await snap('watch');
   await search('Gated DeltaNet-2','#study .study-jumps');
   assert.match(page.url(),/papers.html\?id=paper-6f16340ca6b081b4/);
   await snap('paper');
   await find('.study-jumps a[href$="#authors"]').click();
   await page.waitForFunction(()=>document.getElementById('authors').getBoundingClientRect().top<innerHeight);
   await find('.study-jumps a[href*="judgments"]').click();
   await find('.flow-citation a[href^="papers.html?id="]').waitFor();
   await snap('paper-judgment');
   await search('Galbot ET1','dialog[open] #detail .material-tools');
   assert.match(page.url(),/innovation.html#6d1f215c14b7513099f0/);
   await snap('product');
   await find('dialog[open] a[href="company.html?id='+gala+'"]').click();
   await find('.co-products a[href$="#6d1f215c14b7513099f0"]').waitFor();
   assert.match(await find('#business').innerText(),/宁德时代/);
   await snap('company');
   await find('.co-products a').click();await find('dialog[open] .material-tools a[href*="judgments"]').click();
   await find('.flow-citation a[href^="innovation.html#"]').waitFor();
   assert.match(await find('.investor-judgment-associations').innerText(),/银河通用/);
   await snap('judgment');
   await find('textarea[name=opinion]').fill('本地回归验证');
   await find('.investor-judgment-primary').click();
   await page.getByText(/判断已保存/).first().waitFor();
   await page.reload();
   await find('.investor-citation a[href="innovation.html#6d1f215c14b7513099f0"]').waitFor();
   assert.match(await find('.investor-judgment-associations').innerText(),/银河通用/);
   assert.equal(await find('textarea[name=opinion]').inputValue(),'本地回归验证');
   await go('deal.html?id='+deal,'.material-tools');
   await find('a[href*="judgments.html?cite=deal:"]').click();
   await find('.flow-citation a[href*="'+deal+'"]').waitFor();
   await go('canvas.html?cite=product:6d1f215c14b7513099f0','.material-preview button');
   const adopt=page.getByRole('button',{name:'加入当前画布'});
   assert.equal(await page.locator('.react-flow__node').count(),0);
   await snap('canvas');await adopt.click();
   await find('.react-flow__node').waitFor();await page.getByRole('button',{name:'已在此画布'}).waitFor();
   assert.equal(await page.locator('.react-flow__node').count(),1);
   const startTopic=requests.length;
   await go('answer-work.html?type=sector&id=topic-embodied-intelligence','.industry-compact');
   assert(!requests.slice(startTopic).some(([url])=>url.endsWith('/industry-taxonomy.json')));
   await find('[data-switch=proof]').click();await find('.industry-compact').waitFor();
   const count=await page.locator('.industry-compact tr[data-company-id]').count();
   assert(count>=5);
   await find('.industry-compact').scrollIntoViewIfNeeded();await snap('application');
   await find('[data-switch=detailed]').click();await find('.industry-product-notice').getByText('正在补充本页产品资料…').waitFor({state:'hidden'});
   assert.match(await find('.industry-product-table').innerText(),/宁德时代/);
   await search('近一年投过具身智能天使轮的机构','.portfolio-view tbody a');
   await snap('institution');
   if(width<761)await find('.portfolio-options summary').click();
   assert.equal(await find('[aria-label="精确轮次"]').inputValue(),'angel');
   assert.equal(await find('select[name=memberScope]').inputValue(),'research');
   await go('search.html?days=7','#matches tr td:nth-child(4) a');
   if(width<761){
     const abc=await find('#matches tr td:nth-child(4) a').boundingBox();
     assert(abc.height>=40,JSON.stringify(abc));
   }
   await snap('funding');
   await go('company.html?id=c27f4be22025a390973ae8bb','#financing tbody a');
   const proof=await find('#financing td:last-child a').boundingBox();
   if(width<761)assert(proof.height>=40,JSON.stringify(proof));
   assert.match(await find('#business').innerText(),/元器件/);
   await go('companies.html','.company-pager button:enabled');
   const firstCompany=()=>find('#company-results article h2 a').getAttribute('href');
   const original=await firstCompany(),next=page.getByRole('button',{name:'下一页',exact:true});
   // The archive theme used to place dark text on a near-black background.
   const ratio=await next.evaluate(el=>{
     const luminance=rgb=>rgb.match(/\d+/g).slice(0,3).map(Number).reduce((sum,n,i)=>{
       const v=n/255;
       return sum+[.2126,.7152,.0722][i]*(v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
     },0);
     const style=getComputedStyle(el),a=luminance(style.color),b=luminance(style.backgroundColor);
     return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
   });
   assert(ratio>=4.5,'company pagination contrast '+ratio);
   await next.click();await page.waitForURL(/page=2/);assert.notEqual(await firstCompany(),original);
   await page.getByRole('button',{name:'上一页',exact:true}).click();
   await page.waitForURL('**/companies.html');assert.equal(await firstCompany(),original);
   await go('companies.html?q=美心通','#company-results article');
   await page.getByText(/^1 份档案/).waitFor();
   assert(!await find('.company-pager').isVisible());
   console.log({width,proof,count,errors});assert.deepEqual(errors,[]);
 }catch(e){
    console.error(page.url(),errors);if(output)await page.screenshot({path:path.join(output,'failure-'+width+'.jpg')});throw e;
 }finally{await page.close();}
}
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{for(const [w,h] of [[390,844],[1280,720]])await walk(browser,w,h);}
 finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1});
