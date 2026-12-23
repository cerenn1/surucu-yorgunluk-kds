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

# Oturum başı hızlı poz kalibrasyonu: kamera/oturuş her sürüşte değişebildiği için
# Pitch/Yaw/Roll bazalı her oturumda yeniden ölçülür (EAR/MAR bazalı korunur).
POSE_RECAL_SEC = 3.0
POSE_RECAL_MIN_FRAMES = 10      # 3 sn'de en az bu kadar yüz karesi
POSE_RECAL_MAX_STD_DEG = 6.0    # Ölçüm sırasında baş bundan fazla oynarsa ölçüm tekrarlanır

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

# ---------------------------------------------------------------
# FAZ 2 — PERCLOS ve Yorgunluk Risk Skoru (0-100)
# ---------------------------------------------------------------
EMA_ALPHA = 0.4                  # EMA yumuşatma katsayısı (1'e yakın = hızlı, gürültülü)

# PERCLOS (Percentage of Eye Closure): son N saniyede gözün kapalı kaldığı süre oranı
EYE_CLOSED_RATIO = 0.75          # Göz kapalı ⇔ EAR < 0.75 · EAR_base (kişiye göre bağıl eşik)
PERCLOS_WINDOW_SEC = 60.0
PERCLOS_WARMUP_SEC = 15.0        # Pencere dolana dek PERCLOS etkisi kademeli artar (sahte alarm önleme)
PERCLOS_FULL = 0.30              # PERCLOS ≥ %30 → bileşen skoru 1.0 (literatürde ≥0.28 uyuşukluk)
MAX_SAMPLE_GAP_SEC = 0.5         # Kareler arası boşluk bundan uzunsa tek örnek bu kadar sayılır

# Diğer bileşenlerin "tam risk" noktaları (0 → risk yok, 1 → tam risk)
EAR_RATIO_FULL = 0.60            # EAR, bazalın %60'ına düştüğünde bileşen = 1
MAR_YAWN = 0.60                  # MAR bu değere ulaşınca esneme sayılır (bileşen = 1)
PITCH_DEADZONE_DEG = 5.0         # Bazalden bu kadar öne eğilme normal sayılır
PITCH_FULL_DEG = 25.0            # Bazalden bu kadar öne düşme → bileşen = 1

# Ağırlıklar (toplam = 1.0)
RISK_WEIGHTS = {"perclos": 0.45, "ear": 0.20, "mar": 0.15, "pitch": 0.20}

# Seviye sınırları (skor 0-100)
RISK_YELLOW = 35.0
RISK_RED = 65.0

# Olay tabanlı yorgunluk göstergeleri (skor ortalamasında erimesinler diye ayrı izlenir)
MICROSLEEP_SEC = 1.5             # Göz bu kadar kesintisiz kapalı → MİKRO UYKU: seviye anında Yüksek
YAWN_MAR = 0.50                  # MAR bu değeri aşınca esneme adayı (konuşma ~0.1-0.3)
YAWN_RELEASE_RATIO = 0.7         # Histerezis: MAR < 0.7·YAWN_MAR olunca esneme biter
YAWN_MIN_SEC = 1.0               # Ağız en az bu kadar açık kalmalı (konuşma/gülmeyi eler)
YAWN_WINDOW_SEC = 300.0          # Son 5 dk'daki esnemeler sayılır
YAWN_WARN_COUNT = 3              # 5 dk'da bu kadar esneme → seviye en az Orta

# ---------------------------------------------------------------
# FAZ 3 — Dikkat dağınıklığı (Yaw / Pitch, kişisel bazale göre)
# ---------------------------------------------------------------
YAW_AWAY_DEG = 25.0              # Bazalden bu kadar yana dönüş → "yoldan göz ayırma" adayı
PITCH_DOWN_DEG = 20.0            # Bazalden bu kadar aşağı eğilme → "aşağı bakma" adayı
AWAY_MIN_SEC = 2.0               # Yan bakış bu süreyi aşarsa olay sayılır
DOWN_MIN_SEC = 2.0               # Aşağı bakış bu süreyi aşarsa olay sayılır
DISTRACT_FULL_SEC = 5.0          # Kesintisiz dağınıklık bu süreye ulaşınca anlık bileşen = 1
DISTRACT_WINDOW_SEC = 60.0       # Dağınıklık oranı penceresi
DISTRACT_RATIO_FULL = 0.30       # Pencerenin %30'u dağınıksa orana bağlı bileşen = 1
DISTRACT_WEIGHTS = {"current": 0.6, "ratio": 0.4}
DISTRACT_YELLOW = 35.0
DISTRACT_RED = 65.0

