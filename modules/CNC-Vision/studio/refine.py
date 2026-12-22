exec(open('workshop.py').read().split("b.ops.wm.save_as_mainfile")[0])
s.view_settings.exposure=-.95
s.cycles.max_bounces=3;s.cycles.diffuse_bounces=1
s.cycles.use_adaptive_sampling=False
s.world.node_tree.nodes['Background'].inputs[1].default_value=.27
box((0,0,306),(560,610,10),wall)
# Bright window glazing with emissive sky
glass=material("Distant light","def0fa",.8,0,None,4.2)
o=box((-250,22,152),(5,247,211),glass);o.visible_shadow=False
for i in range(10):plant(-240,R(-35,80),57,R(50,110))
for x in [-26,26]:
 line((x,-33,93.01),(x,-32,93.0),.12,walnut)
# spiral reinforcement of extraction hose
pts=[Vector(a) for a in [(22,7,101),(25,8,114),(28,13,132),(37,24,139),(51,46,130),(58,74,78),(53,89,46)]]
def cat(t):
 i=min(int(t),len(pts)-2);a,b,c,d=pts[max(0,i-1)],pts[i],pts[i+1],pts[min(i+2,len(pts)-1)];v=t-i
 return (b*2+(-a+c)*v+(a*2-b*5+c*4-d)*v*v+(-a+3*b-3*c+d)*v**3)*.5
for o in s.objects:
 if o.type=='CURVE' and abs(o.data.bevel_depth-.0245)<.00001:o.hide_render=True
arr=[cat(i/40) for i in range(241)]
def poly(points,r,m):
 c=b.data.curves.new('Duct','CURVE');c.dimensions='3D';c.bevel_depth=r*.01;c.bevel_resolution=2
 sp=c.splines.new('POLY');sp.points.add(len(points)-1)
 for p,pt in zip(points,sp.points):pt.co=(*V(p),1)
 return obj('Dust duct',c,(0,0,0),m)
poly(arr,2.4,iron)
ring=[];u=Vector((1,0,0))
for i in range(1801):
 t=i/300;p=cat(t);v=(cat(t+.001)-cat(t-.001)).normalized();q=v.cross(u).normalized();u=q.cross(v).normalized()
 ring.append(p+(u*cos(i*.44)+q*sin(i*.44))*2.39)
poly(ring,.18,ink)
s.render.use_persistent_data=True
s.camera=side
b.ops.wm.save_as_mainfile(filepath=os.path.abspath('Workshop-final.blend'))
renderpil(side,1152,864,64,'main')
renderpil(top,768,432,52,'overhead')
