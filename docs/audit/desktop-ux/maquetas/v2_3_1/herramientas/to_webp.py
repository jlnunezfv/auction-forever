# Converts the PNG shots to WebP: images wider than 1600 px are downscaled by half; quality 78.
import sys, os
from PIL import Image
src, dst = sys.argv[1], sys.argv[2]
os.makedirs(dst, exist_ok=True); n = 0
for f in sorted(os.listdir(src)):
    if not f.endswith('.png'): continue
    im = Image.open(os.path.join(src, f)).convert('RGB')
    if im.width > 1600: im = im.resize((im.width // 2, im.height // 2), Image.LANCZOS)
    im.save(os.path.join(dst, f[:-4] + '.webp'), 'WEBP', quality=78, method=6); n += 1
print(n, 'webp written to', dst)
