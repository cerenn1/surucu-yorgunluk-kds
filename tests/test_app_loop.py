"""
Canlı döngünün uçtan uca testi — gerçek kamera ve model OLMADAN.
Sahte kamera senaryoyu kare kare oynatır, sahte saat her karede 1/30 sn ilerler.

Senaryo: poz kalibrasyonu → normal sürüş → yüz kaybı (3+ sn) → mikro uyku → kamera kopması
→ yeniden bağlanma → pencere kapanır.
"""
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import matplotlib
import numpy as np

matplotlib.use("Agg")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import app, config
from src.calibration import DriverProfile
from src.geometry import HeadPose
from src.evaluation import evaluate_microsleep
from src.report import load_log, scorecard
from src.session_log import SessionLogger

FPS = 30
PROFILE = DriverProfile("Test", ear_base=0.30, mar_base=0.05, pitch_base=0.0, yaw_base=20.0, roll_base=0.0)


class Clock:
    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t


def build_script():
    """Her kare için: None (kamera karesi yok) veya (yüz_var, ear, yaw)."""
    s = []
    s += [(True, 0.30, -10.0)] * (FPS * 10)   # 0-10 sn: düz bakış (yaw -10°; eski bazal +20°!)
    s += [(False, 0, 0)] * (FPS * 5)          # 10-15 sn: yüz yok
    s += [(True, 0.30, -10.0)] * (FPS * 3)
    s += [(True, 0.05, -10.0)] * (FPS * 3)    # mikro uyku
    s += [(True, 0.30, -10.0)] * (FPS * 2)
    s += [None] * (FPS * 4)                   # kamera koptu (4 sn)
    s += [(True, 0.30, -10.0)] * (FPS * 2)
    return s


MICROSLEEP_START = FPS * 18                   # build_script'te mikro uyku bölümünün ilk karesi
MICROSLEEP_END = MICROSLEEP_START + FPS * 3


class FakeCamera:
    def __init__(self, clock, script, keys=None):
        self.clock, self.script, self.i = clock, script, 0
        self.current = None
        self.reopen_calls = 0
        self.keys = keys or {}                    # {kare_indeksi: tuş} — o kare gösterilince basılır

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        self.clock.t += 1.0 / FPS
        if self.i >= len(self.script):
            return False, None
        self.current = self.script[self.i]
        self.i += 1
        if self.current is None:
            return False, None
        return True, np.full((540, 960, 3), 120, np.uint8)

    def reopen(self):
        self.reopen_calls += 1
        while self.i < len(self.script) and self.script[self.i] is None:
            self.i += 1                                  # bağlantı geri geldi
        return True

    def show(self, frame):
        return self.keys.get(self.i - 1, -1)

    def window_closed(self):
        return self.i >= len(self.script)


class FakeDetector:
    def __init__(self, cam):
        self.cam = cam

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def detect(self, frame):
        face, ear, yaw = self.cam.current
        return np.full((478, 3), [ear, yaw, 0.0]) if face else None


class TestLiveLoop(unittest.TestCase):
    def test_full_session_without_camera(self):
        clock, script = Clock(), build_script()
        # G: mikro uyku bölümünden hemen önce etiket başlar, bölüm bitince biter
        cam = FakeCamera(clock, script, {MICROSLEEP_START - 1: ord("g"), MICROSLEEP_END - 1: ord("g")})
        saved = []
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(app, "time", types.SimpleNamespace(monotonic=clock.monotonic)), \
                mock.patch.object(app, "CameraSession", lambda: cam), \
                mock.patch.object(app, "FaceMeshDetector", lambda: FakeDetector(cam)), \
                mock.patch.object(app, "load_profile", lambda name: PROFILE), \
                mock.patch.object(app, "save_profile", saved.append), \
                mock.patch.object(app, "SessionLogger", lambda name: SessionLogger(name, log_dir=Path(tmp))), \
                mock.patch.object(app, "draw_face_mesh", lambda *a: None), \
                mock.patch.object(app, "draw_pose_axis", lambda *a: None), \
                mock.patch.object(app, "estimate_head_pose",
                                  lambda lm, w, h: HeadPose(0.0, float(lm[0, 1]), 0.0, None, None)), \
                mock.patch.object(app, "mean_ear", lambda lm: float(lm[0, 0])), \
                mock.patch.object(app, "mouth_aspect_ratio", lambda lm: 0.05), \
                mock.patch.object(config, "ALERT_SOUND_ENABLED", False):
            state = app.run_system("Test")
            self.assertIsNotNone(state)

            # 1) Poz kalibrasyonu yeni bazali kaydetti → düz bakış artık "yana bakma" değil
            self.assertEqual(len(saved), 1)
            self.assertAlmostEqual(saved[0].yaw_base, -10.0, delta=0.5)

            # 2) Kamera kopması bir kez yeniden bağlanmayla atlatıldı, oturum bitti
            self.assertEqual(cam.reopen_calls, 1)

            df = load_log(app.run_system.last_log_path)
            card = scorecard(df)
            self.assertEqual(card["metrics"]["distractions"], 0)
            # 3) Yüz kaybı: yüzsüz satırlar ve "Yüz algılanamıyor" sarı uyarısı kayıtta
            lost = df[(df["yuz"] == 0) & (df["uyari_tetik"] == 1)]
            self.assertEqual(list(lost["uyari_seviye"]), ["SARI"])
            # 4) Mikro uyku olayı ve kırmızı uyarı
            self.assertEqual(card["metrics"]["microsleeps"], 1)
            self.assertGreaterEqual(card["metrics"]["red_alerts"], 1)
            # 5) Yüzsüz süre ve FPS kaydı (sahte saat: 30 FPS)
            self.assertGreater(card["metrics"]["face_lost_pct"], 10)
            self.assertAlmostEqual(card["metrics"]["mean_fps"], 30, delta=3)
            # 6) G etiketi CSV'de ve otomatik doğrulama mikro uykuyu TP buldu, yanlış alarm yok
            ev = evaluate_microsleep(df)
            self.assertEqual((ev.episodes, ev.tp, ev.fn, ev.fp), (1, 1, 0, 0))
            self.assertAlmostEqual(ev.mean_latency, 1.5, delta=0.4)
            # 7) Oturum sonunda PDF rapor otomatik üretildi
            pdf = app.run_system.last_pdf_path
            self.assertTrue(pdf and pdf.exists() and pdf.read_bytes().startswith(b"%PDF"))

    def test_missing_profile_does_not_crash(self):
        with mock.patch.object(app, "load_profile", lambda name: None):
            self.assertIsNone(app.run_system("Yok"))

    def test_camera_error_does_not_crash(self):
        def broken():
            raise app.CameraError("Kamera açılamadı (index=0).")
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(app, "load_profile", lambda name: PROFILE), \
                mock.patch.object(app, "SessionLogger", lambda name: SessionLogger(name, log_dir=Path(tmp))), \
                mock.patch.object(app, "FaceMeshDetector", lambda: FakeDetector(None)), \
                mock.patch.object(app, "CameraSession", broken), \
                mock.patch.object(config, "ALERT_SOUND_ENABLED", False):
            self.assertIsNone(app.run_system("Test"))
            self.assertEqual(list(Path(tmp).iterdir()), [])     # boş kayıt dosyası bırakılmadı


if __name__ == "__main__":
    unittest.main()
