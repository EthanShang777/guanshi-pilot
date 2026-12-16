import * as T from 'three';
const A=(...a)=>new T.Vector3(...a),PI=Math.PI,TAU=2*PI;
const finishes={shell:[.92,.336,.56],satin:[.6,.356,.79],black:[.055,.29,.48],graphite:[.177,.317,.8],rubber:[.085,.6,.18],glass:[.05,.12,.88],blue:[.55,.253,.55],copper:[.5,.26,.78],optic:[.233,.18,.74],ceramic:[.953,.32,.39]};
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
   vec3 n=normalize(vn)*(gl_FrontFacing?1.:-1.);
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
   if(kind==6.){
     vec3 alloy=vec3(1.,.964,.93);
     float satin=.39+.106*n.y+.175*key+.109*fill;
     satin+=.366*exp(-pow(abs(n.x+.235+.134*n.y)*4.6,2.));
     satin+=.28*exp(-pow(abs(n.x-.679+.046*n.y)*5.33,2.));
     satin+=.231*exp(-pow(abs(n.x+.761-.069*n.y)*8.,2.));
     satin+=.099*smoothstep(-.54,.07,n.y);
     satin+=.08*pow(abs(n.x),4.);
     color=alloy*satin+highlights*.415+fresnel*.107;
   }else if(kind==0.){
     float shade=.049+g*.28+.137*max(0.,key)+.093*max(0.,fill);
     color=vec3(1.,.98,.96)*(shade+.17*exp(-abs(n.x+.279)*7.))+
           .46*highlights+vec3(.27,.257,.235)*fresnel;
     color+=g*vec3(.63,.61,.577)*(.546+.587*max(0.,key)+horizon*.374);
   }
   if(kind==7.)color=color*vec3(1.6,.83,.36)+vec3(.18,.035,.005);
   if(kind==1.){
     // Smoked optical glass, with the upper studio aperture reflected across the brow.
     float t=smoothstep(.045,.61,r.y);
     color=vec3(.012,.012,.014)+vec3(.032,.032,.039)*t+.013*white*horizon;
     color+=highlights*(.74+.44*fresnel)+vec3(.159,.163,.177)*fresnel;
     color+=white*.017*exp(-abs(r.y-.34-r.x*.09)*38.);
     color+=vec3(.27,.27,.276)*pow(max(0.,dot(r,normalize(vec3(.54,.824,-.04)))),23.);
   }
   if(kind==2.)color=mix(color,vec3(.035,.155,.56),.73)+.32*highlights;
   if(kind==3.)color=vec3(1.,.958,.882);
   if(kind==4.)color=vec3(.13,.45,1.);
   if(kind==5.)color*=.935+.065*sin((objectPoint.y+objectPoint.x*.26)*510.);
   if(kind<=2.||kind==5.||kind==6.){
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
export function createRobot(canvas,project,data){
 const renderer=new T.WebGLRenderer({canvas,alpha:true,antialias:false,powerPreference:'low-power'});
 const scene=new T.Scene(),camera=new T.OrthographicCamera(-3,3,3,-3,.01,12.01);
 const target=new T.WebGLRenderTarget(2,2,{depthBuffer:true,stencilBuffer:false,depthTexture:new T.DepthTexture(2,2)});
 const postScene=new T.Scene(),postCamera=new T.OrthographicCamera(-1,1,1,-1,0,1);
 const post=new T.ShaderMaterial({vertexShader:postVS,fragmentShader:postFS,depthTest:false,depthWrite:false,
   uniforms:{source:{value:target.texture},depth:{value:target.depthTexture},size:{value:new T.Vector2()},viewHeight:{value:6}}});
 const screen=new T.Mesh(new T.PlaneGeometry(2,2),post);
 screen.frustumCulled=false;postScene.add(screen);
 const model=new T.Group();scene.add(model);

 const dv=new DataView(data),length=dv.getUint32(0,true);
 const {groups,meshes}=JSON.parse(new TextDecoder().decode(new Uint8Array(data,4,length)));
 const objects=[];let ptr=4+length;
 for(const [k,m,n,z] of meshes){
  const pos=new Float32Array(n*3),normal=new Float32Array(n*3),ind=new Uint16Array(z);
  for(let i=0;i<n;i++,ptr+=9)for(let a=0;a<3;a++){
   pos[i*3+a]=dv.getInt16(ptr+a*2,true)/3030;normal[i*3+a]=dv.getInt8(ptr+6+a)/127;
  }
  for(let j=0;j<z;j++,ptr+=2)ind[j]=dv.getUint16(ptr,true);
  const geo=new T.BufferGeometry();geo.setAttribute('position',new T.BufferAttribute(pos,3));geo.setAttribute('normal',new T.BufferAttribute(normal,3));geo.setIndex(new T.BufferAttribute(ind,1));
  const mat=new T.ShaderMaterial({vertexShader:surfaceVS,fragmentShader:surfaceFS,side:T.DoubleSide,uniforms:{
    finish:{value:A(...finishes[m])},kind:{value:({shell:6,glass:1,blue:2,rubber:5,copper:7})[m]||0},selected:{value:0},dim:{value:0}
  }});
  const obj=new T.Mesh(geo,mat);obj.userData=groups[k];model.add(obj);objects.push(obj)
 }
 if(ptr!==data.byteLength)throw Error('bad length');
 let state={},raf=0,tween=null,split=.73,pitch=.094,yaw=.366,zoom=1,drag=null;
 const ray=new T.Raycaster(),reduce=matchMedia('(prefers-reduced-motion: reduce)');
 const queue=()=>{if(!raf&&state.detail!==undefined)raf=requestAnimationFrame(draw)};
 function size(){
  if(!canvas.clientWidth||!canvas.clientHeight)return;
  let factor=Math.min(2.12,1950/Math.max(canvas.clientWidth,canvas.clientHeight));
  const w=Math.round(canvas.clientWidth*factor),h=Math.round(canvas.clientHeight*factor);
  renderer.setSize(w,h,false);target.setSize(w,h);post.uniforms.size.value.set(w,h);queue()
 }
 const role=k=>k.replace(/^(left|right)_/,'');
 const drive=k=>k.startsWith('drive');
 function visible(k,d,side){
  if(!d)return !drive(k)&&!state.hidden.has(groups[k].category);
  if(d==='parts')return drive(k);
  if(d==='hand')return k.startsWith(side+'_')&&/hand|wrist|finger/.test(k);
  if(d==='leg')return k.startsWith(side+'_')&&/hip|thigh|kneeUnit|shin|ankle|foot/.test(k);
  if(d==='arm')return k.startsWith(side+'_')&&/socket|upper|shoulder|elbowUnit|fore|wrist/.test(k);
  if(d==='sensors')return ['visor','cranium','stereo'].includes(k);
  return ['shell','frame','rear','waist','collar','pelvis'].includes(k)
 }
 function offset(k,d,side){
  const r=role(k);
  if(!d||d==='parts')return A(...groups[k].shift);
  if(d==='hand'){
   const s=side==='right'?1:-1;
   if(r==='wrist')return A(0,.193,0);
   if(r==='hand')return A(0,0,0);
   const [j,i]=r.slice(6).split('_').map(Number);
   return j===4?A(.084*s,-.013-i*.032,.082+i*.025):A((1.5-j)*s*.033,-.146-i*.055,(1.5-j)*.061)
  }
  if(d==='leg')return A(0,({hip:.637,thigh:.263,kneeUnit:0,shin:-.261,ankle:-.583,foot:-.896})[r],0);
  if(d==='arm')return A(0,({socket:.442,shoulder:.732,upper:.29,elbowUnit:0,fore:-.234,wrist:-.549})[r],0);
  if(d==='sensors')return A(0,0,({visor:.558,stereo:.013,cranium:-.629})[k]);
  return A(0,({collar:.43,waist:-.35,pelvis:-.81})[k]||0,k==='rear'?-1.29:k==='shell'?1.27:0)
 }
 function reset(){
  const {detail:d,side}=state,s=side==='left'?-1:1;
  yaw=({hand:-1.934*s,leg:.551*s,body:.841,arm:.746*s,parts:-.51,sensors:.91})[d]??.096;
  pitch=d==='parts'?.31:d==='hand'?-.19:.074;zoom=1;queue();
 }
 function draw(){
  raf=0;
  if(!canvas.clientWidth||state.paused)return;
  if(tween){
   const t=Math.min(1,(performance.now()-tween.start)/480);
   split=tween.a+(tween.b-tween.a)*t*t*(3-2*t);if(t===1)tween=null;else queue()
  }
  const {detail:d,part,side}=state;
  const W=canvas.clientWidth,H=canvas.clientHeight,aspect=W/H;
  const base=!d?8.45+1.85*split:d==='parts'?3.86:d==='hand'?1.341+.48*split:d==='leg'?4.886+1.468*split:d==='arm'?3.32+1.31*split:d==='sensors'?1.874:3.83+1.435*split;
  const breadth=!d?4.09+split*3.55:d==='parts'?3.538+7.37*split:d==='hand'?1.416:d==='sensors'?2.854:3.514;
  const h=Math.max(base,breadth/aspect)*zoom;
  const center=d==='hand'?A(...groups[side+'_hand'].center).add(A(0,-.092,0)):d==='parts'?A(0,0,0):d==='leg'?A(...groups[side+'_kneeUnit'].center):d==='arm'?A(...groups[side+'_elbowUnit'].center).add(A(0,.166,0)):d==='sensors'?A(...groups.visor.center).add(A(0,0,-.224)):d==='body'?A(.1,5.266,0):A(0,3.95,0);
  for(const o of objects){
   const {key:k,category:c}=o.userData;o.visible=visible(k,d,side);if(!o.visible)continue;
   o.position.copy(offset(k,d,side)).multiplyScalar(split);
   const hit=d==='parts'?k==='drive'+state.step:d?state.sub===k:state.sub?k===state.sub:part===c&&!!state.mark;
   o.material.uniforms.selected.value=hit?(d?1:.68):0;
  }
  model.rotation.set(0,yaw,d==='hand'?PI:0,'ZYX');model.updateMatrixWorld();
  center.applyMatrix4(model.matrixWorld);
  camera.left=-h*aspect/2;camera.right=-camera.left;camera.top=h/2;camera.bottom=-h/2;
  post.uniforms.viewHeight.value=h;camera.position.copy(center).add(A(0,6*sinPitch(),6*Math.cos(pitch)));
  camera.lookAt(center);camera.updateProjectionMatrix();camera.updateMatrixWorld();
  renderer.setRenderTarget(target);renderer.render(scene,camera);renderer.setRenderTarget(null);renderer.render(postScene,postCamera);
  function point(k,mark=true){
   const v=A(...groups[k][mark?'mark':'center']).addScaledVector(offset(k,d,side),split).applyMatrix4(model.matrixWorld).project(camera);
   return [(1+v.x)*W/2,(1-v.y)*H/2]
  }
  project(point,split,yaw,pitch,groups,!!drag?.m);
 }
 const sinPitch=()=>Math.sin(pitch);
 function set(o,animate=false){
  const change=o.detail!==state.detail||o.detail&&o.side!==state.side;
  state=o;if(change)reset();
  if(animate&&!change&&!reduce.matches)tween={a:split,b:o.value,start:performance.now()};else{split=o.value;tween=null}
  queue();
 }
 function pick(e){
  const r=canvas.getBoundingClientRect();
  ray.setFromCamera(new T.Vector2(2*(e.clientX-r.left)/r.width-1,1-2*(e.clientY-r.top)/r.height),camera);
  const hit=ray.intersectObjects(objects.filter(o=>o.visible),false)[0]?.object.userData;
  if(hit)state.select(hit.category,hit.key);
 }
 canvas.onpointerdown=e=>{if(!e.isPrimary||e.button!==0)return;drag={x:e.clientX,y:e.clientY,yaw,pitch};canvas.setPointerCapture(e.pointerId)};
 canvas.onpointermove=e=>{
  if(!drag)return;
  const x=e.clientX-drag.x,y=e.clientY-drag.y;if(!drag.m&&Math.hypot(x,y)<5)return;
  drag.m=true;yaw=drag.yaw+x*.008;pitch=Math.max(-1.15,Math.min(1.15,drag.pitch+y*.005));queue();
 };
 canvas.onpointerup=e=>{if(drag&&!drag.m)pick(e);drag=null;queue()};
 canvas.onpointercancel=()=>{drag=null;queue()};
 new ResizeObserver(size).observe(canvas);size();
 return {set,reset,size,zoom(m){zoom=Math.max(.5,Math.min(1.46,zoom*m));queue()},turn(v){yaw+=v;queue()}}
}
