# Regenerate the social share card after changing cities or the tagline:
#   python scripts/og-card.py apps/website   (needs Pillow; uses Windows Segoe UI fonts)
"""Render the Click. social share card (1200x630) with Pillow."""
import sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont

root = sys.argv[1]
W, H = 1200, 630
img = Image.new("RGB", (W, H), "#070b2a")
px = img.load()
for y in range(H):
    for x in range(W):
        t = (x / W) * 0.6 + (y / H) * 0.4
        r = int(7 + (19 - 7) * t); g = int(11 + (24 - 11) * t); b = int(42 + (110 - 42) * t)
        px[x, y] = (r, g, b)

glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse((760, -220, 1380, 400), fill=(47, 60, 255, 120))
gd.ellipse((-200, 380, 420, 900), fill=(251, 191, 36, 55))
glow = glow.filter(ImageFilter.GaussianBlur(110))
img = Image.alpha_composite(img.convert("RGBA"), glow)

F = "C:/Windows/Fonts/"
bold = lambda s: ImageFont.truetype(F + "segoeuib.ttf", s)  # noqa: E731
semi = lambda s: ImageFont.truetype(F + "seguisb.ttf", s)  # noqa: E731
reg = lambda s: ImageFont.truetype(F + "segoeui.ttf", s)  # noqa: E731

d = ImageDraw.Draw(img)
icon = Image.open(f"{root}/public/brand/click-icon-192.png").convert("RGBA").resize((92, 92), Image.LANCZOS)
img.alpha_composite(icon, (80, 72))
d.text((190, 80), "click", font=bold(68), fill="#ffffff")
cw = d.textlength("click", font=bold(68))
d.text((190 + cw + 2, 80), ".", font=bold(68), fill="#fbbf24")

d.text((80, 225), "Everything you need.", font=bold(76), fill="#ffffff")
x = 80
for word, color in (("One ", "#ffffff"), ("Click.", "#8f9bff"), (" away.", "#ffffff")):
    d.text((x, 312), word, font=bold(76), fill=color)
    x += d.textlength(word, font=bold(76))

d.text((82, 432), "Food, groceries, rides, shopping, parcels, stays, shows and help at home,", font=reg(29), fill="#c7cff0")
d.text((82, 470), "from local businesses near you. All in one app.", font=reg(29), fill="#c7cff0")

# City pills
x = 80
d.text((x, 532), "LIVE IN", font=semi(22), fill="#8090b4")
x += d.textlength("LIVE IN", font=semi(22)) + 18
for city in ("Hyderabad", "Mumbai"):
    w = d.textlength(city, font=semi(24)) + 52
    d.rounded_rectangle((x, 522, x + w, 568), radius=23, fill=(34, 42, 112), outline=(84, 96, 178), width=2)
    d.ellipse((x + 18, 540, x + 28, 550), fill="#22c55e")
    d.text((x + 38, 527), city, font=semi(24), fill="#ffffff")
    x += w + 12
d.text((W - 80 - d.textlength("A startup by IFX Group", font=semi(22)), 532), "A startup by IFX Group", font=semi(22), fill="#fbbf24")

img.convert("RGB").save(f"{root}/public/brand/og-card.png", optimize=True)
print("ok")
