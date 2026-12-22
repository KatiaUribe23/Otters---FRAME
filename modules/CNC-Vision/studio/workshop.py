import bpy,math,random,sys,os
from mathutils import Vector,Matrix
from math import sin,cos,radians,pi
random.seed(41)
R=random.uniform
b=bpy
b.ops.wm.read_factory_settings(use_empty=True)
s=b.context.scene;s.render.engine='CYCLES';s.cycles.use_denoising=False;s.cycles.samples=16
s.cycles.max_bounces=4;s.cycles.diffuse_bounces=2;s.cycles.glossy_bounces=2
s.cycles.sample_clamp_indirect=2.5
s.world=b.data.worlds.new('Afternoon sky');s.world.use_nodes=True
s.world.node_tree.nodes['Background'].inputs[0].default_value=(.68,.84,1,1)
s.world.node_tree.nodes['Background'].inputs[1].default_value=.42
s.view_settings.view_transform='AgX';s.view_settings.look='AgX - Medium High Contrast';s.view_settings.exposure=.05
def col(h):
 return tuple((int(h[i:i+2],16)/255.)**2.2 for i in (0,2,4))+(1,)
def material(name,c,rough=.5,metal=0,tex=None,emit=0):
 m=b.data.materials.new(name);m.use_nodes=True
 t=m.node_tree;n=t.nodes;link=t.links.new;p=n['Principled BSDF'];m.diffuse_color=col(c)
 p.inputs['Base Color'].default_value=col(c);p.inputs['Metallic'].default_value=metal;p.inputs['Roughness'].default_value=rough
 if emit:
  p.inputs['Emission Color'].default_value=col(c);p.inputs['Emission Strength'].default_value=emit
 if tex:
  co=n.new('ShaderNodeTexCoord');a=n.new('ShaderNodeVectorMath');a.operation='MULTIPLY';a.inputs[1].default_value=tex[1]
  link(co.outputs['Object'],a.inputs[0]);noise=n.new('ShaderNodeTexNoise');noise.inputs['Scale'].default_value=1;noise.inputs['Detail'].default_value=4;noise.inputs['Roughness'].default_value=.65
  link(a.outputs[0],noise.inputs[0]);r=n.new('ShaderNodeValToRGB');r.color_ramp.elements[0].position=.21;r.color_ramp.elements[0].color=col(tex[0]);r.color_ramp.elements[1].position=.78;r.color_ramp.elements[1].color=col(c)
  link(noise.outputs[0],r.inputs[0]);link(r.outputs[0],p.inputs['Base Color'])
  bump=n.new('ShaderNodeBump');bump.inputs['Strength'].default_value=.22;bump.inputs['Distance'].default_value=.0007
  link(noise.outputs[0],bump.inputs['Height']);link(bump.outputs[0],p.inputs['Normal'])
 return m
def V(p):return Vector(p)*.01
def obj(name,me,xyz,m=None):
 o=b.data.objects.new(name,me);s.collection.objects.link(o);o.location=V(xyz)
 if m:me.materials.append(m)
 return o
def mesh(name,pos,verts,faces,m):
 me=b.data.meshes.new(name);me.from_pydata([V(v) for v in verts],[],faces);me.update()
 return obj(name,me,pos,m)
def bevel(o,d):
 if d:
  mod=o.modifiers.new('Soft machined edges','BEVEL');mod.width=d*.01;mod.segments=3;mod.harden_normals=True
 return o
def box(p,d,m,e=0,rot=(0,0,0),name='Detail'):
 x,y,z=[a*.5 for a in d];o=mesh(name,p,[(-x,-y,-z),(x,-y,-z),(x,y,-z),(-x,y,-z),(-x,-y,z),(x,-y,z),(x,y,z),(-x,y,z)],[(0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)],m)
 o.rotation_euler=[radians(v) for v in rot]
 return bevel(o,e)
def cyl(p,r,h,m,rot=(0,0,0),e=0,n=32,r2=None):
 if r2 is None:r2=r
 vs=[(rad*cos(i*2*pi/n),rad*sin(i*2*pi/n),z) for z,rad in [(-h/2,r),(h/2,r2)] for i in range(n)]
 fs=[(i,(i+1)%n,(i+1)%n+n,i+n) for i in range(n)]+[tuple(reversed(range(n))),tuple(range(n,n*2))]
 o=mesh('Turned',p,vs,fs,m);o.rotation_euler=[radians(a) for a in rot]
 for f in list(o.data.polygons)[:n]:f.use_smooth=True
 return bevel(o,e)
