"""
config.py — Sistemin tüm sabit parametreleri tek yerde.

Sunum sırasında jüri "bu eşik neden bu değer?" diye sorduğunda
cevap verilecek tek dosya burasıdır.
"""
from pathlib import Path

# ---------------------------------------------------------------
# Klasörler
# ---------------------------------------------------------------
ROOT_DIR = Path(__file__).resolve().parent.parent
MODEL_DIR = ROOT_DIR / "models"
DATA_DIR = ROOT_DIR / "data"
LOG_DIR = ROOT_DIR / "logs"

MODEL_PATH = MODEL_DIR / "face_landmarker.task"
MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/face_landmarker/"
    "face_landmarker/float16/1/face_landmarker.task"
)
PROFILE_PATH = DATA_DIR / "driver_profiles.json"

# ---------------------------------------------------------------
# Kamera
# ---------------------------------------------------------------
CAMERA_INDEX = 0          # Dahili kamera genelde 0'dır
FRAME_WIDTH = 960
FRAME_HEIGHT = 540
WINDOW_NAME = "Sofor Yorgunluk Karar Destek Sistemi"

# ---------------------------------------------------------------
# Görüntü ön işleme (CLAHE)
# ---------------------------------------------------------------
CLAHE_CLIP_LIMIT = 2.0          # Kontrast sınırlaması (gürültü patlamasını önler)
CLAHE_TILE_GRID = (8, 8)        # Görüntü 8x8 bölgeye ayrılır
NIGHT_SIM_FACTOR = 0.30         # 'N' tuşu: parlaklığı %30'a düşürerek gece simülasyonu

# Ortalama parlaklık (0-255) sınıfları — ekranda anlık gösterilir
BRIGHTNESS_DARK = 70
BRIGHTNESS_BRIGHT = 190

# ---------------------------------------------------------------
# Kalibrasyon
# ---------------------------------------------------------------
CALIBRATION_SECONDS = 5.0
CALIBRATION_MIN_FRAMES = 30     # 5 sn'de en az bu kadar geçerli yüz karesi olmalı

# ---------------------------------------------------------------
# MediaPipe Face Landmarker (478 nokta) — landmark indeksleri
# Sıralama EAR formülündeki p1..p6 sırasıdır:
#   p1 = dış köşe, p4 = iç köşe, (p2,p6) ve (p3,p5) dikey çiftler
# ---------------------------------------------------------------
RIGHT_EYE_IDX = [33, 160, 158, 133, 153, 144]
LEFT_EYE_IDX = [362, 385, 387, 263, 373, 380]

# Ağız: köşeler (61, 291) + üç dikey çift
MOUTH_CORNERS = (61, 291)
MOUTH_VERTICAL_PAIRS = [(81, 178), (13, 14), (311, 402)]

# Kafa pozu (solvePnP) için kullanılan 6 nokta
POSE_LANDMARK_IDX = {
    "nose_tip": 1,
    "chin": 152,
    "eye_outer_img_left": 33,    # Sürücünün sağ gözü (görüntüde solda)
    "eye_outer_img_right": 263,  # Sürücünün sol gözü (görüntüde sağda)
    "mouth_img_left": 61,
    "mouth_img_right": 291,
}
