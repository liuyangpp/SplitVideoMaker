"""Serial H3 executor. Persist intent before POST, reconcile before retry."""
import json,os,sys,time,uuid,subprocess,shutil,urllib.error
from pathlib import Path
from graph import build,digest
from job_control import check_stop,Stopped,cancel_prompt,release_if_idle
from svm_events import report,segment,result
import power
from errors import explain

R=Path(__file__).resolve().parent
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
settings=read(R.parent/'local.json') if (R.parent/'local.json').exists() else {}
py=os.getenv('SPLIT_VIDEO_PYTHON') or settings.get('python') or sys.executable

def save(d,name,data):
    tmp=d/(name+'.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    tmp.replace(d/name)

def directories(api):
    argv=api('system_stats')['system']['argv']
    return [Path(settings['comfy_'+k] if 'comfy_'+k in settings else argv[argv.index('--'+k+'-directory')+1]).resolve()
            for k in ('input','output')]

def reconcile(api,pid):
    h=api('history/'+pid).get(pid)
    if h:return h
    queue=api('queue')
    if any(row[1]==pid for rows in queue.values() for row in rows):return None
    return api('history/'+pid).get(pid,{})

def submit(d,i,api,g,attempt,ref):
    pid=str(uuid.uuid4())
    record=dict(id=pid,graph=g,attempt=attempt,source_sha256=digest(ref))
    save(d,f'{i}.json',record)
    try:
        reply=api('prompt',dict(prompt=g,prompt_id=pid,client_id='svm-'+d.name))
    except urllib.error.HTTPError as e:
        ref.unlink(missing_ok=True)
        raise ValueError(e.read().decode()[:350]) from e
    if reply['prompt_id']!=pid:
        record['id']=reply['prompt_id']
        save(d,f'{i}.json',record)
    return record['id']

def wait(d,i,api,pid):
    signalled=None
    for _ in range(1800):
        if (d/'stop.request').exists():
            if signalled!='queue_running':signalled=cancel_prompt(d,pid,i,api)
            if reconcile(api,pid) is not None:raise Stopped()
        else:
            h=api('history/'+pid).get(pid)
            if h:return h
        time.sleep(2)
    raise TimeoutError('等待超时。请检查进度后续作 '+pid)

def render(d,i,p,spec,api,inp,out):
    try:
        return _render(d,i,p,spec,api,inp,out)
    except Stopped:
        (inp/f'q08-{d.name}-{i}.png').unlink(missing_ok=True)
        raise

def _render(d,i,p,spec,api,inp,out):
    src=d/(f'{i-1}.png' if i else 'reference.png')
    tag=f'q08-{d.name}-{i}'
    ref=inp/(tag+'.png')
    video=d/f'{i}.mp4'
    log=d/f'{i}.json'
    if video.exists() and (d/f'{i}.png').exists() and (d/f'{i}.ok').exists():
        if read(d/f'{i}.ok')==[digest(src),digest(video),digest(d/f'{i}.png')]:return False
        raise ValueError('已完成片段或首帧发生变化，请核对素材')
    g=build(spec,p,i,src,tag,spec['seed'])
    node=spec['mapping']['output'].split('.')[0]
    for attempt in range(2):
        check_stop(d)
        if not video.exists():
            h={}
            if log.exists():
                record=read(log)
                if record['graph']!=g or record['source_sha256']!=digest(src):raise ValueError('工作流或首帧发生变化')
                pid=record['id']
                h=reconcile(api,pid)
                if h is None:h=wait(d,i,api,pid)
                if h and h['status']['status_str']!='success':h={}
            if not h:
                if any(api('queue').values()):raise RuntimeError('ComfyUI 正忙，稍后续作')
                if ref.exists() and digest(ref)!=digest(src):raise ValueError('首帧文件冲突')
                if not ref.exists():shutil.copyfile(src,ref)
                check_stop(d)
                pid=submit(d,i,api,g,attempt+1,ref)
                h=wait(d,i,api,pid)
            ref.unlink(missing_ok=True)
            check_stop(d)
            if h['status']['status_str']!='success':
                if attempt:
                    messages=h.get('status',{}).get('messages',[])
                    details=next((m[1] for m in reversed(messages) if isinstance(m,list) and len(m)>1 and m[0]=='execution_error' and isinstance(m[1],dict)),{})
                    reason=str(details.get('exception_message') or details.get('exception_type') or 'ComfyUI 未返回具体原因')[:400]
                    raise RuntimeError(f'ComfyUI 渲染失败（节点 {details.get("node_id", "未知")}）：{reason}')
                continue
            x=next(x for a in h['outputs'][node].values() if isinstance(a,list) for x in a
                   if isinstance(x,dict) and x.get('filename','').lower().endswith('.mp4'))
            generated=(out/x['subfolder']/x['filename']).resolve()
            if not generated.is_relative_to(out) or not generated.name.startswith(tag):
                raise ValueError('输出路径或任务标记错误')
            tmp=d/f'{i}.partial'
            shutil.copyfile(generated,tmp)
            tmp.replace(video)
            generated.unlink(missing_ok=True)
        try:
            subprocess.run([py,'-B',str(R/'join08.py'),str(i)],cwd=d,check=True)
        except subprocess.CalledProcessError:
            video.replace(d/f'{i}.invalid-{uuid.uuid4().hex[:8]}.mp4')
            log.replace(d/f'{i}.invalid-{uuid.uuid4().hex[:8]}.json')
            if attempt:raise
            continue
        save(d,f'{i}.ok',[digest(src),digest(video),digest(d/f'{i}.png')])
        return True

def run(d,q,parts,api,sid=None):
    def status(t):(d/'status.txt').write_text(t,encoding='utf8')
    timing_path=d/'timing.json'
    timing=read(timing_path) if timing_path.exists() else {'started':time.time(),'segments':{}}
    save(d,'timing.json',timing)
    stage='准备任务'
    try:
        check_stop(d)
        spec=read(d/'profile.json')
        if spec.get('storyboard',digest(d/'storyboard.json'))!=digest(d/'storyboard.json'):raise ValueError('分镜清单已改变')
        if spec['reference']!=digest(d/'reference.png'):raise ValueError('首帧已改变')
        inp,out=directories(api)
        for i,p in enumerate(parts):
            check_stop(d)
            stage=f'渲染第 {i+1}/{len(parts)} 段（第 {p["scene"]} 镜）'
            status(f'ComfyUI 渲染第 {i+1}/{len(parts)} 段')
            started=timing['segments'].setdefault(str(i),time.time())
            save(d,'timing.json',timing)
            if render(d,i,p,spec,api,inp,out):
                update=segment(d,parts,i,started)
                status(update)
                report(d,'part'+str(i+1),update,sid=sid,discover=not sid)
        check_stop(d)
        stage='合成与校验成片'
        msg=merge(d,parts)
        timing['completed']=time.time()
        save(d,'timing.json',timing)
        msg=result(d,parts)
        key='final'
    except Stopped:
        msg='已停止 '+d.name+'，保留已完成片段。'
        key='stopped'
    except Exception as e:
        msg=(f'任务失败 {d.name}：{stage}。\n原因和建议：{explain(e)}\n'
             f'任务目录：{d}\n日志：{d / "render.log"}\n'
             f'排除问题后可发送 [SVM] 继续 {d.name}；已完成的片段会保留。')
        key='failed'
    released=release_if_idle(api)
    msg+='\n\n'+released
    status(msg)
    delivered=report(d,key,msg,sid=sid,discover=not sid)
    if sid and key=='final':
        power.finish(d,sid,api,delivered and released.startswith('已请求 ComfyUI 卸载'))
    return key

def merge(d,parts):
    if not (d/'profile.json').exists():raise ValueError('旧版任务保留原片，不覆盖历史配音')
    subprocess.run([py,'-B',str(R/'join08.py')],cwd=d,check=True)
    return result(d,parts)