def line(a,z,r,m,n=16):
 a,z=Vector(a),Vector(z);d=z-a;o=cyl((a+z)*.5,r,d.length,m,n=n)
 o.rotation_euler=d.to_track_quat('Z','Y').to_euler();return o
def cable(points,r,m,cyclic=False):
 c=b.data.curves.new('Spline','CURVE');c.dimensions='3D';c.bevel_depth=r*.01;c.bevel_resolution=3;c.resolution_u=12
 sp=c.splines.new('BEZIER');sp.bezier_points.add(len(points)-1);sp.use_cyclic_u=cyclic
 for pt,p in zip(sp.bezier_points,points):
  pt.co=V(p);pt.handle_left_type='AUTO';pt.handle_right_type='AUTO'
 return obj('Contour',c,(0,0,0),m)
def text(p,st,size,m,rot=(90,0,0)):
 c=b.data.curves.new('Letters','FONT');c.body=st;c.size=size*.01;c.align_x='CENTER';c.align_y='CENTER';c.extrude=.00015
 o=obj(st,c,p,m);o.rotation_euler=[radians(v) for v in rot];return o
def area(p,target,power,size,color,sy=0):
 l=b.data.lights.new('Softbox','AREA');l.energy=power;l.color=color;l.shape='RECTANGLE';l.size=size*.01;l.size_y=(sy or size)*.01
 o=obj('Light',l,p);o.rotation_euler=(V(target)-V(p)).to_track_quat('-Z','Y').to_euler();return o
oak=material('Oiled oak','e4b17a',.46,0,('86512b',(2,110,96)))
end=material('End grain','d9a877',.53,0,('99633a',(78,90,3)))
ply=material('Baltic birch','f3d09a',.5,0,('c6935e',(4,115,118)))
walnut=material('Walnut','a26234',.38,0,('472113',(6,115,52)))
wall=material('Warm plaster','f0e5cc',.85,0,('ded1bf',(71,71,71)))
cream=material('Canvas','f7f1de');tile=material('Stone','b7a18b',.67,0,('887467',(15,15,15)))
jade=material('Sage green','3f6159');jade2=material('Dark sage','294039')
ink=material('Graphite ABS','1a2023',.36);black=material('Rubber','0c1013',.72)
iron=material('Enamel','30383c',.32,.42);silver=material('Brushed aluminium','a8b5ba',.33,.73)
chrome=material('Steel','dae1e4',.24,.86);gold=material('Brass','db9b53',.32,.65)
orange=material('Safety orange','ec6919',.31);red=material('Red','c13013',.33)
blue=material('Blue','24669b');yellow=material('Ochre','efac25');paper=material('Paper','f4f1dd')
green=material('On','4df4bd',.2,0,None,2);dark=material('LCD','102529',.2,0,None,.18)
light=material('Lamp','ffe6b7',.25,0,None,5)
leafM=[material('Leaf',c,.42) for c in ('64823b','365c30','5b863f','27432a')]
def plant(x,y,z,h):
 cyl((x,y,z+.16*h),h*.127,h*.32,material('Terracotta','bc6741'),e=.3,r2=h*.17)
 cyl((x,y,z+.32*h),h*.17,1.8,walnut,e=.23)
 for i in range(22):
  angle=i*2.4;r=h*R(.22,.54);a=cos(angle)*r;d=sin(angle)*r;H=R(.23,.78)*h;w=R(.055,.15)*h
  vs=[];fs=[]
  for j in range(10):
   t=j/9;u=w*sin(t*pi)**.8
   for sign in [-1,0,1]:
    vs.append((a*t+sign*u*sin(angle),d*t-sign*u*cos(angle),H*(t+.37*sin(pi*t))-.24*h*t**4+abs(sign)*u*.33))
   if j:
    for k in [0,1]:
     q=j*3+k;fs.append((q-3,q-2,q+1,q))
  mesh('Leaf',(x,y,z+.3*h),vs,fs,random.choice(leafM))
# Tiled home workshop. Sash window and slatted shade on the left.
box((0,0,-4),(690,700,7),iron)
for i in range(-5,6):
 for j in range(-5,5):box((i*55,j*55,-.65),(54.78,54.78,1.3),tile,.09)
