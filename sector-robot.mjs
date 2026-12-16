/* Guanshi / embodied intelligence. Original mechanical figure.
 * Meshes are grouped by functional part for picking and section highlighting.
 * A normal/depth plate drives a second, blue-ink engraving pass. No image textures.
 * Rebuild the static browser module with tools/build-sector-robot.mjs.
 */
import * as T from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
const PI=Math.PI, TAU=2*PI, VIEW=7.91, ASPECT=.74, rest=.423;
const A=(x,y,z)=>new T.Vector3(x,y,z);
const axisZ=A(0,0,1);
const steel={paper:[0,.33],ceramic:[.065,.24],alloy:[.195,.48],titanium:[.36,.58],
             cable:[.5,.41],blue:[.69,.12],deep:[.845,.17],lens:[.98,.67],white:[-.5,0],
             ball:[.36,.44],grid:[.21,0]};
const surfaceVS=`
  varying vec3 viewNormal;
  varying vec3 positionVS;
  void main(){
    viewNormal=normalize(normalMatrix*normal);
    positionVS=(modelViewMatrix*vec4(position,1.)).xyz;
    gl_Position=projectionMatrix*vec4(positionVS,1.);
  }`;
const surfaceFS=`
 varying vec3 viewNormal;
 varying vec3 positionVS;
 uniform vec2 finish;
 uniform float focus;
 void main(){
   vec3 n=normalize(viewNormal);
   vec3 key=normalize(vec3(-.53,.82,.525));
   float light=dot(n,key);
   float shade=1.-smoothstep(-.65,.83,light);
   float rim=1.-max(0.,n.z);
   float bevel=smoothstep(.62,.94,rim);
   float band=pow(max(0.,dot(n,normalize(vec3(-.31,.45,.83)))),30.)
             +.51*pow(max(0.,dot(n,normalize(vec3(.82,-.07,.57)))),22.);
   float reflectance=pow(max(0.,dot(n,normalize(vec3(.67,.43,.6)))),6.);
   float ink=finish.x+.61*shade*(1.-finish.x)+.14*rim;
   ink-=finish.y*(band+.32*reflectance)+.16*bevel;
   if(finish.x<-.1)ink=.014;
   ink=mix(clamp(ink,.012,.984),.42+clamp(ink,0.,1.)*.55,focus);
   // encode the signed view normal, ink density, and relative depth
   gl_FragColor=vec4(n.xy*.499+.5,ink,clamp(.56+(.0+positionVS.z+21.)*.15,.04,.98));
 }`;
