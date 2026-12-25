"""Side-by-side before/after images: v2.2 left, v2.3 right, labelled. python3 componer.py <dir-with-pairs> <outdir>"""
import sys, os, glob
from PIL import Image, ImageDraw, ImageFont
src, out = sys.argv[1], sys.argv[2]; os.makedirs(out, exist_ok=True)
try: font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 22)
except Exception: font = ImageFont.load_default()
for a in sorted(glob.glob(os.path.join(src, "*_v22.png"))):
    b = a.replace("_v22.png", "_v23.png"); name = os.path.basename(a)[:-8]
    A, B = Image.open(a).convert("RGB"), Image.open(b).convert("RGB")
    H = max(A.height, B.height) + 40; W = A.width + B.width + 20
    C = Image.new("RGB", (W, H), (245, 245, 245)); d = ImageDraw.Draw(C)
    d.text((8, 8), "ANTES · v2.2 (159b0d6)", fill=(120, 40, 40), font=font); d.text((A.width + 28, 8), "DESPUÉS · v2.3", fill=(30, 100, 40), font=font)
    C.paste(A, (0, 40)); C.paste(B, (A.width + 20, 40))
    C.save(os.path.join(out, name + ".webp"), "WEBP", quality=82)
print("ok")
