import argparse,base64,json,os,re,sqlite3,subprocess,sys,urllib.request,uuid,msvcrt
from pathlib import Path
from job_control import request_stop
from board import parse
from graph import profile,digest
from renderer import save,run,merge,py,R,settings
from project import installed,session_root
ROOT=installed(__file__)
def api(path,data=None,port=8188):
    if port!=8188:raise ValueError('ComfyUI only')
    req=urllib.request.Request('http://127.0.0.1:8188/'+path,None if data is None else json.dumps(data).encode(),{'Content-Type':'application/json'})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=60) as r:
        return json.load(r)
def attachment(sid):
    if not re.fullmatch('ses_[A-Za-z0-9]+',sid):raise ValueError('需要当前 OpenCode 会话号')
    db=Path.home()/'.local/share/opencode/opencode.db'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:
        row=c.execute("select data from session_message where session_id=? and type='user' order by seq desc limit 1",(sid,)).fetchone()
    pics=[f for f in (json.loads(row[0]).get('files',[]) if row else []) if f.get('mime','').startswith('image/')]
    if len(pics)!=1 or not pics[0].get('data'):raise ValueError('该消息没有唯一可读取的图片，请提供本地图片路径')
    return base64.b64decode(pics[0]['data'],validate=True)
def folder(job,root=ROOT):
    if not re.fullmatch('[a-fA-F0-9]{12}',job):raise ValueError('无效任务号')
    d=root/job.lower()
    if d.resolve().parent!=root:raise ValueError('任务目录指向外部')
    if not d.is_dir():raise ValueError('未找到任务')
    return d
def load(d,name):return json.loads((d/name).read_text(encoding='utf8'))
def status(d):
    print(d.name,(d/'status.txt').read_text(encoding='utf8') if (d/'status.txt').exists() else '没有状态记录')
    if (d/'final.mp4').is_file():print(d/'final.mp4')
def locked(root=ROOT,blocking=False):
    f=(root/'.SplitVideoMaker.lock').open('a+b')
    try:msvcrt.locking(f.fileno(),msvcrt.LK_LOCK if blocking else msvcrt.LK_NBLCK,1)
    except OSError:
        f.close()
        raise ValueError('已有分镜任务正在运行')
    return f
def probe():
    port=int(settings.get('model_port',18088))
    if not 1<=port<=65535:raise ValueError('模型端口无效')
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f'http://127.0.0.1:{port}/v1/models',timeout=5) as resp:
        models=json.load(resp)['data']
    if not models:raise ValueError('本地模型未就绪')
    return models[0]['id']

def work(d,sid=None):
    with locked(d.parent,blocking=True):
        if (d/'final.mp4').exists():return
        key=run(d,load(d,'request.json'),load(d,'storyboard.json'),api,sid)
        if key=='failed':raise RuntimeError((d/'status.txt').read_text(encoding='utf8'))

