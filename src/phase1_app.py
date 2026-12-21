"""
phase1_app.py — FAZ 1 canlı uygulaması.

Akış (durum makinesi):
  HAZIRLIK (3 sn)  →  KALİBRASYON (5 sn)  →  İZLEME
  Sürücünün kayıtlı profili varsa doğrudan İZLEME'ye geçilir.

Klavye kısayolları (kamera penceresi seçiliyken):
  Q / ESC : Çıkış            N : Gece simülasyonu aç/kapat
  C       : CLAHE aç/kapat   M : Yüz ağını göster/gizle
  R       : Yeniden kalibre et
"""
import time

import cv2
import numpy as np

from . import config
from .calibration import BaselineCalibrator, DriverProfile, load_profile, save_profile
from .camera import CameraError, CameraSession
from .face_landmarks import FaceMeshDetector, ModelError, draw_face_mesh
from .geometry import draw_pose_axis, estimate_head_pose, mean_ear, mouth_aspect_ratio
from .preprocessing import LightingEnhancer, simulate_night
from .ui import CYAN, GRAY, GREEN, RED, WHITE, YELLOW, draw_texts, panel, progress_bar

PREP_SECONDS = 3.0


def run_phase1(driver_name: str, force_recalibrate: bool = False):
    """
    Kalibrasyon + canlı önizlemeyi çalıştırır.
    Dönüş: DriverProfile (kalibrasyon yapılamadıysa ve kayıtlı profil yoksa None)
    Kamera/model sorunu olursa çökmez: anlaşılır mesaj yazar, kayıtlı profili (varsa) döndürür.
    """
    try:
        return _run_phase1(driver_name, force_recalibrate)
    except (CameraError, ModelError) as e:
        print("\n" + "=" * 70 + f"\nHATA: {e}\n" + "=" * 70)
        return load_profile(driver_name)


def _run_phase1(driver_name, force_recalibrate):
    profile = None if force_recalibrate else load_profile(driver_name)
    if profile:
        print("Kayıtlı profil yüklendi:", profile.summary())
        state = "IZLEME"
    else:
        print(f"'{driver_name}' için yeni kalibrasyon yapılacak.")
        state = "HAZIRLIK"

    enhancer = LightingEnhancer()
    calibrator = BaselineCalibrator(driver_name)
    night_mode, show_mesh = False, True
    state_start = time.monotonic()
    fps, last_t = 0.0, time.monotonic()
    fail_count = 0

    with FaceMeshDetector() as detector, CameraSession() as cam:
        while True:
            ok, frame = cam.read()
            if not ok:
                fail_count += 1
                if fail_count > 30:   # ~1 sn boyunca kare yok → kamera kapandı
                    print("Kameradan görüntü alınamıyor, döngü sonlandırıldı.")
                    break
                continue
            fail_count = 0

            # ---- 1) Ön işleme ----
            if night_mode:
                frame = simulate_night(frame)
            frame, bright = enhancer.apply(frame)
            h, w = frame.shape[:2]

            # ---- 2) Yüz ağı ve ölçümler ----
            landmarks = detector.detect(frame)
            ear = mar = None
            pose = None
            if landmarks is not None:
                ear = mean_ear(landmarks)
                mar = mouth_aspect_ratio(landmarks)
                pose = estimate_head_pose(landmarks, w, h)
                if show_mesh:
                    draw_face_mesh(frame, landmarks)
                if pose is not None:
                    draw_pose_axis(frame, landmarks, pose)

            # ---- 3) Durum makinesi ----
            now = time.monotonic()
            if state == "HAZIRLIK" and now - state_start >= PREP_SECONDS and landmarks is not None:
                state = "KALIBRASYON"
                calibrator.start()
            elif state == "KALIBRASYON":
                if landmarks is not None and pose is not None:
                    calibrator.add_sample(ear, mar, pose.pitch, pose.yaw, pose.roll)
                if calibrator.done:
                    try:
                        profile = calibrator.build_profile()
                        save_profile(profile)
                        print("Kalibrasyon tamamlandı ve kaydedildi:", profile.summary())
                        state = "IZLEME"
                    except RuntimeError as e:
                        print(e)
                        state, state_start = "HAZIRLIK", now

            # ---- 4) FPS ----
            dt = now - last_t
            last_t = now
            if dt > 0:
                fps = 0.9 * fps + 0.1 * (1.0 / dt) if fps else 1.0 / dt

            # ---- 5) Ekran ----
            frame = render_hud(frame, state, state_start, calibrator, profile,
                               landmarks is not None, ear, mar, pose, bright,
                               enhancer.enabled, night_mode, fps)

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
                state, state_start = "HAZIRLIK", time.monotonic()

    return profile


