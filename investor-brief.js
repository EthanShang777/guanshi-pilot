/* Public leads render without JS. Join them to private notes only in this browser. */
(() => {
  const $=id=>document.getElementById(id);
  const leads=$('brief-leads');
  if(!leads)return;
  const items=[...leads.querySelectorAll('.brief-item')];
  const rail=[...document.querySelectorAll('.brief-library [data-topic]')];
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
    evidence:[...item.querySelectorAll('.brief-links a')].map(a=>({
      ...JSON.parse(a.dataset.reference||'{}'),href:local(a),title:a.textContent,
    })),
  });
  const nav=document.querySelector('.top nav');
  const hero=document.querySelector('main>.hero');
  const quick=el('nav','','flow-shortcuts');
  quick.setAttribute('aria-label','今日快捷入口');
  quick.append(link('融资披露','#funding-edition'),link('周报目录','reports.html#archive'));
  if(hero)hero.append(quick);
  const followLink=nav.querySelector('a[href$="#today-tracking"]');
  const personal=$('brief-personal'),recent=$('watch-recent'),status=$('brief-status');
  let watches=[],updates=[],failed=[],related=[],range='',judgments=[],ready=false,checked=false,customized=false;
  const watching=()=>['#today-tracking','#workbench-watch','#workbench-changes'].includes(location.hash);
  const own=(key)=>watches.find(w=>w.id===key);
  const lenses=new Map(items.map(i=>[i,JSON.parse(i.dataset.lenses||'[]')]));
  const issued=leads.dataset.edition;
  const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
  const headline=issued===today?'今日研判':issued?'最近研判':'近期线索';
  const current=(i)=>i.dataset.day===issued && issued===today;
  function relevance(item){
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
    $('funding-edition').hidden=active;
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
      if(typeof proof?.href==='string' && (/^https:\/\/[^\s]+$/i.test(proof.href) || /^(deal\.html\?id=[a-f0-9]{24}|report-[a-z0-9-]+\.html(#evidence-[a-f0-9]+)?)$/.test(proof.href))){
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

  function paint(){
    const active=watching(),keys=new Set(watches.map(w=>w.id));
    const reasons=new Map(items.map(i=>[i,relevance(i)]));
    const matches=items.filter(i=>reasons.get(i)).sort((a,b)=>reasons.get(b).rank-reasons.get(a).rank);
    if(ready && customized && !matches.length && !leads.contains(document.activeElement)){
      leads.append(...items);
      for(const i of items)i.open=i===items[0];
      customized=false;
    }
    const unread=updates.filter(({change:c})=>!c.read && !['source','review','correction','backfill','historical','text'].includes(c.kind));
    const followTopics=rail.filter(i=>keys.has('sector:topic-'+i.dataset.topic));
    for(const item of items){
      const row=own(item.dataset.key);
      const button=item.querySelector('[data-track]');
      button.textContent=row?.brief?.question===question(item)?'已跟踪 · 查看':'跟踪这个问题';
      const why=reasons.get(item);
      displayReason(item.querySelector('.brief-relevance'),why);
      item.classList.toggle('followed',!!why);
    }
    for(const button of $('watch-topics').querySelectorAll('button')){
      const pressed=keys.has('sector:topic-'+button.dataset.topic);
      button.textContent=(pressed?'已关注　':'')+button.dataset.name;
      button.disabled=pressed;
    }
    if(ready && !customized && matches.length && !leads.contains(document.activeElement)){
      leads.prepend(...matches);
      for(const i of items)i.open=i===matches[0];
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
    leads.hidden=active && (!ready || watches.length>0);
    if(active&&ready&&!watches.length&&!$('workbench-watch').dataset.offered)for(const item of items)item.open=false;
    $('watch-suggestions').hidden=!active||!ready||watches.length>0;
    if(!active)return;
    recent.replaceChildren();
    const summary=$('flow-watch');summary.replaceChildren();
    if(!ready){if(status.hidden)recent.append(el('p','正在读取本机关注…'));return;}
    if(!watches.length){
      if(!$('workbench-watch').dataset.offered){$('workbench-watch').open=true;$('workbench-watch').dataset.offered='yes';}
      return;
    }
    const state=failed.length?'部分资料待核对':!checked?'正在核对新变化…':
      unread.length?unread.length+' 条未读变化':updates.some(t=>!t.change.read)?'有资料更正与补充':'暂无未读变化';
    const overview=el('div','','flow-overview');
    overview.append(el('h2',state));
    const list=el('div','','flow-names');
    const sorted=[...watches].sort((a,b)=>Number(Boolean(b.target?.type==='company'))-Number(Boolean(a.target?.type==='company')));
    for(const w of sorted.slice(0,6)){
      if(!w.target?.name)continue;
      const hits=unread.filter(change=>change.members.some(m=>m.w.id===w.id)).length;
      const obj=link(w.target.name,w.target.href);
      if(hits)obj.append(el('b',' '+hits));
      list.append(obj);
    }
    if(watches.length>6)list.append(el('span','等 '+watches.length+' 项'));
    overview.append(list);
    if(sorted.length===1&&sorted[0].target?.type==='company'&&!unread.length){
      const latest=latestFor(sorted[0]);
      if(latest){latest.prepend(el('small','最近依据'));overview.append(latest);}
    }
    const add=el('button','添加关注');add.type='button';add.onclick=()=>{
      const d=$('workbench-watch');d.open=true;d.querySelector('summary').focus();
    };
    overview.append(add);summary.append(overview);
    const refs=new Set();
    const open=watches.filter(w=>w.target && (w.brief||w.focus));
    const proofs=[];
    for(const w of open){
      proofs.push(evidenceBlock(w));
      if(Array.isArray(w.brief?.evidence))for(const f of w.brief.evidence)refs.add(f?.href);
    }
    for(const t of followTopics){
      const a=t.querySelector('a');
      const g=el('article','','follow-focus');
      const header=el('div',t.querySelector('strong').textContent+'　·　最近一期 '+local(a).slice(7,17),'follow-label');
      g.append(header,link(t.querySelector('span').textContent,local(a)));
      if(t.dataset.read)g.append(el('p',t.dataset.read));
      if(t.dataset.check)g.append(el('p','下一步　'+t.dataset.check,'follow-check'));
      const refs=el('div','','brief-links');
      if(t.dataset.proof)refs.append(link('核对周报原文',t.dataset.proof));
      refs.append(link('该主题历期','reports.html?topic='+t.dataset.topic));
      g.append(refs);
      proofs.push(g);
    }
    // When a saved sector matches several disclosures, surface the shared research question first.
    const suggested=matches[0];
    const notes=[],comparisons=[];
    for(const item of matches){
      const b=brief(item),g=el('article','','follow-focus');
      const why=reasons.get(item);
      if(own(item.dataset.key)?.brief?.question===b.question)continue;
      const title=el('h3',b.question);
      const reason=el('div','','brief-relevance');
      displayReason(reason,why);
      g.append(el('div',(current(item)?'今日研判':'研判')+'　·　'+b.date,'follow-label'),title,
        el('p',b.read),reason,el('p','下一步　'+b.check,'follow-check'));
      const actions=el('div','','brief-links');
      for(const source of b.evidence)actions.append(link(source.title,source.href));
      const button=el('button','跟踪这个问题','task-button');
      button.type='button';
      button.onclick=()=>trackItem(item,button);
      actions.append(button);g.append(actions);
      (why.why.startsWith('周报对照')?comparisons:notes).push(g);
    }
    const evidence=related.filter(r=>!refs.has(r.href)&&!unread.some(u=>u.change.href===r.href));

    const linkedNotes=judgments.filter(j=>j.targets?.some(t=>keys.has(t.type+':'+t.id))&&/^[a-f0-9-]{36}$/.test(j.id));
    for(const j of linkedNotes.slice(0,3)){
      const p=el('p','','follow-note');
      p.append(link(j.title,'judgments.html?judgment='+j.id));
      if(j.trigger)p.append(el('span','复核条件　'+j.trigger));
      recent.append(p);
    }
    if(proofs.length)recent.append(el('h2','正在跟踪'),...proofs);
    if(evidence.length){
      recent.append(el('h2','相关披露'),el('small',range+'　·　含关注前已收录的记录'));
      const list=el('ul','','follow-list');
      for(const r of evidence){
        const li=el('li');
        const why=watches.filter(w=>r.targets.includes(w.target?.id)).map(w=>w.target.name);
        li.append(el('time',r.day.slice(5).replace('-','.')),link(r.title,r.href),
          el('span',[r.stage,r.amount,why.slice(0,2).join('、')].filter(Boolean).join(' · ')));
        list.append(li);
      }
      recent.append(list);
    }

    if(!suggested&&!evidence.length&&!proofs.length&&!linkedNotes.length&&!unread.length){
      recent.append(el('h2','最近依据'));
      for(const w of watches){
        const block=el('article','','follow-focus');
        block.append(link(w.target.name,w.target.href),latestFor(w)||el('p',failed.includes(w.id)?
          '资料暂时不完整，可重新检查。':checked?'当前范围内未匹配到带日期的披露。':'正在核对公开资料…'));
        recent.append(block);
      }
    }
    if(notes.length)recent.append(el('h2','相关研判'),...notes);
    if(comparisons.length)recent.append(el('h2','同行对照'),el('small','用于复核此前的问题，不计入公司的新披露。'),...comparisons);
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
      watches=await faStore.listResearch('watch');ready=true;checked=false;
      if(watching())$('workbench-watch').open=false;
      paint();
    }catch(error){message(error.message||'关注暂未保存，请重试。');}
    finally{button.disabled=!!button.dataset.topic&&!!own('sector:topic-'+button.dataset.topic);}
  }
  function trackItem(item,button){
    const {key,actor,name}=item.dataset,[type,id]=key.split(':');
    if(own(key)?.brief?.question===question(item)){location.hash='today-tracking';return;}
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
    edition(state){related=state.related;range=state.first;paint();},
    changes(state){
      ({watches,updates,failed,judgments}=state);
      checked=true;ready=true;paint();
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
    if(change.kind==='import'||['watch','judgment'].includes(change.recordKind)){checked=false;message('');read();}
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
    if(event.target.open && items.includes(event.target))for(const item of items)if(item!==event.target)item.open=false;
  },true);
  window.addEventListener('pageshow',event=>{if(event.persisted)read();});
  route();read();
})();
