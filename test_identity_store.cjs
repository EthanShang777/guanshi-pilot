const assert = require('node:assert/strict');
const path = require('node:path');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');
const root = 'http://localhost/guanshi-pilot/';
const company = {old:'b9794c43cb800fc8cde8bcd1', next:'0867a87c6137f6ebaf7ffea3'};
const institution = {old:'9aaa065a974520d71decfa1e', next:'af2cb0b1e5e9e1dcd85e8d63'};
const event = {old:'245bbcac4adbc84f1a11b5bc', next:'21dab846f3104447e0b943a4'};

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const context = await browser.newContext();
    let migrated = false, fail = false, currentNameReads = 0;
    await context.route(root+'**', route => {
      const url = route.request().url();
      if (url.endsWith('/fa-store.js')) return route.fulfill({path:path.join(__dirname,'fa-store.js'),contentType:'text/javascript; charset=utf-8'});
      if (url.includes('/records/display-names-')) {
        if (migrated && url.endsWith('/display-names-08.json')) {
          currentNameReads++;
          return route.fulfill({json:{[company.next]:'灵生科技（已核惯用名）'}});
        }
        return route.fulfill({status:503});
      }
      if (url.includes('/records/identity.json')) return fail ? route.fulfill({status:503}) : route.fulfill(
        migrated ? {json:{version:1, company:{[company.old]:company.next}, institution:{[institution.old]:institution.next},
          deal:{[event.old]:event.next}}} : {status:404});
      return route.fulfill({contentType:'text/html',body:'<!doctype html><script src="fa-store.js"></script>'});
    });
    const page = await context.newPage();
    await page.goto(root);
    const seed = await page.evaluate(async ({company,institution,event}) => {
      const project = await faStore.createProject({companyId:company.old,companyName:'灵生科技',title:'第一轮',notes:'原项目'});
      const second = await faStore.createProject({companyId:company.next,companyName:'灵生科技',title:'第二轮',notes:'第二项目'});
      const snapshots = [{id:event.old,title:'历史原文',sources:['https://example.test/article']}];
      const common = {entityType:'institution',name:'红杉中国',evidence:snapshots};
      await faStore.saveCandidate(project.id,{...common,entityId:institution.old,userReason:'原备注',feedback:'原反馈',status:'暂缓'});
      await faStore.saveCandidate(project.id,{...common,entityId:institution.next,userReason:'新备注',feedback:'新反馈',status:'已联系'});
      for (const id of [company.old,company.next]) {
        await faStore.saveResearch('watch',{id:'company:'+id,target:{type:'company',id,name:'灵生科技'}});
        await faStore.saveResearch('judgment',{id:crypto.randomUUID(),targets:[{type:'company',id}],evidence:snapshots});
      }
      await faStore.saveResearch('comparison',{id:crypto.randomUUID(),name:'自定义标题',notes:'自定义说明',
        companies:[{id:company.old,name:'灵生科技'},{id:company.next,name:'北京灵生科技有限公司'}]});
      return {project,second,backup:await faStore.exportBackup()};
    },{company,institution,event});
    const olderTab = await context.newPage();
    await olderTab.goto(root);
    assert.equal(await olderTab.evaluate(id=>faStore.getProject(id).then(row=>row.companyId),seed.project.id),company.old);
    migrated = fail = true;
    await page.reload();
    assert.equal(await page.evaluate(async () => {
      try { await faStore.listProjects(); return false; } catch { return true; }
    }),true);
    fail = false;
    const observed = await page.evaluate(async ({id,backup}) => {
      const read = async () => ({projects:await faStore.listProjects(),candidates:await faStore.listCandidates(id),
        watches:await faStore.listResearch('watch'),judgments:await faStore.listResearch('judgment'),
        comparisons:await faStore.listResearch('comparison')});
      const one = await read();
      const replay = await faStore.importBackup(backup);
      const two = await read();
      return {one,two,replay,backup:await faStore.exportBackup()};
    },{id:seed.project.id,backup:seed.backup});
    const {one} = observed;
    assert.deepEqual(observed.two,one);
    assert.equal(one.projects.length,2);
    assert.ok(one.projects.every(row => row.companyId === company.next));
    assert.equal(one.candidates.length,1);
    assert.equal(one.candidates[0].entityId,institution.next);
    assert.equal(one.candidates[0].evidence[0].id,event.old);
    assert.deepEqual(new Set(one.candidates[0].identityHistory.map(row => row.feedback)),new Set(['原反馈','新反馈']));
    assert.equal(one.watches.length,1);
    assert.equal(one.watches[0].target.name,'灵生科技（已核惯用名）');
    assert.equal(one.comparisons[0].companies[0].name,'灵生科技（已核惯用名）');
    assert.ok(one.projects.every(row=>row.companyName==='灵生科技（已核惯用名）'));
    assert.equal(currentNameReads,1);
    assert.equal(one.judgments.length,2);
    assert.ok(one.judgments.every(row => row.targets[0].id === company.next && row.evidence[0].id === event.old));
    assert.equal(one.comparisons[0].companies.length,1);
    assert.equal(one.comparisons[0].notes,'自定义说明');
    assert.equal(observed.backup.candidates.length,2);
    const interrupted = await page.evaluate(async ({id,old}) => {
      const base = (await faStore.listCandidates(id))[0];
      const put = IDBObjectStore.prototype.put;
      IDBObjectStore.prototype.put = function (value) {
        if (this.name === 'projects') throw new Error('Injected transaction failure');
        return put.call(this,value);
      };
      let error;
      try {
        await faStore.updateCandidate(id,'institution',old,{feedback:'不应写入'},base.revision);
      } catch (failure) { error = failure.message; }
      finally { IDBObjectStore.prototype.put=put; }
      return {error,before:base,after:(await faStore.listCandidates(id))[0]};
    },{id:seed.project.id,old:institution.old});
    assert.equal(interrupted.error,'Injected transaction failure');
    assert.deepEqual(interrupted.after,interrupted.before);
    await page.evaluate(async ({project,institution,revision}) => {
      await faStore.updateCandidate(project,institution.type,institution.id,{feedback:'迁移后新内容'},revision);
    },{project:seed.project.id,institution:{type:'institution',id:institution.old},revision:one.candidates[0].revision});
    await page.reload();
    const next = await page.evaluate(id=>faStore.listCandidates(id),seed.project.id);
    assert.equal(next[0].feedback,'迁移后新内容');
    assert.ok(next[0].identityHistory.some(row => row.feedback==='原反馈'));
    const older = await olderTab.evaluate(async ({id,old}) => {
      const row = (await faStore.listCandidates(id)).find(item=>item.entityId===old);
      return faStore.updateCandidate(id,'institution',old,{status:'有回应',userReason:'旧标签页录入'},row.revision);
    },{id:seed.project.id,old:institution.old});
    assert.equal(older.entityId,institution.old);
    const afterOldWrite = await page.evaluate(id=>faStore.listCandidates(id),seed.project.id);
    assert.equal(afterOldWrite.length,1);
    assert.equal(afterOldWrite[0].status,'有回应');
    assert.equal(afterOldWrite[0].feedback,'迁移后新内容');
    assert.ok(afterOldWrite[0].identityHistory.some(row=>row.userReason==='旧标签页录入'));
    migrated=false;
    await page.reload();
    const rollback=await page.evaluate(id=>faStore.listCandidates(id),seed.project.id);
    assert.equal(rollback.length,2);
    assert.ok(rollback.some(row=>row.feedback==='迁移后新内容'));
    assert.ok(rollback.some(row=>row.userReason==='旧标签页录入'));
    console.log('Identity projection, mixed keys, backup replay, transient failure and post-migration edits passed.');
  } finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