box((0,188,145),(610,10,290),wall);box((0,181.5,6),(580,3,12),cream,.22)
box((274,0,145),(10,385,290),wall);box((0,-307,140),(600,8,280),wall)
for p,d in [((-224,0,42),(12,600,84)),((-224,0,264),(12,600,55)),((-224,-176,160),(12,216,152)),((-224,161,160),(12,120,152))]:box(p,d,wall)
for z in [84,234]:box((-217,16,z),(15,180,6),cream,.36)
for y in [-68,16,100]:box((-218,y,159),(9,6,151),cream,.45)
for k in range(20):box((-212,16,230-5*k),(5.0,170,.52),ply,.1,(0,25,0))
for y in [-49,79]:line((-210,y,131),(-210,y,236),.16,cream)
for i in range(5): plant(-210,R(-52,85),87,R(19,53))
# cabinets, panels, bar handles
for x in [-171,-111,-51,9,69,129]:
 box((x,153,45),(59.7,55,84),jade2,.4)
 for z,h in [(22,30),(53,30),(77,16)]:
  box((x,124,z),(59,3,h-.5),jade,.35);box((x,122.45,z),(52,.5,h-7),jade2,.3)
  box((x,122.08,z),(51,.3,h-8),jade,.15)
  for dx in [-7,7]:line((x+dx,122,z+4),(x+dx,118,z+4),.46,gold)
  line((x-9,118,z+4),(x+9,118,z+4),.61,gold)
box((-21,150,89),(366,63,5),oak,.62)
# pegboard and tools
cork=material('Hardboard','bc8956',.75,0,('97653c',(95,90,100)))
box((15,181,154),(168,3,99),walnut,.6);box((15,179,154),(164,1.7,95),cork,.22)
vs=[];fs=[]
for i in range(46):
 for j in range(26):
  x=-64+i*3.5;z=110+j*3.5;q=len(vs)
  vs.extend([(x+.29*sin(a*pi/4),178.1,z+.29*cos(a*pi/4)) for a in range(8)])
  fs.append(tuple(range(q,q+8)))
mesh('Pegboard holes',(0,0,0),vs,fs,ink)
for i in range(7):
 x=-54+i*5;z=157
 cyl((x,172,z),1.5,11,orange if i%3 else ink,e=.35);cyl((x,172,144),.32,16,chrome);cyl((x,172,153),1.62,1.6,ink)
box((-39,173,151),(39,8,2),walnut,.4)
for i in range(3):
 x=-10+17*i
 box((x,173,154),(2.7,3,34),end,.85,(0,-6,0));box((x-1.7,173,171),(12,5,5),iron,.65);box((x-6,173,171),(4,6,6),silver,.3)
for x in [47,67,83]:
 box((x,175,155),(1.4,1.6,57),silver,.3)
 for z in [178,146]:
  box((x-3,174,z),(9,3,3),ink,.6);box((x-6,174,z+2),(3,3,1.8),orange,.4)
 cyl((x-6,174,139),1.9,11,red,e=.48)
box((9,169,209),(194,26,4),oak,.4)
for x in [-52,5,66]:
 box((x,169,216),(37,24,11),iron,1);box((x,169,221),(37.4,24.3,2),orange,.4)
 for dx in [-11,11]:box((x+dx,156.5,219),(3,1,4),silver,.3)
# home details
plant(-149,146,92,83);plant(-75,168,211,43)
for x in range(6):
 box((-117+x*5,161,105),(4.6,23,26+R(-3,3)),random.choice([red,cream,iron,blue,jade]),.24)
 box((-117+x*5,149.3,111),(3.4,.1,.8),gold)
for i in range(5):
 x=-20+i*10
 cyl((x,155,100),3.8,17,random.choice([orange,cream,iron,blue]),e=.3);cyl((x,155,109),3.6,3,ink,e=.2)
 cyl((x,155,102),3.87,7,cream)
for i in range(4):box((57+R(-4,4),150,93+3*i),(47,22,2.92),ply,.2,(0,0,R(-7,7)))
# lamp with hinged arms
cyl((-74,138,93),10,2,iron,e=.4)
for a,z in [((-74,138,93),(-88,143,128)),((-88,143,128),(-59,135,151))]:
 line(a,z,1,iron);line((a[0]+3,*a[1:]),(z[0]+3,*z[1:]),.5,iron);cyl(z,3,5,gold,(90,0,0))
cyl((-54,135,146),10,13,jade,(0,-32,0),.5,48,4)
cyl((-50,135,140),8.8,1,light,(0,-32,0))
area((-51,135,137),(-32,132,92),22,18,(1,.61,.25))
# wall clock
cyl((-118,179,171),18,4,walnut,(90,0,0),.6,64);cyl((-118,176,171),16.4,2,cream,(90,0,0))
for i in range(12):
 a=i*pi/6;box((-118+14*sin(a),174.7,171+14*cos(a)),(.5,.6,1.7),ink,.08,(0,i*30,0))