def launch(d,sid=None,wait=False):
    if sid:save(d,'session.json',{'id':sid})
    if wait:
        work(d,sid)
        return (d/'status.txt').read_text(encoding='utf8')
    args=[sys.executable,'-B',str(Path(__file__).resolve()),'_worker',d.name]
    if sid:args.extend(['--notify-session',sid])
    with (d/'render.log').open('ab') as log:
        proc=subprocess.Popen(args,cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
             env=dict(os.environ,PYTHONUTF8='1'),creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
    return f'任务 {d.name} 已提交，共 {len(load(d,"storyboard.json"))} 段。后台进程 {proc.pid}\n任务目录 {d}\n查询：[分镜视频] 进度 {d.name}'

def dispatch(q,pic=None,sid=None,wait=False):
    root=session_root(sid) if sid else ROOT
    cmd=re.fullmatch(r'(进度|状态|停止|取消|合成|续作|继续|恢复|stop)\s*(?:任务)?\s*([0-9a-fA-F]{12})',q)
    if cmd:
        d=folder(cmd[2],root)
        if cmd[1] in ('停止','取消','stop'):return request_stop(d)
        if cmd[1] in ('进度','状态'):return (d/'status.txt').read_text(encoding='utf8')
        if cmd[1]=='合成':
            with locked(root):return merge(d,load(d,'storyboard.json'))
        if (d/'final.mp4').exists():return (d/'status.txt').read_text(encoding='utf8')
        if not (d/'profile.json').exists():raise ValueError('旧项目无工作流快照')
        # Existing jobs use their saved graph and never need model inference.
        api('queue')
        notify=sid or (load(d,'session.json')['id'] if (d/'session.json').exists() else None)
        with locked(root):
            stopped=d/'stop.request'
            was_stopped=stopped.exists()
            stopped.unlink(missing_ok=True)
            if not wait:
                try:return launch(d,notify)
                except Exception:
                    if was_stopped:stopped.touch()
                    raise
        return launch(d,notify,True)
    if not pic or len(pic)>20*1024**2:raise ValueError('请附一张20MiB以内的首帧图片')
    parts=parse(q)
    spec=profile(settings)
    spec['model']=probe()
    if any(api('queue').values()):raise ValueError('ComfyUI 正忙，请稍后再试')
    root.mkdir(parents=True,exist_ok=True)
    with locked(root):
        d=root/uuid.uuid4().hex[:12]
        d.mkdir()
        if subprocess.run([py,'-B',str(R/'normalize_upload.py')],cwd=d,input=pic,timeout=30).returncode:
            raise ValueError('首帧解码失败，请使用静态 PNG、JPEG 或 WebP')
        spec.update(seed=uuid.uuid4().int%10**9,reference=digest(d/'reference.png'))
        for name,data in [('request',q),('storyboard',parts)]:save(d,name+'.json',data)
        spec['storyboard']=digest(d/'storyboard.json')
        save(d,'profile.json',spec)
        (d/'status.txt').write_text('已提交',encoding='utf8')
    return launch(d,sid,wait)

def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('check')
    c=sub.add_parser('create')
    c.add_argument('prompt')
    src=c.add_mutually_exclusive_group()
    src.add_argument('--image',type=Path)
    src.add_argument('--session')
    src.add_argument('--stdin-image',action='store_true')
    c.add_argument('--notify-session')
    c.add_argument('--wait',action='store_true')
    for name in ('status','stop','merge'):sub.add_parser(name).add_argument('job')
    resume=sub.add_parser('resume')
    resume.add_argument('job')
    resume.add_argument('--notify-session')
    worker=sub.add_parser('_worker')
    worker.add_argument('job')
    worker.add_argument('--notify-session')
    a=p.parse_args()
    if a.action=='check':
        if not Path(py).is_file():raise ValueError('缺少 ComfyUI Python')
        print('Model',probe())
        profile(settings)
        q=api('queue')
        print('ComfyUI running',len(q['queue_running']),'pending',len(q['queue_pending']))
        return
    if a.action!='create':
        d=folder(a.job,Path.cwd().parent if a.action=='_worker' else ROOT)
        if a.action=='resume':return print(dispatch('继续 '+d.name,sid=a.notify_session))
        if a.action=='stop':return print(request_stop(d))
        if a.action=='status':return status(d)
        if a.action=='_worker':
            try:return work(d,a.notify_session)
            except ValueError as exc:
                if (d/'status.txt').read_text(encoding='utf8')=='已提交':
                    from svm_events import report
                    text='任务失败 '+d.name+' '+str(exc)
                    (d/'status.txt').write_text(text,encoding='utf8')
                    report(d,'failed',text,sid=a.notify_session,discover=not a.notify_session)
                raise
        parts=load(d,'storyboard.json')
        if isinstance(parts[0],str):parts=[dict(frames=48,scene=i+1) for i in range(len(parts))]
        if not all((d/f'{i}.mp4').is_file() for i in range(len(parts))):raise ValueError('分段尚未生成完毕')
        with locked():print(merge(d,parts))
        return
    q=a.prompt.strip().removeprefix('[分镜视频]').strip()
    if not q or re.match('^(进度|合成|状态|查询|停止|取消|stop)',q):raise ValueError('请提供生成描述')

    pic=None
    limit=20*1024**2
    sid=a.notify_session or a.session
    if sid and not re.fullmatch('ses_[a-zA-Z0-9]+',sid):raise ValueError('Invalid session')
    if a.session and sid!=a.session:raise ValueError('Conflicting sessions')
    if a.session:pic=attachment(a.session)
    elif a.stdin_image:pic=sys.stdin.buffer.read(limit+1)
    elif a.image:
        if not a.image.is_file() or a.image.stat().st_size>limit:raise ValueError('请检查图片路径或大小')
        pic=a.image.read_bytes()
    print(dispatch(q,pic,sid,a.wait))
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit('分镜任务异常：'+str(e)[:350])
