"""Faz 2 birim testleri (kamera gerekmez).  Çalıştırma:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
from src.calibration import DriverProfile
from src.fatigue import EMAFilter, FatigueMonitor, PerclosTracker, risk_level

PROFILE = DriverProfile("Test", ear_base=0.30, mar_base=0.05, pitch_base=0.0, yaw_base=0.0, roll_base=0.0)
FPS = 30.0


def run(monitor, seconds, ear, mar=0.05, pitch=0.0, t0=0.0):
    """Sabit değerlerle `seconds` saniyelik sahte video akıtır; son durumu döndürür."""
    state, n = None, int(seconds * FPS)
    for i in range(n + 1):
        state = monitor.update(t0 + i / FPS, ear, mar, pitch)
    return state


class TestEMA(unittest.TestCase):
    def test_first_value_and_smoothing(self):
        f = EMAFilter(alpha=0.5)
        self.assertEqual(f.update(1.0), 1.0)
        self.assertAlmostEqual(f.update(0.0), 0.5)


class TestPerclos(unittest.TestCase):
    def test_half_closed(self):
        p = PerclosTracker()
        for i in range(601):                     # 20 sn, 1 sn açık / 1 sn kapalı
            p.update(i / FPS, closed=(i // 30) % 2 == 1)
        self.assertAlmostEqual(p.value, 0.5, delta=0.03)

    def test_window_forgets_old_data(self):
        p = PerclosTracker(window=10.0)
        for i in range(301):                     # 10 sn tamamen kapalı
            p.update(i / FPS, True)
        for i in range(1, 601):                  # sonra 20 sn açık
            p.update(10 + i / FPS, False)
        self.assertLess(p.value, 0.01)


class TestRisk(unittest.TestCase):
    def test_alert_driver_is_low(self):
        s = run(FatigueMonitor(PROFILE), 30, ear=0.30)
        self.assertLess(s.score, 5)
        self.assertEqual(s.level, "DUSUK")

    def test_blinks_do_not_trigger(self):
        m, s = FatigueMonitor(PROFILE), None
        for i in range(30 * 30):                 # 30 sn, her 3 sn'de 0.2 sn göz kırpma
            t = i / FPS
            s = m.update(t, 0.08 if (t % 3.0) < 0.2 else 0.30, 0.05, 0.0)
        self.assertLess(s.score, config.RISK_YELLOW)

    def test_eyes_closed_is_high(self):
        m = FatigueMonitor(PROFILE)
        run(m, 20, ear=0.30)
        s = run(m, 25, ear=0.10, t0=20.0)
        self.assertEqual(s.level, "YUKSEK")
        self.assertTrue(s.eye_closed)
        self.assertGreater(s.perclos, 0.3)

    def test_drowsy_combo_head_drop_and_yawn(self):
        s = run(FatigueMonitor(PROFILE), 20, ear=0.20, mar=0.70, pitch=25.0)
        self.assertGreaterEqual(s.score, config.RISK_YELLOW)

    def test_score_bounds_and_weights(self):
        self.assertAlmostEqual(sum(config.RISK_WEIGHTS.values()), 1.0)
        s = run(FatigueMonitor(PROFILE), 60, ear=0.0, mar=2.0, pitch=90.0)
        self.assertLessEqual(s.score, 100.0)
        self.assertGreater(s.score, 95.0)

    def test_levels(self):
        self.assertEqual(risk_level(10), "DUSUK")
        self.assertEqual(risk_level(config.RISK_YELLOW), "ORTA")
        self.assertEqual(risk_level(config.RISK_RED), "YUKSEK")

    def test_personalization(self):
        """Aynı EAR=0.22: bazalı 0.22 olan sürücü için normal, 0.32 olan için riskli."""
        narrow = DriverProfile("Dar", 0.22, 0.05, 0, 0, 0)
        wide = DriverProfile("Iri", 0.32, 0.05, 0, 0, 0)
        self.assertLess(run(FatigueMonitor(narrow), 30, ear=0.22).score, 5)
        self.assertGreater(run(FatigueMonitor(wide), 30, ear=0.22).score,
                           run(FatigueMonitor(narrow), 30, ear=0.22).score + 15)


class TestEvents(unittest.TestCase):
    """Mikro uyku ve esneme olayları (gerçek kayıtlarda esneme hiç ölçülmemişti)."""

    def _stream(self, m, seconds, ear=0.30, mar=0.05, t0=0.0):
        st, ms, yw = None, 0, 0
        for i in range(int(seconds * FPS) + 1):
            st = m.update(t0 + i / FPS, ear, mar, 0.0)
            ms += st.new_microsleep
            yw += st.new_yawn
        return st, ms, yw

    def test_microsleep_is_immediately_high(self):
        m = FatigueMonitor(PROFILE)
        self._stream(m, 30)                                  # uyanık, PERCLOS ısınmış
        st, ms, _ = self._stream(m, 2.0, ear=0.05, t0=30.0)  # 2 sn göz kapalı
        self.assertEqual(ms, 1)
        self.assertTrue(st.microsleep)
        self.assertEqual(st.level, "YUKSEK")                 # PERCLOS hâlâ düşükken bile

    def test_normal_blink_is_not_microsleep(self):
        m = FatigueMonitor(PROFILE)
        self._stream(m, 10)
        st, ms, _ = self._stream(m, 0.3, ear=0.05, t0=10.0)
        self.assertEqual(ms, 0)
        self.assertFalse(st.microsleep)

    def test_yawn_counted_once_per_yawn(self):
        m = FatigueMonitor(PROFILE)
        self._stream(m, 5)
        st, _, yw = self._stream(m, 3.0, mar=0.80, t0=5.0)
        self.assertEqual(yw, 1)
        self.assertEqual(st.yawn_count, 1)

    def test_talking_is_not_yawn(self):
        m = FatigueMonitor(PROFILE)
        t, total = 0.0, 0
        for _ in range(20):                                  # 0.3 sn açık / 0.3 sn kapalı konuşma
            _, _, a = self._stream(m, 0.3, mar=0.35, t0=t)
            _, _, b = self._stream(m, 0.3, mar=0.05, t0=t + 0.31)
            total += a + b
            t += 0.62
        self.assertEqual(total, 0)

    def test_repeated_yawns_raise_level(self):
        m = FatigueMonitor(PROFILE)
        t = 0.0
        for _ in range(config.YAWN_WARN_COUNT):
            self._stream(m, 2.0, mar=0.80, t0=t)
            st, _, _ = self._stream(m, 10.0, t0=t + 2.1)
            t += 12.2
        self.assertEqual(st.recent_yawns, config.YAWN_WARN_COUNT)
        self.assertIn(st.level, ("ORTA", "YUKSEK"))

    def test_reset_keep_counts(self):
        m = FatigueMonitor(PROFILE)
        self._stream(m, 3.0, mar=0.80)
        m.reset(keep_counts=True)
        self.assertEqual(m.yawn.count, 1)
        m.reset()
        self.assertEqual(m.yawn.count, 0)


if __name__ == "__main__":
    unittest.main()
