import re,json,subprocess,wave
from pathlib import Path
def lines(s):
 found=re.findall(r'[“「『"]([^”」』"\n]+)[”」』"]|(?:台词|对白|旁白|配音|说道|说话|说)\s*[：:]\s*([^“「『"\n；。]+)',s)
 return '。'.join((a or b).strip().strip('。') for a,b in found if (a or b).strip())
def schedule(q,parts):
 if re.search('全片静音|不要配音|无声视频|不要声音|全程无声',q):return []
 scenes={}
 for p in parts:
  key=p.get('scene',1)
  if key not in scenes:scenes[key]=[p.get('focus',''),0]
  scenes[key][1]+=p['frames']
 pos=0
 items=[]
 def add(t,n):
  if t:items.append(dict(start=pos,frames=n,text=t,rate=0))
 for s,n in scenes.values():
  add(lines(s),n)
  pos+=n
 if not items:
  n=pos
  pos=0
  add(lines(q),n)
 return items
def prepare(d,parts):
 qfile=d/'request.json'
 if not qfile.exists():return []
 items=schedule(json.loads(qfile.read_text(encoding='utf8')),parts)
 if not items:return []
 for _ in range(6):
  (d/'speech.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf8')
  subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-File',str(Path(__file__).with_name('speak.ps1'))],cwd=d,check=True,timeout=120,creationflags=subprocess.CREATE_NO_WINDOW)
  ok=True
  for item in items:
   with wave.open(str(d/f"voice-{item['start']}.wav")) as w:
    if w.getnframes()/w.getframerate()>item['frames']/24:
     item['rate']+=1
     ok=False
  if ok:
   (d/'speech-ready.json').write_bytes((d/'speech.json').read_bytes())
   return items
 raise ValueError('台词超过分镜可用时长，请缩短台词或增加秒数')
