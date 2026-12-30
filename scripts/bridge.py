from pathlib import Path
import os,sys,json,time,subprocess as sp,urllib.request as u,urllib.error,threading,uuid,http.server,socket,ctypes,re
R=Path(__file__).resolve().parent
from project import context,event_root
from video import dispatch,probe,settings,ROOT
MODEL=int(settings.get("model_port",18088))
def request(path,data=None,port=MODEL):
 return u.build_opener(u.ProxyHandler({})).open(u.Request(f'http://127.0.0.1:{port}/'+path,json.dumps(data).encode() if data!=None else None,{'Content-Type':'application/json'}),timeout=600)
def api(*args):
 with request(*args) as f:return json.load(f)
def model(prompt,n=100,schema=None):
 d=dict(model='opencode-local',messages=[dict(role='user',content=prompt)],temperature=0.2,max_tokens=n)
 if schema:d['response_format']=dict(type='json_schema',json_schema=dict(name='answer',strict=True,schema=schema))
 a=api('v1/chat/completions',d)
 return a['choices'][0]['message']['content'].strip()
def stats(q):
 a=(ctypes.c_ulonglong*8)();a[0]=64;ctypes.windll.kernel32.GlobalMemoryStatusEx(a)
 name,used,total,free,util=[x.strip() for x in sp.check_output(['nvidia-smi','-i','0','--query-gpu=name,memory.used,memory.total,memory.free,utilization.gpu','--format=csv,noheader,nounits'],creationflags=sp.CREATE_NO_WINDOW,text=True).split(',')]
 props=api('props')
 text=f"模型 {Path(props['model_path']).name}，上下文 {api('slots')[0]['n_ctx']} tokens。\n内存 已用 {(a[1]-a[2])/2**30:.2f} / {a[1]/2**30:.2f} GiB，可用 {a[2]/2**30:.2f} GiB。\n{name} 显存已用 {used} / {total} MiB，空闲 {free} MiB，GPU 利用率 {util}%。"
 def sample():
  t=[ctypes.c_ulonglong() for _ in range(3)]
  if not ctypes.windll.kernel32.GetSystemTimes(*(ctypes.byref(x) for x in t)):raise OSError('CPU sampling')
  return [x.value for x in t]
 a=sample();time.sleep(.35)
 idle,k,u=[x-y for x,y in zip(sample(),a)]
 text+=f'\nCPU 总利用率 {(1-idle/max(1,k+u))*100:.1f}%。'
 lines=text.splitlines()
 schema=dict(type='object',properties={'order':dict(type='string',enum=['模型 内存 显卡 处理器','模型 处理器 内存 显卡','模型 显卡 内存 处理器'])},required=['order'],additionalProperties=False)
 order=json.loads(model('根据用户问题和实时数据，选择报告顺序，优先展示负载高的资源。问题：'+q+' 数据：'+text,64,schema))['order']
 fields=dict(zip(['模型','内存','显卡','处理器'],lines))
 return '\n\n'.join(fields[key] for key in order.split())
def render(q,content):
 import base64
 images=[]
 for part in content if isinstance(content,list) else []:
  if part.get('type') in ('image_url','input_image','image'):
   url=part.get('image_url',part.get('image',''))
   images.append(url.get('url','') if isinstance(url,dict) else url)
 images=list(dict.fromkeys(images))
 if len(images)>1:raise ValueError('请只上传一张首帧图片')
 raw=None
 if images:
  head,_,body=images[0].partition(',')
  if not re.fullmatch(r'data:(?:image/(?:png|jpeg|jpg|webp)|application/octet-stream);base64',head,re.I):
   raise ValueError('请直接附加 PNG、JPEG 或 WebP 图片，不支持外部链接')
  if len(body)>28_000_000:raise ValueError('图片超过20MB')
  raw=base64.b64decode(body,validate=True)
  if not 0<len(raw)<=20*1024*1024:raise ValueError('请上传20MB以内的图片')


 return dispatch(q,raw,context(q,raw))
