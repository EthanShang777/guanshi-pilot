const assert=require('node:assert/strict');
const fs=require('node:fs/promises');
const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin='http://localhost/guanshi-pilot/';
const report='report-2026-11-09-embodied-intelligence.html';
const mime={'.js':'text/javascript','.css':'text/css','.html':'text/html','.json':'application/json'};
const known=[
  ['425f5f73cb6fa761f0c452d5','博登智能','5a157c757b06724f512e3b54'],
  ['918bf487450495aa6b1dbd2f','KORBEN','03eaabf2db836e91be2c91c1'],
];

(async()=>{
  const browser=await chromium.launch({channel:'chrome'});
  try {
    const context=await browser.newContext();
    let failNext=false;
    await context.route(origin+'**',async route=>{
      const name=new URL(route.request().url()).pathname.slice('/guanshi-pilot/'.length);
      if (failNext && /^records\/investor-changes-\d+/.test(name)) {failNext=false;return route.fulfill({status:503});}
      try {await route.fulfill({body:await fs.readFile(path.join(process.env.GUANSHI_PAGES_FIXTURE,name)),
        contentType:mime[path.extname(name)] || 'application/json'});}
      catch {await route.fulfill({status:404});}
    });
    const a=await context.newPage(),b=await context.newPage();
    const errors=[];
    for (const page of [a,b]) page.on('pageerror',error=>errors.push(error.message));
    await a.goto(origin+'companies.html?q=硅心科技');
    await a.locator('.company-entry h2').getByRole('link',{name:'硅心科技',exact:true}).click();
    await a.getByRole('heading',{name:'业务概览',exact:true}).waitFor();
    await a.locator('.object-more > summary').click();
    await a.getByRole('button',{name:'比较 · 硅心科技',exact:true}).click();
    await a.getByRole('link',{name:'打开比较',exact:true}).click();
    const picker=a.getByLabel('查找公司加入比较');
    await picker.fill('Alluxio');
    await a.getByRole('button',{name:/Alluxio.*部分研究资料/}).click();
    await a.locator('.cmp-scroll[aria-busy=false] .cmp-company-link').nth(1).waitFor();
    await picker.fill('博登智能');
    await a.getByRole('button',{name:/博登智能.*目前主要覆盖融资/}).click();
    await a.locator('.cmp-scroll[aria-busy=false] .cmp-company-link').nth(2).waitFor();
    assert.match(await a.locator('.cmp-coverage').textContent(),/Alluxio.*部分研究资料/);
    await a.getByRole('button',{name:'查看证据'}).first().click();
    await a.getByRole('dialog').getByRole('link',{name:'公司官网 · 产品与部署'}).waitFor();
    await a.keyboard.press('Escape');
    await a.getByLabel('比较名称').fill('通用研发与数据缓存');
    await a.getByRole('button',{name:'保存比较'}).click();
    await a.getByText('比较已保存。',{exact:true}).waitFor();
    await a.getByRole('link',{name:'记录研究判断',exact:true}).click();
    await a.getByText(/已保存的比较证据快照/).first().waitFor();
    await a.locator('[name=title]').fill('复核博登公开融资与研究深度');
    await a.locator('[name=opinion]').fill('融资披露已有依据，商业化仍待核。');
    await a.getByRole('button',{name:'保存判断',exact:true}).click();
    await a.getByText('判断已保存。',{exact:false}).first().waitFor();
    const linkedJudgment=a.url();
    await a.getByRole('button',{name:'创建下一步',exact:true}).click();
    let comparativeTask=a.getByRole('dialog');
    await comparativeTask.getByLabel('任务内容').fill('核对博登最新披露');
    await comparativeTask.getByRole('button',{name:'保存',exact:true}).click();
    await comparativeTask.waitFor({state:'hidden'});
    await a.goto(origin+'company.html?id='+known[0][0]);
    await a.getByRole('button',{name:'关注',exact:true}).click();
    await a.getByRole('button',{name:'已关注',exact:true}).waitFor();
    await a.goto(origin+'index.html');
    const change=a.locator('#workbench-changes .workbench-change').filter({hasText:'博登智能'}).first();
    await change.getByRole('link',{name:/博登智能/}).click();
    await a.getByRole('heading',{name:/博登智能.*融资披露/}).first().waitFor();
    await a.goto(linkedJudgment);
    assert.equal(await a.locator('[name=opinion]').inputValue(),'融资披露已有依据，商业化仍待核。');
    const ownedTask=a.locator('.investor-tasks article').filter({hasText:'核对博登最新披露'});
    await ownedTask.getByRole('button',{name:'标记已处理'}).click();
    comparativeTask=a.getByRole('dialog');
    await comparativeTask.getByLabel('处理结果').fill('已核对 11 月 26 日公开出处。');
    await comparativeTask.getByRole('button',{name:'保存',exact:true}).click();
    await ownedTask.waitFor({state:'hidden'});

    await a.goto(origin+report);
    const event=a.locator('article').filter({has:a.getByRole('heading',{name:'灵初进入李宁物流中心试运行',exact:true})});
    await event.getByRole('link',{name:'保存到我的判断'}).click();
    await a.locator('[name=title]').waitFor();
    assert.match(await a.locator('[name=title]').inputValue(),/灵初进入李宁物流中心试运行/);
    assert.equal(await a.locator('[name=opinion]').inputValue(),'');
    const citation=a.locator('form section').filter({has:a.getByRole('heading',{name:'当前引用',exact:true})});
    await citation.getByText('公司称正式商业订单及系统部署',{exact:false}).waitFor();
    await citation.getByRole('link',{name:'灵初公司公告'}).waitFor();
    assert.match(a.url(),/evidence=[a-f0-9]{24}/);
    await a.locator('[name=title]').fill('验收后是否有重复付费？');
    await a.locator('[name=opinion]').fill('暂缓判断，等待具名买方材料。');
    await a.getByRole('button',{name:'保存判断',exact:true}).click();
    await a.getByText('判断已保存。',{exact:false}).first().waitFor();
    const judgment=new URL(a.url()).searchParams.get('judgment');
    assert.ok(judgment);

    await a.getByRole('button',{name:'创建下一步',exact:true}).click();
    let dialog=a.getByRole('dialog');
    await dialog.getByLabel('任务内容').fill('索取复购合同');
    await dialog.getByRole('button',{name:'保存',exact:true}).click();
    await dialog.waitFor({state:'hidden'});
    await b.goto(origin+'index.html');
    const work=b.locator('#workbench-next');
    const task=work.locator('article').filter({hasText:'索取复购合同'});
    await task.getByRole('button',{name:'标记已处理'}).click();
    dialog=b.getByRole('dialog');
    await dialog.getByLabel('处理结果').fill('原件仅覆盖试点期');
    await dialog.getByRole('button',{name:'保存',exact:true}).click();
    await task.waitFor({state:'hidden'});
    const tasks=a.locator('.investor-tasks');
    await tasks.getByRole('button',{name:'已处理',exact:true}).click();
    await tasks.getByText('原件仅覆盖试点期',{exact:true}).waitFor();
    assert.equal(await a.locator('[name=opinion]').inputValue(),'暂缓判断，等待具名买方材料。');
    const storeProof=await a.evaluate(async id=>{
      const owner={type:'judgment',id};
      const record=await faStore.getResearch('judgment',id);
      const legacyBackup=await faStore.exportBackup();
      legacyBackup.research=legacyBackup.research.filter(row=>row.kind!=='task');
      await faStore.importBackup(legacyBackup);
      const preserved=(await faStore.listTasks(owner)).find(row=>row.content==='索取复购合同');
      const legacy=await faStore.saveResearch('judgment',{id:crypto.randomUUID(),title:'旧格式',nextAction:'旧待办'});
      const list=()=>faStore.listTasks({type:'judgment',id:legacy.id});
      const [first]=await list();
      await faStore.transitionTask(first.id,'已处理',{result:'原任务已处理',revision:first.revision});
      await faStore.saveResearch('judgment',{...legacy,nextAction:'编辑旧父记录'},legacy.revision);
      const after=await list();
      const extra=await faStore.createTask(owner,'次日复核');
      const later=await faStore.transitionTask(extra.id,'暂缓',{due:'2026-11-30',revision:extra.revision});
      for(let i=0;i<8;i++)await faStore.createTask(owner,'额外验收任务 '+i);
      return {record,preserved,after,first,activeBefore:investorTasks.pending(later,'2026-11-29'),
        activeDue:investorTasks.pending(later,'2026-11-30')};
    },judgment);
    assert.equal(storeProof.record.evidence[0].snapshot.attribute,'企业自述（周报摘录）');
    assert.equal(storeProof.preserved.status,'已处理');
    assert.equal(storeProof.after.length,1);
    assert.equal(storeProof.after[0].id,storeProof.first.id);
    assert.equal(storeProof.after[0].status,'已处理');
    assert.equal(storeProof.activeBefore,false);
    assert.equal(storeProof.activeDue,true);
    await b.reload();
    await work.getByRole('button',{name:/显示更多/}).click();
    await work.locator('article').nth(7).waitFor();

    // Query each watch alone, including one failed shard followed by a retry.
    for (const [id,name,deal] of known) {
      await b.goto(origin+'index.html');
      const result=await b.evaluate(async ({id,name})=>investorEvidence.loadRelated({watches:[{type:'company',id,name}]}),{id,name});
      assert.equal(result.status,'ready');
      const item=result.items.find(item=>item.id===deal);
      assert.equal(item.disclosureDate,'2026-11-26');
      assert.ok(result.items.every(item=>item.companyId===id));
      assert.equal(await b.evaluate(row=>investorEvidence.detailUrl(row),item),'deal.html?id='+deal);
      await b.evaluate(row=>{
        const a=document.createElement('a');
        a.id='saved-proof';
        investorEvidence.resolveCitation(a,'changes.html?signal='+row.signalId);
        document.body.append(a);
      },item);
      await b.waitForFunction(href=>document.querySelector('#saved-proof').getAttribute('href')===href,item.href);
    }
    await b.goto(origin+'index.html');
    failNext=true;
    const status=await b.evaluate(async ([id,name])=>{
      const get=()=>investorEvidence.loadRelated({watches:[{type:'company',id,name}]});
      return [(await get()).status,(await get()).status];
    },known[0]);
    assert.deepEqual(status,['error','ready']);
    assert.deepEqual(errors,[]);
    console.log('Chrome report evidence, blank opinion, task completion and history, overdue dates, legacy replay, pagination, two fixed-date watches, saved citations and retry passed.');
  } finally {await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
