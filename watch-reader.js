/* Object-specific reading, joined to private watch IDs strictly inside this tab. */
window.watchReader=(()=>{
  const $=id=>document.getElementById(id), library=new Map();
  const rail=$('watch-selection'), body=$('watch-reading');
  const read=name=>{
    if(!library.has(name))library.set(name,fetch('records/'+name+'.json').then(res=>{
      if(!res.ok)throw Error('暂时无法读取');return res.json();
    }).catch(error=>{library.delete(name);throw error;}));
    return library.get(name);
  };
  let selected='',model,token=0,snapshot;
  const labels={company:'公司',sector:'赛道',institution:'机构',lp:'出资人',fund:'基金',research:'研究',query:'已保存查询'};
  function pick(id){selected=id;}
  function control(label,act){
    const b=document.createElement('button');b.textContent=label;b.type='button';b.onclick=act;return b;
  }
  function displayFeed(parent,title,items,href,more){
    if(!items.length&&!href)return;
    const {el,link}=model;
    const box=el('section','','wr-feed');
    const h=el('header');h.append(el('h3',title));if(href)h.append(link(more,href));box.append(h);
    for(const [path,date,label,stage,amount,profile] of items){
      const row=el('div'),name=el('strong'),terms=el('span');
      if(profile){
        name.append(link(label,profile));
        terms.append(link(stage||'事件详情',path));
      }else name.append(link(label||'事件详情',path));
      row.append(el('time',date||'日期待核'),name,terms,el('b',amount||'未披露'));
      box.append(row);
    }
    parent.append(box);
  }
  function essay(parent,caption,title,content,check,refs,open=true){
    const {el,link}=model;
    const article=el(open?'article':'details','','wr-idea');
    const heading=el(open?'header':'summary');
    heading.append(el('small',caption),el(open?'h3':'strong',title));article.append(heading);
    if(content)article.append(el('p',content));
    if(check){
      const next=el('p','','wr-next');next.append(el('b','接下来核实'),document.createTextNode(check));article.append(next);
    }
    const links=el('div','','brief-links');
    for(const [name,href] of refs)if(href)links.append(link(name,href));
    if(links.childElementCount)article.append(links);
    parent.append(article);return links;
  }
  function selection(list,saved,pulse){
    const {el,unread}=model;
    const lastFocus=rail.querySelector('button:focus')?.value;
    const menu=el('div','','wr-select');menu.setAttribute('role','group');
    menu.setAttribute('aria-label',saved?'切换关注对象':'选择关注方向');
    const title=el('h2',saved?'已关注':'选择关注方向');
    if(saved)title.textContent='已关注 · '+list.length;
    for(const w of list){
      const active=w.id===selected;
      const b=control('',()=>{
        if(selected===w.id)return;
        selected=w.id;render(model);
      });
      b.value=w.id;b.setAttribute('aria-pressed',String(active));
      const hits=unread.filter(v=>v.members.some(m=>m.w.id===w.id)).length;
      const count=pulse?.scope[w.target.id]?.count;
      b.append(el('b',w.target.name),el('small',hits?hits+' 条新变化':!saved&&count!=null?count+' 笔':labels[w.target.type]||''));
      menu.append(b);
    }
    if(saved){
      const add=control('＋ 添加',()=>{
        const form=$('workbench-watch');form.open=true;form.querySelector('summary').focus();
        form.scrollIntoView({block:'nearest'});
      });title.append(add);
    }else title.append(el('small','近 30 天融资'));
    rail.replaceChildren(title,menu);
    if(lastFocus)Array.from(menu.children).find(b=>b.value===lastFocus)?.focus({preventScroll:true});
    const active=menu.querySelector('[aria-pressed=true]');
    if(active&&active.offsetTop-menu.offsetTop+active.offsetHeight>menu.clientHeight)menu.scrollTop=active.offsetTop-menu.offsetTop;
  }
  function metric(host,stats,through){
    const {el}=model;
    const range=el('section','','wr-measure'),delta=stats.count-stats.previous;
    const change=delta?(delta>0?'多 ':'少 ')+Math.abs(delta)+' 笔':'持平';
    const series=el('div','','wr-series');
    for(const [label,count] of [['近 30 天',stats.count],['前 30 天',stats.previous]]){
      const r=el('div'),bar=el('i');bar.style.width=count*100/Math.max(1,stats.count,stats.previous)+'%';
      r.append(el('span',label),bar,el('b',count+' 笔'));series.append(r);
    }
    const note=el('div');
    note.append(el('b',stats.count?'收录 '+stats.companies+' 家公司融资':'近 30 天暂无收录的融资'),el('p','披露笔数比前期'+change+' · 截至 '+through));
    range.append(note,series);host.append(range);
  }
  function stories(host,w){
    const {brief,items,rail,current,trackItem,local,el}=model;
    const relevant=items.filter(i=>i.dataset.relevant.split(' ').includes(w.id)||i.dataset.key===w.id);
    const direct=relevant.filter(i=>!i.dataset.case.split(' ').includes(w.id));
    const peers=relevant.filter(i=>!direct.includes(i));
    const weekly=rail.find(i=>'topic-'+i.dataset.topic===w.target.id);
    let shown=Boolean(w.brief);
    for(const item of direct){
      const b=brief(item);if(w.brief?.question===b.question)continue;
      const caption=(item.dataset.update?'研究更新':current(item)?'今日研判':'近期研判')+' · '+b.date;
      const links=essay(host,caption,b.question,b.read,b.check,b.evidence.map(a=>[a.title,a.href]),!shown);
      if(model.own(w.id)){
        const follow=control('跟踪这个问题',()=>trackItem(item,follow));links.append(follow);
      }
      shown=true;
    }
    if(weekly&&w.brief?.question!==weekly.querySelector('span').textContent){
      const source=weekly.querySelector('a'),path=local(source);
      essay(host,'周报 · '+path.slice(7,17),weekly.querySelector('span').textContent,weekly.dataset.read,weekly.dataset.check,
        [['阅读周报',path],['查看证据',weekly.dataset.proof]],!shown);
    }
    for(const item of peers){
      const b=brief(item);if(b.question!==w.brief?.question)
        essay(host,'周报对照 · '+b.date,b.question,b.read,b.check,b.evidence.map(a=>[a.title,a.href]),false);
    }
  }
  async function details(w,saved){
    const {el,link,judgments,track,latestFor,evidenceBlock,failed}=model;
    const {id,name,href,type}=w.target;
    const subject=el('div','','wr-subject'),section=el('div','','wr-story');
    const title=el('h2',name);
    const direct=link(type==='sector'?'查看赛道':type==='query'?'打开查询':'查看档案',href);
    if(!saved){
      const follow=control('关注这个方向',()=>track(follow,w.target));follow.className='wr-follow';
      subject.append(title,follow);
    }else subject.append(title,direct);
    body.replaceChildren(subject,section);
    const valid=()=>body.contains(section)&&selected===w.id;
    if(saved&&failed.includes(w.id))section.append(el('p','更新未完成，以下包含上次成功获取的资料。','wr-note'));
    const latest=el('div','','wr-latest');
    const researchFirst=Boolean(w.brief||type==='sector');
    if(!researchFirst)section.append(latest);
    if(saved&&w.brief){
      section.append(el('h3','正在跟踪','wr-notice'),evidenceBlock(w));
    }else if(saved&&w.focus)section.append(el('p','关注重点　'+w.focus,'wr-point'));
    const notes=judgments.filter(j=>j.targets?.some(t=>t.type===type&&t.id===id)&&/^[a-f0-9-]{36}$/i.test(j.id));
    for(const j of notes.slice(0,3)){
      const line=el('div','','wr-note');line.append(link(j.title,'judgments.html?judgment='+j.id));
      if(j.trigger)line.append(el('p','复核条件　'+j.trigger));
      section.append(line);
    }
    const rest=el('div');section.append(rest);
    if(researchFirst)section.append(latest);
    if(type==='company'||type==='institution'){
      if(!/^[a-f0-9]{24}$/.test(id))return;
      const [rows,reports]=await Promise.all([read(type+'-'+id.slice(0,2)),type==='company'?read('weekly-companies').catch(()=>null):null]);
      if(!valid())return;
      const record=rows[id];
      if(!record||record.redirect){latest.append(el('p','档案已有调整，打开原档案核对最新归属。'));return;}
      const company=type==='company';
      const events=record.events.filter(e=>e[0]&&!['股权转让','介绍上市','拟增资','股改折股','资产作价','多轮汇总','母公司上市','架构调整','持股披露'].includes(e[company?2:3]));
      const dedup=[...new Map(events.map(e=>[e[0],e])).values()].sort((a,b)=>(b[company?1:2]||'').localeCompare(a[company?1:2]||''));
      const example=dedup[0];
      if(company&&example){
        const row=el('div','','wr-deal');
        row.append(el('small','最近一笔融资披露 · '+example[1]),link([example[2],example[3]].filter(Boolean).join('　')||'查看披露',example[0]));
        const parties=example[4]||[];
        if(parties.length){
          const p=el('p');p.append(el('span','投资方　'));
          for(const [label,path] of parties.slice(0,4))p.append(link(label,path));
          if(parties.length>4)p.append(link('等 '+parties.length+' 家',example[0]));
          row.append(p);
        }
        const previous=dedup[1],days=previous?(Date.parse(example[1])-Date.parse(previous[1]))/86400000:0;
        if(days>0&&[example[1],previous[1]].every(d=>/^\d{4}-\d\d-\d\d$/.test(d))){
          const names=new Set(previous[4]?.map(a=>a[1])||[]);
          const same=parties.filter(a=>names.has(a[1]));
          const note='距前次披露 '+days+' 天'+(same.length?'，'+same.slice(0,3).map(a=>a[0]).join('、')+(same.length>3?'等 '+same.length+' 家':'')+'连续参与':'');
          row.append(el('small',note));
        }
        latest.append(row);
        if(dedup.length>1)displayFeed(latest,'前次融资',dedup.slice(1,3).map(e=>[e[0],e[1],e[2],'',e[3]]));
      }else if(!company&&example){
        const total=new Set(dedup.map(e=>e[7])).size;
        const asOf=(await read('watch-pulse').catch(()=>null))?.through;
        if(!valid())return;
        const dated=dedup.filter(e=>/^\d{4}-\d\d-\d\d$/.test(e[2])&&e[2]<=asOf);
        const current=dated.filter(e=>Date.parse(asOf)-Date.parse(e[2])<90*86400000);
        if(current.length){
          const earlier=new Set(dated.slice(current.length).map(e=>e[7]));
          const repeated=new Set(current.filter(e=>earlier.has(e[7])).map(e=>e[7]));
          const note=el('div','','wr-deal');
          note.append(el('small','近 90 天 · 截至 '+asOf),el('strong','参投 '+new Set(current.map(e=>e[7])).size+' 家公司，共 '+current.length+' 笔披露'));
          if(repeated.size)note.append(el('p','其中 '+repeated.size+' 家在此前的收录记录中也有参投。'));
          latest.append(note);
        }
        displayFeed(latest,'最近参投',dedup.slice(0,4).map(e=>[e[0],e[2],e[1],e[3],e[4],e[7]]),href,total+' 家公司 · '+dedup.length+' 笔');
      }else{
        const baseline=latestFor(w);
        latest.append(baseline||el('p','尚无具名融资披露。','wr-note'));
        if(!company)latest.append(link('核对基金与 LP','institution.html?id='+id+'&view=capital'));
      }
      for(const [n,r] of (reports?.[id]||[]).slice(0,3).entries()){
        if(r.question!==w.brief?.question)essay(rest,r.topic+'周报 · '+r.week,r.question,r.excerpt,r.check,[['核对原文',r.href]],n===0&&!w.brief);
      }
      if(!company){
        const weekly=await read('weekly-companies').catch(()=>null);
        if(!valid())return;
        const seen=new Set();
        for(const e of dedup){
          const report=weekly?.[e[7].split('id=')[1]]?.[0];
          if(report&&!seen.has(report.href)){
            essay(rest,'被投公司 · '+e[1]+' · '+report.week,report.question,report.excerpt,report.check,[['核对原文',report.href]],false);
            seen.add(report.href);
            if(seen.size>=3)break;
          }
        }
      }
      if(!w.brief){
        const actions=el('div','','brief-links');
        actions.append(link('记录判断','judgments.html?type='+type+'&id='+id+'&from=watch'));
        if(company)actions.append(link('查找相关周报','reports.html?q='+encodeURIComponent(name)+'#archive'));
        else actions.append(link('查看投资布局','institution.html?id='+id+'&mode=company'));
        rest.append(actions);
      }
    }else if(type==='sector'){
      const pulse=await read('watch-pulse').catch(()=>null);
      if(!valid())return;
      const stats=pulse?.scope[id];
      if(stats){
        metric(latest,stats,pulse.through);
        const url='answer-work.html?q='+encodeURIComponent('近30天'+name+'融资');
        if(stats.count)displayFeed(latest,'最近披露',stats.latest.map(([key,title,d,s,v,cid])=>['deal.html?id='+key,d,title,s,v,cid&&'company.html?id='+cid]),url,'查看全部 '+stats.count+' 笔');
      }else latest.append(link('核对赛道数据',href));
    }else{
      const rows=(w.tracking?.baseline?.rows||[]).filter(r=>r.label&&r.href).sort((a,b)=>String(b.date||'').localeCompare(a.date||''));
      if(rows.length){
        latest.append(el('h3','最近收录','wr-notice'));
        for(const row of rows.slice(0,5)){
          const a=link([row.date,row.label].filter(Boolean).join('　'),row.href);
          investorEvidence.resolveCitation(a,row.href);
          a.className='wr-record';latest.append(a);
        }
      }else latest.append(link('查看已保存的内容',href));
    }
    if(valid())stories(rest,w);
  }
  async function render(state){
    const version=++token;model=state;
    const {watches,unread,rail:topics,el}=state;
    const saved=watches.some(w=>w.target?.name);
    let list=watches.filter(w=>w.target?.name);
    const priority=w=>unread.filter(c=>c.members.some(m=>m.w.id===w.id)).length;
    list.sort((a,b)=>priority(b)-priority(a));
    if(!saved)list=topics.map(t=>{
      const id='topic-'+t.dataset.topic;
      return {id:'sector:'+id,target:{id,type:'sector',name:t.querySelector('strong').textContent,href:'answer-work.html?type=sector&id='+id}};
    });
    if(!list.length){body.replaceChildren(el('p','可以从公司或机构档案添加关注。'));rail.replaceChildren();return;}
    const pulse=!saved?await read('watch-pulse').catch(()=>null):null;
    if(version!==token)return;
    if(pulse)list.sort((a,b)=>(pulse.scope[b.target.id]?.count||0)-(pulse.scope[a.target.id]?.count||0));
    const w=list.find(v=>v.id===selected)||list[0];selected=w.id;
    selection(list,saved,pulse);
    const dateKey=JSON.stringify([selected,w.revision,w.tracking?.baseline?.version,state.failed,state.judgments.map(j=>[j.id,j.revision]),saved]);
    if(snapshot===dateKey&&body.childElementCount)return;
    snapshot=dateKey;
    try{await details(w,saved);}
    catch{
      if(selected!==w.id)return;
      snapshot=null;
      body.append(el('p','暂时无法获取这项关注的资料。'),control('重新加载',()=>render(model)));
    }
  }
  return {render,pick};
})();
