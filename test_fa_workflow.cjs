const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const server = 'http://localhost/guanshi-pilot/';
const sample = '425f5f73cb6fa761f0c452d5';
const currentAssets = new Set(['fa-store.js','fa-match.js','fa-projects.js']);
const mime = {'.js':'text/javascript','.html':'text/html','.json':'application/json','.css':'text/css'};

(async()=>{
  const browser=await chromium.launch({channel:'chrome'});
  try {
    const context=await browser.newContext({acceptDownloads:true,permissions:['clipboard-read','clipboard-write']});
    await context.route(server+'**',async route=>{
      const name=new URL(route.request().url()).pathname.slice('/guanshi-pilot/'.length);
      const root=currentAssets.has(name) ? __dirname : process.env.GUANSHI_PAGES_FIXTURE;
      try{await route.fulfill({body:await fs.readFile(path.join(root,name)),contentType:mime[path.extname(name)]});}
      catch{await route.fulfill({status:404});}
    });
    const a=await context.newPage(), b=await context.newPage();
    const errors=[];
    for (const page of [a,b]) page.on('pageerror',error=>errors.push(error.message));
    await a.goto(server+'projects.html?company='+sample+'&new=1');
    await a.getByLabel('项目名称或融资目标').fill('跨标签验收');
    await a.getByText('补充本轮条件',{exact:true}).click();
    await a.getByLabel('目标轮次').fill('A轮');
    await a.locator('[name=ticket]').fill('1,000万元');
    await a.getByRole('button',{name:'建立项目并找投资方'}).click();
    await a.waitForURL(/workspace\.html\?project=/);
    const id=new URL(a.url()).searchParams.get('project');
    assert.ok(id);
    const project='projects.html?project='+id;
    await a.locator('[name=stage]').waitFor();
    // Emulate a pre-upgrade saved filter without a provenance field.
    await a.evaluate(id=>faStore.saveView(id,{filters:{stage:'A轮'}}),id);
    await a.goto(server+project);
    await a.getByText('编辑项目目标',{exact:true}).click();
    await a.getByLabel('目标轮次').fill('B轮');
    await a.getByRole('button',{name:'保存',exact:true}).click();
    await a.getByText(/已保存 ·/).waitFor();
    const match='workspace.html?project='+id;
    await b.goto(server+match);
    await b.locator('[name=stage]').waitFor();
    await b.getByText('期望单家票面 1,000万元',{exact:false}).first().waitFor();
    assert.equal(await b.locator('[name=stage]').inputValue(),'B轮');
    await b.locator('[name=stage]').fill('A轮');
    await b.getByText('目标轮次 · 项目 B轮，当前探索 A轮').waitFor();
    await b.getByRole('checkbox',{name:'排除信息不足'}).check();
    await b.getByRole('button',{name:'本次不限单家票面'}).waitFor();
    await b.getByRole('button',{name:'恢复项目条件'}).click();
    await b.waitForFunction(()=>document.querySelector('[name=stage]').value==='B轮');

    await a.goto(server+project);
    async function seed(page, letter, name) {
      await page.evaluate(async ({id,letter,name})=>faStore.saveCandidate(id,{
        entityType:'institution',entityId:letter.repeat(24),name,feedback:'内部反馈',
      }),{id,letter,name});
    }
    await seed(b,'a','验收甲');
    await a.getByText('已选 1 家',{exact:true}).waitFor();
    const candidate=a.locator('#candidate-'+'a'.repeat(24));
    await candidate.locator('summary').first().click();
    const field=candidate.locator('[name=feedback]');
    await field.fill('本标签尚未保存，包含"引号"');
    await seed(b,'b','验收乙');
    await a.getByText('已选 2 家',{exact:true}).waitFor();
    assert.match(await field.inputValue(),/本标签尚未保存/);
    await a.getByText('复制或导出项目全部候选 · 2 家',{exact:true}).click();
    await a.getByRole('button',{name:'复制名单'}).click();
    await a.getByText('已复制 2 条候选。',{exact:true}).waitFor();
    const copied=await a.evaluate(()=>navigator.clipboard.readText());
    assert.match(copied,/验收甲/);
    assert.match(copied,/验收乙/);
    assert.doesNotMatch(copied,/内部反馈|尚未保存/);
    const csv=await Promise.all([a.waitForEvent('download'),a.getByRole('button',{name:'导出 CSV'}).click()]);
    const output=await fs.readFile(await csv[0].path(),'utf8');
    assert.equal(output.trimEnd().split('\r\n').length,3);
    await b.evaluate(async id=>{
      const row=(await faStore.listCandidates(id)).find(item=>item.name==='验收甲');
      await faStore.updateCandidate(id,row.entityType,row.entityId,{status:'有回应'},row.revision);
    },id);
    await candidate.locator('[name=status]').evaluate(node=>new Promise(resolve=>{
      const timer=setInterval(()=>{if(node.value==='有回应'){clearInterval(timer);resolve();}},25);
    }));
    assert.match(await field.inputValue(),/本标签尚未保存/);
    await b.evaluate(async id=>{
      const row=(await faStore.listCandidates(id)).find(item=>item.name==='验收甲');
      await faStore.updateCandidate(id,row.entityType,row.entityId,{feedback:'另一标签已保存'},row.revision);
    },id);
    await candidate.getByRole('button',{name:'保留我的输入'}).waitFor();
    await b.evaluate(id=>faStore.removeCandidate(id,'institution','a'.repeat(24)),id);
    await a.getByText('已选 1 家',{exact:true}).waitFor();
    assert.match(await field.inputValue(),/本标签尚未保存/);
    assert.equal(await candidate.getByRole('button',{name:'保存',exact:true}).isDisabled(),true);
    // Open the already-saved project again through matching and capture a real case.
    await b.goto(server+match);
    const pick=b.getByRole('button',{name:/^加入清单 /}).first();
    await pick.waitFor();
    const picked=await pick.getAttribute('data-candidate-name');
    await pick.click();
    await b.getByText('已保存候选及入选依据。',{exact:true}).waitFor();
    const saved=await b.evaluate(async ({id,picked})=>{
      const row=(await faStore.listCandidates(id)).find(item=>item.name===picked);
      return [row.entityId,row.selection.stage,row.evidence.length];
    },{id,picked});
    assert.equal(saved[1],'B轮');
    assert.ok(saved[2]>0);
    await a.getByText('已选 2 家',{exact:true}).waitFor();
    const real=a.locator('#candidate-'+saved[0]);
    await real.locator('summary').first().click();
    await real.locator('[name=feedback]').fill('候选反馈已保存');
    await real.getByRole('button',{name:'保存',exact:true}).click();
    await real.getByText(/已保存 ·/).waitFor();
    if (process.env.GUANSHI_TASKS==='1') {
      await real.getByText('候选的下一步与处理历史',{exact:true}).click();
      await real.getByRole('button',{name:'创建下一步'}).click();
      let dialog=a.getByRole('dialog');
      await dialog.getByLabel('任务内容').fill('核实 FA 单家可投额度');
      await dialog.getByRole('button',{name:'保存',exact:true}).click();
      await dialog.waitFor({state:'hidden'});
      await b.goto(server+'index.html');
      const task=b.locator('#workbench-next article').filter({hasText:'核实 FA 单家可投额度'});
      await task.getByRole('button',{name:'标记已处理'}).click();
      dialog=b.getByRole('dialog');
      await dialog.getByLabel('处理结果').fill('票面仍待资方确认');
      await dialog.getByRole('button',{name:'保存',exact:true}).click();
      await task.waitFor({state:'hidden'});
      await real.getByRole('button',{name:'已处理',exact:true}).click();
      await real.getByText('票面仍待资方确认',{exact:true}).waitFor();
      assert.equal(await real.locator('[name=status]').inputValue(),'待联系');
    }
    assert.deepEqual(errors,[]);
    console.log('FA goal inheritance, explicit exploration, ticket evidence, draft conflicts, removal and consistent two-candidate CSV passed.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
