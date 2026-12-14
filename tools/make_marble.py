"""Genera la textura de mármol blanco (estilo Carrara) del fondo de la app. Uso: python tools/make_marble.py"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from scipy.ndimage import gaussian_filter

S = 4096  # más que 4K: nítido en cualquier pantalla
K = S / 1200  # el dibujo se diseñó a 1200 px: escala los desenfoques para que se vea igual
rng = np.random.default_rng(7)  # semilla fija: la textura sale igual cada vez


def noise(sigma: float) -> np.ndarray:
    """Ruido suave: aleatorio desenfocado con gaussiana (sin los cuadros del reescalado)."""
    a = gaussian_filter(rng.random((S, S)), sigma * K, mode="wrap")
    return (a - a.mean()) / (a.std() + 1e-9)


def turb(sigma: float, octaves: int = 4) -> np.ndarray:
    return sum(noise(sigma / 2**i) / 1.8**i for i in range(octaves))


y, x = np.mgrid[0:S, 0:S] / S
img = np.full((S, S, 3), (246, 244, 240), float)
img -= (noise(120) * 5)[..., None]  # nubes grises muy suaves
# (ángulo, frecuencia, desorden, grosor, oscuridad): una veta principal diagonal y vetas secundarias finas
for ang, freq, power, width, dark in ((.75, 1.1, .5, .08, 30), (.6, 2.2, .6, .02, 13)):  # pocas vetas, suaves
    phase = (x * np.cos(ang) + y * np.sin(ang)) * freq * np.pi + turb(160) * power
    vein = np.exp(-(np.abs(np.sin(phase)) / width) ** 2)
    fade = np.clip(noise(110) * .6 + .55, 0, 1)  # la veta aparece y se desvanece como en la piedra real
    img -= (vein * fade * dark)[..., None] * np.array([1, 1, .97])
out = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.1 * K))
dest = Path(__file__).resolve().parents[1] / "web" / "img" / "marble-bg.jpg"
out.save(dest, quality=88, optimize=True, progressive=True)
print(dest, dest.stat().st_size // 1024, "KB")
