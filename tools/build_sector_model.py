# Blender 5.x, run with --background --factory-startup --python build.py
# Coordinates in this design are X right, Y up, Z towards the viewer. Blender uses Z up.
# Only joint connectivity, axis labels and link names are read from the URDF. No vendor meshes.
from mathutils import Vector as V, Matrix as M
from math import pi, sin, cos, atan2, copysign, sqrt
from pathlib import Path
from collections import defaultdict
from mathutils.geometry import interpolate_bezier
import gzip, struct, bpy, json, xml.etree.ElementTree as ET, hashlib, os
from contextlib import contextmanager
# See tools/sector-model.md. Build offline from the two pinned inputs.
D=Path(os.environ.get('GUANSHI_OUTPUT',Path(__file__).resolve().parent))
design=D/'sector-exploded.png'
assert hashlib.sha256(design.read_bytes()).hexdigest()=='5783339e9d9788d3717954345f6422426bf254ad60b67b2fab8a30fac093eae6'
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.unit_settings.system='METRIC'
C=M.Rotation(pi/2,4,'X')
T=M.Identity(4)
def rot(a,b):return M.Rotation(a,4,b)
@contextmanager
def frame(p,R=None):
 global T
 old=T
 T=T@M.Translation(V(p))@(R if R is not None else M.Identity(4))
 yield
 T=old
@contextmanager
def line(a,b,f=(0,0,1)):
 y=V(b)-V(a);l=y.length;y.normalize()
 if abs(y.dot(V(f).normalized()))>.98:f=(1,0,0)
 x=y.cross(V(f)).normalized();z=x.cross(y).normalized()
 with frame(a,M([x,y,z]).transposed().to_4x4()):yield l
def vec(p):return list(T@V(p))
colors={'shell':(.75,.708,.633,.73,.284),'satin':(.4,.392,.372,.82,.32),'graphite':(.045,.049,.06,.78,.32),'rubber':(.011,.012,.015,.08,.57),'black':(.009,.013,.019,.52,.33),'glass':(.005,.007,.011,.64,.112),'blue':(.012,.06,.38,.79,.21),'copper':(.66,.21,.049,.83,.225),'optic':(.031,.091,.159,.81,.08),'ceramic':(.84,.843,.833,.4,.23)}
mats={}
for name,(r,g,b,metal,rough) in colors.items():
 m=bpy.data.materials.new(name);m.use_nodes=True;m.diffuse_color=(r,g,b,1)
 bs=m.node_tree.nodes.get('Principled BSDF')
 for k,v in [('Base Color',(r,g,b,1)),('Metallic',metal),('Roughness',rough)]:bs.inputs[k].default_value=v
 mats[name]=m
groups={};buf=defaultdict(lambda:[[],[],[]])
def part(key,title,category,center,shift,ref,marker=None):
 global active
 active=key
 assert key not in groups
 groups[key]=dict(key=key,title=title,category=category,center=vec(center),mark=vec(marker or center),shift=shift,ref=ref)
def mesh(mat,vs,fs,smooth=True):
 a,b,c=buf[active,mat];n=len(a);a.extend([tuple(T@V(v)) for v in vs]);b.extend([tuple(i+n for i in f) for f in fs]);c.extend([smooth]*len(fs) if type(smooth)==bool else smooth)
def loft(mat,rows,e=.9,N=32,fn=None,start=-pi,stop=pi,closed=True,interp=1):
 rows=[list(row)+[0]*(5-len(row)) for row in rows]
 if interp>1:
  rr=[]
  for i in range(len(rows)-1):
   a,b,c,d=rows[max(0,i-1)],rows[i],rows[i+1],rows[min(len(rows)-1,i+2)]
   for j in range(interp):
    t=j/interp;dy=c[0]-b[0]
    rr.append([b[0]+dy*t]+[b[k]+(c[k]-b[k])*t*t*(3-2*t)+(c[k]-a[k])*dy/(c[0]-a[0])*t*(1-t)**2-(d[k]-b[k])*dy/(d[0]-b[0])*t*t*(1-t) for k in range(1,5)])
  rows=rr+[rows[-1]]
 def pw(v):return copysign(abs(v)**e,v)
 vs=[];fs=[];sh=[]
 count=N if closed else N+1
 for j,(y,w,d,x,z) in enumerate(rows):
  for i in range(count):
   u=start+(stop-start)*i/N;p=[x+w*pw(sin(u)),y,z+d*pw(cos(u))]
   vs.append(fn(*p,u) if fn else p)
   if j and i<N:
    a=(j-1)*count+i;b=(j-1)*count+(i+1)%count
    fs.append((a,b,b+count,a+count));sh.append(True)
 if closed:
  fs.extend([tuple(reversed(range(N))),tuple(range(len(vs)-N,len(vs)))]);sh.extend([False,False])
 mesh(mat,vs,fs,sh)
def disk(mat,p,r,h,axis='Y',hole=0,N=24,bevel=None):
 v=min(h*.22,r*.075,(r-hole)*.21) if bevel is None else bevel
 with frame(p,rot(-pi/2,'Z') if axis=='X' else rot(pi/2,'X') if axis=='Z' else None):
  rows=[(-h/2,r-v),(-h/2+v,r),(h/2-v,r),(h/2,r-v)]
  if hole:rows+=[(h/2,hole+v),(h/2-v,hole),(-h/2+v,hole),(-h/2,hole+v)]
  vs=[(rad*sin(i*2*pi/N),y,rad*cos(i*2*pi/N)) for y,rad in rows for i in range(N)];fs=[];sh=[]
  for j in range(8 if hole else 3):
   for i in range(N):
    a=j*N+i;b=j*N+(i+1)%N
    fs.append((a,b,(b+N)%len(vs),(a+N)%len(vs)));sh.append(j not in (3,7))
  if not hole:fs+= [tuple(reversed(range(N))),tuple(range(3*N,4*N))];sh+=[False,False]
  mesh(mat,vs,fs,sh)
