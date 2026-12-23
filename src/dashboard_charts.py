"""
dashboard_charts.py — Filo panelinin (dashboard.py) Altair grafikleri.

Arayüzden ayrı tutulur: test edilebilir ve PNG/HTML olarak dışa aktarılabilir.
Renk kuralı: olay türü (kimlik) her grafikte aynı renkte; skorlar (büyüklük) tek renk.
"""
import altair as alt
import pandas as pd

from . import config
from .fleet import EVENT_TYPES

# Olay türü renkleri: doğrulanmış kategorik paletin ilk üç yuvası, sabit sırayla
# (mavi, turuncu, turkuaz — renk körlüğü dahil ayırt edilebilir). Her grafikte aynı tür = aynı renk.
EVENT_COLORS = ["#257de0", "#f47230", "#00b894"]
EVENT_SCALE = alt.Scale(domain=list(EVENT_TYPES.values()), range=EVENT_COLORS)
SCORE_COLOR = "#257de0"

HOURS = list(range(24))


def _count_axis(max_value: int, title: str) -> alt.Axis:
    """Adet ekseni: yalnızca tam sayı işaretleri (0.5 olay gibi anlamsız değerler çıkmasın)."""
    step = max(1, -(-int(max_value) // 5))
    return alt.Axis(title=title, values=list(range(0, int(max_value) + step + 1, step)), format="d")


# ------------------------------------------------------------------ grafik kurucuları
def chart_event_totals(totals: pd.DataFrame) -> alt.Chart:
    """Olay türü başına toplam: yatay çubuk + değer etiketi (renk = olay türü)."""
    bars = alt.Chart(totals).mark_bar(cornerRadiusEnd=4, height=26).encode(
        y=alt.Y("tur:N", sort=list(EVENT_TYPES.values()), title=None),
        x=alt.X("adet:Q", axis=_count_axis(totals["adet"].max() if len(totals) else 0, "Olay sayısı")),
        color=alt.Color("tur:N", scale=EVENT_SCALE, legend=None),
        tooltip=[alt.Tooltip("tur:N", title="Olay"), alt.Tooltip("adet:Q", title="Adet")])
    labels = bars.mark_text(align="left", dx=6).encode(text="adet:Q", color=alt.value("gray"))
    return (bars + labels).properties(height=170)


def chart_score_trend(summary: pd.DataFrame) -> alt.Chart:
    """Oturumların karne puanı, zamana göre (tek seri, lejant yok)."""
    return alt.Chart(summary.sort_values("baslangic")).mark_line(
        strokeWidth=2, color=SCORE_COLOR,
        point=alt.OverlayMarkDef(size=70, filled=True, color=SCORE_COLOR)).encode(
        x=alt.X("baslangic:T", title=None, axis=alt.Axis(format="%d.%m %H:%M")),
        y=alt.Y("puan:Q", title="Karne (0–100)", scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("baslangic:T", title="Başlangıç", format="%d.%m.%Y %H:%M"),
                 alt.Tooltip("surucu:N", title="Sürücü"), alt.Tooltip("puan:Q", title="Karne", format=".1f"),
                 alt.Tooltip("not:N", title="Not")]).properties(height=170)


def chart_hourly_events(hourly: pd.DataFrame) -> alt.Chart:
    """Günün 24 saatinde olaylar, türe göre yığılmış (sabit tür sırası ve renkleri)."""
    order = list(EVENT_TYPES.values())
    long = hourly.melt(id_vars="saat", value_vars=order, var_name="tur", value_name="adet")
    long = long[long["adet"] > 0].assign(tur_sira=lambda d: d["tur"].map(order.index))
    return alt.Chart(long).mark_bar(cornerRadius=2).encode(
        x=alt.X("saat:O", title="Saat", scale=alt.Scale(domain=HOURS)),
        y=alt.Y("sum(adet):Q", axis=_count_axis(hourly["toplam_olay"].max() if len(hourly) else 0,
                                                "Olay sayısı")),
        color=alt.Color("tur:N", scale=EVENT_SCALE, title=None,
                        legend=alt.Legend(orient="top", direction="horizontal", symbolType="square")),
        order=alt.Order("tur_sira:Q"),
        tooltip=[alt.Tooltip("saat:O", title="Saat"), alt.Tooltip("tur:N", title="Olay"),
                 alt.Tooltip("adet:Q", title="Adet")]).properties(height=230)


def chart_hourly_fatigue(hourly: pd.DataFrame) -> alt.Chart:
    """Saat başına ortalama yorgunluk skoru + sarı uyarı sınırı (kesikli çizgi)."""
    bars = alt.Chart(hourly.dropna(subset=["ort_yorgunluk"])).mark_bar(
        cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color=SCORE_COLOR).encode(
        x=alt.X("saat:O", title="Saat", scale=alt.Scale(domain=HOURS)),
        y=alt.Y("ort_yorgunluk:Q", title="Ort. yorgunluk (0–100)", scale=alt.Scale(domain=[0, 100])),
        tooltip=[alt.Tooltip("saat:O", title="Saat"),
                 alt.Tooltip("ort_yorgunluk:Q", title="Ort. yorgunluk", format=".1f"),
                 alt.Tooltip("toplam_olay:Q", title="Olay")])
    rule = alt.Chart(pd.DataFrame({"y": [config.RISK_YELLOW]})).mark_rule(
        strokeDash=[4, 4], color="gray").encode(y="y:Q")
    return (bars + rule).properties(height=230)
