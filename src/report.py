"""
report.py — Faz 5: oturum sonu Sürücü Güvenlik Karnesi (100 üzerinden) ve zaman grafikleri.

Karne = 100 − Σ min(katsayı × gösterge, üst_sınır)   (config.SCORE_PENALTY)
Göstergeler: ortalama yorgunluk skoru, kırmızı seviyede geçen süre %, kırmızı/sarı uyarı
sayısı, dikkat dağınıklığı, mikro uyku ve esneme olay sayıları.
"""
from pathlib import Path

import pandas as pd

from . import config


def latest_log(log_dir=config.LOG_DIR):
    files = sorted(Path(log_dir).glob("surus_*.csv"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def load_log(path) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    for c in ("kapali_sn", "mikro_uyku_olay", "esneme_olay"):   # eski sürüm kayıtları
        if c not in df.columns:
            df[c] = 0
    if "fps" not in df.columns:
        df["fps"] = float("nan")
    for c in ("goz_kapali", "etiket"):
        if c not in df.columns:
            df[c] = 0
    for c in ("dikkat_tur", "uyari_seviye", "vardiya_onerisi", "yorgunluk_seviye"):
        df[c] = df[c].astype("object").fillna("").astype(str)
    return df


def _durations(df: pd.DataFrame) -> pd.Series:
    """Her satırın temsil ettiği süre (sn): bir sonraki satıra kadar geçen zaman."""
    dt = df["t_sn"].diff().shift(-1).fillna(0).clip(lower=0, upper=5)
    return dt


def scorecard(df: pd.DataFrame) -> dict:
    dt = _durations(df)
    total = float(dt.sum()) or 1.0
    face = df[df["yuz"] == 1]
    metrics = {
        "sure_dk": round(float(df["t_sn"].max() or 0) / 60, 1),
        "mean_fatigue": round(float(face["yorgunluk_skor"].mean()) if len(face) else 0.0, 1),
        "max_fatigue": round(float(face["yorgunluk_skor"].max()) if len(face) else 0.0, 1),
        "red_time_pct": round(100 * float(dt[df["yorgunluk_seviye"] == "YUKSEK"].sum()) / total, 1),
        "red_alerts": int(((df["uyari_tetik"] == 1) & (df["uyari_seviye"] == "KIRMIZI")).sum()),
        "yellow_alerts": int(((df["uyari_tetik"] == 1) & (df["uyari_seviye"] == "SARI")).sum()),
        "distractions": int(df["dikkat_olay"].sum()),
        "microsleeps": int(df["mikro_uyku_olay"].sum()),
        "yawns": int(df["esneme_olay"].sum()),
        "shift_advised": bool((df["vardiya_onerisi"] != "").any()),
        "face_lost_pct": round(100 * float(dt[df["yuz"] == 0].sum()) / total, 1),
        "mean_fps": round(float(df["fps"].mean()), 1) if df["fps"].notna().any() else None,
    }
    penalties = {k: round(min(c * metrics[k], cap), 1) for k, (c, cap) in config.SCORE_PENALTY.items()}
    score = max(0.0, 100.0 - sum(penalties.values()))
    if score >= 85:
        grade = "A — Güvenli sürüş"
    elif score >= 70:
        grade = "B — Dikkat edilmeli"
    elif score >= 50:
        grade = "C — Riskli, mola önerilir"
    else:
        grade = "D — Yüksek risk, şoför değişimi önerilir"
    return {"score": round(score, 1), "grade": grade, "metrics": metrics, "penalties": penalties}


def print_scorecard(card: dict, driver: str = "") -> None:
    m, p = card["metrics"], card["penalties"]
    print("=" * 52)
    print(f" SÜRÜCÜ GÜVENLİK KARNESİ  {driver}".rstrip())
    print("=" * 52)
    print(f" Puan : {card['score']:5.1f} / 100   ({card['grade']})")
    print(f" Süre : {m['sure_dk']} dk")
    print("-" * 52)
    rows = [("Ortalama yorgunluk skoru", m["mean_fatigue"], p["mean_fatigue"]),
            ("Kırmızı seviyede süre (%)", m["red_time_pct"], p["red_time_pct"]),
            ("Kırmızı uyarı sayısı", m["red_alerts"], p["red_alerts"]),
            ("Sarı uyarı sayısı", m["yellow_alerts"], p["yellow_alerts"]),
            ("Dikkat dağınıklığı olayı", m["distractions"], p["distractions"]),
            ("Mikro uyku", m["microsleeps"], p["microsleeps"]),
            ("Esneme", m["yawns"], p["yawns"])]
    for name, val, pen in rows:
        print(f" {name:<28}{val:>8}   -{pen:4.1f}")
    print("-" * 52)
    print(f" En yüksek yorgunluk skoru  : {m['max_fatigue']}")
    print(f" Vardiya değişimi önerildi  : {'EVET' if m['shift_advised'] else 'hayır'}")
    print(f" Yüz görülemeyen süre       : %{m['face_lost_pct']}")
    if m["mean_fps"] is not None:
        print(f" Ortalama FPS               : {m['mean_fps']}")
    print("=" * 52)


def plot_session(df: pd.DataFrame, title: str = ""):
    """Zaman bazlı grafikler: yorgunluk/dikkat skoru, PERCLOS, EAR ve baş açıları."""
    import matplotlib.pyplot as plt

    t = df["t_sn"] / 60.0
    fig, ax = plt.subplots(3, 1, figsize=(13, 9), sharex=True)

    ax[0].plot(t, df["yorgunluk_skor"], label="Yorgunluk skoru", color="tab:red")
    ax[0].plot(t, df["dikkat_skor"], label="Dikkat dağınıklığı skoru", color="tab:blue", alpha=0.7)
    ax[0].axhspan(config.RISK_RED, 100, color="red", alpha=0.08)
    ax[0].axhspan(config.RISK_YELLOW, config.RISK_RED, color="orange", alpha=0.08)
    for lv, mk, col in (("SARI", "v", "orange"), ("KIRMIZI", "X", "red")):
        hit = df[(df["uyari_tetik"] == 1) & (df["uyari_seviye"] == lv)]
        ax[0].scatter(hit["t_sn"] / 60, [98] * len(hit), marker=mk, color=col, s=60, label=f"{lv} uyarı")
    ax[0].set_ylim(0, 100)
    ax[0].set_ylabel("Skor (0-100)")
    ax[0].legend(loc="upper left", fontsize=8, ncol=4)

    ax[1].plot(t, 100 * df["perclos"], color="tab:purple", label="PERCLOS %")
    ax2 = ax[1].twinx()
    ax2.plot(t, df["ear"], color="tab:green", alpha=0.6, label="EAR")
    for col, mk, c, lab in (("mikro_uyku_olay", "X", "red", "Mikro uyku"), ("esneme_olay", "^", "tab:orange", "Esneme")):
        hit = df[df[col] == 1]
        ax[1].scatter(hit["t_sn"] / 60, [95] * len(hit), marker=mk, color=c, s=60, label=lab, zorder=3)
    ax[1].set_ylim(0, 100)
    ax[1].set_ylabel("PERCLOS (%)")
    ax2.set_ylabel("EAR")
    ax[1].legend(loc="upper left", fontsize=8)
    ax2.legend(loc="upper right", fontsize=8)

    ax[2].plot(t, df["pitch"], label="Pitch (°)")
    ax[2].plot(t, df["yaw"], label="Yaw (°)")
    ev = df[df["dikkat_olay"] == 1]
    ax[2].scatter(ev["t_sn"] / 60, ev["yaw"], color="black", marker="o", label="Dikkat olayı", zorder=3)
    ax[2].set_ylabel("Açı (°)")
    ax[2].set_xlabel("Zaman (dk)")
    ax[2].legend(loc="upper left", fontsize=8)

    fig.suptitle(title or "Sürüş Oturumu Zaman Analizi")
    fig.tight_layout()
    return fig
