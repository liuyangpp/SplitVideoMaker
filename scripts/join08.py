import av,json,sys
from fractions import Fraction
from pathlib import Path
from PIL import Image
parts=json.loads(Path('storyboard.json').read_text(encoding='utf8'))
def frames(i):
 n=48 if isinstance(parts[i],str) else parts[i]['frames']
 with av.open(f'{i}.mp4') as src:
  if src.streams.video[0].average_rate!=24:raise ValueError('需要 24 fps 工作流')
  it=src.decode(video=0)
  if i and isinstance(parts[i],dict):next(it)
  for _ in range(n):yield next(it)
import numpy as np
def track(i,n):
 # Match the exact video trim, including the repeated boundary frame.
 with av.open(f'{i}.mp4') as src:
  if not src.streams.audio:raise ValueError(f'第{i+1}段缺少工作流原声音轨')
  rs=av.AudioResampler(format='fltp',layout='stereo',rate=48000)
  chunks=[a.to_ndarray() for f in src.decode(audio=0) for a in rs.resample(f)]
  chunks.extend(a.to_ndarray() for a in rs.resample(None))
  if not chunks:raise ValueError('音轨为空')
  start=2000 if i else 0
  buf=np.concatenate(chunks,axis=1)[:,start:start+n*2000].copy()
  if buf.shape[1]<n*2000-2048 or not np.isfinite(buf).all():raise ValueError('音轨过短或异常')
  if buf.size==0 or np.max(np.abs(buf))<1e-5:raise ValueError('分段原声音轨静音')
  # Five millisecond edge fades suppress splice clicks without moving speech.
  fade=np.linspace(0,1,min(240,buf.shape[1]//2),dtype=np.float32)
  buf[:,:len(fade)]*=fade
  buf[:,-len(fade):]*=fade[::-1]
  return np.pad(buf,((0,0),(0,n*2000-buf.shape[1])))
if len(sys.argv)>1:
 i=int(sys.argv[1])
 for f in frames(i):pass
 track(i,parts[i]['frames'])
 f.to_image().save(f'{i}.png')
 sys.exit()
count=0
with av.open('joining.mp4','w',options={'movflags':'+faststart'}) as out:
 v=out.add_stream('libx264',rate=24)
 v.pix_fmt='yuv420p'
 audio=out.add_stream('aac',rate=48000)
 audio.layout='stereo'
 audio.disposition=1
 audio.bit_rate=160000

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
  n=parts[i]['frames']
  af=av.AudioFrame.from_ndarray(track(i,n),format='fltp',layout='stereo')
  af.sample_rate=48000
  af.time_base=Fraction(1,48000)
  af.pts=(count-n)*2000
  out.mux(audio.encode(af))
 out.mux(v.encode())
 out.mux(audio.encode())
with av.open('joining.mp4') as src:
 if count!=sum(part['frames'] for part in parts) or abs(src.duration-count*1e6/24)>2500:
  raise ValueError('成片时长与分镜不一致')
 if sum(1 for f in src.decode(video=0))!=count:raise ValueError('帧数异常')
with av.open('joining.mp4') as src:
 size=0
 peak=0
 for f in src.decode(audio=0):
  size+=f.samples
  peak=max(peak,float(np.max(np.abs(f.to_ndarray()))))
 if abs(size-count*2000)>1024 or peak<1e-5:raise ValueError('Invalid or silent native track')
Path('joining.mp4').replace('final.mp4')
