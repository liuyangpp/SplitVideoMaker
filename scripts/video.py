import argparse,base64,json,os,re,sqlite3,subprocess,sys,urllib.request,uuid,msvcrt
from pathlib import Path
from job_control import request_stop
from renderer import timing,save,run,merge,py,R,settings
ROOT=Path(os.getenv('SPLIT_VIDEO_OUTPUT') or settings.get('output') or Path.home()/'Videos'/'SplitVideoMaker').expanduser().resolve()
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
def folder(job):
    if not re.fullmatch('[a-fA-F0-9]{12}',job):raise ValueError('无效任务号')
    d=ROOT/job.lower()
    if not d.is_dir():raise ValueError('未找到任务')
    return d
def load(d,name):return json.loads((d/name).read_text(encoding='utf8'))
def status(d):
    print(d.name,(d/'status.txt').read_text(encoding='utf8') if (d/'status.txt').exists() else '没有状态记录')
    if (d/'final.mp4').is_file():print(d/'final.mp4')
def locked():
    f=(ROOT/'.SplitVideoMaker.lock').open('a+b')
    try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
    except OSError:raise ValueError('已有分镜任务正在运行')
    return f
def work(d):
    try:
        with locked():run(d,load(d,'request.json'),load(d,'storyboard.json'),api)
    except Exception as e:
        (d/'status.txt').write_text('任务失败 '+str(e)[:300],encoding='utf8')
    status(d)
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
    c.add_argument('--wait',action='store_true')
    for name in ('status','stop','merge','_worker'):sub.add_parser(name).add_argument('job')
    a=p.parse_args()
    if a.action=='check':
        if not Path(py).is_file():raise ValueError('缺少 ComfyUI Python')
        q=api('queue')
        print('ComfyUI running',len(q['queue_running']),'pending',len(q['queue_pending']))
        return
    if a.action!='create':
        d=folder(a.job)
        if a.action=='stop':return print(request_stop(d))
        if a.action=='status':return status(d)
        if a.action=='_worker':return work(d)
        parts=load(d,'storyboard.json')
        if isinstance(parts[0],str):parts=[dict(frames=48,scene=i+1) for i in range(len(parts))]
        if not all((d/f'{i}.mp4').is_file() for i in range(len(parts))):raise ValueError('分段尚未生成完毕')
        with locked():print(merge(d,parts))
        return
    q=a.prompt.strip().removeprefix('[分镜视频]').strip()
    if not q or re.match('^(进度|合成|状态|查询|停止|取消|stop)',q):raise ValueError('请提供生成描述')
    parts=timing(q)
    pic=None
    limit=20*1024**2
    if a.session:pic=attachment(a.session)
    elif a.stdin_image:pic=sys.stdin.buffer.read(limit+1)
    elif a.image:
        if not a.image.is_file() or a.image.stat().st_size>limit:raise ValueError('请检查图片路径或大小')
        pic=a.image.read_bytes()
    if pic is not None and not 0<len(pic)<=limit:raise ValueError('请上传20MiB以内的图片')
    if pic is None and re.search('上传|附件|这张图|参考图|首帧|图生视频',q):raise ValueError('未提供首帧图片')
    if any(api('queue').values()):raise ValueError('ComfyUI 正忙，请稍后再试')
    d=ROOT/uuid.uuid4().hex[:12]
    d.mkdir(parents=True)
    if pic is not None:
        subprocess.run([py,'-B',str(R/'normalize_upload.py')],cwd=d,input=pic,check=True)
    save(d,'request.json',q)
    save(d,'storyboard.json',parts)
    (d/'status.txt').write_text('已提交',encoding='utf8')
    if a.wait:return work(d)
    with (d/'render.log').open('wb') as log:
        proc=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'_worker',d.name],cwd=d,stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW|subprocess.CREATE_NEW_PROCESS_GROUP)
    print('任务号',d.name,'目录',d,'后台进程',proc.pid)
if __name__=='__main__':
    try:main()
    except Exception as e:sys.exit('分镜任务异常：'+str(e)[:350])
