"""Verify that stopping one job never calls an unscoped ComfyUI interrupt."""
import json,sys
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from job_control import cancel_prompt
d=Path('0123456789ab')
def item(pid,tag):
    return [1,pid,{'92':{'inputs':{'filename_prefix':tag}}}]
other=item('other','q08-aaaaaaaaaaaa-0')
own=item('test','q08-0123456789ab-1')
for key,path,body in [('queue_pending','queue',{'delete':['test']}),('queue_running','interrupt',{'prompt_id':'test'})]:
    q={key:[other,own]}
    with patch('urllib.request.build_opener') as opener:
        assert not cancel_prompt(d,'absent',1,lambda *args:q)
        opener.assert_not_called()
        try:cancel_prompt(d,'other',1,lambda *args:q)
        except RuntimeError:pass
        else:raise AssertionError('ownership')
        opener.assert_not_called()
        assert cancel_prompt(d,'test',1,lambda *args:q)==key
        req=opener.return_value.open.call_args.args[0]
        assert req.full_url=='http://127.0.0.1:8188/'+path
        assert json.loads(req.data)==body
print('Scoped cancellation checks passed')

from job_control import release_if_idle
with patch('urllib.request.build_opener') as opener:
    for running,pending in [([other],[]),([],[other])]:
        assert '跳过' in release_if_idle(lambda *args:dict(queue_running=running,queue_pending=pending))
    assert '未确认' in release_if_idle(lambda *args:{})
    opener.assert_not_called()
    idle=lambda *args:dict(queue_running=[],queue_pending=[])
    assert '已请求' in release_if_idle(idle)
    opener.return_value.open.assert_called_once()
    req=opener.return_value.open.call_args.args[0]
    assert req.full_url=='http://127.0.0.1:8188/free' and req.get_method()=='POST'
    assert json.loads(req.data)=={'unload_models':True,'free_memory':True}
    opener.return_value.open.side_effect=OSError('offline')
    assert '未确认' in release_if_idle(idle)
print('Idle-only ComfyUI release checks passed')
