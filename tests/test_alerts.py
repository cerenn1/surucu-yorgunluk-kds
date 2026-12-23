"""Faz 4 birim testleri (ses çıkmaz).  Çalıştırma:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import config
import threading
import time

import io
import wave

import numpy as np

from src.alerts import (NONE, RED, SAMPLE_RATE, YELLOW, AlarmEscalator, AlertManager, SoundBackend,
                        alarm_samples, alarm_wav)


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
        reds = lambda: [c for c in self.fake.calls if c[0] == RED]
        n = len(reds())
        ms = NS(level="YUKSEK", microsleep=True, new_microsleep=True)
        d = self.mgr.update(3.2, ms, None)                    # cooldown içinde, bekleme yok
        self.assertTrue(d.fired)
        self.assertEqual(d.level, RED)
        self.assertEqual(len(reds()), n + 1)

    def test_shift_advice_is_tiered(self):
        """Az uyarıda kısa mola/takip, artan riskte yedek şoför, kritik durumda değişim önerilir."""
        tiers, t = [], 0.0
        for _ in range(config.SHIFT_TIER3_RED):
            drive(self.mgr, 2, fat("YUKSEK"), t0=t)
            d = drive(self.mgr, 7, fat("DUSUK"), t0=t + 2.1)
            tiers.append(d.shift.tier if d.shift else 0)
            t += 10
        self.assertEqual(tiers[0], 0)                          # tek kırmızı: öneri yok
        self.assertEqual(tiers[config.SHIFT_TIER1_RED - 1], 1)
        self.assertEqual(tiers[config.SHIFT_RED_COUNT - 1], 2)
        self.assertEqual(tiers[-1], 3)
        self.assertEqual(d.shift.message, config.ALERT_MSG_SHIFT)
        spoken = [c[1] for c in self.fake.calls if c[0] == NONE]
        self.assertEqual(spoken, [config.ALERT_MSG_SHIFT_TIER[k] for k in (1, 2, 3)])   # her kademe bir kez

    def test_two_microsleeps_recommend_driver_change(self):
        for t in (0.0, 20.0):
            self.mgr.update(t, closed_eyes(True, new=True), None)
            self.mgr.update(t + 1, closed_eyes(False), None)
        d = self.mgr.update(30.0, closed_eyes(False), None)
        self.assertEqual(d.shift.tier, 3)
        self.assertIn("mikro uyku", d.shift.reason)

    def test_no_speech_right_after_red_ends(self):
        """Göz açılınca PERCLOS yüksek kalır → sarı; Tolga hemen yeniden konuşmamalı (yalnızca bip)."""
        self.mgr.update(0.0, closed_eyes(True, new=True), None)          # mikro uyku: kırmızı + mesaj
        self.assertEqual(self.fake.calls[-1], (RED, config.ALERT_MSG_MICROSLEEP))
        drive(self.mgr, 3, fat("ORTA"), t0=0.5)                           # gözler açık, seviye Orta
        yellow = [c for c in self.fake.calls if c[0] == YELLOW]
        self.assertEqual(yellow, [(YELLOW, None)])                        # bip var, konuşma yok
        drive(self.mgr, 30, fat("ORTA"), t0=3.6)                          # sessizlik süresi bitti
        self.assertIn((YELLOW, config.ALERT_MSG_YELLOW_FATIGUE), self.fake.calls)

    def test_voice_silenced_when_eyes_open_or_level_drops(self):
        self.fake.silenced = 0
        self.fake.silence_voice = lambda: setattr(self.fake, "silenced", self.fake.silenced + 1)
        self.mgr.update(0.0, closed_eyes(True, new=True), None)
        self.mgr.update(0.5, closed_eyes(False), None)        # gözler açıldı
        self.assertGreaterEqual(self.fake.silenced, 1)
        n = self.fake.silenced
        drive(self.mgr, 30, fat("DUSUK"), t0=1)                # sessizlik süresi geçsin
        drive(self.mgr, 3, fat("ORTA"), t0=40)                 # sarı (uyuklama öncesi)
        self.assertIn((YELLOW, config.ALERT_MSG_YELLOW_FATIGUE), self.fake.calls)   # okunur
        drive(self.mgr, 1, fat("DUSUK"), t0=43.1)              # sarıdan düşüş: konuşma kesilmez
        self.assertEqual(self.fake.silenced, n)

    def test_yellow_and_attention_messages_spoken_in_normal_flow(self):
        drive(self.mgr, 3, fat("DUSUK"), att("DUSUK", event=True))
        drive(self.mgr, 1, fat("DUSUK"), att(), t0=3.1)                 # bakış yola döndü
        drive(self.mgr, 3, fat("ORTA"), t0=4.2)
        msgs = [c[1] for c in self.fake.calls if c[0] == YELLOW]
        self.assertEqual(msgs, [config.ALERT_MSG_YELLOW, config.ALERT_MSG_YELLOW_FATIGUE])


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
    """winsound taklidi: ses çıkmaz, çağrılar kaydedilir."""
    SND_FILENAME, SND_ASYNC, SND_LOOP, SND_PURGE, SND_NODEFAULT = 0x20000, 0x1, 0x8, 0x40, 0x2

    def __init__(self):
        self.tones = []
        self.sounds = []

    def Beep(self, freq, ms):                  # gerçek ses yerine kısa bekleme
        self.tones.append((freq, time.monotonic()))
        time.sleep(ms / 10000)

    def PlaySound(self, sound, flags):
        self.sounds.append((sound, flags))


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

    def test_stages_loop_async_and_purge_stops(self):
        ws = self.ws
        loop = ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_LOOP
        for stage in (1, 2, 3):
            t = time.monotonic()
            self.b.set_alarm(stage)
            self.assertLess(time.monotonic() - t, 0.05)            # eşzamansız: beklemez
            self.assertTrue(self.wait_for(lambda: ws.sounds and ws.sounds[-1][0]
                                          and f"alarm_{stage}_" in ws.sounds[-1][0]))
            path, flags = ws.sounds[-1]
            self.assertEqual(flags & loop, loop)                   # döngüde, eşzamansız
            self.assertIn(f"alarm_{stage}_", path)
            with wave.open(path, "rb") as w:                       # gerçekten geçerli bir WAV
                self.assertGreater(w.getnframes(), 1000)
        t = time.monotonic()
        self.b.set_alarm(0)                                        # gözler açıldı / R / Q
        self.assertLess(time.monotonic() - t, 0.05)
        self.assertTrue(self.wait_for(lambda: ws.sounds[-1] == (None, ws.SND_PURGE)))

    def test_alarm_files_are_content_named_and_old_ones_removed(self):
        """Ses değişirse dosya adı da değişir; eski (ör. siren) dosyası kalmaz ve çalınmaz."""
        import os
        folder = os.path.dirname(self.b._alarm_files[3])
        stale = os.path.join(folder, "alarm_3_100.wav")
        with open(stale, "wb") as f:
            f.write(b"eski")
        files = SoundBackend._write_alarm_files()
        self.assertFalse(os.path.exists(stale))
        for stage, path in files.items():
            with open(path, "rb") as f:
                self.assertEqual(f.read(), alarm_wav(stage))

    def test_no_extra_beep_while_alarm_loops(self):
        """Mikro uykuda alarm WAV'ı çalarken tek seferlik bip eklenmez (yalnızca mesaj)."""
        self.b.set_alarm(1)
        self.b.play(RED, "x")
        time.sleep(0.2)
        self.assertEqual(self.ws.tones, [])