def skill_request(messages):
 # OpenCode attaches SKILL.md to the user turn, sometimes as a separate part.
 chunks=[]
 for msg in reversed(messages):
  if msg.get('role')!='user':break
  c=msg.get('content') or ''
  chunks.insert(0,c if isinstance(c,list) else [dict(type='text',text=c)])
 if not chunks:return
 parts=[x for chunk in chunks for x in chunk]
 raw='\n'.join(x.get('text','') for x in parts)
 if '<skill_content name="SplitVideoMaker">' not in raw:return
 q=re.sub(r'<skill_content\b[^>]*>.*?</skill_content>','',raw,flags=re.S).strip()
 q=re.sub(r'^(?:/SplitVideoMaker|\$SplitVideoMaker|@SplitVideoMaker)\s*','',q).strip()
 if not q:return '请提供首帧、逐镜原文和时长，或发送 [分镜视频] 进度 加任务号。'
 job=re.search(r'(?<![a-fA-F0-9])[a-fA-F0-9]{12}(?![a-fA-F0-9])',q)
 if re.fullmatch(r'(?:请|帮我)?(?:停止|取消|stop)\s*(?:任务)?\s*[a-f0-9]{12}',q,re.I):
  q='[分镜视频] 停止 '+job[0]
 elif job and re.match('续作|继续|恢复',q):
  q='[分镜视频] 继续 '+job[0]
 elif job and re.search('进度|状态|完成了吗|结束了吗',q) and not any(x.get('type') in ('image_url','input_image','image') for x in parts):
  q='[分镜视频] 进度 '+job[0]
 elif not q.startswith('[分镜视频]'):
  if q.startswith(('{','[')):q='[分镜视频] '+q
  elif re.fullmatch(r'(?:重新)?合成\s*[0-9a-f]{12}',q):q='[分镜视频] '+q.removeprefix('重新')
  elif re.match(r'^(?:请|帮我|给我)?(?:制作|创建|生成|做|用.+生成|使用.+生成|总时长|第一镜|分镜|镜头|\d+\s*秒)',q) and not re.search(r'怎么|如何|只写|不要生成|仅写|提示词示例|[？?]$',q):
   q='[分镜视频] '+q
  else:return '分镜技能已加载。请发送 [分镜视频] 加描述，或 [分镜视频] 进度 加12位任务号。'
 return [dict(role='user',content=[dict(type='text',text=q)]+[x for x in parts if x.get('type')!='text'])]

def progress_reply(messages):
 m=next((x for x in reversed(messages) if x.get('role')=='user'),None)
 if not m:return
 q=m.get('content') or ''
 if isinstance(q,list):q=''.join(x.get('text','') for x in q)
 q=q.strip().strip('、。?？\x60 ')
 prefix=r'(?:请|帮我|查询|查看|检查|获取|当前|视频|任务|进度|状态|[：:\s])*'
 cmd=prefix+r'[\[【]分镜视频[\]】]\s*(?:查询|查看)?(?:任务)?(?:进度|状态)'
 if not re.match(cmd,q):return
 match=re.fullmatch(cmd+r'[：:\s]*([a-fA-F0-9]{12})',q)
 if not match:return '请发送 [分镜视频] 进度 加空格和12位任务号。'
 from project import session_root
 sid=context(q,None)
 d=(session_root(sid) if sid else ROOT)/match[1].lower()
 if not d.is_dir():return '没有找到该分镜任务，请核对任务号。'
 video=d/'final.mp4'
 if video.is_file() and video.stat().st_size:
  from svm_events import result
  return result(d,json.loads((d/'storyboard.json').read_text(encoding='utf8')))
 status=d/'status.txt'
 if not status.is_file():return '任务目录存在，尚未找到进度记录。'
 return '最近记录：'+status.read_text(encoding='utf8')[:600]

