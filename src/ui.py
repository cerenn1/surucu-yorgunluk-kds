"""
ui.py — Ekran üstü bilgi katmanı (HUD) yardımcıları.

OpenCV'nin cv2.putText fonksiyonu Türkçe karakterleri (ş, ğ, ı, İ, ö, ü, ç)
çizemez. Bu yüzden metinler Pillow ile çizilir; her karede tek bir
dönüşüm yapılır ki performans düşmesin.
"""
import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


def draw_texts(frame: np.ndarray, items: list) -> np.ndarray:
    """
    items: [(metin, (x, y), (B, G, R), boyut), ...]  veya  (..., boyut, kontur_px)
    Tüm metinleri tek seferde Türkçe karakter destekli çizer. İsteğe bağlı
    kontur (siyah dış çizgi), renkli uyarı yazılarını her arka planda okunur yapar.
    """
    if not items:
        return frame
    img = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img)
    for text, (x, y), (b, g, r), size, *rest in items:
        stroke = rest[0] if rest else 0
        draw.text((x, y), text, font=_font(size), fill=(r, g, b),
                  stroke_width=stroke, stroke_fill=(0, 0, 0))
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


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