def short(mat,a,b,r,N=10):
 with line(a,b) as L:disk(mat,(0,L/2,0),r,L,N=N)
def oval(mat,p,r,h,d,N=24):
 with frame(p):loft(mat,[(h*sin(a),r*cos(a),d*cos(a)) for a in [-1.53,-1.28,-.96,-.6,-.3,0,.3,.6,.96,1.28,1.53]],1,N)
def panel(mat,p,w,h,d,N=16):
 with frame(p):loft(mat,[(-h/2,w*.453,d*.46),(-h*.424,w/2,d/2),(h*.424,w/2,d/2),(h/2,w*.453,d*.46)],.31,N)
def cable(mat,points,r,n=8):
 # Continuous swept section with transported frame, interpolated through every guide.
 pts=[V(p) for p in points];path=[]
 for i,(x,y) in enumerate(zip(pts,pts[1:])):
  path.extend(interpolate_bezier(x,x+(y-pts[max(0,i-1)])/6,y-(pts[min(i+2,len(pts)-1)]-x)/6,y,5)[:-1])
 path.append(pts[-1]);vs=[];faces=[];u=V((0,0,1))
 for j,p in enumerate(path):
  t=(path[min(j+1,len(path)-1)]-path[max(0,j-1)]).normalized()
  if abs(t.dot(u))>.99:u=V((1,0,0))
  v=t.cross(u).normalized();u=v.cross(t).normalized()
  for i in range(n):
   a=i*2*pi/n;vs.append(p+r*(u*cos(a)+v*sin(a)))
   l=j*n+i;h=j*n+(i+1)%n
   if j:faces.append((l-n,h-n,h,l))
 mesh(mat,vs,faces)
def stud(p,r,m='satin'):
 with frame(p):
  disk('black',(0,0,0),r,.26*r,'Z',N=12)
  disk(m,(0,0,.17*r),r*.81,.18*r,'Z',N=12)
  disk('black',(0,0,.27*r),r*.42,.05*r,'Z',N=6)
def shaft(p,r,w,axis='X',sign=1):
 with frame(p,rot(-sign*pi/2,'Z') if axis=='X' else rot(sign*pi/2,'X') if axis=='Z' else None):
  disk('black',(0,0,0),r*.932,w,N=40)
  for m,y,rr,h in [('graphite',-.405,.964,.105),('satin',-.322,.949,.039),('graphite',-.147,1,.21),('satin',.012,.993,.038),('graphite',.177,.993,.191),('black',.325,.966,.058),('satin',.42,.974,.116),('graphite',.498,.895,.062),('satin',.532,.755,.04),('black',.558,.68,.034),('graphite',.594,.636,.059),('satin',.631,.51,.03),('graphite',.648,.457,.016),('black',.659,.105,.009)]:
   disk(m,(0,y*w,0),rr*r,h*w,N=36)
  for j in range(8):
   u=(j+.5)*pi/4
   with frame((0,0,0),rot(u,'Y')):
    stud((0,.145*w,.993*r),r*.072,'graphite')
    with frame((0,.529*w,.815*r),rot(-pi/2,'X')):stud((0,0,0),r*.048)
def hoop(mat,y,r,w,N=32):
 disk(mat,(0,y,0),r,w,hole=r-w,N=N)
# Reference audit: require every parent/child pair and signed axis in the public chain.
raw=(D/'reference.urdf').read_bytes();digest=hashlib.sha256(raw).hexdigest()
assert digest=='e1dc89366bf96aa33ba4ef211884f6d81320ddd2ac6f8b1ad82986e64008be31'
ref={j.get('name')[:-6]:j for j in ET.fromstring(raw).findall('joint') if j.get('type')=='revolute'}
assert len(ref)==29
chain={}
def joint(k,prev,p,axis):
 j=ref[k];par=ref[prev].find('child').get('link') if prev else 'pelvis'
 assert j.find('parent').get('link')==par and tuple(map(int,j.find('axis').get('xyz').split()))==tuple(int(i==axis) for i in 'xyz'),k
 chain[k]=dict(parent=prev,position=vec(p),axis=axis,link=j.find('child').get('link'))
def limb(side,k):return side+'_'+k
joint('waist_yaw',None,(.08,4.275,0),'z')
joint('waist_roll','waist_yaw',(.08,4.414,0),'x')
joint('waist_pitch','waist_roll',(.08,4.522,0),'y')
part('pelvis','骨盆框架','body',(.08,4,0),(0,-.34,0),'pelvis')
with frame((.08,4,0),rot(.312,'Y')):
 loft('black',[(-.326,.174,.16),(-.292,.345,.25),(-.162,.586,.32),(.071,.71,.384),(.208,.627,.375),(.265,.443,.293)],.758,44,interp=3)
 disk('graphite',(0,.25,0),.332,.14)
 for s in [-1,1]:
  shaft((s*.362,-.129,0),.209,.412,'Z',1)
  cable('satin',[(s*.046,-.263,.193),(s*.166,-.17,.301),(s*.295,.11,.376),(s*.527,.184,.256)],.012)
  stud((s*.224,.092,.388),.018)
 loft('graphite',[(-.274,.095,.057,0,.222),(-.172,.156,.069,0,.277),(.129,.349,.059,0,.333),(.194,.491,.054,0,.294)],.82,40,interp=4)