def render_hud(frame, state, state_start, calibrator, profile, face_found,
               ear, mar, pose, bright, clahe_on, night_mode, fps):
    """Bilgi katmanını çizer ve yeni kareyi döndürür."""
    h, w = frame.shape[:2]
    texts = []

    # --- Sol üst: Işık durumu ---
    panel(frame, 10, 10, 330, 118)
    b_color = GREEN if bright.label == "Normal" else YELLOW
    texts += [
        ("IŞIK / KONTRAST", (20, 16), CYAN, 17),
        (f"Parlaklık: {bright.before:5.1f} → {bright.after:5.1f}  ({bright.label})", (20, 40), b_color, 16),
        (f"CLAHE: {'AÇIK' if clahe_on else 'KAPALI'}   Gece sim.: {'AÇIK' if night_mode else 'KAPALI'}",
         (20, 64), WHITE, 16),
        (f"FPS: {fps:4.1f}", (20, 88), GRAY, 15),
    ]

    # --- Durum bilgisi ---
    if not face_found:
        texts.append(("YÜZ ALGILANAMADI — kameraya bakın", (w // 2 - 190, h - 60), RED, 24))

    if state == "HAZIRLIK":
        remaining = max(0.0, PREP_SECONDS - (time.monotonic() - state_start))
        panel(frame, w // 2 - 260, h // 2 - 60, w // 2 + 260, h // 2 + 40, alpha=0.65)
        texts += [("KİŞİSEL KALİBRASYON", (w // 2 - 130, h // 2 - 50), CYAN, 26),
                  (f"Kameraya düz bakın, normal oturun... {remaining:.0f}",
                   (w // 2 - 220, h // 2 - 5), WHITE, 22)]

    elif state == "KALIBRASYON":
        panel(frame, w // 2 - 260, h // 2 - 60, w // 2 + 260, h // 2 + 60, alpha=0.65)
        progress_bar(frame, w // 2 - 220, h // 2 + 15, 440, 22, calibrator.progress)
        texts += [("KALİBRASYON SÜRÜYOR", (w // 2 - 130, h // 2 - 50), YELLOW, 26),
                  (f"Bazal profil ölçülüyor... {calibrator.n} kare",
                   (w // 2 - 190, h // 2 - 15), WHITE, 20)]

    # --- Sağ üst: Ölçümler ---
    if face_found and ear is not None:
        x0 = w - 330
        panel(frame, x0, 10, w - 10, 190)
        texts.append(("CANLI ÖLÇÜMLER", (x0 + 10, 16), CYAN, 17))
        lines = [f"EAR  : {ear:.3f}", f"MAR  : {mar:.3f}"]
        if pose is not None:
            lines += [f"Pitch: {pose.pitch:+6.1f}°", f"Yaw  : {pose.yaw:+6.1f}°",
                      f"Roll : {pose.roll:+6.1f}°"]
        if profile is not None and state == "IZLEME":
            lines[0] += f"   (%{100 * ear / max(profile.ear_base, 1e-6):3.0f} bazal)"
            lines[1] += f"   (bazal {profile.mar_base:.3f})"
            if pose is not None:
                lines[2] += f"   (Δ {pose.pitch - profile.pitch_base:+5.1f}°)"
                lines[3] += f"   (Δ {pose.yaw - profile.yaw_base:+5.1f}°)"
        for i, line in enumerate(lines):
            texts.append((line, (x0 + 10, 42 + i * 28), WHITE, 18))

    # --- Alt: Profil ve kısayollar ---
    if profile is not None and state == "IZLEME":
        panel(frame, 10, h - 34, w - 10, h - 6)
        texts.append((f"Profil: {profile.driver_name}  |  EAR_base={profile.ear_base:.3f}  "
                      f"MAR_base={profile.mar_base:.3f}  Pitch_base={profile.pitch_base:+.1f}°",
                      (20, h - 31), GREEN, 16))
    texts.append(("Q: Çıkış  N: Gece  C: CLAHE  M: Ağ  R: Yeniden kalibre",
                  (20, 128), GRAY, 14))

    return draw_texts(frame, texts)
