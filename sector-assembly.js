export function mount(host,meta,rows){
const root=host.attachShadow({mode:'open'});
root.innerHTML=`<style>
*{box-sizing:border-box}:host{margin:0;font:14px/1.55 "Inter",-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",Arial,sans-serif;color:#101e32;--blue:#2143e5;--muted:#607089;--line:#e0e6ef;--green:#007d69;--wash:#eef3ff;background:white;font-variant-numeric:tabular-nums}
button,select,input{color:inherit;font:inherit;padding:0;background:none;border:none;cursor:pointer}a{color:inherit;text-decoration:none}svg{flex-shrink:0;width:18px;height:18px;fill:none;stroke:currentColor;stroke-linecap:round;stroke-linejoin:round;stroke-width:1.75}button,a{transition:color .14s,background .14s}button:hover,a:hover{color:var(--blue)}input{outline:0;cursor:text;min-width:0}input::placeholder{color:#788599}button:disabled{opacity:.35;cursor:default}
.flex,button,.logo,.nav,form,.pin .line,.tab,.linehead,.stat,.seg,.legend,.tag,.tools,.search,.caption{display:flex;align-items:center;gap:8px}h1,h2,h3,p{margin:0}h1,h2,h3{font-weight:650}
:host{--navy:#0c2039}:host{--blue:#214bef;--green:#00856f;--muted:#627490}
[hidden]{display:none!important}svg{display:block}i{font-style:normal}h4{margin:0}button{justify-content:center}em{font-style:normal}
.between,.title,.toggle,.mini,.toprow,.slider,.hd,.entry,.direction,.tagline,.item,.rail{display:flex;align-items:center}.between,.title,.toprow{justify-content:space-between}
.title{height:87px}.title .flex{gap:22px}#sect{font-size:28px;letter-spacing:.01em;font-weight:670;gap:12px}#sect svg{width:22px;height:22px}.hstat{font-size:15px;color:#495e7a}.hstat em{padding-inline:7px}.asof{font-size:13px;color:#6e7f96}
.toggle{border-radius:8px;gap:2px;padding:3px;background:#f0f3f9}.toggle button{height:32px;border-radius:6px;min-width:78px;padding:0 15px;font-size:14px;color:#51627d}.toggle button.sel{background:white;box-shadow:0 1px 4px #18325b24;color:var(--blue);font-weight:600}
.work{display:grid;grid-template-columns:clamp(197px,14vw,241px) minmax(0,1fr) clamp(366px,26.8vw,462px);height:clamp(765px,calc(100svh - 182px),999px);border:1px solid #d4dfea;border-radius:13px;overflow:hidden;box-shadow:0 5px 18px #142b4b04}
#tree,#info{min-height:0;display:flex;flex-direction:column;min-width:0}#tree{padding:21px 14px 10px}#tree>.between{padding:0 8px 10px}.between h3{font-size:17px;font-weight:650}#show,#clear,#find{width:28px;height:28px;color:#537094}#show:hover,#clear:hover,#find:hover{color:var(--blue);background:#eff4ff;border-radius:5px}
#systems{overflow:auto;scrollbar-width:none;flex:1}.cat{display:flex;align-items:center;justify-content:space-between;margin:20px 10px 8px;color:#79889e;font-size:12px;font-weight:500;letter-spacing:.03em}.cat:first-child{margin-top:12px}
.entry{position:relative;margin-bottom:3px;border-radius:7px;color:#293c56;padding:0 8px 0 11px;height:clamp(40px,4.63vh,50px)}.entry:hover{background:#f6f8fc}.entry.active{background:#eaf1ff;color:var(--blue);font-weight:650}.entry.active:before{content:'';background:var(--blue);width:3px;height:22px;border-radius:2px;position:absolute;left:0}
.entry>button:first-child{gap:11px;font-size:14px;justify-content:start;flex:1;height:100%;white-space:nowrap}.entry>button:first-child span,.back span{font-size:12px;color:#647996;font-weight:470;margin-left:auto;letter-spacing:0}.entry.active span{color:var(--blue)!important}.entry>button:first-child svg{width:18px;height:18px;color:#4e6686}.entry.active svg{color:var(--blue)!important}
.entry .eye{width:21px;margin-left:10px;height:100%;color:#8c9ab0;opacity:.75}.eye svg{width:15px}.entry.off{opacity:.58}.entry.off .eye{opacity:1}.back{border-top:1px solid var(--line);padding:10px 0 0}.back button{height:40px;gap:11px;width:100%;justify-content:start;color:#3f5978;padding:0 10px}.back .active{color:var(--blue)}
#wire,#pins{width:100%;height:100%;position:absolute;inset:0;z-index:1}#wire,#pins{pointer-events:none;z-index:2;overflow:visible}
.pin{pointer-events:auto;position:absolute;transform:translateY(-50%);background:#f9fcffed;border:1px solid #cddbeb;color:#1c3759;border-radius:6px;padding:6px 10px;gap:7px;white-space:nowrap;line-height:1.45;box-shadow:0 1px 3px #132c5110;font-size:clamp(12px,1.85cqw,14px);font-weight:560}
.pin em{font:500 11px ui-monospace,monospace;color:#6582ae;letter-spacing:.03em}.pin.sel,.pin:hover{color:white;background:#204bee;border-color:#204bee;box-shadow:0 3px 9px #1644f128}.pin.sel em,.pin:hover em{color:#dce9ff}
#info{padding:21px 23px 0}.cap{min-height:23px;color:#70829b;font-size:12.5px}.hd{margin-top:5px}.hd h2{font-size:24px;letter-spacing:.01em}.hd button{font-size:13px;color:#1946e0;gap:4px;font-weight:550}.hd svg{width:15px;height:15px}
#use{font-size:13.5px;color:#536780;line-height:1.7;margin:8px 0 0;min-height:45px}
.stats{display:grid;grid-template-columns:1fr 1fr 1.16fr;padding:18px 0 19px;border-bottom:1px solid var(--line)}
.stats div{padding-left:18px;border-left:1px solid var(--line);display:grid;gap:6px;align-content:start}
.stats div:first-child{border:0;padding:0}.stats span{color:#687991;font-size:12.5px}.stats b{font-size:25px;font-weight:610;line-height:1.1;letter-spacing:-.03em}.stats .inc{color:var(--green)}
#trend{padding:17px 0 4px}h4{font-size:14px;font-weight:620}#period{font-size:12px;color:#536b88}#graph svg{width:100%;height:87px;overflow:visible}#graph{margin-top:11px}#chartnumbers{display:flex;justify-content:space-between;font-size:11px;color:#72849d}
.tabs{height:44px;border-bottom:1px solid var(--line);margin-top:11px}.tabs .flex{gap:24px;height:100%}.tabs .flex button{font-size:15px;font-weight:560;color:#63758f;height:100%;border-bottom:2px solid transparent}.tabs .flex .active{color:var(--blue);border-color:var(--blue)}
#sorts{display:flex;gap:6px;flex-wrap:wrap;margin:13px 0 3px}#sorts button{font-size:12px;border-radius:5px;padding:4px 8px;color:#526783;background:#f3f6f9}#sorts .sel{background:#eaf1ff;color:var(--blue);font-weight:560}#query{border:1px solid var(--line);border-radius:6px;margin-top:8px;width:100%;padding:7px 9px;font-size:13px}
#rows{overflow:auto;flex:1;margin-top:4px;scrollbar-width:thin;scrollbar-color:#d4dfef transparent}
.row{display:grid;grid-template-columns:minmax(0,1fr) auto 15px;gap:10px;width:100%;text-align:left;padding:12px 0;align-items:center;border-bottom:1px solid var(--line)}
.row{cursor:pointer}.row a:hover{color:var(--blue);text-decoration:underline}.row button{padding:10px;margin:-10px}.row small{display:block;font-size:12.5px;color:#657a96;margin-top:4px}.row strong{font-weight:630;font-size:15.5px;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row b{text-align:right;font-weight:590;font-size:14px;max-width:149px}.row b small{font-weight:400}.row svg{width:16px;color:#7387a1}.row:hover{background:#f6f9ff}.row .fresh{color:var(--green)}.more,#inspect{font-size:13px;color:#365175;line-height:1.7;background:#f4f8ff;padding:11px;border-radius:5px}.more a,#inspect b{color:#1949df}.more .between{padding:4px 0}#inspect{margin-top:12px}
dialog{border:0;border-radius:13px;width:min(500px,93%);padding:23px;color:inherit}dialog::backdrop{background:#101d3c39}#links strong{grid-column:1/-1;font-size:12px;color:#65778e;margin-top:10px}#links{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:19px}#links a{display:flex;justify-content:space-between;background:#f3f7fc;padding:7px 12px;border-radius:6px}
.list .work{grid-template-columns:225px 1fr}.list #stage,.list #trend{display:none}.list #info{border-left:1px solid var(--line)}.list #use{min-height:0}.list .stats{max-width:560px}.list #rows{display:grid;grid-template-columns:1fr 1fr;column-gap:40px;align-content:start}
@media(max-width:1240px){.work{grid-template-columns:178px minmax(0,1fr) 328px}#info{padding-inline:16px}#tree{padding-inline:7px}.entry{padding-inline:6px}.entry>button:first-child{gap:6px;font-size:13px}.pin{padding:5px 7px;gap:5px}.pin em{display:none}.slider input{width:128px}.stats div{padding-left:10px}}
@media(max-width:865px){header{height:auto;padding:12px 0;flex-wrap:wrap;gap:14px}.nav{width:100%;justify-content:space-between}form{width:64%}.nav .now:after{bottom:-7px}.title{height:67px}.title .flex{gap:8px}.hstat,.asof{display:none}#sect{font-size:21px}.title .toggle button{padding:0 9px;min-width:0;font-size:13px}.title .toggle svg{display:none}.work{display:flex;flex-direction:column;height:auto;overflow:visible;border:0}.scene{border-radius:9px}#stage{height:min(112vw,729px);min-height:486px;border-radius:10px;border:1px solid #d4dfea}.space{inset:52px 0 72px}.toprow{inset:10px 10px auto}.mini button{width:26px;height:27px}.toprow .toggle button{min-width:52px;font-size:12px;gap:5px;padding:0 8px;height:27px}.toprow svg{width:14px;height:14px}.vertical{right:8px;bottom:0}.xyz{width:46px;left:10px;bottom:0}.slider{padding:7px 10px;gap:8px}.bottom{bottom:8px;gap:5px}.tip{font-size:11px}.pin{font-size:11px;padding:4px 5px}.pin em{display:none}#info{margin-top:12px;padding:0 5px;height:840px}#use{min-height:0}.list #rows{display:block}.list #info{border:0}#tree{display:block;padding:0}#tree>.between,.cat,.back,.eye{display:none}#systems{display:flex;overflow:auto;margin:0 0 10px}.entry{flex-shrink:0;height:32px;margin:0;padding:0 9px}.entry svg,.entry span{display:none}.entry.active:before{display:none}.nav{font-size:12.5px;gap:4px}.logo{font-size:21px}.logo i{width:21px}form{height:36px;font-size:12px}form button{padding:4px 9px;font-size:12px}}
:host{display:block;text-align:left;letter-spacing:normal}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
#footer{display:flex;justify-content:space-between;font-size:12px;color:#677b95;padding:12px 1px}
#footer svg{width:14px;height:14px}
#filterLink{width:100%;min-height:36px;color:#33579e;font-size:12px;border-top:1px solid var(--line)}
#graph svg{stroke:none}
.recent-filter{display:grid;gap:6px;text-align:left;min-height:44px}
.recent-filter b{text-decoration:underline;text-underline-offset:4px;text-decoration-thickness:1px}
.recent-filter[aria-pressed=true]{background:#eaf1ff;border-radius:5px}
#footer{flex-wrap:wrap;gap:8px}.scope-compare{color:var(--blue);font-weight:550}
.row{min-height:var(--rowh,68px);padding-block:7px}
#preview{position:absolute;inset:50% auto auto 50%;transform:translate(-50%,-50%);pointer-events:auto;mix-blend-mode:multiply;z-index:1}
#preview img{height:100%;width:100%;display:block;user-select:none}
#preview button{position:absolute;padding:0;background:none;border:1px solid transparent;border-radius:12px;cursor:pointer}
#preview button:hover,#preview button:focus-visible{background:#296bff0f;border-color:#487cff88}

#stage{position:relative;min-width:0;min-height:0;background:white;border-inline:1px solid var(--line);overflow:hidden;container-type:size}
#pins .right{right:3%}#pins .left{left:3%}
#pins button{transform:translateY(-50%);padding-block:7px}
#info{scroll-margin-top:12px}
#use{min-height:0}#use:empty{display:none}
dialog p{margin:10px 0;line-height:1.8;color:#415777}
.row .product{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
#systems button{width:100%}.hd #up{display:none}
@media(min-width:866px) and (max-width:1050px){.work{grid-template-columns:159px minmax(0,1fr) 287px}.entry>button:first-child svg{display:none}}
@container(max-width:620px){#pins button{font-size:12px;padding:6px}.right{right:2%!important}.left{left:2%!important}}
@container(max-width:430px){#pins button{font-size:11px;padding:5px 3px}.right{right:1%!important}.left{left:1%!important}}
@container(max-width:320px){#pins button{font-size:10px;padding:5px 2px}}
@media(max-width:865px){
 .work,.list .work{display:flex;flex-direction:column;height:auto;overflow:visible;border:0}
 #stage{height:min(103vw,688px);min-height:315px;border:1px solid #d4dfea}
 .app:not(.list) .hd #up{display:flex}.stats{padding:12px 0}.stats b{font-size:22px}
}
</style><div class="app">
<div class="title"><div class="flex"><button id="sect">具身智能专题 <i data-i="down"></i></button><span class="hstat"></span></div>
<div class="flex"><span class="asof">数据</span><div class="toggle"><button id="diagram" class="sel"><i data-i="box"></i>产业图谱</button><button id="list"><i data-i="list"></i>公司列表</button></div></div></div>
<div class="work">
<aside id="tree"><div class="between"><h3>技术方向</h3></div>
<div id="systems"></div>
<div class="back"><button id="all"><i data-i="grid"></i> 全部方向 <span></span></button></div>
</aside>
<section id="stage" aria-label="按机器人部位查看公司">
<div id="preview"></div><svg id="wire" aria-hidden="true"></svg><div id="pins"></div>
</section>
<section id="info">
<div class="between cap"><span id="crumb"></span><button id="clear" title="返回全部方向"><i data-i="x"></i></button></div>
<div class="between hd"><h2 id="heading" aria-live="polite"></h2><button id="up">返回图谱 ↑</button></div>
<p id="use"></p>
<div class="stats" id="stats"></div>
<div id="trend"><div class="between"><h4>融资走势</h4><select id="period" aria-label="融资走势时间范围"><option value="12">近 12 个月</option><option value="6">近 6 个月</option><option value="3">近 3 个月</option></select></div><div id="graph"></div><div id="chartnumbers"></div></div>

<div class="between tabs"><div class="flex"><button id="firms" class="active">公司</button><button id="events">融资事件</button></div>
<button id="find" title="搜索公司"><i data-i="search"></i></button></div>
<input type="search" id="query" aria-label="搜索公司或产品" placeholder="搜索公司或产品" hidden>
<div id="sorts"></div><div id="rows"></div><button id="filterLink">筛选时间、轮次及归类依据 ↗</button>
</section>
</div>
</div><dialog id="menu"><div class="between"><h3>行业与专题</h3><button id="dismiss">关闭</button></div><div id="links"></div></dialog>

<div id="footer"><button id="source">分类与统计口径 <i data-i="arrow"></i></button></div>
<dialog id="sources"><div class="between"><h3>分类与统计口径</h3><button data-close>关闭</button></div>
<p>具身智能是跨行业专题，与主行业有交集。图谱按产品收录，研究专题还可能收录周报关联公司。图中部位对应产品方向。肩、髋、膝共用关节与执行器分类，机械臂和前臂共用机械臂分类。外壳和连杆对应结构件与底盘。公司档案未必注明具体安装位置或供货关系。</p>
<p>公司和融资事件分别按档案 ID 去重。企业可以涉及多个方向，各方向数量不可直接相加。融资按披露日统计，近 30 天含截止日，仅标注年份的记录不计入月度走势。</p></dialog>`;
const $=id=>root.getElementById(id),names={...meta.parts,pending:'待细分'},url=location.protocol==='file:'?'https://ethanshang777.github.io/guanshi-pilot/':'';
const params=new URLSearchParams(location.search);

const glyphs={
 down:'M6 9l6 6 6-6',arrow:'M5 19 19 5M6 5h13v13',right:'m9 5 7 7-7 7',x:'M6 6l12 12M18 6 6 18',plus:'M5 12h14M12 5v14',minus:'M5 12h14',box:'M12 2L3 7v10l9 5 9-5V7ZM3 7l9 5 9-5M12 12v10',layers:'m12 3 10 5-10 5L2 8ZM2 12l10 5 10-5M2 16l10 5 10-5',expand:'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',list:'M4 6h.1M8 6h12M4 12h.1M8 12h12M4 18h.1M8 18h12',search:'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M15.6 15.5l5.5 5.5',grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
 eye:'M2 12q10-16 20 0-10 16-20 0ZM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0',off:'M3 3l18 18M9 5q8-2 13 7l-3 4M5 7l-3 5q6 10 15 6',single:'M3 8V3h5m8 0h5v5m0 8v5h-5m-8 0H3v-5M8 8h8v8H8z',tag:'m3 3 10 .1L22 12 12 22l-9-9ZM9 8a1 1 0 1 1-2 0 1 1 0 0 1 2 0',reset:'M4 11a8 8 0 1 1 2 7M4 5v6h6',
 brain:'M12 5a3 3 0 0 0-6 0Q1 7 4 11q-4 5 2 7a3 3 0 0 0 6 0Zm0 0a3 3 0 0 1 6 0q5 2 2 6 4 5-2 7a3 3 0 0 1-6 0M8 8l4 2m4 4-4 2',control:'M2 12h5l3-8 4 16 3-8h5',sensors:'M6 6q-6 6 0 12m12 0q6-6 0-12M9 9q-3 3 0 6m6 0q3-3 0-6M12 12h.1',compute:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 19v3m6-3v3',body:'M6 6h12q2 0 2 2v9q0 2-2 2H6q-2 0-2-2V8q0-2 2-2ZM12 6V2M9 12v2m6-2v2M2 11v4m20-4v4',arm:'M3 21h13M5 21v-4h8v4M7 17l-2-9 4-2 3 11M8 5l9-3 2 4L10 9m8-3 1 4-3 2 1 3m2-5 3 2-1 3',hand:'M7 14V6a1.5 1.5 0 0 1 3 0v5-7a1.5 1.5 0 0 1 3 0v7-6a1.5 1.5 0 0 1 3 0v7-4a1.5 1.5 0 0 1 3 0v7a7 7 0 0 1-12 5l-5-7q0-3 3-1Z',parts:'M12 2 21 7v10l-9 5-9-5V7ZM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0',data:'M3 19V5m0 14h18M6 15l4-5 4 2 6-7M16 5h4v4',world:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-9 10 0 20 9-10 0-20',service:'M3 7h18v12H3zM8 7V4h8v3M3 11q9 4 18 0M12 12v3'};
const svg=k=>'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+glyphs[k]+'"/></svg>';
root.querySelectorAll('[data-i]').forEach(el=>el.outerHTML=svg(el.dataset.i));
const t=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const groups=[['感知与决策','brain','sensors','control','compute'],['本体与执行','body','arm','hand','parts'],['仿真与应用','world','data','service']];
const records=(key,sub='')=>rows.filter(r=>!key||r[2].some(([k,l])=>k===key&&(!sub||sub===l)));
const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d);
const cutoff=new Date(Date.parse(meta.through)-29*86400000).toISOString().slice(0,10);

