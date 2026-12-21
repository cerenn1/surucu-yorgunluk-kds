"""
alerts.py — Faz 4: seviye bazlı uyarılar ve Şoför Vardiya Değişimi Önerisi.

Müzik kullanılmaz. Yalnızca kısa, otomotiv tipi sesler:
  SARI    : tek kısa bip            + "Lütfen yola odaklanın"
  KIRMIZI : hızlı 3'lü alarm bip'i  + "Yorgunluk tespit edildi, mola verin"

Ses çıkışı bir "backend" üzerinden yapılır (Windows: winsound + pyttsx3, ayrı iş parçacığında,
böylece kamera döngüsü donmaz). Testlerde sahte backend kullanılır.
"""
import threading
from collections import deque
from dataclasses import dataclass
from typing import Optional

from . import config

NONE, YELLOW, RED = "YOK", "SARI", "KIRMIZI"
_RANK = {NONE: 0, YELLOW: 1, RED: 2}


class SilentBackend:
    """Ses çıkarmaz; testler ve sessiz mod için."""
    def play(self, level: str, message: Optional[str]):
        pass


class SoundBackend:
    """winsound ile bip, pyttsx3 ile kısa sesli mesaj. Eksik kütüphanede sessizce düşer."""

    def __init__(self, voice: bool = config.ALERT_VOICE_ENABLED):
        self.voice = voice
        self._busy = threading.Lock()
        try:
            import winsound
            self._winsound = winsound
        except ImportError:
            self._winsound = None

    def play(self, level: str, message: Optional[str]):
        if self._busy.locked():          # önceki ses bitmeden yenisini başlatma
            return
        threading.Thread(target=self._worker, args=(level, message), daemon=True).start()

    def _worker(self, level, message):
        with self._busy:
            try:
                self._beep(level)
                if self.voice and message:
                    self._speak(message)
            except Exception as e:      # ses hatası sürüşü izlemeyi asla durdurmamalı
                print("Ses uyarısı çalınamadı:", e)

    def _beep(self, level):
        if self._winsound is None:
            print("\a", end="")
            return
        if level == RED:
            for _ in range(3):
                self._winsound.Beep(1800, 150)
                self._winsound.Beep(1200, 150)
        elif level == YELLOW:
            self._winsound.Beep(1000, 300)
        else:                            # vardiya önerisi: iki orta bip
            self._winsound.Beep(800, 200)
            self._winsound.Beep(800, 200)

    def _speak(self, text):
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty("rate", 175)
        engine.say(text)
        engine.runAndWait()
        engine.stop()


@dataclass
class ShiftAdvice:
    reason: str
    message: str = config.ALERT_MSG_SHIFT


@dataclass
class AlertDecision:
    level: str                       # YOK | SARI | KIRMIZI (şu an ekranda gösterilecek)
    message: Optional[str]           # seviye mesajı
    fired: bool                      # Bu karede ses/uyarı tetiklendi mi
    shift: Optional[ShiftAdvice]     # Vardiya önerisi (varsa)
    shift_fired: bool = False


class ShiftAdvisor:
    """Süre ve tekrarlayan uyarılara bakarak şoför değişimi önerir."""

    def __init__(self):
        self.reset()

    def reset(self, t0: Optional[float] = None):
        self._t0 = t0
        self._alerts = deque()       # (t, seviye)
        self._last_advice_t = None
        self.advice = None

    def register(self, t: float, level: str):
        self._alerts.append((t, level))

    def update(self, t: float):
        """(öneri, bu karede yeniden duyurulsun mu) döndürür."""
        if self._t0 is None:
            self._t0 = t
        while self._alerts and self._alerts[0][0] < t - config.SHIFT_WINDOW_SEC:
            self._alerts.popleft()
        reds = sum(1 for _, lv in self._alerts if lv == RED)
        total = len(self._alerts)
        drive = t - self._t0

        reason = None
        if drive >= config.SHIFT_MAX_DRIVE_SEC:
            reason = f"Kesintisiz sürüş {drive / 60:.0f} dk (sınır {config.SHIFT_MAX_DRIVE_SEC / 60:.0f} dk)"
        elif reds >= config.SHIFT_RED_COUNT:
            reason = f"Son {config.SHIFT_WINDOW_SEC / 60:.0f} dk içinde {reds} kırmızı uyarı"
        elif total >= config.SHIFT_ALERT_COUNT:
            reason = f"Son {config.SHIFT_WINDOW_SEC / 60:.0f} dk içinde {total} uyarı"

        if reason is None:
            self.advice = None
            return None, False
        self.advice = ShiftAdvice(reason)
        due = self._last_advice_t is None or t - self._last_advice_t >= config.SHIFT_REPEAT_SEC
        if due:
            self._last_advice_t = t
        return self.advice, due


class AlertManager:
    def __init__(self, backend=None):
        if backend is None:
            backend = SoundBackend() if config.ALERT_SOUND_ENABLED else SilentBackend()
        self.backend = backend
        self.advisor = ShiftAdvisor()
        self.reset()

    def reset(self):
        self._cand, self._cand_since = NONE, None
        self._last_fire = {}         # seviye → son uyarı zamanı
        self.advisor.reset()
        self.counts = {YELLOW: 0, RED: 0}

    @staticmethod
    def classify(fatigue, attention, face_lost_sec: float = 0.0):
        """Yorgunluk ve dikkat durumlarını tek uyarı seviyesine indirger. (seviye, mesaj)"""
        if face_lost_sec >= config.FACE_LOST_ALERT_SEC:
            return YELLOW, config.ALERT_MSG_FACE_LOST
        f = fatigue.level if fatigue else "DUSUK"
        a = attention.level if attention else "DUSUK"
        a_event = bool(attention and attention.event_active)
        if f == "YUKSEK":
            return RED, config.ALERT_MSG_RED
        if a == "YUKSEK":
            return RED, config.ALERT_MSG_RED_ATTENTION
        if f == "ORTA" or a_event or a == "ORTA":
            return YELLOW, config.ALERT_MSG_YELLOW
        return NONE, None

    def update(self, t: float, fatigue=None, attention=None,
               face_lost_sec: float = 0.0) -> AlertDecision:
        """face_lost_sec: yüzün kesintisiz görülemediği süre (yüz varken 0)."""
        level, message = self.classify(fatigue, attention, face_lost_sec)
        if level != self._cand:
            self._cand, self._cand_since = level, t
        # Mikro uyku zaten 1.5 sn süre şartıyla doğrulandı: ek bekleme ve cooldown uygulanmaz
        microsleep = bool(getattr(fatigue, "microsleep", False))
        new_microsleep = bool(getattr(fatigue, "new_microsleep", False))
        # Yüz kaybı da kendi süre şartıyla (3 sn) doğrulandığı için ek bekleme yok
        face_lost = face_lost_sec >= config.FACE_LOST_ALERT_SEC
        held = level != NONE and (microsleep or face_lost or t - self._cand_since >= config.ALERT_HOLD_SEC)

        fired = False
        if held:
            cooldown = (config.ALERT_RED_COOLDOWN_SEC if level == RED
                        else config.ALERT_YELLOW_COOLDOWN_SEC)
            last = self._last_fire.get(level)
            if new_microsleep or last is None or t - last >= cooldown:
                self._last_fire[level] = t
                fired = True
                self.counts[level] += 1
                self.advisor.register(t, level)
                self.backend.play(level, message)

        shift, shift_due = self.advisor.update(t)
        if shift_due:
            self.backend.play(NONE, shift.message)
        return AlertDecision(level if held else NONE, message if held else None,
                             fired, shift, shift_due)
