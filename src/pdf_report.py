"""
pdf_report.py — Sürüş kaydından (CSV) tek tıkla PDF Sürücü Güvenlik Raporu.

Ek paket gerekmez: matplotlib'in PdfPages arka ucu kullanılır.
  Sayfa 1 : oturum bilgisi, 100 üzerinden puan ve not, olay özeti, puan dökümü, öneri
  Sayfa 2 : zaman bazlı grafikler (report.plot_session)

Kullanım:
    from src.pdf_report import create_pdf_report
    create_pdf_report("logs/surus_Ceren_20261222_101500.csv")   # → logs/surus_Ceren_..._rapor.pdf
"""
import re
from datetime import datetime
from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import FancyBboxPatch

from . import config
from .report import action_plan, load_log, plot_session, scorecard

A4 = (8.27, 11.69)                     # inç, dikey
GRADE_COLORS = {"A": "#2e7d32", "B": "#9e9d24", "C": "#ef6c00", "D": "#c62828"}
TITLE = "Sürücü Güvenlik Raporu"
SYSTEM = "Kişiselleştirilmiş Şoför Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi"

PENALTY_LABELS = {
    "mean_fatigue": "Ortalama yorgunluk skoru",
    "red_time_pct": "Kırmızı seviyede süre (%)",
    "red_alerts": "Kırmızı uyarı",
    "yellow_alerts": "Sarı uyarı",
    "distractions": "Dikkat dağınıklığı olayı",
    "microsleeps": "Mikro uyku",
    "yawns": "Esneme",
}


def driver_from_filename(path) -> str:
    """'surus_Ceren_20261222_101500.csv' → 'Ceren'."""
    m = re.match(r"surus_(.+)_\d{8}_\d{6}$", Path(path).stem)
    return m.group(1).replace("_", " ") if m else ""


def shift_info(df) -> tuple:
    """Oturumdaki en yüksek öneri kademesinin ilk anı: (gerekçe, oturum saniyesi); öneri yoksa ("", None).

    CSV'deki gerekçe o anki pencereyi anlatır ve her yeni uyarıda güncellenir; rapor ilkini
    zamanıyla verir, oturum toplamı ayrıca karneden yazılır (çelişkili sayı görünmesin diye).
    """
    rows = df[df["vardiya_onerisi"] != ""] if "vardiya_onerisi" in df else df.iloc[0:0]
    if rows.empty:
        return "", None
    if "vardiya_kademe" in rows:
        rows = rows[rows["vardiya_kademe"] == rows["vardiya_kademe"].max()]
    return str(rows["vardiya_onerisi"].iloc[0]), float(rows["t_sn"].iloc[0])


