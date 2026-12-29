import av,json,sys
from fractions import Fraction
from pathlib import Path
from PIL import Image
parts=json.loads(Path('storyboard.json').read_text(encoding='utf8'))
def frames(i):
 n=48 if isinstance(parts[i],str) else parts[i]['frames']
 with av.open(f'{i}.mp4') as src:
  it=src.decode(video=0)
  if i and isinstance(parts[i],dict):next(it)
  for _ in range(n):yield next(it)
if len(sys.argv)>1:
 i=int(sys.argv[1])
 for f in frames(i):pass
 f.to_image().save(f'{i}.png')
 sys.exit()
import numpy as np
speech=Path('speech-ready.json')
def track():
 for line in json.loads(speech.read_text(encoding='utf8')):
  with av.open(f"voice-{line['start']}.wav") as src:
   rs=av.AudioResampler(format='fltp',layout='mono',rate=48000)
   chunks=[a.to_ndarray()[0] for f in src.decode(audio=0) for a in rs.resample(f)]
   chunks.extend(a.to_ndarray()[0] for a in rs.resample(None))
   samples=np.concatenate(chunks)
   peak=np.max(np.abs(samples))
   if peak<0.0001:raise ValueError('silent speech')
   samples*=min(.85/peak,8)
   offset=line['start']*2000+min(6000,max(0,(line['frames']*2000-len(samples))//2))
   yield offset,samples
count=0
with av.open('joining.mp4','w') as out:
 v=out.add_stream('libx264',rate=24)
 v.pix_fmt='yuv420p'
 if speech.exists():
  audio=out.add_stream('aac',rate=48000)
  audio.layout='mono'
  audio.bit_rate=96000
  cues=list(track())
 for i in range(len(parts)):
  for j,f in enumerate(frames(i)):
   if not count:v.width,v.height=f.width,f.height
   if i==0 and j==0 and Path('reference.png').exists():
    with Image.open('reference.png') as ref:f=av.VideoFrame.from_image(ref.convert('RGB'))
   if i and j<4 and isinstance(parts[i],dict):
    f=av.VideoFrame.from_image(Image.blend(last,f.to_image(),(j+1)/5))
   f.pts=count
   f.time_base=Fraction(1,24)
   f.pict_type=0
   out.mux(v.encode(f))
   count+=1
  last=f.to_image()
  if speech.exists():
   start=count-parts[i]['frames']
   left,right=start*2000,count*2000
   buf=np.zeros((1,right-left),dtype='float32')
   for at,x in cues:
    a,b=max(left,at),min(right,at+len(x))
    if a<b:buf[0,a-left:b-left]=x[a-at:b-at]
   af=av.AudioFrame.from_ndarray(buf,format='fltp',layout='mono')
   af.sample_rate=48000
   af.time_base=Fraction(1,48000)
   af.pts=left
   out.mux(audio.encode(af))
 out.mux(v.encode())
 if speech.exists():out.mux(audio.encode())
with av.open('joining.mp4') as src:assert sum(1 for f in src.decode(video=0))==count
if speech.exists():
 with av.open('joining.mp4') as src:
  assert abs(sum(f.samples for f in src.decode(audio=0))-count*2000)<=1024
Path('joining.mp4').replace('final.mp4')