# ---------------------------------------------------------------
# FAZ 4 — Uyarılar ve Şoför Vardiya Değişimi Önerisi
# (müzik YOK: yalnızca kısa otomotiv tipi bip/alarm + kısa sesli mesaj)
# ---------------------------------------------------------------
ALERT_HOLD_SEC = 1.5             # Sarı seviye bu süre kesintisiz sürerse uyarı verilir (titremeyi önler)
ALERT_HOLD_RED_SEC = 0.75        # Kırmızı için daha kısa bekleme: skor zaten 60 sn'lik PERCLOS'a dayanır,
                                 # tekrarı cooldown sınırlar; kırmızıda her saniye önemli
                                 # (mikro uyku ve yüz kaybı hiç beklemez, kendi süre şartları vardır)
ALERT_YELLOW_COOLDOWN_SEC = 12.0 # Aynı seviyedeki sarı uyarı tekrarı arası
ALERT_RED_COOLDOWN_SEC = 6.0     # Kırmızı uyarı tekrarı arası
ALERT_SOUND_ENABLED = True       # False: sessiz mod (yalnızca ekran/log)
ALERT_VOICE_ENABLED = True       # False: yalnızca bip, konuşma yok
TTS_LANGUAGE = "tr-TR"           # Sesli mesaj dili: önce bu dildeki Windows sesi (ör. Microsoft Tolga) seçilir
TTS_RATE = 1                     # SAPI konuşma hızı (−10…10); pyttsx3'e düşülürse 175 kelime/dk

# Kademeli alarm (mikro uyku sürdükçe, yani gözler kapalı kaldıkça şiddetlenir)
#   1. aşama: mikro uyku anında orta şiddette aralıklı bip + sesli mesaj
#   2. aşama: ALARM_STAGE2_SEC sonra hâlâ kapalıysa daha yüksek ve sık bip
#   3. aşama: ALARM_STAGE3_SEC sonra hâlâ kapalıysa en yüksek şiddette aralıksız düz ton; gözler açılınca durur
ALARM_STAGE2_SEC = 1.5           # mikro uyku başlangıcından itibaren (göz toplam ~3 sn kapalı)
ALARM_STAGE3_SEC = 3.0           # (göz toplam ~4.5 sn kapalı)
# Aşama başına ses şiddeti (WAV genliği, 0–1; sistem ses düzeyine göre bağıldır) — winsound.Beep şiddeti
# değiştiremediği için alarm numpy ile bellekte WAV olarak üretilir ve PlaySound ile döngüde çalınır
ALARM_GAIN = {1: 0.40, 2: 0.70, 3: 1.0}
ALARM_FREQ_HZ = 1000             # Üç aşamada da sabit, tek frekanslı kokpit bip tonu (siren yok, aşırı tiz değil)
ALARM_BEEP_MS = {1: (200, 600), 2: (150, 150)}   # (bip, ara) ms — aşama arttıkça ara kısalır; 3: aralıksız
VOICE_REPEAT_SEC = 20.0          # Aynı sesli mesaj bu süre içinde tekrar okunmaz (bip yine çalar)
VOICE_QUIET_AFTER_RED_SEC = 15.0 # Kırmızıdan (mikro uyku) çıkınca bu süre daha düşük seviye mesajı okunmaz:
                                 # göz açılınca PERCLOS hâlâ yüksek → sarıya düşer; sürücü üst üste konuşma duymasın

