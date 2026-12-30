import unittest,sys,tempfile,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svm_events import result,segment,report
from job_control import release_if_idle

class TestEvents(unittest.TestCase):
    def test_progress_and_final(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp).resolve()
            parts=[dict(scene=1,frames=48),dict(scene=1,frames=72)]
            self.assertIn('2/5 秒',segment(d,parts,0))
            self.assertIn('2/2',segment(d,parts,1))
            with self.assertRaises(ValueError):result(d,parts)
            (d/'final.mp4').write_bytes(b'test')
            with patch('svm_events.time.time',return_value=130):
                self.assertIn('本段用时 30秒',segment(d,parts,0,100))
            (d/'timing.json').write_text(json.dumps({'started':100,'completed':3770}))
            message=result(d,parts)
            self.assertIn('总用时 1小时1分10秒',message)
            self.assertIn((d/'final.mp4').as_uri(),message)
            with patch('svm_events.origin',side_effect=OSError('offline')):
                report(d,'final',message,discover=True)
            self.assertEqual((d/'event-final.txt').read_text(encoding='utf8'),message)
    def test_busy(self):
        for running,pending in [([1],[]),([],[1])]:
            with patch('urllib.request.build_opener') as opener:
                release_if_idle(lambda *_:dict(queue_running=running,queue_pending=pending))
                opener.assert_not_called()

if __name__=='__main__':unittest.main()