class TestAlarmSound(unittest.TestCase):
    """Bellekte üretilen alarm seslerinin şiddeti ve biçimi."""

    def test_gain_increases_by_stage(self):
        peaks = [np.abs(alarm_samples(s)).max() for s in (1, 2, 3)]
        for got, want in zip(peaks, (config.ALARM_GAIN[1], config.ALARM_GAIN[2], config.ALARM_GAIN[3])):
            self.assertAlmostEqual(got, want, delta=0.01)
        self.assertLess(peaks[0], peaks[1])
        self.assertLess(peaks[1], peaks[2])

    @staticmethod
    def dominant_freq(stage):
        y = alarm_samples(stage)
        spec = np.abs(np.fft.rfft(y))
        return np.fft.rfftfreq(len(y), 1 / SAMPLE_RATE)[spec.argmax()]

    def test_same_fixed_frequency_in_all_stages(self):
        """Siren dalgalanması yok: üç aşamada da aynı sabit kokpit tonu."""
        for s in (1, 2, 3):
            self.assertAlmostEqual(self.dominant_freq(s), config.ALARM_FREQ_HZ, delta=30)
        self.assertLessEqual(config.ALARM_FREQ_HZ, 1200)                  # ciddi, aşırı tiz olmayan ton
        y = alarm_samples(3)                                       # 3. aşamada anlık frekans sabit
        crossings = np.where(np.diff(np.signbit(y)))[0]
        periods = np.diff(crossings[::2])
        self.assertLess(periods.max() - periods.min(), 2)

    @staticmethod
    def on_windows(stage):
        """5 ms pencerelerde ses var mı (zarf)."""
        y = alarm_samples(stage)
        win = SAMPLE_RATE // 200
        return np.array([np.abs(y[i:i + win]).max() > 0.05 for i in range(0, len(y) - win, win)])

    def test_stage2_beeps_more_often_with_shorter_pauses(self):
        def stats(stage):
            on = self.on_windows(stage)
            onsets = int(np.sum(on[1:] & ~on[:-1]) + on[0])
            longest, run = 0, 0
            for v in on:
                run = 0 if v else run + 1
                longest = max(longest, run)
            return onsets / (len(on) * 0.005), longest      # bip/sn, en uzun sessizlik (pencere)
        rate1, gap1 = stats(1)
        rate2, gap2 = stats(2)
        self.assertGreater(rate2, rate1)
        self.assertLess(gap2, gap1)

    def test_stage3_is_continuous_and_loops_seamlessly(self):
        y = alarm_samples(3)
        win = SAMPLE_RATE // 100                                   # 10 ms pencereler
        rms = [np.sqrt(np.mean(y[i:i + win] ** 2)) for i in range(0, len(y) - win, win)]
        self.assertGreater(min(rms), 0.5)                          # hiç sessiz an yok
        # Döngü dikişindeki adım, dalganın kendi içindeki en büyük ardışık örnek farkını aşmaz (tık yok)
        self.assertLessEqual(abs(y[0] - y[-1]), np.abs(np.diff(y)).max() + 1e-6)

    def test_wav_bytes(self):
        data = alarm_wav(3)
        with wave.open(io.BytesIO(data), "rb") as w:
            self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, SAMPLE_RATE))
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        self.assertGreater(np.abs(pcm).max(), 32000)               # tam şiddet


class TestVoiceRepeat(unittest.TestCase):
    def test_same_message_not_repeated_within_cooldown_and_silence_clears_queue(self):
        b = SoundBackend(voice=False)
        b.stop()                                                   # iş parçacıkları dursun, kuyruğu elle okuyalım
        time.sleep(0.6)
        b._say("Yorgunluk tespit edildi")
        self.assertEqual(b._speech.get_nowait(), "Yorgunluk tespit edildi")
        b._say("Yorgunluk tespit edildi")                          # VOICE_REPEAT_SEC içinde: okunmaz
        self.assertTrue(b._speech.empty())
        b._say("Başka mesaj")
        b.silence_voice()                                          # bekleyen silinir, kesme işareti konur
        self.assertIsNone(b._speech.get_nowait())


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
