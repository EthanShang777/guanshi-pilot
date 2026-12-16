/* Guanshi. Parametric humanoid, model-space callouts, studio reflections and contact shading.
 * Run node tools/build-sector-robot.mjs to build the self-contained browser module.
 */
import * as T from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
const PI=Math.PI, TAU=PI*2, ASPECT=.86, rest=.37;
const A=(x,y,z)=>new T.Vector3(x,y,z),axisZ=A(0,0,1);
const finishes={
  frost:[.928,.45,.167],silver:[.767,.4,.33],nickel:[.505,.295,.785],tungsten:[.245,.32,.89],
  carbon:[.123,.47,.29],black:[.074,.25,.46],inset:[.034,.55,.11],seal:[.088,.69,.14],
  glass:[.046,.104,.78],optic:[.095,.155,.89],edge:[.51,.18,.89],white:[.98,.16,.1],
  blue:[.6,.125,.79],led:[1,.1,.2],green:[1,.04,.31]
};
const surfaceVS=`
 varying vec3 vn;
 varying vec3 objectPoint;
 varying float height;
 void main(){
   vn=normalize(normalMatrix*normal);
   objectPoint=position;
   height=position.y;
   gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);
 }`;
const surfaceFS=`
 uniform vec3 finish;
 uniform float selected;
 uniform float kind;
 uniform float dim;
 varying vec3 vn;
 varying vec3 objectPoint;
 varying float height;
 float panel(vec3 r,vec3 light,vec3 right,float w,float h,float blur){
   vec3 nn=normalize(light);
   float d=dot(r,nn);
   if(d<.05)return 0.;
   vec3 u=normalize(cross(nn,right)),v=cross(nn,u);
   vec2 hit=abs(vec2(dot(r,u),dot(r,v)))/d;
   vec2 k=1.-smoothstep(vec2(w,h)-blur,vec2(w,h)+blur,hit);
   return k.x*k.y;
 }
 float hash(vec2 p){
   vec3 q=fract(vec3(p.xyx)*vec3(.1031,.103,.0973));
   q+=dot(q,q.yzx+33.33);
   return fract((q.x+q.y)*q.z);
 }
 void main(){
   vec3 n=normalize(vn);
   vec3 view=vec3(0.,0.,1.);
   float facing=clamp(n.z,0.,1.);
   float fresnel=pow(1.-facing,3.);
   float key=dot(n,normalize(vec3(-.71,.721,.325)));
   float fill=dot(n,normalize(vec3(.77,.61,.12)));
   float back=dot(n,normalize(vec3(.67,.52,-.74)));
   vec3 r=reflect(-view,n);
   float g=finish.x, rough=finish.y, metal=finish.z;
   float h=rough*rough*2.8+.018;
   vec3 v=vec3(.0,1.,.0);
   float left=panel(r,vec3(-.73,.54,.5),v,.38,.91,h);
   float top=panel(r,vec3(.18,.88,-.35),vec3(.1,.05,1.),1.3,.37,h*.74);
   float side=panel(r,vec3(.87,.18,-.52),v,.21,1.4,h*.82);
   float glint=panel(r,vec3(-.57,-.03,-.8),v,.092,.94,h*.51);
   float slit=panel(r,vec3(-.91,.07,.15),v,.061,.83,h*.41);
   float front=panel(r,vec3(.59,.28,.69),v,.17,.75,h*1.17);
   float horizon=smoothstep(-.01-rough*.33,.014+rough*.33,r.y);
   vec3 white=vec3(.96,.977,1.), frost=vec3(.715,.808,.964),cold=vec3(.44,.614,.92);
   vec3 irradiance=vec3(.238,.259,.292)+white*(.28+.489*smoothstep(-.54,.961,key))+
     frost*(.255*max(0.,fill)) + cold*.52*pow(max(0.,back),3.);
   irradiance*=.789+.211*smoothstep(-.73,.3,n.y);
   vec3 color=g*irradiance;
   vec3 highlights=white*(left*.457+top*.827+slit*.455)+frost*(front*.225)+
     vec3(.55,.71,.963)*(side*.68)+vec3(.72,.86,1.)*glint*.55;
   float shine=mix(.18,.78,metal)+fresnel*.42;
   color+=highlights*shine;
   color+=(.041+.096*g)*metal*horizon*white;
   color+=vec3(.064,.088,.114)*smoothstep(.51,.99,n.x)*(.23+max(0.,n.y)*.3);
   color+=vec3(.053,.116,.172)*metal*pow(max(0.,dot(r,normalize(vec3(-.77,-.54,.08)))),6.);
   color*=.975+.022*sin(objectPoint.y*17.4+objectPoint.z*3.21+objectPoint.x*.9);
   color+=fresnel*mix(vec3(.1,.17,.23),vec3(.28,.58,.84),smoothstep(-.2,1.,n.x))*(.4+.58*metal);
   color+=vec3(.023,.051,.065)*pow(max(0.,-n.y),2.);
   if(kind==1.){
     // Smoked optical glass, with the upper studio aperture reflected across the brow.
     float t=smoothstep(.045,.61,r.y);
     color=vec3(.014,.023,.038)+vec3(.072,.097,.127)*t+.013*white*horizon;
     color+=highlights*(.25+.44*fresnel)+vec3(.125,.193,.285)*fresnel;
     color+=white*.081*exp(-abs(r.y-.34-r.x*.09)*38.);
     color+=vec3(.20,.24,.292)*pow(max(0.,dot(r,normalize(vec3(.54,.824,-.04)))),23.);
   }
   if(kind==2.)color=mix(color,vec3(.035,.155,.56),.73)+.32*highlights;
   if(kind==3.)color=vec3(.29,.89,1.);
   if(kind==4.)color=vec3(.13,.45,1.);
   if(kind==5.)color*=.935+.065*sin((objectPoint.y+objectPoint.x*.26)*510.);
   if(kind<=2.||kind==5.){
     color+=.022*(hash(gl_FragCoord.xy)-.5);
     color*=mix(1.,.935,dim);
     vec3 treatment=color*vec3(.51,.70,1.)+vec3(.022,.073,.223);
     treatment+=vec3(.042,.185,.429)*(.08+.89*pow(1.-facing,2.3));
     color=mix(color,treatment,selected*.805);
   }
   gl_FragColor=vec4(clamp(color,.0,1.),1.-selected*.24);
 }`;
