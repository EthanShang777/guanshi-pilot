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
        assert(w.sections.length>=12);
        assert.equal(await page.locator('#study section').count(),w.sections.length);
        assert.equal(await page.locator('.citations').count(),w.sections.length);
        assert.equal(await page.locator('.benchmark table').count(),2);
        const input=page.locator('#lab-x');
        await input.press('Home');
        const before=await page.innerText('#lab-result');
        await input.press('End');
        assert.notEqual(before,await page.innerText('#lab-result'));
        for(let j=0;j<w.comparison.rows.length;j++){
          await page.locator('[data-pair="'+j+'"]').click();
          assert.equal(await page.innerText('#pairs p'),w.comparison.rows[j][3]);
          assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
        }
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
