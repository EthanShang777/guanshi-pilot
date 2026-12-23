const {chromium}=require(process.env.PLAYWRIGHT_MODULE);
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
(async()=>{
  const packet=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
  const browser=await chromium.launch({channel:'chrome'});
  try {
    for(const width of [320,390,1280]){
      const page=await browser.newPage({viewport:{width,height:820}});
      const errors=[];page.on('pageerror',e=>errors.push(e.message));
      for(const {article:w,people} of packet.items){
        const url='file://'+encodeURI(path.resolve('public/papers.html'))+'?id='+w.id;
        await page.goto(url);
        assert.equal(await page.textContent('#study h1'),w.question);
        assert.equal(await page.locator('#study section').count(),8);
        for(let i=0;i<3;i++){
          await page.click('[data-step="'+i+'"]');
          for(let j=0;j<2;j++){
            await page.click('[data-pick="'+j+'"]');
            assert.equal(await page.textContent('#readout'),w.frames[i].cases[j].result);
            assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
            assert(await page.evaluate(()=>[...document.querySelectorAll('#experiment text')].every(e=>{
              const box=e.getBBox();return box.x>=0&&box.x+box.width<=560;
            })));
          }
        }
        if(people.length){
          await page.locator('.authors a').first().click();
          await page.waitForSelector('.person');
          assert.equal(await page.locator('.person').count(),people.length);
        }
      }
      assert.deepEqual(errors,[]);
      console.log(width,'passed');
      await page.close();
    }
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
