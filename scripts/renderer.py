from pathlib import Path
import json,time,random,threading,uuid,subprocess,urllib.error,re,math,shutil
R=Path(__file__).resolve().parent

import os,sys
config=R.parent/'local.json'
settings=json.loads(config.read_text(encoding='utf-8-sig')) if config.exists() else {}
py=os.getenv('SPLIT_VIDEO_PYTHON') or settings.get('python') or sys.executable
from job_control import request_stop,check_stop,Stopped,cancel_prompt,release_if_idle
from shot_timing import timing, render_seconds
def save(d,name,data):
 (d/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def run(d,q,parts,api):
 def status(t):(d/'status.txt').write_text(t,encoding='utf8')
 try:
  check_stop(d)
  from voice08 import prepare
  status('正在合成中文台词')
  prepare(d,parts)
  argv=api('system_stats',None,8188)['system']['argv']
  inp,out=[Path(argv[argv.index('--'+k+'-directory')+1]) for k in ['input','output']]
  seed=random.randrange(10**9)
  source=d/'reference.png'
  if source.exists():
   import struct
   img_width,img_height=struct.unpack('>II',source.read_bytes()[16:24])

  for i,p in enumerate(parts):
   check_stop(d)
   status(f'第 {i+1}/{len(parts)} 段，编写分镜')
   s=p.get('prompt') or p.get('focus') or q
   if not s:raise ValueError('分镜为空')
   p['prompt']=s
   save(d,'storyboard.json',parts)
   check_stop(d)
   if any(api('queue',None,8188).values()):raise RuntimeError('ComfyUI 正忙')
   g=json.loads((R/'workflow.json').read_text(encoding='utf-8-sig'))
   if source.exists():
    g['131']['inputs'].update(width=img_width,height=img_height)
    del g['115']
   g['1']['inputs']['value']=('Seamless continuous motion from the input frame. Preserve subject identity and lighting. ' if i or source.exists() else '')+s+' No music, no text, no watermark.'
   g['129']['inputs']['noise_seed']=seed
   g['133']['inputs']['value']=render_seconds(p['frames'],i)
   tag=f'q08-{d.name}-{i}'
   g['92']['inputs']['filename_prefix']=tag
   ref=inp/(tag+'.png')
   use_ref=i>0 or source.exists()
   if use_ref:
    with ref.open('xb') as f:f.write((d/f'{i-1}.png' if i else source).read_bytes())
    g['905']=dict(class_type='LoadImage',inputs=dict(image=ref.name))
    g['131']['inputs']['first_frame']=['905',0]
   status(f'ComfyUI 渲染第 {i+1}/{len(parts)} 段')
   try:pid=api('prompt',{'prompt':g},8188)['prompt_id']
   except urllib.error.HTTPError as e:
    if use_ref:ref.unlink(missing_ok=True)
    raise ValueError(e.read().decode()[:290])
   save(d,f'{i}.json',dict(id=pid,graph=g))
   signalled=None
   for _ in range(1800):
    if (d/'stop.request').exists():
     if signalled!="queue_running":signalled=cancel_prompt(d,pid,i,api)
     queue=api('queue',None,8188)
     if not any(row[1]==pid for key in ('queue_running','queue_pending') for row in queue.get(key,[])):
      if use_ref:ref.unlink(missing_ok=True)
      raise Stopped()
     time.sleep(1)
     continue
    h=api('history/'+pid,None,8188).get(pid)
    if h:break
    time.sleep(2)
   if use_ref and h:ref.unlink(missing_ok=True)
   check_stop(d)
   if not h or h['status']['status_str']!='success':raise RuntimeError('检查 ComfyUI 任务 '+pid)
   x=next(x for a in h['outputs']['92'].values() if isinstance(a,list) for x in a if isinstance(x,dict) and x.get('filename','').endswith('.mp4'))
   shutil.move(out/x['subfolder']/x['filename'],d/f'{i}.mp4')
   subprocess.run([py,'-B',str(R/'join08.py'),str(i)],cwd=d,check=True)
  check_stop(d)
  result=merge(d,parts)
  if (d/"stop.request").exists():result+=" "+release_if_idle(api)
  status(result)
 except Stopped:status("已停止 "+d.name+"，保留已完成片段。"+release_if_idle(api))
 except Exception as e:
  message='任务失败 '+str(e)[:400]
  if (d/'stop.request').exists():message+=' '+release_if_idle(api)
  status(message)

def merge(d,parts):
 from voice08 import prepare
 if not (d/'speech-ready.json').exists():prepare(d,parts)
 subprocess.run([py,'-B',str(R/'join08.py')],cwd=d,check=True)
 return ("已加入中文台词配音。" if (d/'speech-ready.json').exists() else "")+("已使用上传图片作为首帧。" if (d/"reference.png").exists() else "")+f"已完成 {parts[-1]['scene']} 镜，{sum(x['frames'] for x in parts)/24:g} 秒。\n"+str(d/'final.mp4')
