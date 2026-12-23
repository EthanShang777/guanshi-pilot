// Run only against an isolated local build with a populated weekly edition.
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
const root=path.resolve(process.env.GUANSHI_PAGES_FIXTURE||'public');
const base='http://localhost/';
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  const p=await browser.newPage({viewport:{width:390,height:844}});
  p.setDefaultTimeout(6000);
  let release,blocked=false;
  const gate=new Promise(resolve=>release=resolve);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/*',async r=>{
    const u=new URL(r.request().url()),file=path.resolve(root,'.'+u.pathname);
    if(u.origin!=='http://localhost'||!file.startsWith(root+path.sep)||!fs.existsSync(file))return r.fulfill({status:404});
    if(blocked&&u.pathname==='/records/identity.json')await gate;
    return r.fulfill({path:file});
  });
  await p.goto(base+'company.html?id=fcfcc894aadcae85b231c56b');
  await p.getByRole('button',{name:'关注',exact:true}).click();
  await p.getByText('已保存到本机',{exact:true}).waitFor();
  blocked=true;
  await p.goto(base+'index.html',{waitUntil:'domcontentloaded'});
  const links=p.locator('#flow-latest>div>a');
  await links.first().waitFor();
  assert.equal(await links.count(),3);
  assert.equal(await p.locator('.edition-financing,#funding-edition').count(),0);
  const first=await links.first().getAttribute('href');
  assert.match(first,/^company\.html\?id=[a-f0-9]{24}$/);
  assert.equal(await p.locator('#flow-latest small a[href^="deal.html?id="]').count(),3);
  const proof=p.locator('.brief-item[open] .flow-inspect');
  await proof.click();
  await p.locator('.brief-item[open] .brief-check').waitFor();
  release();
  await p.locator('#watch-manage > details').waitFor({state:'attached'});
  assert.equal(await links.first().getAttribute('href'),first);
  await p.getByRole('link',{name:'我的关注',exact:true}).click();
  await p.locator('#watch-reading .wr-deal').waitFor();
  assert(!await p.locator('.brief-grid').isVisible());
  await p.getByRole('link',{name:'今日',exact:true}).click();
  await links.first().waitFor();
  assert.equal(await links.count(),3);
  assert.deepEqual(errors,[]);
  console.log('Latest financing preview independent of identity, tracking and return passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