class Handler(http.server.BaseHTTPRequestHandler):
 def send(self,b,mime='application/json',code=200):
  self.send_response(code);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def reply(self,d,text):
  obj=dict(id='chatcmpl-'+uuid.uuid4().hex,model='opencode-local',created=int(time.time()))
  msg=dict(role='assistant',content=text)
  if d.get('stream'):
   s=''.join('data: '+json.dumps(dict(obj,object='chat.completion.chunk',choices=[dict(index=0,delta=m,finish_reason=f)]))+'\n\n' for m,f in [(msg,None),({},'stop')])+'data: [DONE]\n\n'
   return self.send(s.encode(),'text/event-stream')
  self.send(json.dumps(dict(obj,object='chat.completion',choices=[dict(index=0,message=msg,finish_reason='stop')])).encode())
 def do_GET(self):
  if self.headers.get('Origin') or self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):return self.send_error(403)
  self.forward(None)
 def do_POST(self):
  if self.headers.get('Origin') or self.headers.get('Host','').split(':')[0] not in ('127.0.0.1','localhost'):return self.send_error(403)
  size=int(self.headers.get('Content-Length','0'))
  if not 0<size<=40000000:return self.send_error(413)
  d=json.loads(self.rfile.read(size))
  if self.path=='/v1/chat/completions':
   last=d['messages'][-1]
   if last['role'] in ('user','system','developer'):
    txt=last['content']
    if isinstance(txt,list):txt=''.join(x.get('text','') for x in txt)
    notices=re.findall(r'\[SVM_EVENT ([a-f0-9]{12}) (part\d+|final|failed|stopped)\]',txt or '')
    if notices:
     messages=[]
     for job,key in notices:
      path=event_root(job,key,ROOT)/job/f'event-{key}.txt'
      if path.is_file():messages.append(path.read_text(encoding='utf8'))
     if messages:return self.reply(d,'\n\n'.join(messages))
   routed=skill_request(d['messages'])
   if isinstance(routed,str):return self.reply(d,routed)
   if routed:d['messages']=routed
   try:result=progress_reply(d['messages'])
   except ValueError as exc:return self.reply(d,str(exc))
   if result:return self.reply(d,result)
   m=d['messages'][-1]
   if m['role']=='user':
    q=m['content']
    if isinstance(q,list):q=''.join(x.get('text','') for x in q)
    q=q.strip()
    if re.fullmatch('(?:请|帮我|查看|查询|当前|本机|的|模型|信息|和|系统|内存|显存|资源|使用|情况|占用|状态|[？?，、。 ]){1,45}',q) and ('资源' in q or '显存' in q):return self.reply(d,stats(q))
    if re.match(r'^\[分镜视频\]\s*\S',q):
     try:text=render(q[6:].strip(),m['content'])
     except Exception as e:text='视频任务未完成：'+str(e)[:300]
     return self.reply(d,text)
  self.forward(d)
 def forward(self,d):
  if not self.path.split('?')[0] in ('/health','/v1/models','/v1/chat/completions','/v1/embeddings','/v1/responses','/models','/props','/slots'):return self.send_error(404)
  try:r=request(self.path.lstrip('/'),d)
  except urllib.error.HTTPError as e:return self.send(e.read(),code=e.code)
  except OSError:return self.send_error(503,'Local model unavailable')
  with r:
   self.send_response(200);self.send_header('Content-Type',r.headers['Content-Type']);self.end_headers()
   while b:=r.read1(65536):self.wfile.write(b)
def main():
 port=int(settings.get('bridge_port',8080))
 if port==MODEL:raise ValueError('桥接和模型端口必须不同')
 print('Connected to',probe(),flush=True)
 with http.server.ThreadingHTTPServer(('127.0.0.1',port),Handler) as server:
  print('OpenCode bridge ready',port,flush=True)
  server.serve_forever()

if __name__=='__main__':main()
