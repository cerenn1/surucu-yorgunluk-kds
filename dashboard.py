"""
dashboard.py — Filo / Yönetici Paneli (Streamlit).

Çalıştırma (proje klasöründe):
    streamlit run dashboard.py

logs/ altındaki tüm sürüş kayıtlarını okur: sürüş karneleri, riskli saatler, olay dağılımı,
oturum detayı ve tek tıkla PDF Sürücü Güvenlik Raporu indirme. Başka bir klasör için:
    KDS_LOG_DIR=yol/logs streamlit run dashboard.py
Veri hesapları src/fleet.py'dedir (test edilir); bu dosya yalnızca arayüzdür.
"""
import os
import tempfile
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402

from src import config  # noqa: E402
from src.dashboard_charts import (chart_event_totals, chart_hourly_events,  # noqa: E402
                                  chart_hourly_fatigue, chart_score_trend)
from src.fleet import event_totals, filter_sessions, hourly_risk, load_sessions, riskiest_hour  # noqa: E402
from src.pdf_report import create_pdf_report  # noqa: E402
from src.report import action_plan, plot_session, scorecard  # noqa: E402

LOG_DIR = Path(os.environ.get("KDS_LOG_DIR", config.LOG_DIR))

st.set_page_config(page_title="Filo Güvenlik Paneli", layout="wide")


@st.cache_data(ttl=30, show_spinner=False)
def _load(log_dir: str, stamp: tuple):
    return load_sessions(log_dir)


@st.cache_data(show_spinner=False)
def _pdf_bytes(csv_path: str, driver: str, mtime: float) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        out = create_pdf_report(csv_path, driver, Path(tmp) / "rapor.pdf")
        return out.read_bytes()


def _stamp(log_dir: Path) -> tuple:
    """Klasördeki CSV'ler değişince önbellek yenilensin diye (ad, değişim zamanı) listesi."""
    return tuple(sorted((p.name, p.stat().st_mtime) for p in log_dir.glob("surus_*.csv")))


# ------------------------------------------------------------------ başlık
st.title("Filo Güvenlik Paneli")
st.caption("Şoför Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi · sürüş kayıtları: "
           f"`{LOG_DIR}`")

if not LOG_DIR.exists():
    st.info("Henüz sürüş kaydı yok. Notebook bölüm 6'dan veya `run_system()` ile bir oturum çalıştırın.")
    st.stop()

summary_all, frames, skipped = _load(str(LOG_DIR), _stamp(LOG_DIR))
if skipped:
    st.warning("Okunamayan kayıtlar atlandı: " + ", ".join(skipped))
if summary_all.empty:
    st.info("Henüz sürüş kaydı yok. Notebook bölüm 6'dan veya `run_system()` ile bir oturum çalıştırın.")
    st.stop()

# ------------------------------------------------------------------ süzgeçler (tek satır)
drivers = sorted(summary_all["surucu"].unique())
dmin, dmax = summary_all["baslangic"].min().date(), summary_all["baslangic"].max().date()
f1, f2, f3 = st.columns([3, 3, 1])
sel_drivers = f1.multiselect("Sürücü", drivers, default=drivers)
date_range = f2.date_input("Tarih aralığı", (dmin, dmax), min_value=dmin, max_value=dmax)
if f3.button("Yenile", width="stretch"):
    st.cache_data.clear()
    st.rerun()
start, end = (date_range if isinstance(date_range, tuple) and len(date_range) == 2 else (dmin, dmax))
summary = filter_sessions(summary_all, sel_drivers, start, end)
if summary.empty:
    st.info("Seçilen süzgeçlere uyan oturum yok.")
    st.stop()
files = list(summary["dosya"])

# ------------------------------------------------------------------ özet kutucukları
hourly = hourly_risk(frames, files)
risk_h = riskiest_hour(hourly)
k = st.columns(6)
k[0].metric("Oturum", len(summary))
k[1].metric("Toplam sürüş", f"{summary['sure_dk'].sum():.1f} dk")
k[2].metric("Ortalama karne", f"{summary['puan'].mean():.1f} / 100")
k[3].metric("Mikro uyku", int(summary["mikro_uyku"].sum()))
k[4].metric("Vardiya önerisi", f"{int(summary['vardiya_onerisi'].sum())} oturum")
k[5].metric("En riskli saat", "–" if risk_h is None else f"{risk_h:02d}:00–{risk_h:02d}:59")

