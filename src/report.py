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
    if "vardiya_kademe" not in df.columns:      # eski kayıtlar: öneri = şoför değişimi (kademe 3)
        df["vardiya_kademe"] = df["vardiya_onerisi"].fillna("").astype(str).ne("").astype(int) * 3
    df["vardiya_kademe"] = pd.to_numeric(df["vardiya_kademe"], errors="coerce").fillna(0).astype(int)
    for c in ("goz_kapali", "etiket"):
        if c not in df.columns:
            df[c] = 0
    for c in ("dikkat_tur", "uyari_seviye", "vardiya_onerisi", "yorgunluk_seviye"):
        df[c] = df[c].astype("object").fillna("").astype(str)
    return df


def _mmss(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60:02d}:{sec % 60:02d}"


def risk_moments(df: pd.DataFrame) -> dict:
    """Yüksek riskli an özeti: en yüksek skor anı ve en çok olay içeren dakika."""
    face = df[df["yuz"] == 1]
    out = {"peak_t": None, "peak": None, "busy_min": None, "busy_events": 0}
    if len(face) and face["yorgunluk_skor"].notna().any():
        i = face["yorgunluk_skor"].idxmax()
        out["peak_t"], out["peak"] = float(face.at[i, "t_sn"]), float(face.at[i, "yorgunluk_skor"])
    ev = df["mikro_uyku_olay"] + df["esneme_olay"] + df["dikkat_olay"] + df["uyari_tetik"]
    if ev.sum() > 0:
        per_min = ev.groupby((df["t_sn"] // 60).astype(int)).sum()
        out["busy_min"], out["busy_events"] = int(per_min.idxmax()), int(per_min.max())
    return out


def action_plan(df: pd.DataFrame, card: dict) -> list:
    """İleriye yönelik önlem önerileri: riskli an özeti, mola/vardiya planı, bir sonraki sürüş aksiyonu."""
    m, letter = card["metrics"], card["grade"][0]
    rm = risk_moments(df)
    plan = []
    if rm["peak_t"] is not None:
        line = f"Yüksek riskli an: yorgunluk skoru en yüksek {rm['peak']:.0f} (oturumun {_mmss(rm['peak_t'])} anı)"
        if rm["busy_min"] is not None:
            line += f"; en yoğun an oturumun {rm['busy_min'] + 1}. dakikası ({rm['busy_events']} olay/uyarı)"
        plan.append(line + ".")
    if "zaman" in df and m["microsleeps"]:
        t = pd.to_datetime(df.loc[df["mikro_uyku_olay"] == 1, "zaman"], format="ISO8601", errors="coerce").dropna()
        if len(t):
            plan.append(f"Mikro uykular saat {t.dt.hour.mode().iloc[0]:02d}:00 diliminde: bu saatlerde tek başına "
                        "uzun sürüş planlanmamalı, vardiya bu saatlerden önce devredilmelidir.")
    plan.append({
        "A": "Mola planı: standart düzen yeterli; 4,5 saatlik sürüşten sonra en az 45 dk mola (AB 561/2006).",
        "B": "Mola planı: bir sonraki sürüşte yaklaşık 2 saatte bir 15 dk mola verilmeli, belirtiler izlenmeli.",
        "C": "Mola planı: sürüş öncesi en az 7–8 saat uyku; ilk 1–1,5 saat içinde mola, yedek şoför hazır tutulmalı.",
        "D": "Vardiya planı: bu sürücü dinlenmeden yeni sürüşe başlamamalı; sonraki sefer yedek şoförle planlanmalı.",
    }[letter])
    tier = m.get("shift_tier", 3 if m.get("shift_advised") else 0)
    if tier:
        plan.append(f"Oturumdaki en yüksek öneri kademesi {tier}/3: "
                    f"{config.ALERT_MSG_SHIFT_TIER[tier].lower()}. Operasyon birimine bildirilmeli.")
    if m["distractions"]:
        plan.append("Bir sonraki sürüş için: telefon/ekran kullanımı kuralı sürüş öncesi hatırlatılmalı.")
    if m["yawns"] >= config.YAWN_WARN_COUNT:
        plan.append("Bir sonraki sürüş için: sık esneme görüldü; kafein/su ve kabin havalandırması önerilir.")
    if m["face_lost_pct"] > 20:
        plan.append("Bir sonraki sürüş için: kamera konumu ve kabin aydınlatması kontrol edilmeli.")
    return plan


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
        "shift_tier": int(df["vardiya_kademe"].max() or 0) if len(df) else 0,   # 0 yok, 1–3 kademe
        "shift_advised": bool((df["vardiya_kademe"] >= 3).any()),              # şoför değişimi önerildi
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
    tier = m.get("shift_tier", 0)
    print(f" Vardiya/mola önerisi       : {config.ALERT_MSG_SHIFT_TIER[tier] if tier else 'hayır'}")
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
