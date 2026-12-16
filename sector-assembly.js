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
#stage{min-width:0;position:relative;isolation:isolate;min-height:0;border-inline:1px solid var(--line);overflow:hidden;background:radial-gradient(ellipse at 50% 48%,#fff 3%,#f2f7ff 72%,#edf4fd);container-type:size}
#stage:before{content:"";position:absolute;inset:0;pointer-events:none;background-image:linear-gradient(#87a9d316 1px,transparent 1px),linear-gradient(90deg,#87a9d316 1px,transparent 1px),radial-gradient(#6388bc35 .8px,transparent .95px);background-size:38px 38px,38px 38px,19px 19px;background-position:50% 50%;mask-image:radial-gradient(ellipse at center,#0007,#000d)}
.toprow{position:absolute;inset:20px 20px auto;z-index:5;pointer-events:none}.mini,.toprow .toggle{border:1px solid #d5e0ef;background:#ffffffed;box-shadow:0 2px 6px #203f6810;pointer-events:auto;border-radius:8px}
.toprow .toggle button{min-width:74px;font-size:13.5px;gap:6px;padding:0 13px}.toprow .toggle button.sel{color:white;background:var(--blue)}.mini{padding:3px;gap:3px}.mini button{color:#516b8f;width:32px;height:32px;border-radius:5px}.mini button:hover,.mini button.selected{color:#164ce5;background:#edf3ff}.mini svg{width:17px;height:17px}
.vertical{position:absolute;bottom:3%;right:20px;flex-direction:column;z-index:4}.vertical button{height:31px}.xyz{position:absolute;width:66px;bottom:2.5%;left:22px;pointer-events:none}.xyz svg{width:100%;height:auto}.space{position:absolute;inset:64px 0 90px;isolation:isolate}
#model,#wire,#pins{width:100%;height:100%;position:absolute;inset:0;z-index:1}#model{cursor:grab;touch-action:none}#model:active{cursor:grabbing}#wire,#pins{pointer-events:none;z-index:2;overflow:visible}
.floor{position:absolute;bottom:1%;height:8%;width:55%;left:22.5%;background:radial-gradient(ellipse,#93a9cc54 0%,transparent 66%);border:1px solid #92aad670;border-radius:50%;pointer-events:none}.floor:before,.floor:after{content:'';position:absolute;inset:10% 8%;border:1px solid #6e94c459;border-radius:50%}.floor:after{inset:-14% -6%;border-style:dashed;border-color:#6187bb43}
.reticle{position:absolute;inset:50% auto auto 50%;transform:translate(-50%,-50%);width:min(88cqh,86cqw);aspect-ratio:1;border-radius:50%;border:1px solid #99b8df43;pointer-events:none}.reticle:before,.reticle:after{content:'';position:absolute;inset:4%;border-radius:50%;border:1px dashed #688bc536}.reticle:after{inset:-3%;border:0;background:repeating-conic-gradient(#7d9cc85c 0deg .14deg,transparent .14deg 3deg);mask:radial-gradient(closest-side,#0000 98.4%,#000 98.6%)}
.bottom{position:absolute;bottom:15px;left:0;width:100%;display:grid;justify-items:center;gap:9px}.slider{background:#ffffffed;gap:13px;border-radius:10px;padding:9px 16px;border:1px solid #d4deed;box-shadow:0 3px 11px #1936620d;font-size:13px;font-weight:520;color:#253e60}
.slider button{color:#5b7292}.slider input{width:min(20vw,215px);height:4px;appearance:none;border-radius:8px;cursor:pointer}.slider input::-webkit-slider-thumb{appearance:none;width:15px;height:15px;border-radius:50%;background:#fff;border:3px solid var(--blue);box-shadow:0 1px 4px #12396736}.slider output{font:600 13px ui-monospace,monospace;color:#2049db;min-width:32px}.tip{font-size:12px;color:#657c9c;letter-spacing:.025em}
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
.row small{display:block;font-size:12.5px;color:#657a96;margin-top:4px}.row strong{font-weight:630;font-size:15.5px;display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.row b{text-align:right;font-weight:590;font-size:14px;max-width:149px}.row b small{font-weight:400}.row svg{width:16px;color:#7387a1}.row:hover{background:#f6f9ff}.row .fresh{color:var(--green)}.more,#inspect{font-size:13px;color:#365175;line-height:1.7;background:#f4f8ff;padding:11px;border-radius:5px}.more a,#inspect b{color:#1949df}.more .between{padding:4px 0}#inspect{margin-top:12px}
dialog{border:0;border-radius:13px;width:min(500px,93%);padding:23px;color:inherit}dialog::backdrop{background:#101d3c39}#links{display:grid;grid-template-columns:1fr 1fr;gap:9px;margin-top:19px}#links a{display:flex;justify-content:space-between;background:#f3f7fc;padding:7px 12px;border-radius:6px}
.list .work{grid-template-columns:225px 1fr}.list #stage,.list #trend{display:none}.list #info{border-left:1px solid var(--line)}.list #use{min-height:0}.list .stats{max-width:560px}.list #rows{display:grid;grid-template-columns:1fr 1fr;column-gap:40px;align-content:start}
@media(max-width:1240px){.work{grid-template-columns:178px minmax(0,1fr) 328px}#info{padding-inline:16px}#tree{padding-inline:7px}.entry{padding-inline:6px}.entry>button:first-child{gap:6px;font-size:13px}.pin{padding:5px 7px;gap:5px}.pin em{display:none}.slider input{width:128px}.stats div{padding-left:10px}}
@media(max-width:1060px){.work{grid-template-columns:minmax(0,1fr) 320px}#tree{display:none}.nav{font-size:13px;gap:14px}.list .work{display:block}}
@media(max-width:865px){header{height:auto;padding:12px 0;flex-wrap:wrap;gap:14px}.nav{width:100%;justify-content:space-between}form{width:64%}.nav .now:after{bottom:-7px}.title{height:67px}.title .flex{gap:8px}.hstat,.asof{display:none}#sect{font-size:21px}.title .toggle button{padding:0 9px;min-width:0;font-size:13px}.title .toggle svg{display:none}.work{display:flex;flex-direction:column;height:auto;overflow:visible;border:0}.scene{border-radius:9px}#stage{height:min(112vw,729px);min-height:486px;border-radius:10px;border:1px solid #d4dfea}.space{inset:52px 0 72px}.toprow{inset:10px 10px auto}.mini button{width:26px;height:27px}.toprow .toggle button{min-width:52px;font-size:12px;gap:5px;padding:0 8px;height:27px}.toprow svg{width:14px;height:14px}.vertical{right:8px;bottom:0}.xyz{width:46px;left:10px;bottom:0}.slider{padding:7px 10px;gap:8px}.bottom{bottom:8px;gap:5px}.tip{font-size:11px}.pin{font-size:11px;padding:4px 5px}.pin em{display:none}#info{margin-top:12px;padding:0 5px;height:840px}#use{min-height:0}.list #rows{display:block}.list #info{border:0}#tree{display:block;padding:0}#tree>.between,.cat,.back,.eye{display:none}#systems{display:flex;overflow:auto;margin:0 0 10px}.entry{flex-shrink:0;height:32px;margin:0;padding:0 9px}.entry svg,.entry span{display:none}.entry.active:before{display:none}.nav{font-size:12.5px;gap:4px}.logo{font-size:21px}.logo i{width:21px}form{height:36px;font-size:12px}form button{padding:4px 9px;font-size:12px}}



:host{display:block;text-align:left;letter-spacing:normal}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
#preview{position:absolute;inset:5% 4%;background-repeat:no-repeat;background-size:auto 100%;background-position:center;pointer-events:none;mix-blend-mode:multiply}
#footer{display:flex;justify-content:space-between;font-size:12px;color:#677b95;padding:12px 1px}
#footer svg{width:14px;height:14px}
#filterLink{width:100%;min-height:36px;color:#33579e;font-size:12px;border-top:1px solid var(--line)}
#reference{width:min(880px,95%)}#reference img{width:100%;display:block;max-height:70svh;object-fit:contain;margin:20px auto}dialog p{margin:9px 0 16px;color:#42556d;line-height:1.8}dialog a{color:#1d45ca}
#concept{width:auto;font-size:12px;padding:0 9px}
#graph svg{stroke:none}#stage .tip{min-height:19px}
.row{min-height:var(--rowh,68px);padding-block:7px}.entry .eye{opacity:1}
#space{inset:64px 0 95px}
#space .pin{font-size:13px;padding:6px 8px}
#stage.no3d #model,#stage.no3d #views,#stage.no3d .vertical,#stage.no3d .slider,#stage.no3d #label{display:none}
#stage.no3d .toprow{justify-content:flex-end}
#stage.no3d #preview{inset:12% auto 7%;height:81%;width:auto;aspect-ratio:3/4;left:50%;transform:translateX(-50%);background-position:left center}
#stage.no3d .tip{padding:10px 16px;text-align:center}
#stage.no3d .floor{display:none}
#stage.no3d .xyz{display:none}
@media(min-width:866px) and (max-width:1060px){.work{grid-template-columns:157px minmax(0,1fr) 293px}#tree{display:flex}.entry .eye{display:none}.toprow{inset:12px 9px auto}.toprow .toggle button{min-width:50px;padding:0 6px;font-size:12px}.mini button{width:28px}.toprow .toggle svg{display:none}.slider input{width:95px}.slider{padding:7px;gap:7px}.list .work{display:grid}}
@container (max-width:590px){#space .pin{font-size:11px;padding:4px 5px}#space .pin em{display:none}.vertical{flex-direction:row;bottom:0;right:9px}.toprow{inset:12px 10px auto}.toprow .toggle button{min-width:49px;padding:0 8px}.toprow .toggle svg{display:none}.toprow .mini button{width:25px}.toprow #concept{width:auto;padding:0 6px}.xyz{display:none}.slider{gap:8px}.slider input{width:110px}}
@media(max-width:865px){#space{inset:56px 0 76px}#stage .tip{font-size:10px}#tree{min-height:39px}.list #tree{min-height:40px}#footer{font-size:11px}.app .title .flex{gap:5px}.hd h2{font-size:21px}}
@media(max-width:360px){.toprow .toggle button{min-width:40px;padding:0 6px}#sect{font-size:19px}.title .toggle button{padding:0 5px}.slider input{width:81px}}
#preview{position:absolute;inset:50% auto auto 50%;transform:translate(-50%,-50%);pointer-events:auto;mix-blend-mode:multiply;z-index:1}
#preview img{height:100%;width:100%;display:block;user-select:none}
#preview button{position:absolute;padding:0;background:none;border:1px solid transparent;border-radius:12px;cursor:zoom-in}
#preview button:hover,#preview button:focus-visible{background:#296bff0f;border-color:#487cff88}
#stage.plate .slider,#stage.plate .vertical,#stage.plate .floor,#stage.plate .xyz,#stage.plate .reticle{display:none}
#stage.plate{background:white}
#stage.plate:before{opacity:.22;mask-image:linear-gradient(90deg,black,transparent 28%,transparent 72%,black)}
#stage.plate #space{inset:76px 0 45px}
#stage.plate .bottom{bottom:16px}
#stage.no3d #preview{inset:50% auto auto 50%;transform:translate(-50%,-50%)}
#stage.no3d .eye{display:none}
#stage .tip{color:#526885}
#stage .toggle button{min-width:0;padding-inline:12px}
#reference:has(img[src*="exploded"]){width:min(94vw,1150px)}
#reference:has(img[src*="exploded"]) img{max-height:none}
#stage #model[hidden],#preview[hidden]{display:none!important}
@container (max-width:590px){#stage .toggle button{padding-inline:8px}#stage.plate #space{inset:54px 0 32px}#stage .toggle svg{display:none}#stage .toprow{gap:4px}#stage .mini{gap:1px}}
@container (max-width:400px){#stage .toggle button{font-size:12px;padding-inline:6px}#stage .mini #concept{font-size:11px;padding-inline:5px}#stage .mini button{width:22px}#stage .toprow{inset:10px 5px auto}#space .pin{font-size:10px;padding:3px 4px}}
@container (max-width:320px){#stage .mini #concept{display:none}}

#stage .mini #concept{white-space:nowrap;width:auto;min-width:max-content;padding-inline:7px}
@container(max-width:340px){#stage .mini #concept{display:none}}
@container(max-width:510px){#stage.plate #preview{max-width:110%;aspect-ratio:1}#stage.plate #space{overflow:hidden}}
@media(max-width:865px){#stage .tip{font-size:11px}}
</style><div class="app">
<div class="title"><div class="flex"><button id="sect">具身智能 <i data-i="down"></i></button><span class="hstat"></span></div>
<div class="flex"><span class="asof">数据</span><div class="toggle"><button id="diagram" class="sel"><i data-i="box"></i>产业图谱</button><button id="list"><i data-i="list"></i>公司列表</button></div></div></div>
<div class="work">
<aside id="tree"><div class="between"><h3>系统目录</h3><button title="显示全部部件" id="show"><i data-i="eye"></i></button></div>
<div id="systems"></div>
<div class="back"><button id="all"><i data-i="grid"></i> 全部方向 <span></span></button></div>
</aside>
<section id="stage">
<div class="toprow"><div class="toggle" id="views"><button data-mode="3">原图</button><button data-mode="0"><i data-i="box"></i>整机</button><button data-mode="1" class="sel"><i data-i="layers"></i>3D 拆解</button><button data-mode="2"><i data-i="single"></i>单件</button></div>
<div class="mini"><button id="concept">设计图</button><button class="selected" id="label" title="显示或隐藏标注"><i data-i="tag"></i></button><button id="fit" title="全屏图谱"><i data-i="expand"></i></button></div></div>
<div class="space" id="space"><div class="floor"></div><div class="reticle"></div>
<div id="preview"></div><canvas id="model" aria-label="拖动模型可旋转，点击部件可查看公司"></canvas><svg id="wire"></svg><div id="pins"></div>
<div class="mini vertical"><button id="in" title="放大"><i data-i="plus"></i></button><button id="out" title="缩小"><i data-i="minus"></i></button><button id="reset" title="重置视角"><i data-i="reset"></i></button></div>
<div class="xyz"><svg viewBox="0 0 72 72"><g stroke-width="1.5"><path d="M28 40V11" stroke="#009b89"/><path d="M28 40L56 49" stroke="#224fdf"/><path d="M28 40L10 55" stroke="#da8453"/></g><circle fill="#516584" stroke="none" cx="28" cy="40" r="3"/><g font-size="10" stroke="none" font-weight="600"><text x="25" y="9" fill="#007c71">Y</text><text x="59" y="53" fill="#2253cc">X</text><text x="2" y="62" fill="#b5754a">Z</text></g></svg></div>
</div>
<div class="bottom"><div class="slider"><button id="stack" title="收拢"><i data-i="box"></i></button><label id="rangeName" for="spread">部件间距</label><input type="range" id="spread" min="0" max="100" value="78"><output id="number">78%</output><button id="apart" title="完全拆开"><i data-i="layers"></i></button></div>
<div class="tip" id="tip"></div></div></section>
<section id="info">
<div class="between cap"><span id="crumb"></span><button id="clear" title="返回全部方向"><i data-i="x"></i></button></div>
<div class="between hd"><h2 id="heading"></h2><button id="isolate">单独查看 <i data-i="arrow"></i></button></div>
<p id="use"></p>
<div class="stats" id="stats"></div>
<div id="trend"><div class="between"><h4>融资走势</h4><select id="period"><option value="12">近 12 个月</option><option value="6">近 6 个月</option><option value="3">近 3 个月</option></select></div><div id="graph"></div><div id="chartnumbers"></div></div>
<div id="inspect" hidden></div>
<div class="between tabs"><div class="flex"><button id="firms" class="active">公司</button><button id="events">融资事件</button></div>
<button id="find" title="搜索公司"><i data-i="search"></i></button></div>
<input type="search" id="query" placeholder="搜索公司或产品" hidden>
<div id="sorts"></div><div id="rows"></div><button id="filterLink">筛选时间、轮次及归类依据 ↗</button>
</section>
</div>
</div><dialog id="menu"><div class="between"><h3>选择赛道</h3><button id="dismiss">关闭</button></div><div id="links"></div></dialog>

<div id="footer"><button id="source">结构依据与统计口径 <i data-i="arrow"></i></button><span>功能示意 · 非量产装配图</span></div>
<dialog id="sources"><div class="between"><h3>结构依据与统计口径</h3><button data-close>关闭</button></div>
<p>原图为概念设计，点选后转入独立建模的三维示意。胸前的芯片图案没有型号或位置依据，三维版仅示意散热和走线。外形、比例、外壳分件和拆开的距离为展示设计。间距滑杆不表示实际拆装顺序。</p>
<h4>运动链与感知</h4>
<p>按<a href="https://github.com/unitreerobotics/unitree_ros/blob/master/robots/g1_description/g1_29dof.urdf" target="_blank" rel="noopener">宇树 G1 公开关节描述</a>核对 29 个身体关节的父子关系及局部轴向。双臂各 7 个、双腿各 6 个、腰部 3 个，不含手指。头部为固定连接。只展示部分感知元件。<a href="https://www.unitree.com/g1/" target="_blank" rel="noopener">查看产品配置</a></p>
<h4>五指手</h4>
<p>参照<a href="https://www.shadowrobot.com/wp-content/uploads/2024/12/shadow_dexterous_hand_e_technical_specification_20241204.pdf" target="_blank" rel="noopener">Shadow Robot 灵巧手技术说明</a>区分手掌、拇指、四指与触觉功能。五指手是独立示意，未复现厂商的腱路、传感器布置或自由度。</p>
<h4>关节单件</h4>
<p>以<a href="https://harmonicdrive.de/fileadmin/Downloads/Produkte/Projektierungsanleitungen/ED_FHA_C_E_1018853_11_2019_V03.pdf#page=8" target="_blank" rel="noopener">Harmonic Drive FHA-C 技术手册第 8 页</a>的电机、反馈、谐波减速和输出轴承功能为例。定转子分开展示。该例不代表宇树或特斯拉的实际用料。未表达齿形、配合公差和电气连接。</p>
<h4>研究与统计</h4>
<p>软件、计算平台和运营服务单列。公司按产品方向关联，不代表为图中设备供货。公司和事件分别按档案 ID 去重，同一企业可跨方向。图表按披露日，最近 30 天含截止日，本月为截至当前的部分数据。仅有年份的记录不计入月度走势。保留披露币种和金额限定语。排除上市、定向增发和股权转让等交易。</p></dialog>
<dialog id="reference"><div class="between"><h3>设计图</h3><button data-close>关闭</button></div><img alt="人形机器人概念设计"><p>外观概念图，仅供造型对照。图中的芯片及走线属于造型设计。三维模型以该图为造型参考，采用通用部件示意。</p></dialog>`;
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
const ids=groups.flatMap(g=>g.slice(1)),showable=k=>['body','parts','sensors','arm','hand'].includes(k);
const records=(key,sub='')=>rows.filter(r=>!key||r[2].some(([k,l])=>k===key&&(!sub||sub===l)));
const hint={brain:'理解指令，拆解任务，规划机器人的下一步行动。',sensors:'采集环境与接触信息，涵盖视觉、触觉和力觉。',control:'把动作规划转为实时控制指令，协调关节与全身平衡。',body:'集成感知、控制与执行系统，形成可部署的整机。',arm:'控制末端在空间中的位置与姿态，完成抓取、搬运与装配。',parts:'关节、传动和结构件共同支撑运动。选择「拆开关节」查看一种驱动单元的组成。',hand:'通过指节协同和触觉反馈，控制抓取力度与精细操作。',compute:'为感知、推理和实时控制提供机载计算能力。',data:'采集真实操作轨迹，生成训练数据，在仿真环境中评估策略。',world:'预测动作导致的环境变化，辅助规划与验证。',service:'连接机器人部署、租赁、运维与现场服务。'};
let sub='',part='',side='right',leaf='',split=1,mode=3,step=4,labels=true,events=false,engine,hidden=new Set(),hover='',listing=false;
let driveLabels=['后端盖','反馈编码器','电机定子','电机转子','谐波减速组件','输出轴承','输出法兰'];
const driveNote=['支撑并保护驱动单元。','记录电机位置和转速。','通电后产生驱动转子的磁场。','在磁场作用下旋转，输出机械动力。','降低输出转速，提高输出扭矩。','支承旋转输出端并承受外部载荷。','将转动传递给相邻的连杆。'];
const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d);
const cutoff=new Date(Date.parse(meta.through)-29*86400000).toISOString().slice(0,10);
let fallback=false,modelInfo;
function nav(){
 $('systems').innerHTML=groups.map(([h,...keys])=>'<div class=cat>'+h+'</div>'+keys.map(k=>'<div class="entry" data-name="'+k+'"><button>'+svg(k)+names[k]+'<span>'+records(k).length+'</span></button>'+(showable(k)?'<button class="eye" title="显示或隐藏'+names[k]+'">'+svg('eye')+'</button>':'')+'</div>').join('')).join('');
 root.querySelectorAll('.entry').forEach(el=>{
  const k=el.dataset.name;el.firstChild.onclick=()=>select(k);
  if(el.children[1])el.children[1].onclick=()=>{
    if(fallback)return;if(mode!==1)mode=1;if(split===0)split=1;
    if(hidden.has(k))hidden.delete(k);else hidden.add(k);
    if(hidden.has(part))select('');else update();
  };
 });
}
function select(k,key=''){
 if(key.startsWith('drive')){step=+key.at(-1);syncStep();update();return}
 if(mode===2&&key){sub=key;update();info();return}
 leg=false;head=false;sub=key;part=k;if(mode===2)split=k==='hand'?.055:.88;side=key.startsWith('left_')?'left':'right';hidden.delete(k);
 if(!showable(k)&&mode===2)mode=3;
 step=4;leaf='';$('query').value='';$('query').hidden=true;
 update();info();
}
function syncStep(){
 $('inspect').innerHTML='<b>'+driveLabels[step]+'</b>　'+driveNote[step]+'<br>通用结构示意，企业按零部件方向统计。';
}
function view(v){
 if(v!==mode)sub='';
 if(v===3){hidden.clear();split=1}
 if(v!==2){leg=false;head=false}
 mode=v;
 if(v===0){split=0;hidden.clear()}
 if(v===1)split=1;
 if(v===2){if(!showable(part))part='parts';split=part==='hand'?.055:.88}
 update(true);info();
}
function update(animate=false){
 root.querySelectorAll('.entry').forEach(el=>{
  const k=el.dataset.name;el.classList.toggle('active',k===part);el.classList.toggle('off',hidden.has(k));
  if(el.children[1])el.children[1].innerHTML=svg(hidden.has(k)?'off':'eye');
 });
 $('all').classList.toggle('active',!part);$('views').lastElementChild.disabled=!showable(part);
 $('views').querySelectorAll('button').forEach((b,i)=>b.classList.toggle('sel',+b.dataset.mode===mode));
 $('number').textContent=Math.round(split*100)+'%';$('spread').value=split*100;$('spread').style.background='linear-gradient(90deg,#214bef '+split*100+'%,#d6e1f2 '+split*100+'%)';
 $('label').classList.toggle('selected',labels);
 root.querySelector('.floor').hidden=mode===2;
 $('tip').textContent=mode===2?'拖动旋转　·　点选部件　·　Esc 返回整机':'拖动旋转　·　点选部位查看公司　·　双击单独查看';
 const plate=mode===3;
 $('stage').classList.toggle('plate',plate);
 $('preview').hidden=!plate;$('model').hidden=plate;
 $('views').querySelector('[data-mode="2"]').disabled=!showable(part);
 if(plate){
  $('tip').textContent=fallback?'当前使用原图，可点选部位查询企业。':'点击部件查看三维细节和相关企业';
  diagram();return
 }
 if(!engine){$('pins').replaceChildren();$('wire').replaceChildren();ready();return}
 $('tip').textContent=mode===2?'拖动旋转　·　点选部件　·　Esc 返回拆解':'拖动旋转　·　点选部件放大';
 if(engine)engine.set({part,sub,detail:mode===2?(head?'sensors':leg&&part==='body'?'leg':part):'',value:split,hidden,side,select:detail,step,mark:!!sub},animate);
}
function project(point,f,yaw,pitch,models,drag){
 modelInfo=models;
 const W=$('space').clientWidth,H=$('space').clientHeight;
 if(!W||!H)return;
 const small=W<556,drive=mode===2&&part==='parts',body=mode!==2;
 const tags=[];let paths='';
 const attach=(key,label,sideIndex,yFrac,num,mark=true)=>{
  const k=models[key].category,hit=drive?step===num-1:sub?key===sub:part===k&&body;
  if(body&&hidden.has(k))return;
  const [x,y]=point(key,mark);
  if(x<0||x>W||y<0||y>H)return;
  const u=drive?W*(.098+(num-1)*.134):sideIndex?W-(small?8:21):small?8:21;
  const v=yFrac*H;
  let vertices;
  if(drive)vertices=[[x,y],[x,v+(y<v?-28:28)],[u,v]];
  else{
   const end=u+(sideIndex?-1:1)*(label.length*(small?11:13)+(small?11:21));
   vertices=[[x,y],[x+.3*(end-x),y],[end+.19*(x-end),v],[end,v]];
  }
  paths+='<path d="M'+vertices.map(v=>v.join(' ')).join('L')+'" stroke="'+(hit?'#204bff':'#7693c8')+'" stroke-width="'+(hit?1.7:1.05)+'"/><circle cx="'+x+'" cy="'+y+'" r="8" fill="#1750ed2a"/><circle cx="'+x+'" cy="'+y+'" r="'+(hit?5.8:4.4)+'" fill="#2156f3" stroke="#fff" stroke-width="1.6"/>';
  tags.push([key,k,label,u,v,num,hit,drive?2:sideIndex]);
 };
 if(labels&&!drag){
  if(body){
   const sites=[['visor','视觉感知',1,.128],['right_upper','机械臂',0,.336],['right_hand','灵巧手',0,.609],['shell','躯干外壳',1,.312],['left_kneeUnit','膝关节',1,.729],['right_shin','小腿连杆',0,.80]];
   if(!small&&f>.39)sites.push(['right_socket','肩部驱动',0,.132],['left_fore','前臂',1,.445]);
   if(f>.47&&!small)sites.push(['left_hip','髋关节',1,.56]);
   sites.forEach((v,i)=>attach(...v,i+1));
  }else if(drive){
   for(let i=0;i<7;i++){
    if(f<.24&&i!==step)continue;
    attach('drive'+i,driveLabels[i],2,i%2===0?.16:.8,i+1,false);
   }
  }else{
   const p=side+'_',items=part==='arm'?[[p+'shoulder','肩部',0,.17],[p+'elbowUnit','肘关节',1,.476],[p+'fore','前臂',0,.716],[p+'wrist','腕部',1,.749]]:
    part==='hand'?[[p+'finger1_2','中指指尖',0,.125],[p+'finger4_1','拇指',1,.372],[p+'hand','手掌',0,.575],[p+'wrist','腕部',1,.718]]:
    part==='body'&&leg?[[p+'hip','髋关节',0,.154],[p+'thigh','大腿连杆',1,.328],[p+'kneeUnit','膝关节',0,.55],[p+'ankle','踝关节',1,.74]]:
    head||part==='sensors'?[['cranium','头部外壳',0,.18],['stereo','双目视觉模组',0,.722],['visor','光学面罩',1,.297]]:
    [['rear','背部护盖',0,.278],['shell','胸部护盖',1,.239],['frame','承力框架',0,.552],['waist','腰部',1,.714]];
   items.forEach((v,i)=>attach(...v,i+1,false));
  }
 }
 $('wire').setAttribute('viewBox','0 0 '+W+' '+H);$('wire').innerHTML=paths;
 const holder=$('pins'),sig=mode+'|'+tags.map(a=>a[0]).join(',');
 if(holder.dataset.last!==sig){
  holder.dataset.last=sig;holder.replaceChildren();
  for(const [key,k,label,u,v,i] of tags){
   const b=document.createElement('button');
   b.textContent=label;
   b.onclick=()=>detail(k,key);holder.append(b);
  }
 }
 tags.forEach((a,i)=>{const b=holder.children[i];b.className='pin'+(a[6]?' sel':'');b.style.left=a[3]+'px';b.style.top=a[4]+'px';b.style.transform='translate('+(a[7]===2?'-50%':a[7]?'-100%':'0')+',-50%)'});
 $('model').dataset.state=mode+'|'+part+'|'+f.toFixed(3)+'|'+yaw.toFixed(3)+'|'+step;
 $('preview').hidden=mode!==3;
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
 const r=records(part),e=r.flatMap(a=>a[3]),fresh=e.filter(a=>validDate(a[0])&&a[0]>=cutoff&&a[0]<=meta.through).length;
 const drive=part==='parts'&&mode===2;
 $('crumb').textContent='具身智能　/　'+(groups.find(g=>g.includes(part))?.[0]||'全部方向');
 $('heading').textContent=drive?'关节驱动单元':names[part]||'全部方向';
 $('clear').hidden=!part;$('isolate').hidden=!showable(part)||fallback;$('isolate').innerHTML=(mode===2?'返回拆解':part==='parts'?'拆开关节':'单独查看')+svg(mode===2?'reset':'arrow');
 $('use').textContent=drive?'电机提供动力，减速组件降低转速，编码器反馈位置。':part==='hand'?'五指手通过各指节配合抓取。企业范围还包括夹爪与末端工具，可在下方切换。':hint[part]||'选择技术方向，查看相关公司和融资。';
 if(sub&&modelInfo?.[sub])$('use').textContent=modelInfo[sub].title+'　'+$('use').textContent;
 $('stats').innerHTML=[['相关公司',r.length],['融资总数',e.length],['近 30 天披露',fresh?('+'+fresh):0]].map(([a,b],i)=>'<div><span>'+a+'</span><b class="'+(i===2?'inc':'')+'">'+b+'</b></div>').join('');
 $('trend').hidden=drive;$('inspect').hidden=!drive;if(drive)syncStep();trend(r);
 const filters=part?[...new Set(r.flatMap(a=>a[2].filter(b=>b[0]===part).map(b=>b[1])))].sort((a,b)=>records(part,b).length-records(part,a).length):[];
 if(!filters.includes(leaf))leaf='';$('sorts').replaceChildren();
 if(filters.length>1)for(const v of ['',...filters]){const b=document.createElement('button');b.className=leaf===v?'sel':'';b.textContent=v||'全部';b.onclick=()=>{leaf=v;info()};$('sorts').append(b)}
 render();
}
function render(){
 const q=$('query').value.toLowerCase().trim(),rs=records(part,leaf).filter(r=>(r[1]+(r[4]||'')+r[2].flat().join('')).toLowerCase().includes(q)),ev=rs.flatMap(r=>r[3].map(e=>[r,e]));
 const arr=(events?ev:rs.map(r=>[r,r[3][0]||[]])).sort((a,b)=>(b[1][0]||'').localeCompare(a[1][0]||''));
 $('firms').classList.toggle('active',!events);$('events').classList.toggle('active',events);
 $('firms').textContent='公司 '+rs.length;$('events').textContent='融资事件 '+ev.length;
 const list=$('rows');list.replaceChildren();list.scrollTop=0;
 for(const [r,e] of arr){
 const b=document.createElement('button'),more=document.createElement('div');
 b.className='row';more.hidden=true;more.className='more';
 b.innerHTML='<div><strong>'+t(r[1])+'</strong>'+(r[5]?'<small>'+t(r[5])+'</small>':'')+'<small>'+t(e[1]||'轮次未披露')+'</small></div><b>'+t(e[2]||'未披露')+'<small class="'+(validDate(e[0])&&e[0]>=cutoff?'fresh':'')+'">'+(e[0]||'日期待核').replaceAll('-','.')+'</small></b>'+svg('right');
 b.onclick=()=>{more.hidden=!more.hidden;if(more.hidden)return;more.innerHTML='<a href="'+url+'company.html?id='+encodeURIComponent(r[0])+'" target="_blank">公司档案 ↗</a>　'+t(r[2].map(g=>g[1]).join(' / '))+(events?[e]:r[3]).map(([date,round,amount,id])=>'<div class="between"><span>'+t(date)+' '+t(round)+'</span><a href="'+url+'deal.html?id='+encodeURIComponent(id)+'" target="_blank">'+t(amount||'融资详情')+' ↗</a></div>').join('');b.scrollIntoView({block:'nearest'})};
 list.append(b,more);
 }
 const h=list.clientHeight;if(h>68)list.style.setProperty('--rowh',(h/Math.max(1,Math.round(h/71))-.14)+'px');
 if(!arr.length)list.innerHTML='<div class="more">暂无匹配记录</div>';
}
// The supplied plate has its own 1254 px coordinates. It is never warped for a 3D view.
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
let pending,leg=false,head=false;
function detail(k,key){
 const was=mode;
 select(k,key);
 if(was===2||!showable(k)||fallback)return;
 leg=/_(thigh|shin|foot)$/.test(key);head=key==='cranium';
 view(2);sub=key;update();info()
}
function diagram(){
 const w=$('space').clientWidth,h=$('space').clientHeight;
 if(!w||!h||mode!==3)return;
 const span=Math.min(h,w*1.06);
 const point=key=>[(w-span)/2+guide[key].x/1254*span,(h-span)/2+guide[key].y/1254*span];
 $('preview').style.width=span+'px';$('preview').style.height=span+'px';
 project(point,1,0,0,guide,false)
}
function drawPlate(){
 const img=document.createElement('img');img.alt='人形机器人拆解原图';img.src=meta.plate;img.fetchPriority='high';
 $('preview').replaceChildren(img);
 for(const [key,k,name,x,y,w,h] of targets){
  const b=document.createElement('button');
  b.title=name;b.setAttribute('aria-label',(/^(left|right)_/.test(key)?key.startsWith('left')?'左':'右':'')+name);
  b.dataset.target=key;
  b.style.cssText='left:'+x/12.54+'%;top:'+y/12.54+'%;width:'+w/12.54+'%;height:'+h/12.54+'%';
  b.onclick=()=>detail(k,key);$('preview').append(b)
 }
 new ResizeObserver(diagram).observe($('space'))
}
function ready(){
 if(pending||fallback)return;
 $('tip').textContent='正在载入三维结构…';
 pending=Promise.all([import('./'+meta.model),fetch(meta.geometry).then(async r=>{
   if(!r.ok)throw Error('geometry');
   return new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
 })]).then(([lib,data])=>{
   engine=lib.createRobot($('model'),(...args)=>{if(mode!==3)project(...args)},data);
   update()
 }).catch(e=>{console.warn(e);no3d()})
}

nav();
$('views').querySelectorAll('button').forEach(b=>b.onclick=()=>view(+b.dataset.mode));
$('all').onclick=()=>select('');$('clear').onclick=()=>select('');$('show').onclick=()=>{hidden.clear();update()};
$('isolate').onclick=()=>{if(listing)list(false);view(mode===2?1:2)};
$('period').onchange=()=>trend(records(part));$('query').oninput=render;
$('find').onclick=()=>{$('query').hidden=!$('query').hidden;$('query').value='';render();if(!$('query').hidden)$('query').focus()};
$('firms').onclick=()=>{events=false;render()};$('events').onclick=()=>{events=true;render()};
$('label').onclick=()=>{labels=!labels;update()};
$('spread').oninput=e=>{split=+e.target.value/100;if(mode!==2)mode=split?1:0;update()};
$('stack').onclick=()=>{split=0;if(mode!==2)mode=0;update(true)};
$('apart').onclick=()=>{split=1;if(mode!==2)mode=1;update(true)};
$('in').onclick=()=>engine?.zoom(.82);$('out').onclick=()=>engine?.zoom(1.22);$('reset').onclick=()=>engine?.reset();
$('fit').onclick=()=>document.fullscreenElement?document.exitFullscreen():$('stage').requestFullscreen();

$('sect').onclick=()=>{$('links').innerHTML=meta.roots.map(([k,v,n])=>'<a href="'+url+'sectors.html?sector='+k+'">'+t(v)+'<small>'+n+'</small></a>').join('');$('menu').showModal()};
$('dismiss').onclick=()=>$('menu').close();
function list(v){listing=v;root.querySelector('.app').classList.toggle('list',v);$('diagram').classList.toggle('sel',!v);$('list').classList.toggle('sel',v);update()}
$('diagram').onclick=()=>list(false);$('list').onclick=()=>list(true);
window.addEventListener('keydown',e=>{if(e.composedPath()[0].matches?.('input,select')||$('menu').open||$('sources').open||$('reference').open)return;if(e.key==='Escape'&&mode===2)view(1);if(e.key==='ArrowLeft'||e.key==='ArrowRight')engine?.turn(e.key==='ArrowRight'?.18:-.18)});

$('filterLink').onclick=()=>{
 const p=new URLSearchParams({view:'list',sector:'embodied'});if(part)p.set('part',part);if(leaf)p.set('leaf',leaf);if($('query').value)p.set('q',$('query').value);
 if(!url)location.assign('sectors.html?'+p);else window.open(url+'sectors.html?'+p,'_blank','noopener')
};
$('source').onclick=()=>$('sources').showModal();
$('concept').onclick=()=>{$('reference').querySelector('img').src=mode===3?meta.plate:meta.preview;$('reference').showModal()};
root.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>b.closest('dialog').close());
root.querySelector('.hstat').textContent=rows.length+' 家公司　·　'+rows.reduce((s,a)=>s+a[3].length,0)+' 笔融资';
root.querySelector('.asof').textContent='截至 '+meta.through.replaceAll('-','.');
$('all').querySelector('span').textContent=rows.length;
if(Object.hasOwn(names,params.get('part')))part=params.get('part');
leaf=params.get('leaf')||'';
if(params.get('q')){$('query').hidden=false;$('query').value=params.get('q')}
drawPlate();
$('model').addEventListener('webglcontextlost',no3d);
function no3d(){
 fallback=true;root.querySelectorAll('.eye').forEach(b=>b.hidden=true);engine=null;mode=3;hidden.clear();$('stage').classList.add('no3d');update();info()
}
if(!window.WebGL2RenderingContext||!window.DecompressionStream)no3d();
else{update();info()}

}
