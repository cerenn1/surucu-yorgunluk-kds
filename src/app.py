"""
app.py — Tam sistem canlı uygulaması (Faz 2-5).

  Kamera → CLAHE → Yüz ağı → EAR/MAR/Pitch/Yaw
        → FatigueMonitor   (Faz 2: PERCLOS + 0-100 yorgunluk riski)
        → AttentionMonitor (Faz 3: yoldan göz ayırma / aşağı bakma)
        → AlertManager     (Faz 4: sarı/kırmızı uyarı + vardiya önerisi)
        → SessionLogger    (Faz 5: logs/*.csv)

Kayıtlı kişisel profil gerekir (önce Faz 1 / run_phase1 ile kalibrasyon).
Akış: 3 sn poz kalibrasyonu (S ile atlanır) → izleme.
Kısayollar: Q/ESC çıkış · N gece simülasyonu · C CLAHE · M yüz ağı · R poz kalibrasyonu + skorları sıfırla
            G doğrulama etiketi: "şu an gerçekten göz kapatıyorum" (bas: başla, tekrar bas: bitir)
"""
import time
from contextlib import contextmanager, nullcontext

import cv2

from . import config
from .alerts import RED as ALERT_RED, YELLOW as ALERT_YELLOW, AlertManager
from .attention import KIND_LABELS, AttentionMonitor
from .calibration import PoseRecalibrator, load_profile, save_profile
from .camera import CameraError, CameraSession
from .face_landmarks import FaceMeshDetector, ModelError, draw_face_mesh
from .fatigue import LEVEL_LABELS, FatigueMonitor
from .geometry import draw_pose_axis, estimate_head_pose, mean_ear, mouth_aspect_ratio
from .pdf_report import create_pdf_report
from .preprocessing import LightingEnhancer, simulate_night
from .session_log import SessionLogger
from .ui import (CYAN, GRAY, GREEN, RED, WHITE, YELLOW, draw_texts, panel, progress_bar,
                 text_width, wrap_text)

LEVEL_COLOR = {"DUSUK": GREEN, "ORTA": YELLOW, "YUKSEK": RED}
PANEL_ALPHA = 0.78          # Sağ panellerin koyuluğu (açık arka planda okunabilirlik)
FACE_LOST_RESET_SEC = 5.0   # Yüz bu kadar süre kayıpsa PERCLOS penceresi sıfırlanır


def show_error(e: Exception) -> None:
    """Kullanıcıya traceback yerine anlaşılır, çözüm önerili hata mesajı."""
    print("\n" + "=" * 70 + f"\nHATA: {e}\n" + "=" * 70)


def run_system(driver_name: str, attention: bool = True, alerts: bool = True,
               log: bool = True, pose_recal: bool = True):
    """
    Canlı izlemeyi çalıştırır. Modüller ayrı ayrı açılıp kapatılabilir:
      attention  : Faz 3 dikkat dağınıklığı paneli
      alerts     : Faz 4 sesli/ekran uyarıları ve vardiya önerisi (dikkat modülünü de açar)
      log        : Faz 5 CSV kaydı (yol: run_system.last_log_path); config.PDF_AUTO_REPORT açıksa
                   oturum sonunda PDF Sürücü Güvenlik Raporu da üretilir (run_system.last_pdf_path)
      pose_recal : Oturum başında 3 sn poz kalibrasyonu (Pitch/Yaw bazalını tazeler)
    Oturum sonunda son FatigueState'i döndürür. Kamera/model/profil sorunu olursa çökmez:
    anlaşılır bir mesaj yazar ve None döndürür.
    """
    run_system.last_log_path = run_system.last_pdf_path = None
    try:
        state = _run_system(driver_name, attention, alerts, log, pose_recal)
    except (CameraError, ModelError) as e:
        show_error(e)
        return None
    if run_system.last_log_path and config.PDF_AUTO_REPORT:
        try:
            run_system.last_pdf_path = create_pdf_report(run_system.last_log_path, driver_name)
            print("PDF Sürücü Güvenlik Raporu:", run_system.last_pdf_path)
        except Exception as e:      # rapor hatası oturum kaydını asla bozmamalı
            show_error(f"PDF raporu oluşturulamadı ({e}). CSV kaydı korunuyor: {run_system.last_log_path}")
    return state


