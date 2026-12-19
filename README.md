# Kişiselleştirilmiş Şehirlerarası Otobüs Şoförü Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi

Web kamerasından gelen görüntüde sürücünün yüzünü izleyerek **yorgunluk** ve **dikkat dağınıklığını**
gerçek zamanlı ölçen, kısa sesli uyarılar veren ve gerektiğinde **şoför vardiya değişimi** öneren bir
karar destek sistemi. Oturum sonunda sürüş kaydından **100 üzerinden Sürücü Güvenlik Karnesi** üretir.

Görüntü İşleme dersi projesidir. Model eğitilmez; MediaPipe'ın önceden eğitilmiş yüz modeli üzerine
geometrik ölçümler ve kişiselleştirilmiş eşikler kurulur.

## Öne Çıkanlar

- **Kişiselleştirme:** Her sürücünün kendi normal göz açıklığı ve baş duruşu 5 saniyede ölçülür. Tüm
  eşikler bu kişisel bazal değere göre çalışır. Böylece göz yapısı farklı sürücüler haksız yere uyarı almaz.
- **Gece sürüşü:** CLAHE ile karanlık kabinde göz/ağız bölgesinin kontrastı korunur.
- **Müziksiz, otomotiv tipi uyarılar:** kısa bip/alarm ve tek cümlelik sesli mesaj.
- **Kayıt ve rapor:** her oturum CSV'ye yazılır, Jupyter'de karne ve zaman grafikleri üretilir.

## Mimari

```
Kamera ─► Ön İşleme ─► Yüz Ağı ─► Öznitelikler ─► Kişisel Bazal ─► Skorlar ─► Karar ─► Kayıt/Rapor
          CLAHE         MediaPipe   EAR · MAR        Kalibrasyon      Yorgunluk   Uyarı    CSV
          (LAB-L)       478 nokta   Pitch · Yaw      (JSON profil)    Dikkat      Vardiya  Karne
```

| Katman | Modül | Görev |
|---|---|---|
| Ön işleme | `src/preprocessing.py` | CLAHE (yalnızca LAB uzayının L kanalı), gece simülasyonu |
| Yüz ağı | `src/face_landmarks.py` | MediaPipe Face Landmarker, 478 nokta, VIDEO modu |
| Öznitelikler | `src/geometry.py` | EAR, MAR, solvePnP ile Pitch / Yaw / Roll |
| Kalibrasyon | `src/calibration.py` | 5 sn medyan tabanlı bazal profil, `data/driver_profiles.json` |
| Yorgunluk | `src/fatigue.py` | EMA filtresi, PERCLOS, 0–100 yorgunluk risk skoru |
| Dikkat | `src/attention.py` | Yoldan göz ayırma, aşağı bakma, 0–100 dikkat skoru |
| Karar | `src/alerts.py` | Sarı/kırmızı uyarılar, ses, vardiya değişimi önerisi |
| Kayıt | `src/session_log.py` | `logs/surus_<sürücü>_<tarih>.csv` |
| Rapor | `src/report.py` | Güvenlik karnesi ve zaman grafikleri |
| Arayüz | `src/app.py`, `src/phase1_app.py`, `src/ui.py`, `src/camera.py` | Canlı HUD, kalibrasyon ekranı, kamera oturumu |
| Ayarlar | `src/config.py` | Tüm eşikler, ağırlıklar ve süreler tek dosyada |

## Formüller

### Göz ve ağız oranları

MediaPipe göz noktaları p1…p6 (p1 dış köşe, p4 iç köşe):

```
        |p2 − p6| + |p3 − p5|                   (|v1| + |v2| + |v3|) / 3
EAR = ─────────────────────────         MAR = ───────────────────────────
              2 · |p1 − p4|                       |sol köşe − sağ köşe|
```

EAR, göz açıkken yaklaşık 0.25–0.35 olur ve kapanırken 0'a yaklaşır (Soukupová ve Čech, 2016). MAR esnemede 0.6'yı aşar.

### Kafa pozu

Genel bir 3B yüz modelindeki 6 nokta (burun ucu, çene, göz ve ağız köşeleri) `cv2.solvePnP` ile görüntüdeki
karşılıklarına eşlenir. Dönüş matrisi `cv2.RQDecomp3x3` ile Pitch (öne eğilme), Yaw (yana dönme) ve Roll açılarına ayrılır.

### Kişisel bazal profil

Kalibrasyonda 5 saniye boyunca toplanan değerlerin **medyanı** alınır. Bu sırada yapılan bir göz kırpma ortalamayı düşürür, medyanı etkilemez.
`EAR_base, MAR_base, Pitch_base, Yaw_base` sürücü adıyla JSON'a kaydedilir.

### PERCLOS