const postVS=`varying vec2 vUV;void main(){vUV=uv;gl_Position=vec4(position.xy,0.,1.);}`;
const postFS=`
 uniform sampler2D source;
 uniform sampler2D depth;
 uniform vec2 size;
 uniform float viewHeight;
 varying vec2 vUV;
 void main(){
   vec4 col=texture2D(source,vUV);
   if(col.a<.5)discard;
   float z=texture2D(depth,vUV).x;
   float sum=0.,edge=0.;
   vec2 p=vec2(.822,.57);
   float spread=size.y/viewHeight;
   vec3 glow=vec3(0.);
   for(int i=0;i<16;i++){
     float t=float(i)/16.;
     float r=.014+.196*t*t;
     vec2 uv=vUV+(spread*r)*p/size;
     float dz=(z-texture2D(depth,uv).x)*12.;
     sum+=smoothstep(.008,r*.9+.013,dz)*(1.-smoothstep(.03,.5,dz))*(1.-t*.41);
     vec4 other=texture2D(source,uv);
     if(i<7 && col.a<.91 && (other.a<.45||other.a>.91))edge+=1.;
     vec3 c=other.rgb;
     glow+=c*max(0.,min(c.g,c.b)-c.r-.25);
     p=mat2(-.7374,.67549,-.67549,-.7374)*p;
   }
   col.rgb*=max(.47,1.-sum*.088);
   col.rgb+=glow*.059;
   col.rgb+=vec3(.045,.162,.439)*smoothstep(.0,5.,edge);
   col.a=1.;
   gl_FragColor=col;
 }`;
