"""Faz 3 birim testleri.  Çalıştırma:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
from src.attention import AWAY, DOWN, AttentionMonitor, distraction_level
from src.calibration import DriverProfile

FPS = 30.0
PROFILE = DriverProfile("Test", 0.30, 0.05, pitch_base=5.0, yaw_base=-3.0, roll_base=0.0)


def run(mon, seconds, yaw=-3.0, pitch=5.0, t0=0.0):
    st, events = None, 0
    for i in range(int(seconds * FPS) + 1):
        st = mon.update(t0 + i / FPS, yaw, pitch)
        events += st.new_event
    return st, events


class TestAttention(unittest.TestCase):
    def test_forward_gaze_is_attentive(self):
        st, ev = run(AttentionMonitor(PROFILE), 20)
        self.assertIsNone(st.kind)
        self.assertEqual(ev, 0)
        self.assertLess(st.score, 1)

    def test_short_mirror_glance_is_not_an_event(self):
        mon = AttentionMonitor(PROFILE)
        run(mon, 5)
        _, ev = run(mon, 1.0, yaw=40.0, t0=5.0)     # 1 sn yan bakış (ayna kontrolü)
        self.assertEqual(ev, 0)

    def test_long_side_look_triggers_once(self):
        mon = AttentionMonitor(PROFILE)
        st, ev = run(mon, 4.0, yaw=40.0)
        self.assertEqual(st.kind, AWAY)
        self.assertEqual(ev, 1)                      # tekrar tekrar değil, bir kez
        self.assertTrue(st.event_active)

    def test_long_look_down_triggers(self):
        st, ev = run(AttentionMonitor(PROFILE), 4.0, pitch=45.0)
        self.assertEqual(st.kind, DOWN)
        self.assertEqual(ev, 1)

    def test_down_takes_priority_over_side(self):
        st, _ = run(AttentionMonitor(PROFILE), 1.0, yaw=40.0, pitch=45.0)
        self.assertEqual(st.kind, DOWN)

    def test_baseline_relative(self):
        """Bazal yaw -3° iken yaw=+20° → fark 23° < 25° → olay yok."""
        _, ev = run(AttentionMonitor(PROFILE), 6.0, yaw=20.0)
        self.assertEqual(ev, 0)

    def test_score_rises_with_duration_and_resets(self):
        mon = AttentionMonitor(PROFILE)
        s3, _ = run(mon, 3.0, yaw=40.0)
        s6, _ = run(mon, 3.0, yaw=40.0, t0=3.0)
        self.assertGreater(s6.score, s3.score)
        back, _ = run(mon, 30.0, t0=6.1)
        self.assertEqual(back.duration, 0.0)
        self.assertLess(back.score, s6.score)

    def test_two_separate_events_counted(self):
        mon = AttentionMonitor(PROFILE)
        run(mon, 3.0, yaw=40.0)
        run(mon, 3.0, t0=3.1)
        st, _ = run(mon, 3.0, yaw=-40.0, t0=6.2)
        self.assertEqual(st.event_count, 2)

    def test_levels(self):
        self.assertEqual(distraction_level(10), "DUSUK")
        self.assertEqual(distraction_level(config.DISTRACT_YELLOW), "ORTA")
        self.assertEqual(distraction_level(config.DISTRACT_RED), "YUKSEK")


if __name__ == "__main__":
    unittest.main()
