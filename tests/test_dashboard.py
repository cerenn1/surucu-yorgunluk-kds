"""
Streamlit panelinin duman testi (streamlit.testing.AppTest): gerçek tarayıcı açılmadan
dashboard.py çalıştırılır, hata vermediği ve özet kutucuklarının doğru olduğu kontrol edilir.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from streamlit.testing.v1 import AppTest
except ImportError:          # streamlit kurulu değilse panel testleri atlanır
    AppTest = None

from test_fleet import RISKY, SAFE, make_log  # noqa: E402


@unittest.skipIf(AppTest is None, "streamlit kurulu değil")
class TestDashboard(unittest.TestCase):
    def run_app(self, log_dir):
        os.environ["KDS_LOG_DIR"] = str(log_dir)
        try:
            at = AppTest.from_file(str(ROOT / "dashboard.py"), default_timeout=60)
            at.run()
            return at
        finally:
            os.environ.pop("KDS_LOG_DIR", None)

    def test_dashboard_with_sessions(self):
        with tempfile.TemporaryDirectory() as d:
            make_log(d, "Ceren", SAFE, "2026-12-20 09:00:00")
            make_log(d, "Ceren", RISKY, "2026-12-21 03:00:00")
            at = self.run_app(d)
            self.assertFalse(at.exception, at.exception)
            metrics = {m.label: m.value for m in at.metric}
            self.assertEqual(metrics["Oturum"], "2")
            self.assertEqual(metrics["Mikro uyku"], "1")
            self.assertEqual(metrics["En riskli saat"], "03:00–03:59")
            self.assertEqual(len(at.dataframe), 2)                 # karne tablosu + saatlik tablo
            self.assertFalse(at.error)                             # PDF hazırlandı, hata kutusu yok

    def test_dashboard_without_logs(self):
        with tempfile.TemporaryDirectory() as d:
            at = self.run_app(d)
            self.assertFalse(at.exception, at.exception)
            self.assertIn("Henüz sürüş kaydı yok", at.info[0].value)



@unittest.skipIf(AppTest is None, "streamlit/altair kurulu değil")
class TestDashboardCharts(unittest.TestCase):
    def test_charts_build_with_fixed_event_colors(self):
        from src.dashboard_charts import (EVENT_COLORS, chart_event_totals, chart_hourly_events,
                                          chart_hourly_fatigue, chart_score_trend)
        from src.fleet import EVENT_TYPES, event_totals, hourly_risk, load_sessions
        with tempfile.TemporaryDirectory() as d:
            make_log(d, "Ceren", SAFE, "2026-12-20 09:00:00")
            make_log(d, "Ceren", RISKY, "2026-12-21 03:00:00")
            s, f, _ = load_sessions(d)
            h = hourly_risk(f, list(s["dosya"]))
            specs = [c.to_dict() for c in (chart_event_totals(event_totals(s)), chart_score_trend(s),
                                           chart_hourly_events(h), chart_hourly_fatigue(h))]
        hourly_spec = specs[2]
        scale = hourly_spec["encoding"]["color"]["scale"]
        self.assertEqual(scale["domain"], list(EVENT_TYPES.values()))   # tür sırası sabit
        self.assertEqual(scale["range"], EVENT_COLORS)                  # renk türe bağlı, sıraya değil
        self.assertIn(3, hourly_spec["encoding"]["y"]["axis"]["values"])


if __name__ == "__main__":
    unittest.main()