line((-118,174,171),(-126,174,176),.56,ink);line((-118,174,171),(-112,174,183),.42,ink)
# stool
cyl((-101,47,54),18,5,oak,e=1)
for i in range(4):
 a=i*pi/2+.3;line((-101+18*cos(a),47+18*sin(a),1),(-101+11*cos(a),47+11*sin(a),53),1.6,iron)
# warm side daylight
area((-202,2,174),(0,0,80),370,145,(.84,.93,1),125)
area((65,-150,235),(0,0,90),95,180,(1,.85,.72))
area((53,114,203),(0,0,103),58,100,(1,.76,.6))
l=b.data.lights.new('Sunlight','SUN');l.energy=2.6;l.color=(1,.82,.61);l.angle=.061
sun=obj('Sunlight',l,(-240,-80,252));sun.rotation_euler=Vector((1,.34,-.71)).to_track_quat('-Z','Y').to_euler()
# router and table
for x in [-62,62]:
 for y in [-48,48]:
  box((x,y,40),(8,8,80),end,.6)
  box((x,y,3),(8.45,8.45,6),ink,.45)
  cyl((x,y-4.1,72),1,.4,iron,(90,0,0),.08,6)
 box((x,0,20),(6,94,8),oak,.3)
 box((x,0,73),(6,94,10),oak,.3)
for y in [-48,48]:
 box((0,y,73),(117,6,11),oak,.42);box((0,y,20),(117,6,6),oak,.35)
box((0,0,24),(118,93,3),ply,.26)
for x in [-34,23]:
 box((x,-6,34),(45,61,16),iron,1);box((x,-6,43),(46,62,3),ink,.7)
 for dx in [-16,16]:box((x+dx,-37,40),(4,1,7),orange,.25)
 box((x,-38,37),(15,2,3),black,.65)
box((0,0,81),(141,111,5),oak,.7)
# pattern border at 83.54 cm
check=material('Printed checker','eee9d9')
t=check.node_tree;co=t.nodes.new('ShaderNodeTexCoord');tex=t.nodes.new('ShaderNodeTexChecker')
tex.inputs['Scale'].default_value=1/.025;tex.inputs[1].default_value=col('ece9dd');tex.inputs[2].default_value=col('172125')
t.links.new(co.outputs['Object'],tex.inputs[0]);t.links.new(tex.outputs[0],t.nodes['Principled BSDF'].inputs[0])
box((0,0,83.52),(139.7,109.7,.05),check)
box((0,0,84.9),(120,90,2.7),black,.16)
for x in [-57,57]:
 box((x,0,89),(6,89.6,10),iron,.25)
 for dx in [-2,2]:
  box((x+dx,0,94.12),(.52,89,.3),black)
 box((x,0,94.5),(1.95,89,1.35),silver,.16)
 for y in range(-42,45,6):cyl((x,y,95.18),.32,.09,ink,n=10)
 box((x,-45,90),(6.4,1.1,9.5),ink,.27)
 for xx in [-2,2]:
  for zz in [-3,3]:cyl((x+xx,-45.6,90+zz),.43,.28,chrome,(90,0,0),.05,8)
for y in [-42,42]:
 box((0,y,88),(108,6,7),iron,.18)
 for z in [86.8,89.5]:
  box((0,y-3, z),(107,.15,.38),black)
for j in range(17):
 x=j*6.25-50
 box((x,0,88.5),(6.03,77.6,4.8),silver,.1)
 for dx in [-2.54,2.54]:
  box((x+dx,0,90.93),(.2,77,.1),ink)
 for y in [-36,36]:
  cyl((x,y,90.95),.55,.12,iron,n=16)
  cyl((x,y,91.02),.25,.12,black,n=6)
box((0,0,91.82),(90,64,1.9),ply,.17)
box((1,0,93.67),(62,41,1.8),oak,.16,(0,0,-1))
for x in [-40,40]:
 for y in [-24,24]:
  box((x,y,93.65),(5,10,1.8),iron,.36,(0,0,15 if y>0 else -15))
  cyl((x,y,95.2),1.22,1.4,chrome,e=.12,n=6);cyl((x,y,96),.56,.46,ink,n=12)
groove=material('Router groove','754b2e',.67)
for r in [12.8,14.5,15.1]:
 cable([(1+r*cos(i*pi/24),r*sin(i*pi/24),94.56) for i in range(48)],.118,groove,True)
for j in range(8):
 a=j*pi/4
 cable([(1+cos(a)*(6+5*cos(i*pi/14))-sin(a)*1.92*sin(i*pi/14),sin(a)*(6+5*cos(i*pi/14))+cos(a)*1.92*sin(i*pi/14),94.56) for i in range(28)],.14,groove,True)
