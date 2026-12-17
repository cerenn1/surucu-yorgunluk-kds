"""
phase2_app.py — FAZ 2 canlı uygulaması: PERCLOS + Yorgunluk Risk Skoru.

Kayıtlı kişisel profil gerekir (önce Faz 1 / run_phase1 ile kalibrasyon yapılmalı).
Faz 1 bileşenleri (kamera, ön işleme, yüz ağı, geometri) aynen kullanılır.

Kısayollar: Q/ESC çıkış · N gece simülasyonu · C CLAHE · M yüz ağı · R skoru sıfırla
"""
import time

from . import config
from .calibration import load_profile
from .camera import CameraSession
from .face_landmarks import FaceMeshDetector, draw_face_mesh
from .fatigue import LEVEL_LABELS, FatigueMonitor
from .geometry import draw_pose_axis, estimate_head_pose, mean_ear, mouth_aspect_ratio
from .phase1_app import CYAN, GRAY, GREEN, RED, WHITE, YELLOW
from .preprocessing import LightingEnhancer, simulate_night
from .ui import draw_texts, panel, progress_bar

LEVEL_COLOR = {"DUSUK": GREEN, "ORTA": YELLOW, "YUKSEK": RED}
FACE_LOST_RESET_SEC = 5.0   # Yüz bu kadar süre kayıpsa PERCLOS penceresi sıfırlanır


def run_phase2(driver_name: str):
    """Canlı risk skorunu çalıştırır. Oturum sonunda son FatigueState'i döndürür."""
    profile = load_profile(driver_name)
    if profile is None:
        raise RuntimeError(f"'{driver_name}' için kayıtlı profil yok. Önce run_phase1() ile kalibre edin.")
    print("Profil yüklendi →", profile.summary())

    monitor = FatigueMonitor(profile)
    enhancer = LightingEnhancer()
    night_mode, show_mesh = False, True
    state, last_face_t, fail_count = None, time.monotonic(), 0

    with FaceMeshDetector() as detector, CameraSession() as cam:
        while True:
            ok, frame = cam.read()
            if not ok:
                fail_count += 1
                if fail_count > 30:
                    print("Kameradan görüntü alınamıyor, döngü sonlandırıldı.")
                    break
                continue
            fail_count = 0

            if night_mode:
                frame = simulate_night(frame)
            frame, _ = enhancer.apply(frame)
            h, w = frame.shape[:2]

            landmarks = detector.detect(frame)
            now = time.monotonic()
            if landmarks is not None:
                pose = estimate_head_pose(landmarks, w, h)
                if show_mesh:
                    draw_face_mesh(frame, landmarks)
                if pose is not None:
                    draw_pose_axis(frame, landmarks, pose)
                    state = monitor.update(now, mean_ear(landmarks),
                                           mouth_aspect_ratio(landmarks), pose.pitch)
                    last_face_t = now
            elif now - last_face_t > FACE_LOST_RESET_SEC:
                monitor.reset()
                state = None

            frame = render_risk_hud(frame, state, landmarks is not None, monitor)
            key = cam.show(frame)
            if key in (ord("q"), ord("Q"), 27) or cam.window_closed():
                break
            elif key in (ord("n"), ord("N")):
                night_mode = not night_mode
            elif key in (ord("c"), ord("C")):
                enhancer.enabled = not enhancer.enabled
            elif key in (ord("m"), ord("M")):
                show_mesh = not show_mesh
            elif key in (ord("r"), ord("R")):
                monitor.reset()
                state = None
    return state


def render_risk_hud(frame, st, face_found, monitor):
    h, w = frame.shape[:2]
    texts = []
    x0 = w - 330
    panel(frame, x0, 10, w - 10, 250)
    texts.append(("YORGUNLUK RİSKİ", (x0 + 10, 16), CYAN, 17))

    if st is None:
        texts.append(("Ölçüm bekleniyor...", (x0 + 10, 50), GRAY, 18))
    else:
        color = LEVEL_COLOR[st.level]
        texts += [
            (f"{st.score:5.1f} / 100", (x0 + 10, 40), color, 32),
            (f"Seviye: {LEVEL_LABELS[st.level]}", (x0 + 10, 82), color, 20),
            (f"PERCLOS (60 sn): %{100 * st.perclos:4.1f}", (x0 + 10, 112), WHITE, 17),
            (f"Gözler: {'KAPALI' if st.eye_closed else 'açık'}   EAR {st.ear:.3f}",
             (x0 + 10, 136), RED if st.eye_closed else WHITE, 17),
            (f"MAR {st.mar:.2f}   Pitch {st.pitch:+5.1f}°", (x0 + 10, 160), WHITE, 17),
        ]
        progress_bar(frame, x0 + 10, 190, 300, 18, st.score / 100.0, color=color)
        for i, (k, label) in enumerate([("perclos", "PERCLOS"), ("ear", "EAR"),
                                        ("mar", "MAR"), ("pitch", "Pitch")]):
            texts.append((f"{label} {100 * st.components[k]:3.0f}", (x0 + 10 + i * 78, 216), GRAY, 14))
        if monitor.perclos.coverage < config.PERCLOS_WARMUP_SEC:
            texts.append((f"PERCLOS ısınıyor: {monitor.perclos.coverage:.0f}/{config.PERCLOS_WARMUP_SEC:.0f} sn",
                          (20, h - 60), YELLOW, 16))
    if not face_found:
        texts.append(("YÜZ ALGILANAMADI — kameraya bakın", (w // 2 - 190, h - 60), RED, 24))
    texts.append(("Q: Çıkış  N: Gece  C: CLAHE  M: Ağ  R: Skoru sıfırla", (20, 16), GRAY, 14))
    return draw_texts(frame, texts)
