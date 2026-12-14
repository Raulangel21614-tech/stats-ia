"""Puntos reales de la cara (ojos, cejas, boca y barbilla) en las fotos del Top 5, con el modelo de caras de Google
(MediaPipe Face Landmarker). Se calcula una vez por foto y se guarda en faces.json; la app los usa para que la cara
parpadee, mueva la boca y la cabeza. Si en una foto no se encuentra una cara, se guarda vacío y esa foto queda quieta.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from . import today
from .http import get

MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
MODEL = today.DATA / "models" / "face_landmarker.task"
FACES = today.OUT / "faces.json"
# índices de la malla de MediaPipe: ojo izquierdo/derecho (esquina ext., esquina int., párpado sup., párpado inf.),
# cejas (tres puntos), boca (comisuras, labio sup. e inf. por dentro, labio sup. e inf. por fuera) y barbilla
IDX = {"le": [33, 133, 159, 145], "re": [263, 362, 386, 374], "lb": [70, 105, 107], "rb": [300, 334, 336],
       "m": [61, 291, 13, 14, 0, 17], "chin": [152]}
KEEP = 300  # fotos guardadas como máximo


def _detector():
    import mediapipe as mp  # solo se carga cuando hay fotos nuevas
    if not MODEL.exists():
        MODEL.parent.mkdir(parents=True, exist_ok=True)
        MODEL.write_bytes(get(MODEL_URL, timeout=120).content)
    opts = mp.tasks.vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)), num_faces=1)
    return mp, mp.tasks.vision.FaceLandmarker.create_from_options(opts)


def points(det, mp, png: bytes) -> dict | None:
    """Puntos normalizados (0–1 del ancho y alto de la foto) o None si no hay una cara."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        f.write(png)
    try:
        res = det.detect(mp.Image.create_from_file(f.name))
    finally:
        Path(f.name).unlink(missing_ok=True)
    if not res.face_landmarks:
        return None
    lm = res.face_landmarks[0]
    return {k: [[round(lm[i].x, 4), round(lm[i].y, 4)] for i in ix] for k, ix in IDX.items()}


def refresh(top: list[dict]) -> dict:
    try:
        cache = json.loads(FACES.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        cache = {}
    cache.pop("_error", None)  # el motivo de un fallo anterior ya no vale
    new = [c["headshot"] for c in top if c.get("headshot") and c["headshot"] not in cache]
    if new:
        mp, det = _detector()
        for url in new:
            cache[url] = points(det, mp, get(url, timeout=30).content)
    cache = dict(list(cache.items())[-KEEP:])
    FACES.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    return {"fotos_nuevas": len(new), "con_cara": sum(1 for u in new if cache.get(u))}
