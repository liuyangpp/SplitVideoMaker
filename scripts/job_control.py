"""Cooperative per-job cancellation, including ComfyUI prompt ownership checks."""
import json,re,urllib.request

class Stopped(Exception):
    pass

def check_stop(d):
    if (d/'stop.request').exists():
        raise Stopped()

def request_stop(d):
    if not re.fullmatch('[a-f0-9]{12}',d.name) or not (d/'storyboard.json').is_file():
        return '未找到分镜任务'
    state=(d/'status.txt').read_text(encoding='utf8') if (d/'status.txt').exists() else ''
    if (d/'final.mp4').exists() or state.startswith(('已停止','任务失败','已完成')):
        return '任务已结束，无需停止。'+state
    (d/'stop.request').touch()
    return '已请求停止 '+d.name+'，请用进度命令确认。已完成的片段会保留。'

def cancel_prompt(d,pid,index,api):
    if not pid:return
    queue=api('queue',None,8188)
    for key in ('queue_pending','queue_running'):
        for item in queue.get(key,[]):
            if item[1]!=pid:continue
            field='92.filename_prefix'
            if (d/'profile.json').exists():
                field=json.loads((d/'profile.json').read_text(encoding='utf8'))['mapping']['output']
            node,keyname=field.split('.',1)
            tag=item[2].get(node,{}).get('inputs',{}).get(keyname)
            if tag!=f'q08-{d.name}-{index}':raise RuntimeError('任务标记不匹配，未中断')
            path,body=('queue',{'delete':[pid]}) if key=='queue_pending' else ('interrupt',{'prompt_id':pid})
            req=urllib.request.Request('http://127.0.0.1:8188/'+path,json.dumps(body).encode(),{'Content-Type':'application/json'})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=10):pass
            return key
    return False

def release_if_idle(api):
    """ComfyUI /free is global and asynchronous. Only request it on an empty queue."""
    try:
        q=api('queue',None,8188)
        if q['queue_running'] != [] or q['queue_pending'] != []:
            return 'ComfyUI 仍有任务，跳过全局卸载。'
        req=urllib.request.Request('http://127.0.0.1:8188/free',
            json.dumps({'unload_models':True,'free_memory':True}).encode(),
            {'Content-Type':'application/json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=10):
            pass
        return '已请求 ComfyUI 卸载模型并释放缓存，保留 8188 服务。'
    except Exception as exc:
        return 'ComfyUI 资源释放未确认：'+str(exc)[:180]
