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
    """phases: [(saniye, ear, yaw)] → sahte sürüş, CSV yolu döndürür."""
    fm, am, al = FatigueMonitor(PROFILE), AttentionMonitor(PROFILE), AlertManager(SilentBackend())
    t = 0.0
    with SessionLogger("Test Sürücü", log_dir=Path(tmp)) as log:
        for sec, ear, yaw in phases:
            for _ in range(int(sec * FPS)):
                f = fm.update(t, ear, 0.05, 0.0)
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


if __name__ == "__main__":
    unittest.main()