let part='',leaf='',point='',events=false;
let recentOnly=params.get('days')==='30';
events=recentOnly||params.get('tab')==='events';
const directions={
 visor:['sensors','视觉与空间感知'],hand:['hand','多指灵巧手'],
 shell:['parts','结构件与底盘'],shin:['parts','结构件与底盘'],thigh:['parts','结构件与底盘'],
 socket:['parts','关节与执行器'],elbowUnit:['parts','关节与执行器'],wrist:['parts','关节与执行器'],
 hip:['parts','关节与执行器'],kneeUnit:['parts','关节与执行器'],ankle:['parts','关节与执行器'],waist:['parts','关节与执行器'],
 upper:['arm',''],fore:['arm',''],shoulder:['arm','']
};
const role=k=>k.replace(/^(left|right)_/,'');
const targets=[
 ['cranium','body','头部外壳',564,12,38,118],
 ['visor','sensors','视觉感知',602,15,71,122],
 ['collar','body','颈部支架',562,144,88,61],
 ['frame','body','承力框架',526,211,152,242],
 ['shell','body','胸部护盖',731,210,161,256],
 ['waist','parts','腰部',544,452,128,58],
 ['pelvis','body','骨盆框架',504,518,201,109],
 ...['right','left'].flatMap((side,i)=>[
 ['socket','parts','肩部驱动',470,213,77,79],
 ['shoulder','arm','肩部外壳',244,190,106,94],
 ['upper','arm','机械臂',229,291,75,124],
 ['elbowUnit','parts','肘关节',228,416,58,52],
 ['fore','arm','前臂',212,470,71,154],
 ['wrist','parts','腕关节',212,624,63,26],
 ['hand','hand','灵巧手',218,650,94,135],
 ['hip','parts','髋关节',374,472,103,77],
 ['thigh','body','大腿连杆',473,621,109,174],
 ['kneeUnit','parts','膝关节',481,797,87,79],
 ['shin','body','小腿连杆',473,883,85,223],
 ['ankle','parts','踝关节',478,1110,58,47],
 ['foot','body','足部',471,1157,114,82]
 ].map(([k,g,n,x,y,w,h],j)=>[side+'_'+k,g,n,i?([0,7,8,9,10,11,12].includes(j)?1204:1254)-x-w:x,y,w,h]))
];
const guide=Object.fromEntries(targets.map(([key,category,title,x,y,w,h])=>[key,{key,category,title,x:x+w/2,y:y+h/2}]));

