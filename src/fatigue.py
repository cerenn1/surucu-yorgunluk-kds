"""
fatigue.py — Faz 2: EMA filtresi, PERCLOS ve 0-100 Yorgunluk Risk Skoru.

Veri akışı (her kare):
  ham EAR/MAR/Pitch → EMA (yumuşatma) → kişisel bazal ile kıyas → bileşen (0-1)
  → ağırlıklı toplam × 100 = Yorgunluk Risk Skoru

PERCLOS = (gözün kapalı olduğu süre) / (pencere süresi), pencere = son 60 sn.
Süre-ağırlıklı hesaplanır; böylece FPS değişse bile sonuç tutarlıdır.
Modül zamanı dışarıdan (t, saniye) alır → kamerasız test edilebilir.
"""
from collections import deque
from dataclasses import dataclass

from . import config
from .calibration import DriverProfile


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


class EMAFilter:
    """Üstel hareketli ortalama: y_t = α·x_t + (1-α)·y_(t-1)."""

    def __init__(self, alpha: float = config.EMA_ALPHA):
        self.alpha = alpha
        self.value = None

    def update(self, x: float) -> float:
        self.value = x if self.value is None else self.alpha * x + (1 - self.alpha) * self.value
        return self.value

    def reset(self):
        self.value = None


class PerclosTracker:
    """Kayan pencerede (varsayılan 60 sn) göz kapalı kalma yüzdesi."""

    def __init__(self, window: float = config.PERCLOS_WINDOW_SEC,
                 max_gap: float = config.MAX_SAMPLE_GAP_SEC):
        self.window = window
        self.max_gap = max_gap
        self._samples = deque()      # (t, dt, kapalı_mı)
        self._closed_time = 0.0
        self._total_time = 0.0
        self._last_t = None

    def update(self, t: float, closed: bool) -> float:
        """Yeni kare ekler, güncel PERCLOS'u (0-1) döndürür."""
        if self._last_t is not None:
            dt = min(max(t - self._last_t, 0.0), self.max_gap)
            self._samples.append((t, dt, closed))
            self._total_time += dt
            if closed:
                self._closed_time += dt
        self._last_t = t
        # Pencere dışına çıkan örnekleri at
        while self._samples and self._samples[0][0] < t - self.window:
            _, dt, was_closed = self._samples.popleft()
            self._total_time -= dt
            if was_closed:
                self._closed_time -= dt
        return self.value

    @property
    def value(self) -> float:
        return self._closed_time / self._total_time if self._total_time > 1e-6 else 0.0

    @property
    def coverage(self) -> float:
        """Pencerenin şu ana kadar kaç saniyelik veriyle dolduğu."""
        return max(self._total_time, 0.0)

    def reset(self):
        self._samples.clear()
        self._closed_time = self._total_time = 0.0
        self._last_t = None


@dataclass
class FatigueState:
    ear: float            # EMA'lı EAR
    mar: float
    pitch: float
    eye_closed: bool
    perclos: float        # 0-1
    components: dict      # perclos/ear/mar/pitch → 0-1
    score: float          # 0-100
    level: str            # "DUSUK" | "ORTA" | "YUKSEK"
    closed_sec: float = 0.0         # Gözün kesintisiz kapalı kaldığı süre
    microsleep: bool = False        # Şu an mikro uyku sürüyor mu
    new_microsleep: bool = False    # Bu karede yeni mikro uyku başladı mı
    microsleep_count: int = 0
    yawning: bool = False
    new_yawn: bool = False
    yawn_count: int = 0             # Oturum toplamı
    recent_yawns: int = 0           # Son YAWN_WINDOW_SEC içindeki esneme


LEVEL_LABELS = {"DUSUK": "Düşük", "ORTA": "Orta", "YUKSEK": "Yüksek"}


def risk_level(score: float) -> str:
    if score >= config.RISK_RED:
        return "YUKSEK"
    if score >= config.RISK_YELLOW:
        return "ORTA"
    return "DUSUK"


