/* Entirely synthetic records. The renderer is the production company-page script. */
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const checkIssuer = require('./issuer_probe.cjs');

test('离线核验独立企业和保留企业的可见资料', async t => {
  const browser = await chromium.launch({
    executablePath:process.env.CHROMIUM_BIN || '/usr/bin/chromium',
    args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']
  });
  t.after(()=>browser.close());
  const context = await browser.newContext({offline:true,serviceWorkers:'block'});
  const probe = {run:'300',
    updated:{id:'ab'+'c'.repeat(22),name:'独立测试有限公司',text:'新增测试设备的设计与制造'},
    held:{id:'ab'+'d'.repeat(22),name:'保留测试有限公司',text:'上次已核验的业务介绍'}};
  const companies = {}, overview = {}, unexpected = [];
  for (const {id,name,text} of [probe.updated,probe.held]) {
    companies[id]={name,events:[]};
    overview[id]={events:[],intro:{title:text,url:'https://example.invalid/source'}};
  }
  const records = {'company-ab':companies,'company-overview-ab':overview,
                   'primary-a':{},'answer-briefs':{},'answer-evidence-links':{},'weekly-companies':{}};
  const script=['investor-compare','answer-work'].map(name=>fs.readFileSync(__dirname+'/'+name+'.js','utf8')).join('\n;\n');
  await context.route('**/*',route=>{
    const url = new URL(route.request().url());
    if (url.origin==='https://issuer.invalid') {
      if (url.pathname==='/company.html') return route.fulfill({contentType:'text/html',body:
        '<meta charset="utf-8"><meta name="guanshi-release" content="300">'+
        '<main id="aw-result" data-company-entry="1"></main><script src="answer-work.js"></script>'});
      if (url.pathname==='/answer-work.js') return route.fulfill({contentType:'application/javascript',body:script});
      const key=url.pathname.match(/^\/records\/([\w-]+)\.json$/)?.[1];
      if (key in records && (key==='weekly-companies'||(key==='answer-evidence-links'&&!url.search)||url.search==='?v=300'))
        return route.fulfill({json:records[key]});
    }
    unexpected.push(url.pathname+url.search);
    return route.abort();
  });
  const page=await context.newPage();
  page.setDefaultTimeout(3000);
  page.on('pageerror',err=>unexpected.push(err.message));
  const visit=async (url,selector)=>{
    await page.goto('https://issuer.invalid/'+url);
    await page.locator(selector).first().waitFor();
  };
  for (const width of [320,390,1280]) {
    await page.setViewportSize({width,height:844});
    await checkIssuer(page,visit,probe);
  }
  overview[probe.updated.id].intro={terms:['测试设计','测试制造'],url:'https://example.invalid/source'};
  probe.updated.text='测试设计、测试制造';
  await checkIssuer(page,visit,probe);
  overview[probe.held.id].intro.title='被错误替换';
  await assert.rejects(checkIssuer(page,visit,probe),/business text/);
  await assert.rejects(checkIssuer(page,visit,{...probe,run:'301'}),/page version/);
  assert.deepEqual(unexpected,[]);
});
