"""PDF Sürücü Güvenlik Raporu testleri.  python -m unittest discover -s tests -v"""
import re
import sys
import tempfile
import unittest
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from src.pdf_report import create_pdf_report, driver_from_filename, recommendation  # noqa: E402
from src.report import load_log, scorecard  # noqa: E402
from test_session_log import simulate  # noqa: E402


def page_count(pdf: Path) -> int:
    return len(re.findall(rb"/Type\s*/Page[^s]", pdf.read_bytes()))


class TestPdfReport(unittest.TestCase):
    def test_creates_two_page_pdf_next_to_csv(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = simulate(tmp, [(20, 0.30, 0.0), (2.5, 0.05, 0.0), (5, 0.30, 0.0), (3, 0.30, 0.0, 0.8)])
            pdf = create_pdf_report(csv)
            self.assertEqual(pdf, csv.with_name(csv.stem + "_rapor.pdf"))
            self.assertTrue(pdf.read_bytes().startswith(b"%PDF"))
            self.assertEqual(page_count(pdf), 3)       # özet, önlem planı, zaman grafikleri

    def test_custom_output_path_and_driver(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = simulate(tmp, [(10, 0.30, 0.0)])
            out = Path(tmp) / "alt" / "rapor.pdf"
            out.parent.mkdir()
            self.assertEqual(create_pdf_report(csv, "Ceren", out), out)
            data = out.read_bytes()                           # PDF başlık bilgisinde (Türkçe karakter
            self.assertTrue(b"Ceren" in data or "Ceren".encode("utf-16-be") in data)  # varsa UTF-16)

    def test_empty_log_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            csv = simulate(tmp, [(10, 0.30, 0.0)])
            lines = csv.read_text(encoding="utf-8-sig").splitlines()
            csv.write_text(lines[0] + "\n", encoding="utf-8-sig")
            with self.assertRaises(ValueError):
                create_pdf_report(csv)

    def test_driver_name_from_filename(self):
        self.assertEqual(driver_from_filename("logs/surus_Ceren_20261222_101500.csv"), "Ceren")
        self.assertEqual(driver_from_filename("surus_Ali_Veli_20261222_101500.csv"), "Ali Veli")
        self.assertEqual(driver_from_filename("baska.csv"), "")

    def test_recommendation_mentions_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            safe = scorecard(load_log(simulate(tmp, [(30, 0.30, 0.0)])))
            self.assertIn("güvenli", recommendation(safe, ""))
            risky = scorecard(load_log(simulate(tmp, [(10, 0.30, 0.0), (3, 0.05, 0.0)])))
            text = recommendation(risky, "Son 10 dk içinde 3 kırmızı uyarı")
            self.assertIn("mikro uyku", text)
            self.assertIn("şoför değişimi", text)

    def test_shift_text_uses_session_totals(self):
        """Gerekçe ilk önerideki pencere sayısını taşır; rapor toplamı da yazmalı (çelişki olmasın)."""
        import pandas as pd
        from src.pdf_report import shift_info
        df = pd.DataFrame({"t_sn": [1.0, 10.5, 13.8, 41.1],
                           "vardiya_onerisi": ["", "Son 10 dk içinde 2 kırmızı uyarı",
                                               "Son 10 dk içinde 3 kırmızı uyarı", "Son 10 dk içinde 6 kırmızı uyarı"]})
        reason, t = shift_info(df)
        self.assertEqual((reason, t), ("Son 10 dk içinde 2 kırmızı uyarı", 10.5))
        card = {"metrics": {"red_alerts": 6, "yellow_alerts": 1, "microsleeps": 0, "yawns": 0,
                            "distractions": 0, "face_lost_pct": 0}, "grade": "C — riskli"}
        text = recommendation(card, reason, t)
        self.assertIn("ilk öneri 00:10", text)
        self.assertIn("toplam 6 kırmızı", text)
        self.assertEqual(shift_info(df.iloc[:1]), ("", None))


    def test_action_plan_is_forward_looking(self):
        from src.report import action_plan
        with tempfile.TemporaryDirectory() as tmp:
            df = load_log(simulate(tmp, [(10, 0.30, 0.0), (3, 0.05, 0.0)]))
            plan = action_plan(df, scorecard(df))
        text = " ".join(plan)
        self.assertIn("Yüksek riskli an", text)
        self.assertTrue(any(k in text for k in ("Mola planı", "Vardiya planı")))
        self.assertIn("Mikro uykular saat", text)

    def test_old_logs_without_tier_column(self):
        """Eski kayıtlarda öneri varsa kademe 3 (şoför değişimi) sayılır."""
        import pandas as pd
        from src.report import load_log as ll
        with tempfile.TemporaryDirectory() as tmp:
            df = load_log(simulate(tmp, [(5, 0.30, 0.0)]))
            df = df.drop(columns=["vardiya_kademe"])
            df.loc[df.index[-1], "vardiya_onerisi"] = "Son 10 dk içinde 3 kırmızı uyarı"
            path = Path(tmp) / "eski.csv"
            df.to_csv(path, index=False, encoding="utf-8-sig")
            card = scorecard(ll(path))
        self.assertEqual(card["metrics"]["shift_tier"], 3)
        self.assertTrue(card["metrics"]["shift_advised"])


if __name__ == "__main__":
    unittest.main()
