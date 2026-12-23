"""
evaluation.py — Etiketli oturumdan otomatik doğrulama (TP / FP / FN).

Test sırasında sürücü gözünü kapatmaya başlarken `G` tuşuna basar, açınca tekrar basar.
Bu aralıklar CSV'nin `etiket` sütununa yazılır (gerçek durum). Sistemin kararları ise
`mikro_uyku_olay` (olay) ve `goz_kapali` (anlık durum) sütunlarındadır. İki ölçüm yapılır:

1) Olay düzeyi (mikro uyku):
   Etiket aralığı [başlangıç, bitiş + tolerans] içinde en az bir mikro uyku olayı varsa → TP,
   yoksa → FN. Hiçbir etiket aralığına düşmeyen mikro uyku olayı → FP (yanlış alarm).
   Mikro uyku tanımı gereği MICROSLEEP_SEC'ten kısa etiketler değerlendirme dışında tutulur
   (sayıları ayrıca raporlanır), onların içindeki tespitler de FP sayılmaz.

2) Süre düzeyi (göz kapalı durumu):
   Her CSV satırı bir sonraki satıra kadar geçen süreyi temsil eder. Etiket ile sistemin
   `goz_kapali` kararı süre ağırlıklı karşılaştırılır → duyarlılık, kesinlik, doğruluk.
   Yüzün görülmediği satırlar dışarıda bırakılır.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import pandas as pd

from . import config


@dataclass
class EventEvaluation:
    episodes: int                     # değerlendirilen etiket aralığı sayısı
    short_episodes: int               # MICROSLEEP_SEC'ten kısa (değerlendirme dışı) etiketler
    tp: int
    fn: int
    fp: int
    recall: Optional[float]           # TP / (TP + FN)
    precision: Optional[float]        # TP / (TP + FP)
    f1: Optional[float]
    mean_latency: Optional[float]     # etiket başlangıcından tespite (sn)
    unlabeled_min: float              # etiketsiz (normal) süre, dk
    fp_per_min: Optional[float]       # yanlış alarm / dk (etiketsiz süreye göre)
    latencies: List[float] = field(default_factory=list)


@dataclass
class StateEvaluation:
    labeled_sec: float                # etiketli (gerçekten kapalı) süre
    recall: Optional[float]           # etiketli sürenin yüzde kaçında sistem "kapalı" dedi
    precision: Optional[float]        # sistemin "kapalı" dediği sürenin yüzde kaçı etiketliydi
    accuracy: Optional[float]


def _ratio(a: float, b: float) -> Optional[float]:
    return a / b if b > 0 else None


def label_episodes(df: pd.DataFrame, col: str = "etiket") -> List[Tuple[float, float]]:
    """Etiketin kesintisiz 1 olduğu aralıklar: [(başlangıç_sn, bitiş_sn), ...]."""
    episodes, start = [], None
    for t, v in zip(df["t_sn"], df[col].fillna(0).astype(int)):
        if v and start is None:
            start = float(t)
        elif not v and start is not None:
            episodes.append((start, float(t)))
            start = None
    if start is not None:
        episodes.append((start, float(df["t_sn"].iloc[-1])))
    return episodes


def has_labels(df: pd.DataFrame) -> bool:
    return "etiket" in df.columns and bool(df["etiket"].fillna(0).astype(int).any())


def evaluate_microsleep(df: pd.DataFrame, tolerance: float = config.EVAL_TOLERANCE_SEC) -> EventEvaluation:
    if not has_labels(df):
        raise ValueError("Bu kayıtta etiket yok. Test sırasında G tuşuyla göz kapama anlarını işaretleyin.")
    all_eps = label_episodes(df)
    eps = [e for e in all_eps if e[1] - e[0] >= config.MICROSLEEP_SEC]
    short = [e for e in all_eps if e[1] - e[0] < config.MICROSLEEP_SEC]
    detections = sorted(float(t) for t in df.loc[df["mikro_uyku_olay"] == 1, "t_sn"])

    used, tp, latencies = set(), 0, []
    for start, end in eps:
        hits = [i for i, d in enumerate(detections) if start <= d <= end + tolerance and i not in used]
        if hits:
            tp += 1
            used.add(hits[0])
            latencies.append(detections[hits[0]] - start)
    in_short = {i for i, d in enumerate(detections)
                for s, e in short if s <= d <= e + tolerance}
    fp = len([i for i in range(len(detections)) if i not in used and i not in in_short])
    fn = len(eps) - tp

    total = float(df["t_sn"].max() - df["t_sn"].min())
    labeled = sum(e - s for s, e in all_eps)
    unlabeled_min = max(total - labeled, 0.0) / 60.0
    recall, precision = _ratio(tp, tp + fn), _ratio(tp, tp + fp)
    f1 = (2 * recall * precision / (recall + precision)
          if recall is not None and precision is not None and recall + precision > 0 else None)
    return EventEvaluation(len(eps), len(short), tp, fn, fp, recall, precision, f1,
                           sum(latencies) / len(latencies) if latencies else None,
                           round(unlabeled_min, 2), _ratio(fp, unlabeled_min), latencies)


def evaluate_eye_state(df: pd.DataFrame) -> StateEvaluation:
    if not has_labels(df):
        raise ValueError("Bu kayıtta etiket yok. Test sırasında G tuşuyla göz kapama anlarını işaretleyin.")
    dt = df["t_sn"].diff().shift(-1).fillna(0).clip(lower=0, upper=5)
    face = df["yuz"] == 1
    label = df["etiket"].fillna(0).astype(int) == 1
    pred = df["goz_kapali"].fillna(0).astype(int) == 1
    tp = float(dt[face & label & pred].sum())
    fn = float(dt[face & label & ~pred].sum())
    fp = float(dt[face & ~label & pred].sum())
    tn = float(dt[face & ~label & ~pred].sum())
    return StateEvaluation(round(tp + fn, 2), _ratio(tp, tp + fn), _ratio(tp, tp + fp),
                           _ratio(tp + tn, tp + tn + fp + fn))


def _pct(x: Optional[float]) -> str:
    return "–" if x is None else f"%{100 * x:.0f}"


def print_evaluation(ev: EventEvaluation, st: StateEvaluation) -> None:
    print("=" * 56)
    print(" OTOMATİK DOĞRULAMA — mikro uyku (G tuşu etiketleri)")
    print("=" * 56)
    print(f" Etiketli göz kapama     : {ev.episodes}"
          + (f"  (+{ev.short_episodes} kısa etiket, < {config.MICROSLEEP_SEC} sn)" if ev.short_episodes else ""))
    print(f" TP / FN / FP            : {ev.tp} / {ev.fn} / {ev.fp}")
    print(f" Duyarlılık / Kesinlik   : {_pct(ev.recall)} / {_pct(ev.precision)}   F1: {_pct(ev.f1)}")
    lat = "–" if ev.mean_latency is None else f"{ev.mean_latency:.2f} sn"
    print(f" Ortalama tespit gecikmesi: {lat}")
    fpm = "–" if ev.fp_per_min is None else f"{ev.fp_per_min:.2f}"
    print(f" Yanlış alarm / dk       : {fpm}   (etiketsiz süre {ev.unlabeled_min} dk)")
    print("-" * 56)
    print(f" Göz kapalı durumu (süre): duyarlılık {_pct(st.recall)}, kesinlik {_pct(st.precision)}, "
          f"doğruluk {_pct(st.accuracy)}")
    print("=" * 56)


def matrix_row(ev: EventEvaluation, name: str = "S3 | Mikro uyku (G etiketli)") -> str:
    """docs/DOGRULAMA.md sonuç matrisine yapıştırılacak satır."""
    lat = "–" if ev.mean_latency is None else f"{ev.mean_latency:.2f}"
    return (f"| {name} | {ev.episodes} | {ev.tp + ev.fp} | {ev.tp} | {ev.fn} | {ev.fp} | "
            f"{_pct(ev.recall)} | {_pct(ev.precision)} | {lat} | otomatik (evaluation.py) |")
