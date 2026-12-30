import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import project,video
import json,sqlite3,errno

class Projects(unittest.TestCase):
    def test_installed(self):
        script=Path.cwd()/'.opencode/skills/SplitVideoMaker/scripts/video.py'
        self.assertEqual(project.installed(script),Path.cwd()/'SplitVideoMaker')
    def test_isolated(self):
        with tempfile.TemporaryDirectory() as t:
            a,b=[Path(t)/x for x in ('projectA','projectB')]
            a.mkdir()
            b.mkdir()
            job='0123456789ab'
            for root,txt in [(a,'A'),(b,'B')]:
                d=project.root_for(root)/job
                d.mkdir(parents=True)
                (d/'status.txt').write_text(txt)
                with patch('video.session_root',return_value=d.parent):
                    self.assertEqual(video.dispatch('进度 '+job,sid='ses_test'),txt)
            with self.assertRaises(ValueError):video.folder('../projectA')
    def test_unconnected(self):
        from graph import profile,DEFAULT
        with self.assertRaises(ValueError):profile({'mapping':dict(DEFAULT,prompt='missing.text')})

    def test_upload_and_mention(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('create table session_message(session_id text,type text,seq integer,data text)')
        frame=dict(mime='image/png',data='YWJj')
        db.execute("insert into session_message values('ses_test','user',1,?)",
                   (json.dumps(dict(files=[frame,dict(frame,mention={})])),))
        with patch('video.sqlite3.connect',return_value=db):
            self.assertEqual(video.attachment('ses_test'),b'abc')
            db.execute("insert into session_message values('ses_test','user',2,?)",
                       (json.dumps(dict(files=[frame,dict(frame,data='ZGVm')])),))
            with self.assertRaises(ValueError):video.attachment('ses_test')

    def test_accepted_worker_waits_for_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            busy=PermissionError(errno.EACCES,'locked')
            with patch('video.msvcrt.locking',side_effect=[busy]*12+[None]),patch('video.time.sleep') as nap:
                with video.locked(root,blocking=True):pass
                self.assertEqual(nap.call_count,12)
            with patch('video.msvcrt.locking',side_effect=busy):
                with self.assertRaises(ValueError):video.locked(root)

    def test_spawn_failure_updates_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=Path(tmp)
            (d/'status.txt').write_text('已提交',encoding='utf8')
            with patch('video.subprocess.Popen',side_effect=OSError('worker unavailable')):
                with self.assertRaises(RuntimeError):video.launch(d)
            self.assertIn('后台进程启动失败',(d/'status.txt').read_text(encoding='utf8'))
