"""
preprocessing.py — Işık/kontrast normalizasyonu (CLAHE) ve gece simülasyonu.

Neden CLAHE?
  Klasik histogram eşitleme tüm görüntüye tek bir dönüşüm uygular; gece
  sürüşünde yüzün bir kısmı farla aydınlanırken kalan kısmı karanlık kalır.
  CLAHE görüntüyü küçük bölgelere (tile) ayırıp her bölgede ayrı eşitleme
  yapar ve kontrastı 'clip limit' ile sınırlar. Böylece gürültü
  büyütülmeden göz ve ağız bölgesi belirginleşir.

Neden sadece L kanalı?
  Görüntü LAB uzayına çevrilir; L = parlaklık, A/B = renk. CLAHE yalnızca
  L kanalına uygulanınca renkler bozulmaz, sadece aydınlık düzeltilir.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from . import config


@dataclass
class BrightnessInfo:
    before: float   # CLAHE öncesi ortalama parlaklık (0-255)
    after: float    # CLAHE sonrası ortalama parlaklık (0-255)
    label: str      # "Karanlık" / "Normal" / "Aşırı Parlak"


class LightingEnhancer:
    """CLAHE tabanlı ışık iyileştirici. Nesne bir kez oluşturulur, her karede çağrılır."""

    def __init__(self,
                 clip_limit: float = config.CLAHE_CLIP_LIMIT,
                 tile_grid: tuple = config.CLAHE_TILE_GRID):
        self.clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid)
        self.enabled = True

    @staticmethod
    def mean_brightness(frame_bgr: np.ndarray) -> float:
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)
        return float(gray.mean())

    @staticmethod
    def classify(brightness: float) -> str:
        if brightness < config.BRIGHTNESS_DARK:
            return "Karanlık"
        if brightness > config.BRIGHTNESS_BRIGHT:
            return "Aşırı Parlak"
        return "Normal"

    def apply(self, frame_bgr: np.ndarray):
        """Kareyi iyileştirir. (iyileştirilmiş_kare, BrightnessInfo) döndürür."""
        before = self.mean_brightness(frame_bgr)

        if self.enabled:
            lab = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2LAB)
            l, a, b = cv2.split(lab)
            l_eq = self.clahe.apply(l)
            out = cv2.cvtColor(cv2.merge((l_eq, a, b)), cv2.COLOR_LAB2BGR)
        else:
            out = frame_bgr

        after = self.mean_brightness(out)
        return out, BrightnessInfo(before, after, self.classify(before))


def simulate_night(frame_bgr: np.ndarray,
                   factor: float = config.NIGHT_SIM_FACTOR) -> np.ndarray:
    """
    Gece sürüşü simülasyonu: parlaklığı düşürür ve sensör gürültüsü ekler.
    Sunumda CLAHE'nin etkisini canlı göstermek için kullanılır ('N' tuşu).
    """
    dark = cv2.convertScaleAbs(frame_bgr, alpha=factor, beta=0)
    noise = np.random.normal(0, 4, frame_bgr.shape).astype(np.int16)
    return np.clip(dark.astype(np.int16) + noise, 0, 255).astype(np.uint8)