def _run_system(driver_name, attention, alerts, log, pose_recal):
    profile = load_profile(driver_name)
    if profile is None:
        show_error(f"'{driver_name}' için kayıtlı profil yok. Önce run_phase1(\"{driver_name}\") ile kalibre edin.")
        return None
    print("Profil yüklendi:", profile.summary())

    attention = attention or alerts
    alert_mgr = AlertManager() if alerts else None
    logger = SessionLogger(driver_name) if log else None
    run_system.last_log_path = logger.path if logger else None
    if logger:
        print("Sürüş kaydı:", logger.path)

    recal = PoseRecalibrator()
    monitor = att_monitor = None

    def start_monitoring(p):
        nonlocal monitor, att_monitor
        monitor = FatigueMonitor(p)
        att_monitor = AttentionMonitor(p) if attention else None

    if pose_recal:
        phase = "POZ"
    else:
        phase = "IZLEME"
        start_monitoring(profile)

    enhancer = LightingEnhancer()
    night_mode, show_mesh = False, True
    state = att = decision = None
    last_face_t = time.monotonic()
    cam_lost_since, reopened = None, False
    fps, last_frame_t = 0.0, None
    # G tuşu: YALNIZCA test/doğrulama aracı. Testi yapan kişi "şu an gerçekten göz kapatıyorum" diye
    # işaretler (ground truth); CSV'ye yazılır ve evaluation.py TP/FP/FN hesaplar. Tespit, uyarı ve alarm
    # mantığına hiçbir etkisi yoktur; gerçek sürüşte sürücünün basması beklenmez.
    label = False

    # Kayıt dosyası ilk açılır, son kapanır: kamera/model hatasında da düzgün kapanır
    # Q/ESC, pencere kapatma veya hata: süren kademeli alarm hemen susar (_silence_on_exit)
    with (logger or nullcontext()), _silence_on_exit(alert_mgr), FaceMeshDetector() as detector, \
            CameraSession() as cam:
        while True:
            ok, frame = cam.read()
            if not ok or frame is None:
                # Kamera koptu (USB çıktı, başka uygulama aldı): bir kez yeniden bağlan, olmazsa
                # oturumu kayıtları koruyarak düzgünce bitir. Pencere donmasın diye waitKey.
                cam_lost_since = cam_lost_since or time.monotonic()
                if time.monotonic() - cam_lost_since > config.CAMERA_LOST_SEC:
                    if not reopened:
                        print("Kameradan görüntü gelmiyor, yeniden bağlanılıyor...")
                        reopened = True
                        if cam.reopen():
                            print("Kamera yeniden bağlandı.")
                            cam_lost_since = None
                            continue
                    print("Kameradan görüntü alınamıyor; oturum kaydedilip kapatılıyor.")
                    break
                cv2.waitKey(30)
                continue
            cam_lost_since, reopened = None, False

            if night_mode:
                frame = simulate_night(frame)
            frame, bright = enhancer.apply(frame)
            h, w = frame.shape[:2]

            landmarks = detector.detect(frame)
            now = time.monotonic()
            if last_frame_t is not None and now > last_frame_t:
                inst = 1.0 / (now - last_frame_t)
                fps = inst if fps == 0 else 0.9 * fps + 0.1 * inst
            last_frame_t = now
            pose = None
            if landmarks is not None:
                pose = estimate_head_pose(landmarks, w, h)
                if show_mesh:
                    draw_face_mesh(frame, landmarks)
                if pose is not None:
                    draw_pose_axis(frame, landmarks, pose)

            # ---- Aşama 1: oturum başı poz kalibrasyonu ----
            if phase == "POZ":
                if pose is not None:
                    recal.add(now, pose.pitch, pose.yaw, pose.roll)
                if recal.done(now):
                    updated = recal.apply(profile)
                    if updated is None:
                        print("Poz kalibrasyonu tekrarlanıyor:", recal.failure)
                        failure = recal.failure
                        recal.start(now)
                        recal.failure = failure
                    else:
                        print(f"Poz bazalı güncellendi: Pitch {profile.pitch_base:+.1f}° -> "
                              f"{updated.pitch_base:+.1f}°, Yaw {profile.yaw_base:+.1f}° -> {updated.yaw_base:+.1f}°")
                        profile = updated
                        save_profile(profile)
                        start_monitoring(profile)
                        phase = "IZLEME"
                frame = render_pose_recal_hud(frame, recal, now, pose is not None)

            # ---- Aşama 2: izleme ----
            else:
                if pose is not None:
                    state = monitor.update(now, mean_ear(landmarks),
                                           mouth_aspect_ratio(landmarks), pose.pitch)
                    if att_monitor:
                        att = att_monitor.update(now, pose.yaw, pose.pitch)
                    if alert_mgr:
                        decision = alert_mgr.update(now, state, att)
                    last_face_t = now
                    if logger:
                        logger.log(now, state, att, decision, pose, fps=fps, label=label)
                else:
                    lost = now - last_face_t
                    if lost > FACE_LOST_RESET_SEC and state is not None:
                        # Sürüş süresi, uyarı geçmişi ve olay sayaçları korunur
                        monitor.reset(keep_counts=True)
                        if att_monitor:
                            att_monitor.reset()
                        state = att = None
                    if alert_mgr:   # ≥ 3 sn yüz yoksa "Yüz algılanamıyor" uyarısı
                        decision = alert_mgr.update(now, None, None, face_lost_sec=lost)
                    if logger:
                        logger.log(now, decision=decision, face=False, fps=fps, label=label)

                frame = render_risk_hud(frame, state, landmarks is not None, monitor)
                if att_monitor:
                    frame = render_attention_hud(frame, att)
                if decision:
                    frame = render_alert_hud(frame, decision)
            frame = render_status_hints(frame, landmarks is not None, bright.label == "Karanlık",
                                        night_mode)
            frame = render_top_bar(frame, fps, label)

            key = cam.show(frame)
            if key in (ord("q"), ord("Q"), 27) or cam.window_closed():
                break
            elif key in (ord("n"), ord("N")):
                night_mode = not night_mode
            elif key in (ord("c"), ord("C")):
                enhancer.enabled = not enhancer.enabled
            elif key in (ord("m"), ord("M")):
                show_mesh = not show_mesh
            elif key in (ord("g"), ord("G")):
                label = not label
            elif key in (ord("s"), ord("S")) and phase == "POZ":
                print("Poz kalibrasyonu atlandı, kayıtlı bazal kullanılıyor.")
                start_monitoring(profile)
                phase = "IZLEME"
            elif key in (ord("r"), ord("R")):
                # Poz yeniden kalibre edilir; skorlar ve uyarı geçmişi sıfırlanır
                if alert_mgr:
                    alert_mgr.reset()
                state = att = decision = None
                recal.start(now)
                phase = "POZ"
    run_system.last_log_path = logger.path if logger and logger.rows else None
    return state