ALERT_MSG_YELLOW = "Lütfen yola odaklanın"                    # dikkat dağınıklığı (sarı)
# Yorgunlukta seviyeye göre yönlendirici mesajlar (yalnızca "mola verin" yerine ne zaman/nerede)
ALERT_MSG_YELLOW_FATIGUE = "Yorgunluk tespit edildi, en geç 30 dakika içinde en yakın güvenli yerde mola verin"
ALERT_MSG_RED = "Yüksek yorgunluk, en yakın güvenli yerde hemen mola verin"
ALERT_MSG_MICROSLEEP = "Uyuklama tespit edildi, gözlerinizi açın ve ilk güvenli yerde durun"
ALERT_MSG_RED_ATTENTION = "Tehlikeli dikkat dağınıklığı, yola odaklanın"
ALERT_MSG_FACE_LOST = "Yüz algılanamıyor, lütfen yola bakın"
FACE_LOST_ALERT_SEC = 3.0        # Yüz bu kadar kesintisiz görülemezse sarı uyarı
                                 # (baş tamamen çevrildi/düştü ya da ortam çok karanlık)
CAMERA_LOST_SEC = 3.0            # Kameradan bu kadar kare gelmezse bir kez yeniden bağlanılır

# Şoför vardiya değişimi önerisi — DEMO İÇİN bu değerleri küçültün (ör. SHIFT_MAX_DRIVE_SEC = 90)
SHIFT_MAX_DRIVE_SEC = 4.5 * 3600 # Kesintisiz sürüş üst sınırı (AB mevzuatı: 4,5 saat)
SHIFT_WINDOW_SEC = 600.0         # Tekrarlayan uyarılar için bakılan pencere (10 dk)
# Kademeli öneri (pencere içindeki uyarılara göre). 2 şoförlü otobüste vardiya saatleri bellidir,
# anında değişim her zaman mümkün değildir: değişim yalnızca kritik/tekrarlayan durumda önerilir.
SHIFT_TIER1_RED, SHIFT_TIER1_TOTAL = 2, 3     # 1: kısa mola / sürücü takibi
SHIFT_RED_COUNT = 3                           # 2: dinlenme + yedek şoför hazırlığı (kırmızı)
SHIFT_ALERT_COUNT = 6                         #    ... veya toplam uyarı
SHIFT_TIER3_RED, SHIFT_TIER3_MICROSLEEP = 5, 2   # 3: şoför değişimi (kırmızı veya mikro uyku sayısı)
SHIFT_REPEAT_SEC = 120.0         # Öneri ekranda/seste bu aralıkla yinelenir
ALERT_MSG_SHIFT_TIER = {
    1: "Kısa mola / sürücü takibi önerilir",
    2: "İlk güvenli durakta dinlenme ve yedek şoför hazırlığı önerilir",
    3: "Şoför değişimi önerilir",
}
ALERT_MSG_SHIFT = ALERT_MSG_SHIFT_TIER[3]

# ---------------------------------------------------------------
# FAZ 5 — Sürüş kaydı (CSV) ve Sürücü Güvenlik Karnesi
# ---------------------------------------------------------------
LOG_INTERVAL_SEC = 0.5           # Normal satır aralığı; uyarı/olay anları her zaman yazılır
PDF_AUTO_REPORT = True           # Oturum bitince logs/ altına PDF Sürücü Güvenlik Raporu üret
EVAL_TOLERANCE_SEC = 1.0         # Doğrulama: etiket bitişinden sonra bu kadar içinde gelen tespit de TP sayılır
# Karne cezaları (100'den düşülür, her biri üst sınırlı)
SCORE_PENALTY = {
    "mean_fatigue":   (0.5, 30),  # ortalama yorgunluk skoru × 0.5, en fazla 30 puan
    "red_time_pct":   (1.0, 25),  # kırmızı seviyede geçen süre yüzdesi × 1.0, en fazla 25
    "red_alerts":     (5.0, 20),  # her kırmızı uyarı 5 puan, en fazla 20
    "yellow_alerts":  (1.5, 10),  # her sarı uyarı 1.5 puan, en fazla 10
    "distractions":   (2.0, 15),  # her dikkat dağınıklığı olayı 2 puan, en fazla 15
    "microsleeps":    (10.0, 30), # her mikro uyku 10 puan, en fazla 30 (en kritik olay)
    "yawns":          (1.0, 5),   # her esneme 1 puan, en fazla 5
}
