"""Show the SVM guide once when SVM is selected, before a job starts."""
import base64
import json
import msvcrt
import os
from pathlib import Path
import re
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

GUIDE = '''SVM 使用方法

1. 可先单独发送 [SVM] 严格按照图片中女人的样貌和服饰（这一步省略时长和附件），下一条发送分镜并附首帧，也可稍后补图。系统会把公共提示词加在本次每镜开头。
   也可先发送 [SVM]，按提示发送逐镜时长和画面描述，再单独发送一张首帧图片。也可将文字和首帧放在同一条消息。例如：
   [SVM] 第一镜2秒：湖面泛起涟漪。第二镜3秒：镜头缓缓前推。
2. 若忘记附图，可在本会话单独发送一张图片；发送 [SVM] 取消输入可取消分步输入。
3. 任务提交后可发送 [SVM] 进度 任务号、[SVM] 停止 任务号 或 [SVM] 继续 任务号。
4. 任务运行时可发送 [SVM] 完成后关机、[SVM] 关机状态 或 [SVM] 取消关机。'''

ROOT = Path(__file__).resolve().parents[4]
inflight = set()
guard = threading.Lock()

def log(*values):
    if sys.stdout is not None:
        print(*values,flush=True)

def config():
    data=json.loads((Path.home()/'.local/state/opencode/service.json').read_text(encoding='utf8'))
    root=data['url'].rstrip('/')
    if not re.fullmatch(r'http://127\.0\.0\.1:\d+',root):raise ValueError('invalid service URL')
    auth=base64.b64encode(('opencode:'+data['password']).encode()).decode()
    return root,{'Authorization':'Basic '+auth,'Content-Type':'application/json'}

def request(root,headers,path,body=None,timeout=6):
    class LocalOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args):return None
    req=urllib.request.Request(root+path,None if body is None else json.dumps(body).encode(),headers)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}),LocalOnly()).open(req,timeout=timeout)

def show(event):
    data=event.get('data') or {}
    sid=data.get('sessionID','')
    loc=event.get('location') or data.get('location') or {}
    model=data.get('model') or {}
    if not re.fullmatch(r'ses_[A-Za-z0-9]+',sid) or model.get('providerID')!='svm' or model.get('id')!='scheduler':return
    if loc.get('directory') and os.path.normcase(os.path.normpath(loc['directory'])) != os.path.normcase(os.path.normpath(str(ROOT))):return
    with guard:
        if sid in inflight:return
        inflight.add(sid)
    try:
        root,headers=config()
        with request(root,headers,'/api/session/'+sid) as response:session=json.load(response)['data']
        directory=(session.get('location') or {}).get('directory','')
        if os.path.normcase(os.path.normpath(directory)) != os.path.normcase(os.path.normpath(str(ROOT))):return
        with request(root,headers,'/api/session/'+sid+'/message?limit=100') as response:messages=json.load(response)['data']
        if session.get('model',{}).get('providerID')!='svm' or session.get('model',{}).get('id')!='scheduler':return
        if re.fullmatch(r'SVM-[a-f0-9]{12}',session.get('title') or '',re.I):return
        if any(m.get('type')=='assistant' and re.search(r'任务 [a-f0-9]{12} 已提交',json.dumps(m.get('content'),ensure_ascii=False)) for m in messages):return
        body={'id':'msg_svmguide'+sid[4:],'description':'SVM 使用说明','delivery':'queue','resume':True,
              'text':'[SVM_RESULT] 已执行。仅原样展示以下结果，不再调用工具。\n'+GUIDE}
        with request(root,headers,'/api/session/'+sid+'/synthetic',body) as response:response.read()
    except Exception as exc:
        log('SVM guide:',type(exc).__name__,str(exc)[:160])
    finally:
        with guard:inflight.discard(sid)

def run():
    lock=(Path(tempfile.gettempdir())/'opencode-svm-guide.lock').open('a+b')
    try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:return
    while True:
        try:
            root,headers=config()
            path='/api/event?'+urllib.parse.urlencode([('types','session.model.selected'),('types','session.created')])
            with request(root,headers,path,timeout=60) as stream:
                for raw in stream:
                    line=raw.decode('utf8').strip()
                    if line.startswith('data:'):
                        try:event=json.loads(line[5:].strip())
                        except ValueError:continue
                        threading.Thread(target=show,args=(event,),daemon=True).start()
        except Exception as exc:
            log('SVM guide watcher:',type(exc).__name__)
            time.sleep(3)

if __name__=='__main__':run()
