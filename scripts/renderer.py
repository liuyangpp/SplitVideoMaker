from pathlib import Path
import json,time,random,threading,uuid,subprocess,urllib.error,re,math,shutil
R=Path(__file__).resolve().parent

import os,sys
config=R.parent/'local.json'
settings=json.loads(config.read_text(encoding='utf-8-sig')) if config.exists() else {}
py=os.getenv('SPLIT_VIDEO_PYTHON') or settings.get('python') or sys.executable
N=r'(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百]+)'
def num(s):
 if s[0].isdigit():return float(s)
 for unit,n in [('百',100),('十',10)]:
  if unit in s:
   a,b=s.split(unit,1)
   return (num(a) if a else 1)*n+(num(b.lstrip('零')) if b.lstrip('零') else 0)
 return '零一二三四五六七八九'.index(s.replace('两','二'))
def timing(q):
 q=q.replace('半分钟','30秒').replace('一分半','90秒').replace('分钟半','分30秒')
 spans=[]
 def span(m):
  a,b=[round(num(x)*24) for x in m.groups()]
  if a!=(spans[-1] if spans else 0) or b<=a:raise ValueError('请从0秒开始连续标注时间段')
  spans.append(b)
  return f'；{(b-a)/24}秒'
 q=re.sub('('+N+r')\s*秒?\s*[-~—至到]\s*('+N+r')\s*秒',span,q)
 q=re.sub('('+N+r')\s*分(?:钟)?\s*(?:('+N+r')\s*秒)?',lambda m:str(num(m[1])*60+(num(m[2]) if m[2] else 0))+'秒',q.replace('分镜','镜头'))
 dur='('+N+r')\s*(?:秒钟?|s\b)'
 times=[round(num(x)*24) for x in re.findall(dur,q,re.I)]
 count=re.search('(?<!第)('+N+r')\s*(?:个)?(?:镜头|镜(?!头)|段视频)',q)
 each=re.search(r'每(?:个)?(?:镜头|镜|段)\s*'+dur,q)
 beats=re.split(r'第'+N+r'(?:个)?(?:镜头|镜|段)|镜头\s*'+N+r'(?!\s*秒)|(?:^|[，,。；;\n])\s*\d+[、.](?!\d)',q)
 if len(beats)>1:beats=beats[1:]
 else:beats=re.split(r'然后|随后|接着|最后|再切到|→|；',q)
 if spans and len(beats)>len(spans):beats=beats[-len(spans):]
 k=int(num(count[1])) if count else len(beats)
 if not 1<=k<=600:raise ValueError('请检查镜头数')
 if each:
  if len(times)>2:raise ValueError('请只提供总时长和每镜时长')
  one=round(num(each[1])*24)
  if not one:raise ValueError('每镜时长太短')
  if len(times)>1:
   total=max(times)
   if not count and k==1:k=math.ceil(total/one)
   if k>600 or total>k*one:raise ValueError('总时长与每镜时长、镜数不符')
   times=[one]*(k-1)+[total-one*(k-1)]
  else:times=[one]*k
 elif len(times)>1:
  if len(times)==k and k>1 and not re.search('总长|总时长|共计',q):pass
  elif len(times)>2 and sum(times[1:])==times[0]:times=times[1:]
  elif len(times)>2 and sum(times[:-1])==times[-1]:times=times[:-1]
  elif re.search('总长|总时长|共计',q):raise ValueError('请核对总时长与每镜时长')
  if count and k!=len(times):raise ValueError('镜头数与时长数量不一致')
 elif times or k:
  total=times[0] if times else 96*k
  if times and not count and len(beats)==1:k=max(1,round(total/(24*(3 if re.search('快切|紧凑',q) else 7 if re.search('慢镜|长镜|一镜到底',q) else 5))))
  if k<1 or k>600:raise ValueError('请检查镜头数')
  times=[round(total*(i+1)/k)-round(total*i/k) for i in range(k)]
 if not times or min(times)<2 or sum(times)>14400:raise ValueError('请指定有效时长，单次最多10分钟')
 parts=[]
 for i,t in enumerate(times):
  n=math.ceil(t/168)
  for j in range(n):parts.append(dict(frames=round(t*(j+1)/n)-round(t*j/n),scene=i+1,focus=beats[i] if len(beats)==len(times) else ''))
 return parts
def save(d,name,data):
 (d/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
def run(d,q,parts,api):
 def status(t):(d/'status.txt').write_text(t,encoding='utf8')
 try:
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
   status(f'第 {i+1}/{len(parts)} 段，编写分镜')
   s=p.get('prompt') or p.get('focus') or q
   if not s:raise ValueError('分镜为空')
   p['prompt']=s
   save(d,'storyboard.json',parts)
   if any(api('queue',None,8188).values()):raise RuntimeError('ComfyUI 正忙')
   g=json.loads((R/'workflow.json').read_text(encoding='utf-8-sig'))
   if source.exists():
    g['131']['inputs'].update(width=img_width,height=img_height)
    del g['115']
   g['1']['inputs']['value']=('Seamless continuous motion from the input frame. Preserve subject identity and lighting. ' if i or source.exists() else '')+s+' No music, no text, no watermark.'
   g['129']['inputs']['noise_seed']=seed
   g['133']['inputs']['value']=(p['frames']+int(i>0))/24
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
   for _ in range(1800):
    h=api('history/'+pid,None,8188).get(pid)
    if h:break
    time.sleep(2)
   if use_ref and h:ref.unlink(missing_ok=True)
   if not h or h['status']['status_str']!='success':raise RuntimeError('检查 ComfyUI 任务 '+pid)
   x=next(x for a in h['outputs']['92'].values() if isinstance(a,list) for x in a if isinstance(x,dict) and x.get('filename','').endswith('.mp4'))
   shutil.move(out/x['subfolder']/x['filename'],d/f'{i}.mp4')
   subprocess.run([py,'-B',str(R/'join08.py'),str(i)],cwd=d,check=True)
  status(merge(d,parts))
 except Exception as e:status('任务失败 '+str(e)[:400])

def merge(d,parts):
 from voice08 import prepare
 if not (d/'speech-ready.json').exists():prepare(d,parts)
 subprocess.run([py,'-B',str(R/'join08.py')],cwd=d,check=True)
 return ("已加入中文台词配音。" if (d/'speech-ready.json').exists() else "")+("已使用上传图片作为首帧。" if (d/"reference.png").exists() else "")+f"已完成 {parts[-1]['scene']} 镜，{sum(x['frames'] for x in parts)/24:g} 秒。\n"+str(d/'final.mp4')
