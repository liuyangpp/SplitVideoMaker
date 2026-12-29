import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import project,video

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
