// Only a typed public identity crosses the URL. Resolve all content from this edition.
async function read(stem) {
  const response = await fetch('records/' + stem + '.json', { cache: 'no-cache' });
  if (!response.ok) throw Error('暂时无法读取引用，请返回原页重试。');
  return response.json();
}
export async function publicMaterial(key) {
  if (!key) return null;
  const unavailable = '本期未收录该材料，请返回原页核对。';
  if (!/^(?:paper:[a-z0-9-]{1,96}|product:[a-f0-9]{20}|deal:[a-f0-9]{24})$/.test(key)) throw Error('材料编号无效');
  const [kind, value] = key.split(':');
  const bytes = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(key));
  const id = Array.from(new Uint8Array(bytes).slice(0,12), n => n.toString(16).padStart(2,'0')).join('');
  if (kind !== 'deal') {
    const entry = (await read('answer-material-'+id[0]))[id];
    const href = kind === 'paper' ? 'papers.html?id='+value : 'innovation.html#'+value;
    if (entry?.href !== href || entry.id !== id) throw Error(unavailable);
    return entry;
  }
  const deal = (await read('deal-'+value.slice(0,2)))[value];
  if (deal?.key !== value) throw Error(unavailable);
  const company = /^company\.html\?id=([a-f0-9]{24})$/.exec(deal.companyHref)?.[1];
  const name = deal.sharedBrand || deal.company;
  return {id, title:[name,deal.stage || '融资披露'].join(' · '), href:'deal.html?id='+value,
    date:deal.day, attribute:deal.dateKind || '融资披露',
    excerpt:[name,deal.stage,deal.amount,Array.isArray(deal.investors)?deal.investors.join('、'):''].filter(Boolean).join(' · '),
    sources:(deal.sources || []).map(item=>typeof item==='string'?{title:'披露原文',url:item}:item),
    targets:company && !deal.sharedBrand ? [{type:'company',id:company,name}] : []};
}