part('waist','腰部三轴组件','parts',(.08,4.486,0),(0,.031,0),'waist_pitch')
shaft((.08,4.5,0),.215,.545)
for m,y,r,h in [('black',4.305,.283,.11),('satin',4.383,.322,.054),('graphite',4.449,.317,.077),('black',4.57,.363,.197),('satin',4.681,.411,.046),('black',4.747,.445,.094)]:
 disk(m,(.08,y,0),r,h,N=42)
with frame((.089,4.475,0),rot(.198,'Y')@rot(-.013,'Z')@rot(.034,'X')):
 with frame((0,-4.475,0)):
  part('frame','躯干承力框架','body',(0,5.73,0),(0,.46,0),'torso_link')
  spine=[(4.556,.317,.257),(4.64,.444,.316),(4.912,.433,.333),(5.344,.458,.323),(5.623,.554,.349),(5.955,.622,.357),(6.22,.629,.342),(6.342,.531,.302)]
  loft('rubber',spine,.821,44,interp=3)
  for s in [-1,1]:
   loft('graphite',[(y,w+.025,d+.01) for y,w,d in spine],.839,22,start=s*1.49-.22,stop=s*1.49+.22,closed=False,interp=3)
   cable('shell',[(s*.341,4.638,.215),(s*.355,5.058,.237),(s*.49,5.488,.204),(s*.619,5.678,.139),(s*.641,5.92,.168),(s*.617,6.233,.18),(s*.491,6.388,.142),(s*.209,6.39,.11)],.042,12)
   cable('satin',[(s*.277,4.613,.277),(s*.285,5.248,.287),(s*.444,5.62,.279),(s*.483,6.072,.303),(s*.431,6.24,.276),(s*.206,6.281,.207)],.026)
   cable('black',[(s*.234,4.719,.307),(s*.247,5.277,.323),(s*.42,5.62,.32),(s*.412,6.097,.321)],.029)
   short('black',(s*.474,6.172,0),(s*.824,6.172,0),.209,32)
   for x,y,z in [(.343,4.674,.272),(.481,5.496,.253),(.619,5.735,.197),(.616,6.225,.216),(.473,6.389,.187)]:stud((s*x,y,z),.019)
   for j in range(5):
    x=s*(.016+j*.042)
    cable('graphite' if j%2 else 'black',[(x*.685,4.647,.312),(x,5.168,.349),(x*1.749,5.552,.359),(x*1.668,5.834,.381),(x*.936,6.088,.353),(x*.743,6.33,.286)],.019)
   for j in range(3):
    cable('satin' if j==0 else 'black',[(.203*s,5.698+.052*j,.405),(.311*s,5.885+.044*j,.38),(.489*s,5.974+.035*j,.318),(.688*s,6.009+.028*j,.125)],.013)
  for y in [4.755,5.034,5.128,6.227]:
   panel('satin',(0,y,.374 if y>4.8 else .34),.384,.067,.022)
   for j in [-1,1]:stud((j*.157,y,.393 if y>4.8 else .359),.014)
  panel('black',(0,5.805,.383),.465,.46,.074)
  panel('satin',(0,5.805,.422),.391,.39,.017)
  panel('graphite',(0,5.805,.435),.321,.319,.014)
  for j in range(-7,8):panel('satin',(j*.019,5.805,.448),.009,.285,.012,8)
  for j in [-1,1]:
   for q in [-1,1]:stud((j*.176,5.805+q*.177,.433),.014)
  # Internal routing and finned cover are illustrative, not a vendor board layout.
  part('rear','背部护盖','body',(0,5.59,-.358),(-.845,.387,-1.463),'torso_link')
  loft('shell',[(4.81,.389,.254,0,-.12),(5.2,.491,.294,0,-.1),(5.82,.628,.371,0,-.071),(6.231,.606,.361,0,-.041),(6.36,.558,.293,0,-.075)],.8,42,start=1.72,stop=2*pi-1.72,closed=False,interp=4)
  part('shell','胸部护盖','body',(0,5.7,.43),(1.46,.731,1.834),'torso_link',(0,5.803,.554))
  profile=[(4.694,.402,.341,0,.028),(4.75,.463,.367,0,.038),(4.986,.501,.389,0,.045),(5.355,.533,.404,0,.062),(5.733,.632,.454,0,.066),(5.984,.703,.468,0,.067),(6.13,.704,.447,0,.063),(6.276,.648,.408,0,.054),(6.351,.587,.386,0,.044)]
  def shell(x,y,z,a):
   v=abs(sin(a));h=max(0,(y-5.86)/.49)
   return x*(1-.23*v**7*h),y+.375*v**3*max(0,5.54-y)+(.101*v**3-.046*cos(a)**2)*h,z+.033*cos(a)**3
  loft('shell',profile,.837,76,shell,-1.57,1.57,False,5)
  for s in [-1,1]:
   pts=[]
   for y,w,d,_,z in profile:
    a=s*(.465+.828*min(1,max(0,(y-5.01)/1.21))**1.27)
    pts.append(shell(w*abs(sin(a))**.837*s,y,z+d*abs(cos(a))**.837+.003,a))
   cable('graphite',pts,.006)
   cable('graphite',[shell(s*w,y,z,s*1.57) for y,w,d,_,z in profile],.009)
  for y,w,d,_,z in [profile[0],profile[-1]]:
   cable('satin',[shell(w*copysign(abs(sin(a))**.837,a),y,z+d*cos(a)**.837,a) for a in [i*1.57/16 for i in range(-16,17)]],.008)
  part('collar','颈部支架','body',(0,6.673,0),(0,.974,0),'head_joint')
  loft('rubber',[(6.265,.605,.327),(6.37,.713,.389),(6.468,.745,.367),(6.568,.532,.317),(6.721,.319,.255),(6.819,.249,.236),(7.03,.223,.224,0,.027),(7.118,.19,.193,0,.029)],.906,46,interp=3)
  loft('rubber',[(6.112,.45,.349,0,.044),(6.264,.514,.41,0,.034),(6.425,.551,.333),(6.841,.279,.202),(7.102,.221,.203)],.843,44,interp=3)
  disk('graphite',(0,6.344,0),.374,.108,N=48)
  disk('satin',(0,6.292,0),.36,.076,N=48)
  with frame((0,7.412,.101),rot(.282,'Y')@rot(.027,'X')):
   profile=[(-.468,.079,.091,0,.108),(-.425,.171,.205,0,.086),(-.321,.223,.272,0,.061),(-.188,.273,.335,0,.019),(-.036,.322,.384,0,.008),(.148,.356,.402),(.245,.341,.383,0,-.003),(.357,.286,.329,0,-.014),(.428,.205,.235,0,-.028),(.478,.091,.114,0,-.029),(.485,.019,.028,0,-.031)]
   profile=[(y*1.04,w*1.216,d*1.112,x,z) for y,w,d,x,z in [tuple(a)+(0,)*(5-len(a)) for a in profile]]
   part('cranium','头部外壳','body',(0,.038,-.1),(-.313,1.47,-.24),'head_joint')
   loft('shell',profile,.917,59,start=1.08,stop=2*pi-1.08,closed=False,interp=3)
   loft('black',[(y,w*.895,d*.59,x,z-.177*d) for y,w,d,x,z in [tuple(a)+(0,)*(5-len(a)) for a in profile]],.912,48,interp=3)
   part('stereo','双目视觉模组','sensors',(0,.074,.203),(.136,1.455,.41),'d435_joint')
   panel('black',(0,.068,.204),.483,.157,.098)
   for s in (-1,1):
    disk('graphite',(s*.167,.077,.254),.06,.045,'Z')
    disk('optic',(s*.167,.077,.278),.042,.013,'Z')
   part('visor','光学面罩','sensors',(0,.036,.287),(.75,1.44,1.13),'head_joint',(0,.066,.4))
   loft('glass',profile,.915,51,lambda x,y,z,a:(x*1.011,y,z+.009),-1.087,1.087,False,5)
   for q in [-1,1]:
    cable('satin',[(q*w*.90,y,z+d*.505+.004) for y,w,d,_,z in profile],.009)


  for s in [-1,1]:
   side='right' if s<0 else 'left'
   pref='右' if s<0 else '左'
   def k(n):return side+'_'+n
   sh=V((s*.957,6.199,0));el=sh+V((-.137,-1,-.21) if s<0 else (.062,-1,-.132)).normalized()*1.286
   wr=el+V((-.09,-1,.218) if s<0 else (.199,-1,.419)).normalized()*1.169
   joint(k('shoulder_pitch'),'waist_pitch',sh-V((s*.164,0,0)),'y')
   joint(k('shoulder_roll'),k('shoulder_pitch'),sh,'x')
   joint(k('shoulder_yaw'),k('shoulder_roll'),sh.lerp(el,.42),'z')
   joint(k('elbow'),k('shoulder_yaw'),el,'y')
   joint(k('wrist_roll'),k('elbow'),el.lerp(wr,.59),'x')
   joint(k('wrist_pitch'),k('wrist_roll'),el.lerp(wr,.889),'y')
   joint(k('wrist_yaw'),k('wrist_pitch'),wr,'z')
   part(k('socket'),pref+'肩部驱动','parts',sh,(s*2.31,.698,0),k('shoulder_pitch'))
   shaft(sh-V((s*.15,0,0)),.294,.396,'X',s)
   with frame(sh-V((s*.15,0,0))):
    disk('shell',(-s*.145,0,0),.316,.069,'X',hole=.274,N=42)
    disk('satin',(s*.187,0,0),.241,.036,'X',hole=.156,N=42)
   with line(el,sh,(s*.084,0,1)) as L:
    part(k('shoulder'),pref+'肩部外壳','arm',(0,L,.01),(s*3.356,.875,0),k('shoulder_roll'))
    loft('shell',[(.856,.208,.206),(.963,.222,.244),(1.156,.246,.255),(1.327,.256,.267),(1.414,.233,.253),(1.517,.17,.194,-s*.039),(1.56,.104,.11,-s*.06),(1.575,.031,.038,-s*.086)],.912,52,lambda x,y,z,a:(x*1.13+s*.069,y,z*1.095),interp=4)
    disk('black',(0,.86,0),.208,.062)
    for q in (-1,1):stud((s*.055+q*.148,.911,.169),.012)
    part(k('upper'),pref+'上臂','arm',(0,.499,.018),(s*3.436,.573,0),k('shoulder_yaw'),(0,.51,.204))
    disk('graphite',(0,.827,0),.197,.169)
    loft('shell',[(.166,.177,.161),(.21,.19,.188),(.58,.201,.21),(.763,.207,.207),(.841,.205,.205)],.921,44,lambda x,y,z,a:(x*1.14,y-.144*max(0,1-(y-.132)/.32)*abs(sin(a))**3,z*1.082),interp=4)
    disk('black',(0,.162,0),.167,.127)
    for q in (-1,1):stud((q*.131,.147,.139),.012)
    disk('satin',(0,.851,0),.201,.009)
   part(k('elbowUnit'),pref+'肘关节','parts',el,(s*3.485,.251,0),k('elbow'),el+V((s*.134,.01,.089)))
   with frame(el,rot(.369,'Y')):shaft((0,0,0),.183,.316,'X',s);oval('rubber',(0,0,0),.164,.224,.168)
   with line(wr,el) as L:
    part(k('fore'),pref+'前臂','arm',(0,.595,0),(s*3.516,-.015,0),k('elbow'))
    disk('black',(0,.586,0),.12,1.01)
    loft('shell',[(.068,.119,.114),(.132,.129,.124),(.492,.162,.169),(.806,.198,.198),(.927,.193,.194),(1.074,.161,.162)],.924,48,lambda x,y,z,a:(x*1.177,y+.102*abs(sin(a))**2*max(0,(y-.82)/.254),z*1.13),interp=4)
    cable('black',[(s*x,y,z) for x,y,z in [(-.127,.142,.066),(-.089,.303,.136),(.043,.457,.18),(.107,.617,.184),(.123,.809,.193),(.125,1,.153)]],.008)
    disk('satin',(0,.057,0),.128,.025,N=36)
    stud((s*.059,.119,.124),.012)
    for q in (-1,1):
     short('graphite',(q*.151,1.017,0),(q*.151,1.154,0),.039)
    part(k('wrist'),pref+'腕关节','parts',(0,.019,0),(s*3.525,-.274,0),k('wrist_yaw'))
    shaft((0,.006,0),.118,.115,'Y')
    oval('graphite',(0,-.029,0),.119,.114,.109)
    with frame((0,-.062,0),rot(s*(1.039 if s<0 else 1.015),'Y')@rot(.055,'X')@rot(-s*.085,'Z')):
     part(k('hand'),pref+'手掌','hand',(0,-.207,.036),(s*3.555,-.569,0),k('wrist_yaw'),(0,-.265,.106))
     loft('black',[(-.365,.162,.063),(-.324,.181,.089),(-.214,.174,.092),(-.111,.146,.091),(-.049,.118,.086),(.005,.098,.078)],.702,24,interp=2)
     loft('shell',[(-.321,.166,.059,0,.039),(-.288,.173,.061,0,.051),(-.21,.166,.066,0,.046),(-.087,.131,.054,0,.052),(-.058,.109,.046,0,.047)],.74,20,start=-1.409,stop=1.409,closed=False,interp=2)
     disk('blue',(0,-.031,0),.112,.012,N=28)
     disk('satin',(0,-.047,0),.117,.018,N=28)
     for j in range(4):
      short('satin',((j-1.5)*.055,-.121,-.099),((j-1.5)*.086,-.35,-.081),.007)
      disk('black',((j-1.5)*.086,-.317,-.089),.021,.016,'Z',N=14)
      short('graphite',((j-1.5)*.056,-.125,-.093),((j-1.5)*.086,-.338,-.07),.011)
     for j in (-1,1):
      short('satin',(j*.103,-.099,-.083),(j*.16,-.317,-.07),.019)
      disk('graphite',(j*.104,-.129,-.107),.016,.008,'Z',N=12)
      short('satin',(j*.098,-.151,-.108),(j*.133,-.253,-.111),.021)
     panel('satin',(0,-.259,-.109),.27,.038,.017)
     for q in [-1,1]:
      stud((q*.103,-.118,.092),.012)
      stud((q*.132,-.279,.092),.011)
      cable('satin',[(q*.128,-.299,-.115),(q*.115,-.257,-.121),(q*.096,-.162,-.126),(q*.059,-.092,-.118)],.011)
     for j in range(-3,4):
      cable('black',[(j*.038,-.299,-.096),(j*.026,-.209,-.121),(j*.016,-.141,-.127),(j*.015,-.051,-.09)],.006)
     panel('satin',(0,-.168,.115),.159,.057,.009)
     for j in [-1,0,1]:panel('black',(j*.055,-.168,.122),.026,.052,.004,8)
     def finger(n,title,pts,r):
      for i,(a,b) in enumerate(zip(pts,pts[1:])):
       with line(a,b) as l:
        part(k('finger'+str(n)+'_'+str(i)),pref+title+['近段','中段','末段'][i],'hand',(0,l*.5,0),(s*3.555,-.569,0),k('wrist_yaw'))
        w=r*(1-.058*i)
        disk('graphite',(0,0,0),w*.855,w*1.87,'X',N=14)
        disk('satin',(0,0,0),w*.493,w*1.945,'X',N=14)
        disk('black',(0,0,0),w*.269,w*1.961,'X',N=10)
        disk('black',(0,l*.5,0),w*.677,l,N=12)
        loft('shell',[(.012,w*.845,w*.84,0,.002),(l*.414,w,w*.981,0,.006),(l*.76,w*.911,w*.889,0,.006),(l-.008,w*.827,w*.816,0,.003)],.81,15)
        for q in [-1,1]:
         disk('black',(q*w*.978,l*.31,0),w*.154,w*.08,'X',N=10)
         disk('satin',(q*w*1.011,l*.31,0),w*.089,w*.094,'X',N=6)
        if i==2:
         oval('rubber',(0,l-.004,-.005),w*.882,w*.886,w*.899,12)
         oval('rubber',(0,l*.632,-w*.688),w*.844,l*.695,w*.46,14)
        else:panel('rubber',(0,l*.503,-w*.82),w*1.28,l*.52,w*.247,8)
     for j in range(4):
      pts=[V((s*(j-1.5)*.092,-.352+[0,-.016,.001,.035][j],.016-.009*j))]
      for i,l in enumerate([.172,.119,.091]):
       a=[.116,.56,.886][i]+j*[.041,.154,.212][i]
       pts.append(pts[-1]+V((s*(j-1.41)*.034,-cos(a),-sin(a)))*l*[.992,1.054,.998,.839][j])
      finger(j,['食指','中指','无名指','小指'][j],pts,.046-.001*j)
     finger(4,'拇指',[(-s*.111,-.123,-.035),(-s*.216,-.221,-.082),(-s*.278,-.314,-.137),(-s*.28,-.416,-.177)],.059)
