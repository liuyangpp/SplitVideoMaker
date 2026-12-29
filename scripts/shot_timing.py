"""Parse shot timing without counting summary durations or range endpoints twice."""
import math
import re

FPS = 24
MAX_FRAMES = 60 * FPS
N = r'(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百]+)'
S = r'(?:秒钟?|[sS](?![A-Za-z]))'
D = rf'({N})\s*{S}'
RANGE = re.compile(rf'({N})\s*{S}?\s*[-~～—–至到]\s*{D}')
EACH = re.compile(rf'每(?:个|段)?(?:分镜头|分镜|镜头|镜|段)\s*(?:时长|持续|为|约|[：:])*\s*{D}')
COUNT = re.compile(rf'(?<!第)({N})\s*个?\s*(?:分镜头|分镜|镜头|镜|段视频)')
LABEL = re.compile(rf'第\s*{N}\s*个?(?:分镜|镜头|镜|段)|(?:分镜|镜头)\s*{N}(?![\d.])(?!\s*{S})|(?:^|[，,。；;\n])\s*\d+[、.](?!\d)')

def num(s):
    if s[0].isdigit():
        return float(s)
    for unit,n in [('百',100),('十',10)]:
        if unit in s:
            a,b=s.split(unit,1)
            return (num(a) if a else 1)*n+(num(b.lstrip('零')) if b.lstrip('零') else 0)
    return '零一二三四五六七八九'.index(s.replace('两','二'))

def frames(x):
    return round(num(x)*FPS)

def split(n,k):
    if not 1<=k<=600 or n<2*k:
        raise ValueError('请检查镜头数与时长')
    return [round(n*(j+1)/k)-round(n*j/k) for j in range(k)]

def mask(match):
    return ' '*len(match[0])

def timing(q):
    # Use masked text for metadata and original text for scene prompts.
    raw=meta=re.sub(r'“[^”]*”|"[^"]*"|「[^」]*」|『[^』]*』',mask,q)
    meta=meta.replace('半分钟','30秒').replace('一分半','90秒').replace('分钟半','分30秒')
    meta=re.sub(rf'({N})\s*分(?!镜)(?:钟)?\s*(?:{D})?',
                lambda m:str(num(m[1])*60+(num(m[2]) if m[2] else 0))+'秒',meta)
    # Recover scene text using offsets in the original, unnormalized request.
    each=EACH.search(meta)
    step=frames(each[1]) if each else None
    if step==0:raise ValueError('每镜时长必须为正')
    meta=EACH.sub(mask,meta)
    count=COUNT.search(LABEL.sub(mask,meta))
    k=int(num(count[1])) if count else (1 if re.search('单镜头|单段|一镜到底',meta) and not each else None)
    if k is not None and not 1<=k<=600:raise ValueError('镜头数超出范围')
    labels=list(LABEL.finditer(EACH.sub(mask,raw)))
    spans=list(RANGE.finditer(meta))
    markers=labels or list(RANGE.finditer(raw))
    if markers:
        beats=[q[x.end():y.start() if y else None].strip(' \n:：,，;；()（）') for x,y in zip(markers,markers[1:]+[None])]
    else:
        cuts=list(re.finditer('然后|随后|接着|最后|再切到|→|；',raw))
        beats=[q[a:b] for a,b in zip([0]+[m.end() for m in cuts],[m.start() for m in cuts]+[len(q)])]
    durations=[frames(x) for x in re.findall(D,RANGE.sub(mask,meta))]
    if spans:
        times=[]
        end=0
        for m in spans:
            a,b=map(frames,m.groups())
            if a!=end or b<=a:raise ValueError('时间段必须从零开始，连续且不重叠')
            times.append(b-a)
            end=b
        if durations and durations!=[end] and durations!=times and durations!=[end]+times:
            raise ValueError('标注的时长与时间段不符')
        if labels and len(labels)!=len(times):raise ValueError('分镜与时间段数量不符')
    elif step:
        if k is None and (markers or len(beats)>1):k=len(beats)
        total=durations[0] if durations else step*(k or 1)
        if len(durations)>1 and durations==[step]*(k or 0) and len(labels)==k:
            total=step*k
        elif len(durations)>1 and durations!=[total]+[step]*(k or 0):
            raise ValueError('请核对总时长和每镜时长')
        if k is None:k=math.ceil(total/step)
        if not 1<=k<=600 or not step*(k-1)<total<=step*k:raise ValueError('总时长与每镜时长、镜数不符')
        times=[step]*(k-1)+[total-step*(k-1)]
    elif len(durations)>1:
        times=durations
        explicit=k or (len(labels) if labels else None)
        if len(times)==2 and times[0]==times[1] and (explicit==1 or re.search("总长|总时长|共计",meta)):
            times=times[:1]
        elif explicit!=len(times) and len(times)>2 and sum(times[1:])==times[0]:times=times[1:]
        elif explicit!=len(times) and len(times)>2 and sum(times[:-1])==times[-1]:times=times[:-1]
        elif re.search('总长|总时长|共计',meta):raise ValueError('总时长与逐镜时长不符')
    else:
        n=k or len(beats)
        total=durations[0] if durations else 96*n
        if durations and not k and not markers and len(beats)==1:
            pace=3 if re.search('快切|紧凑',meta) else 7 if re.search('慢镜|长镜',meta) else 5
            n=max(1,round(total/(FPS*pace)))
        times=split(total,n)
    if (k and k!=len(times)) or (labels and len(labels)!=len(times)):
        raise ValueError('镜头数与分镜时长数量不符')
    if step and (any(t!=step for t in times[:-1]) or times[-1]>step):
        raise ValueError('每镜时长与时间段不符')
    if not times or min(times)<2 or sum(times)>14400:raise ValueError('请指定有效时长，单次最多10分钟')
    parts=[]
    for i,t in enumerate(times):
        for n in split(t,math.ceil(t/MAX_FRAMES)):
            parts.append(dict(frames=n,scene=i+1,focus=beats[i] if len(beats)==len(times) else ''))
    return parts

def render_seconds(n,index):
    if not 2<=n<=MAX_FRAMES:raise ValueError('单段超过60秒或不足2帧')
    # H3 rounds 1440 up to 1450 frames, already covering the overlap.
    return min(n+int(index>0),MAX_FRAMES)/FPS
