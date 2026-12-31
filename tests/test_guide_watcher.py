import io,json,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import guide_watcher as watcher

class GuideWatcher(unittest.TestCase):
    def test_model_switch_without_location_sends_guide(self):
        sent=[]
        session={'data':{'model':{'providerID':'svm','id':'scheduler'},'title':'Test','location':{'directory':str(watcher.ROOT)}}}
        def request(root,headers,path,body=None,timeout=6):
            sent.append((path,body))
            data={'data':[]} if '/message?' in path else session
            return io.BytesIO(json.dumps(data).encode())
        event={'type':'session.model.selected','data':{'sessionID':'ses_example123','model':{'providerID':'svm','id':'scheduler'}}}
        with patch('guide_watcher.config',return_value=('http://127.0.0.1:1234',{})),patch('guide_watcher.request',side_effect=request):
            watcher.show(event)
        self.assertEqual(len(sent),3)
        self.assertIn('SVM 使用方法',sent[-1][1]['text'])

    def test_started_task_suppresses_guide(self):
        sent=[]
        session={'data':{'model':{'providerID':'svm','id':'scheduler'},'title':'SVM-123456abcdef','location':{'directory':str(watcher.ROOT)}}}
        def request(root,headers,path,body=None,timeout=6):
            sent.append(path)
            return io.BytesIO(json.dumps({'data':[]} if '/message?' in path else session).encode())
        event={'data':{'sessionID':'ses_example123','model':{'providerID':'svm','id':'scheduler'}}}
        with patch('guide_watcher.config',return_value=('http://127.0.0.1:1234',{})),patch('guide_watcher.request',side_effect=request):
            watcher.show(event)
        self.assertEqual(len(sent),2)
