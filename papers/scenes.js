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
  a+=path('M148 144 H216',teal,2,true);
  if(s===2){
    a+=path('M135 208 V229 H474 V167',blue,2,true);
    a+=label(284,252,'从决定记录独立出题 · 察觉未测',ink,16);
  }else{
    a+=path('M342 144 H400',gray,2);
    a+=label(280,251,'会话与日志也可提供线索 · 察觉未测',ink,16);
  }
  a+=box(475,144,s===2?'能复述吗？':'1 次异议',s===2?blue:ink,134);
  if(s===0)a+=path('M19 51 H146 V235 H19 Z',blue,2,true);
  if(s===1)a+=path('M217 51 H346 V235 H217 Z',teal,2,true);
  if(s===2)a+=label(474,103,'理解率未知',blue,16);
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
  return [a,s===0?'实测 · 跨任务的整项通过率，与下方玩具数量无关':s===1?`收拾 ${v} 件 · 少一件就未通过`:`教学假设 · 无重试 · 0.95 的 ${v} 次方 ≈ ${(100*rate).toFixed(1)}%`];
};
scenes['rt2']=(s,v,lag=0)=>{
  const bin=Math.min(255,Math.floor((v+10)*256/20)),x=(bin+.5)*20/256-10;
  const offset=s===2?[0,.8,2][lag]:0, scale=18;
  const target=280+v*scale, grip=280+(s===2?x*scale:0);
  let a=label(280,28,['相机观察 · 靠近杯子','动作词元  '+bin,'执行时刻 · 动作编码范围 −10 至 +10 cm'][s],blue,20);
  a+=path('M50 204 H510',gray);
  for(let i=-10;i<=10;i++){
    const px=280+i*scale;
    a+=path(`M${px} 204 v${i%5?5:12}`,gray);
    if(!(i%5))a+=label(px,235,i+'',ink,16);
  }
  if(s===2){
    const end=280+10*scale;
    a+=path(`M${end} 204 h${scale*2} v12 m-${scale} -12 v5`,teal);
    a+=label(end+scale*2,235,'12',teal,16);
  }
  a+=label(535,235,'cm',ink,15);

  const slide=offset&&!quiet.matches?`<animateTransform attributeName="transform" type="translate" from="${-offset*scale} 0" to="0 0" dur=".85s" fill="freeze"/>`:'';
  a+=`<g transform="translate(${offset*scale} 0)"><g>`+slide+path(`M${target+16} 161 q24 0 11 13 h-10`,teal,4);
  a+=`<path d="M${target-22} 147 h44 l-6 55 h-32 Z" fill="${teal}"/>`;
  a+='</g></g>';
  if(s===2){
    a+=`<path d="M${target} 142 V204" stroke="${gray}" stroke-width="3" stroke-dasharray="5 3"/>`;
    a+=label(280,264,'拍摄 '+v+' cm　→　执行 '+(v+offset).toFixed(1)+' cm',teal,17);
  }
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
  if(s===2)return [a,`第 ${bin} 格 · 量化误差 ${(Math.abs(v-x)*10).toFixed(3)} mm　执行总偏差 ${(Math.abs(v+offset-x)*10).toFixed(3)} mm`];
  return [a,`第 ${bin} 格　→　还原 ${x.toFixed(3)} cm　·　量化误差 ${Math.abs(v+offset-x).toFixed(3)} cm`];
};
scenes['moe']=(s,v,replace=0)=>{
  const weights=[[.52,.26,.15,.07],[.08,.19,.25,.48],[.32,.11,.40,.17]][v];
  if(s===0){
    let sketch=label(280,26,'只比较路由部分 · 总宽度不变',ink,18);
    for(let i=0;i<2;i++){
      const x=143+i*274;
      sketch+=box(x,77,'宽专家 '+(i+1),ink,236);
      for(let j=0;j<2;j++){
        const half=x+(j?62:-62);
        sketch+=path('M'+x+' 99 L'+half+' 157',blue,2,true);
        sketch+=box(half,179,'半宽 '+(i*2+j+1),blue,112);
      }
    }
    sketch+=label(280,242,'2 选 1 有 2 种组合　→　4 选 2 有 6 种组合',teal);
    return [sketch,'每次激活总宽度的一半 · 实际选择由路由分数决定'];
  }
  if(s===1)replace=0;
  const top=[0,1,2,3].sort((a,b)=>weights[b]-weights[a]).slice(0,replace?3:2);
  const total=top.reduce((sum,i)=>sum+weights[i]*(2*i+2),replace?1:3);
  let a='';
  for(let i=-1;i<4;i++){
    const x=60+(i+1)*110, c=i===-1?(replace?gray:teal):top.includes(i)?blue:gray;
    a+=path(`M280 50 C280 78 ${x} 66 ${x} 109`,c,2,c!==gray);
    if(c!==gray)a+=path(`M${x} 151 C${x} 204 280 185 280 225`,c,2,s===2);
    a+=box(x,130,i===-1?'共享':'专家 '+(i+1),c,92);
    a+=rect(x-32,156,64,24,'#f5f8ff')+label(x,168,i===-1?(replace?'关闭':'常开'):weights[i].toFixed(2),c===gray?'#536278':c);
  }
  a+=box(280,29,['河岸','利率','涨潮'][v],ink,112)+box(280,242,'输出  '+total.toFixed(2),blue,148);
  if(s===2)a+=label(467,223,replace?'4 选 3':'4 选 2',blue);
  if(s===1)a+=label(467,223,'按得分排序',blue);
  return [a,(replace?'1 + ':'1 + 2 + ')+top.map(i=>weights[i].toFixed(2)+' × '+(2*i+2)).join(' + ')+' = '+total.toFixed(2)];
};

