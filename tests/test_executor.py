import unittest,sys,tempfile,struct
from pathlib import Path
from unittest.mock import Mock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import video,renderer
from board import parse
from graph import profile

class Executor(unittest.TestCase):
    def test_explicit_and_random_seed_are_saved(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            def normalize(args,cwd,**kwargs):
                (cwd/'reference.png').write_bytes(b'frame')
                return Mock(returncode=0)
            with patch('video.session_root',return_value=root),patch('video.api',return_value={'queue_running':[],'queue_pending':[]}),patch('video.subprocess.run',side_effect=normalize),patch('video.launch',return_value='ok'),patch('video.rename'):
                video.dispatch('第一镜2秒：湖面',b'frame',sid='ses_test',seed=591061427)
                video.dispatch('第一镜2秒：湖面',b'frame',sid='ses_test')
            import json
            seeds=[json.loads(p.read_text(encoding='utf8'))['seed'] for p in root.glob('*/profile.json')]
            self.assertIn(591061427,seeds)
            self.assertEqual(len(seeds),2)
            self.assertTrue(all(0<=x<=999999999999999 for x in seeds))
            with self.assertRaises(ValueError):video.dispatch('第一镜2秒：湖面',b'frame',seed=-1)

    def test_no_image_no_service_use(self):
        with patch('video.urllib.request.build_opener') as probe,patch('video.api') as api:
            with self.assertRaises(ValueError):video.dispatch('第一镜2秒：湖水')
            probe.assert_not_called()
            api.assert_not_called()
    def test_create_with_unavailable_chat_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            def normalize(args,cwd,**kwargs):
                (cwd/'reference.png').write_bytes(b'frame')
                return Mock(returncode=0)
            with patch('video.ROOT',root),patch('video.session_root',return_value=root),patch.dict(video.settings,{'model_port':0}),patch('video.api',return_value={'queue_running':[],'queue_pending':[]}) as api,patch('video.subprocess.run',side_effect=normalize),patch('video.launch',return_value='ok'),patch('video.rename') as rename:
                self.assertEqual(video.dispatch('第一镜2秒：湖水',b'frame',sid='ses_test'),'ok')
                api.assert_called_once_with('queue')
                args=rename.call_args.args
                self.assertEqual(args[0],'ses_test')
                self.assertRegex(args[1],r'^[a-f0-9]{12}$')
                self.assertTrue((root/args[1]/'storyboard.json').is_file())

    def test_paths(self):
        api=lambda _:dict(system=dict(argv=['--input-directory','input','--output-directory','render']))
        with patch.dict(renderer.settings,{'output':'jobs'},clear=True):
            self.assertEqual(renderer.directories(api)[1],Path('render').resolve())
    def test_receipt_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            (d/'reference.png').write_bytes(bytes(16)+struct.pack('>II',832,480))
            tag='q08-'+d.name+'-0'
            p=parse('2秒：湖面。')[0]
            spec=dict(profile({}),seed=17)
            submitted=[]
            def server(path,data=None):
                if path=='queue':return dict(queue_running=[],queue_pending=[])
                if path=='prompt':
                    submitted.append(data)
                    self.assertEqual(data['prompt']['1']['inputs']['value'],'湖面。')
                    raise TimeoutError('lost POST response')
                self.assertEqual(path,'history/'+submitted[0]['prompt_id'])
                return {submitted[0]['prompt_id']:dict(status=dict(status_str='success'),
                        outputs={'92':{'images':[dict(filename=tag+'.mp4',subfolder='')]}})}
            with self.assertRaises(TimeoutError):renderer.render(d,0,p,spec,server,d,d)
            (d/(tag+'.mp4')).write_bytes(b'video')
            with patch('renderer.subprocess.run',side_effect=lambda *a,**k:(d/'0.png').write_bytes(b'end')):
                self.assertTrue(renderer.render(d,0,p,spec,server,d,d))
                self.assertFalse(renderer.render(d,0,p,spec,server,d,d))
            self.assertEqual(len(submitted),1)
    def test_bound_retry(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            (d/'reference.png').write_bytes(bytes(16)+struct.pack('>II',832,480))
            sent=[]
            def server(path,data=None):
                if path=='queue':return dict(queue_pending=[],queue_running=[])
                if path=='prompt':
                    sent.append(data['prompt_id'])
                    return data
                return {sent[-1]:dict(status=dict(status_str='error'))}
            with self.assertRaises(RuntimeError):
                renderer.render(d,0,parse('2秒：远山')[0],dict(profile({}),seed=1),server,d,d)
            self.assertEqual(len(set(sent)),2)
    def test_busy_reconnect(self):
        api=Mock(side_effect=[{},dict(queue_running=[[1,'known']],queue_pending=[])])
        self.assertIsNone(renderer.reconcile(api,'known'))
        self.assertEqual(api.call_count,2)

    def test_continue_direct(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)/'0123456789ab'
            d.mkdir()
            (d/'profile.json').write_text('{}')
            for name in ['继续','续作','恢复']:
                (d/'stop.request').touch()
                with patch('video.session_root',return_value=d.parent),patch('video.urllib.request.build_opener') as probe,patch('video.api',return_value={}),patch('video.resume_progress',return_value='进度'),patch('video.launch',return_value='ok') as launch:
                    self.assertEqual(video.dispatch(name+' '+d.name,sid='ses_test'),'进度\n\nok')
                    probe.assert_not_called()
                    launch.assert_called_once_with(d,'ses_test')
                    self.assertFalse((d/'stop.request').exists())
            (d/'stop.request').touch()
            with patch('video.session_root',return_value=d.parent),patch('video.api',side_effect=OSError):
                with self.assertRaises(OSError):video.dispatch('继续 '+d.name,sid='ses_test')
            self.assertTrue((d/'stop.request').exists())

    def test_resume_progress_validates_completed_parts(self):
        with tempfile.TemporaryDirectory() as temp:
            d=Path(temp)
            renderer.save(d,'storyboard.json',[{'scene':1},{'scene':2},{'scene':3}])
            (d/'reference.png').write_bytes(b'reference')
            for i in range(2):
                (d/f'{i}.mp4').write_bytes(b'video')
                (d/f'{i}.png').write_bytes(b'frame')
                source=d/(f'{i-1}.png' if i else 'reference.png')
                renderer.save(d,f'{i}.ok',[renderer.digest(source),renderer.digest(d/f'{i}.mp4'),renderer.digest(d/f'{i}.png')])
            self.assertIn('已校验 2/3 段，预计从第 3 段（第 3 镜）',video.resume_progress(d))
            (d/'1.mp4').write_bytes(b'changed')
            self.assertIn('已校验 1/3 段，预计从第 2 段',video.resume_progress(d))
