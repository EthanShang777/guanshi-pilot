/* Guanshi. Parametric humanoid, model-space callouts, studio reflections and contact shading.
 * Run node tools/build-sector-robot.mjs to build the self-contained browser module.
 */
import * as T from 'three';
import {RoundedBoxGeometry} from 'three/addons/geometries/RoundedBoxGeometry.js';
import {mergeGeometries} from 'three/addons/utils/BufferGeometryUtils.js';
const PI=Math.PI, TAU=PI*2, ASPECT=.86, rest=-.425;
const A=(x,y,z)=>new T.Vector3(x,y,z),axisZ=A(0,0,1);
const finishes={
  frost:[.812,.426,.588],silver:[.719,.372,.703],nickel:[.45,.295,.825],tungsten:[.245,.32,.89],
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
   vec3 white=vec3(.96,.977,1.), frost=vec3(.44,.71,.95),cold=vec3(.065,.633,1.);
   vec3 irradiance=vec3(.116,.152,.211)+white*(.105+.695*smoothstep(-.354,.927,key))+
     frost*(.31*max(0.,fill)) + cold*.52*pow(max(0.,back),3.);
   irradiance*=.73+.27*smoothstep(-.73,.3,n.y);
   vec3 color=g*irradiance;
   vec3 highlights=white*(left*.457+top*.827+slit*.455)+frost*(front*.225)+
     vec3(.157,.601,1.)*(side*.814)+vec3(.72,.86,1.)*glint*.55;
   float shine=mix(.18,.78,metal)+fresnel*.42;
   color+=highlights*shine;
   color+=(.041+.096*g)*metal*horizon*white;
   color+=vec3(.07,.209,.355)*smoothstep(.51,.99,n.x)*(.23+max(0.,n.y)*.3);
   color+=vec3(.053,.116,.172)*metal*pow(max(0.,dot(r,normalize(vec3(-.77,-.54,.08)))),6.);
   color*=.975+.022*sin(objectPoint.y*17.4+objectPoint.z*3.21+objectPoint.x*.9);
   color+=fresnel*mix(vec3(.1,.17,.23),vec3(.28,.58,.84),smoothstep(-.2,1.,n.x))*(.4+.58*metal);
   color+=vec3(.023,.051,.065)*pow(max(0.,-n.y),2.);
   if(kind==1.){
     // Smoked optical glass, with the upper studio aperture reflected across the brow.
     float t=smoothstep(.045,.61,r.y);
     color=vec3(.021,.034,.052)+vec3(.068,.137,.208)*t+.016*white*horizon;
     color+=highlights*(.205+.41*fresnel)+vec3(.168,.374,.58)*fresnel;
     color+=white*.081*exp(-abs(r.y-.34-r.x*.09)*38.);
     color+=vec3(.027,.3,.512)*exp(-abs(objectPoint.y-7.187+.031*objectPoint.z)*28.)*smoothstep(.18,.435,objectPoint.z);
   }
   if(kind==2.)color=mix(color,vec3(.009,.289,.46),.73)+.32*highlights;
   if(kind==3.)color=vec3(.29,.89,1.);
   if(kind==4.)color=vec3(.107,.74,.99);
   if(kind==5.)color*=.935+.065*sin((objectPoint.y+objectPoint.x*.26)*510.);
   if(kind<=2.||kind==5.){
     color+=.022*(hash(gl_FragCoord.xy)-.5);
     color*=mix(1.,.764,dim);
     vec3 blue=vec3(.08,.78,1.);
     vec3 treatment=mix(color,color*vec3(.36,.815,1.03)+vec3(.021,.088,.145),.91);
     treatment+=vec3(.034,.55,.93)*(.106+.785*pow(1.-facing,2.5));
     treatment+=vec3(.011,.125,.22)*metal*(1.-g);
     color=mix(color,treatment,selected);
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
   col.rgb+=vec3(.04,.485,.7)*smoothstep(.0,5.,edge);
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

 const anchors={};
 let kneeAnchor;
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
 function hoop(mat,x,y,z,r,w,n=48){put(new T.TorusGeometry(r,w,7,n),mat,x,y,z)}
 function screw(x,y,z,r=.016){
  cyl('inset',x,y,z,r,.012,'z');
  cyl('nickel',x,y,z+.006,r*.735,.008,'z');
  put(new T.CylinderGeometry(r*.41,r*.41,.008,6),'inset',x,y,z+.009,PI/2);
 }
 function drive(origin,normal,R,depth=.21,lit=false){
  frameAt(origin,orient(normal),()=>{
   const disk=(mat,r,z,d)=>cyl(mat,0,0,depth/2+z,R*r,d,'z');
   cyl('seal',0,0,0,R,depth,'z');
   disk('black',1.002,-.026,.062);disk('edge',.954,.008,.015);
   disk('tungsten',.938,.023,.026);disk('black',.859,.043,.018);
   disk('inset',.802,.052,.016);
   disk('nickel',.745,.064,.018);
   disk('carbon',.703,.072,.024);
   disk('black',.669,.083,.019);
   if(lit)hoop('green',0,0,depth/2+.086,.732*R,.008,56);
   disk('tungsten',.39,.091,.013);disk('seal',.333,.097,.01);
   for(let j=0;j<6;j++){
    const a=(j+.5)*TAU/6;
    screw(Math.cos(a)*.558*R,Math.sin(a)*.558*R,depth/2+.095,.058*R);
   }
  });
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
 const browLine=(angle,y,z,r,m)=>{
  const points=[];
  for(let i=0;i<=32;i++){
   const a=(i/32-.5)*2*angle;
   const power=t=>Math.sign(t)*Math.pow(Math.abs(t),.78);
   points.push([(.467+z)*power(Math.sin(a)),y+.02*(1-Math.cos(a)),.087+(.439+z)*power(Math.cos(a))]);
  }
  wire(m,points,r);
 };
 // Optical enclosure. The dark continuous face wraps within a swept titanium rim.
 part='control';
 cyl('black',0,6.491,-.109,.272,.54);
 surface('tungsten',[[6.019,.39,.329,0,-.01],[6.228,.428,.354,0,-.011],[6.269,.417,.338,0,-.016],[6.34,.348,.329,0,-.012],[6.368,.322,.307,0,-.014]],.89);
 cyl('nickel',0,6.351,-.022,.325,.016);
 for(let j=0;j<12;j++)cyl('seal',0,6.325+j*.033,-.092,.259,.022);
 for(const s of [-1,1]){
  bar('nickel',[s*.312,6.234,.042],[s*.17,6.737,.183],.064,'tungsten');
  wire('black',[[s*.292,6.18,-.218],[s*.235,6.429,-.271],[s*.312,6.691,-.14],[s*.292,6.88,.014]],.043);
 }
 pin('control',[-.251,6.441,.048]);
 frameAt([0,7.171,.059],rotation(.093,-.306,.02),()=>{
   part='brain';
   const skull=[[-.575,.095,.13,0,.158],[-.549,.222,.247,0,.095],[-.404,.351,.351,0,.037],[-.26,.425,.436,0,-.003],[-.05,.484,.514,0,-.038],
    [.146,.499,.535,0,-.052],[.252,.478,.501,0,-.067],[.368,.441,.461,0,-.08],[.456,.38,.41,0,-.08],[.531,.292,.319,0,-.081],[.582,.198,.216,0,-.082],[.605,.104,.12,0,-.08],[.615,.016,.018,0,-.079]];
   surface('black',skull,.91);
   const dome=[[.036,.501,.524,0,-.053],[.052,.507,.54,0,-.054],[.119,.509,.545,0,-.051],[.216,.495,.532,0,-.064],[.302,.479,.509,0,-.07],
    [.382,.447,.485,0,-.073],[.469,.394,.437,0,-.078],[.543,.31,.344,0,-.081],[.594,.219,.245,0,-.08],[.627,.102,.139,0,-.077],[.634,.02,.021,0,-.076]];
   const sweep=([x,y,z],t)=>[x,y+(.134*Math.cos(t)-.058*Math.sin(t)**2)*Math.max(0,1-y/.6),z];
   surface('silver',dome,.895,-PI,PI,sweep,84);
   pin('brain',[-.301,.412,.203]);
   pin('world',[.482,-.046,-.115]);
   part='sensors';
   const visor=[[-.583,.116,.105,0,.25],[-.562,.198,.163,0,.233],[-.502,.269,.188,0,.236],[-.409,.333,.224,0,.219],[-.282,.39,.288,0,.195],[-.106,.442,.375,0,.139],[.02,.468,.438,0,.087],[.119,.471,.479,0,.044],[.173,.463,.475,0,.033],[.19,.446,.45,0,.025]];
   const inset=([x,y,z],t)=>[x,y+.018*(1-Math.cos(t)),z];
   surface('glass',visor,.78,-PI,PI,inset,80);
   // Flush optical slit, tapered ends. The optical carrier has no anthropomorphic eyes.
   browLine(1.124,.02,.002,.017,'black');
   browLine(1.031,.02,.016,.011,'green');
   browLine(.955,.02,.022,.0075,'led');
   pin('sensors',[-.208,.025,.477]);
   for(const s of [-1,1]){
    part='world';
    const cheek=[[-.566,.146,.063,0,.26],[-.533,.228,.147,0,.171],[-.44,.321,.208,0,.1],[-.323,.387,.268,0,.046],[-.253,.424,.292,0,-.004],[-.188,.439,.298,0,-.039],[-.127,.442,.277,0,-.072]];
    surface('tungsten',cheek,.78,s<0?-2.66:.711,s<0?-.711:2.66,([x,y,z],t)=>[x,y+.087*(.95-Math.cos(t)),z],28);
    frameAt([s*.473,-.041,-.087],orient([s,.032,.067]),()=>{
     cyl('black',0,0,0,.192,.057,'z');cyl('edge',0,0,.032,.177,.015,'z');
     cyl('tungsten',0,0,.045,.169,.018,'z');cyl('black',0,0,.058,.148,.014,'z');
     cyl('carbon',0,0,.068,.141,.014,'z');
     hoop('green',0,0,.078,.113,.0055);
     cyl('black',0,0,.077,.098,.021,'z');
     box('silver',0,.012,.091,.048,.009,.006,.002,0,0,-.26);
     box('silver',0,-.007,.091,.048,.009,.006,.002,0,0,-.26);
    });
    part='world';
    wire('nickel',[[s*.21,-.52,.242],[s*.286,-.428,.224],[s*.361,-.302,.209],[s*.418,-.169,.153],[s*.45,-.075,.103]],.021);
    wire('black',[[s*.314,-.411,.12],[s*.377,-.29,.146],[s*.424,-.176,.112]],.009);
    part='brain';
    const crest=dome.slice(1,9).map(([y,w,d,x,z])=>{
     const a=1.272-.73*(y-.09);
     return sweep([s*(w+.001)*Math.sin(a)**.895,y,z+(d+.002)*Math.cos(a)**.895],a);
    });
    wire('tungsten',crest,.0049);
    part='sensors';
   }
 });
 // Structural yoke, shoulder bridges, breastplate with independent skins.
 part='body';
 surface('carbon',[[4.81,.42,.327],[5.03,.598,.385],[5.38,.799,.439],[5.76,.931,.473],[5.991,.909,.461],[6.132,.793,.412],[6.237,.514,.327],[6.26,.27,.234]],.735);
 cyl('seal',0,6.337,-.043,.343,.045);
 for(const s of [-1,1]){
  const pa=[[4.977,.319,.315],[5.112,.509,.373],[5.409,.722,.442],[5.615,.842,.494],[5.825,.862,.472],[6.015,.789,.415],[6.148,.594,.382],[6.225,.343,.338]];
  const angle=(p,t)=>[p[0],p[1]+Math.pow(Math.abs(Math.sin(t)),2)*.198,p[2]+.06];
  surface('silver',pa,.783,s<0?-1.32:.004,s<0?-.004:1.32,angle,34);
  surface('tungsten',pa,.783,s<0?-2.71:1.362,s<0?-1.362:2.71,angle,33);
  surface('frost',[[5.399,.508,.296,0,.168],[5.457,.684,.322,0,.179],[5.659,.818,.354,0,.169],[5.848,.804,.353,0,.152],
    [5.995,.714,.341,0,.106],[6.107,.49,.288,0,.102],[6.14,.347,.267,0,.091]],.75,s<0?-1.22:.001,s<0?-.001:1.22,([x,y,z],t)=>[x,y+.179*Math.sin(t)**2,z+.067],32);
  bar('tungsten',[s*.392,6.145,-.046],[s*1.059,5.988,-.021],.164,'silver');
  tube('black',[s*.667,5.95,0],[s*1.108,5.92,.025],.255);


  for(let j=0;j<4;j++){
   const y=5.16+j*.074;
   wire('black',[[s*(.334+.058*j),y,.402+j*.017],[s*(.456+.054*j),y+.043,.362+j*.016],[s*(.526+.05*j),y+.112,.289+j*.014]],.019);
  }
  wire('edge',[[s*.094,5.453,.567],[s*.369,5.517,.551],[s*.633,5.654,.49],[s*.761,5.755,.395]],.008);
 }
 pin('body',[.59,5.858,.452]);
 // The two inlaid bars match the Guanshi mark.
 for(const j of [0,1])box('black',0,5.767+j*.084,.583,.254,.049,.044,.008,0,0,.252);
 part='compute';
 surface('seal',[[3.855,.448,.283],[4.246,.447,.334],[4.77,.493,.388],[5.131,.549,.378]],.79);
 for(const s of [-1,1]){
   bar('edge',[s*.516,4.04,-.044],[s*.532,5.128,.035],.076,'black');
   bar('black',[s*.335,4.171,.284],[s*.441,4.959,.234],.047,'tungsten');
   wire('seal',[[s*.451,4.143,-.083],[s*.467,4.455,-.188],[s*.508,4.92,-.224],[s*.692,5.493,-.123]],.045);
 }
 for(let j=0;j<4;j++){
  const y=4.103+j*.226,w=.459+j*.022;
  surface('carbon',[[y,w*.834,.297],[y+.038,w,.357],[y+.136,w+.006,.367],[y+.187,w*.972,.353]],.727,-PI,PI,([x,y,z],t)=>[x,y+.087*Math.sin(t)**2,z]);
  surface('tungsten',[[y+.047,w*.976,.362],[y+.086,w*.983,.369],[y+.119,w*.975,.365]],.75,-1.17,1.17);
 }
 box('black',0,4.654,.367,.23,.662,.11,.046);
 box('nickel',0,4.669,.42,.125,.584,.016,.027);
 for(let j=0;j<6;j++)box(j===4?'green':'inset',0,4.51+j*.059,.431,.082,.026,.011,.006);
 pin('compute',[.116,4.78,.388]);
 part='data';
 surface('black',[[3.515,.406,.32],[3.754,.696,.375],[3.978,.671,.367],[4.137,.545,.32]],.755);
 surface('tungsten',[[3.564,.256,.179,0,.159],[3.68,.437,.245,0,.149],[3.878,.662,.36,0,.071],[4.033,.636,.37,0,.035],[4.099,.525,.317,0,.009]],.78);
 surface('carbon',[[3.679,.336,.314,0,.102],[3.767,.486,.36,0,.086],[3.918,.68,.396,0,.062],[3.951,.676,.393,0,.057]],.84,-1.39,1.39);
 box('seal',0,3.945,.451,.358,.144,.05,.043);
 box('green',0,3.963,.481,.157,.014,.013,.005);
 pin('data',[.354,3.978,.366]);
 // Each segment has a load-bearing core, a separate cover, recessed seam
 // and a bevel where the cover meets the flexible coupling.
 function linkPart(a,b,normal,r,type,s){
  span(a,b,normal,L=>{
   const thigh=type==='thigh', shin=type==='shin', fore=type==='fore', arm=type==='upper';
   const w=r, low=thigh ? .142:.116,high=thigh ? .829:arm ? .817:.836;
   cyl('seal',0,L*.50,0,w*.645,L*.97,'y',w*.827);
   cyl('tungsten',0,L*.153,0,w*.699,L*.108);
   cyl('nickel',0,L*.101,0,w*.641,.021);
   bar('nickel',[s*w*.63,.122*L,-.017],[s*w*.74,.806*L,.03],w*.195,'black');
   if(!thigh)bar('tungsten',[-s*w*.544,.125*L,.049],[-s*w*.721,.758*L,.058],.034,'carbon');
   const lo=L*low,hi=L*high;
   const profile=[[lo,.507,.532],[lo+.028,.586,.644],[lo+.109,.661,.714],[L*.411,.815,.863],[L*.606,.964,1.045],
     [hi-.106,.998,1.071],[hi-.047,.93,1.037],[hi,.755,.907]].map(([y,x,z])=>[y,x*w,z*w]);
   const taper=([x,y,z],t)=>[x,y+Math.min(.111,w*.45)*Math.cos(t)*((y/hi)-.526)*2,z];
   surface('carbon',profile,.808,-PI,PI,taper,48);
   const cover=profile.map(([y,x,z])=>[y+.001,x*1.031,z*1.055]);
   const adjust=([x,y,z],t)=>{
    const f=Math.max(0,Math.min(1,(y-lo)/(hi-lo)));
    return [x+s*.021*f,y-.024+Math.sin(t)**2*.054+.074*Math.cos(t)*(2*f-1),z+.022];
   };
   surface(thigh?'silver':'frost',cover,.792,-1.379,1.379,adjust,36);
   surface('tungsten',profile.map(([y,x,z])=>[y,x*.77,z*.42,0,-w*.665]),.88,1.971,TAU-1.971,null,20);
   const r2=cover.map(([y,x,z])=>[y,x*1.015,z*1.017]);
   surface('silver',r2,.792,-1.375,-.924,adjust,8);
   surface('silver',r2,.792,.956,1.375,adjust,8);
   for(const side of [-1,1]){
    const a=side*.94;
    const path=cover.slice(1,-1).map(([y,x,z])=>adjust([x*Math.sign(a)*(Math.abs(Math.sin(a))**.792),y,z*Math.cos(a)**.792],a));
    wire('tungsten',path,.004);
   }
   if(fore||shin){
    box('tungsten',0,L*.594,w*1.09+.02,w*.131,.378,.036,.012,.114);
    box(fore?'green':'black',0,L*.678,w*1.163+.023,w*.062,.086,.018,.006,.11);
   }
   if(thigh||arm){
    for(let j=0;j<3;j++)box('tungsten',s*.014,L*.345+j*.041,w*(.907+j*.027),w*.371,.012,.024,.005,.14,.11,s*.09);
   }
   if(arm&&s<0)pin('arm',[0,L*.488,w*.927]);
  });
 }
 for(const s of [-1,1]){
  const shoulder=[s*1.025,5.946,0],elbow=[s*1.378,4.644,s*.127-.146],wrist=[s*1.436,3.594,.273+s*.19];
  part='arm';
  ball('carbon',...shoulder,.371,.387,.397);
  frameAt(shoulder,rotation(0,0,s*.177),()=>{
   surface('silver',[[-.239,.273,.31],[-.184,.34,.387],[-.085,.386,.417],[.107,.387,.403],[.226,.354,.362],[.321,.286,.299],[.379,.205,.22],[.417,.094,.123],[.418,.023,.048]],.811);
   surface('frost',[[-.202,.334,.397],[-.064,.394,.426],[.104,.393,.414],[.224,.362,.37],[.297,.312,.325]],.806,s<0?-.837:-.47,s<0 ? .47:.837);
   drive([s*.284,.036,.061],[s*.899,.02,.513],.264,.172,true);
   for(let j=0;j<4;j++)box('black',s*.025,-.131+j*.029,.414,.103,.011,.026,.004,.053,0,-s*.147);
  });
  linkPart(elbow,shoulder,[s*.287,-.036,.958],.278,'upper',s);
  part='parts';
  ball('inset',...elbow,.222,.218,.226);
  drive(elbow,[s*.892,-.134,.409],.218,.337);
  if(s>0)pin('parts',[1.563,4.657,.046]);
  part='arm';
  linkPart(wrist,elbow,[s*.432,.038,.947],.269,'fore',s);
  part='hand';
  frameAt(wrist,rotation(-.123,-s*.646,-s*.041),()=>{
   cyl('tungsten',0,.042,0,.157,.141);
   for(const y of [-.039,.004])cyl('black',0,y,0,.167,.022);
   box('carbon',0,-.212,.028,.408,.363,.252,.066,-.172);
   box('silver',0,-.211,.149,.356,.279,.079,.035,-.154);
   box('tungsten',0,-.211,.194,.119,.018,.012,.004,-.147);
   if(s<0)pin('hand',[0,-.242,.168]);
   function finger(points,r){
    for(let i=0;i<points.length-1;i++){
     const a=points[i],b=points[i+1];
     ball('seal',...a,r);
     span(a,b,[.0,.0,1.],L=>{
      box('carbon',0,L*.5,0,r*1.75,L*.937,r*1.665,r*.41);
      box(i===2?'tungsten':'silver',0,L*.51,r*.664,r*1.48,L*.701,r*.57,r*.225);
     });
    }
    ball('black',...points.at(-1),r*.859);
   }
   for(let j=0;j<4;j++){
    const x=s*(j-1.5)*.108,y=-.362-Math.sin(j*.8)*.024,z=.068+.033*Math.cos(j*.8);
    const l=[1.152,1.232,1.165,.921][j];
    finger([[x,y,z],[x+.005*s,y-.169*l,z+.031],[x-.009*s,y-.292*l,z-.004],[x-.032*s,y-.372*l,z-.111]],.053);
   }
   finger([[-s*.145,-.16,-.008],[-s*.299,-.284,-.024],[-s*.341,-.411,-.068],[-s*.314,-.534,-.141]],.065);
  });
  part='body';
  const hip=[s*.408,3.701,.013],knee=[s*.569,2.03,.156+s*.104],ankle=[s*.787,.408,-.086+s*.407];
  ball('carbon',...hip,.359);
  part='parts';drive(hip,[s,.031,.17],.259,.473);
  part='body';linkPart(knee,hip,[s*.373,-.07,.945],.373,'thigh',s);
  part='parts';
  if(s>0)kneeAnchor=A(knee[0]+.173,knee[1],knee[2]+.061);
  drive(knee,[s*.948,-.016,.161],.261,.372);
  box('carbon',knee[0],knee[1],knee[2]+.171,.368,.401,.215,.103);
  box('silver',knee[0],knee[1],knee[2]+.267,.302,.323,.088,.041,-.084);
  part='body';
  linkPart(ankle,knee,[s*.186,.066,.98],.303,'shin',s);
  part='parts';drive(ankle,[s,0,.083],.152,.272);
  part='body';
  frameAt([ankle[0],0,ankle[2]],rotation(0,s*.184,0),()=>{
   box('seal',0,.106,.211,.571,.131,1.106,.063);
   box('tungsten',0,.197,.203,.555,.106,1.077,.05);
   box('black',0,.281,.002,.451,.238,.536,.096);
   box('silver',0,.289,.353,.502,.207,.711,.099,.151);
   for(let i=0;i<3;i++)box('tungsten',0,.396-.013*i,.223+i*.081,.355,.023,.029,.008,.12);
  });
 }
 const meshes=[];
 for(const [k,geos] of packs){
   const [id,m]=k.split('|');
   const mat=new T.ShaderMaterial({vertexShader:surfaceVS,fragmentShader:surfaceFS,uniforms:{
    finish:{value:new T.Vector3(...finishes[m])},kind:{value:({glass:1,optic:1,blue:2,led:3,green:4,seal:5})[m]||0},
    selected:{value:0},dim:{value:0}
   }});
   const mesh=new T.Mesh(mergeGeometries(geos),mat);
   mesh.userData={id,m};model.add(mesh);meshes.push(mesh);
   for(const g of geos)g.dispose();
 }
 packs.clear();
 let yaw=rest,active='',tick=0,full=false,disposed=false;
 const reduceMotion=matchMedia('(prefers-reduced-motion: reduce)');
 let transform=null,zoom=0;
 const transitions=new Map();
 function frameView(){
  const h=5.73+zoom*2.48,center=5.218-zoom*1.272;
  post.uniforms.viewHeight.value=h;
  camera.left=-h*ASPECT/2;camera.right=-camera.left;
  camera.top=h/2;camera.bottom=-camera.top;
  camera.position.set(0,center+.374,5.98);camera.lookAt(0,center,0);
  camera.updateProjectionMatrix();camera.updateMatrixWorld();
 }
 function draw(){
  tick=0;
  if(disposed)return;
  const now=performance.now();
  if(transform){
   const t=Math.min(1,(now-transform.start)/transform.duration),ease=t*t*(3-2*t);
   yaw=t===1?transform.ry:transform.yaw+ease*(transform.ry-transform.yaw);
   zoom=t===1?transform.z:transform.zoom+ease*(transform.z-transform.zoom);
   frameView();
   if(t===1)transform=null;else queue();
  }
  if(transitions.size){
   for(const [u,{start,from,to}] of transitions){
    const t=Math.min(1,(now-start)/155);
    u.value=from+(to-from)*t*(2-t);
    if(t===1)transitions.delete(u);
   }
   if(transitions.size)queue();
  }
  model.rotation.y=yaw;model.updateMatrixWorld();
  renderer.setRenderTarget(target);renderer.render(scene,camera);
  renderer.setRenderTarget(null);renderer.render(postScene,postCamera);
  const coords={};
  for(const [id,v] of Object.entries(anchors)){
   const p=v.clone();
   if(id==='parts')p.lerp(kneeAnchor,zoom);
   const pt=p.applyMatrix4(model.matrixWorld).project(camera);
   coords[id]=[(pt.x+1)*.5,(1-pt.y)*.5];
  }
  project(coords,yaw,full);
 }
 const queue=()=>{if(!tick)tick=requestAnimationFrame(draw)};
 function setFocus(key){
  if(key===active)return;
  active=key;
  const has=Object.hasOwn(anchors,key);
  for(const mesh of meshes){
   const on=mesh.userData.id===key;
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
  const h=Math.max(744,Math.min(1630,Math.round(canvas.clientHeight*2)));
  const w=Math.round(h*ASPECT);
  if(canvas.height===h&&canvas.width===w)return;
  renderer.setSize(w,h,false);target.setSize(w,h);post.uniforms.size.value.set(w,h);queue();
 }
 const ray=new T.Raycaster();
 function hit(x,y){
  ray.setFromCamera(new T.Vector2(x*2-1,1-y*2),camera);
  return ray.intersectObjects(meshes,false)[0]?.object.userData.id;
 }
 function easeTo(ry,z,duration){
  if(reduceMotion.matches||!duration){transform=null;yaw=ry;zoom=z;frameView()}
  else transform={yaw,zoom,ry,z,duration,start:performance.now()};
  queue();
 }
 const move=(d,animate=false)=>easeTo(Math.max(-1.21,Math.min(1.21,(animate&&transform?transform.ry:yaw)+d)),Number(full),animate?210:0);
 const home=(animate=false)=>easeTo(rest,Number(full),animate?240:0);
 const switchView=value=>{full=value;easeTo(yaw,Number(full),330)};
 frameView();resize();if(tick)cancelAnimationFrame(tick);draw();
 return {setFocus,move,home,hit,resize,switchView,dispose(){
  disposed=true;transitions.clear();if(tick)cancelAnimationFrame(tick);
  for(const o of meshes){o.geometry.dispose();o.material.dispose()}
  post.dispose();screen.geometry.dispose();target.dispose();renderer.dispose();
 }};
}
