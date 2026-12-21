"""Faz 5 testleri: CSV kaydı ve güvenlik karnesi.  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.alerts import AlertManager, SilentBackend
from src.attention import AttentionMonitor
from src.calibration import DriverProfile
from src.fatigue import FatigueMonitor
from src.geometry import HeadPose
from src.report import load_log, scorecard
from src.session_log import COLUMNS, SessionLogger

PROFILE = DriverProfile("Test", 0.30, 0.05, 0.0, 0.0, 0.0)
FPS = 30.0


def simulate(tmp, phases):
    """phases: [(saniye, ear, yaw)] veya (saniye, ear, yaw, mar) → sahte sürüş, CSV yolu."""
    fm, am, al = FatigueMonitor(PROFILE), AttentionMonitor(PROFILE), AlertManager(SilentBackend())
    t = 0.0
    with SessionLogger("Test Sürücü", log_dir=Path(tmp)) as log:
        for sec, ear, yaw, *mar in phases:
            for _ in range(int(sec * FPS)):
                f = fm.update(t, ear, mar[0] if mar else 0.05, 0.0)
                a = am.update(t, yaw, 0.0)
                d = al.update(t, f, a)
                log.log(t, f, a, d, HeadPose(0.0, yaw, 0.0, None, None))
                t += 1 / FPS
        return log.path


class TestSessionLog(unittest.TestCase):
    def test_csv_written_and_throttled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = simulate(tmp, [(10, 0.30, 0.0)])
            df = load_log(path)
            self.assertEqual(list(df.columns), COLUMNS)
            self.assertTrue(path.name.startswith("surus_Test_S"))
            self.assertTrue(18 <= len(df) <= 22)       # 10 sn / 0.5 sn

    def test_safe_driver_gets_high_score(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = scorecard(load_log(simulate(tmp, [(60, 0.30, 0.0)])))
            self.assertGreaterEqual(card["score"], 95)
            self.assertTrue(card["grade"].startswith("A"))

    def test_drowsy_driver_gets_low_score_and_events_logged(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = simulate(tmp, [(20, 0.30, 0.0), (40, 0.08, 0.0), (5, 0.30, 40.0)])
            card = scorecard(load_log(path))
            self.assertLess(card["score"], 70)
            self.assertGreaterEqual(card["metrics"]["red_alerts"], 1)
            self.assertGreaterEqual(card["metrics"]["distractions"], 1)


    def test_microsleep_and_yawn_logged_and_penalized(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = simulate(tmp, [(20, 0.30, 0.0), (2.5, 0.05, 0.0), (5, 0.30, 0.0),
                                  (3, 0.30, 0.0, 0.8), (5, 0.30, 0.0)])
            df = load_log(path)
            self.assertEqual(int(df["mikro_uyku_olay"].sum()), 1)
            self.assertEqual(int(df["esneme_olay"].sum()), 1)
            card = scorecard(df)
            self.assertEqual(card["metrics"]["microsleeps"], 1)
            self.assertEqual(card["metrics"]["yawns"], 1)
            self.assertGreaterEqual(card["penalties"]["microsleeps"], 10)

    def test_old_log_without_new_columns_still_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = simulate(tmp, [(5, 0.30, 0.0)])
            df = load_log(path).drop(columns=["kapali_sn", "mikro_uyku_olay", "esneme_olay"])
            old = Path(tmp) / "eski.csv"
            df.to_csv(old, index=False, encoding="utf-8-sig")
            self.assertEqual(scorecard(load_log(old))["metrics"]["microsleeps"], 0)


if __name__ == "__main__":
    unittest.main()
