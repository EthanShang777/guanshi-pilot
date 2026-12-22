/* Browser-only FA project records. Public master data and private project data never share a write path. */
const faStore = (() => {
  'use strict';

  const database = 'guanshi-pilot-fa-v1';
  const format = 'guanshi-fa-backup';
  const statuses = Object.freeze(['待联系', '已联系', '有回应', '暂缓', '不适配']);
  const entityTypes = new Set(['institution', 'fund']);
  const researchKinds = new Set(['watch', 'comparison', 'judgment', 'draft', 'task']);
  const projectFields = ['companyId', 'companyName', 'title', 'stage', 'amount', 'currency', 'ticket',
    'region', 'keywords', 'notes', 'sector', 'sub', 'ticketPriority', 'regionPriority'];
  const feedbackFields = ['userReason', 'concerns', 'nextAction', 'feedback', 'status'];
  const listeners = new Set();
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(database) : null;
  let connection;
  if (channel) channel.onmessage = event => notify(event.data, false);

  function fault(code, message) {
    return Object.assign(new Error(message), {code});
  }

  const invalid = (message = '项目数据格式无效。') => fault('invalid', message);
  const now = () => new Date().toISOString();
  const projectId = value => /^[a-f\d]{8}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{4}-[a-f\d]{12}$/i.test(value || '');
  const publicId = value => /^[a-f\d]{24}$/.test(value || '');
  const object = value => value !== null && Object.prototype.toString.call(value) === '[object Object]';
  const text = value => {
    if (value == null) return '';
    if (typeof value !== 'string') throw invalid();
    return value;
  };
  const unique = list => [...new Set(list)];
  const date = value => {
    if (typeof value !== 'string' || !Number.isFinite(Date.parse(value))) throw invalid('日期格式无效。');
    return new Date(value).toISOString();
  };

  function data(value, depth = 0) {
    if (depth > 16) throw invalid('项目条件的结构过深。');
    if (value === null || typeof value === 'string' || typeof value === 'boolean' ||
        (typeof value === 'number' && Number.isFinite(value))) return value;
    if (Array.isArray(value)) return value.map(entry => data(entry, depth + 1));
    if (!object(value)) throw invalid();
    return Object.fromEntries(Object.entries(value).map(([key, entry]) => {
      if (['__proto__', 'constructor', 'prototype'].includes(key)) throw invalid();
      return [key, data(entry, depth + 1)];
    }));
  }

  function conditions(value) {
    if (!object(value)) throw invalid('筛选条件格式无效。');
    return data(value);
  }

  function same(a, b) {
    if (a === b) return true;
    if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((entry, i) => same(entry, b[i]));
    if (!object(a) || !object(b)) return false;
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every(key => Object.hasOwn(b, key) && same(a[key], b[key]));
  }

  let identityFlight;
  function identityMap() {
    if (!identityFlight) {
      identityFlight = fetch('records/identity.json?v=1', {cache:'no-cache'}).then(async response => {
        if (response.status === 404 || response.ok && response.headers.get('content-type')?.startsWith('text/html')) return {version:0};
        if (!response.ok) throw fault('storage', '暂时无法核对档案身份，请重试。');
        const map = await response.json();
        if (!Number.isInteger(map.version) || !['company', 'institution', 'deal'].every(kind => object(map[kind]))) {
          throw fault('storage', '档案身份表格式无效。');
        }
        return map;
      }).catch(error => {
        identityFlight = undefined;
        throw error;
      });
    }
    return identityFlight;
  }

  function currentId(map, kind, id) {
    const table = map[kind === 'fund' ? 'institution' : kind];
    return table && Object.hasOwn(table,id) ? table[id] : id;
  }

  async function resolveIdentity(kind, id) {
    return currentId(await identityMap(),kind,id);
  }

  const displayNames = new Map(), nameRequests = new Map();
  async function loadCompanyNames(ids) {
    const prefixes = new Set(ids.filter(id=>typeof id==='string' && /^[a-f0-9]{24}$/.test(id)).map(id=>id.slice(0,2)));
    await Promise.all([...prefixes].map(prefix=>{
      if (!nameRequests.has(prefix)) {
        const request = fetch('records/display-names-'+prefix+'.json',{cache:'no-cache'}).then(async response=>{
          if (!response.ok) throw Error();
          for (const [id,name] of Object.entries(await response.json())) displayNames.set(id,name);
        }).catch(()=>nameRequests.delete(prefix)); // Keep the stored name when working offline.
        nameRequests.set(prefix,request);
      }
      return nameRequests.get(prefix);
    }));
  }
  async function prepareRecordNames(rows,map) {
    const ids = [];
    for (const row of rows) {
      if (!row) continue;
      if (row.companyId) ids.push(row.companyId);
      for (const item of row.companies || []) ids.push(item.id);
      for (const target of [row.target,...(row.targets || [])]) if (target?.type==='company') ids.push(target.id);
    }
    await loadCompanyNames(ids.map(id=>currentId(map,'company',id)));
  }

  function currentProject(row, map) {
    if (!row) return null;
    const companyId = currentId(map,'company',row.companyId);
    const companyName = displayNames.get(companyId) || map.names?.company?.[companyId] || row.companyName;
    return companyId === row.companyId && companyName === row.companyName ? row : {...row, companyId, companyName};
  }

  function currentTarget(target, map) {
    if (!target) return target;
    const id = currentId(map,target.type,target.id);
    const name=(target.type==='company' && displayNames.get(id)) || map.names?.[target.type]?.[id] || target.name;
    if (id === target.id) return name===target.name ? target : {...target,name};
    const url = new URL(target.type+'.html',location.href);
    try {
      const original = new URL(target.href,location.href);
      if (original.origin === url.origin && original.pathname === url.pathname) {
        url.search=original.search;
        url.hash=original.hash;
      }
    } catch { /* The original reference is still kept in the saved record. */ }
    url.searchParams.set('id',id);
    return {...target,id,name,href:url.href};
  }

  function currentResearch(row, map) {
    if (!row) return null;
    const next = {...row};
    if (row.kind === 'watch' && row.target) {
      next.target = currentTarget(row.target,map);
      if (next.target.id !== row.target.id) next.id = next.target.type+':'+next.target.id;
    }
    if (Array.isArray(row.companies)) {
      const companies = new Map();
      for (const item of row.companies) {
        const id = currentId(map,'company',item.id);
        const name = displayNames.get(id) || map.names?.company?.[id] || item.name;
        if (!companies.has(id) || item.id === id) companies.set(id,{...item,id,name});
      }
      next.companies = [...companies.values()];
    }
    if (Array.isArray(row.companyIds)) next.companyIds = unique(row.companyIds.map(id=>currentId(map,'company',id)));
    if (Array.isArray(row.targets)) next.targets = row.targets.map(target=>currentTarget(target,map));
    return next;
  }

  const newest = (a,b,field='updatedAt') => (b[field] || '').localeCompare(a[field] || '');
  const variants = (rows, map, type, id) => rows.filter(row => row.entityType === type && currentId(map,type,row.entityId) === id);
  function candidateSnapshot({identityHistory, ...row}) { return row; }

  function currentCandidate(rows, map) {
    const [first] = rows;
    if (!first) return null;
    const entityId = currentId(map,first.entityType,first.entityId);
    const canonicalFirst = (a,b) => Number(b.entityId === entityId)-Number(a.entityId === entityId) ||
      a.entityId.localeCompare(b.entityId);
    const order = (a,b) => newest(a,b) || canonicalFirst(a,b);
    const preferred = [...rows].sort(order)[0];
    if (rows.length === 1 && preferred.entityId === entityId) return preferred;
    const latest = field => [...rows].sort((a,b)=>newest(a,b,field) || order(a,b))[0];
    const status = latest('statusUpdatedAt');
    const feedback = latest('feedbackUpdatedAt');
    const action = latest('nextActionUpdatedAt');
    const rawHistory = rows.flatMap(row=>[...(row.identityHistory || []),candidateSnapshot(row)]);
    const identityHistory = rawHistory.filter((row,index)=>!rawHistory.slice(0,index).some(other=>same(row,other))).sort(order);
    const canonical = rows.find(row=>row.entityId===entityId);
    const savedEvidence = canonical?.identityEvidenceEdited ? canonical : null;
    const collected = (field) => rows.flatMap(row => row[field] || [])
      .filter((entry,i,all)=>all.findIndex(other=>same(entry,other))===i);
    const merged = {...preferred,entityId,name:map.names?.institution?.[entityId] || preferred.name,
      href:'institution.html?id='+entityId,status:status.status,statusUpdatedAt:status.statusUpdatedAt,
      feedback:feedback.feedback,feedbackUpdatedAt:feedback.feedbackUpdatedAt,
      nextAction:action.nextAction,
      ...(action.nextActionUpdatedAt ? {nextActionUpdatedAt:action.nextActionUpdatedAt} : {}),
      revision:rows.reduce((total,row)=>total+row.revision,0),
      evidence:savedEvidence?.evidence || collected('evidence'),funds:savedEvidence?.funds || collected('funds'),
      priorEvidence:collected('priorEvidence'),identityHistory};
    return merged;
  }

  function publishedRecord(href) {
    try {
      const url = new URL(href, location.href);
      const root = new URL('.', location.href);
      const onSite = url.pathname.startsWith(root.pathname) && url.origin === root.origin;
      const onCanonicalSite = url.origin === 'https://ethanshang777.github.io' && url.pathname.startsWith('/guanshi-pilot/');
      if ((!onSite && !onCanonicalSite) || url.username || url.password) return null;
      const kind = /^(institution|company|deal|company-research)\.html$/.exec(url.pathname.split('/').pop())?.[1];
      const id = url.searchParams.get('id');
      if (!kind || !publicId(id)) return null;
      return {kind, id, href:kind+'.html?id='+id};
    } catch { return null; }
  }

  function source(value) {
    try {
      const url = new URL(typeof value === 'string' ? value : value?.url);
      if (['https:', 'http:'].includes(url.protocol) && !url.username && !url.password) return url.href;
    } catch { /* Preserve only actionable public sources. */ }
    return '';
  }

  function evidence(values = []) {
    if (!Array.isArray(values)) throw invalid('案例格式无效。');
    return values.map(entry => {
      if (!object(entry)) throw invalid('案例格式无效。');
      const published = publishedRecord(text(entry.href));
      const id = text(entry.id) || published?.id || '';
      if (id && !publicId(id)) throw invalid('案例编号无效。');
      if (published && (published.kind !== 'deal' || published.id !== id)) throw invalid('案例链接与编号不一致。');
      const links = entry.sources ?? [];
      const parties = entry.parties ?? [];
      if (!Array.isArray(links) || !Array.isArray(parties)) throw invalid('案例来源格式无效。');
      return {
        id, title:text(entry.title), date:text(entry.date), href:id ? 'deal.html?id='+id : '',
        sources:unique(links.map(source).filter(Boolean)),
        companyId:text(entry.companyId), stage:text(entry.stage), dateKind:text(entry.dateKind),
        sector:text(entry.sector), sub:text(entry.sub),
        parties:unique(parties.map(text).filter(Boolean)), fundId:text(entry.fundId), fundName:text(entry.fundName),
      };
    });
  }

  function funds(values = []) {
    if (!Array.isArray(values)) throw invalid('关联基金格式无效。');
    const byId = new Map();
    for (const entry of values) {
      if (!object(entry) || !publicId(entry.id) || !text(entry.name).trim()) throw invalid('关联基金身份无效。');
      byId.set(entry.id, {id:entry.id, name:entry.name, href:'institution.html?id='+entry.id, source:source(entry.source)});
    }
    return [...byId.values()];
  }

  function projectInfo(input) {
    if (!object(input)) throw invalid();
    const info = Object.fromEntries(projectFields.map(key => [key, text(input[key]).trim()]));
    if (!info.title || !info.companyName || (info.companyId && !publicId(info.companyId))) throw invalid('请填写项目名称或融资目标。');
    return info;
  }

  function candidateInfo(input) {
    if (!object(input) || !entityTypes.has(input.entityType) || !publicId(input.entityId) ||
        !text(input.name).trim()) throw invalid('候选机构身份无效。');
    const fields = Object.fromEntries(feedbackFields.map(key => [key, text(input[key])]));
    fields.status ||= '待联系';
    if (!statuses.includes(fields.status)) throw invalid('候选状态无效。');
    return {
      entityType:input.entityType, entityId:input.entityId, name:input.name.trim(),
      href:'institution.html?id='+input.entityId, systemReason:text(input.systemReason),
      ...fields, evidence:evidence(input.evidence), funds:funds(input.funds),
      selection:conditions(input.selection ?? {}),
    };
  }

  function open() {
    if (connection) return connection;
    connection = new Promise((resolve, reject) => {
      if (!globalThis.indexedDB) return reject(fault('storage', '当前浏览器无法使用项目存储。'));
      const request = indexedDB.open(database, 2);
      request.onupgradeneeded = event => {
        const db = request.result;
        if (event.oldVersion < 1) {
          db.createObjectStore('projects', {keyPath:'id'});
          const records = db.createObjectStore('candidates', {keyPath:['projectId', 'entityType', 'entityId']});
          records.createIndex('project', 'projectId');
          db.createObjectStore('pending', {keyPath:'key'});
        }
        const research = db.createObjectStore('research', {keyPath:['kind','id']});
        research.createIndex('kind','kind');
      };
      request.onsuccess = () => {
        const db = request.result;
        db.onversionchange = () => {
          db.close();
          connection = undefined;
        };
        db.onclose = () => { connection = undefined; };
        resolve(db);
      };
      request.onerror = () => reject(request.error);
      request.onblocked = () => reject(fault('storage', '请关闭其他观势标签页后重试打开项目。'));
    }).catch(error => {
      connection = undefined;
      throw error;
    });
    return connection;
  }

  function value(request) {
    return new Promise((resolve, reject) => {
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }

  function storageFault(error) {
    if (!(error instanceof DOMException)) return error;
    return fault('storage', error.name === 'QuotaExceededError'
      ? '浏览器存储空间不足。请释放空间后重试。'
      : '当前浏览器的项目存储不可用。请检查站点存储权限后重试。');
  }

  async function transaction(names, mode, work) {
    let tx;
    try {
      const db = await open();
      tx = db.transaction(names, mode);
    } catch (error) {
      throw storageFault(error);
    }
    const done = new Promise((resolve, reject) => {
      tx.oncomplete = resolve;
      tx.onabort = () => reject(tx.error ?? fault('storage', '项目事务中止。'));
    });
    // A request error can abort before the async work returns.
    done.catch(() => {});
    const tables = Object.fromEntries(names.map(name => [name, tx.objectStore(name)]));
    try {
      const result = await work(tables);
      await done;
      return result;
    } catch (error) {
      try { tx.abort(); } catch { /* The browser may already have aborted the transaction. */ }
      await done.catch(() => {});
      throw storageFault(error);
    }
  }

  function notify(change, broadcast = true) {
    for (const listener of listeners) queueMicrotask(() => listener(change));
    if (broadcast) channel?.postMessage(change);
  }

  function subscribe(listener) {
    listeners.add(listener);
    return () => listeners.delete(listener);
  }

  const listProjects = async () => {
    const rows = await transaction(['projects'],'readonly',({projects})=>value(projects.getAll()));
    if (!rows.length) return [];
    const map = await identityMap();
    await prepareRecordNames(rows,map);
    return rows.map(row=>currentProject(row,map)).sort((a,b)=>(b.activityAt || b.updatedAt).localeCompare(a.activityAt || a.updatedAt));
  };

  async function getProject(id) {
    if (!projectId(id)) return null;
    const map = await identityMap();
    const row = await transaction(['projects'],'readonly',({projects})=>value(projects.get(id)));
    await prepareRecordNames([row],map);
    return currentProject(row,map);
  }

  async function requiredProject(projects, id) {
    if (!projectId(id)) throw invalid('项目编号无效。');
    const project = await value(projects.get(id));
    if (!project) throw fault('missing', '当前设备找不到这个项目。');
    return project;
  }

  async function createProject(input) {
    const info = projectInfo(input);
    const map = await identityMap();
    const time = now();
    const row = {id:crypto.randomUUID(), ...info, revision:1, createdAt:time, updatedAt:time,
      activityAt:time, view:{}, viewUpdatedAt:''};
    await transaction(['projects'], 'readwrite', ({projects}) => value(projects.add(row)));
    notify({kind:'project', projectId:row.id});
    return currentProject(row,map);
  }

  function checkRevision(current, expected, base, patch = {}) {
    if (current.revision !== expected && (!base || Object.keys(patch).some(key =>
      !same(current[key] ?? '', base[key] ?? '') && !same(current[key] ?? '', patch[key] ?? '')))) {
      throw fault('conflict', '其他标签页已修改这条记录。请核对最新内容，当前输入可保留后重试。');
    }
  }

  function researchKey(kind, id) {
    if (!researchKinds.has(kind) || typeof id !== 'string' || !/^[A-Za-z\d][A-Za-z\d:_-]{0,127}$/.test(id)) {
      throw invalid('研究记录编号无效。');
    }
    return [kind,id];
  }

  function researchInfo(kind, input) {
    if (!object(input)) throw invalid('研究记录格式无效。');
    const [type,id] = researchKey(kind,input.id);
    const {kind:ignoredKind,createdAt,updatedAt,revision,...record} = data(input);
    return {...record,kind:type,id};
  }

  function watchVariants(rows, map, id) {
    return rows.filter(row => currentResearch(row,map).id === id)
      .sort((a,b)=>newest(a,b) || a.id.localeCompare(b.id));
  }

  async function listResearch(kind) {
    if (!researchKinds.has(kind)) throw invalid('研究记录类型无效。');
    const records = await transaction(['research'],'readonly',({research})=>value(research.index('kind').getAll(kind)));
    if (!records.length) return [];
    const map = await identityMap();
    await prepareRecordNames(records,map);
    const projected = records.sort((a,b)=>newest(a,b) || a.id.localeCompare(b.id)).map(row=>currentResearch(row,map));
    if (kind !== 'watch') return projected;
    return projected.filter((row,i)=>projected.findIndex(other=>other.id===row.id)===i);
  }

  async function getResearch(kind,id) {
    researchKey(kind,id);
    // Read all watch variants before resolving aliases. An empty local result
    // needs no identity projection, even when the public archive is offline.
    const records = await transaction(['research'],'readonly',({research}) =>
      kind === 'watch' ? value(research.index('kind').getAll(kind)) : value(research.get([kind,id])));
    if (kind === 'watch' ? !records.length : !records) return null;
    const map = await identityMap();
    let saved = records;
    if (kind === 'watch') {
      const [type, entityId] = id.split(':');
      const canonical = type+':'+currentId(map,type,entityId);
      saved = watchVariants(records,map,canonical)[0];
    }
    saved = currentResearch(saved,map);
    await prepareRecordNames([saved],map);
    return currentResearch(saved,map);
  }

  async function saveResearch(kind,input,expectedRevision=null,{trackingOnly=false}={}) {
    const info = researchInfo(kind,input);
    const map = await identityMap();
    const key = researchKey(kind,info.id);
    const row = await transaction(['research'],'readwrite',async ({research}) => {
      const normalized = currentResearch(info,map);
      let previous;
      if (kind === 'watch') {
        const matches = watchVariants(await value(research.index('kind').getAll(kind)),map,normalized.id);
        previous = matches[0];
        if (previous && expectedRevision === null) return previous;
        if (previous && previous.id !== normalized.id) {
          // Keep the raw identity so older tabs and restored backups see the same watch.
          info.id = previous.id;
          info.target = previous.target;
        }
      } else {
        previous = await value(research.get(key));
      }
      if (previous && (previous.originalCompanies || !same(previous.companies, currentResearch(previous,map).companies))) {
        info.originalCompanies = previous.originalCompanies || previous.companies;
      }
      if (previous && (previous.originalTargets || !same(previous.targets, currentResearch(previous,map).targets))) {
        info.originalTargets = previous.originalTargets || previous.targets;
      }
      checkRevision(previous ?? {revision:null},expectedRevision);
      if (previous && same(researchInfo(kind,previous),info)) return previous;
      const time = now();
      const row = {...info, createdAt:previous?.createdAt ?? time, updatedAt:time, revision:(previous?.revision ?? 0)+1};
      await value(research.put(row));
      return row;
    });
    const normalized = currentResearch(row,map);
    notify({kind:'research',recordKind:kind,id:normalized.id,trackingOnly});
    return normalized;
  }

  async function markWatchChangesRead(members) {
    const map=await identityMap();
    const keys=new Map();
    for(const {id,key} of members) {
      researchKey('watch',id);
      if(!keys.has(id))keys.set(id,new Set());
      keys.get(id).add(key);
    }
    const changed=await transaction(['research'],'readwrite',async ({research})=>{
      const all=await value(research.index('kind').getAll('watch'));
      let dirty=false;
      for(const [id,selection] of keys){
        const watch=watchVariants(all,map,id)[0];
        if(!watch?.tracking?.changes.some(c=>!c.read && selection.has(c.key)))continue;
        const changes=watch.tracking.changes.map(c=>selection.has(c.key)?{...c,read:true}:c);
        await value(research.put({...watch,tracking:{...watch.tracking,changes},revision:watch.revision+1,updatedAt:now()}));
        dirty=true;
      }
      return dirty;
    });
    if(changed)notify({kind:'research',recordKind:'watch'});
  }

  async function removeResearch(kind,id,expectedRevision) {
    const map = await identityMap();
    const key = researchKey(kind,id);
    const [type, entityId] = id.split(':');
    const target = kind === 'watch' ? type+':'+currentId(map,type,entityId) : id;
    await transaction(['research'],'readwrite',async ({research}) => {
      const matches = kind === 'watch' ? watchVariants(await value(research.index('kind').getAll(kind)),map,target)
        : [await value(research.get(key))].filter(Boolean);
      if (!matches.length) return;
      checkRevision(matches[0],expectedRevision);
      for (const row of matches) await value(research.delete([kind,row.id]));
    });
    notify({kind:'research',recordKind:kind,id:target});
  }

  async function updateProject(id, patch, expectedRevision, base) {
    if (!object(patch)) throw invalid();
    const map = await identityMap();
    const row = await transaction(['projects'], 'readwrite', async ({projects}) => {
      const previous = await requiredProject(projects, id);
      checkRevision(previous, expectedRevision, base, patch);
      const info = projectInfo({...previous, ...patch, companyId:previous.companyId, companyName:previous.companyName});
      if (projectFields.every(key => previous[key] === info[key])) return previous;
      const time = now();
      const updated = {...previous, ...info, revision:previous.revision+1, updatedAt:time, activityAt:time};
      await value(projects.put(updated));
      return updated;
    });
    notify({kind:'project', projectId:id});
    return currentProject(row,map);
  }

  async function saveView(id, view) {
    const valid = conditions(view);
    return transaction(['projects'], 'readwrite', async ({projects}) => {
      const previous = await requiredProject(projects, id);
      const merged = {...previous.view, ...valid};
      if (same(previous.view, merged)) return previous;
      const updated = {...previous, view:merged, viewUpdatedAt:now()};
      await value(projects.put(updated));
      return updated;
    });
  }

  async function candidateRows(candidates, id, map) {
    const groups = new Map();
    for (const row of await value(candidates.index('project').getAll(id))) {
      const key = row.entityType+':'+currentId(map,row.entityType,row.entityId);
      if (!groups.has(key)) groups.set(key,[]);
      groups.get(key).push(row);
    }
    return [...groups.values()].map(rows=>currentCandidate(rows,map))
      .sort((a,b)=>newest(a,b) || a.name.localeCompare(b.name,'zh-CN'));
  }

  async function listCandidates(id, {includeRemoved = false} = {}) {
    if (!projectId(id)) return [];
    const map = await identityMap();
    return transaction(['candidates'], 'readonly', async ({candidates}) =>
      (await candidateRows(candidates,id,map)).filter(row=>includeRemoved || !row.removedAt));
  }

  async function projectSnapshot(id) {
    const map = await identityMap();
    return transaction(['projects','candidates'], 'readonly', async ({projects,candidates}) => {
      const project = currentProject(await requiredProject(projects,id),map);
      return {project,candidates:await candidateRows(candidates,id,map)};
    });
  }

  const candidateKey = (id, type, entityId) => [id, type, entityId];

  async function writeCandidate(tables, project, info, map) {
    const {projects, candidates} = tables;
    const id = currentId(map,info.entityType,info.entityId);
    const matches = variants(await value(candidates.index('project').getAll(project.id)),map,info.entityType,id);
    if (matches.length) return currentCandidate(matches,map);
    const time = now();
    const row = {projectId:project.id, ...info, revision:1, addedAt:time, updatedAt:time,
      statusUpdatedAt:time, feedbackUpdatedAt:info.feedback ? time : '', removedAt:'', priorEvidence:[], evidenceUpdatedAt:time};
    await value(candidates.add(row));
    await value(projects.put({...project, activityAt:time}));
    return currentCandidate([row],map);
  }

  async function saveCandidate(id, input, expectedRevision) {
    const info = candidateInfo(input);
    const map = await identityMap();
    const row = await transaction(['projects', 'candidates'], 'readwrite', async tables => {
      const project = await requiredProject(tables.projects,id);
      if (expectedRevision != null) checkRevision(project,expectedRevision);
      return writeCandidate(tables,project,info,map);
    });
    notify({kind:'candidate', projectId:id});
    return row;
  }

  async function editCandidate(id, type, entityId, change) {
    if (!entityTypes.has(type) || !publicId(entityId)) throw invalid('候选机构身份无效。');
    const map = await identityMap();
    const canonical = currentId(map,type,entityId);
    const updated = await transaction(['projects', 'candidates'], 'readwrite', async ({projects, candidates}) => {
      const project = await requiredProject(projects,id);
      const matches = variants(await value(candidates.index('project').getAll(id)),map,type,canonical);
      const previous = currentCandidate(matches,map);
      if (!previous) throw fault('missing', '找不到这个项目中的候选。');
      const time = now();
      const patch = change(previous,time);
      if (!patch) return previous;
      const stored = matches.find(row=>row.entityId===canonical);
      const next = {...previous,...patch,updatedAt:time,revision:(stored?.revision || 0)+1};
      if (previous.identityHistory) {
        next.identityVersion = map.version;
        if (Object.hasOwn(patch,'evidence')) next.identityEvidenceEdited = true;
      }
      await value(candidates.put(next));
      await value(projects.put({...project,activityAt:time}));
      return currentCandidate([...matches.filter(row=>row!==stored),next],map);
    });
    notify({kind:'candidate',projectId:id});
    return updated;
  }

  function revisedEvidence(previous, nextEvidence, nextFunds, time) {
    return {
      evidence:nextEvidence, funds:nextFunds, evidenceUpdatedAt:time,
      priorEvidence:[...previous.priorEvidence, {
        evidence:previous.evidence, funds:previous.funds, observedAt:previous.evidenceUpdatedAt || previous.addedAt,
      }],
    };
  }

  function updateCandidate(id, type, entityId, patch, expectedRevision, base) {
    if (!object(patch)) return Promise.reject(invalid());
    return editCandidate(id, type, entityId, (previous, time) => {
      if (previous.removedAt) throw fault('removed','候选已移出。草稿仍可复制，恢复候选后可保存。');
      checkRevision(previous, expectedRevision, base, patch);
      const changed = {};
      for (const field of feedbackFields) {
        if (!Object.hasOwn(patch, field)) continue;
        const next = text(patch[field]);
        if (field === 'status' && !statuses.includes(next)) throw invalid('候选状态无效。');
        if (previous[field] !== next) changed[field] = next;
      }
      if (Object.hasOwn(changed, 'status')) changed.statusUpdatedAt = time;
      if (Object.hasOwn(changed, 'feedback')) changed.feedbackUpdatedAt = time;
      if (Object.hasOwn(changed, 'nextAction')) changed.nextActionUpdatedAt = time;
      const nextEvidence = Object.hasOwn(patch, 'evidence') ? evidence(patch.evidence) : previous.evidence;
      const nextFunds = Object.hasOwn(patch, 'funds') ? funds(patch.funds) : previous.funds;
      if (!same(previous.evidence, nextEvidence) || !same(previous.funds, nextFunds)) {
        Object.assign(changed, revisedEvidence(previous, nextEvidence, nextFunds, time));
      }
      return Object.keys(changed).length ? changed : null;
    });
  }

  const removeCandidate = (id, type, entityId) => editCandidate(id, type, entityId,
    (row, time) => row.removedAt ? null : {removedAt:time});
  const restoreCandidate = (id, type, entityId) => editCandidate(id, type, entityId,
    row => row.removedAt ? {removedAt:''} : null);

  async function pendingKey(record, name, rawHref) {
    if (record) return 'legacy:'+record.kind+':'+record.id;
    const bytes = new TextEncoder().encode(JSON.stringify([name, rawHref]));
    const hash = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
    return 'legacy:raw:'+Array.from(hash, byte => byte.toString(16).padStart(2,'0')).join('');
  }

  async function captureLegacy() {
    let incoming;
    try { incoming = JSON.parse(sessionStorage.getItem('guanshi-shortlist') || '[]'); }
    catch { throw fault('storage', '读取旧清单失败。当前设备上的原记录仍可恢复。'); }
    if (!Array.isArray(incoming)) throw invalid('旧清单的内容格式无效。');
    const rows = await Promise.all(incoming.filter(object).map(async item => {
      const rawHref = text(item.href);
      const name = text(item.name) || rawHref || '未命名旧记录';
      const record = publishedRecord(rawHref);
      return {key:await pendingKey(record, name, rawHref), name, rawHref, reason:text(item.reason),
        href:record?.href || '', entityType:record?.kind || '', entityId:record?.id || '',
        capturedAt:now(), assignedAt:'', projectId:''};
    }));
    if (!rows.length) return {added:0};
    const added = await transaction(['pending'], 'readwrite', async ({pending}) => {
      let count = 0;
      for (const row of rows) {
        if (await value(pending.get(row.key))) continue;
        await value(pending.add(row));
        count++;
      }
      return count;
    });
    if (added) notify({kind:'pending'});
    return {added};
  }

  const listPending = () => transaction(['pending'], 'readonly', async ({pending}) =>
    (await value(pending.getAll())).filter(row => !row.assignedAt));

  async function assignPending(id, key, input) {
    const map = await identityMap();
    const info = candidateInfo(input);
    const result = await transaction(['projects', 'candidates', 'pending'], 'readwrite', async tables => {
      const project = await requiredProject(tables.projects, id);
      const previous = await value(tables.pending.get(key));
      if (!previous || previous.assignedAt) throw fault('conflict', '这条旧记录已处理。请刷新后核对。');
      if (previous.entityType === 'company' || previous.entityType === 'company-research') {
        throw invalid('公司旧收藏保留在待归属记录中。请选择已识别的投资机构加入。');
      }
      let row = await writeCandidate(tables, project, {
        ...info, systemReason:info.systemReason || previous.reason,
      },map);
      const missingFunds = info.funds.filter(fund => !row.funds.some(saved => saved.id === fund.id));
      const time = now();
      if (row.removedAt || missingFunds.length) {
        const extra = missingFunds.length ? revisedEvidence(row, row.evidence, [...row.funds, ...missingFunds], time) : {};
        const key = candidateKey(id,row.entityType,row.entityId);
        const stored = await value(tables.candidates.get(key));
        row = {...row, ...extra, removedAt:'', revision:(stored?.revision || 0)+1, updatedAt:time};
        await value(tables.candidates.put(row));
        const matches = variants(await value(tables.candidates.index('project').getAll(id)),map,row.entityType,row.entityId);
        row = currentCandidate(matches,map);
        await value(tables.projects.put({...project, activityAt:time}));
      }
      await value(tables.pending.put({...previous, projectId:id, assignedAt:time}));
      return row;
    });
    notify({kind:'pending', projectId:id});
    return result;
  }

  const taskStatuses=new Set(['待验证','已处理','暂缓']);
  function taskOwner(owner) {
    if (!owner || !['judgment','project','candidate'].includes(owner.type) || !projectId(owner.id)) throw invalid('任务归属无效。');
    if (owner.type==='candidate' && (!entityTypes.has(owner.entityType) || !publicId(owner.entityId))) throw invalid('候选任务归属无效。');
    return {type:owner.type,id:owner.id,...(owner.type==='candidate' ? {entityType:owner.entityType,entityId:owner.entityId} : {})};
  }
  function taskOwnerKey(owner,map) {
    return owner.type+':'+owner.id+(owner.type==='candidate' ?
      ':'+owner.entityType+':'+currentId(map,owner.entityType,owner.entityId) : '');
  }
  function taskDate(value) {
    if (!value) return '';
    if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || !date(value).startsWith(value)) throw invalid('复核日期无效。');
    return value;
  }
  async function listTasks(selected) {
    const map=await identityMap();
    const ownerKey=selected ? taskOwnerKey(taskOwner(selected),map) : null;
    return transaction(['projects','candidates','research'],'readwrite',async ({projects,candidates,research})=>{
      const rows=await value(research.index('kind').getAll('task'));
      const byOwner=new Set(rows.filter(row=>row.legacy).map(row=>taskOwnerKey(row.owner,map)));
      const add=async (owner,parent) => {
        const key=taskOwnerKey(owner,map);
        if (!parent.nextAction?.trim() || byOwner.has(key) || (ownerKey && ownerKey!==key)) return;
        const createdAt=parent.nextActionUpdatedAt || parent.createdAt || parent.addedAt;
        const row={kind:'task',id:'legacy:'+key,owner,legacy:true,content:parent.nextAction,
          status:'待验证',due:'',result:'',history:[],createdAt,updatedAt:createdAt,completedAt:'',revision:1};
        await value(research.add(row));
        rows.push(row);
        byOwner.add(key);
      };
      if (!selected || selected.type==='judgment') {
        const parents=selected ? [await value(research.get(['judgment',selected.id]))].filter(Boolean) :
          await value(research.index('kind').getAll('judgment'));
        for (const parent of parents) await add({type:'judgment',id:parent.id},parent);
      }
      if (!selected || selected.type==='candidate') {
        const parents=selected ? [await requiredProject(projects,selected.id)] : await value(projects.getAll());
        for (const parent of parents) for (const item of await candidateRows(candidates,parent.id,map)) {
          if (!item.removedAt && item.nextActionUpdatedAt) {
            await add({type:'candidate',id:parent.id,entityType:item.entityType,entityId:item.entityId},item);
          }
        }
      }
      return rows.filter(row=>!ownerKey || taskOwnerKey(row.owner,map)===ownerKey).map(row=>{
        if (row.owner.type!=='candidate') return row;
        const owner={...row.owner,entityId:currentId(map,row.owner.entityType,row.owner.entityId)};
        return {...row,owner};
      });
    });
  }

  async function createTask(owner,content,due='') {
    owner=taskOwner(owner);
    content=text(content).trim();
    if (!content || content.length>2000) throw invalid('请填写 2,000 字以内的任务内容。');
    const target=owner.type==='judgment' ? await getResearch('judgment',owner.id) : await getProject(owner.id);
    if (!target) throw fault('missing','任务所属记录不存在。');
    if (owner.type==='candidate' && !(await listCandidates(owner.id)).some(row=>row.entityType===owner.entityType && row.entityId===owner.entityId)) {
      throw fault('missing','候选已移出，恢复后可创建任务。');
    }
    return saveResearch('task',{id:crypto.randomUUID(),owner,content,due:taskDate(due),status:'待验证',result:'',history:[],completedAt:''});
  }
  async function transitionTask(id,status,{due='',result='',revision:expected}={}) {
    const previous=await getResearch('task',id);
    if (!previous || !taskStatuses.has(status)) throw invalid('任务或状态无效。');
    checkRevision(previous,expected);
    result=text(result).trim();
    if (result.length>4000) throw invalid('处理结果应在 4,000 字以内。');
    if (status==='已处理' && !result) throw invalid('请填写处理结果。');
    due=taskDate(due);
    const at=now();
    return saveResearch('task',{...previous,status,due,result:status==='已处理' ? result : '',
      completedAt:status==='已处理' ? at : '',
      history:[...(previous.history||[]),{at,status,due,result}]},expected);
  }

  async function exportBackup({includePrivate = true} = {}) {
    const {version:identityVersion} = await identityMap();
    return transaction(['projects', 'candidates', 'pending', 'research'], 'readonly', async ({projects, candidates, pending, research}) => {
      const [allProjects, allCandidates, pendingRecords, researchRecords] = await Promise.all([
        value(projects.getAll()), value(candidates.getAll()), value(pending.getAll()), includePrivate ? value(research.getAll()) : [],
      ]);
      return {format, version:1, identityVersion, exportedAt:now(), includesPrivate:includePrivate,
        projects:includePrivate ? allProjects : allProjects.map(row => ({...row, notes:''})),
        candidates:includePrivate ? allCandidates : allCandidates.map(({identityHistory, ...row}) => ({...row, feedback:''})),
        pending:pendingRecords, research:researchRecords};
    });
  }

  const revision = value => {
    if (!Number.isSafeInteger(value) || value < 1) throw invalid('版本编号无效。');
    return value;
  };

  function decodeBackup(input) {
    let backup = input;
    if (typeof input === 'string') {
      try { backup = JSON.parse(input.replace(/^\uFEFF/, '')); }
      catch { throw invalid('请导入观势项目的 JSON 备份。'); }
    }
    if (!object(backup) || backup.format !== format || backup.version !== 1 ||
        !Array.isArray(backup.projects) || !Array.isArray(backup.candidates) || !Array.isArray(backup.pending)) {
      throw invalid('请导入受支持的观势项目 JSON 备份。');
    }
    const projectKeys = new Set();
    const candidateKeys = new Set();
    const pendingKeys = new Set();
    const projects = backup.projects.map(row => {
      if (!object(row) || !projectId(row.id) || projectKeys.has(row.id)) throw invalid('项目编号无效或重复。');
      projectKeys.add(row.id);
      return {id:row.id, ...projectInfo(row), revision:revision(row.revision),
        createdAt:date(row.createdAt), updatedAt:date(row.updatedAt), activityAt:date(row.activityAt || row.updatedAt),
        view:conditions(row.view ?? {}), viewUpdatedAt:row.viewUpdatedAt ? date(row.viewUpdatedAt) : ''};
    });
    const candidates = backup.candidates.map(row => {
      if (!object(row) || !projectKeys.has(row.projectId)) throw invalid('候选缺少所属项目。');
      const info = candidateInfo(row);
      const key = candidateKey(row.projectId, info.entityType, info.entityId).join('|');
      if (candidateKeys.has(key)) throw invalid('备份中存在重复的候选身份。');
      candidateKeys.add(key);
      if (row.priorEvidence != null && !Array.isArray(row.priorEvidence)) throw invalid('原始案例快照格式无效。');
      return {projectId:row.projectId, ...info, revision:revision(row.revision),
        addedAt:date(row.addedAt), updatedAt:date(row.updatedAt),
        statusUpdatedAt:date(row.statusUpdatedAt || row.updatedAt), feedbackUpdatedAt:row.feedbackUpdatedAt ? date(row.feedbackUpdatedAt) : '',
        ...(row.nextActionUpdatedAt ? {nextActionUpdatedAt:date(row.nextActionUpdatedAt)} : {}),
        removedAt:row.removedAt ? date(row.removedAt) : '', evidenceUpdatedAt:date(row.evidenceUpdatedAt || row.addedAt),
        ...(Number.isInteger(row.identityVersion) ? {identityVersion:row.identityVersion} : {}),
        ...(row.identityEvidenceEdited === true ? {identityEvidenceEdited:true} : {}),
        ...(Array.isArray(row.identityHistory) ? {identityHistory:row.identityHistory.map(item=>data(item))} : {}),
        priorEvidence:(row.priorEvidence ?? []).map(item => {
          if (!object(item)) throw invalid('原始案例快照格式无效。');
          return {evidence:evidence(item.evidence), funds:funds(item.funds), observedAt:date(item.observedAt)};
        })};
    });
    const pending = backup.pending.map(row => {
      if (!object(row) || !/^legacy:(?:(?:company|company-research|institution|deal):[a-f\d]{24}|raw:[a-f\d]{64})$/.test(row.key)
          || pendingKeys.has(row.key) || (row.assignedAt && !projectKeys.has(row.projectId))) {
        throw invalid('旧清单的归属或编号无效。');
      }
      pendingKeys.add(row.key);
      const record = publishedRecord(text(row.href));
      const matches = record ? row.key === 'legacy:'+record.kind+':'+record.id : row.key.startsWith('legacy:raw:');
      if (!matches) throw invalid('旧清单的链接与编号不一致。');
      return {key:row.key, name:text(row.name), rawHref:text(row.rawHref), reason:text(row.reason),
        href:record?.href || '', entityType:record?.kind || '', entityId:record?.id || '',
        capturedAt:date(row.capturedAt), assignedAt:row.assignedAt ? date(row.assignedAt) : '',
        projectId:row.assignedAt ? row.projectId : ''};
    });
    if (backup.research != null && !Array.isArray(backup.research)) throw invalid('研究备份格式无效。');
    const researchKeys = new Set();
    const research = (backup.research ?? []).map(row => {
      const info = researchInfo(row?.kind,row);
      if (info.kind==='task') {
        info.owner=taskOwner(info.owner);
        info.due=taskDate(info.due);
        if (!taskStatuses.has(info.status) || !text(info.content).trim() || !Array.isArray(info.history)) throw invalid('任务备份无效。');
      }
      const key = researchKey(info.kind,info.id).join('|');
      if (researchKeys.has(key)) throw invalid('研究备份中存在重复编号。');
      researchKeys.add(key);
      return {...info, revision:revision(row.revision), createdAt:date(row.createdAt), updatedAt:date(row.updatedAt)};
    });
    return {projects, candidates, pending, research};
  }

  async function importBackup(input, {asCopy = false} = {}) {
    const backup = decodeBackup(input);
    const map = await identityMap();
    const result = {projects:0, candidates:0, pending:0, research:0, conflicts:0};
    const ids = new Map();
    if (asCopy) {
      for (const project of backup.projects) {
        const id = crypto.randomUUID();
        ids.set(project.id, id);
        project.id = id;
        project.title += '（恢复副本）';
        project.activityAt = now();
      }
      for (const row of backup.candidates) row.projectId = ids.get(row.projectId);
      for (const row of backup.pending) if (row.projectId) row.projectId = ids.get(row.projectId);
      const comparisonIds = new Map(), judgmentIds = new Map();
      for (const row of backup.research) {
        if (row.kind === 'comparison') comparisonIds.set(row.id,crypto.randomUUID());
        if (row.kind === 'judgment') judgmentIds.set(row.id,crypto.randomUUID());
      }
      for (const row of backup.research) {
        if (row.kind === 'comparison') row.id = comparisonIds.get(row.id);
        if (row.kind === 'judgment') row.id = judgmentIds.get(row.id);
        if (row.kind === 'task') {
          const id=(row.owner.type==='judgment'?judgmentIds:ids).get(row.owner.id);
          if (id) {
            row.owner={...row.owner,id};
            row.id=row.legacy ? 'legacy:'+taskOwnerKey(row.owner,map) : crypto.randomUUID();
          }
        }
        if (row.projectId && ids.has(row.projectId)) row.projectId = ids.get(row.projectId);
        if (Array.isArray(row.targets)) row.targets = row.targets.map(target => {
          const id = target?.type === 'project' ? ids.get(target.id) :
            target?.type === 'comparison' ? comparisonIds.get(target.id) : '';
          return id ? {...target,id,href:''} : target;
        });
      }
    }
    await transaction(['projects', 'candidates', 'pending', 'research'], 'readwrite', async tables => {
      const companyConflicts = new Set();
      for (const name of Object.keys(backup)) {
        for (const row of backup[name]) {
          if (companyConflicts.has(row.projectId)) continue;
          const key = name === 'projects' ? row.id :
            name === 'candidates' ? candidateKey(row.projectId, row.entityType, row.entityId) :
              name === 'research' ? researchKey(row.kind,row.id) : row.key;
          const current = await value(tables[name].get(key));
          if (name === 'projects' && current && currentProject(current,map).companyId !== currentProject(row,map).companyId) {
            companyConflicts.add(row.id);
          }
          if (!current) {
            await value(tables[name].add(row));
            result[name]++;
          } else if (!same(current, row)) {
            // Assigned legacy tombstones win over unaffiliated copies of the same entry.
            if (name === 'pending' && !current.assignedAt && row.assignedAt) {
              await value(tables.pending.put(row));
            } else if (name !== 'pending' || Boolean(current.assignedAt) !== Boolean(row.assignedAt)) {
              result.conflicts++;
            }
          }
        }
      }
    });
    notify({kind:'import'});
    return result;
  }

  function exportedRows(project, candidates, {includePrivate = false} = {}) {
    const header = ['项目', '公司', '目标轮次', '机构', '机构链接', '候选类型', '关联基金', '基金依据', '系统依据', '用户理由',
      '案例', '来源日期', '来源链接', '待核实', '状态', '下一步', '加入时间', '最近更新'];
    if (includePrivate) header.push('私有反馈');
    const href = value => value ? new URL(value, location.href).href : '';
    const rows = candidates.filter(c => !c.removedAt).map(c => {
      const row = [
        project.title, project.companyName, project.stage, c.name, href(c.href),
        c.entityType === 'fund' ? '基金' : '机构',
        c.funds.map(fund => fund.name).join('\n'), unique(c.funds.map(fund => fund.source).filter(Boolean)).join('\n'),
        c.systemReason, c.userReason,
        c.evidence.map(item => item.title).join('\n'), unique(c.evidence.map(item => item.date)).join('\n'),
        unique(c.evidence.flatMap(item => item.sources.length ? item.sources : [href(item.href)]).filter(Boolean)).join('\n'),
        c.concerns, c.status, c.nextAction, c.addedAt, c.updatedAt,
      ];
      if (includePrivate) row.push(c.feedback);
      return row;
    });
    return [header, ...rows];
  }

  function delimited(rows, delimiter) {
    return rows.map(row => row.map(value => {
      const cell = String(value ?? '');
      // Quoting preserves line breaks. Leading spreadsheet formulas need an explicit text marker.
      const safe = /^(?:\s*[=+@-]|[\t\r\n])/.test(cell) ? "'"+cell : cell;
      return '"'+safe.replaceAll('"', '""')+'"';
    }).join(delimiter)).join('\r\n');
  }

  return Object.freeze({
    statuses, subscribe, loadCompanyNames, companyName:id=>displayNames.get(id), resolveIdentity, listProjects, getProject, createProject, updateProject, saveView,
    listResearch, getResearch, saveResearch, removeResearch, markWatchChangesRead, listTasks, createTask, transitionTask,
    listCandidates, projectSnapshot, saveCandidate, updateCandidate, removeCandidate, restoreCandidate,
    captureLegacy, listPending, assignPending, exportBackup, importBackup,
    csv:(project, candidates, options) => '\uFEFF'+delimited(exportedRows(project, candidates, options), ','),
    clipboard:(project, candidates, options) => delimited(exportedRows(project, candidates, options), '\t'),
  });
})();
