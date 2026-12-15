import assert from 'node:assert/strict';
import { readFile, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

const base = new URL('https://ethanshang777.github.io/guanshi-pilot/');
const [expectedFile, output, baselineManifest] = process.argv.slice(2);
const baseline = JSON.parse(await readFile(baselineManifest, 'utf8'));
const { chromium } = await import(pathToFileURL(process.env.PLAYWRIGHT_MODULE).href);
const expected = JSON.parse(await readFile(expectedFile,'utf8'));
const cases=Object.entries(expected.companies);
assert.equal(cases.length,39);
const stamp = expected.sourceHash.slice(0,16);
const browser = await chromium.launch({channel:'chrome'});
const context = await browser.newContext({viewport:{width:390,height:844}, serviceWorkers:'block'});
const reads = new Set();
await context.route('**/*', async (route) => {
  const req=route.request();
  if (req.method() === 'GET' && new URL(req.url()).origin === base.origin) {
    reads.add(req.url());
    await route.continue();
  } else await route.abort();
});
const results=[];
const shards=new Map();
const fetchJson=async(path)=>{
  const response=await context.request.get(new URL(path,base).href,{timeout:22000,headers:{'Cache-Control':'no-cache'}});
  assert.ok(response.ok(),`${path} HTTP ${response.status()}`);
  return response.json();
};
try {
  const [index, manifest] = await Promise.all([fetchJson(`records/company-classifications.json?verify=${stamp}`),fetchJson('records/manifest.json')]);
  assert.equal(index.sourceHash,expected.sourceHash);
  for (const field of ['events', 'companies', 'institutions']) {
    assert.equal(manifest[field], baseline[field], field);
  }
  let next=0;
  const pages=await Promise.all(Array.from({length:4},()=>context.newPage()));
  await Promise.all(pages.map(async page=>{
    while(next<cases.length){
      const [id, company]=cases[next++];
      try {
        const prefix=id.slice(0,2);
        if(!shards.has(prefix))shards.set(prefix,fetchJson(`records/company-${prefix}.json?verify=${stamp}`));
        const record=(await shards.get(prefix))[id];
        assert.ok(record?.name && !record.redirect);
        const row=record.classification;
        assert.deepEqual(row,index.companies[id]);
        assert.deepEqual(row.products.map(p=>p.id).sort(),company.products.map(p=>p.id).sort());
        const byId=new Map(row.evidence.map(e=>[e.id,e.url]));
        const urlFor=p=>[...new Set(p.evidenceRefs.map(ref=>byId.get(ref)))].sort();
        for(const p of row.products){
          const approved=company.products.find(x=>x.id===p.id);
          assert.ok(p.pathVerified && p.factsVerified);
          for(const field of ['productName','rootId','group','direction'])assert.equal(p[field],approved[field]);
          assert.deepEqual(urlFor(p),approved.urls);
        }
        const pageUrl=new URL(`company.html?id=${id}&verify=${stamp}`,base);
        const response=await page.goto(pageUrl.href,{waitUntil:'domcontentloaded',timeout:26000});
        assert.ok(response?.ok());
        await page.locator('#business .fact-item strong').first().waitFor({timeout:18000});
        const headings=await page.locator('#business .fact-item strong').allTextContents();
        const filters=await page.locator('#business a').evaluateAll(links=>links.map(link=>link.href));
        for(const p of company.products){
          assert.ok(headings.includes(`${p.productName} · ${p.group} · ${p.direction}`),p.productName);
          assert.ok(filters.some(href=>{
            const query=new URL(href).searchParams;
            return query.get('type')==='sector'&&query.get('id')===p.rootId&&query.get('group')===p.group&&query.get('dir')===p.direction;
          }),`${p.productName} direction link`);
        }
        await page.locator('#business .card-source').click({timeout:12000});
        const drawer=page.locator('dialog.cmp-drawer[open]');
        await drawer.waitFor({timeout:10000});
        const actualLinks=new Set(await drawer.locator('.cmp-evidence-sources a').evaluateAll(links=>links.map(link=>link.href)));
        for(const p of company.products)for(const url of p.urls)assert.ok(actualLinks.has(new URL(url).href),url);
        results.push({id,name:record.name,passed:true,products:company.products});
      } catch(error){results.push({id,name:company.name,passed:false,error:String(error)});}
    }
  }));
} finally {
  await browser.close();
  results.sort((a,b)=>a.id.localeCompare(b.id));
  await writeFile(output,JSON.stringify({sourceHash:expected.sourceHash,results,passed:results.filter(r=>r.passed).length,
    checkedProductCount:results.filter(r=>r.passed).reduce((n,r)=>n+r.products.length,0),sameOriginReadUrls:reads.size},null,2)+'\n');
}
assert.equal(results.filter(r=>!r.passed).length,0);
assert.equal(results.length,39);
console.log('39 company pages, 42 products, route filters and original links passed');