for s in [-1,1]:
 side='right' if s<0 else 'left'
 pref='右' if s<0 else '左'
 def k(n):return side+'_'+n
 hip=V((-.307,3.963,.089) if s<0 else (.461,4.008,-.086))
 knee=V((-.456,2.116,.517) if s<0 else (.493,2.137,-.119))
 ankle=V((-.532,.324,.494) if s<0 else (.635,.33,-.424))
 yaw=.248 if s<0 else .363
 f=(sin(yaw),0,cos(yaw))
 joint(k('hip_pitch'),None,hip-V((s*.152,0,0)),'y')
 joint(k('hip_roll'),k('hip_pitch'),hip,'x')
 joint(k('hip_yaw'),k('hip_roll'),hip.lerp(knee,.25),'z')
 joint(k('knee'),k('hip_yaw'),knee,'y')
 joint(k('ankle_pitch'),k('knee'),ankle,'y')
 joint(k('ankle_roll'),k('ankle_pitch'),ankle-V((0,.071,0)),'x')
 part(k('hip'),pref+'髋关节','parts',hip,(s*.481,-.468,0),k('hip_roll'))
 with frame(hip,rot(.41,'Y')):
  shaft((0,0,0),.288,.529,'X',s)
  disk('satin',(s*.008,0,0),.301,.039,'X',hole=.279,N=44)
  for i in range(12):
   with frame((0,0,0),rot(i*pi/6,'X')):
    panel('copper',(s*.086,.278,0),.031,.02,.053,8)
 with line(knee,hip,f) as L:
  part(k('thigh'),pref+'大腿连杆','body',(0,1.029,0),(s*.677,-.82,0),k('hip_yaw'))
  disk('graphite',(0,L*.5,0),.168,L*.849)
  def thigh(x,y,z,a):
   return x*1.092,y+.065*sin(a)**2*max(0,y-1.04)-.157*max(0,cos(a))**2*max(0,(y-1.11)*1.65)+.131*max(0,cos(a))*max(0,1-y/.432)+.117*s*sin(a)*max(0,(y-1.25)/.48),z*1.069
  section=[(.095,.209,.198),(.248,.224,.236),(.844,.267,.277),(1.201,.307,.315),(1.41,.328,.345),(L-.19,.325,.343),(L-.132,.307,.327)]
  loft('shell',section,.899,56,thigh,-pi,pi,False,4)
  for y,w,d in [section[0],section[-1]]:
   cable('satin',[thigh(w*copysign(abs(sin(a))**.899,sin(a)),y,d*copysign(abs(cos(a))**.899,cos(a)),a) for a in [i*2*pi/40 for i in range(41)]],.012)
  cable('graphite',[thigh(s*w*.547,y,d*.859,s*.53) for y,w,d in section],.006)
  stud((s*.156,.154,.179),.017)
  stud((s*.211,L-.265,.303),.016)
 part(k('kneeUnit'),pref+'膝关节','parts',knee,(s*.696,-1.076,0),k('knee'),knee+V((s*.141,0,.145)))
 with frame(knee,rot(.474,'Y')):
  shaft((0,0,0),.214,.413,'X',s)
  oval('rubber',(0,0,0),.158,.212,.185)
 with line(ankle,knee,f) as L:
  part(k('shin'),pref+'小腿连杆','body',(0,L*.52,0),(s*.738,-1.363,0),k('knee'))
  loft('black',[(.123,.09,.098),(.469,.119,.122),(1.348,.164,.183),(L-.134,.175,.188)],.854,28)
  for j in [-1,1]:
   short('graphite',(j*.074,.127,-.05),(j*.114,1.536,-.143),.049)
   short('satin',(j*.076,.065,-.05),(j*.095,.758,-.116),.029)
  loft('shell',[(.084,.138,.138),(.396,.143,.157),(.778,.169,.176),(1.239,.217,.217),(1.461,.236,.237),(L-.167,.207,.209)],.91,48,lambda x,y,z,a:(x*1.246,y+.044*cos(a),z*1.104),-2.706,2.706,False,5)
  cable('graphite',[(q*.001,L-y,z+(.015 if y>.19 else .006)) for q,y,z in [(-191,.117,.147),(-149,.27,.216),(-88,.446,.239),(0,.476,.245),(88,.446,.239),(149,.27,.216),(191,.117,.147)]],.009)
  stud((0,L-.4,.257),.016)
  stud((0,.327,.166),.012)
 part(k('ankle'),pref+'踝关节','parts',ankle,(s*.776,-1.69,0),k('ankle_pitch'))
 with frame(ankle,rot(.215,'Y')):shaft((0,0,0),.139,.289,'X',s)
 disk('black',ankle,.131,.233)
 with frame((ankle.x,0,ankle.z),rot(yaw,'Y')):
  part(k('foot'),pref+'足部','body',(0,.152,.149),(s*.789,-1.97,0),k('ankle_roll'))
  loft('rubber',[(.009,.168,.449,0,.173),(.03,.197,.476,0,.171),(.084,.213,.497,0,.181),(.108,.208,.49,0,.181)],.638,34)
  loft('graphite',[(.107,.207,.488,0,.181),(.15,.21,.48,0,.177),(.19,.196,.465,0,.17),(.247,.165,.369,0,.122),(.317,.151,.23,0,.019),(.361,.121,.182)],.768,36,interp=3)
  loft('satin',[(.08,.213,.494,0,.18),(.099,.212,.497,0,.183)],.65,46)
  cable('black',[(-.181,.164,.45),(-.142,.198,.367),(0,.216,.351),(.142,.198,.367),(.181,.164,.45)],.01)
