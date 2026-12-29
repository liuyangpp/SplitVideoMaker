from pathlib import Path
from PIL import Image,ImageOps
import io,sys,math
try:
 raw=sys.stdin.buffer.read()
 with Image.open(io.BytesIO(raw),formats=['PNG','JPEG','WEBP']) as src:
  if src.width*src.height>40000000 or getattr(src,'is_animated',False):
   raise ValueError()
  img=ImageOps.exif_transpose(src).convert('RGBA')
  ratio=img.width/img.height
  if not 0.33<=ratio<=3:raise ValueError()
  w,h=[round(math.sqrt(400000*r)/32)*32 for r in (ratio,1/ratio)]
  bg=Image.new('RGB',img.size,'white')
  bg.paste(img,mask=img.getchannel('A'))
  bg.resize((w,h),Image.Resampling.LANCZOS).save('reference.png')
except Exception:
 sys.exit(1)
