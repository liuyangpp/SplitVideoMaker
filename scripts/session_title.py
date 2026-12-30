"""Name the originating OpenCode session after a successful submission."""
import base64
import json
import re
import urllib.request
from pathlib import Path


def rename(sid, job):
    if not re.fullmatch(r'ses_[A-Za-z0-9]{12,}', sid):
        raise ValueError('会话编号格式无效')
    if not re.fullmatch(r'[a-f0-9]{12}', job):
        raise ValueError('任务编号格式无效')
    config = json.loads((Path.home()/'.local/state/opencode/service.json').read_text(encoding='utf8'))
    root = config['url'].rstrip('/')
    if not re.fullmatch(r'http://127\.0\.0\.1:\d+', root):
        raise ValueError('OpenCode 服务地址不是本机地址')
    auth = base64.b64encode(('opencode:'+config['password']).encode()).decode()
    title = 'SVM-'+job
    request = urllib.request.Request(root+'/api/session/'+sid,
        json.dumps({'title':title}).encode(),
        {'Content-Type':'application/json','Authorization':'Basic '+auth}, method='PATCH')
    class LocalOnly(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args):return None
    with urllib.request.build_opener(urllib.request.ProxyHandler({}),LocalOnly()).open(request,timeout=5) as response:
        response.read()
    return title
