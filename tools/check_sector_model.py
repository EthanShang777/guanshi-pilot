import bpy, gzip, json, hashlib, struct
from pathlib import Path
from mathutils import Vector as V
D=Path(bpy.data.filepath).parent
sc=bpy.context.scene
a=json.loads((D/'audit.json').read_text())
assert sc['reference_sha256']==hashlib.sha256((D/'sector-exploded.png').read_bytes()).hexdigest()
assert any(i.packed_file and hashlib.sha256(i.packed_file.data).hexdigest()==sc['reference_sha256'] for i in bpy.data.images)
q=gzip.decompress((D/'sector-anatomy.bin').read_bytes());n=struct.unpack_from('<I',q,0)[0];header=json.loads(q[4:4+n])
assert header["groups"]==a['modules']
assert len(a['modules'])==72 and len(a['skeleton'])==29
for k,v in a['skeleton'].items():
 o=bpy.data.objects[k]
 assert (o.parent.name if o.parent else None)==v['parent'] and o['reference_axis_local']==v['axis']
for col in sc.collection.children: col.hide_viewport=False
for f,spread in [(1,0),(55,1),(110,0)]:
 sc.frame_set(f)
 for k,v in a['modules'].items():
  o=bpy.data.objects[v['title']+' · '+k]
  assert len(o.children) and o['ref']==v['ref']
  x,y,z=V(v['center'])+V(v['shift'])*spread
  target=V((x,-z,y))*(.047 if k.startswith('drive') else .218)
  if k.startswith('drive'):target+=V((.87,0,1.17))
  assert (o.location-target).length<.00001,(k,f,o.location,target)
ofs=n+4
for k,m,num,count in header['meshes']:
 mesh=bpy.data.meshes[k+'_'+m]
 assert count==len(mesh.loop_triangles)*3 and mesh.materials[0].name==m
 ofs+=num*9
 assert max(struct.unpack_from('<%dH'%count,q,ofs))<num
 ofs+=count*2
assert ofs==len(q)
print('PASS: packed reference verified, 29 reference links and axes, Blender + runtime 72 groups x 3 poses,',len(header['meshes']),'meshes,',a['triangles'],'triangles')