const plateVS=`varying vec2 vUv; void main(){vUv=uv;gl_Position=vec4(position.xy,0.,1.);}`;
const plateFS=`
 uniform sampler2D plate;
 uniform vec2 resolution;
 uniform vec4 feet;
 varying vec2 vUv;
 float grain(vec2 p){
   vec3 p3=fract(vec3(p.xyx)*vec3(.1031,.103,.0973));
   p3+=dot(p3,p3.yzx+33.33);
   return fract((p3.x+p3.y)*p3.z);
 }
 float stroke(float x,float weight){
   float t=abs(fract(x)-.5);
   return 1.-smoothstep(weight*.49-.095,weight*.49+.095,t);
 }
 float crease(vec4 a,vec4 b){
   float nd=length(a.rg-b.rg);
   float s=smoothstep(.101,.326,nd)*.91;
   float stepZ=abs(a.a-b.a);
   return max(max(s,.83*smoothstep(.0054,.019,stepZ)),.54*smoothstep(.27,.55,abs(a.b-b.b)));
 }
 void main(){
   vec2 px=1./resolution;
   vec4 a=texture2D(plate,vUv);
   if(a.a<.02){
     // Short horizontal cuts below the feet. Their origin follows the 3D soles.
     float density=0.;
     for(int i=0;i<2;i++){
       vec2 delta=(vUv-(i==0?feet.xy:feet.zw))*vec2(.74,1.);
       if(abs(delta.y)>.034||abs(delta.x)>.222)continue;
       float row=delta.y*330.;
       float fade=grain(vec2(floor(row),.147));
       vec2 ds=vec2(delta.x*(7.+fade*4.),delta.y*70.);
       float pen=stroke(row,.12+.37*fade);
       float strokeStrength=exp(-dot(ds,ds))*pen*(.62+.35*grain(floor(vUv*resolution*.54)));
       density+=strokeStrength;
     }
     if(density<.008)discard;
     gl_FragColor=vec4(.066,.185,.68,clamp(density,0.,.92));return;
   }
   float scale=clamp(resolution.y/1400.,.75,1.72);
   vec2 x=vec2(px.x*scale,0.),y=vec2(0.,px.y*scale);
   vec4 b=texture2D(plate,vUv+x), c=texture2D(plate,vUv-x);
   vec4 d=texture2D(plate,vUv+y), e=texture2D(plate,vUv-y);
   float edge=max(max(crease(a,b),crease(a,c)),max(crease(a,d),crease(a,e)));
   float outline=1.-step(.012,min(min(b.a,c.a),min(d.a,e.a)));
   vec2 pos=vUv*resolution/scale;
   float grit=grain(floor(pos*1.4))-.5;
   float t=clamp(a.b+grit*.044,.0,1.);
   vec2 norm=a.rg*2.-1.;
   // Fine, slightly curved parallel cuts, second pass across the darker planes.
   vec2 p=pos+vec2(norm.x*7.3,norm.y*6.2)+.27*grit;
   vec2 uv=vec2(dot(p,vec2(.992,.121)),dot(p,vec2(-.184,.983)))/5.09;
   float h=stroke(uv.y+.21*sin(uv.x*.037),.03+.58*t);
   float v=stroke(uv.x-.32*sin(uv.y*.044),.04+.41*t);
   float stipple=(1.-smoothstep(.089,.27,length(fract(uv*1.131)-.5)));
   float crossed=h*smoothstep(.073,.45,t)+v*(1.-h*.69)*smoothstep(.346,.75,t);
   crossed+=stipple*smoothstep(.034,.261,t)*(1.-smoothstep(.38,.6,t))*.63;
   float ink=.84*crossed*(.83-.32*t)+.922*pow(t,1.51);
   ink=mix(ink,.96,clamp(.91*edge+.76*outline,0.,1.));
   ink=clamp(ink+grit*.052,0.,1.);
   vec3 paper=vec3(1.,1.,1.);
   vec3 pigment=mix(vec3(.133,.303,.82),vec3(.031,.146,.621),smoothstep(.63,1.,ink));
   gl_FragColor=vec4(mix(paper,pigment,ink),1.);
 }`;
