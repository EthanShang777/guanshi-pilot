const rows=JSON.parse(document.getElementById('edition').textContent);
const view=document.querySelector('#study'),tools=document.querySelector('#filters');
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const link=(url,t,cl='')=>'<a class="'+cl+'" rel="noreferrer noopener" target="_blank" href="'+esc(url)+'">'+esc(t)+' ↗</a>';
const params=new URLSearchParams(location.search),pageSize=16;
function href(fields){
  const copy=new URLSearchParams(params);
  for(const [k,v] of Object.entries(fields)) v?copy.set(k,v):copy.delete(k);
  return '?'+copy.toString();
}
const detailLink=r=>'briefings.html'+href({id:r.key});
const analysisLink=r=>r.url==='https://www.anthropic.com/research/global-workspace'?'<a href="papers.html?id=j-space">J-space 交互解读</a>':'';
const hasWeb=r=>!r.url.endsWith('.pdf')&&!(r.company==='Anthropic'&&r.kind==='系统卡');
const translated=r=>'https://translate.google.com/translate?sl=auto&tl=zh-CN&u='+encodeURIComponent(r.url);
const dateLabel=r=>(r.updated?'更新于 ':'')+r.date;
function select(key,title,items){
  return '<select aria-label="'+title+'" id="report-'+key+'" data-filter="'+key+'"><option value="">全部'+title+'</option>'+
    [...new Set(items)].map(x=>'<option'+(params.get(key)===x?' selected':'')+'>'+esc(x)+'</option>').join('')+'</select>';
}
function init(){
  if(!params.has('kind'))params.set('kind','报告与数据');
  tools.innerHTML=select('company','公司',rows.map(r=>r.company))+select('kind','类型',['报告与数据','研究报告','系统卡','数据发布','技术文章','研究论文'])+
    select('topic','方向',rows.map(r=>r.topic).filter(x=>x!=='系统卡'))+
    '<input type="search" aria-label="搜索报告" id="report-q" placeholder="中文、英文或年份" value="'+esc(params.get('q')||'')+'">';
  const update=(k,v)=>{
    params.set(k,v);params.delete('page');params.delete('id');
    history.replaceState(null,'','?'+params.toString());list();
  };
  tools.onchange=e=>{if(e.target.dataset.filter)update(e.target.dataset.filter,e.target.value)};
  document.querySelector('#report-q').oninput=e=>update('q',e.target.value);
  list();
}
function list(){
  const query=(params.get('q')||'').toLowerCase().trim().split(/\s+/);
  const match=rows.filter(r=>['company','kind','topic'].every(k=>{
    const v=params.get(k);
    if(k==='kind'&&v==='报告与数据')return ['研究报告','数据发布','系统卡'].includes(r.kind);
    return !v||v===r[k];
  })&&query.every(q=>[r.zh,r.title,r.guide,r.date,r.company].join(' ').toLowerCase().includes(q)));
  const pages=Math.ceil(match.length/pageSize),n=Math.min(pages,Math.max(1,parseInt(params.get('page'),10)||1));
  view.innerHTML='<div class="archive-total"><b>'+match.length+' 条</b><span>中文导读由 AI 生成，全文以发布方原版为准</span></div>'+
   (pages?match.slice((n-1)*pageSize,n*pageSize).map(r=>{
    const target=esc(detailLink(r));
    return '<section class="entry"><div class="meta"><strong>'+esc(r.company)+'</strong><time>'+esc(dateLabel(r))+'</time><small>'+esc(r.kind+(r.topic===r.kind?'':' · '+r.topic))+'</small></div><div><h2><a href="'+target+'">'+esc(r.zh)+'</a></h2><p>'+esc(r.guide)+'</p></div><div class="actions">'+
     analysisLink(r)+(hasWeb(r)?link(translated(r),'中文阅读','read-primary'):'<a href="'+target+'" class="read-primary">在线阅读</a>')+
     (r.pdf&&hasWeb(r)?'<a href="'+target+'">原版 PDF</a>':'')+link(r.url,'官方原文')+'</div></section>';
   }).join(''):'<div class="none">没有符合条件的报告。<a href="briefings.html?kind=">查看全部</a></div>')+
   (pages>1?'<div class="pagination">'+(n>1?'<a href="'+esc(href({page:n-1}))+'">上一页</a>':'')+n+' / '+pages+(n<pages?'<a href="'+esc(href({page:n+1}))+'">下一页</a>':'')+'</div>':'');
}
function detail(r){
  document.title=r.zh+' · 观势报告';
  view.innerHTML='<div class="report-detail"><a class="report-back" href="briefings.html'+esc(href({id:null}))+'">← 报告目录</a>'+
    '<div class="byline">'+esc([r.company,dateLabel(r),r.kind].join('　·　'))+'</div><h1>'+esc(r.zh)+'</h1><p class="report-title" lang="en">'+esc(r.title)+'</p>'+
    '<p class="lead">'+esc(r.guide)+'</p><div class="report-actions">'+
    analysisLink(r)+(hasWeb(r)?link(translated(r),'中文阅读全文','read-primary'):'')+
    (r.pdf?'<button id="pdf-cn">按页翻译</button>'+link(r.pdf,'原版 PDF'):'')+
    (r.pdf!==r.url?link(r.url,'官方原文'):'')+'</div>'+
    '<div class="report-note">AI 中文导读。'+(hasWeb(r)?'中文网页由 Google 翻译打开。':'')+(r.pdf?'按页翻译需浏览器支持本地翻译，首次使用可能需下载语言包。':'')+'</div>'+
    (r.pdf?'<div id="notice" role="status"></div><div id="translated" hidden><div id="page-tools"><button id="prev">上一页</button><input aria-label="页码" id="page-no" type="number" min="1" value="1"><span id="pages"></span><button id="next">下一页</button></div><div id="translation"></div></div><iframe loading="lazy" title="官方 PDF 原文" referrerpolicy="no-referrer" src="'+esc(r.pdf)+'"></iframe>':'')+'</div>';
  if(r.pdf)pdfReader(r.pdf);
}
function pdfReader(url){
  const by=id=>document.getElementById(id),btn=by('pdf-cn'),box=by('translated'),notice=by('notice');
  let pdf,translator,version=0;
  async function page(n){
    const current=++version;
    const index=Math.min(pdf.numPages,Math.max(1,Math.floor(n)||1));
    by('page-no').value=index;by('prev').disabled=index<=1;by('next').disabled=index>=pdf.numPages;
    notice.textContent='正在翻译第 '+index+' 页…';by('translation').textContent='';
    try{
      const source=await pdf.getPage(index),content=await source.getTextContent();
      if(version!==current)return;
      let parts=[],buf='';
      for(const item of content.items){
        if(!item.str)continue;
        buf+=item.str+(item.hasEOL?' ':'');
        if(buf.length>650||item.hasEOL&&/[.!?]$/.test(item.str)&&buf.length>160){parts.push(buf);buf=''}
      }
      if(buf.trim())parts.push(buf);
      if(!parts.length)throw Error('empty');
      for(const t of parts){
        if(version!==current)return;
        const cn=await translator.translate(t.trim());
        if(version!==current)return;
        by('translation').textContent+=cn+'\n\n';
      }
      notice.textContent='本地机译 · 图表、公式和双栏顺序请核对下方原版。';
    }catch{if(version===current)notice.textContent='本页文字无法完整提取或翻译，请核对下方原版。'}
  }
  if(!window.Translator){
    btn.remove();notice.textContent='当前浏览器不支持本地翻译，可直接阅读官方 PDF。';return;
  }
  btn.onclick=async()=>{
    if(pdf){box.hidden=!box.hidden;btn.textContent=box.hidden?'按页翻译':'收起译文';notice.hidden=box.hidden;return}
    btn.disabled=true;
    try{
      notice.textContent='正在准备本地翻译…';
      const ctl=new AbortController(),timeout=setTimeout(()=>ctl.abort(),240000);
      try{translator=translator||await Translator.create({sourceLanguage:'en',targetLanguage:'zh',signal:ctl.signal,monitor:m=>m.addEventListener('downloadprogress',e=>notice.textContent='下载语言包 '+Math.round(e.loaded*100)+'%')});}finally{clearTimeout(timeout)}
      const prefix='https://cdn.jsdelivr.net/npm/pdfjs-dist@6.5.438/build/';
      const engine=await import(prefix+'pdf.mjs');
      engine.GlobalWorkerOptions.workerSrc=prefix+'pdf.worker.mjs';
      pdf=await engine.getDocument({url,withCredentials:false,isEvalSupported:false,disableAutoFetch:true,disableStream:true}).promise;
      box.hidden=false;btn.textContent='收起译文';
      by('pages').textContent='/ '+pdf.numPages;
      by('page-no').max=pdf.numPages;
      by('page-no').onchange=e=>page(Number(e.target.value));
      by('next').onclick=()=>page(Number(by('page-no').value)+1);
      by('prev').onclick=()=>page(Number(by('page-no').value)-1);
      await page(1);
    }catch{notice.textContent='本地翻译或原版文档未能加载。请先阅读下方官方原文。'}
    finally{btn.disabled=false}
  };
  // Auto-read only if the user already has the language pack. Installation needs a click.
  if(typeof Translator.availability==='function'){
    Translator.availability({sourceLanguage:'en',targetLanguage:'zh'}).then(status=>{
      if(status==='available'&&!translator&&!btn.disabled)btn.click();
      if(status==='unavailable'){btn.remove();notice.textContent='当前设备未提供中英文翻译，请阅读下方原版。'}
    }).catch(()=>{});
  }
  window.addEventListener('pagehide',e=>{if(!e.persisted){version++;translator?.destroy();pdf?.destroy()}});
}
const selected=rows.find(r=>r.key===params.get('id'));
if(selected)detail(selected);else init();