assert set(chain)==set(ref)

# One generic actuator family, grouped for reading. The rotor nests in the stator.
def drive(i,z,r,name):
 part('drive'+str(i),name,'parts',(z,0,0),[[-3,-2.09,-1.54,.033,.783,1.844,3.025][i],0,0],'FHA-C',(z,r,0))
def ring(m,z,r,h,d):disk(m,(z,0,0),r,d,'X',hole=h,N=64)
def radial(n,r):
 for j in range(n):
  a=2*pi*j/n
  with frame((0,r*cos(a),r*sin(a)),rot(a,'X')):yield j
drive(0,-1.011,.94,'后端盖')
ring('graphite',-1.011,.94,.211,.139)
ring('satin',-.932,.934,.839,.024)
for j in radial(12,.733):disk('black',(-.928,0,0),.041,.033,'X',N=10)
drive(1,-.765,.746,'反馈编码器')
ring('blue',-.781,.741,.312,.063)
ring('black',-.782,.296,.194,.113)
for j in radial(20,.538):panel('graphite',(-.727,0,0),.04,.175,.082,8)
drive(2,-.274,1.01,'电机定子')
ring('graphite',-.274,.979,.868,.683)
for z in [-.63,.081]:ring('satin',z,1.006,.854,.06)
for j in range(-4,5):ring('black',-.274+j*.065,.999,.965,.026)
for j in radial(24,.762):
 panel('copper',(-.268,0,0),.781,.178,.155,12)
 for n in [-.046,0,.046]:panel('copper',(.125,0,n),.012,.14,.026,8)