export function createRobot(canvas,project){
 const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:false,powerPreference:'low-power'});
 const scene=new T.Scene(),camera=new T.OrthographicCamera(-VIEW*ASPECT/2,VIEW*ASPECT/2,VIEW/2,-VIEW/2,.01,58);
 camera.position.set(0,5.78,21);camera.lookAt(0,3.73,0);camera.updateMatrixWorld();
 const target=new T.WebGLRenderTarget(1,1,{depthBuffer:true,stencilBuffer:false});
 const plateScene=new T.Scene(),plateCamera=new T.OrthographicCamera(-1,1,1,-1,0,1);
 const etching=new T.ShaderMaterial({uniforms:{plate:{value:target.texture},resolution:{value:new T.Vector2()},feet:{value:new T.Vector4()}},
    vertexShader:plateVS,fragmentShader:plateFS,depthTest:false,depthWrite:false});
 const screen=new T.Mesh(new T.PlaneGeometry(2,2),etching);
 screen.frustumCulled=false;plateScene.add(screen);
 const model=new T.Group();model.position.x=-.312;scene.add(model);
 let frame=new T.Matrix4();
 const frameAt=(origin,quaternion,fn)=>{
  const saved=frame;
  frame=saved.clone().multiply(new T.Matrix4().makeRotationFromQuaternion(quaternion).setPosition(...origin));
  fn();frame=saved;
 };
 const rotation=(x,y,z)=>new T.Quaternion().setFromEuler(new T.Euler(x,y,z,'YXZ'));
 const orient=v=>new T.Quaternion().setFromUnitVectors(axisZ,A(...v).normalize());
 const ankles=[];
 const anchors={};
 const pin=(id,p)=>{anchors[id]=A(...p).applyMatrix4(frame)};

 const packs=new Map();let part='body';
 const put=(geom,finish,x=0,y=0,z=0,rx=0,ry=0,rz=0)=>{
   if(geom.index){const non=geom.toNonIndexed();geom.dispose();geom=non}
   geom.deleteAttribute('uv');
   geom.applyMatrix4(new T.Matrix4().makeRotationFromEuler(new T.Euler(rx,ry,rz,'ZYX')).setPosition(x,y,z));
   geom.applyMatrix4(frame);
   const k=part+'|'+finish;
   if(!packs.has(k))packs.set(k,[]);
   packs.get(k).push(geom);
 };
 const box=(mat,x,y,z,w,h,d,r=.03,rx=0,ry=0,rz=0)=>put(new RoundedBoxGeometry(w,h,d,1,r),mat,x,y,z,rx,ry,rz);
 const cyl=(mat,x,y,z,r,h,axis='y',top=r)=>put(new T.CylinderGeometry(top,r,h,r<.03?8:r<.11?16:36),mat,x,y,z,axis==='z'?PI/2:0,0,axis==='x'?PI/2:0);
 const ball=(mat,x,y,z,a,b=a,c=a)=>put(new T.SphereGeometry(1,a<.06?10:32,a<.06?7:20).scale(a,b,c),mat,x,y,z);
 const tube=(mat,a,b,r,r2=r)=>{
   const start=A(...a),end=A(...b),delta=end.clone().sub(start);
   const q=new T.Quaternion().setFromUnitVectors(A(0,1,0),delta.clone().normalize());
   const mid=start.add(end).multiplyScalar(.5);
   put(new T.CylinderGeometry(r2,r,delta.length(),12).applyQuaternion(q),mat,...mid.toArray());
 };
 function wire(mat,points,r){
   put(new T.TubeGeometry(new T.CatmullRomCurve3(points.map(v=>A(...v))),22,r,7,false),mat);
 }
 // Closed superelliptic sections. Each row describes y, transverse and sagittal radii, x and z.
 function shell(mat,rings,p=.75){
   const pos=[],ix=[],N=40;
   const pow=a=>Math.sign(a)*Math.pow(Math.abs(a),p);
   for(let j=0;j<rings.length;j++){
    const [y,w,d,x=0,z=0]=rings[j];
    for(let i=0;i<N;i++){
     const t=TAU*i/N;
     pos.push(x+w*pow(Math.cos(t)),y,z+d*pow(Math.sin(t)));
     if(j){let a=(j-1)*N+i,b=(j-1)*N+(i+1)%N;ix.push(a,a+N,b,b,a+N,b+N)}
    }
   }
   const last=(rings.length-1)*N;
   for(let i=1;i<N-1;i++)ix.push(0,i,i+1,last,last+i+1,last+i);
   const geo=new T.BufferGeometry();geo.setAttribute('position',new T.Float32BufferAttribute(pos,3));geo.setIndex(ix);geo.computeVertexNormals();put(geo,mat);
 }
 // All bearing stacks are drilled and fastened on their local Z axis.
 function cap(x,y,z,r){
  cyl('blue',x,y,z,r,.019,'z');
  cyl('paper',x,y,z+.011,r*.68,.014,'z');
  cyl('titanium',x,y,z+.019,r*.35,.009,'z');
 }
 function ring(m,x,y,z,r,w,n=40){
  put(new T.TorusGeometry(r,w,6,n),m,x,y,z);
 }
 function hub(origin,normal,r,width,fasteners=8){
  frameAt(origin,orient(normal),()=>{
   cyl('cable',0,0,0,r,width,'z');
   const h=width*.5;
   cyl('ceramic',0,0,h-.018,r*1.025,.057,'z');
   cyl('titanium',0,0,h+.023,r*.931,.031,'z');
   cyl('paper',0,0,h+.045,r*.863,.035,'z');
   ring('alloy',0,0,h+.063,r*.564,r*.034,32);
   cyl('alloy',0,0,h+.068,r*.423,.04,'z');
   cyl('blue',0,0,h+.094,r*.345,.034,'z');
   cyl('paper',0,0,h+.115,r*.215,.018,'z');
   for(let i=0;i<fasteners;i++){
    const a=(i+.5)*TAU/fasteners;
    cap(r*.713*Math.cos(a),r*.713*Math.sin(a),h+.067,r*.077);
   }
   cyl('alloy',0,0,-h,r*.95,.052,'z');
   cyl('ceramic',0,0,-h-.031,r*.76,.028,'z');
   cyl('blue',0,0,-h-.051,r*.356,.035,'z');
  });
 }
 function strut(a,b,r){
  const start=A(...a),v=A(...b).sub(start);
  tube('titanium',a,b,r*.69);
  tube('paper',a,start.clone().addScaledVector(v,.58).toArray(),r,r);
  tube('deep',start.clone().addScaledVector(v,.54).toArray(),start.clone().addScaledVector(v,.586).toArray(),r*1.07);
  ball('titanium',...a,r*1.18);ball('ceramic',...b,r*.93);
 }
 // Skull. The optical bridge and the shell turn together towards the held sphere.
 part='control';
 cyl('cable',0,6.19,.0,.164,.64);
 for(const y of [6.09,6.159,6.228,6.297,6.366,6.435])cyl('alloy',0,y,0,.217,.052);
 for(const s of [-1,1]){
  tube('paper',[s*.292,6.049,.19],[s*.159,6.533,.147],.048,.033);
  wire('cable',[[s*.31,6.02,-.141],[s*.228,6.24,-.214],[s*.253,6.49,-.126]],.049);
 }
 pin('control',[-.25,6.20,-.1]);
 frameAt([0,6.88,.115],rotation(.238,.417,-.066),()=>{
  part='brain';
  shell('alloy',[[-.617,.124,.164,0,.113],[-.559,.243,.322,0,.067],[-.352,.406,.407],[-.049,.476,.464],[.212,.427,.412],[.374,.298,.324]],.78);
  shell('paper',[[.048,.453,.48,0,-.019],[.118,.472,.503,0,-.02],[.291,.452,.479,0,-.028],[.451,.374,.407,0,-.045],[.533,.226,.283,0,-.054],[.566,.088,.144,0,-.05]],.863);
  shell('ceramic',[[.112,.463,.5,0,-.027],[.135,.476,.514,0,-.026],[.181,.48,.511,0,-.026]],.77);
  pin('brain',[-.26,.366,.03]);
  for(const s of [-1,1]){
   wire('alloy',[[s*.327,.154,.369],[s*.326,.347,.291],[s*.27,.469,.188],[s*.219,.516,-.167],[s*.308,.384,-.359]],.012);
   for(let k=0;k<3;k++)box('blue',s*.448,.234+k*.046,-.1,.032,.018,.145,.006,0,0,s*.22);
   hub([s*.449,-.043,-.083],[s,0,0],.219,.098,6);
   tube('paper',[s*.432,-.137,-.069],[s*.279,-.461,.228],.068,.044);
   tube('cable',[s*.4,-.214,-.164],[s*.269,-.45,-.087],.047);
   cap(s*.257,-.436,.293,.034);
  }
  shell('ceramic',[[-.559,.147,.102,0,.316],[-.522,.191,.104,0,.338],[-.399,.273,.128,0,.319],[-.263,.377,.133,0,.264],[-.221,.391,.157,0,.243]],.71);
  for(let i=0;i<4;i++)box('alloy',0,-.491+i*.053,.45,.109+.032*i,.019,.023,.009);
  part='sensors';
  shell('deep',[[-.272,.228,.072,0,.35],[-.223,.377,.17,0,.29],[-.102,.441,.206,0,.281],[.082,.452,.223,0,.283],[.113,.376,.181,0,.317]],.63);
  wire('ceramic',[[-.428,.057,.363],[-.315,.076,.476],[0,.087,.508],[.315,.076,.476],[.428,.057,.363]],.014);
  for(const s of [-1,1]){
   const x=.207*s;
   cyl('alloy',x,-.07,.475,.103,.05,'z');
   ring('white',x,-.07,.505,.082,.012,24);
   cyl('lens',x,-.07,.505,.065,.026,'z');
   ball('paper',x-.014,-.042,.525,.023);
  }
  box('titanium',0,-.065,.486,.118,.089,.053,.015);
  pin('sensors',[.195,-.058,.514]);
 });
 // Pectoral fairings, exposed shoulder bridge, sternum and thoracic spine.
 part='body';
 shell('cable',[[4.722,.331,.253],[5.006,.613,.338],[5.612,.839,.424],[5.93,.716,.341],[6.111,.389,.249]],.74);
 cyl('paper',0,6.07,.0,.344,.106,'y',.288);
 cyl('titanium',0,6.118,.0,.307,.041);
 cyl('alloy',0,5.74,.0,.23,2.09,'x');
 for(const s of [-1,1]){
  shell('ceramic',[[5.233,.126,.23,s*.19,.21],[5.343,.296,.318,s*.358,.158],[5.699,.382,.361,s*.434,.117],[5.881,.311,.322,s*.428,.092],[6.02,.204,.24,s*.292,.061]],.81);
  wire('paper',[[.08*s,5.786,.482],[.441*s,5.872,.419],[.785*s,5.825,.286],[.946*s,5.741,.144]],.042);
  wire('alloy',[[.06*s,5.434,.492],[.269*s,5.401,.477],[.538*s,5.437,.447],[.799*s,5.511,.207]],.015);
  for(let k=0;k<3;k++)box('alloy',s*(.549+k*.035),5.536+k*.057,.446,.161,.021,.039,.007,0,s*.412,s*.08);
  cap(.262*s,5.681,.481,.032);
  for(let i=0;i<3;i++)wire(i===1?'alloy':'ceramic',[[s*.143,5.207-i*.132,.389],[s*.409,5.187-i*.136,.336],[s*(.633-.057*i),5.23-i*.115,.175],[s*(.68-.061*i),5.293-i*.122,-.124]],.047);
  strut([s*.432,4.083,-.06],[s*.564,4.99,.102],.068);
  wire('cable',[[.661*s,5.5,-.169],[.641*s,5.051,-.257],[s*.413,4.55,-.233],[s*.468,4.042,-.121]],.046);
 }
 shell('paper',[[5.079,.077,.048,0,.342],[5.481,.121,.093,0,.418],[5.806,.169,.083,0,.434],[5.994,.231,.121,0,.276]],.71);
 for(const y of [5.6,5.706])box('blue',0,y,.52,.224,.051,.026,.006,0,0,.235);
 part='compute';
 cyl('deep',0,4.519,0,.297,.934);
 for(let i=0;i<6;i++){
  const y=4.121+i*.143,w=.379+.014*Math.abs(i-2);
  shell(i%2===0?'alloy':'ceramic',[[y,w-.03,.252],[y+.023,w,.304],[y+.091,w+.012,.319],[y+.129,w-.011,.287]],.74);
 }
 box('titanium',0,4.568,.33,.364,.646,.129,.056);
 box('paper',0,4.568,.399,.272,.558,.066,.036);
 for(let i=0;i<6;i++)box('blue',0,4.384+i*.069,.437,.174,.023,.014,.006);
 pin('compute',[.127,4.563,.43]);
 part='body';
 shell('cable',[[3.32,.292,.233],[3.565,.606,.354],[3.893,.661,.379],[4.041,.454,.31]],.8);
 shell('ceramic',[[3.373,.148,.133,0,.156],[3.465,.259,.174,0,.199],[3.807,.59,.251,0,.16],[3.917,.681,.307,0,.064],[4.011,.536,.358],[4.124,.412,.261]],.81);
 shell('titanium',[[3.912,.681,.384,0,.018],[3.964,.671,.387,0,.014]]);
 box('alloy',0,3.912,.421,.368,.177,.081,.04);
 for(let j=0;j<4;j++)box('deep',-.093+j*.062,3.92,.464,.021,.068,.014,.006);
 for(const s of [-1,1])cap(.313*s,3.806,.411,.026);
 pin('body',[-.432,3.92,.249]);
 // Two-piece actuator links. Each local Y axis spans a pair of joint centres.
 function bridge(lower,upper,outward,r,kind,side){
  const foot=A(...lower),vec=A(...upper).sub(foot),L=vec.length(),y=vec.clone().normalize();
  const x=y.clone().cross(A(...outward)).normalize(),z=x.clone().cross(y);
  const basis=new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(x,y,z));
  frameAt(lower,basis,()=>{
   const w=r;
   const shin=kind==='shin', fore=kind==='forearm', thigh=kind==='thigh';
   const a=L*(shin ? .12 : .139), b=L*(fore ? .813 : .827);
   cyl('cable',0,L*.5,0,w*.566,L*.9,'y',w*.763);
   strut([-.67*w,.075*L,.039],[-.72*w,.93*L,.071],.194*w);
   strut([.75*w,.122*L,-.02],[.72*w,.918*L,-.039],.232*w);
   const rows=[
    [a,w*(shin ? .41 : .49),w*.59],
    [a+.071,w*.663,w*.758],
    [L*.58,w*.934,w*.92],
    [b-.07,w*.94,w*1.03],
    [b,w*.712,w*.765]
   ];
   shell('paper',rows,.745);
   shell('titanium',[[a-.048,w*.439,w*.48],[a,w*.524,w*.616],[a+.018,w*.506,w*.592]],.79);
   shell('ceramic',[[a+.109,w*.253,w*.18,0,w*.651],[a+.181,w*.44,w*.235,0,w*.645],[b-.092,w*.684,w*.266,0,w*.823],[b-.021,w*.518,w*.228,0,w*.739]],.72);
   const mid=L*.481;
   box('alloy',0,mid,w*.946,w*.142,(b-a)*.522,w*.067,.012,.084);
   for(const k of [-1,1]){
    cap(k*.352*w,b-.094,w*1.059,w*.114);
    if(shin||thigh)cap(k*.211*w,a+.197,w*.875,w*.084);
    wire('alloy',[[k*w*.471,a+.124,w*.604],[k*w*.641,.518*L,w*.68],[k*w*.714,b-.077,w*.79]],.009);
   }
   if(fore||thigh)for(let i=0;i<3;i++)box('alloy',.44*w,L*.55+.061*i,.854*w,w*.346,.018,w*.182,.007,.0,.168,.162);
   if(!thigh){
    const s=side;
    const track=[[s*.32*w,L*.083,-w*.301],[s*1.02*w,a,-.031],[s*1.18*w,L*.452,-.02],[s*1.212*w,L*.812,-.012],[s*.582*w,L*.94,-w*.051]];
    wire('cable',track,shin ? .022 : .028);
    if(!shin)wire('alloy',track.map(([u,v,d])=>[u+s*.041,v,d]),.013);
   }
   if(kind==='upper'&&side<0)pin('arm',[0,.55*L,w]);
  });
 }
 function fingers(points,size){
  const r=size;
  for(let j=0;j<points.length-1;j++){
    const a=points[j],b=points[j+1];
    ball('cable',...a,r);
    tube(j===0?'alloy':'paper',a,b,r*.843,r*.716);
    const t=A(...a).lerp(A(...b),.81);
    tube('titanium',t.toArray(),b,r*.768,r*.804);
  }
  ball('alloy',...points.at(-1),r*.76);
 }
 for(const side of [-1,1]){
  const s=side,raised=s===1;
  const shoulder=[s*1.007,5.747,0],elbow=raised?[1.37,4.54,.087]:[-1.291,4.556,-.209];
  const palmOffset=[.231,.067,.036];
  const wrist=raised?[1.527,5.405,1.087]:[-1.602,3.508,.246];
  part='arm';
  ball('alloy',...shoulder,.342,.353,.325);
  hub([s*1.094,5.739,.091],[s*.862,.103,.702],.337,.303);
  bridge(elbow,shoulder,[s*.596,0,.823],.248,'upper',s);
  wire('cable',[[s*.689,5.84,-.241],[s*1.014,6.046,-.248],[s*1.364,5.921,-.227],[s*1.478,5.484,-.192],[s*1.328,5.112,-.202]],.036);
  part='parts';
  hub(elbow,[s*.882,.026,.354],.226,.355,6);
  part='arm';
  bridge(wrist,elbow,[s*.733,-.01,.647],.239,'forearm',s);
  part='hand';
  ball('cable',...wrist,.147);
  if(!raised){
   cyl('ceramic',-1.609,3.479,.249,.163,.153);
   cyl('alloy',-1.609,3.422,.249,.166,.048);
   box('alloy',-1.621,3.231,.263,.288,.35,.322,.064,.075,.209,-.037);
   box('ceramic',-1.738,3.237,.274,.13,.303,.269,.043,.098,.121,-.025);
   for(let i=0;i<4;i++){
    const px=-1.747+i*.059,py=3.084,pz=.152+i*.079,len=[.105,.135,.146,.127][i];
    fingers([[px,py,pz],[px-.016,py-len,pz+.023],[px+.036,py-1.83*len,pz+.062],[px+.125,py-2.322*len,pz+.077]],.047);
   }
   fingers([[-1.555,3.319,.421],[-1.486,3.198,.493],[-1.443,3.091,.516],[-1.444,3.001,.48]],.061);
  }else{
   // An open palm. Four linked fingers and an opposed thumb cup the world model.
   frameAt(palmOffset,rotation(0,0,0),()=>{
   tube('paper',[1.296,5.338,1.051],[1.223,5.551,1.361],.14,.164);
   tube('cable',[1.273,5.399,1.133],[1.249,5.456,1.202],.172);
   box('alloy',1.214,5.567,1.382,.47,.187,.484,.082,-.209,-.082,.015);
   box('ceramic',1.233,5.507,1.387,.441,.106,.466,.047,-.182,-.069);
   for(let i=0;i<4;i++){
    const x=1.045+.113*i,y=5.621+.008*i,z=1.566-.021*Math.abs(1.4-i),k=(i-1.5)*.059;
    const L=[.89,1,1.07,.984][i];
    fingers([[x,y,z],[x+k*.4,y+.019,z+.193*L],[x+k*.924,y+.119*L,z+.358*L],[x+k*1.27,y+.242*L,z+.462*L]],.054);
   }
   fingers([[1.42,5.56,1.252],[1.557,5.639,1.32],[1.674,5.79,1.446],[1.689,5.909,1.54]],.073);
   pin('hand',[1.397,5.656,1.825]);
   });
  }
  const hip=[s*.451,3.613,.013],knee=raised?[.603,1.933,-.074]:[-.698,1.986,.531];
  const ankle=raised?[.829,.419,-.478]:[-.921,.418,.458];
  part='parts';
  hub(hip,[s*.943,.006,.164],.266,.52);
  part='body';
  bridge(knee,hip,[s*.329,-.075,.956],.346,'thigh',s);
  part='parts';
  hub(knee,[s*.854,-.077,.29],.279,.396);
  if(!raised)pin('parts',[knee[0]-.197,knee[1],knee[2]+.102]);
  box('alloy',knee[0],knee[1],knee[2]+.217,.329,.33,.172,.061,.08,s*.05,-s*.053);
  part='body';
  bridge(ankle,knee,[s*.172,-.023,1],.277,'shin',s);
  part='parts';
  hub(ankle,[s*.916,0,.104],.16,.248,5);
  part='body';
  frameAt([ankle[0],0,ankle[2]],rotation(0,s*.245,0),()=>{
   ankles.push(A(0,.049,.246).applyMatrix4(frame));
   box('cable',0,.098,.194,.562,.122,1.055,.057);
   box('paper',0,.184,.183,.552,.103,1.066,.045);
   box('alloy',0,.29,-.038,.469,.221,.527,.067);
   box('ceramic',0,.275,.355,.496,.183,.668,.085,.128);
   for(let i=0;i<4;i++)box('deep',0,.237,.483+.051*i,.524,.024,.019,.005);
   for(let i=0;i<3;i++)box('titanium',0,.363-.016*i,.221+i*.078,.394,.026,.031,.008,.117);
  });
 }

 // The sphere and the simulation surface live in the same 3D frame as the figure.
 part='world';
 const sphere=[1.398,6.305,1.618];
 ball('ball',...sphere,.454);pin('world',[1.642,6.392,1.792]);
 for(const [r,ax,ay,az] of [[.535,1.32,.04,.46],[.56,-1.208,.203,-.612]]){
   put(new T.TorusGeometry(r,.0073,5,68), 'blue',...sphere,ax,ay,az);
 }
 ball('blue',1.901,6.47,1.561,.033);
 part='data';
 const surface=(i,j)=>{
  const x=.16+i*.163,z=.695-j*.171;
  return [x,.012+.358*Math.exp(-(((x-1.48)**2+(z+.43)**2)/.236))+.116*Math.exp(-(((x-.73)**2+z*z)/.182)),z];
 };
 for(let i=0;i<=12;i++){
   wire('grid',Array.from({length:11},(_,j)=>surface(i,j)),.006);
 }
 for(let j=0;j<=10;j++){
   wire('grid',Array.from({length:13},(_,i)=>surface(i,j)),.006);
 }
 pin('data',surface(9,6));
 const meshes=[];
 for(const [k,geos] of packs){
  const [id,key]=k.split('|');
  const paint=new T.ShaderMaterial({vertexShader:surfaceVS,fragmentShader:surfaceFS,
   uniforms:{finish:{value:new T.Vector2(...steel[key])},focus:{value:0}}});
  const mesh=new T.Mesh(mergeGeometries(geos),paint);
  mesh.userData={id,key};model.add(mesh);meshes.push(mesh);
  for(const g of geos)g.dispose();
 }
 packs.clear();
 let yaw=rest,active='',tick=0;
 function draw(){
   tick=0;model.rotation.y=yaw;model.updateMatrixWorld();
   const feet=ankles.flatMap(a=>{
     const v=a.clone().applyMatrix4(model.matrixWorld).project(camera);
     return [(v.x+1)/2,(v.y+1)/2];
   });
   etching.uniforms.feet.value.set(...feet);
   renderer.setRenderTarget(target);
   renderer.render(scene,camera);
   renderer.setRenderTarget(null);
   renderer.render(plateScene,plateCamera);
   const coords={};
   for(const [id,v] of Object.entries(anchors)){
    const p=v.clone().applyMatrix4(model.matrixWorld).project(camera);
    coords[id]=[(p.x+1)*.5,(1-p.y)*.5];
   }
   project(coords);
 }
 const queue=()=>{if(!tick)tick=requestAnimationFrame(draw)};
 function setFocus(key){
  if(key===active)return;
  active=key;
  for(const object of meshes)object.material.uniforms.focus.value=Number(object.userData.id===key);
  queue();
 }
 function resize(){
   const h=Math.min(1870,Math.max(842,Math.round(canvas.clientHeight*Math.min(2.5,Math.max(2,devicePixelRatio||1)))));
   const w=Math.round(h*ASPECT);
   if(canvas.height===h&&canvas.width===w)return;
   renderer.setSize(w,h,false);target.setSize(w,h);etching.uniforms.resolution.value.set(w,h);queue();
 }
 const ray=new T.Raycaster();
 function hit(x,y){
   ray.setFromCamera(new T.Vector2(x*2-1,1-y*2),camera);
   return ray.intersectObjects(meshes,false)[0]?.object.userData.id;
 }
 const move=d=>{yaw=Math.max(-.78,Math.min(1.18,yaw+d));queue()};
 const home=()=>{yaw=rest;queue()};
 resize();
 if(tick)cancelAnimationFrame(tick);
 draw();
 return {setFocus,move,home,hit,resize,dispose(){
  if(tick)cancelAnimationFrame(tick);
  for(const m of meshes){m.geometry.dispose();m.material.dispose()}
  target.dispose();etching.dispose();screen.geometry.dispose();renderer.dispose();
 }};
}
