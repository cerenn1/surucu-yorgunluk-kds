"""
attention.py — Faz 3: Pitch/Yaw ile dikkat dağınıklığı tespiti.

  Yoldan göz ayırma : |Yaw - Yaw_base|  > YAW_AWAY_DEG   süresi ≥ AWAY_MIN_SEC
  Aşağı bakma       : Pitch - Pitch_base > PITCH_DOWN_DEG süresi ≥ DOWN_MIN_SEC
                      (telefon / kucağa bakma / baş düşmesi)

Eşikler kişisel bazal açıya göre ölçülür; sürücünün oturuşu değişse de bozulmaz.
Dikkat Dağınıklığı Skoru (0-100) = 100 · (0.6·anlık_süre_bileşeni + 0.4·60sn_oran_bileşeni)
Zaman dışarıdan (t) verilir → kamerasız test edilebilir.
"""
from collections import deque
from dataclasses import dataclass

from . import config
from .calibration import DriverProfile
from .fatigue import EMAFilter, _clip01

AWAY, DOWN = "YOLDAN_GOZ_AYIRMA", "ASAGI_BAKMA"
KIND_LABELS = {AWAY: "Yoldan göz ayırma", DOWN: "Aşağı bakma", None: "Dikkatli"}


@dataclass
class AttentionState:
    yaw_delta: float
    pitch_delta: float
    kind: str             # AWAY | DOWN | None (anlık dağınıklık türü, süreden bağımsız)
    duration: float       # Aynı türde kesintisiz geçen süre (sn)
    event_active: bool    # Süre eşiği aşıldı mı (uyarıya konu olay)
    new_event: bool       # Bu karede yeni olay başladı mı
    event_count: int      # Oturum boyunca olay sayısı
    ratio: float          # Son 60 sn'de dağınık kalma oranı (0-1)
    score: float          # 0-100
    level: str            # "DUSUK" | "ORTA" | "YUKSEK"


def distraction_level(score: float) -> str:
    if score >= config.DISTRACT_RED:
        return "YUKSEK"
    if score >= config.DISTRACT_YELLOW:
        return "ORTA"
    return "DUSUK"


class AttentionMonitor:
    def __init__(self, profile: DriverProfile):
        self.profile = profile
        self._yaw, self._pitch = EMAFilter(), EMAFilter()
        self.reset()

    def reset(self):
        self._yaw.reset()
        self._pitch.reset()
        self._kind, self._since = None, None
        self._fired = False
        self._last_t = None
        self._window = deque()          # (t, dt, dağınık_mı)
        self._dist_time = self._total_time = 0.0
        self.event_count = 0

    def _ratio_update(self, t: float, distracted: bool) -> float:
        if self._last_t is not None:
            dt = min(max(t - self._last_t, 0.0), config.MAX_SAMPLE_GAP_SEC)
            self._window.append((t, dt, distracted))
            self._total_time += dt
            self._dist_time += dt if distracted else 0.0
        self._last_t = t
        while self._window and self._window[0][0] < t - config.DISTRACT_WINDOW_SEC:
            _, dt, d = self._window.popleft()
            self._total_time -= dt
            self._dist_time -= dt if d else 0.0
        return self._dist_time / self._total_time if self._total_time > 1e-6 else 0.0

    def update(self, t: float, yaw: float, pitch: float) -> AttentionState:
        p = self.profile
        yaw_d = self._yaw.update(yaw) - p.yaw_base
        pitch_d = self._pitch.update(pitch) - p.pitch_base

        # Aşağı bakma, yana bakmadan önceliklidir (daha tehlikeli)
        if pitch_d > config.PITCH_DOWN_DEG:
            kind = DOWN
        elif abs(yaw_d) > config.YAW_AWAY_DEG:
            kind = AWAY
        else:
            kind = None

        if kind != self._kind:                 # tür değişti → süre sıfırlanır
            self._kind, self._since, self._fired = kind, (t if kind else None), False
        duration = (t - self._since) if self._since is not None else 0.0

        min_sec = config.DOWN_MIN_SEC if kind == DOWN else config.AWAY_MIN_SEC
        active = kind is not None and duration >= min_sec
        new_event = active and not self._fired
        if new_event:
            self._fired = True
            self.event_count += 1

        ratio = self._ratio_update(t, kind is not None)
        w = config.DISTRACT_WEIGHTS
        score = 100.0 * (w["current"] * _clip01(duration / config.DISTRACT_FULL_SEC)
                         + w["ratio"] * _clip01(ratio / config.DISTRACT_RATIO_FULL))
        return AttentionState(yaw_d, pitch_d, kind, duration, active, new_event,
                              self.event_count, ratio, score, distraction_level(score))
