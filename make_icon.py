"""Build-only: writes icon.icns and icon.ico (git-ignored). Needs Pillow from requirements-build.txt."""
from PIL import Image, ImageDraw, ImageFont

S = 1024
img = Image.new("RGBA", (S, S), "#16161d")
d = ImageDraw.Draw(img)
d.ellipse((96, 96, S - 96, S - 96), fill="#ff5c39")
try:
    font = ImageFont.truetype("DejaVuSans-Bold.ttf", 300)
except OSError:
    font = ImageFont.load_default(size=300)  # ponytail: Pillow's bundled font, no system font hunting
d.text((S / 2, S / 2), "g2g", fill="white", font=font, anchor="mm")
img.save("icon.icns")
img.save("icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
