"""Genera los iconos de la app (5 barras ascendentes: el Top 5). Uso: python tools/make_icons.py"""
from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "web" / "icons"
S = 1024


def draw(maskable: bool) -> Image.Image:
    im = Image.new("RGB", (S, S), (7, 9, 13))
    d = ImageDraw.Draw(im)
    if not maskable:  # el sistema recorta los maskable; los normales llevan su propio fondo redondeado
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle([0, 0, S - 1, S - 1], radius=230, fill=(10, 13, 19))
    inset = 0.22 if maskable else 0.16
    x0, x1, y1 = S * inset, S * (1 - inset), S * (1 - inset)
    n, gap = 5, S * 0.035
    w = (x1 - x0 - gap * (n - 1)) / n
    c0, c1 = (91, 140, 255), (47, 210, 122)
    for i in range(n):
        t = i / (n - 1)
        col = tuple(int(c0[k] + (c1[k] - c0[k]) * t) for k in range(3))
        h = (y1 - S * inset) * (0.32 + 0.68 * t)
        x = x0 + i * (w + gap)
        d.rounded_rectangle([x, y1 - h, x + w, y1], radius=w * 0.28, fill=col)
    cx, cy, r = x0 + 4 * (w + gap) + w / 2, y1 - (y1 - S * inset) - S * 0.07, S * 0.045
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 211, 107))
    return im


def save(im, name, size):
    im.resize((size, size), Image.LANCZOS).save(OUT / name)


OUT.mkdir(parents=True, exist_ok=True)
normal, mask = draw(False), draw(True)
save(normal, "icon-192.png", 192)
save(normal, "icon-512.png", 512)
save(mask, "icon-maskable-512.png", 512)
save(mask, "apple-touch-icon.png", 180)  # iOS no admite transparencia: usa el de fondo completo
print("iconos listos en", OUT)
