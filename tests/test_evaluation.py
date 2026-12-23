"""Etiketli oturumdan otomatik TP/FP/FN testleri.  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.calibration import DriverProfile
from src.evaluation import (evaluate_eye_state, evaluate_microsleep, has_labels, label_episodes,
                            matrix_row)
from src.fatigue import FatigueMonitor
from src.report import load_log
from src.session_log import SessionLogger

PROFILE = DriverProfile("Test", 0.30, 0.05, 0.0, 0.0, 0.0)
FPS = 30


def frame(rows):
    """rows: [(t, etiket, goz_kapali, mikro_uyku_olay)]"""
    return pd.DataFrame(rows, columns=["t_sn", "etiket", "goz_kapali", "mikro_uyku_olay"]).assign(yuz=1)


def live_session(tmp, plan):
    """
    plan: [(saniye, ear, etiket)] — sahte kamera akışı FatigueMonitor + SessionLogger'dan geçer
    (canlı uygulamadaki gibi). CSV yolunu döndürür.
    """
    fm, t = FatigueMonitor(PROFILE), 0.0
    with SessionLogger("Test", log_dir=Path(tmp)) as log:
        for sec, ear, label in plan:
            for _ in range(int(sec * FPS)):
                f = fm.update(t, ear, 0.05, 0.0)
                log.log(t, f, label=label)
                t += 1 / FPS
        return log.path


class TestEpisodes(unittest.TestCase):
    def test_episodes_from_label_column(self):
        df = frame([(0, 0, 0, 0), (1, 1, 0, 0), (2, 1, 0, 0), (3, 0, 0, 0), (5, 1, 0, 0), (6, 1, 0, 0)])
        self.assertEqual(label_episodes(df), [(1.0, 3.0), (5.0, 6.0)])

    def test_no_labels(self):
        df = frame([(0, 0, 0, 0), (1, 0, 0, 0)])
        self.assertFalse(has_labels(df))
        with self.assertRaises(ValueError):
            evaluate_microsleep(df)


class TestMicrosleepEvaluation(unittest.TestCase):
    def test_tp_fn_fp_counting(self):
        df = frame([(0, 0, 0, 0),
                    (10, 1, 1, 0), (11.6, 1, 1, 1), (13, 0, 0, 0),     # yakalandı → TP (gecikme 1.6)
                    (20, 1, 1, 0), (23, 0, 0, 0),                      # kaçırıldı → FN
                    (40, 0, 0, 1),                                     # etiket yok → FP
                    (50, 1, 1, 0), (53, 0, 0, 0), (53.5, 0, 0, 1),     # bitişten 0.5 sn sonra → TP
                    (60, 1, 0, 0), (60.5, 0, 0, 0),                    # 0.5 sn kısa etiket → dışarıda
                    (120, 0, 0, 0)])
        ev = evaluate_microsleep(df)
        self.assertEqual((ev.episodes, ev.short_episodes, ev.tp, ev.fn, ev.fp), (3, 1, 2, 1, 1))
        self.assertAlmostEqual(ev.recall, 2 / 3)
        self.assertAlmostEqual(ev.precision, 2 / 3)
        self.assertAlmostEqual(ev.mean_latency, (1.6 + 3.5) / 2)
        self.assertGreater(ev.fp_per_min, 0)
        self.assertIn("| 3 | 3 | 2 | 1 | 1 |", matrix_row(ev))

    def test_one_detection_cannot_match_two_episodes(self):
        df = frame([(0, 1, 1, 0), (2, 0, 0, 0), (2.5, 1, 1, 1), (4.5, 0, 0, 0), (10, 0, 0, 0)])
        ev = evaluate_microsleep(df)
        self.assertEqual((ev.tp, ev.fn, ev.fp), (1, 1, 0))


class TestEndToEnd(unittest.TestCase):
    """Canlı akıştaki gibi: monitör → logger (G etiketi) → CSV → otomatik değerlendirme."""

    def test_perfect_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = [(10, 0.30, False)]
            for _ in range(3):
                plan += [(2.5, 0.05, True), (8, 0.30, False)]
            df = load_log(live_session(tmp, plan))
            self.assertIn("etiket", df.columns)
            ev = evaluate_microsleep(df)
            self.assertEqual((ev.tp, ev.fn, ev.fp), (3, 0, 0))
            self.assertAlmostEqual(ev.mean_latency, 1.5, delta=0.3)
            st = evaluate_eye_state(df)
            self.assertGreater(st.recall, 0.85)
            self.assertGreater(st.precision, 0.85)

    def test_unlabeled_closure_is_false_alarm(self):
        with tempfile.TemporaryDirectory() as tmp:
            plan = [(10, 0.30, False), (2.5, 0.05, True), (8, 0.30, False),
                    (2.5, 0.05, False), (8, 0.30, False)]          # ikinci kapanma etiketlenmedi
            ev = evaluate_microsleep(load_log(live_session(tmp, plan)))
            self.assertEqual((ev.tp, ev.fp), (1, 1))


if __name__ == "__main__":
    unittest.main()