// Cloud editions use a fixed drawing vocabulary. No external HTML, expressions or URLs.
function illustrate(frame,choice){
  const {values,caption,result}=frame.cases[choice];
  const coords={
    fork:[[81,134],[275,82],[275,194],[475,134]],
    merge:[[86,78],[86,192],[284,135],[476,135]],
    loop:[[142,79],[418,79],[418,194],[142,194]],
    pipeline:[[77,85],[216,181],[348,85],[486,181]]
  };
  const edges={fork:[[0,1],[0,2],[1,3],[2,3]],merge:[[0,2],[1,2],[2,3]],
      loop:[[0,1],[1,2],[2,3],[3,0]],pipeline:[[0,1],[1,2],[2,3]]};
  let a=label(280,25,esc(caption),ink,19);
  const peak=Math.max(...values);
  const color=v=>v===peak?teal:v===0?gray:blue;
  if(frame.kind==='scale'||frame.kind==='timeline'){
    const time=frame.kind==='timeline';
    frame.labels.forEach((t,i)=>{
      const v=values[i],y=69+i*54,c=color(v),x=158+v*3.7;
      a+=label(78,y,esc(t),ink)+rect(158,y-7,370,14,'#dce5f6');
      if(time)a+=path(`M158 ${y} H${x}`,c,3,true)+dot(x,y,7,c);
      else a+=rect(158,y-7,3.7*v,14,c)+path(`M158 ${y} H${x}`,'#ffffffa6',1,v>0);
    });
  }else{
    const points=coords[frame.kind];
    for(const [i,j] of edges[frame.kind]){
      const [x,y]=points[i],[u,v]=points[j],weight=Math.min(values[i],values[j]);
      const c=weight===0?gray:weight>=60?teal:blue;
      a+=path(`M${x} ${y} L${u} ${v}`,c,1+weight/30,weight>0);
    }
    points.forEach(([x,y],i)=>{
      const v=values[i],c=color(v);
      a+=rect(x-61,y-27,122,54,'white',c,8)+label(x,y-3,esc(frame.labels[i]),ink,17);
      a+=rect(x-49,y+14,98,4,'#e6edf8')+rect(x-49,y+14,.98*v,4,c);
    });
    a+=label(280,252,'色条表示相对强度 · 示意',ink,15);
  }
  return [a,result];
}

