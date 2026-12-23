"""
session_log.py — Faz 5: sürüş verilerini logs/ altına CSV olarak kaydeder.

Dosya adı: logs/surus_<sürücü>_<YYYYmmdd_HHMMSS>.csv
Normal durumda LOG_INTERVAL_SEC aralıkla, uyarı/olay anlarında her karede satır yazılır.
Göz açık/kapalı durumunun ve doğrulama etiketinin (G tuşu) DEĞİŞTİĞİ kareler de hemen yazılır;
böylece src/evaluation.py kapanma aralıklarını kare hassasiyetinde ölçebilir.
Dosya her satırdan sonra flush edilir: program çökse bile kayıt kaybolmaz.
"""
import csv
import re
from datetime import datetime

from . import config

COLUMNS = ["zaman", "t_sn", "yuz", "ear", "mar", "pitch", "yaw", "perclos",
           "yorgunluk_skor", "yorgunluk_seviye", "dikkat_tur", "dikkat_skor",
           "dikkat_seviye", "dikkat_olay", "uyari_seviye", "uyari_tetik", "vardiya_onerisi",
           "kapali_sn", "mikro_uyku_olay", "esneme_olay", "fps", "goz_kapali", "etiket", "vardiya_kademe"]


def _safe(name: str) -> str:
    return re.sub(r"[^\w\-]+", "_", name, flags=re.UNICODE).strip("_") or "surucu"


class SessionLogger:
    def __init__(self, driver_name: str, log_dir=config.LOG_DIR,
                 interval: float = config.LOG_INTERVAL_SEC):
        log_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.path = log_dir / f"surus_{_safe(driver_name)}_{stamp}.csv"
        self.interval = interval
        self._f = open(self.path, "w", newline="", encoding="utf-8-sig")  # Excel uyumlu
        self._w = csv.writer(self._f)
        self._w.writerow(COLUMNS)
        self._t0 = self._last = None
        self._last_closed = self._last_label = None
        self.rows = 0

    def log(self, t: float, fatigue=None, attention=None, decision=None,
            pose=None, face: bool = True, fps=None, label: bool = False):
        """label: doğrulama etiketi — testi yapan kişi G tuşuyla 'şu an gerçekten göz kapatıyorum' dedi mi
        (yalnızca test/doğrulama; uyarı mantığını etkilemez)."""
        if self._t0 is None:
            self._t0 = t
        closed = bool(fatigue and fatigue.eye_closed)
        label = bool(label)
        important = bool(decision and (decision.fired or decision.shift_fired)) or \
            bool(attention and attention.new_event) or \
            bool(fatigue and (fatigue.new_microsleep or fatigue.new_yawn)) or \
            closed != self._last_closed or label != self._last_label
        self._last_closed, self._last_label = closed, label
        if not important and self._last is not None and t - self._last < self.interval:
            return
        self._last = t
        f, a, d = fatigue, attention, decision
        r = lambda x, n=3: "" if x is None else round(x, n)
        self._w.writerow([
            datetime.now().isoformat(timespec="milliseconds"), r(t - self._t0, 2), int(face),
            r(f and f.ear), r(f and f.mar), r(pose.pitch if pose else None, 1),
            r(pose.yaw if pose else None, 1), r(f and f.perclos),
            r(f and f.score, 1), f.level if f else "",
            (a.kind or "") if a else "", r(a and a.score, 1), a.level if a else "",
            int(bool(a and a.new_event)),
            d.level if d else "", int(bool(d and d.fired)),
            d.shift.reason if d and d.shift else "",
            r(f and f.closed_sec, 2), int(bool(f and f.new_microsleep)), int(bool(f and f.new_yawn)),
            r(fps, 1), int(closed), int(label),
            d.shift.tier if d and d.shift else 0,
        ])
        self._f.flush()
        self.rows += 1

    def close(self):
        if not self._f.closed:
            self._f.close()
            if self.rows == 0:          # hiç ölçüm yoksa (kamera açılmadı vb.) boş dosya bırakma
                self.path.unlink(missing_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
