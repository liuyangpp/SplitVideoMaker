from pathlib import Path
import sys,unittest,json,tempfile,struct
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from board import parse
from graph import profile,build,DEFAULT

class Board(unittest.TestCase):
    def test_shared_rule_follows_camera_label(self):
        wrapped=json.dumps({'svm_shared':'保持服饰。','svm_story':'分镜 1 (0–10 秒)\n镜头描述：海面\n声音描述：风声\n分镜 2 (10–20 秒)\n镜头描述: 远山'},ensure_ascii=False)
        parts=parse(wrapped)
        self.assertEqual(parts[0]['prompt'],'\n镜头描述：保持服饰。\n海面\n声音描述：风声')
        self.assertEqual(parts[1]['prompt'],'\n镜头描述:保持服饰。\n远山')
        plain=parse(json.dumps({'svm_shared':'规则','svm_story':'第一镜2秒：湖面'},ensure_ascii=False))
        self.assertEqual(plain[0]['prompt'],'规则\n湖面')

    def test_exact(self):
        prompt='  雨，然后晴。旁白：“还有3秒。”\nPush in.  '
        parts=parse(json.dumps([dict(duration=61,prompt=prompt)]))
        self.assertEqual([p['scene'] for p in parts],[1,1])
        self.assertEqual(sum(p['frames'] for p in parts),1464)
        self.assertTrue(all(p['prompt']==prompt for p in parts))
        self.assertEqual(len(parse('10秒：雨，然后晴')),1)
    def test_text(self):
        p=parse('每镜10秒，第一镜：太阳 第二镜：湖水')
        self.assertEqual([(x['prompt'],x['frames']) for x in p],[('太阳',240),('湖水',240)])
        self.assertEqual(parse('分镜 1 (0-10s): A。分镜 2 (10-20s): B。')[1]['prompt'],'B。')
    def test_invalid(self):
        for q in ['','第一镜2秒：水 第二镜：山','第一镜2秒：','第一镜：水','[]','第一镜0-3秒：水 第二镜4-5秒：天','[{"duration":601,"prompt":"a"}]']:
            with self.assertRaises(ValueError,msg=q):parse(q)
    def test_mapping(self):
        with tempfile.TemporaryDirectory() as td:
            src=Path(td)/'im.png'
            src.write_bytes(bytes(16)+struct.pack('>II',832,480))
            spec=profile({})
            self.assertEqual(spec['graph']['130']['inputs']['audio'],['906',0])
            self.assertEqual(spec['graph']['906']['inputs']['vae'],['120',0])
            spec['graph']['777']=spec['graph'].pop('1')
            spec['graph']['131']['inputs']['prompt']=['777',0]
            file=Path(td)/'api.json'
            file.write_text(json.dumps(spec['graph']))
            conf=dict(workflow=file,mapping=dict(DEFAULT,prompt='777.value'))
            g=build(profile(conf),parse('2秒：雪。')[0],0,src,'abc',42)
            self.assertEqual(g['777']['inputs']['value'],'雪。')
            self.assertEqual(g['905']['inputs']['image'],'abc.png')
            with self.assertRaises(ValueError):profile(dict(workflow=file))