scenes['transformer']=(step,v)=>{
  const scores=[2,0,v,-2],values=[2,1,8,0],ex=scores.map(x=>Math.exp(x/2));
  const weights=ex.map(x=>x/ex.reduce((a,b)=>a+b)), contributions=weights.map((w,i)=>w*values[i]);
  let a='';
  for(let i=0;i<4;i++){
    const x=73+i*138, c=i===2?teal:blue;
    a+=path(`M280 58 Q${x} 80 ${x} 132`,c,step===0?2:1+9*weights[i],true);
    a+=box(x,153,['小猫','追着','毛球','它'][i],c,107);
    a+=label(x,199,['点积 '+scores[i],(weights[i]*100).toFixed(1)+'%','值 '+values[i]][step],c,19);
    if(step===1)a+=rect(x-53,222,106,12,'#d7e1f6')+rect(x-53,222,106*weights[i],12,c);
    if(step===2)a+=label(x,236,'贡献 '+contributions[i].toFixed(2),ink,17);
    if(step===0)a+=label(x,236,'÷ 2 → '+scores[i]/2,ink);
  }
  a+=box(280,39,'“它”的查询',ink,156);
  return [a,[`毛球的分数  ${v} ÷ √4 = ${v/2}`,`毛球分到 ${(weights[2]*100).toFixed(1)}% · 四项总和 100%`,
    `加权读出  ${contributions.reduce((a,b)=>a+b).toFixed(3)} · 毛球贡献 ${contributions[2].toFixed(3)}`][step]];
};
scenes['diffusion-policy']=(s,v)=>{
  const x=v/10,p=1/(1+Math.exp(-2*x/.36)),m=2*p-1;
  const curve=z=>`M56 129 Q280 ${129-184*z} 504 129`;
  let a=label(280,16,'上绕  +1',teal,16)+label(280,241,'下绕  −1',blue,16);
  a+=rect(246,97,68,64,'#e0bba6','#a56239')+label(280,130,'障碍','#743b1a',16);
  for(const sign of [-1,1])a+=path(curve(sign),sign===1?teal:blue,s===1?1+(sign===1?p:1-p)*7:2,s<2);
  const z=s===0?0:s===1?x:m,touches=Math.abs(z)*92*(1-(34/224)**2)<=32,c=touches?'#b54622':ink;
  if(s===2){
    a+=`<path d="${curve(z)}" fill="none" stroke="${c}" stroke-dasharray="6 6" stroke-width="3"/>`;
    const t=.34;
    a+=path(`M56 129 Q${56+224*t} ${129-184*z*t} ${56+448*t} ${129-368*z*t*(1-t)}`,c,5,true);
  }else a+=path(curve(z),c,3,true);
  a+=dot(56,129,7,ink)+dot(504,129,7,ink)+label(53,155,'起点')+label(506,155,'目标');
  if(s===0)a+=label(163,110,'平均路线',c);
  if(s===2)a+=label(280,265,'实线执行 · 虚线暂缓',ink,15);
  return [a,[`示范均值 0 · 待去噪偏移 x = ${x.toFixed(1)}`,
    `上绕 ${(100*p).toFixed(1)}% · 下绕 ${(100-100*p).toFixed(1)}%`,
    `条件均值 ${m.toFixed(3)} · ${touches?'中心线触及障碍':'中心线绕开障碍'}`][s]];
};

