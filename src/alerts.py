"""
alerts.py — Faz 4: seviye bazlı uyarılar, kademeli alarm ve Şoför Vardiya Değişimi Önerisi.

Müzik kullanılmaz. Yalnızca kısa, otomotiv tipi sesler:
  SARI    : tek kısa bip            + "Lütfen yola odaklanın" / yorgunlukta "... 30 dakika içinde ... mola verin"
  KIRMIZI : hızlı 3'lü alarm bip'i  + "Yüksek yorgunluk, en yakın güvenli yerde hemen mola verin"
  MİKRO UYKU: alarm anında, sonra mesaj; gözler kapalı kaldıkça alarm kademeli şiddetlenir.
              Alarm sesleri numpy ile bellekte WAV olarak üretilir (winsound.Beep şiddeti değiştiremez) ve
              PlaySound ile eşzamansız döngüde çalınır. Üç aşamada da sabit 1000 Hz ton: 1. aşama genlik
              0.40 aralıklı bip, 2. aşama 0.70 daha sık bip, 3. aşama 1.0 aralıksız düz ton.
              Gözler açılınca SND_PURGE ile susar.

Ses çıkışı bir "backend" üzerinden yapılır. Gerçek backend iki ayrı iş parçacığı kullanır:
  bip kanalı : bekleme olmadan çalar; kırmızı, bekleyen sarıyı geçersiz kılar; kademeli alarmı çalar
  ses kanalı : sesli mesajı bip bittikten sonra okur (önce bip, sonra konuşma). Türkçe Windows sesi
               (Microsoft Tolga, OneCore) çevrimdışı seçilir; yoksa pyttsx3 sesine düşülür.
Böylece kamera döngüsü donmaz ve yeni bir uyarı, önceki konuşma bitene kadar beklemez.
Testlerde sahte backend kullanılır.
"""
import io
import os
import queue
import tempfile
import threading
import time
import wave
from collections import deque
from dataclasses import dataclass
from typing import Optional

import numpy as np

from . import config

NONE, YELLOW, RED = "YOK", "SARI", "KIRMIZI"
_RANK = {NONE: 0, YELLOW: 1, RED: 2}

# Bip desenleri: (frekans Hz, süre ms). Tonlar kısa tutulur ki alarm durdurulunca en geç ~0.15 sn'de sussun.
BEEP_PATTERNS = {
    RED: [(1800, 150), (1200, 150)] * 3,              # 1. aşama: mevcut hızlı 3'lü alarm
    YELLOW: [(1000, 300)],
    NONE: [(800, 200), (800, 200)],                    # vardiya önerisi: iki orta bip
}
SAMPLE_RATE = 22050


