from pathlib import Path
from unittest.mock import patch
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import bridge

class Bridge(unittest.TestCase):
    def test_raw_forward(self):
        q='第一镜2秒：白色文字。第二镜2秒：男声说：“出发。”'
        parts=[dict(type='text',text='<skill_content name="SplitVideoMaker">details</skill_content>'),
               dict(type='text',text='[分镜视频] '+q),
               dict(type='image_url',image_url=dict(url='data:image/png;base64,YWJj'))]
        routed=bridge.skill_request([dict(role='user',content=parts)])
        content=routed[0]['content']
        with patch('bridge.model') as llm,patch('bridge.context',return_value='ses_sample'),patch('bridge.dispatch') as submit:
            bridge.render(content[0]['text'][6:].strip(),content+[parts[2]])
            submit.assert_called_once_with(q,b'abc','ses_sample')
            llm.assert_not_called()
    def test_no_external_image_or_multiple(self):
        item=dict(type='image_url',image_url=dict(url='https://example.invalid/image.png'))
        for content in [[item],[item,item]]:
            with self.assertRaises(ValueError):bridge.render('第一镜2秒：水',content)
    def test_progress_no_model(self):
        self.assertIn('没有找到',bridge.progress_reply([dict(role='user',content='[分镜视频] 进度 aaaaaaaaaaaa')]))
