"""Filo / yönetici paneli veri katmanı testleri.  python -m unittest discover -s tests -v"""
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.fleet import (EVENT_TYPES, event_list, event_totals, filter_sessions, hourly_risk,  # noqa: E402
                       load_sessions, riskiest_hour)
from test_session_log import simulate  # noqa: E402

SAFE = [(30, 0.30, 0.0)]
RISKY = [(20, 0.30, 0.0), (2.5, 0.05, 0.0), (5, 0.30, 0.0), (3, 0.30, 0.0, 0.8), (5, 0.30, 40.0)]


def make_log(tmp, driver, plan, start):
    """Simüle edilmiş oturumu belirli bir sürücü adı ve başlangıç saatiyle kaydeder."""
    src = simulate(tmp, plan)
    df = pd.read_csv(src, encoding="utf-8-sig")
    t0 = pd.Timestamp(start)
    df["zaman"] = [(t0 + pd.Timedelta(seconds=float(s))).isoformat() for s in df["t_sn"]]
    out = Path(tmp) / f"surus_{driver}_{t0:%Y%m%d_%H%M%S}.csv"
    df.to_csv(out, index=False, encoding="utf-8-sig")
    src.unlink()
    return out


class TestFleet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = cls.tmp.name
        make_log(d, "Ceren", SAFE, "2026-12-20 09:00:00")
        make_log(d, "Ceren", RISKY, "2026-12-21 03:00:00")
        make_log(d, "Ali_Veli", RISKY, "2026-12-22 03:30:00")
        (Path(d) / "surus_Bozuk_20261222_000000.csv").write_text("bu,bir\ncsv,degil\n", encoding="utf-8")
        (Path(d) / "surus_Ceren_20261221_030000_rapor.pdf").write_bytes(b"%PDF")   # yok sayılmalı
        cls.summary, cls.frames, cls.skipped = load_sessions(d)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_summary_rows_and_order(self):
        s = self.summary
        self.assertEqual(len(s), 3)
        self.assertEqual(list(s["surucu"]), ["Ali Veli", "Ceren", "Ceren"])   # en yeni önce
        self.assertEqual(self.skipped, ["surus_Bozuk_20261222_000000.csv"])
        safe = s[s["baslangic"].dt.hour == 9].iloc[0]
        self.assertGreaterEqual(safe["puan"], 95)
        self.assertEqual(safe["not"], "A")

    def test_filters(self):
        s = self.summary
        self.assertEqual(len(filter_sessions(s, drivers=["Ceren"])), 2)
        self.assertEqual(len(filter_sessions(s, start=date(2026, 12, 21))), 2)
        self.assertEqual(len(filter_sessions(s, drivers=["Ceren"], end=date(2026, 12, 20))), 1)
        self.assertEqual(len(filter_sessions(s, drivers=["Yok"])), 0)

    def test_events_and_totals(self):
        ev = event_list(self.frames, list(self.summary["dosya"]))
        self.assertEqual(set(ev["tur"]), set(EVENT_TYPES.values()))
        tot = event_totals(self.summary)
        self.assertEqual(list(tot["tur"]), list(EVENT_TYPES.values()))      # sabit sıra
        self.assertEqual(int(tot["adet"].sum()), len(ev))

    def test_riskiest_hour_is_night(self):
        h = hourly_risk(self.frames, list(self.summary["dosya"]))
        self.assertEqual(set(h["saat"]), {3, 9})
        self.assertEqual(int(h.loc[h["saat"] == 9, "toplam_olay"].iloc[0]), 0)
        self.assertEqual(riskiest_hour(h), 3)
        self.assertGreater(h.loc[h["saat"] == 3, "ort_yorgunluk"].iloc[0],
                           h.loc[h["saat"] == 9, "ort_yorgunluk"].iloc[0])

    def test_empty_directory(self):
        with tempfile.TemporaryDirectory() as d:
            s, f, sk = load_sessions(d)
            self.assertTrue(s.empty)
            self.assertEqual(int(event_totals(s)["adet"].sum()), 0)
            self.assertIsNone(riskiest_hour(hourly_risk(f, [])))


if __name__ == "__main__":
    unittest.main()
