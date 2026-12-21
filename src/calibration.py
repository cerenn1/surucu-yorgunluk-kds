"""
calibration.py — Kişiselleştirilmiş Bazal Profil (Baseline Calibration).

Neden kişiselleştirme?
  Herkesin göz yapısı farklıdır: çekik gözlü bir sürücünün normal EAR değeri
  0.22 iken, iri gözlü birininki 0.32 olabilir. Sabit bir eşik (ör. 0.20)
  birincisini sürekli "uyuyor", ikincisini geç fark edilen biri yapar.
  Bu yüzden sistem ilk 5 saniyede sürücünün KENDİ normal değerlerini ölçer
  ve sonraki tüm kararları bu bazal değere göre verir
  (ör. Faz 2'de: göz kapalı ⇔ EAR < 0.75 · EAR_base).

Bazal değer olarak ortalama yerine MEDYAN kullanılır: kalibrasyon sırasındaki
bir göz kırpma ya da konuşma ortalamayı aşağı çeker, medyanı etkilemez.
"""
import json
import time
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime

import numpy as np

from . import config


@dataclass
class DriverProfile:
    driver_name: str
    ear_base: float
    mar_base: float
    pitch_base: float
    yaw_base: float
    roll_base: float
    ear_std: float = 0.0
    sample_count: int = 0
    calibrated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    pose_calibrated_at: str = ""    # Son oturum başı poz kalibrasyonu (boşsa hiç yapılmadı)

    def summary(self) -> str:
        return (f"Sürücü: {self.driver_name} | EAR_base={self.ear_base:.3f} "
                f"(±{self.ear_std:.3f}) | MAR_base={self.mar_base:.3f} | "
                f"Pitch_base={self.pitch_base:+.1f}° | Yaw_base={self.yaw_base:+.1f}° | "
                f"{self.sample_count} kare | {self.calibrated_at}")


class BaselineCalibrator:
    """Belirli bir süre boyunca ölçüm toplayıp kişisel profil üretir."""

    def __init__(self, driver_name: str, duration: float = config.CALIBRATION_SECONDS):
        self.driver_name = driver_name
        self.duration = duration
        self.samples = {"ear": [], "mar": [], "pitch": [], "yaw": [], "roll": []}
        self._start = None

    def start(self):
        self._start = time.monotonic()
        for v in self.samples.values():
            v.clear()

    @property
    def elapsed(self) -> float:
        return 0.0 if self._start is None else time.monotonic() - self._start

    @property
    def progress(self) -> float:
        return min(self.elapsed / self.duration, 1.0)

    @property
    def done(self) -> bool:
        return self._start is not None and self.elapsed >= self.duration

    def add_sample(self, ear: float, mar: float, pitch: float, yaw: float, roll: float):
        if self._start is None or self.done:
            return
        for k, v in zip(self.samples, (ear, mar, pitch, yaw, roll)):
            self.samples[k].append(v)

    @property
    def n(self) -> int:
        return len(self.samples["ear"])

    def build_profile(self) -> DriverProfile:
        if self.n < config.CALIBRATION_MIN_FRAMES:
            raise RuntimeError(
                f"Kalibrasyon başarısız: yalnızca {self.n} geçerli kare toplandı "
                f"(en az {config.CALIBRATION_MIN_FRAMES} gerekli). "
                "Yüzünüzün kameraya net göründüğünden emin olup tekrar deneyin.")
        med = {k: float(np.median(v)) for k, v in self.samples.items()}
        return DriverProfile(
            driver_name=self.driver_name,
            ear_base=med["ear"], mar_base=med["mar"],
            pitch_base=med["pitch"], yaw_base=med["yaw"], roll_base=med["roll"],
            ear_std=float(np.std(self.samples["ear"])),
            sample_count=self.n,
        )


class PoseRecalibrator:
    """
    Oturum başı hızlı poz kalibrasyonu (varsayılan 3 sn).

    Neden? Gerçek kayıtlarda profildeki Yaw_base +13.7° iken, iki gün sonra düz bakan
    sürücünün Yaw değeri −8°…−16° ölçüldü: kamera ya da oturuş değişince bazal açı eskir
    ve sistem düz bakışı "yana bakma" sanar. Göz yapısı (EAR) değişmez ama baş pozu
    her sürüşte değişebilir; bu yüzden yalnızca Pitch/Yaw/Roll yeniden ölçülür.

    Zaman (t) dışarıdan verilir → kamerasız test edilebilir.
    """

    def __init__(self, duration: float = config.POSE_RECAL_SEC):
        self.duration = duration
        self.start(None)

    def start(self, t):
        self._t0 = t
        self.samples = {"pitch": [], "yaw": [], "roll": []}
        self.failure = None          # Son başarısız denemenin nedeni (ekranda gösterilir)

    @property
    def n(self) -> int:
        return len(self.samples["yaw"])

    def add(self, t: float, pitch: float, yaw: float, roll: float):
        if self._t0 is None:
            self._t0 = t
        if not self.done(t):
            for k, v in zip(self.samples, (pitch, yaw, roll)):
                self.samples[k].append(v)

    def progress(self, t: float) -> float:
        return 0.0 if self._t0 is None else min((t - self._t0) / self.duration, 1.0)

    def done(self, t: float) -> bool:
        return self._t0 is not None and t - self._t0 >= self.duration

    def apply(self, profile: DriverProfile):
        """
        Başarılıysa poz bazalı güncellenmiş YENİ profili, değilse None döndürür
        (neden self.failure'da). Çağıran None alırsa start() ile yeniden dener.
        """
        if self.n < config.POSE_RECAL_MIN_FRAMES:
            self.failure = f"Yüz yeterince görülemedi ({self.n} kare)"
            return None
        spread = max(float(np.std(self.samples[k])) for k in ("pitch", "yaw"))
        if spread > config.POSE_RECAL_MAX_STD_DEG:
            self.failure = f"Baş hareket etti (±{spread:.1f}°), sabit durun"
            return None
        med = {k: float(np.median(v)) for k, v in self.samples.items()}
        return replace(profile, pitch_base=med["pitch"], yaw_base=med["yaw"], roll_base=med["roll"],
                       pose_calibrated_at=datetime.now().isoformat(timespec="seconds"))


# ---------------------------------------------------------------
# JSON profil deposu  —  driver_profiles.json
# { "Ceren": { ...profil... }, "Ahmet": { ... } }
# ---------------------------------------------------------------
def load_all_profiles(path=config.PROFILE_PATH) -> dict:
    if not path.exists():
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError:
        print(f"Uyarı: {path} okunamadı, boş profil listesiyle devam ediliyor.")
        return {}


def load_profile(driver_name: str, path=config.PROFILE_PATH):
    data = load_all_profiles(path).get(driver_name)
    return DriverProfile(**data) if data else None


def save_profile(profile: DriverProfile, path=config.PROFILE_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    profiles = load_all_profiles(path)
    profiles[profile.driver_name] = asdict(profile)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profiles, f, ensure_ascii=False, indent=2)