```
Göz kapalı  ⇔  EAR_EMA < 0.75 · EAR_base

            gözün kapalı olduğu süre (son 60 sn)
PERCLOS = ──────────────────────────────────────
                   pencere süresi
```

Hesap kare sayısıyla değil **süreyle ağırlıklıdır**, bu yüzden FPS dalgalansa da sonuç değişmez. İlk 15 sn'de PERCLOS etkisi
kademeli artar, böylece başlangıçtaki tek bir göz kırpma sahte alarm üretmez. Gürültü için EMA kullanılır: `y_t = 0.4·x_t + 0.6·y_(t−1)`.

### Yorgunluk risk skoru (0–100)

Her bileşen 0 (risk yok) ile 1 (tam risk) arasına kırpılır:

| Bileşen | Tanım | Tam risk noktası | Ağırlık |
|---|---|---|---|
| PERCLOS | PERCLOS / 0.30 | %30 kapalı | 0.45 |
| EAR düşüşü | (1 − EAR/EAR_base) / 0.40 | bazalın %60'ı | 0.20 |
| MAR (esneme) | (MAR − MAR_base) / (0.60 − MAR_base) | MAR = 0.60 | 0.15 |
| Pitch (baş düşmesi) | (ΔPitch − 5°) / 20° | bazalden 25° öne | 0.20 |

```
Yorgunluk = 100 · (0.45·PERCLOS + 0.20·EAR + 0.15·MAR + 0.20·Pitch)
Seviye: < 35 Düşük · 35–65 Orta · ≥ 65 Yüksek
```

### Dikkat dağınıklığı (0–100)

| Durum | Koşul (kişisel bazale göre) | Olay süresi |
|---|---|---|
| Aşağı bakma (öncelikli) | Pitch − Pitch_base > 20° | ≥ 2 sn |
| Yoldan göz ayırma | \|Yaw − Yaw_base\| > 25° | ≥ 2 sn |

```
Dikkat = 100 · (0.6 · min(kesintisiz süre / 5 sn, 1) + 0.4 · min(son 60 sn dağınık oranı / 0.30, 1))
```

Kısa ayna kontrolleri olay sayılmaz. Uzun bir bakış bir kez sayılır.

### Uyarılar ve vardiya önerisi

| Seviye | Koşul | Ses | Mesaj |
|---|---|---|---|
| Sarı | Yorgunluk Orta, dikkat Orta veya dikkat olayı | tek kısa bip | "Lütfen yola odaklanın" |
| Kırmızı | Yorgunluk Yüksek | 3'lü alarm | "Yorgunluk tespit edildi, mola verin" |
| Kırmızı | Dikkat Yüksek | 3'lü alarm | "Tehlikeli dikkat dağınıklığı, yola odaklanın" |

Bir seviyenin uyarıya dönüşmesi için **1.5 sn** kesintisiz sürmesi gerekir, bu anlık titremeleri eler. Aynı seviyedeki uyarı
sarıda 12 sn, kırmızıda 6 sn geçmeden tekrarlanmaz. Ses ayrı iş parçacığında çalar, kamera görüntüsü donmaz.

**Şoför Vardiya Değişimi Önerisi**, şu koşullardan biri oluşunca verilir:
kesintisiz sürüş **≥ 4.5 saat** (AB sürüş süresi sınırı) **veya** son 10 dk'da **≥ 3 kırmızı** **veya** **≥ 6 toplam** uyarı.
Demo için bu değerler `config.py` ya da notebook'taki `DEMO = True` ile küçültülür.

### Sürücü Güvenlik Karnesi (100 üzerinden)

```
Karne = 100 − Σ min(katsayı × gösterge, üst sınır)
```

| Gösterge | Katsayı | Üst sınır |
|---|---|---|
| Ortalama yorgunluk skoru | 0.5 | 30 |
| Kırmızı seviyede geçen süre (%) | 1.0 | 25 |
| Kırmızı uyarı sayısı | 5 | 20 |
| Sarı uyarı sayısı | 1.5 | 10 |
| Dikkat dağınıklığı olayı | 2 | 15 |

Not: **A** ≥ 85 güvenli · **B** ≥ 70 dikkat · **C** ≥ 50 mola önerilir · **D** < 50 şoför değişimi önerilir.

## Kurulum

Gereksinimler: Python 3.10–3.13 (64-bit) ve bir web kamerası. Geliştirme ve testler Windows 11 üzerinde yapıldı.