scenes['j-space']=(s,v)=>{
  const [question,before,after,rate,n]=[
    ['这段文字用的是什么语言？','西班牙语','法语',100,8],
    ['用这门语言怎么说「你好」？','Hola','Bonjour',100,4],
    ['请接着写下去','用西语续写','用西语续写',13,8],
    ['中途换过语言吗？','是','是',13,8]
  ][v];
  const swapped=s>0, changed=before!==after;
  let a=label(280,24,question,ink,21);
  for(let i=0;i<6;i++)a+=rect(107+58*i,51,53,9,v===3&&i===3?teal:blue);
  a+=label(280,81,v===3?'西语段落中插入一句法语':'西班牙语段落',ink,16);
  const mid=swapped?'法语':'西班牙语';
  for(const [i,y] of [141,226].entries()){
    const c=i&&swapped?teal:blue;
    a+=label(55,y,i?'实验组':'对照组',ink,18);
    a+=box(177,y,i?mid:'西班牙语',c,132);
    a+=path('M246 '+y+' H359',c,2,s===2);
    if(s===2)a+=box(438,y,i?after:before,i&&changed?teal:blue,146);
    else a+=rect(365,y-21,146,42,'#fff',gray)+label(438,y,'？',ink,22);
  }
  if(s===1)a+=path('M113 174 Q177 200 241 174',teal,2,true);
  a+=label(303,184,s===0?'读出相同':s===1?'交换坐标':changed?'跟随交换':'行为保留',ink,17);
  return [a,s===2?'整组 · 回答跟随交换 '+rate+'%（n='+n+'）':question+'　·　'+(s?'只改内部坐标':'观察语言方向')];
};

function coordinateLab(){
  const slider=$('#swap-strength');
  const update=()=>{
    const alpha=Number(slider.value)/10, p=2-alpha, q=1+alpha;
    const x=p+.6*q, y=.8*q;
    const coords=(...v)=>'('+v.map(n=>Number(n.toFixed(2))).join(', ')+')';
    $('#swap-number').textContent='α = '+alpha.toFixed(1);
    $('#swap-data').textContent='坐标 '+coords(p,q)+'　→　h′ '+coords(x,y,3);
    const pos=(u,v)=>[38+91*u,254-91*v];
    const [cx,cy]=pos(x,y),[ax,ay]=pos(p,0);
    const line=(a,b,c,w=2)=>path('M'+a.join(' ')+' L'+b.join(' '),c,w);
    $('#swap-plane').innerHTML=
      line(pos(0,0),pos(3.3,0),gray)+line(pos(0,0),pos(1.92,2.56),gray)+
      label(351,252,'A',blue)+label(215,14,'B',teal)+
      line(pos(2.6,.8),pos(1.8,2.4),gray)+
      line(pos(0,0),[ax,ay],blue,5)+line([ax,ay],[cx,cy],teal,5)+
      [0,1,2].map(i=>dot(...pos(2.6-.4*i,.8+.8*i),4,ink)).join('')+
      dot(cx,cy,8,blue)+label(415,72,'平面外的分量',ink,19)+
      label(415,116,'3',teal,38)+label(415,166,alpha===0?'原始状态':alpha===1?'恰好对调':alpha===2?'双倍干预':alpha<1?'交换途中':'越过终点',ink,19);
  };
  slider.oninput=update;update();
}

function reflectionLab(){
  const buttons=[...document.querySelectorAll('[data-benchmark]')];
  function update(i){
    buttons.forEach((b,j)=>b.setAttribute('aria-pressed',i===j));
    // Integer hundredths keep differences aligned with the rounded figure labels.
    const [base,trained,goneBase,goneTrained]=i?[38,5,48,23]:[25,7,25,22];
    const fmt=n=>(n/100).toFixed(2);
    const bar=(text,n,c)=>'<div class="jbar"><span>'+text+'</span><div><div style="width:'+n+'%;background:'+c+'"></div></div><b>'+fmt(n)+'</b></div>';
    const pair=(name,b,t)=>'<strong>'+name+'　·　差距 '+fmt(b-t)+'</strong>'+bar('基线',b,ink)+bar('训练版',t,teal);
    $('#score-bars').innerHTML=pair('保留方向',base,trained)+pair('消融后',goneBase,goneTrained)+
      '<p>训练优势缩小 '+fmt(base-trained-goneBase+goneTrained)+'　·　'+(i?'100 个情境，63 个候选词':'27 份记录，176 个候选词')+'</p>';
  }
  buttons.forEach((b,i)=>b.onclick=()=>update(i));update(0);
}
