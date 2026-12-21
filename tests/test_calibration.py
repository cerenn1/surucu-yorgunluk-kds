"""Kalibrasyon testleri (oturum başı poz kalibrasyonu, profil kaydı).  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.calibration import DriverProfile, PoseRecalibrator, load_profile, save_profile

FPS = 10.0
OLD = DriverProfile("Ceren", ear_base=0.278, mar_base=0.02, pitch_base=0.5, yaw_base=13.7, roll_base=-18.0)


def feed(rc, seconds, pitch, yaw, roll=0.0, noise=0.0, seed=0):
    rng = np.random.default_rng(seed)
    for i in range(int(seconds * FPS) + 1):
        rc.add(i / FPS, pitch + rng.normal(0, noise), yaw + rng.normal(0, noise), roll)
    return seconds


class TestPoseRecalibrator(unittest.TestCase):
    def test_updates_pose_keeps_eye_baseline(self):
        rc = PoseRecalibrator(duration=3.0)
        feed(rc, 3.0, pitch=10.0, yaw=-12.0, roll=-2.0, noise=1.0)
        self.assertTrue(rc.done(3.0))
        new = rc.apply(OLD)
        self.assertAlmostEqual(new.yaw_base, -12.0, delta=1.0)
        self.assertAlmostEqual(new.pitch_base, 10.0, delta=1.0)
        self.assertEqual(new.ear_base, OLD.ear_base)      # göz bazalı korunur
        self.assertTrue(new.pose_calibrated_at)
        self.assertEqual(OLD.yaw_base, 13.7)               # eski profil değişmez

    def test_real_log_case_fixes_false_side_look(self):
        """Gerçek kayıttaki durum: eski bazalle fark 25.7° (yana bakma sanılır), yeni bazalle ~0°."""
        rc = PoseRecalibrator()
        feed(rc, 3.0, pitch=8.0, yaw=-12.0)
        new = rc.apply(OLD)
        self.assertGreater(abs(-12.0 - OLD.yaw_base), 25.0)
        self.assertLess(abs(-12.0 - new.yaw_base), 1.0)

    def test_too_few_frames_fails(self):
        rc = PoseRecalibrator()
        rc.add(0.0, 0, 0, 0)
        rc.add(3.0, 0, 0, 0)
        self.assertIsNone(rc.apply(OLD))
        self.assertIn("kare", rc.failure)

    def test_moving_head_fails(self):
        rc = PoseRecalibrator()
        feed(rc, 3.0, pitch=0.0, yaw=0.0, noise=15.0)
        self.assertIsNone(rc.apply(OLD))
        self.assertIn("hareket", rc.failure)

    def test_restart_clears_samples(self):
        rc = PoseRecalibrator()
        feed(rc, 3.0, 0, 0)
        rc.start(10.0)
        self.assertEqual(rc.n, 0)
        self.assertFalse(rc.done(11.0))


class TestProfileStore(unittest.TestCase):
    def test_roundtrip_and_old_json_without_new_field(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "p.json"
            save_profile(OLD, path)
            self.assertEqual(load_profile("Ceren", path), OLD)
            # Eski sürümde kaydedilmiş, pose_calibrated_at alanı olmayan profil de okunmalı
            import json
            data = json.loads(path.read_text(encoding="utf-8"))
            del data["Ceren"]["pose_calibrated_at"]
            path.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(load_profile("Ceren", path).pose_calibrated_at, "")


if __name__ == "__main__":
    unittest.main()