class DurationEvent:
    """
    Bir koşul en az `min_sec` kesintisiz sürünce OLAY sayar (her kesintisiz süre bir kez).
    update() → (koşul_süresi, olay_aktif, yeni_olay)
    """

    def __init__(self, min_sec: float):
        self.min_sec = min_sec
        self.reset()

    def reset(self):
        self._since = None
        self._fired = False
        self.count = 0
        self.times = deque()          # olay başlangıç zamanları

    def update(self, t: float, condition: bool):
        if not condition:
            self._since, self._fired = None, False
            return 0.0, False, False
        if self._since is None:
            self._since = t
        duration = t - self._since
        active = duration >= self.min_sec
        new = active and not self._fired
        if new:
            self._fired = True
            self.count += 1
            self.times.append(t)
        return duration, active, new

    def recent(self, t: float, window: float) -> int:
        while self.times and self.times[0] < t - window:
            self.times.popleft()
        return len(self.times)


class FatigueMonitor:
    """Kişisel profile göre kare kare yorgunluk riski hesaplar."""

    def __init__(self, profile: DriverProfile):
        self.profile = profile
        self._ear = EMAFilter()
        self._mar = EMAFilter()
        self._pitch = EMAFilter()
        self.perclos = PerclosTracker()
        self.microsleep = DurationEvent(config.MICROSLEEP_SEC)
        self.yawn = DurationEvent(config.YAWN_MIN_SEC)
        self._mouth_open = False

    def reset(self, keep_counts: bool = False):
        """Filtreleri ve PERCLOS'u sıfırlar. keep_counts=True ise oturum olay sayaçları korunur."""
        for f in (self._ear, self._mar, self._pitch):
            f.reset()
        self.perclos.reset()
        self._mouth_open = False
        if keep_counts:
            self.microsleep.update(0.0, False)
            self.yawn.update(0.0, False)
        else:
            self.microsleep.reset()
            self.yawn.reset()

    def update(self, t: float, ear: float, mar: float, pitch: float) -> FatigueState:
        p = self.profile
        ear_s, mar_s, pitch_s = self._ear.update(ear), self._mar.update(mar), self._pitch.update(pitch)

        closed = ear_s < config.EYE_CLOSED_RATIO * p.ear_base
        perclos = self.perclos.update(t, closed)

        # Bileşenler (0 = risk yok, 1 = tam risk)
        warm = _clip01(self.perclos.coverage / config.PERCLOS_WARMUP_SEC)
        c_perclos = _clip01(perclos / config.PERCLOS_FULL) * warm
        ear_ratio = ear_s / max(p.ear_base, 1e-6)
        c_ear = _clip01((1.0 - ear_ratio) / (1.0 - config.EAR_RATIO_FULL))
        c_mar = _clip01((mar_s - p.mar_base) / max(config.MAR_YAWN - p.mar_base, 1e-6))
        c_pitch = _clip01((pitch_s - p.pitch_base - config.PITCH_DEADZONE_DEG)
                          / (config.PITCH_FULL_DEG - config.PITCH_DEADZONE_DEG))

        comps = {"perclos": c_perclos, "ear": c_ear, "mar": c_mar, "pitch": c_pitch}
        score = 100.0 * sum(config.RISK_WEIGHTS[k] * v for k, v in comps.items())
        level = risk_level(score)

        # Mikro uyku: kesintisiz göz kapanması ≥ 1.5 sn → anında Yüksek (ortalamada erimez)
        closed_sec, ms_active, ms_new = self.microsleep.update(t, closed)
        if ms_active:
            score, level = max(score, config.RISK_RED), "YUKSEK"

        # Esneme: histerezisli ağız açıklığı ≥ 1 sn; 5 dk'da ≥ 3 esneme → en az Orta
        if self._mouth_open:
            self._mouth_open = mar_s >= config.YAWN_MAR * config.YAWN_RELEASE_RATIO
        else:
            self._mouth_open = mar_s >= config.YAWN_MAR
        _, yawning, yawn_new = self.yawn.update(t, self._mouth_open)
        recent = self.yawn.recent(t, config.YAWN_WINDOW_SEC)
        if recent >= config.YAWN_WARN_COUNT and level == "DUSUK":
            score, level = max(score, config.RISK_YELLOW), "ORTA"

        return FatigueState(ear_s, mar_s, pitch_s, closed, perclos, comps, score, level,
                            closed_sec, ms_active, ms_new, self.microsleep.count,
                            yawning, yawn_new, self.yawn.count, recent)
