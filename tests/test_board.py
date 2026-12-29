from pathlib import Path
import sys,unittest,json,tempfile,struct
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from board import parse
from graph import profile,build,DEFAULT

class Board(unittest.TestCase):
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