def _mmss(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def recommendation(card: dict, shift_reason: str, shift_t: float = None) -> str:
    m, letter = card["metrics"], card["grade"][0]
    lines = []
    if shift_reason:
        when = f"ilk öneri {_mmss(shift_t)}, " if shift_t is not None else ""
        first = shift_reason[0].lower() + shift_reason[1:]
        tier = m.get("shift_tier", 3) or 3
        what = config.ALERT_MSG_SHIFT_TIER[tier].lower().replace(" önerilir", "")
        lines.append(f"Oturumda {what} önerildi ({when}o anda {first}).\n"
                     f"  Oturum boyunca toplam {m['red_alerts']} kırmızı ve {m['yellow_alerts']} sarı uyarı verildi.")
    if m["microsleeps"]:
        lines.append(f"{m['microsleeps']} mikro uyku tespit edildi: sürüşe devam etmeden önce dinlenme gereklidir.")
    if m["yawns"] >= config.YAWN_WARN_COUNT:
        lines.append(f"{m['yawns']} esneme: belirgin yorgunluk belirtisi, mola planlanmalıdır.")
    if m["distractions"]:
        lines.append(f"{m['distractions']} dikkat dağınıklığı olayı: telefon/ekran kullanımı gözden geçirilmelidir.")
    if m["face_lost_pct"] > 20:
        lines.append(f"Sürenin %{m['face_lost_pct']}'inde yüz görülemedi: kamera konumu veya aydınlatma kontrol edilmelidir.")
    if not lines:
        lines.append("Belirgin bir yorgunluk veya dikkat dağınıklığı bulgusu yoktur.")
    lines.append({"A": "Genel değerlendirme: güvenli sürüş.",
                  "B": "Genel değerlendirme: dikkat edilmeli, düzenli mola verilmelidir.",
                  "C": "Genel değerlendirme: riskli, en kısa sürede mola verilmelidir.",
                  "D": "Genel değerlendirme: yüksek risk, şoför değişimi önerilir."}[letter])
    return "\n".join(f"• {s}" for s in lines)


ROW_H = 0.026          # tablo satır yüksekliği (eksen oranı)


def _table(ax, rows, col_labels, col_widths, y_top, font=9):
    height = ROW_H * (len(rows) + 1)
    t = ax.table(cellText=rows, colLabels=col_labels, colWidths=col_widths, loc="upper center",
                 cellLoc="left", bbox=[0.0, y_top - height, 1.0, height])
    t.auto_set_font_size(False)
    t.set_fontsize(font)
    for (r, _), cell in t.get_celld().items():
        cell.set_edgecolor("#cfd8dc")
        if r == 0:
            cell.set_facecolor("#eceff1")
            cell.set_text_props(weight="bold")
    return y_top - height


def _summary_page(df, card, driver, csv_path):
    m, p = card["metrics"], card["penalties"]
    fig = plt.figure(figsize=A4)
    ax = fig.add_axes([0.08, 0.04, 0.84, 0.92])
    ax.axis("off")

    ax.text(0, 1.0, TITLE, fontsize=22, weight="bold", va="top")
    ax.text(0, 0.962, SYSTEM, fontsize=9, color="#546e7a", va="top")
    start = str(df["zaman"].iloc[0])[:19].replace("T", " ") if len(df) else "-"
    info = [("Sürücü", driver or "-"), ("Oturum başlangıcı", start),
            ("Süre", f"{m['sure_dk']} dk"), ("Kayıt dosyası", Path(csv_path).name)]
    for i, (k, v) in enumerate(info):
        ax.text(0, 0.915 - i * 0.026, f"{k}:", fontsize=10, weight="bold", va="top")
        ax.text(0.27, 0.915 - i * 0.026, v, fontsize=10, va="top")

    # Puan kutusu
    letter = card["grade"][0]
    color = GRADE_COLORS[letter]
    ax.add_patch(FancyBboxPatch((0.62, 0.81), 0.38, 0.125, boxstyle="round,pad=0.01",
                                fc=color, ec="none", alpha=0.12, transform=ax.transAxes))
    ax.text(0.81, 0.915, f"{card['score']:.1f} / 100", fontsize=24, weight="bold",
            color=color, ha="center", va="top")
    letter_txt, _, desc = card["grade"].partition(" — ")
    ax.text(0.81, 0.862, f"Not: {letter_txt}", fontsize=12, weight="bold", color=color, ha="center", va="top")
    ax.text(0.81, 0.836, desc.replace(", ", ",\n", 1), fontsize=8.5, color=color, ha="center", va="top")

    shift_reason, shift_t = shift_info(df)
    events = [
        ["Mikro uyku (≥ %.1f sn göz kapalı)" % config.MICROSLEEP_SEC, str(m["microsleeps"])],
        ["Esneme", str(m["yawns"])],
        ["Dikkat dağınıklığı olayı", str(m["distractions"])],
        ["Kırmızı / sarı uyarı", f"{m['red_alerts']} / {m['yellow_alerts']}"],
        ["Ortalama / en yüksek yorgunluk skoru", f"{m['mean_fatigue']} / {m['max_fatigue']}"],
        ["Kırmızı seviyede geçen süre", f"%{m['red_time_pct']}"],
        ["Yüz görülemeyen süre", f"%{m['face_lost_pct']}"],
        ["Vardiya / mola önerisi",
         f"Kademe {m.get('shift_tier', 3) or 3}/3 (ilk {_mmss(shift_t)})" if shift_reason else "Hayır"],
    ]
    if m.get("mean_fps") is not None:
        events.append(["Ortalama işleme hızı", f"{m['mean_fps']} FPS"])

    ax.text(0, 0.775, "Olay Özeti", fontsize=13, weight="bold", va="top")
    y = _table(ax, events, ["Gösterge", "Değer"], [0.7, 0.3], 0.748)

    ax.text(0, y - 0.025, "Puan Dökümü", fontsize=13, weight="bold", va="top")
    rows = []
    for k, label in PENALTY_LABELS.items():
        coef, cap = config.SCORE_PENALTY[k]
        rows.append([label, str(m[k]), f"× {coef:g} (en fazla {cap})", f"−{p[k]:.1f}"])
    rows.append(["Toplam", "", "100 − cezalar", f"{card['score']:.1f}"])
    y = _table(ax, rows, ["Gösterge", "Değer", "Katsayı", "Ceza"], [0.42, 0.14, 0.28, 0.16], y - 0.052)

    ax.text(0, y - 0.025, "Değerlendirme ve Öneri", fontsize=13, weight="bold", va="top")
    ax.text(0, y - 0.055, recommendation(card, shift_reason, shift_t), fontsize=9.5, va="top", linespacing=1.6, wrap=True)

    ax.text(0, 0.0, f"Oluşturulma: {datetime.now():%d.%m.%Y %H:%M}   ·   Bu rapor karar destek amaçlıdır; "
            "sürücünün ve işletmenin sorumluluğunu ortadan kaldırmaz.", fontsize=7.5, color="#78909c")
    return fig


def _plan_page(df, card, driver):
    """Sayfa 2: ileriye yönelik önlem planı (riskli an özeti, mola/vardiya planı, sonraki sürüş)."""
    import textwrap
    fig = plt.figure(figsize=A4)
    ax = fig.add_axes([0.08, 0.04, 0.84, 0.92])
    ax.axis("off")
    ax.text(0, 1.0, "İleriye Yönelik Önlem Planı", fontsize=18, weight="bold", va="top")
    ax.text(0, 0.962, f"{driver or '-'} · not {card['grade']}", fontsize=9, color="#546e7a", va="top")
    y = 0.92
    for i, item in enumerate(action_plan(df, card), 1):
        text = "\n".join(textwrap.wrap(item, 95))
        ax.text(0, y, f"{i}.", fontsize=10.5, weight="bold", va="top")
        ax.text(0.04, y, text, fontsize=10.5, va="top", linespacing=1.5)
        y -= 0.022 * (text.count("\n") + 1) + 0.025
    ax.text(0, 0.0, "Öneriler oturum kaydından otomatik üretilir; işletmenin vardiya ve dinlenme planıyla birlikte "
            "değerlendirilmelidir.", fontsize=7.5, color="#78909c")
    return fig


def create_pdf_report(csv_path, driver: str = "", out_path=None) -> Path:
    """
    CSV sürüş kaydından 3 sayfalık PDF rapor üretir, PDF yolunu döndürür.
    out_path verilmezse CSV'nin yanına '<ad>_rapor.pdf' olarak kaydedilir.
    """
    csv_path = Path(csv_path)
    df = load_log(csv_path)
    if df.empty:
        raise ValueError(f"Kayıt boş, rapor oluşturulamadı: {csv_path}")
    driver = driver or driver_from_filename(csv_path)
    card = scorecard(df)
    out_path = Path(out_path) if out_path else csv_path.with_name(csv_path.stem + "_rapor.pdf")

    with PdfPages(out_path) as pdf:
        fig = _summary_page(df, card, driver, csv_path)
        pdf.savefig(fig)
        plt.close(fig)
        fig = _plan_page(df, card, driver)
        pdf.savefig(fig)
        plt.close(fig)
        fig = plot_session(df, f"{driver} — Sürüş Oturumu Zaman Analizi".strip(" —"))
        pdf.savefig(fig)
        plt.close(fig)
        meta = pdf.infodict()
        meta["Title"] = f"{TITLE} - {driver}"
        meta["Subject"] = SYSTEM
    return out_path
