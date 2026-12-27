// The complete event list lives in search.html. Keep this preview public and bounded.
(() => {
  const host = document.getElementById('flow-latest');
  if (!host) return;
  const element = (tag,text) => Object.assign(document.createElement(tag),{textContent:text||''});
  const link = (text,href) => Object.assign(element('a',text),{href});
  const format = new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'});
  const today = format.format(new Date());
  const title=document.querySelector('main>.hero');
  const edition=document.getElementById('brief-leads')?.dataset.edition;
  const label=edition ? (edition===today?'':'上次更新 ')+edition.slice(5).replace('-',' 月 ')+' 日':'按披露日期整理';
  if(title){const date=element('time',label);date.className='desk-day';date.hidden=document.getElementById('investor-workbench')?.classList.contains('show-watches');title.append(date);}

  function legacy(){
    if(!['#funding-edition','#edition-deals','#edition-research'].includes(location.hash))return;
    const days=new URLSearchParams(location.search).get('range')==='30'?30:7;
    location.replace(location.hash==='#edition-research'?'reports.html#archive':'search.html?days='+days);
  }
  legacy();window.addEventListener('hashchange',legacy);
  function matches(first){
    const rendered=[...host.querySelectorAll(':scope > div')];
    return rendered.length&&rendered.length===first.length&&rendered.every((div,i)=>{
      const row=first[i],links=div.querySelectorAll('a');
      return links[0]?.getAttribute('href')===row.objectHref&&links[0].textContent===row.title&&
        links[1]?.getAttribute('href')===row.href&&links[1].textContent===([row.stage,row.amount].filter(Boolean).join(' · ')||'事件详情')&&div.querySelector('time')?.dateTime===row.day;
    });
  }
  async function preview(){
    try {
      const read=async key=>{
        const response=await fetch('records/'+key+'.json');
        if(!response.ok)throw Error();
        return response.json();
      };
      const manifest=await read('today');
      const start=new Date(Date.parse(manifest.through)-6*86400000).toISOString().slice(0,10);
      const days=manifest.days.filter(d=>d>=start&&d<=manifest.through).sort().reverse();
      const week=await Promise.all(days.map(d=>manifest.week?.[d]||read('today-'+d)));
      const rows=week.flatMap((items,i)=>items.filter(r=>r.kind==='融资').map(r=>({...r,day:days[i]})));
      const stamp=document.getElementById('funding-through');
      const first=rows.slice(0,3);
      if(stamp){stamp.dateTime=manifest.through;stamp.textContent='截至 '+manifest.through;}
      host.dataset.empty=String(!rows.length);
      if(matches(first)){window.investorBrief?.edition(rows);return;}
      host.replaceChildren();
      for(const row of first){
        const item=element('div'), name=link('',row.objectHref), terms=element('small');
        name.append(element('strong',row.title));
        terms.append(link([row.stage,row.amount].filter(Boolean).join(' · ')||'事件详情',row.href));
        const time=element('time',row.day.slice(5).replace('-','.'));time.dateTime=row.day;
        item.append(name,terms,time);
        host.append(item);
      }
      host.dataset.empty=String(!rows.length);
      if(!rows.length)host.append(element('p','近 7 天暂无已收录的融资披露。'));
      window.investorBrief?.edition(rows);
    }catch{
      const retry=element('button','重新读取');
      retry.onclick=preview;
      host.querySelector('[role=status]')?.remove();
      const message=element('p',host.querySelector('a')?'更新失败，保留本版披露。':'最新融资暂时无法读取。');
      message.setAttribute('role','status');message.append(retry);host.append(message);
    }
  }
  const week=window.guanshiWeek;
  if(week&&week.through===document.getElementById('funding-through')?.dateTime&&
      matches(week.first)){
    host.dataset.empty=String(!week.rows.length);
    window.investorBrief?.edition(week.rows);
  }else preview();
  function startTracking(){
    if(!window.watchWork)return;
    const tracking=document.getElementById('today-tracking');
    const update=()=>watchWork.panel(tracking,{
      manage:document.getElementById("watch-manage"),groupEdits:true,foldObjects:true,hideEmpty:true,
      onDisplay:state=>window.investorBrief?.changes(state),
    }).catch(()=>{
      const retry=element('button','重新读取');retry.onclick=update;
      tracking.replaceChildren(element('p','关注记录暂时无法读取。'),retry);
    });
    update();
    let refreshTimer;
    faStore.subscribe(change=>{
      if(change.trackingOnly || (!['watch','judgment'].includes(change.recordKind) && change.kind!=='import'))return;
      clearTimeout(refreshTimer);refreshTimer=setTimeout(update,200);
    });
    window.addEventListener('pageshow',event=>{if(event.persisted)update();});
  }
  if(document.readyState==='complete')startTracking();
  else document.addEventListener('DOMContentLoaded',startTracking,{once:true});
})();

