import unittest,sys,tempfile,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from svm_events import result,segment,report
from job_control import release_if_idle
import renderer

class TestEvents(unittest.TestCase):
    def test_progress_and_final(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp).resolve()
            parts=[dict(scene=1,frames=48),dict(scene=1,frames=72)]
            self.assertIn('2/5 秒',segment(d,parts,0))
            self.assertIn((d/'0-preview.html').as_uri(),segment(d,parts,0))
            self.assertIn((d/'1-preview.html').as_uri(),segment(d,parts,1))
            page=(d/'0-preview.html').read_text(encoding='utf8')
            self.assertIn('src="0.mp4"',page)
            self.assertIn('video.volume=0.2',page)
            self.assertIn('type="range"',page)
            self.assertIn('2/2',segment(d,parts,1))
            with self.assertRaises(ValueError):result(d,parts)
            (d/'final.mp4').write_bytes(b'test')
            with patch('svm_events.time.time',return_value=130):
                self.assertIn('本段用时 30秒',segment(d,parts,0,100))
            (d/'timing.json').write_text(json.dumps({'started':100,'completed':3770}))
            message=result(d,parts)
            self.assertIn('总用时 1小时1分10秒',message)
            self.assertIn((d/'final.mp4').as_uri(),message)
            self.assertIn((d/'final-preview.html').as_uri(),message)
            with patch('svm_events.origin',side_effect=OSError('offline')):
                report(d,'final',message,discover=True)
            self.assertEqual((d/'event-final.txt').read_text(encoding='utf8'),message)
    def test_busy(self):
        for running,pending in [([1],[]),([],[1])]:
            with patch('urllib.request.build_opener') as opener:
                release_if_idle(lambda *_:dict(queue_running=running,queue_pending=pending))
                opener.assert_not_called()

    def test_failure_notification_contains_cause_and_recovery(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)/'012345abcdef'
            d.mkdir()
            (d/'reference.png').write_bytes(b'frame')
            (d/'profile.json').write_text(json.dumps({'reference':renderer.digest(d/'reference.png')}),encoding='utf8')
            (d/'storyboard.json').write_text('[]',encoding='utf8')
            with patch('renderer.directories',side_effect=TimeoutError('network')), patch('renderer.release_if_idle',return_value='未卸载'), patch('renderer.report') as notify:
                self.assertEqual(renderer.run(d,'',[],None,sid='ses_test'),'failed')
            message=notify.call_args.args[2]
            self.assertIn('准备任务',message)
            self.assertIn('超时',message)
            self.assertIn('避免重复生成',message)
            self.assertIn('[SVM] 继续 012345abcdef',message)
            self.assertEqual((d/'status.txt').read_text(encoding='utf8'),message)

if __name__=='__main__':unittest.main()
