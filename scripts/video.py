import argparse,base64,json,os,re,sqlite3,subprocess,sys,urllib.request,uuid,msvcrt,time,errno
from pathlib import Path
import power
from job_control import request_stop
from board import parse
from graph import profile,digest
from renderer import save,run,merge,py,R,settings
from project import installed,session_root
from errors import explain
from session_title import rename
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
    frames={p.get('data') for p in pics}
    if len(frames)!=1 or not all(frames):raise ValueError('该消息没有唯一可读取的图片，请提供本地图片路径')
    return base64.b64decode(frames.pop(),validate=True)
def folder(job,root=ROOT):
    if not re.fullmatch('[a-fA-F0-9]{12}',job):raise ValueError('无效任务号')
    d=root/job.lower()
    if d.resolve().parent!=root:raise ValueError('任务目录指向外部')
    if not d.is_dir():raise ValueError('未找到任务')
    return d
def load(d,name):return json.loads((d/name).read_text(encoding='utf8'))
def resume_progress(d):
    parts=load(d,'storyboard.json')
    completed=0
    for i in range(len(parts)):
        source=d/(f'{i-1}.png' if i else 'reference.png')
        video=d/f'{i}.mp4'
        frame=d/f'{i}.png'
        marker=d/f'{i}.ok'
        if not all(p.is_file() for p in (source,video,frame,marker)):
            break
        try:
            if load(d,marker.name)!=[digest(source),digest(video),digest(frame)]:
                break
        except (OSError,ValueError):
            break
        completed+=1
    if completed==len(parts):
        return f'已校验 {completed}/{len(parts)} 段，接下来合成成片。'
    return f'已校验 {completed}/{len(parts)} 段，预计从第 {completed+1} 段（第 {parts[completed]["scene"]} 镜）继续；后台将再次核对任务状态。'
def status(d):
    print(d.name,(d/'status.txt').read_text(encoding='utf8') if (d/'status.txt').exists() else '没有状态记录')
    if (d/'final.mp4').is_file():print(d/'final.mp4')
def locked(root=ROOT,blocking=False):
    f=(root/'.SplitVideoMaker.lock').open('a+b')
    # Windows LK_LOCK gives up after ten seconds, even for an accepted worker.
    while True:
        try:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            return f
        except OSError as exc:
            if exc.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                f.close()
                raise
            if not blocking:
                f.close()
                raise ValueError('已有分镜任务正在运行') from exc
            time.sleep(1)
def work(d,sid=None):
    with locked(d.parent,blocking=True), power.rendering(d,sid):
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
    try:
        with (d/'render.log').open('ab') as log:
            proc=subprocess.Popen(args,cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=log,
                 env=dict(os.environ,PYTHONUTF8='1'),creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
    except OSError as exc:
        text=f'任务失败 {d.name} 后台进程启动失败：{exc}'
        (d/'status.txt').write_text(text,encoding='utf8')
        raise RuntimeError(text) from exc
    return (f'任务 {d.name} 已提交，共 {len(load(d,"storyboard.json"))} 段。后台进程 {proc.pid}\n'
            f'种子 {load(d,"profile.json")["seed"]}\n'
            f'任务目录 {d}\n\n{commands(d.name)}')

def commands(job):
    return '\n'.join([
        '可用聊天命令（每次发送一行）',
        f'#SVM# 进度 {job}',
        f'#SVM# 停止 {job}',
        f'#SVM# 继续 {job}',
        '别名：进度可写状态，停止可写取消，继续可写续作或恢复。',
        '#SVM# 完成后关机',
        '#SVM# 关机状态',
        '#SVM# 取消关机',
        '关机默认关闭，仅限本会话本次运行。成功后倒计时 60 秒，期间可取消。',
        '新建任务：先发送 #SVM#，再按提示输入分镜和首帧；也可同一条消息发送 #SVM# 分镜并附图。',
    ])

def dispatch(q,pic=None,sid=None,wait=False,seed=None):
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
                try:
                    progress=resume_progress(d)
                    return progress+'\n\n'+launch(d,notify)
                except Exception:
                    if was_stopped:stopped.touch()
                    raise
        return launch(d,notify,True)
    if seed is not None and (type(seed) is not int or not 0<=seed<=999999999999999):raise ValueError('种子必须是 0 到 999999999999999 的整数')
    if not pic or len(pic)>20*1024**2:raise ValueError('请附一张20MiB以内的首帧图片')
    parts=parse(q)
    spec=profile(settings)
    if any(api('queue').values()):raise ValueError('ComfyUI 正忙，请稍后再试')
    root.mkdir(parents=True,exist_ok=True)
    with locked(root):
        d=root/uuid.uuid4().hex[:12]
        d.mkdir()
        if subprocess.run([py,'-B',str(R/'normalize_upload.py')],cwd=d,input=pic,timeout=30).returncode:
            raise ValueError('首帧解码失败，请使用静态 PNG、JPEG 或 WebP')
        spec.update(seed=seed if seed is not None else uuid.uuid4().int%10**9,reference=digest(d/'reference.png'))
        for name,data in [('request',q),('storyboard',parts)]:save(d,name+'.json',data)
        spec['storyboard']=digest(d/'storyboard.json')
        save(d,'profile.json',spec)
        (d/'status.txt').write_text('已提交',encoding='utf8')
    receipt=launch(d,sid,wait)
    if sid:
        try:
            rename(sid,d.name)
        except Exception:
            receipt+='\n\n会话名称自动设置失败，任务已提交。可手动将会话重命名为 SVM-'+d.name+'。'
    return receipt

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
    c.add_argument('--seed',type=int)
    c.add_argument('--wait',action='store_true')
    for name in ('status','stop','merge'):sub.add_parser(name).add_argument('job')
    resume=sub.add_parser('resume')
    resume.add_argument('job')
    resume.add_argument('--notify-session')
    worker=sub.add_parser('_worker')
    worker.add_argument('job')
    worker.add_argument('--notify-session')
    power_cmd=sub.add_parser('power')
    power_cmd.add_argument('operation',choices=['arm','cancel','status'])
    power_cmd.add_argument('--session',required=True)
    a=p.parse_args()
    if a.action=='power':
        return print(power.control(session_root(a.session),a.session,a.operation))
    if a.action=='check':
        if not Path(py).is_file():raise ValueError('缺少 ComfyUI Python')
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
            except Exception as exc:
                if not (d/'status.txt').read_text(encoding='utf8').startswith('任务失败'):
                    from svm_events import report
                    text=(f'任务失败 {d.name}：后台执行异常。\n原因和建议：{explain(exc)}\n'
                          f'任务目录：{d}\n日志：{d / "render.log"}\n'
                          f'排除问题后可发送 #SVM# 继续 {d.name}。')
                    (d/'status.txt').write_text(text,encoding='utf8')
                    report(d,'failed',text,sid=a.notify_session,discover=not a.notify_session)
                raise
        parts=load(d,'storyboard.json')
        if isinstance(parts[0],str):parts=[dict(frames=48,scene=i+1) for i in range(len(parts))]
        if not all((d/f'{i}.mp4').is_file() for i in range(len(parts))):raise ValueError('分段尚未生成完毕')
        with locked():print(merge(d,parts))
        return
    q=a.prompt.strip().removeprefix('#SVM#').strip()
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
    print(dispatch(q,pic,sid,a.wait,a.seed))
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit('SVM 操作失败：'+explain(e))
