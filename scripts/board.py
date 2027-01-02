"""Deterministic storyboard input. No inference or prompt decoration."""
import json, math, re
from shot_timing import LABEL,RANGE,EACH,D,FPS,MAX_FRAMES,split,frames,mask,timing

def parse(q):
    q=q.strip()
    common=''
    if q.startswith('{'):
        try: wrapper=json.loads(q)
        except json.JSONDecodeError: wrapper=None
        if isinstance(wrapper,dict) and set(wrapper)=={'svm_shared','svm_story'}:
            common=wrapper['svm_shared']
            q=wrapper['svm_story']
            if not isinstance(common,str) or not isinstance(q,str):raise ValueError('公共提示词格式无效')
            q=q.strip()
    if not q:
        raise ValueError('请提供分镜提示词')
    if q.startswith(('[','{')):
        data=json.loads(q)
        rows=data.get('shots',[data]) if isinstance(data,dict) else data
        if not isinstance(rows,list) or not rows or len(rows)>600:
            raise ValueError('shots 应为非空数组，最多600镜')
        entries=[]
        for i,r in enumerate(rows,1):
            if not isinstance(r,dict) or r.get('scene_id',i)!=i:
                raise ValueError('scene_id 应从1顺序编号')
            t=r.get('duration')
            if type(t) not in (int,float) or not 0<t<=600:
                raise ValueError('请填写有效的 duration 秒数')
            entries.append((round(t*FPS),r.get('prompt')))
    else:
        raw=re.sub(r'“[^”]*”|"[^"]*"|「[^」]*」|『[^』]*』',mask,q)
        marks=list(LABEL.finditer(EACH.sub(mask,raw))) or list(RANGE.finditer(raw))
        if not marks:
            # One unnumbered prompt stays a single logical shot.
            lead=re.match(rf'(?:一镜到底[，, ]*)?{D}[，,：: ]*',q)
            if not lead:raise ValueError('请逐镜提供时长和原文，例如 第一镜2秒：湖面泛起波纹')
            entries=[(frames(lead[1]),q[lead.end():])]
        else:
            if not re.search(D,raw):raise ValueError('请注明时长')
            # A per-shot time must not silently become the total of several shots.
            head=raw[:marks[0].start()]
            local=[raw[m.start():marks[i+1].start() if i+1<len(marks) else None] for i,m in enumerate(marks)]
            if not EACH.search(head) and any(re.search(D,b) for b in local) and not all(re.search(D,b) for b in local):
                raise ValueError('部分镜头未注明时长，请逐镜填写或使用每镜时长')
            plan=timing(q)
            entries=[]
            for i,m in enumerate(marks):
                body=q[m.end():marks[i+1].start() if i+1<len(marks) else None].strip()
                body=re.sub(rf'^[：:，,（( ]*(?:时长\s*)?(?:{RANGE.pattern}|{D})[)）:：,， ]*','',body)
                body=body.lstrip(' :：,，')
                entries.append((sum(p['frames'] for p in plan if p['scene']==i+1),body))
            if len(marks)!=plan[-1]['scene']:raise ValueError('分镜数量不匹配')
    if sum(t for t,s in entries)>14400:raise ValueError('单次上限10分钟')
    result=[]
    for i,(t,s) in enumerate(entries,1):
        if t<2 or not isinstance(s,str) or not s.strip():
            raise ValueError(f'第{i}镜缺少有效时长或提示词')
        if common:
            label=re.match(r'^(\s*镜头描述\s*[：:])',s)
            if label:
                s=s[:label.end()]+common+'\n'+s[label.end():].lstrip(' \t')
            else:
                s=common+'\n'+s
        for n in split(t,math.ceil(t/MAX_FRAMES)):
            result.append(dict(scene=i,frames=n,prompt=s,focus=s))
    return result