const pins=[
 ['right_socket','肩部驱动',0,.151],['right_upper','机械臂',0,.326],
 ['right_hand','灵巧手',0,.597],['right_shin','小腿连杆',0,.810],
 ['visor','视觉感知',1,.105],['shell','躯干外壳',1,.274],['left_fore','前臂',1,.412],
 ['left_hip','髋关节',1,.55],['left_kneeUnit','膝关节',1,.719]
];
function category(key){return directions[role(key)]||[guide[key].category,'']}
function locate(key){const [k,l]=category(key);choose(k,l,key)}
function choose(k='',l='',key=''){
 part=k;leaf=l;point=key;
 $('query').value='';$('query').hidden=true;
 info();
 if(key && matchMedia('(max-width:865px)').matches && $('info').getBoundingClientRect().top>innerHeight*.5){
  $('info').scrollIntoView({block:'start'})
 }
}
function diagram(){
 const box=$('stage').getBoundingClientRect();
 if(!box.width)return;
 const host=$('wire').getBoundingClientRect();
 const span=Math.min(host.height*.94,host.width*(host.width<431 ? .89 : host.width<621 ? .92 : .98));
 $('preview').style.width=span+'px';$('preview').style.height=span+'px';
 let paths='';
 for(const b of $('pins').children){
  const k=b.dataset.key,g=guide[k],rect=b.getBoundingClientRect();
  const side=b.classList.contains('right');
  const x=(host.width-span)/2+g.x/1254*span,y=(host.height-span)/2+g.y/1254*span;
  const u=(side?rect.left-3:rect.right+3)-host.left,v=rect.top-host.top+rect.height/2;
  const selected=point?role(point)===role(k):part&&category(k)[0]===part&&(!leaf||category(k)[1]===leaf);
  b.classList.toggle('sel',!!selected);b.setAttribute('aria-pressed',!!selected);
  const d=u-x;
  paths+='<path d="M'+x+' '+y+'h'+d*.27+'L'+(u-d*.26)+' '+v+'H'+u+'" stroke="'+(selected?'#214bef':'#819bcc')+'" stroke-width="'+(selected?1.9:1.1)+'"/><circle cx="'+x+'" cy="'+y+'" r="7" fill="#2155ee30"/><circle cx="'+x+'" cy="'+y+'" r="'+(selected?5.5:4)+'" fill="#214bef" stroke="white" stroke-width="1.5"/>';
 }
 $('wire').innerHTML=paths;
}
function drawPlate(){
 const img=document.createElement('img');img.alt='人形机器人拆解原图';img.fetchPriority='high';
 const preload=document.getElementById('sector-plate-preload');
 if(preload)img.onerror=()=>{img.onerror=null;img.src=meta.plate};
 img.src=preload?.href||meta.plate;
 $('preview').replaceChildren(img);
 for(const [key,k,name,x,y,w,h] of targets){
  const b=document.createElement('button');
  b.setAttribute('aria-label',(/^(left|right)_/.test(key)?key.startsWith('left')?'左':'右':'')+name);
  b.dataset.target=key;
  b.style.cssText='left:'+x/12.54+'%;top:'+y/12.54+'%;width:'+w/12.54+'%;height:'+h/12.54+'%';
  b.onclick=()=>locate(key);$('preview').append(b)
 }

 for(const [key,name,r,y] of pins){
  const b=document.createElement('button');b.className=r?'pin right':'pin left';b.dataset.key=key;
  b.textContent=name;b.style.top=y*100+'%';b.onclick=()=>locate(key);$('pins').append(b)
 }
 new ResizeObserver(diagram).observe($('stage'));
 $('systems').innerHTML=groups.map(([h,...keys])=>'<div class=cat>'+h+'</div>'+keys.map(k=>'<div class="entry" data-name="'+k+'"><button>'+svg(k)+names[k]+'<span>'+records(k).length+'</span></button></div>').join('')).join('');
 root.querySelectorAll('.entry').forEach(el=>el.firstChild.onclick=()=>choose(el.dataset.name));
 $('all').onclick=$('clear').onclick=()=>choose();
 $('up').onclick=()=>$('tree').scrollIntoView({block:'start'});
}
function trend(r){
 const pts=new Map(),months=+$('period').value;
 for(let i=months-1;i>=0;i--){let d=new Date(Date.UTC(+meta.through.slice(0,4),+meta.through.slice(5,7)-1-i,1));pts.set(d.toISOString().slice(0,7),0)}
 for(const a of r)for(const [d] of a[3])if(validDate(d)&&pts.has(d.slice(0,7)))pts.set(d.slice(0,7),pts.get(d.slice(0,7))+1);
 const vals=Array.from(pts.values()),m=Math.max(1,...vals),dx=350/(months-1);
 const pos=vals.map((n,i)=>[i*dx,76-n/m*62]);
 const p=pos.map(a=>a.join(' ')).join(' L');
 $('graph').innerHTML='<svg viewBox="-1 0 352 83" preserveAspectRatio="none"><defs><linearGradient id="ink" x2="0" y2="1"><stop stop-color="#2156fd" stop-opacity=".22"/><stop offset="1" stop-color="#2156fd" stop-opacity=".015"/></linearGradient></defs><path d="M0 14H350M0 45H350M0 76H350" stroke="#dce4f2" stroke-width="1" stroke-dasharray="3 4"/><path d="M'+p+' L350 78 H0Z" stroke="none" fill="url(#ink)"/><path d="M'+p+'" stroke="#2154ee" stroke-width="2.3"/>'+pos.map(([x,y],i)=>'<circle cx="'+x+'" cy="'+y+'" r="3.4" stroke="#2354e7" stroke-width="1.7" fill="white"><title>'+[...pts.keys()][i]+' · '+vals[i]+' 笔</title></circle>'+(vals[i]===m||i===months-1?'<text x="'+x+'" y="'+(y-6)+'" text-anchor="middle" font-size="11.5" font-weight="600" stroke="none" fill="#2143e6">'+vals[i]+'</text>':'')).join('')+'</svg>';
 $('chartnumbers').innerHTML=[...pts.keys()].map((d,i)=>'<span>'+(months<10||i%2===0||i===months-1?+d.slice(5)+'月':'')+'</span>').join('');
}

