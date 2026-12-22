import numpy as np, ctypes as ct,sys,os,json,subprocess,math
from PIL import Image, ImageFont, ImageDraw
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from detector import Detector,validate,W,H,region
from lab import box
from monitor import write_reference,fingerprint
render=ct.CDLL('./motion.so').animate
render.argtypes=[ct.c_int,ct.c_float]+[ct.c_void_p]*4
render.restype=None
def load(path):
 return np.ascontiguousarray(np.array(Image.open(path).convert('RGB')))
side=load('room.png')
top=load('table.png')
a=np.empty_like(top);b=np.empty_like(side)
def frame(k,t):
 render(k,t,top.ctypes.data,side.ctypes.data,a.ctypes.data,b.ctypes.data)
def luma(im):
 return np.asarray(Image.fromarray(im).convert('L'))
if 'preview' in sys.argv:
 for k in range(5):
  frame(k,.5)
  Image.fromarray(b).save('side%d.png'%k)
  Image.fromarray(a).save('top%d.png'%k)
 sys.exit()
# Only the physically visible checker strips. These polygons fit this render only.
polys=[box(181,359,405,19),box(574,174,17,180),box(177,173,17,180),
       box(181,53,359,18),box(177,77,16,35),box(574,77,17,34)]
ref=luma(top)
m=validate(ref,polys)
d=Detector(ref,m)
N=78
def run():
 data=[]
 for k in range(5):
  seq=[]
  for i in range(N):
   frame(k,i/(N-1))
   f=luma(a)
   h=d.scan(f)
   seq.append(h)
  data.append(seq)
 print([next(((j,t%W,t//W) for j,t in enumerate(s) if t>=0),None) for s in data])
 Path('traces.json').write_text(json.dumps(data))
if 'scan' in sys.argv:
 run()
 sys.exit()
from functools import lru_cache
@lru_cache(None)
def F(size,bold=False):
 return ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans'+('-Bold' if bold else '')+'.ttf',size)
names=['Reaching for a pencil','Carrying a board past the edge','An offcut lands on the strip','Reaching for the clamp','Two people reach in']
notes=[['The sleeve crosses the front strip','as the hand reaches toward the pencil.'],['The board passes outside the strip.','The pattern stays visible.'],['False alarm. The wood hides the','pattern just as a hand would.'],['The bare forearm crosses the','right side of the table.'],['The first crossing sets the latch.','The detector does not count hands.']]
def panel(k,i,first):
 im=Image.new('RGB',(1728,972),'#10191e');g=ImageDraw.Draw(im)
 def label(x,y,s,sz,c='#f3f1e8',bold=False,anc='lm'):
  g.text((x,y),s,font=F(sz,bold),fill=c,anchor=anc)
 gold='#ffcf86';green='#80dfc8';muted='#adbdc4';coral='#ff9070'
 label(32,46,'0'+str(k+1)+'    /    05',21,green,True)
 label(208,45,names[k],35,bold=True)
 label(1696,46,'HOME WORKSHOP    /    3D SIMULATION',20,gold,True,'rm')
 for j in range(5):
  x=round(1728*j/5);q=round(1728*(j+1)/5)-4
  g.rectangle((x,97,q,104),fill='#32434a')
  if j<=k:g.rectangle((x,97,q if j<k else x+int((q-x)*(i+1)/N),104),fill=green)
 im.paste(Image.fromarray(b),(0,108))
 im.paste(Image.fromarray(a[:,128:640]).resize((576,486),Image.Resampling.BILINEAR),(1152,108))
 g.rounded_rectangle((23,133,252,176),5,fill='#152022')
 label(40,154,'01   ROOM VIEW',20,bold=True)
 g.rounded_rectangle((1174,133,1474,176),5,fill='#152022')
 label(1192,154,'02   CEILING CAMERA',20,bold=True)
 on=first is not None and i>=first[0]
 if on:
  x,y=1152+(first[1]+8-128)*1.125,108+(first[2]+4)*1.125
  g.ellipse((x-23,y-23,x+23,y+23),outline='#381d13',width=7)
  g.ellipse((x-22,y-22,x+22,y+22),outline=gold if k==2 else coral,width=4)
 label(1190,640,'VISION OUTPUT',18,muted,True)
 label(1692,640,'FRAME  %03d'%i,18,muted,True,'rm')
 color=gold if k==2 and on else coral if on else green
 label(1190,697,'Stop request latched' if on else ('No trip' if i>52 else 'Monitoring'),34,color,True)
 for row,st in enumerate(notes[k]):
  label(1190,762+row*33,st,23)
 g.line((1190,863,1690,863),fill='#395057',width=2)
 label(1190,902,'120 × 90 cm    /    Spindle stationary',20,muted)
 label(1190,940,'No machine connected',20,gold,True)
 return im
traces=json.loads(Path('traces.json').read_text())
outdir=Path('rendered-replay')
outdir.mkdir(exist_ok=True)
if 'still' in sys.argv:
 frame(0,.45);panel(0,35,(22,272,368)).save('preview.png');sys.exit()
p=subprocess.Popen(['ffmpeg','-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-r','30','-s','1728x972','-i','-','-c:v','libx264','-crf','16','-preset','veryfast','-threads','4','-pix_fmt','yuv420p','-movflags','+faststart','Home-Workshop-Tests.mp4'],stdin=subprocess.PIPE)
for k in range(5):
 first=None
 seq=[]
 for i in range(N):
  frame(k,i/(N-1));f=luma(a);hit=d.scan(f)
  if hit!=traces[k][i]:raise RuntimeError('trace mismatch')
  seq.append(f-ref)
  if hit>=0 and first is None:first=(i,hit%W,hit//W)
  im=panel(k,i,first)
  p.stdin.write(im.tobytes())
 np.savez_compressed(outdir/f'case{k+1}.npz',delta=np.array(seq))
 print(names[k],first,flush=True)
p.stdin.close()
np.savez_compressed(outdir/'scene.npz',ref=ref,trace=np.array(traces,dtype=np.int32))
(outdir/'scene.json').write_text(json.dumps(dict(names=names,polygons=polys),indent=2))
sys.exit(p.wait())