```bash
git clone https://github.com/cerenn1/surucu-yorgunluk-kds.git
cd surucu-yorgunluk-kds
python -m venv .venv
.venv\Scripts\activate          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

`models/face_landmarker.task` dosyası ilk çalıştırmada Google'ın sunucusundan otomatik indirilir (yaklaşık 3.7 MB).

## Kullanım

### Jupyter (önerilen)

```bash
jupyter notebook surucu_yorgunluk_sistemi.ipynb
```

| Bölüm | İçerik |
|---|---|
| 1 | Kurulum kontrolü ve model indirme |
| 2 | CLAHE karşılaştırması: normal, gece ve gece + CLAHE görüntüleri histogramlarıyla |
| 3–4 | Kişisel kalibrasyon ve kaydedilen profil |
| 5 | Yalnızca yorgunluk skoru (Faz 2) |
| 6 | **Tam sistem:** yorgunluk + dikkat + uyarılar + vardiya önerisi + CSV kaydı |
| 7 | Sürücü Güvenlik Karnesi ve zaman grafikleri |

### Python

```python
from src.phase1_app import run_phase1
from src.app import run_system
from src.report import load_log, scorecard, print_scorecard, plot_session

run_phase1("Ceren")                        # ilk kez: 5 sn kalibrasyon, profil kaydedilir
run_system("Ceren")                        # canlı izleme (dikkat, uyarı ve CSV kaydı açık)

df = load_log(run_system.last_log_path)
print_scorecard(scorecard(df), "Ceren")
plot_session(df)
```

`run_system(name, attention=True, alerts=True, log=True)` ile modüller ayrı ayrı açılıp kapatılabilir.

### Klavye kısayolları (kamera penceresinde)

| Tuş | İşlev |
|---|---|
| Q / ESC | Çıkış |
| N | Gece simülasyonu (parlaklık %30) |
| C | CLAHE aç/kapat |
| M | Yüz ağını göster/gizle |
| R | Yeniden kalibre et (kalibrasyon ekranında), skorları sıfırla (izleme ekranında) |

## Testler

Kamera gerektirmeyen 32 birim testi vardır. Zaman dışarıdan verildiği için senaryolar sahte veriyle simüle edilir:
uyanık sürücü, göz kırpma, uzun göz kapama, esneme ve baş düşmesi, ayna kontrolü, uzun yana veya aşağı bakış,
uyarı bekleme süreleri, vardiya önerisi, CSV yazımı ve karne.

```bash
python -m unittest discover -s tests -v
```

## Proje Yapısı

```
surucu-yorgunluk-kds/
├── src/
│   ├── config.py           # tüm eşikler ve ağırlıklar
│   ├── preprocessing.py    # CLAHE
│   ├── face_landmarks.py   # MediaPipe
│   ├── geometry.py         # EAR, MAR, kafa pozu
│   ├── calibration.py      # kişisel bazal profil
│   ├── fatigue.py          # PERCLOS + yorgunluk skoru
│   ├── attention.py        # dikkat dağınıklığı
│   ├── alerts.py           # uyarılar + vardiya önerisi
│   ├── session_log.py      # CSV kaydı
│   ├── report.py           # güvenlik karnesi + grafikler
│   ├── app.py              # tam sistem canlı uygulama (run_system)
│   ├── phase1_app.py       # kalibrasyon uygulaması (run_phase1)
│   ├── camera.py, ui.py    # kamera oturumu, HUD
│   └── phase2_app.py       # geriye uyumluluk
├── tests/                  # birim testleri
├── data/                   # driver_profiles.json (git dışı)
├── logs/                   # sürüş kayıtları (git dışı)
├── models/                 # face_landmarker.task (otomatik indirilir)
└── surucu_yorgunluk_sistemi.ipynb
```

## Gizlilik

Görüntü kaydedilmez. Yalnızca sayısal ölçümler CSV'ye yazılır. Sürücü profilleri ve sürüş kayıtları kişisel veri sayıldığı için
`.gitignore` ile depo dışında tutulur.

## Sınırlamalar

- Kamera kalibre edilmemiştir. Odak uzaklığı görüntü genişliğine eşit varsayılır, bu yüzden açılar yaklaşıktır. Kararlar mutlak açılara değil kişisel bazalden sapmaya dayanır.
- Güneş gözlüğü veya güçlü yan ışık göz noktalarının doğruluğunu düşürebilir.
- Eşikler literatür değerleri ve sınırlı sayıda kişiyle yapılan denemelerle seçilmiştir. Gerçek kullanımdan önce daha geniş bir sürücü grubuyla doğrulanmaları gerekir.
- Sistem bir **karar destek** aracıdır, sürücünün ve işletmenin sorumluluğunu ortadan kaldırmaz.

## Kaynaklar

- T. Soukupová, J. Čech, *Real-Time Eye Blink Detection using Facial Landmarks*, CVWW 2016.
- W. W. Wierwille ve diğ., *Research on Vehicle-Based Driver Status/Performance Monitoring* (PERCLOS), NHTSA, 1994.
- Google MediaPipe Face Landmarker: https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker
- (AB) 561/2006 sayılı Tüzük — sürüş ve dinlenme süreleri.