drive(3,-.274,.63,'电机转子')
ring('black',-.294,.579,.214,.697)
ring('satin',-.297,.28,.166,.867)
for j in radial(26,.589):panel('satin',(-.298,0,0),.642,.066,.117,8)
for j in radial(10,.43):disk('graphite',(.057,0,0),.039,.036,'X',N=10)
drive(4,.431,1.025,'谐波减速组件')
ring('satin',.431,.991,.211,.42)
ring('graphite',.421,1.014,.953,.171)
ring('black',.655,.97,.776,.041)
ring('graphite',.653,.756,.331,.036)
ring('satin',.689,.48,.24,.047)
for j in radial(14,.88):disk('satin',(.689,0,0),.034,.032,'X',N=10)
drive(5,.908,.936,'输出轴承')
ring('graphite',.908,.936,.808,.232)
ring('satin',.908,.681,.542,.232)
for j in radial(32,.743):disk('satin',(.908,0,0),.053,.122,'X',N=12)
drive(6,1.212,.946,'输出法兰')
ring('shell',1.212,.94,.253,.16)
ring('graphite',1.299,.916,.88,.027)
ring('satin',1.312,.618,.322,.095)
for j in radial(12,.769):disk('black',(1.3,0,0),.047,.026,'X',N=10)
# Register the exploded view to centres measured on the supplied 1254 x 1254 plate.
# Keep linked subassemblies rigid. Browser and Blender use the same vectors.
PX=124
def target(x,y,z=0):return V(((x-627)/PX,3.95+(627-y)/PX,z))
def place(key,x,y,z=0):
 g=groups[key];g['shift']=list(target(x,y,z)-V(g['center']))
