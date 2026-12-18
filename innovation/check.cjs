const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME||undefined,args:['--no-sandbox']});
 try{
 const base=process.argv[2]||'http://127.0.0.1:8031/';
 for(const width of [1440,768,375]){
   const page=await browser.newPage({viewport:{width,height:950}});
   page.setDefaultTimeout(16000);
   const errors=[];page.on('pageerror',e=>errors.push(e.message));
   await page.goto(base+'innovation.html',{waitUntil:'domcontentloaded'});
   await page.waitForSelector('.product');
   assert.equal(await page.locator('nav a[aria-current]').textContent(),'发现');
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
   assert(await page.evaluate(()=>[...document.querySelectorAll("#tracks button")].every(b=>b.scrollWidth<=b.clientWidth+1)));
   await page.screenshot({path:'/tmp/discovery-'+width+'.png',timeout:9000});
   await page.selectOption('#source','CES');
   console.log(width,await page.locator('#status').textContent());
   await page.selectOption('#award','Best of Innovation');
   console.log('Best',await page.locator('#status').textContent());
   await page.click('#clear');
   await page.fill('#query','relay q');
   await page.locator('.product').first().click();
   assert.equal(await page.locator('#heading').textContent(),'Relay Q');
   assert.equal(await page.locator('#detail a').first().getAttribute('href'),'https://www.ces.tech/ces-innovation-awards/2027/relay-q/');
   await page.click('.save');await page.keyboard.press('Escape');
   await page.waitForFunction(()=>!location.hash);
   await page.reload({waitUntil:'domcontentloaded'});await page.waitForSelector('.product');
   await page.click('#saved');assert.equal(await page.locator('.product').count(),1);
   await page.click('#clear');await page.fill('#query','银河通用');
   await page.locator('.product').first().click();
   assert(await page.locator('#detail a[href^="company.html?id="]').count());
   await page.keyboard.press('Escape');await page.click('#clear');
   await page.fill('#query','aina ring');assert.equal(await page.locator('.product').count(),1);
   await page.locator('.product').click();assert.equal(await page.locator('#detail .line').count(),2);
   assert.deepEqual(errors,[]);console.log('PASS',width);await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