function info(){
 const filters=part?[...new Set(records(part).flatMap(a=>a[2].filter(b=>b[0]===part).map(b=>b[1])))].sort((a,b)=>records(part,b).length-records(part,a).length):[];
 if(!filters.includes(leaf))leaf='';
 const r=records(part,leaf),e=r.flatMap(a=>a[3]),fresh=e.filter(a=>validDate(a[0])&&a[0]>=cutoff&&a[0]<=meta.through).length;
 const tag=pins.find(([k])=>point&&role(k)===role(point))?.[1]||guide[point]?.title;
 $('crumb').textContent=['产品图谱',tag===names[part]&&!leaf?'':tag||(leaf?names[part]:groups.find(g=>g.includes(part))?.[0])].filter(Boolean).join('　/　');
 $('heading').textContent=leaf||names[part]||'全部方向';
 $('clear').hidden=!part;
 $('use').textContent=point&&leaf==='关节与执行器'?'肩、髋、膝等关节共用此分类，未按安装位置细分。':
  point&&leaf==='结构件与底盘'?'涵盖结构件和底盘，具体部位的供货关系需查公司档案。':
  point&&role(point)==='fore'?'按机械臂产品统计，包含整臂厂商。':'';
 $('all').classList.toggle('active',!part);
 root.querySelectorAll('.entry').forEach(el=>{
  const on=el.dataset.name===part;
  el.classList.toggle('active',on);el.firstChild.setAttribute('aria-pressed',on);
  if(on&&matchMedia('(max-width:865px)').matches)$('systems').scrollLeft=el.offsetLeft-$('systems').offsetLeft-24;
 });
 diagram();
 $('stats').innerHTML=[['相关公司',r.length],['融资总数',e.length],['近 30 天披露',fresh?('+'+fresh):0]].map(([a,b],i)=>'<div><span>'+a+'</span><b class="'+(i===2?'inc':'')+'">'+b+'</b></div>').join('');
 const recent=$('stats').lastElementChild;
 const since=document.createElement('button');
 since.className='recent-filter';
 since.setAttribute('aria-label','只看近 30 天披露，共 '+fresh+' 笔');
 since.title=cutoff+' 至 '+meta.through;
 since.append(...recent.childNodes);recent.append(since);
 since.onclick=()=>{recentOnly=!recentOnly;events=true;$('query').value='';render()};
 trend(r);
 $('sorts').replaceChildren();
 if(filters.length>1)for(const v of ['',...filters]){const b=document.createElement('button');b.className=leaf===v?'sel':'';b.textContent=v||'全部';b.onclick=()=>{leaf=v;point='';info()};$('sorts').append(b)}
 render();
}
function remember(){
 if(url)return;
 const u=new URL(location.href);
 for(const [key,val] of Object.entries({part,leaf,spot:point,q:$('query').value.trim(),tab:events?'events':'',days:recentOnly?'30':''})){
  if(val)u.searchParams.set(key,val);else u.searchParams.delete(key)
 }
 if(location.href!==u.href)history.replaceState(history.state,'',u);
}
function render(){
 remember();
 const q=$('query').value.toLowerCase().trim(),rs=records(part,leaf).filter(r=>(r[1]+(r[4]||'')+r[2].flat().join('')).toLowerCase().includes(q)),ev=rs.flatMap(r=>r[3].map(e=>[r,e]));
 const limited=recentOnly?ev.filter(([,e])=>validDate(e[0])&&e[0]>=cutoff&&e[0]<=meta.through):ev;
 $('stats').querySelector('button').setAttribute('aria-pressed',String(recentOnly));
 const arr=(events?limited:rs.map(r=>[r,r[3][0]||[]])).sort((a,b)=>(b[1][0]||'').localeCompare(a[1][0]||''));
 $('firms').classList.toggle('active',!events);$('events').classList.toggle('active',events);
 $('firms').textContent='公司 '+rs.length;
 $('events').textContent=recentOnly?'近 30 天 '+limited.length+' · 看全部':'融资事件 '+ev.length;
 $('events').title=recentOnly?cutoff+' 至 '+meta.through+'，点击回到全部披露':'全部融资披露';
 const list=$('rows');list.replaceChildren();list.scrollTop=0;
 for(const [r,e] of arr){
 const b=document.createElement('div'),more=document.createElement('div');
 b.className='row';more.hidden=true;more.className='more';
 const profile=url+'company.html?id='+encodeURIComponent(r[0]);
 const stage=t(e[1]||'轮次未披露');
 const terms=e[3]?'<a href="'+url+'deal.html?id='+encodeURIComponent(e[3])+'">'+stage+'</a>':stage;
 b.innerHTML='<div><strong><a href="'+profile+'">'+t(r[1])+'</a></strong>'+(r[4]?'<small class="product">'+t(r[4])+'</small>':'')+(r[5]?'<small>'+t(r[5])+'</small>':'')+'<small>'+terms+'</small></div><b>'+t(e[2]||'未披露')+'<small class="'+(validDate(e[0])&&e[0]>=cutoff?'fresh':'')+'">'+(e[0]||'日期待核').replaceAll('-','.')+'</small></b><button aria-label="展开融资记录" aria-expanded="false">'+svg('right')+'</button>';
 b.onclick=ev=>{if(ev.target.closest('a'))return;more.hidden=!more.hidden;
 b.querySelector('button').setAttribute('aria-expanded',String(!more.hidden));
 if(more.hidden)return;more.innerHTML=t(r[2].map(g=>g[1]).join(' / '))+(events?[e]:r[3]).map(([date,round,amount,id])=>'<div class="between"><span>'+t(date)+' '+t(round)+'</span><a href="'+url+'deal.html?id='+encodeURIComponent(id)+'" target="_blank">'+t(amount||'融资详情')+' ↗</a></div>').join('');b.scrollIntoView({block:'nearest'})};
 list.append(b,more);
 }
 const h=list.clientHeight;if(h>68)list.style.setProperty('--rowh',(h/Math.max(1,Math.round(h/71))-.14)+'px');
 if(!arr.length)list.innerHTML='<div class="more">暂无匹配记录</div>';
}
$('period').onchange=()=>trend(records(part,leaf));$('query').oninput=render;
$('find').onclick=()=>{$('query').hidden=!$('query').hidden;$('query').value='';render();if(!$('query').hidden)$('query').focus()};
$('firms').onclick=()=>{events=false;recentOnly=false;render()};$('events').onclick=()=>{events=true;recentOnly=false;render()};
$('sect').onclick=()=>{$('links').innerHTML=meta.roots.map(([k,v,n],i)=>(i===0?'<strong>专题图谱</strong>':i===1?'<strong>主行业</strong>':k==='unknown'?'<strong>待核实</strong>':'')+'<a href="'+url+'sectors.html?sector='+k+'">'+t(v)+'<small>'+n+'</small></a>').join('');$('menu').showModal()};
$('dismiss').onclick=()=>$('menu').close();
function list(v){root.querySelector('.app').classList.toggle('list',v);$('diagram').classList.toggle('sel',!v);$('list').classList.toggle('sel',v);diagram()}
$('diagram').onclick=()=>list(false);$('list').onclick=()=>list(true);
$('filterLink').onclick=()=>{
 const p=new URLSearchParams({view:'list',sector:'embodied'});if(part)p.set('part',part);if(leaf)p.set('leaf',leaf);if($('query').value)p.set('q',$('query').value);
 if(!url)location.assign('sectors.html?'+p);else window.open(url+'sectors.html?'+p,'_blank','noopener')
};
const scopes=document.createElement('a');
scopes.href=url+'answer-work.html?'+new URLSearchParams({q:'近30天具身智能融资',days:'30',compare:'1'})+'#membership';
scopes.textContent='对照研究专题';
scopes.className='scope-compare';
$('source').before(scopes);
$('source').onclick=()=>$('sources').showModal();
root.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
root.querySelector('.hstat').textContent=rows.length+' 家公司　·　'+rows.reduce((s,a)=>s+a[3].length,0)+' 笔融资';
root.querySelector('.asof').textContent='截至 '+meta.through.replaceAll('-','.');
$('all').querySelector('span').textContent=rows.length;
if(Object.hasOwn(names,params.get('part')))part=params.get('part');
leaf=params.get('leaf')||'';
if(params.get('q')){$('query').hidden=false;$('query').value=params.get('q')}
const spot=params.get('spot');
if(spot&&Object.hasOwn(guide,spot)){
 point=spot;
 [part,leaf]=category(point);
}
drawPlate();info();
}
