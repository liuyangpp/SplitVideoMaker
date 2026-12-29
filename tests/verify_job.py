"""Run with the media Python and a job directory to audit a real H3 job."""
import json,sys,hashlib
from pathlib import Path
import av,numpy as np
from PIL import Image

def read(path):
    return json.loads(path.read_text(encoding='utf8'))

def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def verify(d):
    spec=read(d/'profile.json')
    parts=read(d/'storyboard.json')
    assert spec['reference']==digest(d/'reference.png')
    if 'storyboard' in spec:assert spec['storyboard']==digest(d/'storyboard.json')
    node,key=spec['mapping']['prompt'].split('.',1)
    inode,ikey=spec['mapping']['image'].split('.',1)
    total=0
    for i,part in enumerate(parts):
        log=read(d/f'{i}.json')
        src=d/(f'{i-1}.png' if i else 'reference.png')
        assert log['source_sha256']==digest(src)
        assert log['graph'][node]['inputs'][key]==part['prompt']
        assert log['graph'][inode]['inputs'][ikey]==f'q08-{d.name}-{i}.png'
        assert read(d/f'{i}.ok')==[digest(src),digest(d/f'{i}.mp4'),digest(d/f'{i}.png')]
        with av.open(str(d/f'{i}.mp4')) as c:
            assert c.streams.audio and c.streams.video
            assert c.streams.video[0].average_rate==24
            print(i+1,log['id'],c.streams.audio[0].rate,'Hz')
        total+=part['frames']
    with av.open(str(d/'final.mp4')) as c:
        it=c.decode(video=0)
        first=next(it).to_image()
        error=float(np.abs(np.array(first,dtype=float)-np.array(Image.open(d/'reference.png'))).mean())
        assert error<10 and sum(1 for _ in it)+1==total
        assert abs(c.duration-1e6*total/24)<2500
    with av.open(str(d/'final.mp4')) as c:
        stream=c.streams.audio[0]
        assert stream.rate==48000 and stream.channels==2
        length=0
        peaks=[0.0]*len(parts)
        i,end=0,parts[0]['frames']*2000
        for f in c.decode(audio=0):
            x=f.to_ndarray()
            start=0
            while start<f.samples and i<len(parts):
                size=min(f.samples-start,end-length)
                peaks[i]=max(peaks[i],float(np.abs(x[:,start:start+size]).max()))
                start+=size
                length+=size
                if length==end:
                    i+=1
                    if i<len(parts):end+=parts[i]['frames']*2000
            length+=f.samples-start
        assert abs(length-total*2000)<=1024 and min(peaks)>1e-5
    print(total,'frames',length,'samples, first frame MAE',round(error,3),'peaks',peaks)

if __name__=='__main__':verify(Path(sys.argv[1]).resolve())
