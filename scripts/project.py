"""Resolve projects from installed skill location or OpenCode session records."""
import json,sqlite3,time,base64
from contextlib import closing
from pathlib import Path

def root_for(project):
    project=Path(project).resolve(strict=True)
    root=project/'SplitVideoMaker'
    if root.resolve().parent!=project:raise ValueError('项目输出目录不能指向外部')
    return root

def installed(script):
    skill=Path(script).resolve().parents[1]
    if skill.parent.name=='skills' and skill.parent.parent.name=='.opencode':
        return root_for(skill.parents[2])
    return root_for(Path.cwd())

def connect():
    db=Path.home()/'.local/share/opencode/opencode.db'
    return sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=3)

def session_root(sid):
    with closing(connect()) as c:
        row=c.execute('SELECT directory FROM session_v2 WHERE id=?',(sid,)).fetchone()
    if not row:raise ValueError('找不到当前 OpenCode 项目')
    return root_for(row[0])

def context(q,pic):
    # Trust the local DB directory, never a directory supplied inside a prompt.
    try:
        with closing(connect()) as c:
            rows=c.execute("""SELECT m.session_id,m.data FROM session_message m
                JOIN session_v2 s ON m.session_id=s.id
                WHERE m.type='user' AND m.time_created>? AND s.time_archived IS NULL
                AND m.seq=(SELECT max(seq) FROM session_message WHERE session_id=m.session_id AND type='user')
                ORDER BY m.time_created DESC LIMIT 12""",(int(time.time()*1000)-600000,))
            matches=[]
            for sid,data in rows:
                d=json.loads(data)
                if not d.get('text','').strip().endswith(q):continue
                images=[f for f in d.get('files',[]) if f.get('mime','').startswith('image/')]
                if pic and ({image.get('data') for image in images}!={base64.b64encode(pic).decode()}):continue
                matches.append(sid)
        if len(matches)>1:
            active=[]
            with closing(connect()) as c:
                for sid in matches:
                    row=c.execute('SELECT time_busy,time_idle FROM session_v2 WHERE id=?',(sid,)).fetchone()
                    if (row[0] or 0)>(row[1] or 0):active.append(sid)
            if len(active)!=1:raise ValueError('多会话请求相同，请在原项目单独重试')
            return active[0]
        return matches[0] if matches else None
    except sqlite3.Error:return None

def event_root(job,key,default):
    try:
        with closing(connect()) as c:
            row=c.execute("SELECT session_id FROM session_message WHERE type='synthetic' AND id=?",
                          ('msg_svm'+job+key,)).fetchone()
        if row:return session_root(row[0])
    except sqlite3.Error:pass
    return default
