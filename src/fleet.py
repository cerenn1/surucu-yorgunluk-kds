"""
fleet.py — Filo / yönetici paneli için veri katmanı (arayüzden bağımsız, test edilebilir).

logs/ altındaki tüm sürüş CSV'lerini okur ve şunları üretir:
  • oturum özeti (sürücü, başlangıç, süre, karne puanı/notu, olay sayıları)
  • olay listesi (her mikro uyku / esneme / dikkat olayı, gerçek saatiyle)
  • saatlik risk (günün hangi saatinde kaç olay oldu, ortalama yorgunluk)
Arayüz: dashboard.py (Streamlit).
"""
import re
from pathlib import Path

import pandas as pd

from . import config
from .report import load_log, scorecard

# Olay türleri: CSV sütunu → ekranda görünen ad (sıra sabittir; renkler bu sırayla atanır)
EVENT_TYPES = {"mikro_uyku_olay": "Mikro uyku", "esneme_olay": "Esneme", "dikkat_olay": "Dikkat dağınıklığı"}

SUMMARY_COLUMNS = ["dosya", "surucu", "baslangic", "sure_dk", "puan", "not", "ort_yorgunluk",
                   "mikro_uyku", "esneme", "dikkat", "kirmizi_uyari", "sari_uyari", "vardiya_onerisi"]


def _driver_from_name(path: Path) -> str:
    m = re.match(r"surus_(.+)_\d{8}_\d{6}$", path.stem)
    return m.group(1).replace("_", " ") if m else path.stem


def load_sessions(log_dir=config.LOG_DIR):
    """
    Dönüş: (özet DataFrame, {dosya_adı: oturum DataFrame}, [okunamayan dosyalar])
    Boş veya bozuk kayıtlar özetten çıkarılır, adları ayrıca döndürülür.
    """
    rows, frames, skipped = [], {}, []
    for path in sorted(Path(log_dir).glob("surus_*.csv")):
        try:
            df = load_log(path)
            if df.empty:
                raise ValueError("boş kayıt")
            df["zaman"] = pd.to_datetime(df["zaman"], format="ISO8601", errors="coerce")
            card = scorecard(df)
        except Exception:               # bozuk/yarım dosya paneli düşürmesin
            skipped.append(path.name)
            continue
        m = card["metrics"]
        frames[path.name] = df
        rows.append({
            "dosya": path.name, "surucu": _driver_from_name(path), "baslangic": df["zaman"].min(),
            "sure_dk": m["sure_dk"], "puan": card["score"], "not": card["grade"][0],
            "ort_yorgunluk": m["mean_fatigue"], "mikro_uyku": m["microsleeps"], "esneme": m["yawns"],
            "dikkat": m["distractions"], "kirmizi_uyari": m["red_alerts"],
            "sari_uyari": m["yellow_alerts"], "vardiya_onerisi": m["shift_advised"],
        })
    summary = pd.DataFrame(rows, columns=SUMMARY_COLUMNS)
    if not summary.empty:
        summary = summary.sort_values("baslangic", ascending=False, ignore_index=True)
    return summary, frames, skipped


def filter_sessions(summary: pd.DataFrame, drivers=None, start=None, end=None) -> pd.DataFrame:
    """Sürücü listesi ve [start, end] tarih aralığına (date) göre süzer."""
    out = summary
    if drivers:
        out = out[out["surucu"].isin(drivers)]
    if start is not None:
        out = out[out["baslangic"].dt.date >= start]
    if end is not None:
        out = out[out["baslangic"].dt.date <= end]
    return out.reset_index(drop=True)


def event_list(frames: dict, files) -> pd.DataFrame:
    """Seçili oturumlardaki tüm olaylar: dosya, sürücü, zaman, saat, tür."""
    rows = []
    for name in files:
        df = frames[name]
        for col, label in EVENT_TYPES.items():
            for ts in df.loc[df[col].fillna(0).astype(int) == 1, "zaman"]:
                if pd.notna(ts):
                    rows.append({"dosya": name, "surucu": _driver_from_name(Path(name)),
                                 "zaman": ts, "saat": ts.hour, "tur": label})
    return pd.DataFrame(rows, columns=["dosya", "surucu", "zaman", "saat", "tur"])


def event_totals(summary: pd.DataFrame) -> pd.DataFrame:
    """Olay türü başına toplam (sabit tür sırasıyla)."""
    totals = [summary["mikro_uyku"].sum(), summary["esneme"].sum(), summary["dikkat"].sum()]
    return pd.DataFrame({"tur": list(EVENT_TYPES.values()), "adet": [int(x) for x in totals]})


def hourly_risk(frames: dict, files) -> pd.DataFrame:
    """
    Günün saatine (0-23) göre: olay türü başına adet + o saatteki ortalama yorgunluk skoru.
    Yalnızca veri olan saatler döner. Sütunlar: saat, Mikro uyku, Esneme, Dikkat dağınıklığı,
    toplam_olay, ort_yorgunluk.
    """
    events = event_list(frames, files)
    counts = (events.pivot_table(index="saat", columns="tur", values="dosya", aggfunc="count", fill_value=0)
              if not events.empty else pd.DataFrame())
    fat = []
    for name in files:
        df = frames[name]
        face = df[(df["yuz"] == 1) & df["zaman"].notna()]
        fat.append(pd.DataFrame({"saat": face["zaman"].dt.hour, "skor": face["yorgunluk_skor"]}))
    fat = pd.concat(fat) if fat else pd.DataFrame(columns=["saat", "skor"])
    hours = sorted(set(fat["saat"].dropna().astype(int)) | set(counts.index))
    out = pd.DataFrame({"saat": hours})
    for label in EVENT_TYPES.values():
        out[label] = [int(counts.at[h, label]) if label in counts.columns and h in counts.index else 0
                      for h in hours]
    out["toplam_olay"] = out[list(EVENT_TYPES.values())].sum(axis=1)
    mean_fat = fat.groupby("saat")["skor"].mean() if not fat.empty else pd.Series(dtype=float)
    out["ort_yorgunluk"] = [round(float(mean_fat.get(h, float("nan"))), 1) for h in hours]
    return out


def riskiest_hour(hourly: pd.DataFrame):
    """En çok olay olan saat (eşitlikte ortalama yorgunluğu yüksek olan). Veri yoksa None."""
    if hourly.empty or hourly["toplam_olay"].max() == 0:
        return None
    best = hourly.sort_values(["toplam_olay", "ort_yorgunluk"], ascending=False).iloc[0]
    return int(best["saat"])
