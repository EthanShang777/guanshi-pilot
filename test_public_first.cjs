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
  const row=p.locator('.edition-financing tbody tr').first();
  await p.goto(base+'index.html');
  const name=await row.locator('td:first-child>a').innerText();
  await row.locator('td:first-child>a').click();
  await p.getByRole('button',{name:'关注',exact:true}).click();
  await p.getByText('已保存到本机',{exact:true}).waitFor();
  blocked=true;
  await p.goto(base+'index.html',{waitUntil:'domcontentloaded'});
  await row.locator('summary').click();
  assert.equal(await row.locator('details[open]').count(),1);
  release();
  const toggle=p.locator('.edition-summary button');
  await toggle.waitFor();
  assert.equal(await row.locator('details[open]').count(),1);
  await toggle.click();
  await p.locator('.edition-summary button[aria-pressed=true]').waitFor();
  assert.equal(await row.locator('td:first-child>a').innerText(),name);
  const id=await row.getAttribute('data-event');
  if(!await row.locator('details[open]').count())await row.locator('summary').click();
  await row.getByText('标为已读').click();
  await p.reload();
  await p.locator('.edition-summary button[aria-pressed=true]').waitFor();
  assert.equal(await p.locator('tr[data-event="'+id+'"]').count(),0);
  await p.locator('#edition-read').check();
  await p.locator('tr[data-event="'+id+'"]').waitFor();
  assert.deepEqual(errors,[]);
  console.log('Public rows, delayed identity, watch filter, persisted read status passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
