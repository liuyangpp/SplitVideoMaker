import json,sys,unittest
from pathlib import Path
from unittest.mock import MagicMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from session_title import rename

class SessionTitle(unittest.TestCase):
    def test_title_and_request(self):
        config=json.dumps({'url':'http://127.0.0.1:28894','password':'test'})
        opener=MagicMock()
        with patch('pathlib.Path.read_text',return_value=config),patch('urllib.request.build_opener',return_value=opener):
            self.assertEqual(rename('ses_f37fa8e18cd4Example','d31fb39c3cdc'), 'SVM-d31fb39c3cdc')
        request=opener.open.call_args.args[0]
        self.assertEqual(request.get_method(),'PATCH')
        self.assertEqual(json.loads(request.data),{'title':'SVM-d31fb39c3cdc'})
        self.assertTrue(request.full_url.endswith('/api/session/ses_f37fa8e18cd4Example'))

    def test_invalid_session(self):
        with self.assertRaises(ValueError):rename('ses_short','d31fb39c3cdc')
        with self.assertRaises(ValueError):rename('ses_f37fa8e18cd4Example','not-a-job')
