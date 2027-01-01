"""Report local rendering events to the originating OpenCode V2 conversation."""
import base64,json,re,sqlite3,time,urllib.request
from pathlib import Path

def origin(d):
    # Only match the assistant's unique task receipt. Never choose the latest chat.
    db=Path.home()/'.local/share/opencode/opencode.db'
    with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=3) as c:
        rows=c.execute("""SELECT DISTINCT session_id FROM session_part
            WHERE time_created>=? AND type='text' AND (instr(data,?)>0 OR instr(data,?)>0) LIMIT 2""",
            (int((d.stat().st_ctime-30)*1000),'#SVM# 进度 '+d.name,'[SVM] 进度 '+d.name)).fetchall()
    return rows[0][0] if len(rows)==1 else None

def report(d,key,text,sid=None,discover=False):
    try:print(text,flush=True)
    except (UnicodeError,OSError):pass
    try:
        (d/f'event-{key}.txt').write_text(text,encoding='utf8')
        with (d/'progress.log').open('a',encoding='utf8') as f:
            f.write(time.strftime('%H:%M:%S ')+text+'\n')
        if not sid and discover:sid=origin(d)
        if not sid:return
        if not re.fullmatch('ses_[a-zA-Z0-9]+',sid):raise ValueError('Invalid session')
        config=json.loads((Path.home()/'.local/state/opencode/service.json').read_text(encoding='utf8'))
        root=config['url'].rstrip('/')
        if not re.fullmatch(r'http://127\.0\.0\.1:\d+',root):raise ValueError('Expected local OpenCode')
        auth=base64.b64encode(('opencode:'+config['password']).encode()).decode()
        body={'id':f'msg_svm{d.name}{key}','delivery':'queue','resume':True,
              'description':f'SplitVideoMaker · {d.name} · '+text.splitlines()[0][:100],
              'text':f'[SVM_EVENT {d.name} {key}]\n这是本地视频任务通知。只转述下列结果及链接，不执行工具，不提交任务。\n'+text}
        req=urllib.request.Request(root+'/api/session/'+sid+'/synthetic',json.dumps(body).encode(),
            {'Content-Type':'application/json','Authorization':'Basic '+auth})
        class LocalOnly(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args):return None
        with urllib.request.build_opener(urllib.request.ProxyHandler({}),LocalOnly()).open(req,timeout=8) as res:
            res.read()
        (d/f'notified-{key}.txt').write_text('accepted',encoding='ascii')
        return True
    except Exception as e:
        print('OpenCode notification unavailable:',str(e)[:160],flush=True)

def elapsed(seconds):
    seconds=max(0,round(seconds))
    hours,seconds=divmod(seconds,3600)
    minutes,seconds=divmod(seconds,60)
    return (f'{hours}小时' if hours else '')+(f'{minutes}分' if minutes or hours else '')+f'{seconds}秒'

def segment(d,parts,i,started=None):
    seconds=sum(p['frames'] for p in parts[:i+1])/24
    total=sum(p['frames'] for p in parts)/24
    return (f'任务 {d.name} · 已完成第 {i+1}/{len(parts)} 段（第 {parts[i]["scene"]} 镜），'
            f'累计 {seconds:g}/{total:g} 秒。'+(f' 本段用时 {elapsed(time.time()-started)}。' if started is not None else '')+(' 正在合成成片。' if i+1==len(parts) else '')
            +f'\n\n[打开第 {i+1} 段视频]({(d / f"{i}.mp4").resolve().as_uri()})')

def result(d,parts):
    path=d/'final.mp4'
    if not path.is_file() or not path.stat().st_size:raise ValueError('未找到成片')
    n=sum(p['frames'] for p in parts)
    text=f'任务 {d.name} 已完成 · {parts[-1]["scene"]} 镜 · {n/24:g} 秒 · {n} 帧'
    timing=d/'timing.json'
    if timing.exists():
        data=json.loads(timing.read_text(encoding='utf8'))
        if data.get('completed') is not None:text+=f" · 总用时 {elapsed(data['completed']-data['started'])}"
    if (d/'profile.json').exists():text+=' · 工作流原声'
    elif (d/'speech-ready.json').exists():text+=' · 中文配音'
    text+='\n\n[打开成片 final.mp4]('+path.as_uri()+')'
    for name,label in [('play.html','有声播放页'),('dialogue.wav','单独试听台词')]:
        if (d/name).is_file():text+=' · ['+label+']('+(d/name).as_uri()+')'
    return text+'\n\n'+str(path)
