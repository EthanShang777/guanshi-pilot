import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import {pathToFileURL} from 'node:url';

const [scenarioFile, receiptFile]=process.argv.slice(2);
const modulePath=process.env.PLAYWRIGHT_MODULE;
assert(modulePath,'Set PLAYWRIGHT_MODULE to a verified Playwright installation');
const {chromium}=await import(pathToFileURL(modulePath).href);
const scope=JSON.parse(await fs.readFile(scenarioFile,'utf8'));
const base='https://ethanshang777.github.io/guanshi-pilot/';
const browser=await chromium.launch({channel:'chrome'});
const results=[], retries=[];
try {
  const pages=await Promise.all(Array.from({length:3},()=>browser.newPage()));
  await Promise.all(pages.map(async(page,worker)=>{
    for(let i=worker;i<scope.length;i+=pages.length){
      const target=scope[i];
      // Retry only the failed read, in a fresh browser context, with the same assertions.
      for(let attempt=1;;attempt++){
        try {
          const response=await page.goto(base+target.path,{timeout:35000,waitUntil:'load'});
          assert(response?.ok(),'HTTP '+response?.status());
          if(target.followInstitutionArchive){
            const profileId=new URL(page.url()).searchParams.get('id');
            const menu=page.locator('details.iw-options');
            await menu.locator('summary').waitFor({state:'visible',timeout:16000});
            if(await menu.getAttribute('open')===null)await menu.locator('summary').click();
            const archive=page.getByRole('link',{name:'完整档案与历史记录',exact:true});
            await archive.waitFor({state:'visible',timeout:16000});
            const href=new URL(await archive.getAttribute('href'),page.url());
            assert.equal(href.searchParams.get('id'),profileId);
            assert.equal(href.searchParams.get('detail'),'archive');
            await archive.click();
            await page.waitForURL(href.href,{timeout:16000});
          }
          const waitForContent=async(check)=>page.waitForFunction(({labels,links})=>{
            if(!document.body)return false;
            for(const details of document.querySelectorAll('details')) details.open=true;
            const clean=s=>s.replace(/\s/g,'');
            const elements=[...document.querySelectorAll('a[href]')];
            const visible=clean(document.body.innerText);
            const ok=links.every(link=>elements.some(node=>{
              if(link.startsWith('https://')) return node.href===new URL(link).href;
              const want=new URL(link,location.href), actual=new URL(node.href);
              return actual.pathname===want.pathname&&[...want.searchParams].every(([k,v])=>actual.searchParams.get(k)===v);
            }));
            return ok && labels.every(label=>visible.includes(clean(label)));
          }, {labels:check.labels||[],links:check.links||[]},{timeout:16000});
          await waitForContent(target);
          if(target.openButton){
            await page.getByRole('button',{name:target.openButton,exact:true}).first().click();
            await waitForContent(target.afterOpen);
          }
          results.push({path:target.path,passed:true,labelCount:target.labels?.length||0,linkCount:target.links?.length||0});
          break;
        }catch(error){
          const message=String(error).split('\n')[0];
          const visible=(await page.locator('body').innerText({timeout:2500}).catch(()=>'' )).slice(0,260);
          const transient=/公开数据暂时无法读取/.test(visible) ||
            /net::ERR_(?:NETWORK_CHANGED|TIMED_OUT|CONNECTION_RESET)|HTTP (?:502|503|504)\b/.test(message);
          const failure={path:target.path,attempt,error:message,visible};
          if(!transient || attempt>=3){
            results.push({...failure,passed:false});
            break;
          }
          retries.push(failure);
          await page.close();
          await new Promise(resolve=>setTimeout(resolve,attempt*1500));
          page=await browser.newPage();
        }
      }
    }
  }));
}finally {
  await browser.close();
}
const result={retries,checkedAt:new Date().toISOString(),checks:results.sort((a,b)=>a.path.localeCompare(b.path)),
  passed:results.filter(r=>r.passed).length,failed:results.filter(r=>!r.passed).length};
await fs.writeFile(receiptFile,JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(result));
process.exitCode=Number(result.failed!==0);
