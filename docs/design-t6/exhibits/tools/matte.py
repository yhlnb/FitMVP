"""Alpha-matte the studio backdrop out of each exhibit, keeping soft shadows and translucent plastic."""
import sys
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageMath
import PIL
src, dst = sys.argv[1], sys.argv[2]
im = Image.open(src).convert("RGB").resize((1200, 1607), Image.Resampling.LANCZOS)
w, h = im.size
m = 12
# Backdrop estimate: blend of horizontal (left/right columns) and vertical (top/bottom rows) interpolation.
cols = Image.new("RGB", (2, h)); cols.paste(im.crop((m, 0, m + 1, h)), (0, 0)); cols.paste(im.crop((w - m - 1, 0, w - m, h)), (1, 0))
rows = Image.new("RGB", (w, 2)); rows.paste(im.crop((0, m, w, m + 1)), (0, 0)); rows.paste(im.crop((0, h - m - 1, w, h - m)), (0, 1))
bg = Image.blend(cols.resize((w, h), Image.Resampling.BILINEAR), rows.resize((w, h), Image.Resampling.BILINEAR), 0.5).filter(ImageFilter.GaussianBlur(24))
d = ImageChops.difference(im, bg).filter(ImageFilter.GaussianBlur(1.2))
r, g, b = d.split()
diff = ImageChops.lighter(ImageChops.lighter(r, g), b)
LO, HI = 5, 26
alpha = diff.point(lambda v: 0 if v <= LO else 255 if v >= HI else round((v - LO) * 255 / (HI - LO)))
# Interior pixels that happen to match the backdrop stay opaque: only backdrop connected to the border is cut.
small = diff.resize((300, 402)).point(lambda v: 255 if v <= 18 else 0)
for x in range(0, 300, 6):
    for y in (0, 401):
        if small.getpixel((x, y)) == 255: ImageDraw.floodfill(small, (x, y), 128)
for y in range(0, 402, 6):
    for x in (0, 299):
        if small.getpixel((x, y)) == 255: ImageDraw.floodfill(small, (x, y), 128)
interior = small.point(lambda v: 255 if v == 255 else 0).resize((w, h)).filter(ImageFilter.GaussianBlur(2))
alpha = ImageChops.lighter(alpha, interior)
# Un-premultiply against the backdrop so semi-transparent edges and shadows are not grey-fringed.
out = []
for P, B in zip(im.split(), bg.split()):
    out.append(ImageMath.lambda_eval(lambda a: a["convert"]( (a["P"] - a["B"]) * 255 / a["max"](a["A"], 1) + a["B"], "L"), P=P, B=B, A=alpha))
res = Image.merge("RGBA", (*[o.point(lambda v: max(0, min(255, v))) for o in out], alpha))
res.save(dst, quality=88, method=5)
print(dst)