def _tone(freq: float, ms: float, gain: float) -> np.ndarray:
    """Kenarları 5 ms yumuşatılmış sinüs ton (tık sesi olmasın)."""
    n = int(SAMPLE_RATE * ms / 1000)
    t = np.arange(n) / SAMPLE_RATE
    y = np.sin(2 * np.pi * freq * t)
    ramp = min(int(SAMPLE_RATE * 0.005), n // 2)
    if ramp:
        env = np.ones(n)
        env[:ramp] = np.linspace(0, 1, ramp)
        env[-ramp:] = np.linspace(1, 0, ramp)
        y *= env
    return gain * y


def _silence(ms: float) -> np.ndarray:
    return np.zeros(int(SAMPLE_RATE * ms / 1000))


def alarm_samples(stage: int, gain: float = None) -> np.ndarray:
    """Kademeli alarmın döngüde tekrarlanan bir periyodu (−1…1 aralığında örnekler).

    Üç aşamada da aynı sabit frekanslı, ciddi kokpit bip tonu (config.ALARM_FREQ_HZ); frekans dalgalanmaz.
    Aşama arttıkça hem şiddet (genlik) artar hem de bipler arası ara kısalır:
    1: genlik 0.40, 200 ms bip / 600 ms ara      2: genlik 0.70, 150 ms bip / 150 ms ara
    3: genlik 1.0, aralıksız düz ton (döngüde dikişsiz)
    """
    stage = min(max(stage, 1), 3)
    gain = config.ALARM_GAIN[stage] if gain is None else gain
    f = config.ALARM_FREQ_HZ
    if stage in config.ALARM_BEEP_MS:
        on, off = config.ALARM_BEEP_MS[stage]
        parts = [_tone(f, on, gain), _silence(off)]
    else:
        # Tam tur sayısında 0.5 sn'lik sürekli ton: başı ve sonu aynı fazda → döngüde tık/boşluk yok
        n = int(SAMPLE_RATE * 0.5)
        cycles = round(f * n / SAMPLE_RATE)
        parts = [gain * np.sin(2 * np.pi * cycles * np.arange(n) / n)]
    return np.concatenate(parts)


def alarm_wav(stage: int, gain: float = None) -> bytes:
    """alarm_samples'ı 16 bit mono WAV baytlarına çevirir (bellekte, wave modülüyle)."""
    pcm = (np.clip(alarm_samples(stage, gain), -1, 1) * 32767).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class SilentBackend:
    """Ses çıkarmaz; testler ve sessiz mod için."""
    def play(self, level: str, message: Optional[str]):
        pass

    def set_alarm(self, stage: int):
        pass

    def stop(self):
        pass


class AlarmEscalator:
    """Kademeli alarm aşaması: 0 (yok), 1 (ilk uyarı), 2 (tiz/sık), 3 (aralıksız).

    critical: True = tehlike sürüyor (gözler kapalı, mikro uyku), False = bitti (gözler açık),
              None = bilinmiyor (yüz görünmüyor). Bilinmiyorsa alarm sürer: başı düşen bir sürücü
              kameradan çıkabilir; bu durumda susmak en kötü seçenek olur.
    """

    def __init__(self, stage2_sec: float = None, stage3_sec: float = None):
        self.stage2_sec = config.ALARM_STAGE2_SEC if stage2_sec is None else stage2_sec
        self.stage3_sec = config.ALARM_STAGE3_SEC if stage3_sec is None else stage3_sec
        self.reset()

    def reset(self):
        self._since = None
        self.stage = 0

    def update(self, t: float, critical: Optional[bool]) -> int:
        if critical is None:
            critical = self._since is not None
        if not critical:
            self.reset()
            return 0
        if self._since is None:
            self._since = t
        d = t - self._since
        self.stage = 3 if d >= self.stage3_sec else 2 if d >= self.stage2_sec else 1
        return self.stage


def _find_tts(language: str = None):
    """Verilen dildeki Windows sesiyle konuşan bir fonksiyon döndürür; yoksa None.

    Microsoft Tolga gibi yeni sesler yalnızca OneCore kataloğundadır, pyttsx3 (SAPI5) bunları görmez.
    SAPI'ye OneCore kataloğu verilerek aynı ses ek paket ve internet olmadan kullanılır.
    """
    language = language or config.TTS_LANGUAGE
    lcid = {"tr-TR": "41f"}.get(language, "")
    try:
        import comtypes.client as cc
        voice = cc.CreateObject("SAPI.SpVoice")
        for category in (r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices",
                         r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech\Voices"):
            cat = cc.CreateObject("SAPI.SpObjectTokenCategory")
            try:
                cat.SetId(category, False)
            except Exception:
                continue
            tokens = cat.EnumerateTokens()
            for i in range(tokens.Count):
                tok = tokens.Item(i)
                langs = tok.GetAttribute("Language").lower().split(";")
                if lcid and lcid in [l.lstrip("0") for l in langs]:
                    voice.Voice = tok
                    voice.Rate = config.TTS_RATE
                    # 1 = eşzamansız, 2 = önceki konuşmayı kes (yeni uyarı eskisini beklemez);
                    # boş metin = yalnızca kes (gözler açılınca)
                    return lambda text: voice.Speak(text or "", 1 | 2), tok.GetDescription()
    except Exception:
        pass
    return None, None


def _pyttsx3_tts():
    import pyttsx3
    engine = pyttsx3.init()
    engine.setProperty("rate", 175)
    for v in engine.getProperty("voices"):      # SAPI5'te Türkçe ses varsa onu seç
        if any("tr" in str(lang).lower() for lang in (v.languages or [])) or "turk" in v.name.lower():
            engine.setProperty("voice", v.id)
            break

    def speak(text):
        if not text:                             # pyttsx3 konuşmayı kesemez; yalnızca yenisini okumaz
            return
        engine.say(text)
        engine.runAndWait()
    return speak, "pyttsx3"


class SoundBackend:
    """winsound ile bip ve kademeli alarm, Türkçe Windows sesiyle kısa sesli mesaj.

    Eksik kütüphanede sessizce düşer; ses hatası izlemeyi asla durdurmaz.
    """

    def __init__(self, voice: bool = config.ALERT_VOICE_ENABLED):
        self.voice = voice
        self.voice_name = None
        try:
            import winsound
            self._winsound = winsound
        except ImportError:
            self._winsound = None
        self._oneshot = None                     # (seviye, mesaj) — çalınmayı bekleyen tek seferlik uyarı
        self._stage = 0                          # kademeli alarm aşaması (1–3 döngüde çalar)
        self._alarm_files = self._write_alarm_files()
        self._alarm_q = queue.Queue()            # PlaySound çağrıları ayrı iş parçacığında (durdurma
        threading.Thread(target=self._alarm_loop, daemon=True).start()   # ~0.2 sn sürebilir)
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._closed = False
        self._speech = queue.Queue(maxsize=1)
        self._spoken = {}                        # mesaj → son okunma zamanı (tekrar sınırı)
        threading.Thread(target=self._beep_loop, daemon=True).start()
        if voice:
            threading.Thread(target=self._voice_loop, daemon=True).start()

    # ---- dış arayüz (kamera döngüsünden çağrılır, hiç beklemez) ----
    def play(self, level: str, message: Optional[str]):
        with self._lock:
            pending = self._oneshot
            # Kırmızı her zaman öne geçer; daha düşük seviye bekleyen kırmızıyı silmez
            if pending is None or _RANK.get(level, 0) >= _RANK.get(pending[0], 0):
                self._oneshot = (level, message)
        self._wake.set()

    def set_alarm(self, stage: int):
        """Kademeli alarm: aşamanın WAV'ı eşzamansız döngüde çalar; 0 → SND_PURGE ile susar.
        Kamera döngüsünü bekletmez: çağrı alarm iş parçacığına iletilir."""
        self._stage = stage
        self._alarm_q.put(stage)
        self._wake.set()

    def _alarm_loop(self):
        while True:
            stage = self._alarm_q.get()
            while not self._alarm_q.empty():     # arada biriken değişikliklerden yalnızca sonuncusu
                stage = self._alarm_q.get_nowait()
            ws = self._winsound
            try:
                if ws is None or not self._alarm_files:
                    if stage:
                        print("\a", end="", flush=True)
                elif stage <= 0:
                    ws.PlaySound(None, ws.SND_PURGE)
                else:
                    # SND_MEMORY eşzamansız çalınamadığı için (RuntimeError) WAV geçici dosyadan çalınır
                    ws.PlaySound(self._alarm_files[min(stage, 3)],
                                 ws.SND_FILENAME | ws.SND_ASYNC | ws.SND_LOOP | ws.SND_NODEFAULT)
            except Exception as e:               # ses hatası izlemeyi durdurmaz
                print("Alarm sesi çalınamadı:", e)

    def silence_voice(self):
        """Gözler açıldı / uyarı seviyesi düştü: bekleyen mesajı sil, süren konuşmayı kes."""
        try:
            self._speech.get_nowait()
        except queue.Empty:
            pass
        try:
            self._speech.put_nowait(None)        # None → ses iş parçacığı konuşmayı keser
        except queue.Full:
            pass

    def stop(self):
        self.set_alarm(0)
        self.silence_voice()
        self._closed = True
        self._wake.set()

    @staticmethod
    def _write_alarm_files():
        """Üç aşamanın WAV'ı bellekte üretilir ve geçici klasöre yazılır.

        Dosya adı içeriğin özetini taşır (alarm_<aşama>_<özet>.wav): ses değişirse ad da değişir, eski bir
        ses asla çalınmaz. Klasördeki eski alarm dosyaları silinir. (Önceki sürüm dosyayı yalnızca boyut
        değişince yeniliyordu; eşit uzunluktaki eski siren dosyası bu yüzden kalmıştı.)
        """
        try:
            import hashlib
            folder = os.path.join(tempfile.gettempdir(), "surucu_kds_alarm")
            os.makedirs(folder, exist_ok=True)
            files = {}
            for stage in (1, 2, 3):
                data = alarm_wav(stage)
                digest = hashlib.sha1(data).hexdigest()[:10]
                path = os.path.join(folder, f"alarm_{stage}_{digest}.wav")
                if not os.path.exists(path):
                    with open(path, "wb") as f:
                        f.write(data)
                files[stage] = path
            keep = {os.path.basename(p) for p in files.values()}
            for name in os.listdir(folder):
                if name.endswith(".wav") and name not in keep:
                    try:
                        os.remove(os.path.join(folder, name))
                    except OSError:
                        pass                     # başka bir oturum çalıyor olabilir
            return files
        except Exception as e:
            print("Alarm sesleri hazırlanamadı (yalnızca bip):", e)
            return {}

    # ---- iş parçacıkları ----
    def _tone(self, freq, ms):
        if freq <= 0:
            time.sleep(ms / 1000)
        elif self._winsound is None:
            print("\a", end="", flush=True)
            time.sleep(ms / 1000)
        else:
            self._winsound.Beep(freq, ms)

    def _beep_loop(self):
        while not self._closed:
            try:
                with self._lock:
                    item, self._oneshot = self._oneshot, None
                if item:
                    level, message = item
                    if not self._stage:          # kademeli alarm çalıyorsa ayrıca bip yok, yalnızca mesaj
                        for f, ms in BEEP_PATTERNS.get(level, BEEP_PATTERNS[NONE]):
                            self._tone(f, ms)
                    if self.voice and message:
                        self._say(message)       # bip bitti → şimdi konuş
                else:
                    self._wake.wait(0.5)
                    self._wake.clear()
            except Exception as e:               # ses hatası sürüşü izlemeyi asla durdurmamalı
                print("Ses uyarısı çalınamadı:", e)
                time.sleep(0.5)

    def _say(self, text):
        now = time.monotonic()
        last = self._spoken.get(text)
        if last is not None and now - last < config.VOICE_REPEAT_SEC:
            return                               # aynı mesaj az önce okundu: tekrar etme (bip yeter)
        self._spoken[text] = now
        try:
            self._speech.get_nowait()            # okunmamış eski mesaj varsa yenisi geçer
        except queue.Empty:
            pass
        try:
            self._speech.put_nowait(text)
        except queue.Full:
            pass

    def _voice_loop(self):
        # COM nesnesi kullanıldığı iş parçacığında kurulur; bir kez kurulup ısıtılır (ilk mesaj gecikmez)
        try:
            import comtypes
            comtypes.CoInitialize()
        except Exception:
            pass
        speak, self.voice_name = _find_tts()
        if speak is None:
            try:
                speak, self.voice_name = _pyttsx3_tts()
            except Exception as e:
                print("Sesli mesaj kullanılamıyor (yalnızca bip):", e)
                return
        while True:
            try:
                text = self._speech.get(timeout=0.5)
            except queue.Empty:
                if self._closed:
                    return
                continue
            try:
                speak(text)
            except Exception as e:
                print("Sesli mesaj okunamadı:", e)


@dataclass
class ShiftAdvice:
    reason: str
    tier: int = 3                    # 1 kısa mola/takip · 2 dinlenme + yedek şoför · 3 şoför değişimi
    message: str = ""

    def __post_init__(self):
        if not self.message:
            self.message = config.ALERT_MSG_SHIFT_TIER[self.tier]


@dataclass
class AlertDecision:
    level: str                       # YOK | SARI | KIRMIZI (şu an ekranda gösterilecek)
    message: Optional[str]           # seviye mesajı
    fired: bool                      # Bu karede ses/uyarı tetiklendi mi
    shift: Optional[ShiftAdvice]     # Vardiya önerisi (varsa)
    shift_fired: bool = False
    alarm_stage: int = 0             # kademeli alarm aşaması (0 yok, 1–3)


class ShiftAdvisor:
    """Süre ve tekrarlayan uyarılara bakarak kademeli öneri verir (mola → yedek şoför → değişim)."""

    def __init__(self):
        self.reset()

    def reset(self, t0: Optional[float] = None):
        self._t0 = t0
        self._alerts = deque()       # (t, seviye, mikro uyku mu)
        self._last_advice_t = None
        self._last_tier = 0
        self.advice = None

    def register(self, t: float, level: str, microsleep: bool = False):
        self._alerts.append((t, level, microsleep))

    def update(self, t: float):
        """(öneri, bu karede yeniden duyurulsun mu) döndürür."""
        if self._t0 is None:
            self._t0 = t
        while self._alerts and self._alerts[0][0] < t - config.SHIFT_WINDOW_SEC:
            self._alerts.popleft()
        reds = sum(1 for _, lv, _ in self._alerts if lv == RED)
        sleeps = sum(1 for _, _, ms in self._alerts if ms)
        total = len(self._alerts)
        drive = t - self._t0
        win = f"Son {config.SHIFT_WINDOW_SEC / 60:.0f} dk içinde"

        tier, reason = 0, None
        if drive >= config.SHIFT_MAX_DRIVE_SEC:
            tier, reason = 3, f"Kesintisiz sürüş {drive / 60:.0f} dk (sınır {config.SHIFT_MAX_DRIVE_SEC / 60:.0f} dk)"
        elif sleeps >= config.SHIFT_TIER3_MICROSLEEP:
            tier, reason = 3, f"{win} {sleeps} mikro uyku"
        elif reds >= config.SHIFT_TIER3_RED:
            tier, reason = 3, f"{win} {reds} kırmızı uyarı"
        elif reds >= config.SHIFT_RED_COUNT:
            tier, reason = 2, f"{win} {reds} kırmızı uyarı"
        elif total >= config.SHIFT_ALERT_COUNT:
            tier, reason = 2, f"{win} {total} uyarı"
        elif reds >= config.SHIFT_TIER1_RED:
            tier, reason = 1, f"{win} {reds} kırmızı uyarı"
        elif total >= config.SHIFT_TIER1_TOTAL:
            tier, reason = 1, f"{win} {total} uyarı"

        if reason is None:
            self.advice, self._last_tier = None, 0
            return None, False
        self.advice = ShiftAdvice(reason, tier)
        # Kademe yükselince hemen, aynı kademede SHIFT_REPEAT_SEC aralıkla duyurulur
        due = (tier > self._last_tier or self._last_advice_t is None
               or t - self._last_advice_t >= config.SHIFT_REPEAT_SEC)
        self._last_tier = tier
        if due:
            self._last_advice_t = t
        return self.advice, due


class AlertManager:
    def __init__(self, backend=None):
        if backend is None:
            backend = SoundBackend() if config.ALERT_SOUND_ENABLED else SilentBackend()
        self.backend = backend
        self.advisor = ShiftAdvisor()
        self.escalator = AlarmEscalator()
        self.reset()

    def reset(self):
        self._cand, self._cand_since = NONE, None
        self._last_fire = {}         # seviye → son uyarı zamanı
        self.advisor.reset()
        self.counts = {YELLOW: 0, RED: 0}
        self._shown = NONE
        self._quiet_until = float("-inf")
        self.escalator.reset()
        if getattr(self, "_alarm_stage", 0):     # R tuşu: süren alarm susar
            set_alarm = getattr(self.backend, "set_alarm", None)
            if set_alarm:
                set_alarm(0)
        self._alarm_stage = 0

    @staticmethod
    def classify(fatigue, attention, face_lost_sec: float = 0.0):
        """Yorgunluk ve dikkat durumlarını tek uyarı seviyesine indirger. (seviye, mesaj)"""
        if face_lost_sec >= config.FACE_LOST_ALERT_SEC:
            return YELLOW, config.ALERT_MSG_FACE_LOST
        f = fatigue.level if fatigue else "DUSUK"
        a = attention.level if attention else "DUSUK"
        a_event = bool(attention and attention.event_active)
        if getattr(fatigue, "microsleep", False):
            return RED, config.ALERT_MSG_MICROSLEEP
        if f == "YUKSEK":
            return RED, config.ALERT_MSG_RED
        if a == "YUKSEK":
            return RED, config.ALERT_MSG_RED_ATTENTION
        if f == "ORTA":
            return YELLOW, config.ALERT_MSG_YELLOW_FATIGUE
        if a_event or a == "ORTA":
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
        hold = config.ALERT_HOLD_RED_SEC if level == RED else config.ALERT_HOLD_SEC
        held = level != NONE and (microsleep or face_lost or t - self._cand_since >= hold)

        # Kademeli alarm (önce: mikro uykuda alarm sesi mesajdan önce başlar): gözler kapalı kaldıkça şiddetlenir, açılınca hemen susar.
        # Yüz görünmüyorsa (fatigue yok) durum bilinmez → süren alarm kesilmez.
        critical = microsleep if fatigue is not None else None
        stage = self.escalator.update(t, critical)
        if stage != self._alarm_stage:
            if stage == 0:
                self._silence_voice()            # gözler açıldı: mesaj da susar
            self._alarm_stage = stage
            set_alarm = getattr(self.backend, "set_alarm", None)
            if set_alarm:
                set_alarm(stage)

        shown = level if held else NONE
        # Yalnızca KIRMIZIDAN düşüşte konuşma kesilir ve kısa sessizlik başlar. Sarı/dikkat mesajları
        # seviye titrese ya da dikkat olayı bitse de sonuna kadar okunur (uyuklamadan önceki uyarılar).
        if self._shown == RED and _RANK[shown] < _RANK[RED]:
            self._silence_voice()
            self._quiet_until = t + config.VOICE_QUIET_AFTER_RED_SEC
        self._shown = shown

        fired = False
        if held:
            cooldown = (config.ALERT_RED_COOLDOWN_SEC if level == RED
                        else config.ALERT_YELLOW_COOLDOWN_SEC)
            # Bekleme mesaj başınadır: dikkat uyarısı, hemen ardından gelen yorgunluk uyarısını susturmaz
            last = self._last_fire.get((level, message))
            if new_microsleep or last is None or t - last >= cooldown:
                self._last_fire[(level, message)] = t
                fired = True
                self.counts[level] += 1
                self.advisor.register(t, level, microsleep=new_microsleep)
                # Kırmızıdan yeni çıkıldıysa daha düşük seviyenin mesajı okunmaz (yalnızca bip + ekran)
                quiet = _RANK[level] < _RANK[RED] and t < self._quiet_until
                self.backend.play(level, None if quiet else message)


        shift, shift_due = self.advisor.update(t)
        if shift_due:
            self.backend.play(NONE, shift.message)
        return AlertDecision(shown, message if held else None,
                             fired, shift, shift_due, stage)

    def _silence_voice(self):
        silence = getattr(self.backend, "silence_voice", None)
        if silence:
            silence()

    def stop(self):
        """Oturum sonu / Q: süren alarmı hemen susturur."""
        self.escalator.reset()
        self._alarm_stage = 0
        stop = getattr(self.backend, "stop", None)
        if stop:
            stop()
