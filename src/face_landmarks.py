"""
face_landmarks.py — MediaPipe Face Landmarker (478 nokta yüz ağı).

Model sıfırdan eğitilmez; Google'ın önceden eğitilmiş 'face_landmarker.task'
modeli kullanılır. Dosya yoksa ilk çalıştırmada otomatik indirilir.

Model, yüzü 478 adet 3B noktayla (468 yüz + 10 iris noktası) temsil eder.
Koordinatlar 0-1 arası normalize gelir; burada piksele çevrilir.
"""
import time
import urllib.request

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks import python as mp_tasks
from mediapipe.tasks.python import vision

from . import config

# Yüz ağı (tesselation) bağlantıları — çizim için
try:
    _TESSELATION = [(c.start, c.end) for c in
                    vision.FaceLandmarksConnections.FACE_LANDMARKS_TESSELATION]
except AttributeError:  # Çok eski MediaPipe sürümlerinde bulunmayabilir
    _TESSELATION = []
_TESSELATION_IDX = np.array(_TESSELATION, dtype=np.int32).reshape(-1, 2)


class ModelError(RuntimeError):
    """Yüz modeli indirilemedi / açılamadı. Mesaj kullanıcıya doğrudan gösterilir."""


def ensure_model(path=config.MODEL_PATH, url=config.MODEL_URL) -> str:
    """Model dosyası yoksa indirir, yolunu döndürür."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.stat().st_size == 0:
        print(f"Model indiriliyor: {url}")
        tmp = path.with_suffix(".part")
        try:
            urllib.request.urlretrieve(url, tmp)
            tmp.replace(path)               # yarım inen dosya modeli bozmasın
        except OSError as e:
            tmp.unlink(missing_ok=True)
            raise ModelError(
                f"Yüz modeli indirilemedi ({e}).\n"
                f"  • İnternet bağlantınızı kontrol edin, ya da\n"
                f"  • {url}\n    adresinden dosyayı indirip şuraya koyun: {path}") from None
        print(f"Model kaydedildi: {path} ({path.stat().st_size / 1e6:.1f} MB)")
    return str(path)


class FaceMeshDetector:
    """
    Video modunda çalışan Face Landmarker sarmalayıcısı.
    VIDEO modu, kareler arasında takip (tracking) yaparak daha hızlı ve
    kararlı sonuç verir; bunun için her kareye artan bir zaman damgası gerekir.
    """

    def __init__(self, model_path: str = None):
        model_path = model_path or ensure_model()
        # Türkçe karakterli yollarda (ör. 'Masaüstü') MediaPipe dosyayı açamaz;
        # bu yüzden modeli Python ile okuyup bellekten veriyoruz.
        try:
            with open(model_path, "rb") as f:
                model_buffer = f.read()
        except OSError as e:
            raise ModelError(f"Model dosyası okunamadı: {model_path} ({e})") from None
        options = vision.FaceLandmarkerOptions(
            base_options=mp_tasks.BaseOptions(model_asset_buffer=model_buffer),
            running_mode=vision.RunningMode.VIDEO,
            num_faces=1,
            min_face_detection_confidence=0.5,
            min_face_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        try:
            self._landmarker = vision.FaceLandmarker.create_from_options(options)
        except (RuntimeError, ValueError) as e:
            raise ModelError(f"Yüz modeli yüklenemedi ({e}).\n"
                             f"  • Dosya bozuk olabilir: {model_path} dosyasını silip tekrar çalıştırın "
                             "(otomatik yeniden indirilir).") from None
        self._t0 = time.monotonic()
        self._last_ts = -1

    def detect(self, frame_bgr: np.ndarray):
        """
        Yüz noktalarını döndürür.
        Dönüş: (478, 3) numpy dizisi -> [x_px, y_px, z]  ya da yüz yoksa None
        """
        h, w = frame_bgr.shape[:2]
        rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
        mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)

        # Zaman damgası milisaniye cinsinden ve kesin artan olmalı
        ts = int((time.monotonic() - self._t0) * 1000)
        if ts <= self._last_ts:
            ts = self._last_ts + 1
        self._last_ts = ts

        result = self._landmarker.detect_for_video(mp_image, ts)
        if not result.face_landmarks:
            return None

        lm = result.face_landmarks[0]
        return np.array([[p.x * w, p.y * h, p.z * w] for p in lm], dtype=np.float64)

    def close(self):
        self._landmarker.close()

    # Context manager desteği: with FaceMeshDetector() as det: ...
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def draw_face_mesh(frame: np.ndarray, landmarks: np.ndarray,
                   draw_tesselation: bool = True) -> None:
    """478 noktalı yüz ağını kare üzerine çizer (yerinde değiştirir)."""
    pts = landmarks[:, :2].astype(np.int32)

    if draw_tesselation and _TESSELATION:
        # ~2500 kenar tek polylines çağrısıyla ve kenar yumuşatmasız çizilir
        # (tek tek cv2.line + LINE_AA ~23 ms sürüyordu, böylece ~3 ms)
        cv2.polylines(frame, pts[_TESSELATION_IDX], False, (90, 200, 90), 1, cv2.LINE_8)
    else:
        for x, y in pts:
            cv2.circle(frame, (x, y), 1, (90, 200, 90), -1, cv2.LINE_AA)

    # Göz ve ağız noktalarını vurgula (EAR / MAR'ın hesaplandığı noktalar)
    for idx in config.RIGHT_EYE_IDX + config.LEFT_EYE_IDX:
        cv2.circle(frame, tuple(pts[idx]), 2, (0, 255, 255), -1, cv2.LINE_AA)
    mouth_idx = list(config.MOUTH_CORNERS) + [i for pair in config.MOUTH_VERTICAL_PAIRS for i in pair]
    for idx in mouth_idx:
        cv2.circle(frame, tuple(pts[idx]), 2, (255, 0, 255), -1, cv2.LINE_AA)