@contextmanager
def _silence_on_exit(alert_mgr):
    try:
        yield
    finally:
        if alert_mgr:
            alert_mgr.stop()


def render_pose_recal_hud(frame, recal, now, face_found):
    """Oturum başı poz kalibrasyonu ekranı."""
    h, w = frame.shape[:2]
    panel(frame, w // 2 - 280, h // 2 - 70, w // 2 + 280, h // 2 + 80, alpha=0.75)
    progress_bar(frame, w // 2 - 240, h // 2 + 30, 480, 20, recal.progress(now))
    texts = [("POZ KALİBRASYONU", (w // 2 - 120, h // 2 - 62), CYAN, 26),
             ("Yola bakar gibi kameraya düz bakın, sabit durun", (w // 2 - 245, h // 2 - 22), WHITE, 19),
             (f"{recal.n} kare   ·   S: atla", (w // 2 - 240, h // 2 + 56), GRAY, 15)]
    if recal.failure:
        texts.append((f"Tekrar: {recal.failure}", (w // 2 - 240, h // 2 + 4), YELLOW, 16, 1))
    return draw_texts(frame, texts)


SHORTCUTS = "Q: Çıkış   N: Gece   C: CLAHE   M: Ağ   R: Poz kalibrasyonu   G: Etiket"


def render_top_bar(frame, fps, label=False):
    """
    Sol üst: kısayollar + FPS (+ etiket açıksa kırmızı rozet), açık arka planda da
    okunsun diye koyu yarı saydam şerit üzerinde.
    """
    panel(frame, 10, 8, 545, 56, alpha=0.75)
    texts = [(SHORTCUTS, (20, 14), (225, 225, 225), 14),
             (f"FPS {fps:4.1f}", (20, 34), GREEN if fps >= 15 else YELLOW, 15, 1)]
    if label:
        cv2.rectangle(frame, (110, 33), (365, 53), (40, 40, 200), -1)
        texts.append(("ETİKET: GÖZ KAPALI (G: bitir)", (118, 35), WHITE, 14))
    return draw_texts(frame, texts)


def render_status_hints(frame, face_found, dark, night_mode):
    """Yüz yoksa nedenine göre yönlendirme (karanlık ortam / kameraya bakma)."""
    if face_found:
        return frame
    h, w = frame.shape[:2]
    texts = [("YÜZ ALGILANAMADI — kameraya bakın", (w // 2 - 190, h - 60), RED, 24, 2)]
    if dark:
        hint = ("Gece simülasyonu açık (N ile kapatın)" if night_mode
                else "Ortam çok karanlık: kabin ışığını açın veya yüzünüzü aydınlatın")
        panel(frame, w // 2 - 300, h - 30, w // 2 + 300, h - 4, alpha=0.75)
        texts.append((hint, (w // 2 - 290, h - 28), YELLOW, 17))
    return draw_texts(frame, texts)


def render_risk_hud(frame, st, face_found, monitor):
    h, w = frame.shape[:2]
    texts = []
    x0 = w - 330
    panel(frame, x0, 10, w - 10, 258, alpha=PANEL_ALPHA)
    texts.append(("YORGUNLUK RİSKİ", (x0 + 10, 16), CYAN, 17))

    if st is None:
        texts.append(("Ölçüm bekleniyor...", (x0 + 10, 50), GRAY, 18))
    else:
        color = LEVEL_COLOR[st.level]
        texts += [
            (f"{st.score:5.1f} / 100", (x0 + 10, 40), color, 32, 2),
            (f"Seviye: {LEVEL_LABELS[st.level]}", (x0 + 10, 82), color, 20, 2),
            (f"PERCLOS (60 sn): %{100 * st.perclos:4.1f}", (x0 + 10, 112), WHITE, 17),
            (f"MİKRO UYKU  {st.closed_sec:.1f} sn" if st.microsleep else
             f"Gözler: {'KAPALI' if st.eye_closed else 'açık'}   EAR {st.ear:.3f}",
             (x0 + 10, 136), RED if st.eye_closed else WHITE, 17, 2 if st.eye_closed else 0),
            (f"Esneme: {st.yawn_count}{' (esniyor)' if st.yawning else ''}   Mikro uyku: {st.microsleep_count}",
             (x0 + 10, 160), YELLOW if st.yawning else WHITE, 17, 1 if st.yawning else 0),
        ]
        progress_bar(frame, x0 + 10, 190, 300, 18, st.score / 100.0, color=color)
        # Bileşen katkıları 2×2 ızgara (tek satırda üst üste biniyordu)
        for i, (k, label) in enumerate([("perclos", "PERCLOS"), ("ear", "EAR"),
                                        ("mar", "MAR"), ("pitch", "Pitch")]):
            cx, cy = x0 + 10 + (i % 2) * 150, 214 + (i // 2) * 20
            texts.append((f"{label}: {100 * st.components[k]:3.0f}", (cx, cy), GRAY, 14))
        if monitor.perclos.coverage < config.PERCLOS_WARMUP_SEC:
            panel(frame, 12, h - 66, 250, h - 38, alpha=0.75)
            texts.append((f"PERCLOS ısınıyor: {monitor.perclos.coverage:.0f}/{config.PERCLOS_WARMUP_SEC:.0f} sn",
                          (20, h - 62), YELLOW, 16))
    return draw_texts(frame, texts)


def render_attention_hud(frame, att):
    """Faz 3: sağ tarafta, risk panelinin altında dikkat dağınıklığı paneli."""
    w = frame.shape[1]
    x0, y0 = w - 330, 266
    panel(frame, x0, y0, w - 10, y0 + 138, alpha=PANEL_ALPHA)
    texts = [("DİKKAT DAĞINIKLIĞI", (x0 + 10, y0 + 6), CYAN, 17)]
    if att is None:
        texts.append(("Ölçüm bekleniyor...", (x0 + 10, y0 + 40), GRAY, 18))
    else:
        color = LEVEL_COLOR[att.level]
        status = KIND_LABELS[att.kind]
        if att.kind:
            status += f"  {att.duration:.1f} sn"
        texts += [
            (f"{att.score:5.1f} / 100", (x0 + 10, y0 + 30), color, 28, 2),
            (status, (x0 + 10, y0 + 66), RED if att.event_active else (YELLOW if att.kind else GREEN), 18, 2),
            (f"Yaw Δ {att.yaw_delta:+5.1f}°   Pitch Δ {att.pitch_delta:+5.1f}°", (x0 + 10, y0 + 92), WHITE, 16),
            (f"Olay sayısı: {att.event_count}   Son 60 sn: %{100 * att.ratio:3.0f}", (x0 + 10, y0 + 114), GRAY, 16),
        ]
    return draw_texts(frame, texts)


def render_alert_hud(frame, decision):
    """Faz 4: ekran kenarlığı + alt uyarı bandı + vardiya önerisi."""
    h, w = frame.shape[:2]
    texts = []
    if decision.level in (ALERT_YELLOW, ALERT_RED):
        color = YELLOW if decision.level == ALERT_YELLOW else RED
        cv2.rectangle(frame, (0, 0), (w - 1, h - 1), color, 8 + 4 * getattr(decision, "alarm_stage", 0))
        # Uzun yönlendirici mesajlar (ör. "... 30 dakika içinde ... mola verin") en çok 2 satıra kaydırılır
        size = 30 if text_width(f"! {decision.message}", 30) <= 620 else 24
        lines = wrap_text(f"! {decision.message}", size, 620)[:2]
        line_h = size + 8
        top = h - 70 - 20 - line_h * len(lines)
        panel(frame, w // 2 - 330, top, w // 2 + 330, h - 70, color=(0, 0, 0), alpha=0.7)
        for i, line in enumerate(lines):
            texts.append((line, (w // 2 - 310, top + 8 + i * line_h), color, size, 2))
    if decision.shift:
        # Kademeli öneri: 1 kısa mola/takip (koyu sarı), 2 dinlenme + yedek şoför (turuncu), 3 değişim (kırmızı)
        tier = getattr(decision.shift, "tier", 3)
        bg = {1: (0, 90, 110), 2: (0, 70, 150), 3: (0, 0, 120)}.get(tier, (0, 0, 120))
        lines = wrap_text(decision.shift.message.upper(), 19, 430)[:2]
        bottom = 146 + 26 * len(lines) + 30
        panel(frame, 10, 140, 460, bottom, color=bg, alpha=0.75)
        texts += [(line, (20, 146 + 26 * i), WHITE, 19) for i, line in enumerate(lines)]
        texts.append((decision.shift.reason, (20, 146 + 26 * len(lines) + 6), WHITE, 15))
    return draw_texts(frame, texts)


def run_phase2(driver_name: str, attention: bool = False, alerts: bool = False, log: bool = False):
    """Geriye uyumluluk: varsayılanı yalnızca Faz 2 olan eski çağrı."""
    state = run_system(driver_name, attention=attention, alerts=alerts, log=log)
    run_phase2.last_log_path = run_system.last_log_path
    return state