def follow(key,other):groups[key]['shift']=groups[other]['shift'][:]
place('cranium',614,71,.03)
for m in ['visor','stereo']:follow(m,'cranium')
place('collar',603,186,-.075)
place('frame',601,339)
follow('rear','frame')
place('shell',814,329,1.138)
place('waist',602,475)
place('pelvis',602,548)
for side,v in [('right',-1),('left',1)]:
 def k(r):return side+'_'+r
 for key,x,y in [('socket',101,283),('shoulder',337,237),('upper',361,353),('elbowUnit',380,447),('fore',385,551),('wrist',390,642),('hand',382,693),('hip',176,516),('thigh',88,694),('kneeUnit',85,848),('shin',84,998),('ankle',84,1130),('foot',84,1186)]:
  place(k(key),(602 if key in ('socket','thigh','kneeUnit','shin','ankle','foot','hip') else 627)+v*x,y,v*(-.108))
 for i in range(5):
  for j in range(3):follow(k('finger'+str(i)+'_'+str(j)),k('hand'))
# Assemble Blender objects with local origins, material slots and named collections.
def col(n):
 v=bpy.data.collections.new(n);sc.collection.children.link(v);return v
robot=col('01 · 人形机器人');servo=col('02 · 关节驱动单元示意');axes=col('03 · 关节参考轴系');axes.hide_viewport=True
servo.hide_render=True;servo.hide_viewport=True
parents={}
for k,a in chain.items():
 o=bpy.data.objects.new(k,None);axes.objects.link(o);parents[k]=o
 o.empty_display_type='ARROWS';o.empty_display_size=.068
 v=V(a['position']);p=a['parent']
 if p:o.parent=parents[p];v-=V(chain[p]['position'])
 o.location=C.to_3x3()@v*.218;o['reference_axis_local']=a['axis'];o['reference_link']=a['link']