for i in range(185):
 x=R(-27,29);y=R(-19,17)
 if abs(x)>18 and random.random()>.28:continue
 box((x,y,94.65),(R(.07,.52),R(.03,.13),.08),random.choice([ply,walnut,cream]),0,(0,0,R(0,180)))
# gantry, spindle, wire chain
for x in [-56,56]:
 box((x,21,97),(8,18,5),ink,.48)
 box((x,21,108),(3,14,24),iron,.68);box((x,21,118),(5,14,7),orange,.5)
 for z in [99,115,120]:
  for y in [17,25]:cyl((x+math.copysign(2.6,x),y,z),.76,.7,silver,(0,90,0),.08,6)
box((0,21,115),(111,8,13),silver,.24)
for z in [110,120]:
 box((0,16.5,z),(108,1.64,1.68),chrome,.2)
 for x in range(-52,54,6):cyl((x,15.62,z),.29,.2,ink,(90,0,0),n=10)
for z in [112,114,116,118]:box((0,16.9,z),(109,.3,.4),iron,.02)
for y in [19,23]:box((0,y,121.6),(109,.53,.2),ink)
for i in range(39):
 x=-53+i*1.82;z=124+3*(1+math.tanh((i-31)/2))
 box((x,24,z),(1.74,4.2,3),ink,.14)
 cyl((x,21.81,z),.43,.24,iron,(90,0,0),n=10)
box((17,14.3,115),(16,4,19),iron,.55)
box((17,12.25,115),(13,.56,16),silver,.3)
for z in [110,117]:
 box((17,8,z),(11,10,3),orange,.82)
 for x in [12.8,21.2]:cyl((x,2.9,z),.65,.6,iron,(90,0,0),.13,6)
cyl((17,6.8,114),3.68,21,chrome,e=.26,n=64)
cyl((17,6.8,123.5),3.79,4.2,ink,e=.25,n=64)
cyl((17,6.8,119.9),3.75,3.5,orange,e=.13,n=64)
cyl((17,6.8,102.5),3,2.6,iron,r2=3.7)
cyl((17,6.8,100),1.65,3.1,ink,e=.19,n=8);cyl((17,6.8,96.97),.34,3.15,chrome)
for x in [-1,1]:
 cable([(17+x,6.8,125),(17+x*2,8,131),(19+x*2,16,134),(16+x,24,130)],.63,black)
for i in range(8):
 a=i*pi/4;cyl((17+cos(a)*2.6,6.8+sin(a)*2.6,125.67),.42,.25,iron)
# dust hose exiting the back
cable([(22,7,101),(25,8,114),(28,13,132),(37,24,139),(51,46,130),(58,74,78),(53,89,46)],2.45,iron)
cable([(22,7,101),(23,6,105),(25,8,113)],2.62,orange)
# controls
box((-30,-52,72),(30,10,14),iron,1)
box((-34,-57.3,72),(17,.6,9.2),black,.35)
box((-34,-57.67,72),(15,.3,7.3),dark,.18)
text((-34,-57.88,73),'X  018.4   Y  067.0',1.25,green)
text((-34,-57.88,70.4),'IDLE',1.85,green)
cyl((-21,-57,72),4,1.6,yellow,(90,0,0),.34);cyl((-21,-59,72),2.7,3.4,red,(90,0,0),.5)
text((0,-45.3,88),'W O R K S H O P    /    1 2 0 0',1.75,cream)
# Pencil at front edge, not on pattern
line((-32,-34,93.2),(-15,-30,93.2),.43,yellow,6)
line((-32,-34,93.2),(-33,-34.24,93.2),.42,red)
line((-15,-30,93.2),(-13.7,-29.7,93.2),.23,end)
line((-13.7,-29.7,93.2),(-13.3,-29.6,93.2),.11,black)
def cam(p,at,f,name):
 c=b.data.cameras.new(name);c.lens=f;c.clip_end=25
 o=obj(name,c,p);o.rotation_euler=(V(at)-V(p)).to_track_quat('-Z','Y').to_euler()
 return o
side=cam((147,-206,181),(0,0,98),43,'Workshop')
top=cam((0,0,289),(0,0,80),28.8,'Ceiling')
top.rotation_euler=(0,0,0)
def renderpil(cam,w,h,samples,name):
 s.camera=cam;s.render.resolution_percentage=100;s.render.resolution_x=w;s.render.resolution_y=h
 s.cycles.samples=samples;s.render.filepath=os.path.abspath(name+'.png')
 b.ops.render.render(write_still=True)
s.camera=side
b.ops.wm.save_as_mainfile(filepath=os.path.abspath('Workshop.blend'))
renderpil(side,960,720,6,'look')
renderpil(top,768,432,6,'over')