# ------------------------------------------------------------------ karne tablosu
st.subheader("Sürüş karneleri")
table = summary.assign(vardiya_onerisi=summary["vardiya_onerisi"].map({True: "Evet", False: "Hayır"}))
st.dataframe(
    table[["baslangic", "surucu", "sure_dk", "puan", "not", "ort_yorgunluk", "mikro_uyku", "esneme",
           "dikkat", "kirmizi_uyari", "sari_uyari", "vardiya_onerisi"]],
    hide_index=True, width="stretch",
    column_config={
        "baslangic": st.column_config.DatetimeColumn("Başlangıç", format="DD.MM.YYYY HH:mm"),
        "surucu": "Sürücü", "sure_dk": st.column_config.NumberColumn("Süre (dk)", format="%.1f"),
        "puan": st.column_config.ProgressColumn("Karne", min_value=0, max_value=100, format="%.1f"),
        "not": "Not", "ort_yorgunluk": st.column_config.NumberColumn("Ort. yorgunluk", format="%.1f"),
        "mikro_uyku": "Mikro uyku", "esneme": "Esneme", "dikkat": "Dikkat dağınıklığı",
        "kirmizi_uyari": "Kırmızı uyarı", "sari_uyari": "Sarı uyarı", "vardiya_onerisi": "Vardiya önerisi",
    })

# ------------------------------------------------------------------ olay dağılımı + karne trendi
c1, c2 = st.columns(2)
with c1:
    st.subheader("Olay dağılımı")
    st.altair_chart(chart_event_totals(event_totals(summary)), width="stretch")

with c2:
    st.subheader("Karne puanı (oturumlara göre)")
    st.altair_chart(chart_score_trend(summary), width="stretch")

# ------------------------------------------------------------------ riskli saatler
st.subheader("Riskli saatler")
h1, h2 = st.columns(2)
with h1:
    st.caption("Günün saatine göre olaylar")
    st.altair_chart(chart_hourly_events(hourly), width="stretch")
with h2:
    st.caption("Günün saatine göre ortalama yorgunluk skoru (kesikli çizgi: sarı uyarı sınırı)")
    st.altair_chart(chart_hourly_fatigue(hourly), width="stretch")
with st.expander("Saatlik tabloyu göster"):
    st.dataframe(hourly.rename(columns={"saat": "Saat", "toplam_olay": "Toplam olay",
                                        "ort_yorgunluk": "Ort. yorgunluk"}),
                 hide_index=True, width="stretch")

# ------------------------------------------------------------------ oturum detayı + PDF
st.subheader("Oturum detayı ve PDF rapor")
labels_map = {
    r["dosya"]: f"{r['baslangic']:%d.%m.%Y %H:%M} · {r['surucu']} · karne {r['puan']:.1f} ({r['not']})"
    for _, r in summary.iterrows()}
chosen = st.selectbox("Oturum", files, format_func=labels_map.get)
row = summary[summary["dosya"] == chosen].iloc[0]
path = LOG_DIR / chosen
d1, d2, d3, d4, d5 = st.columns(5)
d1.metric("Karne", f"{row['puan']:.1f}", help=f"Not: {row['not']}")
d2.metric("Süre", f"{row['sure_dk']:.1f} dk")
d3.metric("Mikro uyku", int(row["mikro_uyku"]))
d4.metric("Esneme", int(row["esneme"]))
d5.metric("Dikkat dağınıklığı", int(row["dikkat"]))

try:
    pdf = _pdf_bytes(str(path), row["surucu"], path.stat().st_mtime)
    st.download_button("PDF Sürücü Güvenlik Raporunu indir", pdf, file_name=path.stem + "_rapor.pdf",
                       mime="application/pdf", type="primary")
except Exception as e:      # rapor üretilemese de panel çalışmaya devam etsin
    st.error(f"PDF raporu oluşturulamadı: {e}")

card = scorecard(frames[chosen])
with st.container(border=True):
    st.markdown("**İleriye yönelik önlem planı**")
    st.markdown("\n".join(f"{i}. {item}" for i, item in enumerate(action_plan(frames[chosen], card), 1)))

fig = plot_session(frames[chosen], f"{row['surucu']} — {row['baslangic']:%d.%m.%Y %H:%M}")
st.pyplot(fig, width="stretch")
plt.close(fig)