objects={};header=[];binary=bytearray()
for (k,mat),(vs,fs,sh) in buf.items():
 # Shorten neck under detachable head; assemble it as a continuous collar.
 if k=='collar':
  vs=[(x*.86,6.624+(y-6.68)*.713,z) for x,y,z in vs]
 data=groups[k];isdrive=k.startswith('drive');scale=.047 if isdrive else .218;origin=V(data['center'])
 c=servo if isdrive else robot
 if k not in objects:
  o=bpy.data.objects.new(data['title']+' · '+k,None);c.objects.link(o);objects[k]=o
  o.empty_display_type='PLAIN_AXES';o.empty_display_size=.014
  o.location=C.to_3x3()@origin*scale+V((.87,0,1.17) if isdrive else (0,0,0))
  o['type']=data['category'];o['ref']=data['ref']
  # Two Blender poses: assembled and expanded.
  o.keyframe_insert('location',frame=1)
  o.location+=C.to_3x3()@V(data['shift'])*scale
  o.keyframe_insert('location',frame=55)
  o.location-=C.to_3x3()@V(data['shift'])*scale
  o.keyframe_insert('location',frame=110)
 geo=bpy.data.meshes.new(k+'_'+mat)
 geo.from_pydata([tuple(C.to_3x3()@(V(u)-origin)*scale) for u in vs],[],fs)
 assert not geo.validate(),k
 for f,sm in zip(geo.polygons,sh):f.use_smooth=sm
 geo.update();geo.calc_loop_triangles()
 o=bpy.data.objects.new(geo.name,geo);c.objects.link(o);o.parent=objects[k]
 geo.materials.append(mats[mat])
 # Quantized Y-up browser stream exported from the Blender mesh.
 lookup={};indices=[];normals=geo.corner_normals
 for tri in geo.loop_triangles:
  for l in tri.loops:
   v=geo.loops[l].vertex_index
   n=normals[l].vector
   ix=(v,round(n.x*127),round(n.z*127),round(-n.y*127))
   if ix not in lookup:
    lookup[ix]=len(lookup)
    point=geo.vertices[v].co
    xyz=V((point.x,point.z,-point.y))/scale+origin
    binary.extend(struct.pack('<3h3b',*(round(u*3030) for u in xyz),*ix[1:]))
   indices.append(lookup[ix])
 assert len(lookup)<65535 and len(indices)%3==0
 header.append([k,mat,len(lookup),len(indices)])
 binary.extend(struct.pack('<%dH'%len(indices),*indices))
assert len(objects)==len(groups)
meta=json.dumps(dict(groups=groups,meshes=header),ensure_ascii=False,separators=(',',':')).encode()
(D/'anatomy.bin').write_bytes(struct.pack('<I',len(meta))+meta+binary)
(D/'sector-anatomy.bin').write_bytes(gzip.compress((D/'anatomy.bin').read_bytes(),mtime=0))
(D/'audit.json').write_text(json.dumps(dict(source_hash=digest,skeleton=chain,modules=groups,triangles=sum(v[-1]//3 for v in header)),ensure_ascii=False,indent=2))
def light(loc,energy,size):
 a=bpy.data.lights.new('Softbox','AREA');a.energy=energy;a.shape='DISK';a.size=size;o=bpy.data.objects.new(a.name,a);sc.collection.objects.link(o);o.location=loc;o.rotation_euler=(V((0,0,.97))-V(loc)).to_track_quat('-Z','Y').to_euler()
for p,e,d in [((-2,-2,3),140,2),((2,-1,1.8),70,2),((1,2,3),200,2)]:light(p,e,d)
sc.world=bpy.data.worlds.new('Studio');sc.world.color=(.43,.5,.61)
ca=bpy.data.cameras.new('Diagram');cam=bpy.data.objects.new('Camera',ca);sc.collection.objects.link(cam);cam.location=(2.325,-6,1.71);cam.rotation_euler=(V((.293,0,.89))-cam.location).to_track_quat('-Z','Y').to_euler();ca.type='ORTHO';ca.ortho_scale=(1254/PX)*.218;cam.location=(0,-6,3.95*.218);cam.rotation_euler=(pi/2,0,0);sc.camera=cam
sc.frame_start=1;sc.frame_end=110;sc.frame_set(55)
sc.render.resolution_x=1840;sc.render.resolution_y=1840
guide=col('04 · 造型与拆分参考 · 1254 px')
photo=bpy.data.images.load(str(design));photo.pack()
plate=bpy.data.objects.new('原始拆解图 · 正视对照',None);guide.objects.link(plate)
plate.empty_display_type='IMAGE';plate.data=photo;plate.empty_display_size=ca.ortho_scale
plate.location=(0,.9,3.95*.218);plate.rotation_euler=(pi/2,0,0);plate.color=(1,1,1,.63)
guide.hide_viewport=True;guide.hide_render=True
sc['reference_sha256']=hashlib.sha256(design.read_bytes()).hexdigest()
sc.render.film_transparent=True;sc.render.engine='CYCLES';sc.cycles.samples=10
sc['note']='原创外观及功能分组示意。非厂商装配图。1 帧为整机，55 帧为拆解。关节参考轴为原局部坐标系，非可执行动力学。'
for screen in bpy.data.screens:
 for area in screen.areas:
  if area.type=='VIEW_3D':
   area.spaces.active.overlay.show_overlays=False;area.spaces.active.region_3d.view_perspective='CAMERA';area.spaces.active.shading.color_type='MATERIAL';area.spaces.active.shading.show_cavity=True
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(D/'观势-具身智能.blend'),compress=True)
print('PASS',len(ref),'axes',len(groups),'units',len(header),'draw calls',len(binary),'bytes')
