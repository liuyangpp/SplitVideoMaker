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
            tag=item[2].get('92',{}).get('inputs',{}).get('filename_prefix')
            if tag!=f'q08-{d.name}-{index}':raise RuntimeError('任务标记不匹配，未中断')
            path,body=('queue',{'delete':[pid]}) if key=='queue_pending' else ('interrupt',{'prompt_id':pid})
            req=urllib.request.Request('http://127.0.0.1:8188/'+path,json.dumps(body).encode(),{'Content-Type':'application/json'})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=10):pass
            return key
    return False
