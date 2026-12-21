"""Hata ve uç durum testleri (gerçek kamera/ağ gerekmez).  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import camera, face_landmarks
from src.camera import CameraError, CameraSession
from src.face_landmarks import ModelError, ensure_model


class _ClosedCapture:
    def __init__(self, *a, **k):
        pass

    def isOpened(self):
        return False

    def release(self):
        pass


class TestCamera(unittest.TestCase):
    def test_unavailable_camera_gives_friendly_error(self):
        with mock.patch.object(camera.cv2, "VideoCapture", _ClosedCapture):
            with self.assertRaises(CameraError) as ctx:
                with CameraSession(index=3):
                    pass
        msg = str(ctx.exception)
        self.assertIn("index=3", msg)
        self.assertIn("CAMERA_INDEX", msg)

    def test_read_without_open_camera_does_not_crash(self):
        self.assertEqual(CameraSession().read(), (False, None))


class TestModel(unittest.TestCase):
    def test_download_failure_gives_friendly_error_and_no_partial_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "face_landmarker.task"

            def fail(url, dst):
                Path(dst).write_bytes(b"yarim")
                raise OSError("ağ yok")

            with mock.patch.object(face_landmarks.urllib.request, "urlretrieve", fail):
                with self.assertRaises(ModelError) as ctx:
                    ensure_model(path, "http://ornek/model.task")
            self.assertIn("İnternet", str(ctx.exception))
            self.assertFalse(path.exists())
            self.assertFalse(path.with_suffix(".part").exists())

    def test_existing_model_is_not_downloaded_again(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.task"
            path.write_bytes(b"x")
            with mock.patch.object(face_landmarks.urllib.request, "urlretrieve") as dl:
                self.assertEqual(ensure_model(path, "http://ornek"), str(path))
                dl.assert_not_called()

    def test_corrupt_model_gives_friendly_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bozuk.task"
            path.write_bytes(b"bu bir model degil")
            with self.assertRaises(ModelError) as ctx:
                face_landmarks.FaceMeshDetector(str(path))
            self.assertIn("bozuk", str(ctx.exception))


class TestPhase1Errors(unittest.TestCase):
    def test_camera_error_in_calibration_does_not_crash(self):
        from src import phase1_app

        def broken():
            raise CameraError("Kamera açılamadı (index=0).")

        class Dummy:
            def __enter__(self):
                return self

            def __exit__(self, *e):
                return False

        with mock.patch.object(phase1_app, "CameraSession", broken), \
                mock.patch.object(phase1_app, "FaceMeshDetector", Dummy), \
                mock.patch.object(phase1_app, "load_profile", lambda name: None):
            self.assertIsNone(phase1_app.run_phase1("Test"))


if __name__ == "__main__":
    unittest.main()
