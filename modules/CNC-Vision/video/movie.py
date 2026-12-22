"""Synthesize the two camera views and render detector traces. Run from project root."""
from pathlib import Path
import ctypes as ct
import sys, json
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import subprocess
sys.path.insert(0,'.')
from detector import Detector, SIZE, W
from lab import scene
render=ct.CDLL('./video/scene.so').render
render.argtypes=[ct.c_int,ct.c_int,ct.c_float,ct.c_void_p,ct.c_void_p]
render.restype=None
top=np.empty((*SIZE,3),np.uint8)
angle=np.empty((576,768,3),np.uint8)
frame=np.empty(SIZE,np.uint8)
def drawscene(k,t,side=0):
    render(side,k,t,(angle if side else top).ctypes.data,frame.ctypes.data)
def traces(k):
    drawscene(k,0)
    ref=frame.copy()
    _,mask=scene()
    mask[62:70,180:588]=0
    mask[362:370,180:588]=0
    if k==6:
        mask[161:271,:210]=0
    ds=[Detector(ref,mask,v) for v in (False,True)]
    times=[None,None]
    for i in range(240):
        drawscene(k,i/240)
        for j,d in enumerate(ds):
            idx=d.scan(frame)
            if idx>=0 and times[j] is None:
                times[j]=[i,idx%W,idx//W]
    return times
if __name__=='__main__' and 'scan' in sys.argv:
    table=[]
    for k in range(8):
        times=traces(k)
        print(k,times,flush=True)
        table.append(times)
    Path('video/traces.json').write_text(json.dumps(table))

from functools import lru_cache
@lru_cache(None)
def font(s,bold=False):
    return ImageFont.truetype('DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf',s)
bg='#0b131e'
white='#f0f5f9'
muted='#a9bccd'
teal='#65ebcf'
red='#ff815f'
gold='#ffcc7c'
names=['Left-side reach','Front reach','Dark glove from the right','Moving gantry','Two simultaneous reaches','Passing shadow','Reach under a cover','Image blackout']
notes=['The glove covers the left strip.','The orange glove crosses the front strip.','The dark glove interrupts the pattern.','The carriage stays inside the marked perimeter.','Either visible crossing can trigger the latch.','The checker pattern remains visible.','The cover hides the strip. The camera misses the reach.','A lost pattern also triggers a request.']
def movieframe(k,i,data):
    drawscene(k,i/240)
    drawscene(k,i/240,1)
    # Assemble the generated camera buffers and vector instrument panel.
    img=Image.new('RGB',(1536,864),bg)
    g=ImageDraw.Draw(img)
    def txt(x,y,t,s=22,color=white,b=False,anc='lm'):
        g.text((x,y),t,font=font(s,b),fill=color,anchor=anc)
    txt(32,34,'CNC WATCH    /    DUAL VIEW',18,teal,True)
    txt(1504,34,'SYNTHETIC TESTS    •    NO CNC CONNECTED',17,gold,True,'rm')
    txt(30,85,f'{k+1:02}   {names[k]}',37,white,True)
    for j in range(8):
        x=944+j*71
        g.rounded_rectangle((x,79,x+62,86),3,fill=teal if j<k else '#2c4050')
        if j==k:g.rounded_rectangle((x,79,x+int(62*i/238),86),3,fill=teal)
    for x,label in [(32,'01    OVERHEAD    /    DETECTOR INPUT'),(784,'02    ANGLED    /    REFERENCE VIEW')]:
        g.rectangle((x,130,x+719,177),fill='#1c2a3a')
        txt(x+16,154,label,17,muted,True)
    img.paste(Image.fromarray(top[:,96:-96]).resize((720,540),Image.Resampling.BILINEAR),(32,178))
    img.paste(Image.fromarray(angle).resize((720,540),Image.Resampling.BILINEAR),(784,178))
    raw,filtered=data[k]
    tripped=filtered and i>=filtered[0]
    if tripped:
        _,x,y=filtered
        x,y=32+(x+8-96)*1.25,178+(y+4)*1.25
        g.ellipse((x-24,y-24,x+24,y+24),outline=red,width=5)
        g.rectangle((32,178,751,717),outline=red,width=4)
    if k==6:
        g.rectangle((92,380,172,515),outline=gold,width=3)
        g.rectangle((77,341,221,373),fill=bg);txt(89,357,'BLIND SPOT',16,gold,True)
    if k==7 and i>=76:
        txt(392,448,'IMAGE LOST',25,muted,True,'mm')
    color=red if tripped else gold if k==6 else teal
    status='SIMULATED STOP LATCHED' if tripped else 'MISSED REACH' if k==6 and i>=72 else 'NO TRIP' if i>=136 else 'MONITORING'
    txt(32,761,status,26,color,True)
    txt(32,811,notes[k],21,white)
    txt(935,760,'BRIGHTNESS',16,muted,True)
    txt(1130,760,'PATTERN',16,muted,True)
    txt(1325,760,'TEST FRAME',16,muted,True)
    for x,h in [(935,raw),(1130,filtered)]:
        active=h and i>=h[0]
        txt(x,804,'Hit '+str(h[0]) if active else '—',25,red if active else muted,True)
    txt(1325,804,f'{i:03d} / 239',25,white,True)
    return img

if __name__=='__main__' and 'scan' not in sys.argv:
    data=json.loads(Path('video/traces.json').read_text())
    if 'still' in sys.argv:
        for i in [0,1,3,6]:
            movieframe(i,118,data).save(f'../preview{i}.png')
    else:
        pipe=subprocess.Popen(['ffmpeg','-loglevel','error','-y','-f','rawvideo','-s','1536x864','-pix_fmt','rgb24','-r','60','-i','-','-an','-c:v','libx264','-preset','veryfast','-crf','16','-threads','4','-pix_fmt','yuv420p','-movflags','+faststart','../CNC-Watch-Tests.mp4'],stdin=subprocess.PIPE)
        for k in range(8):
            for i in range(0,240,2):
                pipe.stdin.write(movieframe(k,i,data).tobytes())
            print('Rendered',k+1,flush=True)
        pipe.stdin.close()
        sys.exit(pipe.wait())
