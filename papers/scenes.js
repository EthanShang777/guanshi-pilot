// Each scene returns [SVG geometry, live readout]. Labels are local constants.
const scenes = Object.create(null);
const blue='#203de1', teal='#087963', gray='#a7b8d5', ink='#172339';
const rect=(x,y,w,h,fill='white',stroke='none',r=6)=>
  `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" stroke="${stroke}" fill="${fill}"/>`;
const dot=(x,y,r,c)=>`<circle cx="${x}" cy="${y}" r="${r}" fill="${c}"/>`;
const label=(x,y,t,c=ink,size=17)=>`<text x="${x}" y="${y}" fill="${c}" font-size="${size}">${t}</text>`;
const box=(x,y,t,c=blue,w=128)=>rect(x-w/2,y-21,w,42,c)+label(x,y,t,'white');
const quiet=matchMedia('(prefers-reduced-motion: reduce)');
function path(d,c=blue,w=2,active=false){
  const flow=active&&!quiet.matches?`<circle r="4.5" fill="${c}"><animateMotion path="${d}" dur="1.9s" repeatCount="indefinite"/></circle>`:'';
  return `<path d="${d}" stroke="${c}" stroke-width="${w}" stroke-linecap="round" fill="none"/>`+flow;
}
scenes['oversight']=(s,v)=>{
  let a=label(85,33,'决定记录')+label(281,33,'最终答复')+label(472,33,s===2?'独立测验':'后续异议');
  for(let i=0;i<10;i++){
    const x=58+(i%2)*52,y=70+Math.floor(i/2)*37,seen=i<v;
    a+=rect(x-18,y-13,36,26,blue)+label(x,y,i+1,'white',16);
    a+=rect(x+178,y-13,36,26,seen?teal:'#e3e9f4')+label(x+196,y,seen?'✓':'–',seen?'white':'#516280');
  }
  a+=path('M148 144 H216',teal,2,true)+path('M342 144 H400',s===2?blue:gray,2,s===2);
  a+=box(475,144,s===2?'能复述吗？':'1 次异议',s===2?blue:ink,134);
  if(s===0)a+=path('M19 51 H146 V235 H19 Z',blue,2,true);
  if(s===1)a+=path('M217 51 H346 V235 H217 Z',teal,2,true);
  a+=label(85,256,'10 项')+label(281,256,v+' 项可见',teal)+label(475,256,s===2?'理解率未知':'10%',blue);
  return [a,`披露 ${v*10}% · 未披露 ${10-v} 项 · 异议 1 / 10`];
};
scenes['claude-rct']=(s,v)=>{
  let a=box(280,33,'入组 1,208 人',ink,166);
  const c=v?teal:gray,d=v?gray:teal;
  a+=path('M270 55 C270 103 103 70 103 160',c,2,!!v)+path('M300 55 Q300 76 370 85',blue,2,true);
  a+=box(370,102,'随机分配 960 人',blue,184);
  a+=path('M355 123 L283 166',d,2,!v)+path('M400 123 L458 166',blue,2,true);
  a+=box(103,181,'早期使用 248',c,150)+box(283,181,'获赠 400',d)+box(458,181,'对照 560',blue);
  if(s>0)a+=path(`M${v?103:283} 207 v13 H458 v-13`,teal,2,true);
  a+=label(s===0||v?278:370,250,s===0?'248 + 400 + 560 = 1,208':s===2?(v?'投稿或公开更多 · 观察相关':'未检出显著增加'):(v?'存在自选择差异':'来自同一次随机分配'),teal);
  return [a,v?'主动使用者 vs 对照组　·　两组的起点可能不同':'新项目多 14% · 投稿或公开数量未显著增加'];
};
scenes['helix']=(s,v)=>{
  const rate=Math.pow(.95,v);
  let a=box(135,36,'随机初始化',ink,162)+box(425,36,'Index 预训练',blue,162);
  a+=path('M135 57 V76 H425 V57 M280 76 V101',blue,2,true)+label(280,118,'相同任务训练 · 陌生住家',blue);
  const left=280-(v-1)*16;
  for(let i=0;i<v;i++){
    const x=left+i*32;
    a+=rect(x-11,158,22,23,i%2?blue:teal,'none',4)+dot(x-5,154,3,i%2?blue:teal)+dot(x+5,154,3,i%2?blue:teal);
  }
  if(s===2){
    a+=rect(43,211,474,13,'#dbe3f4')+rect(43,211,474*rate,13,teal);
  }else if(s===1){
    a+=label(280,223,'逐个收拾 · 不能漏掉任何一件',teal,18);
  }else{
    a+=box(135,222,'实测成功 9%',ink,162)+box(425,222,'实测成功 56%',blue,162);
  }
  if(s===2)a+=label(280,252,`全程通过的概率  ${(100*rate).toFixed(1)}%`,teal,19);
  if(s>0)a+=path('M44 193 H516',blue,1.5,true);
  return [a,`教学假设 · 无重试 · 0.95 的 ${v} 次方 ≈ ${(100*rate).toFixed(1)}%`];
};
scenes['rt2']=(s,v)=>{
  const bin=Math.min(255,Math.floor((v+10)*256/20)),x=(bin+.5)*20/256-10;
  const target=280+v*21, grip=280+(s===2?x*21:0);
  let a=label(280,28,['相机观察 · 靠近杯子','动作词元  '+bin,'下一帧 · 重新观察'][s],blue,20);
  a+=path('M50 204 H510',gray);
  for(let i=-10;i<=10;i++){
    const px=280+i*21;
    a+=path(`M${px} 204 v${i%5?5:12}`,gray);
    if(!(i%5))a+=label(px,235,i+'',ink,16);
  }
  a+=label(535,235,'cm',ink,15)+path(`M${target+16} 161 q24 0 11 13 h-10`,teal,4);
  a+=`<path d="M${target-22} 147 h44 l-6 55 h-32 Z" fill="${teal}"/>`;
  a+=path('M45 65 H515',gray,8);
  const travel=s===2&&!quiet.matches?`<animateTransform attributeName="transform" type="translate" from="${280-grip} 0" to="0 0" dur=".85s" fill="freeze"/>`:'';
  a+='<g>'+travel+rect(grip-24,55,48,22,ink)+path(`M${grip} 78 V105 m-30 30 v-30 h60 v30`,blue,9)+'</g>';
  if(s<2)a+=path(`M280 142 H${target}`,blue,2,true);
  if(s===1){
    const side=target>280?136:424;
    for(let i=-2;i<=2;i++){
      if(bin+i<0||bin+i>255)continue;
      a+=rect(side+i*34-16,118,32,44,i===0?blue:'#d4e0f8')+label(side+i*34,140,bin+i,i===0?'white':ink,15);
    }
    a+=label(side,181,'20 cm ÷ 256 ≈ 0.078 cm',ink,16);
  }
  return [a,`第 ${bin} 格　→　还原 ${x.toFixed(3)} cm　·　绝对误差 ${Math.abs(v-x).toFixed(3)} cm`];
};
scenes['moe']=(s,v)=>{
  const weights=[[.52,.26,.15,.07],[.08,.19,.25,.48],[.32,.11,.40,.17]][v];
  const top=[0,1,2,3].sort((a,b)=>weights[b]-weights[a]).slice(0,2);
  const total=top.reduce((sum,i)=>sum+weights[i]*(2*i+2),3);
  let a='';
  for(let i=-1;i<4;i++){
    const x=60+(i+1)*110, c=i===-1?teal:top.includes(i)?blue:gray;
    a+=path(`M280 50 C280 78 ${x} 66 ${x} 109`,c,2,c!==gray);
    if(c!==gray)a+=path(`M${x} 151 C${x} 204 280 185 280 225`,c,2,s===2);
    a+=box(x,130,i===-1?'共享':'专家 '+(i+1),c,92);
    a+=rect(x-32,156,64,24,'#f5f8ff')+label(x,168,i===-1?'常开':weights[i].toFixed(2),c===gray?'#536278':c);
  }
  a+=box(280,29,['河岸','利率','涨潮'][v],ink,112)+box(280,242,'输出  '+total.toFixed(2),blue,148);
  if(s===0)a+=label(467,223,'4 选 2',blue);
  if(s===1)a+=label(467,223,'按得分排序',blue);
  return [a,'1 + 2 + '+top.map(i=>weights[i].toFixed(2)+' × '+(2*i+2)).join(' + ')+' = '+total.toFixed(2)];
};
