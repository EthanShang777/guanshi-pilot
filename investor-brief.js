/* Public leads render without JS. Join them to private notes only in this browser. */
(() => {
  const $=id=>document.getElementById(id);
  const leads=$('brief-leads');
  if(!leads)return;
  const hot=$('ai-news-list');
  const items=[...document.querySelectorAll('#brief-leads .brief-item,#ai-news-list .brief-item')];
  const rail=[...($('watch-topics-data')?.content.querySelectorAll('[data-topic]')||[])];
  const newsSize=hot?.children.length||0;
  const el=(tag,text,cls)=>Object.assign(document.createElement(tag),{textContent:text||'',className:cls||''});
  function link(text,href){
    const a=el('a',text);
    const base=new URL('.',location.href);
    let url;
    try{url=new URL(href,location.href);}catch{return a;}
    if(url.origin===base.origin && new URL('.',url).pathname===base.pathname && /\.html$/.test(url.pathname))a.href=url.href;
    else if(/^https:\/\//i.test(href) && !url.username && !url.password){
      a.href=url.href;a.target='_blank';a.rel='noreferrer';
    }
    return a;
  }
  const local=(a)=>a.getAttribute('href');
  const question=item=>item.querySelector('summary strong').textContent;
  const brief=item=>({
    question:question(item),read:item.querySelector('.brief-copy p').textContent,date:item.dataset.day,check:item.querySelector('.brief-check span').textContent,
    evidence:[...item.querySelectorAll('.brief-links a:not(.hot-origin)')].map(a=>({
      ...JSON.parse(a.dataset.reference||'{}'),href:local(a),title:a.textContent,
    })),
  });
  const nav=document.querySelector('.top nav');
  const hero=document.querySelector('main>.hero');
  const quick=el('nav','','flow-shortcuts');
  quick.setAttribute('aria-label','今日快捷入口');
  quick.append(link('最新融资','search.html'));
  if(hot)quick.append(link('AI 热点','index.html#ai-news'));
  if(hero)hero.append(quick);
  const followLink=nav.querySelector('a[href$="#today-tracking"]');
  const personal=$('brief-personal'),recent=$('watch-reading'),status=$('brief-status');
  let watches=[],updates=[],failed=[],week=[],judgments=[],ready=false,customized=false;
  const watching=()=>['#today-tracking','#workbench-watch','#workbench-changes'].includes(location.hash);
  const own=(key)=>watches.find(w=>w.id===key);
  const lenses=new Map(items.map(i=>[i,JSON.parse(i.dataset.lenses||'[]')]));
  const issued=leads.dataset.edition;
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
  const headline=issued===today?'今日研判':issued?'最近研判':'近期线索';
  const current=(i)=>i.dataset.day===issued && issued===today;
  function relevance(item){
    const saved=own(item.dataset.key);
    if(saved?.brief?.question===question(item)){
      const inputs=[saved.focus,saved.brief.check].filter(Boolean).join(' ').toLowerCase();
      const focus=lenses.get(item).find(a=>a.terms.some(t=>inputs.includes(t.toLowerCase())));
      return {why:'正在跟踪 · '+saved.target.name,extra:focus?.text,rank:20};
    }
    const earlier=new Set(item.dataset.case.split(' '));
    const hits=item.dataset.relevant.split(' ').map(own).filter(w=>w?.target);
    const weight=w=>earlier.has(w.id)?1:w.target.type==='sector'?2:w.id===item.dataset.key?4:3;
    hits.sort((a,b)=>weight(b)-weight(a));
    // Never infer that a company is involved from a shared word or a topic.
    for(const w of hits){
      const notes=judgments.filter(j=>j.targets?.some(t=>t.type+':'+t.id===w.id));
      const inputs=[...notes.map(j=>j.trigger),w.focus,w.brief?.check].filter(x=>typeof x==='string'&&x);
      const lens=lenses.get(item).find(a=>inputs.some(s=>a.terms.some(t=>s.toLowerCase().includes(t.toLowerCase()))));
      const note=notes.find(j=>j.trigger);
      if(lens||w===hits.at(-1)){
        const source=lens?w:hits[0];
        const context=source===w?note?.trigger||w.focus:source.focus;
        const prefix=earlier.has(source.id)?'周报对照 · ':source.target.type==='institution'?'参投项目 · ':'关注 · ';
        const why=prefix+source.target.name;
        return {why,context:context===question(item)?'':context,extra:lens?.text,rank:weight(source)+(lens?5:0)};
      }
    }
  }
  function displayReason(node,reason){
    node.replaceChildren();
    node.hidden=!reason;
    if(!reason)return;
    node.append(el('b',reason.why));
    if(reason.context)node.append(el('span','你在跟进「'+reason.context.slice(0,92)+(reason.context.length>92?'…':'')+'」'));
    if(reason.extra)node.append(el('span',reason.extra));
  }
  function message(text){
    status.hidden=!text;
    status.textContent=text;
  }
  function route(){
    const active=watching();
    $('watch-view').hidden=!active;
    $('investor-workbench').classList.toggle('show-watches',active);
    const side=document.querySelector('.flow-side');
    if(side)side.hidden=active;
    const date=document.querySelector('main>.hero time');
    if(date)date.hidden=active;
    document.querySelector('.brief-grid').hidden=active;
    document.querySelector('main>.hero h1').textContent=active?'我的关注':headline;
    document.title=(active?'我的关注':headline)+' · 观势';
    const current=active?followLink:nav.querySelector('a[href="index.html"]');
    for(const a of nav.querySelectorAll(':scope > a'))a.removeAttribute('aria-current');
    current.setAttribute('aria-current','page');
    if(location.hash==='#workbench-watch')$('workbench-watch').open=true;
    quick.hidden=active;
    if(active)window.scrollTo(0,0);
    message('');
    paint();
    if(location.hash==='#workbench-watch')$('workbench-watch').scrollIntoView({block:'nearest'});
  }

  function evidenceBlock(row){
    const node=el('article','','follow-focus'),saved=row.brief;
    const name=row.target.name;
    const title=el('h3',saved?.question||row.focus||name);
    const head=el('div','','follow-label');
    if(row.target.href)head.append(link(name,row.target.href));
    if(saved?.date)head.append(el('time','依据截至 '+saved.date));
    node.append(head,title);
    if(saved?.question && row.focus && row.focus!==saved.question)node.append(el('p','关注重点　'+row.focus));
    if(saved?.read)node.append(el('p',saved.read));
    if(saved?.check)node.append(el('p','下一步　'+saved.check,'follow-check'));
    const sources=el('div','','brief-links');
    for(const proof of Array.isArray(saved?.evidence)?saved.evidence:[]){
      if(typeof proof?.href==='string' && (/^https:\/\/[^\s]+$/i.test(proof.href) || /^(deal\.html\?id=[a-f0-9]{24}|report-[a-z0-9-]+\.html(#evidence-[a-f0-9]+|#update-[a-f0-9]{18})?)$/.test(proof.href))){
        sources.append(link(proof.title,proof.href));
      }
    }
    if((['company','institution'].includes(row.target.type) && /^[a-f0-9]{24}$/.test(row.target.id)) ||
       (row.target.type==='sector' && /^topic-[a-z0-9-]+$/.test(row.target.id))){
      const previous=judgments.find(j=>j.title===title.textContent&&j.targets?.some(t=>t.id===row.target.id&&t.type===row.target.type)&&/^[a-f0-9-]{36}$/.test(j.id));
      sources.append(previous?link('复核我的判断','judgments.html?judgment='+previous.id):
        link('记录判断','judgments.html?type='+row.target.type+'&id='+row.target.id+'&from=watch'));
    }
    if(sources.childElementCount)node.append(sources);
    if(Array.isArray(row.previousBriefs)&&row.previousBriefs.length){
      const history=el('details');history.append(el('summary','此前的问题'));
      for(const old of row.previousBriefs)history.append(el('p',old.date+'　'+old.question));
      node.append(history);
    }
    return node;
  }

  function latestFor(w){
    const rows=w.tracking?.baseline?.rows||[];
    const row=rows.filter(r=>r.href&&r.date&&r.label).sort((a,b)=>b.date.localeCompare(a.date))[0];
    if(!row)return null;
    const p=el('p','','follow-proof');
    p.append(el('time',row.date),link(row.label,row.href));
    return p;
  }

  // A save must not collapse the question being read or move the button under the pointer.
  let keepPosition=false;
  const divider=$('brief-more');
  function orderStories(order){
    const side=newsSize?order.slice(1).filter(m=>m.dataset.hot).slice(-newsSize):[];
    const main=order.filter(i=>!side.includes(i));
    const present=[...leads.querySelectorAll('.brief-item')];
    if(main.every((m,i)=>m===present[i])&&side.every((m,i)=>m===hot.children[i]))return false;
    leads.append(...main);
    if(hot)hot.append(...side);
    if(divider&&main[4])leads.insertBefore(divider,main[4]);
    return true;
  }
  function paint(){
    const active=watching(),keys=new Set(watches.map(w=>w.id));
    if(active)keepPosition=false;
    const reasons=new Map(items.map(i=>[i,relevance(i)]));
    const matches=items.filter(i=>reasons.get(i)).sort((a,b)=>reasons.get(b).rank-reasons.get(a).rank);
    if(ready && customized && !matches.length && !leads.contains(document.activeElement)){
      orderStories(items);
      for(const i of items)i.open=i===items[0];
      customized=false;
    }
    const unread=updates.filter(({change:c})=>!c.read && !['source','review','correction','backfill','historical','text'].includes(c.kind));
    const related=week.filter(row=>watches.some(w=>row.targets.includes(w.target?.id)));
    const followTopics=rail.filter(i=>keys.has('sector:topic-'+i.dataset.topic));
    for(const item of items){
      const row=own(item.dataset.key);
      const button=item.querySelector('[data-track]');
      button.textContent=row?.brief?.question===question(item)?'已跟踪 · 查看':'跟踪这个问题';
      const why=reasons.get(item);
      const tagline=item.querySelector('.brief-tag');
      if(why)tagline.title=why.why;else tagline.removeAttribute('title');
      displayReason(item.querySelector('.brief-relevance'),why);
      item.classList.toggle('followed',!!why);
    }
    for(const button of $('watch-topics').querySelectorAll('button')){
      const pressed=keys.has('sector:topic-'+button.dataset.topic);
      button.textContent=(pressed?'已关注　':'')+button.dataset.name;
      button.disabled=pressed;
    }
    if(ready && !keepPosition && matches.length && !document.activeElement?.closest('.brief-item')){
      const moved=orderStories([...matches,...items.filter(i=>!reasons.get(i))]);
      if(moved||!customized)for(const i of items)i.open=i===matches[0];
      customized=true;
    }
    // Link to a distinct update. Avoid restating a saved question or weekly headline already in view.
    personal.replaceChildren();
    personal.hidden=active||!watches.length||(!unread.length&&!related.length&&matches.length>0);
    if(!personal.hidden){
      const first=watches.find(w=>w.brief||w.focus)||watches[0];
      const text=unread.length?unread[0].change.label:related.length?
        related[0].title+' · '+related[0].day:followTopics.length?
        followTopics[0].querySelector('span').textContent:first.focus||first.target?.name;
      const state=unread.length?unread.length+' 条新变化':related.length?'近期相关':followTopics.length?'关注的周报':'继续跟踪';
      const a=link('','#today-tracking');
      a.append(el('b',state),el('span',text),el('strong','我的关注'));
      personal.append(a);
    }
    if(!active)return;
    if(!ready){if(status.hidden)recent.replaceChildren(el('p','正在读取本机关注…'));return;}
    window.watchReader.render({
      watches,unread,failed,judgments,rail,items,
      link,el,brief,local,track,trackItem,current,own,evidenceBlock,latestFor,
    });
  }

  async function save(target,material){
    const id=target.type+':'+target.id;
    const current=await faStore.getResearch('watch',id);
    if(current&&(!material||current.brief?.question===material.question))return;
    const watch=current||{id,target,tracking:{}};
    if(material){
      if(!watch.focus||watch.focus===watch.brief?.question)watch.focus=material.question;
      if(watch.brief && watch.brief.question!==material.question){
        watch.previousBriefs=[...(watch.previousBriefs||[]),watch.brief];
      }
      watch.brief=material;
    }
    await faStore.saveResearch('watch',watch,current?.revision??null);
    message('已在本机关注「'+target.name+'」的站内动态。'+(material?'问题和依据已保存。':''));
  }
  async function track(button,target,material){
    button.disabled=true;
    try{
      await save(target,material);
      watches=await faStore.listResearch('watch');ready=true;
      window.watchReader.pick(target.type+':'+target.id);
      if(watching())$('workbench-watch').open=false;
      paint();
    }catch(error){message(error.message||'关注暂未保存，请重试。');}
    finally{button.disabled=!!button.dataset.topic&&!!own('sector:topic-'+button.dataset.topic);}
  }
  function trackItem(item,button){
    const {key,actor,name}=item.dataset,[type,id]=key.split(':');
    if(own(key)?.brief?.question===question(item)){window.watchReader.pick(key);location.hash='today-tracking';return;}
    keepPosition=!!button.closest('.brief-item');
    track(button,{type,id,name,href:actor},brief(item));
  }
  for(const item of items){
    const button=item.querySelector('[data-track]');
    button.onclick=()=>trackItem(item,button);
  }
  for(const row of rail){
    const topic=row.dataset.topic,name=row.querySelector('strong').textContent;
    const button=el('button',name);
    button.type='button';button.dataset.topic=topic;button.dataset.name=name;
    button.onclick=()=>track(button,{type:'sector',id:'topic-'+topic,name,href:'answer-work.html?type=sector&id=topic-'+topic});
    $('watch-topics').append(button);
  }
  window.investorBrief={
    edition(rows){week=rows;paint();},
    changes(state){
      ({watches,updates,failed,judgments}=state);
      ready=true;paint();
    },
  };
  let loadId=0;
  async function read(){
    const id=++loadId;
    try{
      const [saved,notes]=await Promise.all([faStore.listResearch('watch'),faStore.listResearch('judgment')]);
      if(id!==loadId)return;
      judgments=notes;
      watches=saved;ready=true;
      const ids=new Set(watches.map(w=>w.id));
      updates=updates.filter(u=>u.members.some(m=>ids.has(m.w.id)));
      paint();
    }catch{if(id===loadId){ready=false;recent.replaceChildren();message('无法读取本机关注。公开周报和融资仍可查阅。');}}
  }
  faStore.subscribe(change=>{
    if(change.trackingOnly)return;
    if(change.kind==='import'||['watch','judgment'].includes(change.recordKind)){message('');read();}
  });
  const phone=matchMedia('(max-width:760px)');
  for(const [index,item] of items.entries()){
    const title=item.querySelector('summary strong');
    const parts=title.textContent.split(/(?<=，)/u);
    if(parts.length===2&&parts.every(p=>p.length>=4&&p.length<=19)){
      title.replaceChildren(...parts.map(t=>el('span',t,'flow-phrase')));
    }
    const copy=item.querySelector('.brief-copy'),check=copy.querySelector('.brief-check');
    const action=copy.querySelector('.brief-actions'),links=copy.querySelector('.brief-links');
    check.id='check-'+index;links.id='proofs-'+index;
    const reveal=el('button','核验方法与来源','flow-inspect');
    reveal.type='button';reveal.setAttribute('aria-controls',check.id+' '+links.id);
    const show=expanded=>{
      check.hidden=links.hidden=!expanded;reveal.hidden=!phone.matches;
      reveal.setAttribute('aria-expanded',String(expanded));
      reveal.textContent=expanded?'收起方法与来源':'核验方法与来源';
    };
    reveal.onclick=()=>show(check.hidden);
    action.insertBefore(reveal,links);
    copy.append(check,links);copy.insertBefore(action,links);
    const resize=()=>{
      if(phone.matches)copy.insertBefore(action,check);else copy.insertBefore(check,action);
      show(!phone.matches);
    };
    phone.addEventListener('change',resize);resize();
  }
  window.addEventListener('hashchange',route);
  leads.addEventListener('toggle',event=>{
    if(event.target.open && items.includes(event.target))for(const item of items)if(item!==event.target&&leads.contains(item))item.open=false;
  },true);
  hot?.addEventListener('toggle',event=>{
    if(event.target.open)for(const i of hot.querySelectorAll('details[open]'))if(i!==event.target)i.open=false;
  },true);
  window.addEventListener('pageshow',event=>{if(event.persisted)read();});
  route();read();
})();