// Personal, opt-in reading only. The public artifact contains no feed data.
// The browser's HTTP cache handles freshness and ETag revalidation for each URL.
(() => {
  const $ = id => document.getElementById('ai-' + id);
  const panel = $('news');
  if (!panel) return;
  // Keep the reading column aligned with the adjacent feed.
  const column = document.querySelector('.brief-column');
  const funding = document.getElementById('flow-funding');
  if (column && funding) {
    new ResizeObserver(([entry]) => {
      column.style.setProperty('--column-height', Math.ceil(entry.contentRect.height) + 'px');
    }).observe(column);
  }
  // Keep the full text in the same paragraph for tracking and saved citations.
  for (const copy of document.querySelectorAll('#brief-leads .brief-copy > p:first-child')) {
    const text = copy.textContent;
    if (text.length < 85 || copy.childElementCount) continue;
    const cuts = [...text.matchAll(/。/g)].map(m => m.index + 1)
      .filter(i => i >= 36 && i <= text.length - 32);
    if (!cuts.length) continue;
    const cut = cuts.sort((a,b)=>Math.abs(a-text.length/2)-Math.abs(b-text.length/2))[0];
    const rest = document.createElement('span');
    rest.className = 'reading-break';
    rest.textContent = text.slice(cut);
    copy.replaceChildren(text.slice(0,cut),rest);
    // Keep the full quotation in the first paragraph for saving and tracking.
    // A retrospective opening needs a current sentence on the narrow screen.
    const sentences=text.split(/(?<=[。！？])/u).map(s=>s.trim()).filter(Boolean);
    const lead=sentences.find(s=>! /^(?:上期|上周|此前|上一期|上次|前文|前一期)/u.test(s))||sentences[0];
    if(!lead||lead.length>132)continue;
    const preview=document.createElement('div');
    preview.className='brief-preview';
    preview.textContent=lead;
    copy.after(preview);
  }
  // Older published snapshots contain a list of our reviewed briefs here.
  // Keep that list and its watch handlers intact when refreshing assets only.
  const reviewed = $('reviewed') || $('news-list');
  if (!reviewed) return;
  panel.querySelector(':scope > header')?.remove();
  panel.insertAdjacentHTML('afterbegin', `<div id="ai-reader">
          <header><h2 id="ai-news-title">AIHOT 精选</h2>
            <button type="button" id="ai-refresh" hidden>刷新</button>
            <button type="button" id="ai-expand" hidden>放大阅读</button>
          </header>
          <div id="ai-intro">
            <p>开启后，本机直连 AIHOT 读取近三天的精选。</p>
            <button type="button" id="ai-enable" hidden>在本机开启</button>
          </div>
          <div id="ai-feed" hidden>
            <div id="ai-days" role="group" aria-label="北京时间">
              <button type="button" aria-pressed="true">今天</button>
              <button type="button" aria-pressed="false">昨天</button>
              <button type="button" aria-pressed="false">前天</button>
              <span id="ai-state" role="status"></span>
            </div>
            <div id="ai-stream" role="region" aria-label="AIHOT 精选" tabindex="0"></div>
            <footer>北京时间<button type="button" id="ai-disable">关闭阅读</button></footer>
          </div>
        </div>
        <dialog id="ai-wide" aria-label="AI 热点"></dialog>`);

  const pref = 'guanshi.aihot.enabled', pause = 'guanshi.aihot.retryAt';
  const get = key => { try { return localStorage.getItem(key); } catch { return null; } };
  const set = (key, value) => {
    try { if (value) localStorage.setItem(key, value); else localStorage.removeItem(key); } catch {}
  };
  const tabs = [...$('days').querySelectorAll('button')];
  const list = $('stream'), wide = $('wide'), refresh = $('refresh');
  const day = 86400000;
  const beijing = ms => new Date(ms + 8 * 3600000).toISOString();
  const dateAt = offset => beijing(Date.now() - offset * day).slice(0, 10);
  const el = (tag, text) => Object.assign(document.createElement(tag), {textContent:text});
  let offset = 0, feed = null, timer, reveal = false;
  function start() {
    feed?.request?.abort();
    feed = {today:dateAt(0), rows:new Map(), cursors:new Set(), cursor:'', oldest:'', done:false};
    tabs.forEach((tab,i) => tab.title = dateAt(i));
    list.replaceChildren();
    load();
  }
  const date = () => new Date(Date.parse(feed.today) - offset * day).toISOString().slice(0,10);
  const complete = () => feed.done || (feed.oldest && feed.oldest < date());

  function article(item, stamp) {
    const row = document.createElement('details');
    const summary = document.createElement('summary');
    const time = el('time',stamp.slice(11,16));
    time.dateTime = item.publishedAt || item.discoveredAt;
    const source = el('small',(item.publishedAt ? '' : '收录时间 · ') + item.source.name);
    summary.append(time,el('strong',item.title),source);
    row.append(summary,el('p',item.summary || '来源暂未提供摘要。'));
    if (item.reason) row.append(el('p','推荐理由　' + item.reason));
    // External text never becomes markup. Only an explicit source click navigates.
    try {
      const url = new URL(item.links.original);
      if (['https:','http:'].includes(url.protocol) && !url.username && !url.password) {
        row.append(Object.assign(el('a','查看原文 ↗'),{href:url.href,rel:'noreferrer',target:'_blank'}));
      }
    } catch {}
    return row;
  }

  function render() {
    const target = date();
    const nodes = [];
    for (const entry of feed.rows.values()) {
      if (!entry.stamp.startsWith(target)) continue;
      entry.node ??= article(entry.item,entry.stamp);
      nodes.push(entry.node);
    }
    // Append subsequent pages without collapsing or moving a story being read.
    if (nodes.length < list.children.length || [...list.children].some((node,i) => nodes[i] !== node))
      list.replaceChildren();
    list.append(...nodes.slice(list.children.length));
    if (reveal && (nodes.length || feed.error || complete())) {
      if (!wide.open && panel.getBoundingClientRect().top > innerHeight * .3)
        panel.scrollIntoView({block:'start'});
      reveal = false;
    }
    const wait = Math.max(0, Math.ceil((Number(get(pause) || 0) - Date.now()) / 1000));
    reviewed.hidden = !!complete() || !(wait || feed.error);
    let message = complete() ? (nodes.length ? '共 ' + nodes.length + ' 条' : '暂无精选')
                             : '已读入 ' + nodes.length + ' 条';
    if (!complete()) {
      if (!nodes.length) message = wait ? 'AIHOT 暂时限流' : feed.error ? '暂时无法读取 AIHOT' : '正在读取…';
      else message += wait || feed.error ? ' · 未加载完' : ' · 加载中…';
    }
    $('state').textContent = target.slice(5).replace('-','.') + '　' + message;
    refresh.disabled = !!feed.request || wait > 0;
    refresh.textContent = wait ? Math.ceil(wait/60) + ' 分钟后重试' : feed.error && !complete() ? '重试' : '刷新';
    clearTimeout(timer);
    if (wait) timer = setTimeout(render, Math.min(wait,60) * 1000);
  }

  async function page(state) {
    const url = new URL('https://aihot.news/api/v1/items?mode=selected&by=published&window=7d&limit=50');
    if (state.cursor) url.searchParams.set('cursor',state.cursor);
    const timeout = setTimeout(() => state.request?.abort(),15000);
    try {
      const response = await fetch(url,{credentials:'omit',referrerPolicy:'no-referrer',
                                        redirect:'error',signal:state.request.signal});
      if (!response.ok) {
        const retry = response.headers.get('Retry-After');
        if (retry || [429,503,566,567].includes(response.status)) {
          const until = Number(retry) ? Date.now() + Number(retry)*1000 : Date.parse(retry);
          const fallback = response.status === 503 ? 60 : 3600;
          set(pause,String(until > Date.now() ? until : Date.now()+fallback*1000));
        }
        throw Error('feed unavailable');
      }
      const {items,page} = await response.json();
      if (state !== feed) return;
      if (!Array.isArray(items) || typeof page?.hasMore !== 'boolean' ||
          (page.hasMore && (!items.length || !page.nextCursor || state.cursors.has(page.nextCursor))))
        throw Error('invalid page');
      const rows = items.map(item => {
        const stamp = beijing(Date.parse(item.publishedAt || item.discoveredAt));
        if (!item.id || !item.title || !item.source?.name) throw Error('invalid entry');
        return {item, stamp};
      });
      for (const entry of rows) {
        const id = entry.item.id;
        if (entry.item.selected === true && entry.stamp.slice(0,10) >= dateAt(2) && !state.rows.has(id)) state.rows.set(id,entry);
      }
      state.oldest = rows.at(-1)?.stamp.slice(0,10);
      state.done = !page.hasMore;
      state.cursor = page.nextCursor;
      state.cursors.add(state.cursor);
    } finally { clearTimeout(timeout); }
  }

  async function load() {
    const state = feed;
    if (state.today !== dateAt(0)) return start();
    render();
    if (state.request || complete() || Number(get(pause)) > Date.now()) return;
    state.error = false;
    state.request = new AbortController();
    try {
      while (state === feed && !complete()) {
        render();
        await page(state);
      }
    } catch { state.error = true; }
    finally {
      state.request = null;
      if (state === feed) render();
    }
  }

  tabs.forEach((tab,i) => tab.onclick = () => {
    if (!wide.open && $('days').getBoundingClientRect().top <= 1) {
      panel.scrollIntoView({block:'start'});
    }
    offset = i;
    tabs.forEach(button => button.setAttribute('aria-pressed',String(tab === button)));
    list.scrollTop = 0;
    if (!feed) return start();
    load();
  });
  refresh.onclick = () => feed.error && !complete() ? load() : start();
  // Do not fetch on mobile below the fold, or when opening the watch view.
  const visible = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) {
      visible.disconnect();
      if (!feed && !$('feed').hidden) start();
    }
  });
  function enable(on) {
    visible.disconnect();
    reviewed.hidden = $('intro').hidden = on;
    refresh.hidden = $('expand').hidden = $('feed').hidden = !on;
    if (on) {
      offset = 0;
      tabs.forEach((tab,i) => tab.setAttribute('aria-pressed',String(!i)));
      if (reveal) return start();
      $('state').textContent = '准备读取精选…';
      refresh.disabled = true;
      return visible.observe(panel);
    }
    reveal = false;
    if (wide.open) wide.close();
    clearTimeout(timer);
    feed?.request?.abort();
    feed = null;
    list.replaceChildren();
    $('enable').hidden = false;
  }
  $('enable').onclick = () => { set(pref,'1'); reveal = true; enable(true); };
  $('disable').onclick = () => { set(pref,null); enable(false); };
  let returnTo;
  list.addEventListener('scroll',() => {
    if (!wide.open) return;
    const top = list.getBoundingClientRect().top;
    returnTo = [...list.children].find(node => node.getBoundingClientRect().bottom > top + 16);
  },{passive:true});
  $('expand').onclick = () => {
    if (wide.open) return wide.close();
    const active = [...list.children].find(node => node.getBoundingClientRect().bottom > 55);
    returnTo = null;
    panel.style.minHeight = panel.offsetHeight + 'px';
    wide.append($('reader'));
    $('expand').textContent = '收起';
    wide.showModal();
    list.scrollTop = active ? active.getBoundingClientRect().top - list.getBoundingClientRect().top : 0;
  };
  wide.onclose = () => {
    wide.before($('reader'));
    panel.style.minHeight = '';
    $('expand').textContent = '放大阅读';
    if (feed) {
      const target = list.contains(returnTo) ? returnTo : null;
      if (target) target.scrollIntoView({block:'start'});
      (target?.querySelector('summary') || $('expand')).focus({preventScroll:true});
    }
  };
  window.addEventListener('storage',e => {
    if (e.key === pref || e.key === null) enable(get(pref) === '1');
  });
  const rollover = () => {
    if (!document.hidden && feed && feed.today !== dateAt(0) && (wide.open || panel.getClientRects().length)) start();
  };
  document.addEventListener('visibilitychange',() => { if (!document.hidden) rollover(); });
  setInterval(rollover,60000);
  window.addEventListener('pageshow',e => {
    if (e.persisted && $('feed').hidden === (get(pref) === '1')) enable(get(pref) === '1');
  });
  enable(get(pref) === '1');
})();
