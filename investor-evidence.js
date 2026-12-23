/* Public evidence is fetched once per view. Personal relations are calculated in this tab. */
const investorEvidence = (() => {
  const routePattern = /^(company|institution|deal)\.html\?id=[a-f0-9]{24}$/;
  const localDate = new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai',dateStyle:'short'});
  const localTime = new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium'});
  let request;

  function el(tag, value, className) {
    const node = document.createElement(tag);
    node.textContent = value ?? '';
    if (className) node.className = className;
    return node;
  }

  function publicUrl(url) {
    if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) return '';
    try {
      const valid = new URL(url);
      return valid.username || valid.password ? '' : valid.href;
    } catch {
      return '';
    }
  }

  function link(label, href) {
    const node = el('a', label);
    node.href = href;
    node.referrerPolicy = 'no-referrer';
    return node;
  }

  async function loadPublic() {
    request ??= fetch('records/investor-evidence.json')
      .then(async response => {
        if (response.status === 404) return {status:'unavailable', coverage:null, items:[]};
        if (!response.ok) throw new Error('public evidence fetch');
        const data = await response.json();
        if (data.version !== 1 || !data.coverage || !Array.isArray(data.items)) {
          throw new Error('public evidence format');
        }
        if (!data.coverage.through && !data.coverage.historicalBatchThrough && !data.items.length) {
          return {status:'unavailable', coverage:data.coverage, items:[]};
        }
        return {status:data.items.length ? 'ready' : 'empty', coverage:data.coverage, items:data.items};
      })
      .catch(() => {
        request = undefined;
        return {status:'error', coverage:null, items:[]};
      });
    return request;
  }

  function values(collection) {
    if (collection instanceof Map) return [...collection.values()].flat();
    return Array.isArray(collection) ? collection.flat() : Object.values(collection || {}).flat();
  }

  function loadRelations({watches, projects, candidates, judgments, comparisons}) {
    const targets = new Map();
    const byProject = new Map(values(projects).map(project => [project.id, project]));
    const byComparison = new Map(values(comparisons).map(comparison => [comparison.id, comparison]));
    const byCandidates = new Map();

    function add(type, id, reason) {
      if (!id || !['company','institution','fund','sector'].includes(type)) return;
      const key = (type === 'fund' ? 'institution' : type) + ':' + id;
      if (!targets.has(key)) targets.set(key, []);
      const found = targets.get(key);
      if (!found.includes(reason)) found.push(reason);
    }

    function companyIds(comparison) {
      return values(comparison?.companyIds || comparison?.companies).map(entry =>
        typeof entry === 'string' ? entry : entry.id || entry.companyId);
    }

    function addTarget(target, reason) {
      if (!target) return;
      if (target.type === 'comparison') {
        companyIds(byComparison.get(target.id)).forEach(id => add('company', id, reason));
      } else if (target.type === 'project') {
        add('company', byProject.get(target.id)?.companyId, reason);
        for (const item of byCandidates.get(target.id) || []) {
          add(item.entityType, item.entityId, reason);
          for (const fund of item.funds || []) add('institution', fund.id, reason);
        }
      } else {
        add(target.type, target.id, reason);
      }
    }

    for (const item of values(candidates)) {
      if (item.removedAt) continue;
      if (!byCandidates.has(item.projectId)) byCandidates.set(item.projectId, []);
      byCandidates.get(item.projectId).push(item);
      const project = byProject.get(item.projectId);
      const reason = project?.title ? '项目「'+project.title+'」清单中的机构' : '项目清单中的机构';
      add(item.entityType, item.entityId, reason);
      for (const fund of item.funds || []) add('institution', fund.id, reason);
    }
    for (const watch of values(watches)) {
      const target = watch.target || watch;
      const label = {company:'公司', institution:'机构', fund:'基金', sector:'赛道'}[target.type] || '对象';
      addTarget(target, '你关注的'+label+(target.name ? '「'+target.name+'」' : ''));
    }
    for (const project of byProject.values()) {
      add('company', project.companyId, project.title ? '项目「'+project.title+'」的公司' : '项目中的公司');
    }
    for (const judgment of values(judgments)) {
      for (const target of judgment.targets || []) {
        addTarget(target, judgment.title ? '关联研究问题「'+judgment.title+'」' : '关联已保存的研究问题');
      }
    }
    for (const comparison of byComparison.values()) {
      for (const id of companyIds(comparison)) {
        const name = comparison.name || comparison.title;
        add('company', id, name ? '比较「'+name+'」中的公司' : '已保存比较中的公司');
      }
    }
    return targets;
  }

  const changeCache=new Map();
  function indexFile(name) {
    if (!changeCache.has(name)) changeCache.set(name,fetch('records/'+name+'.json').then(async response=>{
      if (response.status===404 && name==='investor-changes') return null;
      if (!response.ok) throw Error('变更索引读取失败');
      return response.json();
    }).catch(error=>{changeCache.delete(name);throw error;}));
    return changeCache.get(name);
  }

  function shardFor(key,count) {
    let hash=2166136261;
    for (const char of key) hash=Math.imul(hash ^ char.codePointAt(0),16777619)>>>0;
    return hash % count;
  }
  async function recordsFor(keys) {
    const index=await indexFile('investor-changes');
    if (!index) return null;
    if (index.version!==1 || !index.coverage || !Number.isInteger(index.shards) || index.shards<1) throw Error('变更索引格式无效');
    const byShard=new Map();
    for (const key of keys) {
      const shard=shardFor(key,index.shards);
      if (!byShard.has(shard)) byShard.set(shard,[]);
      byShard.get(shard).push(key);
    }
    const matches=new Map();
    for (const group of await Promise.all([...byShard].map(async ([shard,keys])=>{
      const file=await indexFile('investor-changes-'+shard);
      return keys.map(key=>[key,(file.index[key] || []).map(id=>file.signals[id])]);
    }))) for (const [key,rows] of group) matches.set(key,rows);
    return {index,matches};
  }
  async function loadRelated(input = {}) {
    try {
      const targets=loadRelations(input);
      if (!targets.size) return {status:'unscoped',items:[]};
      const resolve=typeof faStore==='undefined' ? (_,id)=>id : faStore.resolveIdentity;
      const canonical=new Map();
      for (const [key,reasons] of targets) {
        const [type,id]=key.split(':');
        const clean=type+':'+(type==='sector' ? id : await resolve(type,id));
        canonical.set(clean,[...new Set([...(canonical.get(clean)||[]),...reasons])]);
      }
      const result=await recordsFor(canonical.keys());
      if (!result) return {status:'unavailable',items:[]};
      const signals=new Map();
      for (const [key,rows] of result.matches) for (const item of rows) {
        const reasons=[...new Set([...(signals.get(item.signalId)?.reasons||[]),...canonical.get(key)])];
        signals.set(item.signalId,{...item,reason:reasons[0],reasons});
      }
      const items=[...signals.values()].sort((a,b)=>b.changeDate.localeCompare(a.changeDate) ||
        (b.observedAt||'').localeCompare(a.observedAt||'') || a.signalId.localeCompare(b.signalId));
      return {status:items.length ? 'ready' : 'empty',coverage:result.index.coverage,items};
    } catch {return {status:'error',items:[]};}
  }
  async function getChange(id) {
    const key='signal:'+id;
    return (await recordsFor([key]))?.matches.get(key)?.[0] || (await loadPublic()).items.find(item=>item.signalId===id);
  }
  const detailUrl = item => routePattern.test(item?.href) ? item.href : '';
  // Resolve old local citations at display time. Never overwrite a saved snapshot.
  function resolveCitation(anchor, href) {
    const legacy = /^changes\.html\?signal=([a-f0-9]{24})$/.exec(href);
    if (!legacy) return;
    anchor.removeAttribute('href');
    anchor.title = '正在查找原融资档案';
    getChange(legacy[1]).catch(() => null).then(item => {
      const destination = detailUrl(item);
      if (destination) {
        anchor.href = destination;
        anchor.removeAttribute('title');
      } else {
        anchor.title = '暂时无法匹配原融资档案';
      }
    });
  }
  function differenceText(item) {
    return (item.differences || []).map(({field,before,after})=>field+' '+(before || '未列明')+' → '+(after || '未列明')).join('；');
  }

  function coverageText(coverage) {
    if (!coverage) return '';
    const bounds = [
      ['投中网存档截至', coverage.ledgerThrough],
      ['Dots 已纳入扫描截至', coverage.dotsThrough],
      ['审核批次截至', coverage.historicalBatchThrough],
      ['快照', coverage.snapshotDay || asDay(coverage.snapshotAt)],
    ].filter(([,value]) => value).map(([label,value]) => label+' '+value);
    return bounds.join(' · ');
  }

  function asDay(value) {
    if (typeof value !== 'string' || !value.includes('T')) return value || '';
    const date = new Date(value);
    return Number.isFinite(+date) ? localDate.format(date) : '';
  }

  function statusText(status, hasRelation = false) {
    if (status === 'error') return '证据变动暂时读取失败。请重试。';
    if (status === 'unavailable') return '当前快照尚未提供证据变动资料。';
    if (status === 'empty' && hasRelation) return '已读取当前公开证据范围，暂未发现与这些对象匹配的变化。';
    if (status === 'empty') return '已读取当前公开证据范围，暂未发现可展示的变化。';
    return '';
  }

  function timing(item, savedAt) {
    const saved = Date.parse(savedAt);
    if (!Number.isFinite(saved)) return 'new';
    const observed = Date.parse(item.observedAt);
    if (Number.isFinite(observed)) return observed > saved ? 'new' : 'earlier';
    const day = asDay(savedAt);
    if (item.changeDate === day) return 'same-day';
    return item.changeDate > day ? 'new' : 'earlier';
  }

  function fourDates(item) {
    const card = el('dl', '', 'investor-evidence-dates');
    const recorded = item.firstSeenAt?.includes('T') ? new Date(item.firstSeenAt) : null;
    const verifiedAt = recorded && Number.isFinite(+recorded) ? localTime.format(recorded)+' 北京时间' : item.firstSeenAt;
    const fields = [
      ['事件日期', item.eventDate], ['披露日期', item.disclosureDate],
      ['首次入库（有回执）', verifiedAt], ['更正生效日期', asDay(item.correctedAt)],
    ];
    if (item.dateKind) fields.push(['融资档案日期口径', item.dateKind]);
    if (item.kind === 'historical' && item.changeDate) fields.push(['审核批次日期', item.changeDate]);
    const observed = Date.parse(item.observedAt);
    if (Number.isFinite(observed)) fields.push(['档案观察时间', localTime.format(observed)+' 北京时间']);
    else if (item.changeDate && !['disclosure','historical'].includes(item.kind)) fields.push(['档案观察日期', item.changeDate]);
    for (const [label, value] of fields) {
      const row = el('div');
      row.append(el('dt', label), el('dd', value || '未知'));
      card.append(row);
    }
    return card;
  }

  function renderItem(item, {addEvidence, showImpact = true} = {}) {
    const article = el('article', '', 'investor-evidence-row');
    const bar = el('div', '', 'investor-evidence-actions');
    const heading = el('h3', item.title);
    if (routePattern.test(item.href)) bar.append(link('融资档案', item.href));
    if (addEvidence) {
      const add = el('button', '引用证据');
      add.type = 'button';
      add.addEventListener('click', () => addEvidence(item));
      bar.append(add);
    }
    const top = el('div', '', 'investor-evidence-heading');
    top.append(heading, bar);
    article.append(top);
    if (item.differences?.length) article.append(el('p',differenceText(item),'investor-evidence-diff'));
    if (item.reason) article.append(el('p', item.reason, 'investor-evidence-muted'));
    if (showImpact) article.append(el('p', item.impact));
    const sources = (item.sources || []).filter(source => publicUrl(source.url));
    const visibleSource = sources[0];
    if (visibleSource) {
      article.append(sourceLink(visibleSource));
    }
    const details = el('details', '', 'investor-evidence-detail');
    details.append(el('summary', '日期、出处与核对内容'), fourDates(item));
    if (sources.length > 1) {
      const entries = el('ul', '', 'investor-source-list');
      for (const source of sources.slice(1)) {
        const listItem = el('li');
        listItem.append(sourceLink(source));
        entries.append(listItem);
      }
      details.append(entries);
    }
    if (item.differences?.length) {
      const changes = el('dl', '', 'investor-evidence-dates');
      for (const difference of item.differences) {
        const row = el('div');
        row.append(el('dt', difference.field),
          el('dd', (difference.before || '未列明')+' → '+(difference.after || '未列明')));
        changes.append(row);
      }
      details.append(changes);
    }
    details.append(el('p', item.nextAction));
    article.append(details);
    return article;
  }

  function sourceLink(source) {
    const url = publicUrl(source.url);
    const domain = new URL(url).hostname.replace(/^www\./, '');
    return link([source.relation, domain, source.publishedOn || '发布日期未知'].filter(Boolean).join(' · '), url);
  }

  return {loadPublic, loadRelated, coverageText, statusText, renderItem, resolveCitation, asDay, timing, hasRelations:input=>loadRelations(input).size>0, detailUrl, differenceText, getChange};
})();
