"""Faz 4 birim testleri (ses çıkmaz).  Çalıştırma:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
from src.alerts import NONE, RED, YELLOW, AlertManager


class Fake:
    def __init__(self):
        self.calls = []

    def play(self, level, message):
        self.calls.append((level, message))


def fat(level):
    return NS(level=level)


def att(level="DUSUK", event=False):
    return NS(level=level, event_active=event)


def drive(mgr, seconds, fatigue=None, attention=None, t0=0.0, fps=10):
    d = None
    for i in range(int(seconds * fps) + 1):
        d = mgr.update(t0 + i / fps, fatigue, attention)
    return d


class TestAlerts(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.mgr = AlertManager(self.fake)

    def test_no_alert_when_ok(self):
        d = drive(self.mgr, 20, fat("DUSUK"), att())
        self.assertEqual(d.level, NONE)
        self.assertEqual(self.fake.calls, [])

    def test_yellow_message(self):
        drive(self.mgr, 3, fat("ORTA"))
        self.assertEqual(self.fake.calls[0], (YELLOW, config.ALERT_MSG_YELLOW))

    def test_red_message(self):
        drive(self.mgr, 3, fat("YUKSEK"))
        self.assertEqual(self.fake.calls[0], (RED, config.ALERT_MSG_RED))

    def test_brief_spike_is_ignored(self):
        drive(self.mgr, 1.0, fat("YUKSEK"))          # ALERT_HOLD_SEC'ten kısa
        self.assertEqual(self.fake.calls, [])

    def test_cooldown_limits_repeats(self):
        drive(self.mgr, 10, fat("ORTA"))             # 12 sn cooldown → tek uyarı
        self.assertEqual(len(self.fake.calls), 1)
        drive(self.mgr, 15, fat("ORTA"), t0=10.1)
        self.assertEqual(len(self.fake.calls), 2)

    def test_attention_event_gives_yellow(self):
        drive(self.mgr, 3, fat("DUSUK"), att("DUSUK", event=True))
        self.assertEqual(self.fake.calls[0][0], YELLOW)

    def test_escalation_to_red_is_immediate_after_hold(self):
        drive(self.mgr, 3, fat("ORTA"))
        drive(self.mgr, 3, fat("YUKSEK"), t0=3.1)
        self.assertEqual([c[0] for c in self.fake.calls], [YELLOW, RED])

    def test_shift_advice_on_repeated_red(self):
        t, d = 0.0, None
        for _ in range(config.SHIFT_RED_COUNT):
            drive(self.mgr, 3, fat("YUKSEK"), t0=t)
            d = drive(self.mgr, 7, fat("DUSUK"), t0=t + 3.1)
            t += 11
        d = drive(self.mgr, 1, fat("DUSUK"), t0=t)
        self.assertIsNotNone(d.shift)
        self.assertIn("kırmızı", d.shift.reason)

    def test_shift_advice_on_long_drive(self):
        old = config.SHIFT_MAX_DRIVE_SEC
        config.SHIFT_MAX_DRIVE_SEC = 60.0            # demo ayarı
        try:
            self.assertIsNone(drive(self.mgr, 30, fat("DUSUK")).shift)
            d = drive(self.mgr, 40, fat("DUSUK"), t0=30.1)
            self.assertIsNotNone(d.shift)
            self.assertIn("sürüş", d.shift.reason)
            self.assertTrue(any(c[1] == config.ALERT_MSG_SHIFT for c in self.fake.calls))
        finally:
            config.SHIFT_MAX_DRIVE_SEC = old

    def test_shift_announcement_repeats_not_every_frame(self):
        old = config.SHIFT_MAX_DRIVE_SEC
        config.SHIFT_MAX_DRIVE_SEC = 5.0
        try:
            drive(self.mgr, 60, fat("DUSUK"))
            spoken = [c for c in self.fake.calls if c[1] == config.ALERT_MSG_SHIFT]
            self.assertEqual(len(spoken), 1)
        finally:
            config.SHIFT_MAX_DRIVE_SEC = old


    def test_microsleep_fires_immediately_even_in_cooldown(self):
        drive(self.mgr, 3, fat("YUKSEK"))                     # kırmızı uyarı verildi
        n = len(self.fake.calls)
        ms = NS(level="YUKSEK", microsleep=True, new_microsleep=True)
        d = self.mgr.update(3.2, ms, None)                    # cooldown içinde, bekleme yok
        self.assertTrue(d.fired)
        self.assertEqual(d.level, RED)
        self.assertEqual(len(self.fake.calls), n + 1)


    def test_face_lost_gives_yellow_after_threshold(self):
        self.assertEqual(self.mgr.update(0.0, None, None, face_lost_sec=1.0).level, NONE)
        d = self.mgr.update(0.1, None, None, face_lost_sec=config.FACE_LOST_ALERT_SEC)
        self.assertEqual(d.level, YELLOW)
        self.assertEqual(self.fake.calls[-1], (YELLOW, config.ALERT_MSG_FACE_LOST))


if __name__ == "__main__":
    unittest.main()
