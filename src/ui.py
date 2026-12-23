"""
ui.py — Ekran üstü bilgi katmanı (HUD) yardımcıları.

OpenCV'nin cv2.putText fonksiyonu Türkçe karakterleri (ş, ğ, ı, İ, ö, ü, ç)
çizemez; metinler Pillow'un TrueType yazı tipiyle çizilir.

Performans: Pillow ile her karede tüm görüntüyü dönüştürüp metin çizmek bu
bilgisayarda kare başına ~60 ms tutuyordu (≈9 FPS). Bunun yerine her harf
(yazı tipi boyutu + kontur ile) yalnızca BİR KEZ Pillow ile maske olarak çizilir
ve önbelleğe alınır; sonraki karelerde metin, bu harf maskeleri NumPy ile
doğrudan karenin küçük bölgelerine harmanlanarak yazılır (~1 ms).
"""
from collections import OrderedDict

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont  # noqa: F401

# HUD renkleri (BGR) — tüm ekranlarda ortak
WHITE, GREEN, YELLOW, RED, CYAN, GRAY = ((255, 255, 255), (80, 220, 80), (0, 220, 255),
                                         (60, 60, 255), (255, 220, 0), (180, 180, 180))

_FONT_CANDIDATES = ["arial.ttf", "Arial.ttf", "segoeui.ttf", "DejaVuSans.ttf",
                    "/System/Library/Fonts/Supplemental/Arial.ttf",
                    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
_font_cache = {}


def _font(size: int):
    if size not in _font_cache:
        for name in _FONT_CANDIDATES:
            try:
                _font_cache[size] = ImageFont.truetype(name, size)
                break
            except OSError:
                continue
        else:
            _font_cache[size] = ImageFont.load_default()
    return _font_cache[size]


_glyph_cache = {}


def _glyph(ch: str, size: int, stroke: int):
    """
    Bir harfin maskeleri (önbellekli).
    Dönüş: (dolgu_maskesi, kontur_maskesi | None, sol, üst, ilerleme)  — maskeler float32 0-1.
    """
    key = (ch, size, stroke)
    g = _glyph_cache.get(key)
    if g is None:
        font = _font(size)
        advance = font.getlength(ch)
        l, t, r, b = font.getbbox(ch, stroke_width=stroke)
        w, h = max(r - l, 1), max(b - t, 1)
        fill_img = Image.new("L", (w, h), 0)
        ImageDraw.Draw(fill_img).text((-l, -t), ch, font=font, fill=255)
        stroke_mask = None
        if stroke:
            st_img = Image.new("L", (w, h), 0)
            ImageDraw.Draw(st_img).text((-l, -t), ch, font=font, fill=255,
                                        stroke_width=stroke, stroke_fill=255)
            stroke_mask = np.asarray(st_img, np.float32)[..., None] / 255.0
        g = (np.asarray(fill_img, np.float32)[..., None] / 255.0, stroke_mask, l, t, advance)
        _glyph_cache[key] = g
    return g


def _blend(frame: np.ndarray, mask: np.ndarray, x: int, y: int, color) -> None:
    """mask'ı (h, w, 1) verilen renkle (x, y) konumuna yerinde harmanlar; kenarlarda kırpar."""
    H, W = frame.shape[:2]
    h, w = mask.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, W), min(y + h, H)
    if x0 >= x1 or y0 >= y1:
        return
    m = mask[y0 - y:y1 - y, x0 - x:x1 - x]
    roi = frame[y0:y1, x0:x1]
    roi[:] = (roi * (1.0 - m) + np.asarray(color, np.float32) * m).astype(np.uint8)


_text_cache = OrderedDict()
_TEXT_CACHE_MAX = 2048


def _text_masks(text: str, size: int, stroke: int):
    """
    Bir metnin harf maskelerini tek maskede birleştirir (LRU önbellekli).
    Dönüş: (dolgu, kontur | None, dx, dy) — (dx, dy): maskenin metin noktasına göre kayması.
    """
    key = (text, size, stroke)
    hit = _text_cache.get(key)
    if hit is not None:
        _text_cache.move_to_end(key)
        return hit
    placed, pen = [], 0.0
    for ch in text:
        g = _glyph(ch, size, stroke)
        placed.append((g, int(round(pen)) + g[2], g[3]))
        pen += g[4]
    if not placed:
        return None
    x0 = min(px for _, px, _ in placed)
    y0 = min(py for _, _, py in placed)
    x1 = max(px + g[0].shape[1] for g, px, _ in placed)
    y1 = max(py + g[0].shape[0] for g, _, py in placed)
    fill = np.zeros((y1 - y0, x1 - x0, 1), np.float32)
    st = np.zeros_like(fill) if stroke else None
    for (gf, gs, *_), px, py in placed:
        h, w = gf.shape[:2]
        sl = (slice(py - y0, py - y0 + h), slice(px - x0, px - x0 + w))
        np.maximum(fill[sl], gf, out=fill[sl])
        if st is not None:
            np.maximum(st[sl], gs, out=st[sl])
    out = (fill, st, x0, y0)
    _text_cache[key] = out
    if len(_text_cache) > _TEXT_CACHE_MAX:
        _text_cache.popitem(last=False)
    return out


def draw_texts(frame: np.ndarray, items: list) -> np.ndarray:
    """
    items: [(metin, (x, y), (B, G, R), boyut), ...]  veya  (..., boyut, kontur_px)
    Metinleri Türkçe karakter destekli çizer (yerinde) ve kareyi döndürür. İsteğe bağlı
    kontur (siyah dış çizgi), renkli uyarı yazılarını her arka planda okunur yapar.
    (x, y) Pillow'daki gibi metnin sol-üst (ascender) noktasıdır.
    """
    for text, (x, y), color, size, *rest in items:
        masks = _text_masks(text, size, rest[0] if rest else 0)
        if masks is None:
            continue
        fill, st, dx, dy = masks
        if st is not None:
            _blend(frame, st, int(x) + dx, int(y) + dy, (0, 0, 0))
        _blend(frame, fill, int(x) + dx, int(y) + dy, color)
    return frame


def text_width(text: str, size: int) -> float:
    """Metnin piksel genişliği (HUD yerleşimi için)."""
    return _font(size).getlength(text)


def wrap_text(text: str, size: int, max_width: int) -> list:
    """Metni kelime sınırından, verilen genişliğe sığacak satırlara böler."""
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and text_width(trial, size) > max_width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def panel(frame: np.ndarray, x1: int, y1: int, x2: int, y2: int,
          color=(20, 20, 20), alpha: float = 0.55) -> None:
    """Yarı saydam arka plan kutusu (yerinde)."""
    overlay = frame.copy()
    cv2.rectangle(overlay, (x1, y1), (x2, y2), color, -1)
    cv2.addWeighted(overlay, alpha, frame, 1 - alpha, 0, dst=frame)


def progress_bar(frame: np.ndarray, x: int, y: int, w: int, h: int,
                 ratio: float, color=(0, 200, 255)) -> None:
    cv2.rectangle(frame, (x, y), (x + w, y + h), (80, 80, 80), -1)
    cv2.rectangle(frame, (x, y), (x + int(w * max(0.0, min(ratio, 1.0))), y + h), color, -1)
    cv2.rectangle(frame, (x, y), (x + w, y + h), (230, 230, 230), 1)
