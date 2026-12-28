/* A report is a real page. Reading, source links and the index also work without JS. */
(() => {
  const book = document.querySelector('[data-weekly-reader]');
  if (!book) return;
  const jumpToUpdate=()=>{
    if(!/^#update-[a-f0-9]{18}$/.test(location.hash))return;
    const update=document.getElementById(location.hash.slice(1));
    if(!update)return;
    update.open=true;
    requestAnimationFrame(()=>update.scrollIntoView({block:'start'}));
  };
  window.addEventListener('hashchange',jumpToUpdate);
  window.addEventListener('pageshow',jumpToUpdate);
  jumpToUpdate();
  const article=book.querySelector('#story'),archive=document.getElementById('archive');
  const topic=new URLSearchParams(location.search).get('topic');
  const dateList=book.querySelector('.wr-issue'),timeline=book.querySelector('.wr-timeline');
  const byDate=book.querySelector('.wr-by-date'),byTopic=book.querySelector('.wr-by-topic');
  if(archive && topic && topic!==article.dataset.subject){
    // Older topic bookmarks point to reports.html?topic=... . Resolve to the latest real issue.
    const latest=[...archive.querySelectorAll('li[data-topic]')].find(n=>n.dataset.topic===topic);
    if(latest){
      const url=new URL(latest.firstElementChild.href);
      url.searchParams.set('topic',topic);
      location.replace(url.href);
      return;
    }
  }
  const historical=topic===article.dataset.subject;
  dateList.hidden=historical;
  timeline.hidden=!historical;
  (historical?byDate:byTopic).removeAttribute('aria-current');
  (historical?byTopic:byDate).setAttribute('aria-current','true');
  const active=historical?timeline:dateList;
  for(const select of book.querySelectorAll('.wr-picker select')){
    select.addEventListener('change',()=>location.assign(select.value));
    window.addEventListener('pageshow',()=>{select.selectedIndex=[...select.options].findIndex(o=>o.defaultSelected);});
  }
  // Prefer breaks at punctuation for short Chinese headlines when both clauses fit on a line.
  for(const title of [article.querySelector('h1'),...active.querySelectorAll('.wr-list strong')]){
    const chunks=title.textContent.split(/(?<=[，、；])(?=.)/u);
    if(chunks.length===1 && title.textContent.endsWith('？')){
      const split=title.textContent.search(/(?<![智功性技])能(?![力源])|需要|是否|还会|可以|如何|为什么/u);
      if(split>=4)chunks.splice(0,1,title.textContent.slice(0,split),title.textContent.slice(split));
    }
    if(chunks.length!==2 || chunks.some(c=>c.length<4 || c.length>17))continue;
    title.replaceChildren(...chunks.map(t=>{
      const s=document.createElement('span');
      s.className='wr-phrase';
      s.textContent=t;
      return s;
    }));
  }
  const list=active.querySelector('ol');
  const current=list.querySelector('[aria-current="page"]');
  if(current){
    const pos=current.getBoundingClientRect(),box=list.getBoundingClientRect();
    if(list.scrollWidth>list.clientWidth)list.scrollLeft+=pos.left-box.left-(box.width-pos.width)/2;
    if(list.scrollHeight>list.clientHeight && pos.bottom>box.bottom)list.scrollTop+=pos.top-box.top-50;
    const older=current.parentElement.nextElementSibling?.querySelector('a');
    const newer=current.parentElement.previousElementSibling?.querySelector('a');
    if(older||newer){
      const links=document.createElement('div');
      links.className='wr-next';
      for(const [a,label] of [[newer,historical?'新一期':'上一篇'],[older,historical?'上一期':'下一篇']]){
        if(!a)continue;
        const link=a.cloneNode(true);
        if(a===older)link.className='wr-older';
        link.querySelector('span').textContent=label+'　'+a.querySelector('span').textContent;
        links.append(link);
      }
      article.append(links);
    }
  }
  const edges=()=>{
    list.classList.toggle('wr-fade-start',list.scrollLeft>1);
    list.classList.toggle('wr-fade-end',list.scrollWidth-list.clientWidth-list.scrollLeft>1);
  };
  edges();
  list.addEventListener('scroll',edges,{passive:true});
  window.addEventListener('resize',edges);
  if(!archive){
    const browse=book.querySelector('.wr-browse');
    const destination=new URL(browse.href);
    if(historical)destination.searchParams.set('mode','topic');
    browse.href=destination.href;
    return;
  }
  const search=archive.querySelector('input'),subject=archive.querySelector('select');
  const status=archive.querySelector('[role=status]'),groups=[...archive.querySelectorAll('.wr-week')];
  const items=[...archive.querySelectorAll('li[data-topic]')];
  const normalize=s=>s.normalize('NFKC').toLowerCase().replace(/\s+/g,'');
  const queryParam=new URLSearchParams(location.search).get('q');
  if(queryParam)search.value=queryParam;
  const originals = new Map(items.map(el=>[el,normalize(el.textContent)]));
  const content = new Map();
  const returnTo=new URLSearchParams(location.search).get('read');
  const returnLink=items.find(el=>el.querySelector('a').getAttribute('href')==='report-'+returnTo+'.html');
  if(returnLink){
    const dest=new URL(returnLink.querySelector('a').href);
    if(new URLSearchParams(location.search).get('mode')==='topic')dest.searchParams.set('topic',returnLink.dataset.topic);
    archive.querySelector('[aria-label="返回阅读"]').href=dest;
  }
  let loading=false, loaded=false, failed=false;
  async function fullText(){
    if(loading||loaded||failed)return;
    loading=true;
    try{
      const response=await fetch('records/answer-research.json');
      if(!response.ok)throw Error();
      const records=await response.json();
      for(const el of items){
        const key=el.querySelector('a').getAttribute('href').slice(7,-5);
        const r=records[key];
        if(!r)continue;
        const lines=[r.title,r.reading_lead,r.summary,...(r.body||[]).flatMap(s=>[s.heading,...s.paragraphs]),...(r.events||[]).flatMap(e=>[e.company,e.title,e.summary])];
        content.set(el,lines.filter(Boolean).map(s=>[normalize(s),s]));
      }
      loaded=true;
    }catch{failed=true;}
    loading=false;
    filter();
  }
  function filter(){
    const query=normalize(search.value);
    if(query && !loaded)fullText();
    let count=0;
    for(const el of items){
      const label=el.querySelector('strong');
      label.querySelector('small')?.remove();
      const inTitle=originals.get(el).includes(query);
      const match=!inTitle && content.get(el)?.find(([s])=>s.includes(query));
      el.hidden=!!((subject.value && el.dataset.topic!==subject.value) || (!inTitle && !match));
      if(el.hidden)continue;
      if(match){
        const note=document.createElement('small');
        const start=Math.max(0,match[0].indexOf(query)-22);
        note.textContent=(start?'…':'')+match[1].slice(start,start+84)+(match[1].length>start+84?'…':'');
        label.append(note);
      }
      count++;
    }
    const dates=[];
    for(const group of groups){
      group.hidden=!group.querySelector('li:not([hidden])');
      if(!group.hidden)dates.push(group.dataset.week);
    }
    const label=count?dates.length+' 期 · '+count+' 篇':loading?'正在查找正文…':'没有匹配的周报，换个关键词试试。';
    const gaps=[];
    if(!query && dates.length){
      const known=new Set(dates);
      const today=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai'}).format(new Date());
      for(let t=Date.parse(dates.at(-1))+604800000;t<Date.parse(today);t+=604800000){
        const d=new Date(t).toISOString().slice(0,10);
        if(!known.has(d))gaps.push(d.slice(5).replace('-','.'));
      }
    }
    status.textContent=label+(gaps.length?'　未收录 '+gaps.slice(-5).join('、'):'')+
      (failed && query?'　正文暂时无法载入，仅检索标题':'');
  }
  search.addEventListener('input',filter);
  subject.addEventListener('change',filter);
  function open(){
    if(location.hash!=='#archive')return;
    filter();
    archive.focus({preventScroll:true});
  }
  window.addEventListener('hashchange',open);
  window.addEventListener('pageshow',open);
  archive.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&!search.value)archive.querySelector('[aria-label="返回阅读"]').click();
  });
  open();
})();
