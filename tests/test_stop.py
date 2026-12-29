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
