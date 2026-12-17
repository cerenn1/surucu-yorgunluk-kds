"""
geometry.py — Yüz noktalarından sayısal göstergeler.

  EAR  (Eye Aspect Ratio)   : Gözün açıklık oranı
  MAR  (Mouth Aspect Ratio) : Ağzın açıklık oranı
  Head Pose (solvePnP)      : Kafanın 3B açıları (Pitch, Yaw, Roll)

Faz 1'de bu fonksiyonlar kişisel bazal profil (kalibrasyon) için kullanılır.
Faz 2'de aynı fonksiyonlar EMA filtresi, PERCLOS ve risk skoruna beslenecek.
"""
from dataclasses import dataclass

import cv2
import numpy as np

from . import config


def _dist(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.linalg.norm(a[:2] - b[:2]))


# ---------------------------------------------------------------
# EAR — Soukupová & Čech (2016)
#            |p2 - p6| + |p3 - p5|
#   EAR = ---------------------------
#                2 * |p1 - p4|
# Göz açıkken ~0.25-0.35, kapanırken 0'a yaklaşır.
# ---------------------------------------------------------------
def eye_aspect_ratio(landmarks: np.ndarray, eye_idx: list) -> float:
    p1, p2, p3, p4, p5, p6 = (landmarks[i] for i in eye_idx)
    horizontal = _dist(p1, p4)
    if horizontal < 1e-6:
        return 0.0
    return (_dist(p2, p6) + _dist(p3, p5)) / (2.0 * horizontal)


def mean_ear(landmarks: np.ndarray) -> float:
    """İki gözün ortalama EAR değeri."""
    return 0.5 * (eye_aspect_ratio(landmarks, config.LEFT_EYE_IDX)
                  + eye_aspect_ratio(landmarks, config.RIGHT_EYE_IDX))


# ---------------------------------------------------------------
# MAR — üç dikey mesafenin ortalamasının ağız genişliğine oranı
#          (|v1| + |v2| + |v3|) / 3
#   MAR = --------------------------
#             |sol köşe - sağ köşe|
# Ağız kapalıyken ~0.0-0.1, esnerken 0.6+ olur.
# ---------------------------------------------------------------
def mouth_aspect_ratio(landmarks: np.ndarray) -> float:
    left, right = (landmarks[i] for i in config.MOUTH_CORNERS)
    width = _dist(left, right)
    if width < 1e-6:
        return 0.0
    vertical = np.mean([_dist(landmarks[a], landmarks[b])
                        for a, b in config.MOUTH_VERTICAL_PAIRS])
    return float(vertical / width)


# ---------------------------------------------------------------
# 3B Kafa Pozu — cv2.solvePnP
# Genel bir insan yüzünün 3B modeli (mm, burun ucu orijin) ile
# görüntüdeki 2B karşılıkları eşleştirilir; kameraya göre dönüş
# (rotation) ve öteleme (translation) bulunur.
# Koordinat sistemi görüntüyle aynı: x sağa, y aşağı, z kameradan uzağa.
# Böylece kameraya düz bakan yüz için açılar ≈ 0° çıkar.
# ---------------------------------------------------------------
MODEL_POINTS_3D = np.array([
    (0.0, 0.0, 0.0),          # Burun ucu
    (0.0, 330.0, 65.0),       # Çene
    (-225.0, -170.0, 135.0),  # Görüntüde soldaki göz dış köşesi
    (225.0, -170.0, 135.0),   # Görüntüde sağdaki göz dış köşesi
    (-150.0, 150.0, 125.0),   # Görüntüde soldaki ağız köşesi
    (150.0, 150.0, 125.0),    # Görüntüde sağdaki ağız köşesi
], dtype=np.float64)

_POSE_ORDER = ["nose_tip", "chin", "eye_outer_img_left", "eye_outer_img_right",
               "mouth_img_left", "mouth_img_right"]


@dataclass
class HeadPose:
    pitch: float   # Baş öne/arkaya (+ : öne eğilme / baş düşmesi)
    yaw: float     # Sağa/sola dönme
    roll: float    # Yana yatma
    rvec: np.ndarray
    tvec: np.ndarray


def _wrap_angle(a: float) -> float:
    """Açıyı [-90, 90] aralığına katlar (solvePnP'nin 180° belirsizliğine karşı)."""
    if a > 90:
        a -= 180
    elif a < -90:
        a += 180
    return a


def camera_matrix(frame_w: int, frame_h: int) -> np.ndarray:
    """Kalibre edilmemiş web kamerası için yaklaşık iç parametre matrisi."""
    f = float(frame_w)  # Odak uzaklığı ≈ görüntü genişliği (yaygın yaklaşım)
    return np.array([[f, 0, frame_w / 2],
                     [0, f, frame_h / 2],
                     [0, 0, 1]], dtype=np.float64)


def estimate_head_pose(landmarks: np.ndarray, frame_w: int, frame_h: int):
    """Pitch / Yaw / Roll (derece) hesaplar. Başarısızsa None döner."""
    image_points = np.array(
        [landmarks[config.POSE_LANDMARK_IDX[k], :2] for k in _POSE_ORDER],
        dtype=np.float64)
    cam = camera_matrix(frame_w, frame_h)
    dist_coeffs = np.zeros((4, 1))  # Lens bozulması ihmal edildi

    ok, rvec, tvec = cv2.solvePnP(MODEL_POINTS_3D, image_points, cam, dist_coeffs,
                                  flags=cv2.SOLVEPNP_ITERATIVE)
    if not ok:
        return None

    rot_mat, _ = cv2.Rodrigues(rvec)
    angles, *_ = cv2.RQDecomp3x3(rot_mat)   # (x, y, z) eksen açıları, derece
    pitch, yaw, roll = (_wrap_angle(float(a)) for a in angles)
    # y ekseni aşağı baktığı için x ekseni etrafındaki pozitif dönüş,
    # burnun aşağı yönelmesi demektir: + pitch = baş öne düşüyor.
    return HeadPose(pitch=pitch, yaw=yaw, roll=roll, rvec=rvec, tvec=tvec)


def draw_pose_axis(frame: np.ndarray, landmarks: np.ndarray, pose: HeadPose) -> None:
    """Burun ucundan çıkan ve bakış yönünü gösteren çizgi."""
    h, w = frame.shape[:2]
    nose_3d = np.array([[0.0, 0.0, -400.0]])  # Kameraya doğru 400 mm
    proj, _ = cv2.projectPoints(nose_3d, pose.rvec, pose.tvec,
                                camera_matrix(w, h), np.zeros((4, 1)))
    p1 = tuple(landmarks[config.POSE_LANDMARK_IDX["nose_tip"], :2].astype(int))
    p2 = tuple(proj[0, 0].astype(int))
    cv2.line(frame, p1, p2, (255, 120, 0), 3, cv2.LINE_AA)
