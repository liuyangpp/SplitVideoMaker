"""Map a trusted local API workflow to a shot. Never load code from prompts."""
import json,struct,hashlib
from pathlib import Path
from copy import deepcopy
from shot_timing import render_seconds
DEFAULT={'prompt':'1.value','seed':'129.noise_seed','seconds':'133.value',
         'image':'905.image','width':'131.width','height':'131.height',
         'output':'92.filename_prefix'}

def profile(settings):
    path=Path(settings.get('workflow') or Path(__file__).with_name('workflow.json'))
    graph=json.loads(path.read_text(encoding='utf-8-sig'))
    mapping=settings.get('mapping',DEFAULT)
    if not isinstance(graph,dict) or not all(isinstance(n,dict) and 'class_type' in n and 'inputs' in n for n in graph.values()):
        raise ValueError('请提供 ComfyUI API 工作流')
    if not {'prompt','image','output'}<=mapping.keys() or len(set(mapping.values()))!=len(mapping):
        raise ValueError('映射需要独立的 prompt、image、output 节点')
    if len({'seconds','frames'} & mapping.keys())!=1:raise ValueError('时长映射请选择 seconds 或 frames')
    for k,field in mapping.items():
        node,_,name=field.partition('.')
        if k not in {*DEFAULT,'frames'} or name not in graph.get(node,{}).get('inputs',{}):
            raise ValueError('无效工作流映射 '+field)
    # Only accept slots reachable from the chosen output.
    reachable=set()
    todo=[mapping['output'].split('.')[0]]
    while todo:
        node=todo.pop()
        if node in reachable:continue
        reachable.add(node)
        for v in graph[node]['inputs'].values():
            if isinstance(v,list) and len(v)==2 and isinstance(v[0],str) and v[0] in graph:todo.append(v[0])
    if any(field.split('.')[0] not in reachable for field in mapping.values()):
        raise ValueError('映射节点未连接到指定输出')
    return dict(graph=graph,mapping=mapping)

def build(spec,part,i,source,tag,seed):
    g=deepcopy(spec['graph'])
    w,h=struct.unpack('>II',source.read_bytes()[16:24])
    values=dict(prompt=part['prompt'],image=tag+'.png',output=tag,seed=seed,
                width=w,height=h,seconds=render_seconds(part['frames'],i),
                frames=part['frames']+int(i>0))
    for k,field in spec['mapping'].items():
        node,_,name=field.partition('.')
        g[node]['inputs'][name]=values[k]
    return g

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
