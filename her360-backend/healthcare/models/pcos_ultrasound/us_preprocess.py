"""
HER360 PCOS ultrasound: preprocessing used by the app (v1).

Must stay identical to `prep_ours` in notebooks/pcos_ultrasound/HER360_PCOS_Ultrasound_Research.ipynb
(Step 7). tests/pcos_ultrasound/test_us_service.py checks this against the notebook's own code.

Shortcut-controlled steps: cut black borders -> centre square crop of the scan content (removes aspect ratio and
frame) -> 3x3 median filter (light speckle reduction) -> 2nd-98th percentile brightness normalisation -> resize.
"""
import io

import cv2
import numpy as np
from PIL import Image, ImageOps

MEAN, STD = 0.449, 0.226


def load_gray_bytes(data: bytes) -> np.ndarray:
    im = Image.open(io.BytesIO(data))
    im = ImageOps.exif_transpose(im)
    return np.asarray(im.convert("L"))


def colour_level(data: bytes) -> float:
    """Mean red-blue difference on a 64x64 thumbnail; ultrasound scans are near 0, phone photos are higher."""
    rgb = np.asarray(Image.open(io.BytesIO(data)).convert("RGB").resize((64, 64)), dtype=np.int16)
    return float(np.abs(rgb[..., 0] - rgb[..., 2]).mean())


def prep_ours(g: np.ndarray, img: int = 224) -> np.ndarray:
    m = g > 12
    rows, cols = np.where(m.mean(1) > 0.02)[0], np.where(m.mean(0) > 0.02)[0]
    if len(rows) > 10 and len(cols) > 10:
        g = g[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
    h, w = g.shape
    s = min(h, w)
    y, x = (h - s) // 2, (w - s) // 2
    g = g[y:y + s, x:x + s]
    g = cv2.medianBlur(g, 3)
    lo, hi = np.percentile(g, (2, 98))
    g = np.clip((g.astype(np.float32) - lo) / max(1.0, hi - lo) * 255, 0, 255).astype(np.uint8)
    return cv2.resize(g, (img, img), interpolation=cv2.INTER_AREA)


def to_tensor_array(a: np.ndarray) -> np.ndarray:
    """uint8 HxW -> float32 1x3xHxW, normalised exactly as in training."""
    x = a.astype(np.float32) / 255.0
    x = (x - MEAN) / STD
    return np.repeat(x[None, None], 3, axis=1)