export function createRobot(canvas,project){
 const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:false,powerPreference:'low-power'});
 const scene=new T.Scene(),camera=new T.OrthographicCamera(-3,3,3,-3,.01,12.01);
 const target=new T.WebGLRenderTarget(2,2,{depthBuffer:true,stencilBuffer:false,depthTexture:new T.DepthTexture(2,2)});
 const postScene=new T.Scene(),postCamera=new T.OrthographicCamera(-1,1,1,-1,0,1);
 const post=new T.ShaderMaterial({vertexShader:postVS,fragmentShader:postFS,depthTest:false,depthWrite:false,
   uniforms:{source:{value:target.texture},depth:{value:target.depthTexture},size:{value:new T.Vector2()},viewHeight:{value:6}}});
 const screen=new T.Mesh(new T.PlaneGeometry(2,2),post);
 screen.frustumCulled=false;postScene.add(screen);
 const model=new T.Group();scene.add(model);

 let frame=new T.Matrix4();
 const frameAt=(origin,quaternion,fn)=>{
  const saved=frame;
  frame=saved.clone().multiply(new T.Matrix4().makeRotationFromQuaternion(quaternion).setPosition(...origin));
  fn();frame=saved;
 };
 const rotation=(x,y,z)=>new T.Quaternion().setFromEuler(new T.Euler(x,y,z,'YXZ'));
 const orient=v=>new T.Quaternion().setFromUnitVectors(axisZ,A(...v).normalize());

 const anchors={},sites={};
 let zone='';
 // A functional group can have several distinct physical targets, e.g. both wrists.
 function locate(key,id,center,marker,span,yaw,pitch=.048,primary=true){
  zone=key;
  const location={key,id,center:A(...center).applyMatrix4(frame),point:A(...marker).applyMatrix4(frame),span,yaw,pitch};
  sites[key]=location;
  if(primary)anchors[id]=location;
 }
 const packs=new Map();
 const put=(geom,finish,x=0,y=0,z=0,rx=0,ry=0,rz=0)=>{
   if(geom.index){const non=geom.toNonIndexed();geom.dispose();geom=non}
   geom.deleteAttribute('uv');
   geom.applyMatrix4(new T.Matrix4().makeRotationFromEuler(new T.Euler(rx,ry,rz,'ZYX')).setPosition(x,y,z));
   geom.applyMatrix4(frame);
   const k=zone+'|'+finish;
   if(!packs.has(k))packs.set(k,[]);
   packs.get(k).push(geom);
 };
 const box=(mat,x,y,z,w,h,d,r=.03,rx=0,ry=0,rz=0)=>put(new RoundedBoxGeometry(w,h,d,2,r),mat,x,y,z,rx,ry,rz);
 const cyl=(mat,x,y,z,r,h,axis='y',top=r)=>put(new T.CylinderGeometry(top,r,h,r<.03?8:r<.11?20:48),mat,x,y,z,axis==='z'?PI/2:0,0,axis==='x'?PI/2:0);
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
 // Smooth longitudinal sections with a superellipse cross-section. Zero radians
 // looks forward. Angular cuts expose the graphite structure under the panels.
 function surface(mat,rows,power=.78,start=-PI,stop=PI,shape=null,steps=56){
  const closed=stop-start>TAU-.001;
  if(rows.length>=5){
   const smooth=[];
   for(let j=0;j<rows.length-1;j++){
    const a=rows[Math.max(0,j-1)],b=rows[j],c=rows[j+1],d=rows[Math.min(rows.length-1,j+2)];
    smooth.push(b);
    for(const t of [1/3,2/3]){
     const r=[b[0]+t*(c[0]-b[0])];
     for(let k=1;k<5;k++){
      const u=b[k]||0,v=c[k]||0,dl=(c[0]-b[0]);
      const m=(v-(a[k]||0))/(c[0]-a[0])*dl,n=((d[k]||0)-u)/(d[0]-b[0])*dl;
      r.push(u+(v-u)*t*t*(3-2*t)+m*t*(1-t)*(1-t)-n*t*t*(1-t));
     }
     smooth.push(r);
    }
   }
   smooth.push(rows.at(-1));rows=smooth;
  }
  const data=[],indices=[],powerFn=a=>Math.sign(a)*Math.pow(Math.abs(a),power);
  const at=(row,angle)=>{
   const [y,w,d,x=0,z=0]=row;
   const p=[x+w*powerFn(Math.sin(angle)),y,z+d*powerFn(Math.cos(angle))];
   return shape?shape(p,angle,row):p;
  };
  const N=closed?steps:steps+1;
  for(let j=0;j<rows.length;j++){
   for(let i=0;i<N;i++){
    const a=start+(stop-start)*i/steps;
    data.push(...at(rows[j],a));
    if(j&&i<steps){
     const lo=(j-1)*N+i,hi=(j-1)*N+(i+1)%N;
     indices.push(lo,hi,lo+N,hi,hi+N,lo+N);
    }
   }
  }
  if(closed){
   const last=(rows.length-1)*N;
   for(let i=1;i<N-1;i++)indices.push(0,i+1,i,last,last+i,last+i+1);
  }
  const g=new T.BufferGeometry();
  g.setAttribute('position',new T.Float32BufferAttribute(data,3));g.setIndex(indices);g.computeVertexNormals();
  put(g,mat);
 }
 function screw(x,y,z,r=.016){
  cyl('inset',x,y,z,r,.012,'z');
  cyl('nickel',x,y,z+.006,r*.735,.008,'z');
  put(new T.CylinderGeometry(r*.41,r*.41,.008,6),'inset',x,y,z+.009,PI/2);
 }
 function bar(m,a,b,r,style='silver'){
   const start=A(...a),vec=A(...b).sub(start),p=t=>start.clone().addScaledVector(vec,t).toArray();
   tube(m,a,b,r*.68);
   tube(style,p(.03),p(.59),r,r*.97);
   tube('seal',p(.53),p(.61),r*1.06);
   tube('black',p(.868),b,r*.826);
 }
 function span(a,b,front,fn){
  const delta=A(...b).sub(A(...a)),L=delta.length(),y=delta.normalize();
  const x=y.clone().cross(A(...front)).normalize(),z=x.clone().cross(y);
  frameAt(a,new T.Quaternion().setFromRotationMatrix(new T.Matrix4().makeBasis(x,y,z)),()=>fn(L));
 }
 // The motor is recessed into a fork and shares its axis with both bearing caps.
 function bearing(c,normal,r,w){
  frameAt(c,orient(normal),()=>{
   cyl('seal',0,0,0,r,w,'z');
   for(const s of [-1,1]){
    const disk=(m,t,dr,h)=>cyl(m,0,0,(w/2+t)*s,r*dr,h,'z');
    disk('carbon',-.027,.991,.068);disk('black',.009,.907,.019);
    disk('tungsten',.023,.817,.027);disk('seal',.041,.776,.019);
    disk('black',.051,.623,.01);disk('carbon',.058,.526,.011);
    disk('tungsten',.065,.241,.009);
    if(s>0)for(let j=0;j<6;j++){
     const angle=(j+.5)*TAU/6;
     screw(Math.cos(angle)*.687*r,Math.sin(angle)*.687*r,w/2+.05,r*.044);
    }
   }
  });
 }
 function pivot(start,end,rot,fn){
  frameAt(start,rot,()=>frameAt(end,rotation(0,0,0),fn));
 }
 // Rest pose: a forward foot with a flexed knee, opposite shoulder forward.
 // The chest and pelvis counter-rotate about a common lumbar pivot.
 pivot([.108,4.366,.011],[0,-4.366,0],rotation(.058,-.124,-.034),()=>{
  locate('collar','control',[0,6.71,0],[-.442,6.594,.266],1.88,.958,.026);
  surface('seal',[[6.176,.62,.315],[6.37,.842,.396],[6.478,.841,.39],[6.545,.738,.375],[6.612,.534,.34],
    [6.711,.33,.274],[6.789,.267,.238],[6.959,.225,.216],[7.144,.209,.219]],.824);
  cyl('carbon',0,7.064,0,.223,.157);
  cyl('tungsten',0,7.062,0,.226,.014);
  for(const s of [-1,1]){
   wire('black',[[s*.183,7.018,-.133],[s*.224,6.778,-.13],[s*.438,6.619,-.187],[s*.732,6.477,-.213]],.008);
   wire('carbon',[[s*.218,6.968,.043],[s*.251,6.786,.062],[s*.358,6.677,.118],[s*.639,6.523,.213]],.006);
  }
  // One continuous dark optical surface and an inset rear housing.
  frameAt([0,7.405,.126],rotation(.005,.319,.026),()=>{
   const head=[[-.463,.094,.112,0,.103],[-.448,.156,.181,0,.085],[-.414,.205,.232,0,.066],[-.32,.238,.278,0,.044],
      [-.187,.281,.326,0,.015],[-.042,.316,.358,0,.006],[.093,.33,.366,0,.008],[.183,.329,.357,0,.002],
      [.281,.306,.325,0,-.009],[.358,.265,.28,0,-.02],[.426,.184,.219,0,-.027],[.463,.092,.113,0,-.029],[.475,.007,.012,0,-.028]].map(([y,w,d,x,z])=>[y,w*1.112,d*1.102,x,z]);
   locate('crown','brain',[0,.028,0],[-.197,.351,.063],1.74,-.63,-.038);
   surface('optic',head,.856,-PI,PI,null,72);
   locate('vision','sensors',[0,-.041,.115],[-.251,-.112,.232],1.48,-.29,.028);
   const front=head.map(([y,w,d,x,z])=>[y,w+.002,d+.004,x,z]);
   surface('glass',front,.856,-1.149,1.149,null,56);
   locate('temple','world',[0,.025,.005],[.292,.145,.236],1.75,-1.116,.117);
   // The temple seam curves with the shell. No eyes, projecting lenses or visor bars.
   for(const s of [-1,1]){
    const edge=t=>1.15+.312*(t+.1)-.112*Math.cos(5*t);
    const seam=head.slice(2,-1).map(([y,w,d,x,z])=>[s*(w+.004)*Math.sin(edge(y))**.856,y,z+(d+.005)*Math.cos(edge(y))**.856]);
    wire('nickel',seam,.009);
    wire('blue',seam.slice(2,-1).map(([x,y,z])=>[x+s*.003,y,z+.007]),.0053);
   }
   const cover=head.slice(2,-1).map(([y,w,d,x,z])=>[y,w+.008,d+.007,0,z-.003]);
   surface('tungsten',cover,.865,1.314,TAU-1.314,null,52);
   for(let i=0;i<3;i++)box('inset',0,-.237+.037*i,-.305-i*.013,.219,.012,.021,.006);
  });
  locate('chest','body',[0,5.719,0],[.523,5.862,.364],3.24,-.167,.081);
  // A single chest fairing with a low shoulder seam and a gently tapered waist.
  surface('seal',[[4.66,.467,.343],[4.873,.559,.357],[5.352,.631,.417],[5.88,.749,.462],
    [6.219,.807,.419],[6.381,.844,.398],[6.468,.812,.379],[6.501,.621,.335]],.701);
  const fairing=[[4.866,.505,.349,0,.021],[4.894,.564,.397,0,.026],[4.951,.587,.422,0,.038],
    [5.284,.63,.437,0,.051],[5.67,.712,.472,0,.068],[5.897,.754,.489,0,.071],[6.131,.761,.471,0,.051],
    [6.315,.733,.431,0,.031],[6.381,.709,.416,0,.019],[6.411,.671,.388,0,.011]];
  const cut=([x,y,z],angle)=>[x,y-.181*Math.pow(Math.abs(Math.sin(angle)),3)*Math.max(0,(y-5.39)),z];
  surface('frost',fairing,.691,-1.35,1.35,cut,68);
  const under=fairing.map(([y,w,d,x,z])=>[y,w-.027,d-.024,x,z-.018]);
  surface('silver',under,.702,-1.457,1.457,cut,60);
  surface('silver',fairing.map(([y,w,d])=>[y,w*.958,d*.923,0,-.092]),.72,1.996,TAU-1.996,cut,48);
  for(let i=0;i<4;i++)box('carbon',0,6.01-i*.033,-.548,.296,.016,.021,.006);
  for(const s of [-1,1]){
   for(let i=0;i<6;i++)box('carbon',s*(.585+.013*i),5.226+i*.072,-.037,.024,.033,.204,.01,0,-s*.031,-s*.127);
   tube('seal',[s*.711,6.314,0],[s*1.013,6.339,0],.225);
  }
  for(let j=0;j<2;j++)box('blue',0,5.892+j*.066,.562-j*.005,.198,.032,.013,.005,.036,0,.227);
  locate('core','compute',[0,4.93,.005],[.312,4.716,.318],2.61,.887,.045);
  surface('carbon',[[4.236,.39,.296],[4.316,.465,.373],[4.427,.521,.384],[4.677,.553,.389],[4.832,.557,.394],[4.902,.524,.377]],.819);
  for(let j=0;j<4;j++){
    const y=4.556+j*.065,w=.539+j*.006;
    surface('seal',[[y,w,.39],[y+.008,w+.001,.392],[y+.021,w-.003,.385]],.8);
  }
  for(const s of [-1,1]){
   box('black',s*.467,4.714,.264,.076,.243,.045,.021,.014,s*.895);
   box('nickel',s*.479,4.748,.276,.025,.079,.008,.003,.014,s*.895);
  }
  for(const s of [-1,1]){
   const near=s<0,side=near?'near':'far';
   const shoulder=[s*1.013,6.268,0];
   const elbow=near?[-1.241,5.034,-.44]:[1.223,5.017,.263];
   const wrist=near?[-1.326,3.837,-.07]:[.977,4.181,1.161];
   locate(side+'Shoulder','arm',shoulder,[s*1.181,6.326,.09],2.38,near?1.146:-.96,.102,false);
   ball('seal',...shoulder,.225,.231,.236);
   span(elbow,shoulder,[s*.22,.02,1],L=>{
    locate(side+'Upper','arm',[0,L*.377,0],[s*.067,L*.365,.198],3.512,near ? 1.102:-1.092,.063,near);
    cyl('black',0,.54*L,0,.17,.858*L,'y',.218);
    surface('frost',[[.117,.173,.154],[.16,.194,.184],[.297,.202,.204],[.621,.224,.228],
      [.883,.228,.247],[1.032,.219,.231],[1.065,.21,.221]],.841,-PI,PI,([x,y,z],a)=>[x,y+.101*Math.cos(a)*Math.max(0,1-y/.438),z]);
    cyl('tungsten',0,1.076,0,.213,.026,'y',.225);
    zone=side+'Shoulder';
    surface('frost',[[1.084,.215,.222],[1.115,.236,.238],[L-.017,.267,.268],[L+.089,.257,.242],
      [L+.191,.213,.218],[L+.252,.147,.146],[L+.291,.037,.039]],.866);
    for(let j=0;j<3;j++)box('nickel',s*.22,.695+j*.046,-.036,.014,.011,.056,.004,0,0,-s*.034);
   });
   locate(side+'Elbow','parts',elbow,[elbow[0]+s*.151,elbow[1],elbow[2]+.09],1.744,near?1.227:-1.143,.024,!near);
   ball('seal',...elbow,.191,.216,.186);
   bearing(elbow,[s*.991,0,.133],.172,.277);
   span(wrist,elbow,[s*.191,.013,1],L=>{
    locate(side+'Fore','arm',[0,L*.548,0],[0,L*.584,.165],2.709,near?1.05:-.888,.092,false);
    cyl('seal',0,L*.51,0,.11,.987*L,'y',.157);
    surface('silver',[[.084,.126,.121],[.132,.135,.137],[.461,.171,.167],[.771,.195,.191],[L-.182,.174,.161]],.904);
    const profile=[[.127,.15,.14],[.187,.158,.153],[.437,.184,.187],[.776,.221,.215],[L-.225,.222,.214],[L-.148,.199,.187]];
    surface('frost',profile,.818,-PI,PI,([x,y,z],a)=>[x,y-.122*Math.cos(a)*Math.max(0,(y-.702)/.408),z]);
    cyl('tungsten',0,.104,0,.149,.041);
    cyl('nickel',0,.123,0,.151,.021);
    for(let j=0;j<2;j++)box('carbon',s*.203,.729+j*.04,.037,.025,.012,.089,.005,.072,s*.223);
   });
   frameAt(wrist,new T.Quaternion().setFromEuler(new T.Euler(near?-.147:-.594,s*1.387,near?-.061:-.244,'ZXY')),()=>{
    locate(side+'Hand','hand',[0,-.422,.008],[0,-.348,.121],1.654,near?1.295:-.933,-.077,near);
    ball('black',0,0,0,.142,.162,.131);
    cyl('seal',0,.028,0,.148,.107);
    cyl('edge',0,.026,0,.1497,.012);
    surface('carbon',[[-.459,.166,.103,0,.05],[-.391,.199,.108,0,.054],[-.217,.194,.109,0,.039],[-.128,.155,.095,0,.026],[-.093,.102,.082]],.711);
    box('frost',0,-.287,.141,.324,.275,.039,.036,-.077);
    box('nickel',0,-.181,.156,.085,.013,.015,.006);
    // Thumb opposition and different MCP/PIP/DIP flexions for the four digits.
    function digit(points,r){
     for(let j=0;j<points.length-1;j++){
      const a=points[j],b=points[j+1];
      ball('seal',...a,r,r*.951,r*.949);
      span(a,b,[0,0,1],L=>{
       box('seal',0,L*.5,0,r*1.672,L*.953,r*1.67,r*.52);
       box(j===2?'tungsten':'silver',0,L*.48,r*.74,r*1.346,L*.641,r*.433,r*.204);
       cyl('nickel',0,.026,0,r*.422,r*1.857,'x');
      });
     }
     ball('black',...points.at(-1),r*.789);
    }
    for(let j=0;j<4;j++){
     const x=s*(j-1.5)*.102,y=-.432+.012*j,z=.071-.006*j,l=[.982,1.095,1,.829][j],splay=s*(j-1.61)*.014;
     const points=[[x,y,z]];
     for(const [i,L] of [.196,.151,.113].entries()){
       const bend=(near ? .098:.062)+j*.083+i*(near ? .379:.257);
       const v=points.at(-1);
       points.push([v[0]+splay,v[1]-L*l*Math.cos(bend),v[2]-L*l*Math.sin(bend)]);
     }
     digit(points,.047-.001*j);
    }
    digit([[-s*.145,-.198,.008],[-s*.239,-.342,-.063],[-s*.248,-.463,-.163],[-s*.222,-.569,-.219]],.067);
   });
  }
 });

 frameAt([.094,4.09,0],rotation(-.048,.168,.039),()=>{
   locate('waist','data',[0,.075,.005],[.373,.182,.311],2.225,-.778,.109);
   surface('seal',[[-.43,.186,.239],[-.388,.357,.304],[-.301,.54,.375],[-.163,.656,.396],[.032,.683,.411],
     [.141,.625,.412],[.267,.557,.387],[.282,.514,.37]],.812);
   surface('carbon',[[.147,.633,.424],[.189,.611,.412],[.266,.564,.397]],.77);
   surface('tungsten',[[.189,.613,.414],[.201,.606,.412]],.77);
   for(const s of [-1,1]){
    frameAt([s*.389,-.047,.32],rotation(-.033,s*.326,s*.289),()=>{
     box('black',0,0,0,.298,.149,.055,.025);
     for(let j=-1;j<=1;j++)box('inset',0,.033*j,.031,.21,.017,.017,.006);
    });
   }
 });
 const soles=[];
 for(const s of [-1,1]){
  const near=s<0,side=near?'near':'far',twist=near?-.226:.236;
  const hip=near?[-.317,3.931,.092]:[.496,4.029,-.082];
  const knee=near?[-.647,2.116,.664]:[.605,2.163,-.063];
  const ankle=near?[-.812,.342,.575]:[.751,.342,-.451];
  const forward=[Math.sin(twist),0,Math.cos(twist)];
  locate(side+'Hip','parts',hip,[hip[0]+s*.301,hip[1],hip[2]],2.032,near?1.261:-1.15,.018,false);
  ball('black',...hip,.314,.309,.316);
  bearing(hip,[s,0,.148],.253,.553);
  span(knee,hip,forward,L=>{
   locate(side+'Thigh','body',[0,.539*L,0],[s*.172,.57*L,.239],3.08,near ? .917:-.872,.062,false);
   cyl('seal',0,.455*L,0,.204,.874*L,'y',.289);
   surface('silver',[[.145,.204,.189],[.249,.217,.211],[.716,.236,.241],
    [1.269,.272,.272],[L-.259,.27,.281]],.82);
   surface('frost',[[.09,.2,.187],[.147,.232,.222],[.296,.243,.242],[.883,.283,.291],
    [1.352,.327,.337],[L-.34,.331,.349],[L-.216,.318,.331],[L-.162,.276,.29]],.803,-PI,PI,
    ([x,y,z],a)=>[x,y+.156*Math.cos(a)*Math.max(0,1-y/.538)-Math.max(0,y-L+.556)*.44*Math.cos(a-.46*s),z]);
   for(const j of [-1,1]){
    wire(j===s?'nickel':'silver',[[.201*j,.362,-.145],[.216*j,.65,-.166],[.241*j,1.02,-.195],[.265*j,1.369,-.208]],.009);
   }
   box('silver',s*.285,1.052,.028,.018,.457,.043,.008,0,0,-s*.085);
  });
  locate(side+'Knee','parts',knee,[knee[0]+s*.123,knee[1],knee[2]+.169],1.932,near?1.284:-1.203,.037,!near);
  ball('seal',...knee,.205,.257,.198);
  bearing(knee,[s*Math.cos(twist),0,-s*Math.sin(twist)],.202,.37);
  frameAt(knee,rotation(-.093,twist,0),()=>{
   surface('black',[[-.151,.121,.088],[-.102,.173,.155],[.012,.183,.221],[.115,.185,.203],[.207,.151,.117]],.706,-1.4,1.4);
   for(let j=0;j<3;j++)box('seal',0,.072-.041*j,.216,.137,.013,.013,.006);
  });
  span(ankle,knee,forward,L=>{
   locate(side+'Shin','parts',[0,.488*L,0],[s*.071,.58*L,.192],2.722,near ? .951:-.935,.053,false);
   surface('carbon',[[.012,.1,.11],[.21,.129,.164],[.715,.148,.168],[1.334,.195,.209],[L-.133,.192,.196],[L-.027,.16,.151]],.852);
   for(const j of [-1,1]){
    bar('edge',[j*.123,.116,-.075],[j*.142,L-.21,-.167],.046,'tungsten');
    tube('seal',[j*.14,L-.29,-.159],[j*.109,L-.132,0],.054);
   }
   const guard=[[.198,.119,.137],[.272,.147,.162],[.471,.151,.168],[1.143,.204,.234],[1.419,.225,.247],
     [L-.222,.223,.228],[L-.162,.201,.193]];
   const scallop=([x,y,z],a)=>[x,y+.077*Math.cos(a)*(Math.max(0,1-y/.507)+Math.max(0,(y-1.26)*2.24)),z];
   surface('silver',guard.map(([y,w,d])=>[y,w-.019,d-.022]),.773,-PI,PI,scallop);
   surface('frost',guard,.774,-2.137,2.137,scallop);
   for(const j of [-1,1]){
    wire('nickel',[[j*.101,.134,-.076],[j*.128,.31,-.108],[j*.153,.769,-.126],
       [j*.192,1.278,-.151],[j*.185,L-.193,-.133]],.009);
   }
   cyl('tungsten',0,.177,0,.145,.038);
  });
  frameAt([ankle[0],0,ankle[2]],rotation(0,twist,0),()=>{
   locate(side+'Foot','parts',[0,.311,.191],[s*.118,.286,.207],1.839,near?1.071:-.926,.229,false);
   soles.push(A(0,0,.167).applyMatrix4(frame));
   bearing([0,.343,0],[s,0,0],.123,.263);
   const foot=[[.012,.18,.444,0,.173],[.035,.198,.47,0,.182],[.087,.204,.483,0,.19],[.119,.203,.484,0,.19]];
   surface('seal',foot,.608);
   surface('carbon',[[.115,.202,.486,0,.188],[.149,.205,.487,0,.185],[.19,.202,.474,0,.181],
    [.227,.188,.421,0,.152],[.256,.168,.321,0,.091],[.306,.148,.22,0,.019],[.344,.122,.16]],.696);
   box('black',0,.169,.451,.392,.127,.029,.012,-.387);
   box('tungsten',0,.156,-.287,.271,.033,.015,.007);
   for(let j=0;j<4;j++)box('inset',0,.236-j*.032,-.228-.017*j,.206,.019,.024,.006,-.29);
  });
 }

 const meshes=[];
 for(const [k,geos] of packs){
   const [key,m]=k.split('|'),id=sites[key].id;
   const mat=new T.ShaderMaterial({vertexShader:surfaceVS,fragmentShader:surfaceFS,uniforms:{
    finish:{value:new T.Vector3(...finishes[m])},kind:{value:({glass:1,optic:1,blue:2,led:3,green:4,seal:5})[m]||0},
    selected:{value:0},dim:{value:0}
   }});
   const mesh=new T.Mesh(mergeGeometries(geos),mat);
   mesh.userData={key,id,m};model.add(mesh);meshes.push(mesh);
   for(const g of geos)g.dispose();
 }
 packs.clear();

 const overview={center:A(0,3.951,0),span:8.366,yaw:rest,pitch:.106,key:''};
 let pose=overview,active='',tick=0,disposed=false,transform=null;
 const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)');
 const transitions=new Map();
 // The target stays in model coordinates. Recompute the camera pivot in world
 // space every frame so that even an outstretched hand stays centered on drag.
 function frameView(){
  const {span:h,center,pitch,yaw}=pose;
  model.rotation.y=yaw;model.updateMatrixWorld();
  const pivot=center.clone().applyMatrix4(model.matrixWorld);
  post.uniforms.viewHeight.value=h;
  camera.left=-h*ASPECT/2;camera.right=-camera.left;
  camera.top=h/2;camera.bottom=-camera.top;
  camera.position.copy(pivot).add(A(0,6*Math.sin(pitch),6*Math.cos(pitch)));camera.lookAt(pivot);
  camera.updateProjectionMatrix();camera.updateMatrixWorld();
 }
 const projectPoint=v=>{
  const pt=v.clone().applyMatrix4(model.matrixWorld).project(camera);
  return [(pt.x+1)*.5,(1-pt.y)*.5];
 };
 function draw(){
  tick=0;
  if(disposed)return;
  const now=performance.now();
  if(transform){
   const {from,to,start,duration}=transform;
   const t=Math.min(1,(now-start)/duration),ease=t*t*(3-2*t);
   const mix=k=>from[k]+(to[k]-from[k])*ease;
   pose=t===1?to:{center:from.center.clone().lerp(to.center,ease),span:mix('span'),
     yaw:mix('yaw'),pitch:mix('pitch'),key:to.key};
   if(t===1)transform=null;else queue();
  }
  for(const [u,{start,from,to}] of transitions){
   const t=Math.min(1,(now-start)/155);
   u.value=from+(to-from)*t*(2-t);
   if(t===1)transitions.delete(u);
  }
  if(transitions.size)queue();
  frameView();
  renderer.setRenderTarget(target);renderer.render(scene,camera);
  renderer.setRenderTarget(null);renderer.render(postScene,postCamera);
  const coords={},site=sites[pose.key];
  for(const [id,v] of Object.entries(anchors)){
   coords[id]=projectPoint((site?.id===id?site:v).point);
  }
  project(coords,{yaw:pose.yaw,span:pose.span,key:pose.key,group:site?.id,
    detail:!!site||pose.span<7.965,animating:!!transform,feet:soles.map(projectPoint)});
 }
 const queue=()=>{if(!tick&&!disposed)tick=requestAnimationFrame(draw)};
 function setFocus(id,key=''){
  const token=id+'/'+key;
  if(active===token)return;
  active=token;
  const has=Object.hasOwn(anchors,id);
  for(const mesh of meshes){
   const on=key?mesh.userData.key===key:mesh.userData.id===id;
   const {selected,dim}=mesh.material.uniforms;
   for(const [u,to] of [[selected,Number(on)],[dim,Number(has&&!on)]]){
    if(reduceMotion.matches){transitions.delete(u);u.value=to;continue}
    if(transitions.get(u)?.to===to)continue;
    transitions.delete(u);
    if(u.value!==to)transitions.set(u,{from:u.value,to,start:performance.now()});
   }
  }
  queue();
 }
 function resize(){
  const h=Math.max(744,Math.min(1580,Math.round(canvas.clientHeight*2)));
  const w=Math.round(h*ASPECT);
  if(canvas.height===h&&canvas.width===w)return;
  renderer.setSize(w,h,false);target.setSize(w,h);post.uniforms.size.value.set(w,h);queue();
 }
 const ray=new T.Raycaster();
 function hit(x,y){
  if(x<0||x>1||y<0||y>1)return null;
  ray.setFromCamera(new T.Vector2(x*2-1,1-y*2),camera);
  return ray.intersectObjects(meshes,false)[0]?.object.userData;
 }
 function easeTo(dest,duration){
  const delta=dest.yaw-pose.yaw;
  const to={...dest,yaw:pose.yaw+Math.atan2(Math.sin(delta),Math.cos(delta))};
  if(reduceMotion.matches||!duration){transform=null;pose=to}
  else transform={from:pose,to,duration,start:performance.now()};
  queue();
 }
 const move=(d,animate=false)=>{
  const p=animate&&transform?transform.to:pose;
  easeTo({...p,yaw:p.yaw+d},animate?210:0);
 };
 const home=(animate=false)=>easeTo(overview,animate?420:0);
 const aim=(id,key='',animate=true)=>{
  const site=sites[key]?.id===id?sites[key]:anchors[id];
  if(site)easeTo(site,animate?555:0);
  else home(animate);
 };
 const zoom=scale=>{
  const p=transform?.to||pose;
  const span=Math.max(1.08,Math.min(overview.span,p.span*scale));
  if(span>6.25&&p.key)return home(true);
  easeTo({...p,span},225);
 };
 resize();if(tick)cancelAnimationFrame(tick);draw();
 return {setFocus,move,home,hit,resize,aim,zoom,dispose(){
  disposed=true;transitions.clear();if(tick)cancelAnimationFrame(tick);
  for(const o of meshes){o.geometry.dispose();o.material.dispose()}
  post.dispose();screen.geometry.dispose();target.dispose();renderer.dispose();
 }};
}
