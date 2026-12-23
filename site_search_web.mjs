export const searchNames=async (names,round,search,save,threads=4)=>{
 const jobs=Object.entries(names); let count=0
 function parse(raw) {
  const pages=[]
  for(let m of raw.matchAll(/(?:^|\n|--)([^\n]{1,300}?) \(?(https?:\/\/([a-z0-9_.-]+)[^ \n]*)\)\n[^\n]*?wordlim: \d+\]([\s\S]*?)(?=-{10,}|\n[^\n]{1,300} \(https?:\/\/[^\n]*\)\n|$)/gi)){
    const h=m[3].toLowerCase()
    if(/(^|\.)(qcc\.com|qcc\.cn|qichacha\.com|tianyancha\.com)$/.test(h))continue
    const body=m[4].replace(/Published: [^;]*;|Crawled: [^;]*;/g,'').trim()
    const refs=Array.from(body.matchAll(/(?:网址|网站|官网|官方网址|官网地址|website|visit|web site|homepage|official site)[:：\s]*(?:https?:\/\/)?([a-z0-9-]+(?:\.[a-z0-9-]+)*\.[a-z]{2,20})\b/gi),v=>v[1].toLowerCase())
    pages.push([m[1].replace(/^-+/,'').trim().slice(0,128),m[2],body.slice(0,350),refs])
  }
  return pages
 }
 async function worker(){
   while(jobs.length){
    const [id,{name,legal}]=jobs.shift()
    const zh=/[一-龥]/.test(name+legal)
    const clean=name.replace(/[, ]+(inc\.?|incorporated|corp\.?|ltd\.?|limited|llc|gmbh|sas|ab|b\.v\.|s\.r\.l\.)$/i,'')
    const query=(zh?[legal+' 官网 公司 产品 -site:qcc.com',name+' 官网 关于我们 产品 联系我们 -site:qcc.com','"'+name+'" "官方网址" OR "公司官网" OR "官方网站" -site:qcc.com']:[legal+' official website company products',clean+' official site About us', '"'+legal+'" legal privacy terms company website'])[round]
    let pages=[];try{pages=parse(String(await search({search_query:[{q:query}],response_length:'medium'})))}catch{}
    save(id,{query,pages});count++
   }
 }
 await Promise.all(Array.from({length:threads},worker))
 return count
}
