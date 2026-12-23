"""Faz 4 birim testleri (ses çıkmaz).  Çalıştırma:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
import threading
import time

from src.alerts import NONE, RED, YELLOW, AlarmEscalator, AlertManager, SoundBackend


class Fake:
    def __init__(self):
        self.calls = []
        self.stages = []
        self.stopped = False

    def play(self, level, message):
        self.calls.append((level, message))

    def set_alarm(self, stage):
        self.stages.append(stage)

    def stop(self):
        self.stopped = True


def closed_eyes(microsleep, new=False):
    return NS(level="YUKSEK" if microsleep else "DUSUK", microsleep=microsleep, new_microsleep=new)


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
        self.assertEqual(self.fake.calls[0], (YELLOW, config.ALERT_MSG_YELLOW_FATIGUE))
        self.assertIn("30 dakika", config.ALERT_MSG_YELLOW_FATIGUE)

    def test_red_message(self):
        drive(self.mgr, 3, fat("YUKSEK"))
        self.assertEqual(self.fake.calls[0], (RED, config.ALERT_MSG_RED))

    def test_brief_spike_is_ignored(self):
        drive(self.mgr, 0.5, fat("YUKSEK"))          # ALERT_HOLD_RED_SEC'ten kısa
        self.assertEqual(self.fake.calls, [])

    def test_cooldown_limits_repeats(self):
        drive(self.mgr, 10, fat("ORTA"))             # 12 sn cooldown → tek uyarı
        self.assertEqual(len(self.fake.calls), 1)
        drive(self.mgr, 15, fat("ORTA"), t0=10.1)
        self.assertEqual(len(self.fake.calls), 2)

    def test_attention_event_gives_yellow(self):
        drive(self.mgr, 3, fat("DUSUK"), att("DUSUK", event=True))
        self.assertEqual(self.fake.calls[0], (YELLOW, config.ALERT_MSG_YELLOW))

    def test_red_hold_is_shorter_than_yellow(self):
        """Kırmızıda bekleme kısa (her saniye önemli), sarıda titreme önleyici uzun bekleme sürer."""
        self.assertLess(config.ALERT_HOLD_RED_SEC, config.ALERT_HOLD_SEC)
        drive(self.mgr, config.ALERT_HOLD_RED_SEC + 0.1, fat("YUKSEK"))
        self.assertEqual(self.fake.calls[0][0], RED)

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


    def test_microsleep_has_own_message(self):
        d = self.mgr.update(0.0, closed_eyes(True, new=True), None)
        self.assertEqual(self.fake.calls[0], (RED, config.ALERT_MSG_MICROSLEEP))
        self.assertEqual(d.alarm_stage, 1)

    def test_alarm_escalates_while_eyes_closed_and_stops_when_open(self):
        t, stages = 0.0, []
        self.mgr.update(t, closed_eyes(True, new=True), None)
        while t < config.ALARM_STAGE3_SEC + 1:
            t += 0.1
            stages.append(self.mgr.update(t, closed_eyes(True), None).alarm_stage)
        self.assertEqual(sorted(set(stages)), [1, 2, 3])
        self.assertEqual(self.fake.stages, [1, 2, 3])
        d = self.mgr.update(t + 0.1, closed_eyes(False), None)     # gözler açıldı
        self.assertEqual(d.alarm_stage, 0)
        self.assertEqual(self.fake.stages[-1], 0)

    def test_alarm_continues_when_face_disappears(self):
        """Başı düşen sürücü kameradan çıkabilir: yüz yokken süren alarm susmaz."""
        self.mgr.update(0.0, closed_eyes(True, new=True), None)
        d = self.mgr.update(config.ALARM_STAGE3_SEC + 0.5, None, None, face_lost_sec=1.0)
        self.assertEqual(d.alarm_stage, 3)
        # Yüz yokken yeni alarm başlamaz
        self.assertEqual(AlertManager(Fake()).update(0.0, None, None, face_lost_sec=5.0).alarm_stage, 0)

    def test_reset_and_stop_silence_alarm(self):
        self.mgr.update(0.0, closed_eyes(True, new=True), None)
        self.mgr.update(config.ALARM_STAGE2_SEC + 0.1, closed_eyes(True), None)
        self.mgr.reset()                                           # R tuşu
        self.assertEqual(self.fake.stages[-1], 0)
        self.mgr.stop()                                            # Q / oturum sonu
        self.assertTrue(self.fake.stopped)

    def test_escalator_stages(self):
        e = AlarmEscalator(stage2_sec=1.0, stage3_sec=2.0)
        self.assertEqual(e.update(0.0, False), 0)
        self.assertEqual(e.update(0.0, None), 0)                   # bilinmiyor + alarm yok → yok
        self.assertEqual([e.update(t, True) for t in (1.0, 1.5, 2.1, 3.1)], [1, 1, 2, 3])
        self.assertEqual(e.update(3.5, None), 3)                   # bilinmiyor → sürer
        self.assertEqual(e.update(3.6, False), 0)

    def test_face_lost_gives_yellow_after_threshold(self):
        self.assertEqual(self.mgr.update(0.0, None, None, face_lost_sec=1.0).level, NONE)
        d = self.mgr.update(0.1, None, None, face_lost_sec=config.FACE_LOST_ALERT_SEC)
        self.assertEqual(d.level, YELLOW)
        self.assertEqual(self.fake.calls[-1], (YELLOW, config.ALERT_MSG_FACE_LOST))


class FakeWinsound:
    def __init__(self):
        self.tones = []

    def Beep(self, freq, ms):                  # gerçek ses yerine kısa bekleme
        self.tones.append((freq, time.monotonic()))
        time.sleep(ms / 10000)


class TestSoundBackend(unittest.TestCase):
    """Gerçek backend'in zamanlaması (ses çıkmaz: winsound taklit edilir, konuşma kapalı)."""

    def setUp(self):
        self.b = SoundBackend(voice=False)
        self.ws = self.b._winsound = FakeWinsound()

    def tearDown(self):
        self.b.stop()

    def wait_for(self, cond, timeout=2.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if cond():
                return True
            time.sleep(0.01)
        return False

    def test_play_returns_immediately_and_red_beeps(self):
        t = time.monotonic()
        self.b.play(RED, "x")
        self.assertLess(time.monotonic() - t, 0.05)               # kamera döngüsünü bekletmez
        self.assertTrue(self.wait_for(lambda: len(self.ws.tones) >= 6))
        self.assertEqual(self.ws.tones[0][0], 1800)

    def test_red_is_not_dropped_while_busy(self):
        """Eskiden önceki ses çalarken gelen kırmızı alarm atlanıyordu."""
        self.b.play(YELLOW, "a")
        self.b.play(RED, "b")
        self.assertTrue(self.wait_for(lambda: any(f == 1800 for f, _ in self.ws.tones)))

    def test_continuous_alarm_stops_quickly(self):
        self.b.set_alarm(3)
        self.assertTrue(self.wait_for(lambda: len(self.ws.tones) > 10))
        self.assertTrue(all(f in (2800, 2000) for f, _ in self.ws.tones))
        self.b.set_alarm(0)
        time.sleep(0.05)
        n = len(self.ws.tones)
        time.sleep(0.2)
        self.assertLessEqual(len(self.ws.tones) - n, 1)            # en fazla yarım kalan tek ton

    def test_stage2_is_higher_pitched(self):
        self.b.set_alarm(2)
        self.assertTrue(self.wait_for(lambda: len(self.ws.tones) >= 3))
        self.b.set_alarm(0)
        self.assertGreater(self.ws.tones[0][0], 1800)


class TestTurkishVoice(unittest.TestCase):
    def test_turkish_voice_selected_if_installed(self):
        """Windows'ta Türkçe ses (ör. Microsoft Tolga) kuruluysa seçilir; yoksa test atlanır."""
        if sys.platform != "win32":
            self.skipTest("yalnızca Windows")
        from src.alerts import _find_tts
        result = {}

        def probe():                            # COM, kendi iş parçacığında (gerçek kullanım gibi)
            import comtypes
            comtypes.CoInitialize()
            result["v"] = _find_tts("tr-TR")
        th = threading.Thread(target=probe)
        th.start()
        th.join(10)
        speak, name = result.get("v", (None, None))
        if speak is None:
            self.skipTest("Türkçe Windows sesi kurulu değil (pyttsx3'e düşülür)")
        self.assertTrue(callable(speak))
        self.assertIn("Turk", name)


if __name__ == "__main__":
    unittest.main()
