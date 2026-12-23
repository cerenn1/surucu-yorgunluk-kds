# Kişiselleştirilmiş Şehirlerarası Otobüs Şoförü Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi

Web kamerasından gelen görüntüde sürücünün yüzünü izleyerek **yorgunluk** ve **dikkat dağınıklığını**
gerçek zamanlı ölçen, kısa sesli uyarılar veren ve gerektiğinde **şoför vardiya değişimi** öneren bir
karar destek sistemi. Oturum sonunda sürüş kaydından **100 üzerinden Sürücü Güvenlik Karnesi** ve tek tıkla
**PDF Sürücü Güvenlik Raporu** üretir.

Görüntü İşleme dersi projesidir. Model eğitilmez; MediaPipe'ın önceden eğitilmiş yüz modeli üzerine
geometrik ölçümler ve kişiselleştirilmiş eşikler kurulur.

**Amaç:** Şehirlerarası otobüs şoförünün uyuklamasını ve dikkat dağınıklığını kaza olmadan önce yakalamak, sürücüyü
kademeli uyarılarla kendine getirmek ve işletmeye mola/vardiya kararı için ölçülebilir veri sunmak.

## Proje Aşamaları

| Faz | Konu | Çıktı |
|---|---|---|
| 1 | Altyapı | Kamera, CLAHE, MediaPipe 478 nokta, EAR/MAR/baş pozu, 5 sn kişisel kalibrasyon (JSON profil) |
| 2 | Yorgunluk | EMA, PERCLOS, 0–100 yorgunluk risk skoru |
| 3 | Dikkat | Yana/aşağı bakma olayları, 0–100 dikkat skoru |
| 4 | Uyarılar | Sarı/kırmızı uyarı, sesli mesaj, vardiya önerisi |
| 5 | Kayıt ve karne | CSV sürüş kaydı, 100 üzerinden Sürücü Güvenlik Karnesi, zaman grafikleri |
| 6 | Dokümantasyon | README, kod temizliği |
| 7 | Teslim öncesi | Oturum başı poz kalibrasyonu, mikro uyku/esneme olayları, hata yönetimi, performans (~9 → 31 FPS), PDF rapor, doğrulama protokolü |
| 8 | Doğrulama ve filo | `G` etiketiyle otomatik TP/FP/FN, Streamlit filo paneli, HUD okunurluğu |
| 9 | Ses ve karar | Türkçe ses (Tolga), 3 aşamalı alarm, seviyeye göre mola mesajları, kademeli vardiya önerisi, önlem planı |

Ayrıntılı ilerleme ve kararlar: [PROJE_DURUMU.md](PROJE_DURUMU.md).

## Öne Çıkanlar

- **Kişiselleştirme:** Her sürücünün kendi normal göz açıklığı ve baş duruşu 5 saniyede ölçülür. Tüm
  eşikler bu kişisel bazal değere göre çalışır. Böylece göz yapısı farklı sürücüler haksız yere uyarı almaz.
- **Oturum başı poz kalibrasyonu:** Kamera ya da oturuş her sürüşte değişebildiği için baş pozu bazalı her
  oturumun ilk 3 saniyesinde yeniden ölçülür.
- **Olay tabanlı tespit:** Mikro uyku (≥ 1.5 sn göz kapalı) bekleme olmadan kırmızı alarm verir. Esnemeler sayılır.
- **Gece sürüşü:** CLAHE ile karanlık kabinde göz/ağız bölgesinin kontrastı korunur.
- **Müziksiz, otomotiv tipi uyarılar:** kısa bip/alarm ve tek cümlelik sesli mesaj.
- **Kayıt ve rapor:** her oturum CSV'ye yazılır. Oturum sonunda PDF rapor otomatik oluşur, Jupyter'de karne ve
  zaman grafikleri incelenir.
- **Filo / yönetici paneli:** `streamlit run dashboard.py` ile tüm sürüşlerin karneleri, riskli saatler, olay
  dağılımı ve tek tıkla PDF indirme tek ekranda.
- **Ölçülebilir doğruluk:** test sırasında `G` tuşuyla gerçek göz kapama işaretlenir, TP/FP/FN otomatik hesaplanır.
  `G` yalnızca test/doğrulama aracıdır (bkz. Klavye kısayolları), sürücü için değildir.
- **Kademeli alarm ve Türkçe ses:** Gözler kapalı kaldıkça alarm şiddetlenir ve aralıksız alarma döner. Gözler
  açılınca hemen susar. Sesli mesajlar Windows'un Türkçe sesiyle (Microsoft Tolga) çevrimdışı okunur.
- **Dayanıklılık:** Kamera açılmazsa ya da koparsa, model inmezse veya yüz kaybolursa program çökmez, anlaşılır
  Türkçe mesaj ve yönlendirme verir.

## Mimari

```
Kamera ─► Ön İşleme ─► Yüz Ağı ─► Öznitelikler ─► Kişisel Bazal ─► Skorlar ─► Karar ─► Kayıt/Rapor
          CLAHE         MediaPipe   EAR · MAR        Kalibrasyon      Yorgunluk   Uyarı    CSV
          (LAB-L)       478 nokta   Pitch · Yaw      (JSON profil)    Dikkat      Vardiya  Karne · PDF
```

| Katman | Modül | Görev |
|---|---|---|
| Ön işleme | `src/preprocessing.py` | CLAHE (yalnızca LAB uzayının L kanalı), gece simülasyonu |
| Yüz ağı | `src/face_landmarks.py` | MediaPipe Face Landmarker, 478 nokta, VIDEO modu |
| Öznitelikler | `src/geometry.py` | EAR, MAR, solvePnP ile Pitch / Yaw / Roll |
| Kalibrasyon | `src/calibration.py` | 5 sn medyan tabanlı bazal profil, oturum başı 3 sn poz kalibrasyonu, `data/driver_profiles.json` |
| Yorgunluk | `src/fatigue.py` | EMA filtresi, PERCLOS, mikro uyku ve esneme olayları, 0–100 yorgunluk risk skoru |
| Dikkat | `src/attention.py` | Yoldan göz ayırma, aşağı bakma, 0–100 dikkat skoru |
| Karar | `src/alerts.py` | Sarı/kırmızı uyarılar, ses, vardiya değişimi önerisi |
| Kayıt | `src/session_log.py` | `logs/surus_<sürücü>_<tarih>.csv` |
| Rapor | `src/report.py` | Güvenlik karnesi ve zaman grafikleri |
| PDF rapor | `src/pdf_report.py` | 3 sayfalık PDF Sürücü Güvenlik Raporu (matplotlib `PdfPages`, ek paket yok) |
| Doğrulama | `src/evaluation.py` | `G` etiketlerinden mikro uyku TP/FP/FN, duyarlılık, kesinlik, gecikme, yanlış alarm/dk |
| Filo verisi | `src/fleet.py`, `src/dashboard_charts.py` | Tüm oturumların karnesi, süzgeçler, saatlik risk; panel grafikleri |
| Filo paneli | `dashboard.py` | Streamlit yönetici arayüzü (yalnızca sunum; hesaplar `src/fleet.py`'de) |
| Canlı uygulama | `src/app.py` | `run_system()`: tüm katmanları birleştiren döngü, HUD panelleri, uç durum yönetimi |
| Kalibrasyon uygulaması | `src/phase1_app.py` | `run_phase1()`: ilk 5 sn kişisel profil ölçümü |
| Arayüz yardımcıları | `src/ui.py`, `src/camera.py` | Harf önbellekli hızlı Türkçe metin çizimi, güvenli kamera oturumu ve yeniden bağlanma |
| Ayarlar | `src/config.py` | Tüm eşikler, ağırlıklar ve süreler tek dosyada |

### Canlı akış (`src/app.py` → `run_system`)

```
Profil yükle ─► [3 sn poz kalibrasyonu] ─► İzleme döngüsü ──────────────────────────► Oturum sonu
                  S: atla · R: yeniden       │ yüz var : skorlar → uyarı → CSV satırı      │ CSV kapanır
                                             │ yüz yok : ≥ 3 sn → "Yüz algılanamıyor"      │ PDF rapor
                                             │ kamera koptu : 3 sn sonra yeniden bağlan    │ (logs/)
                                             └ HUD: risk · dikkat · uyarı bandı · FPS ─────┘
```

Notebook (`surucu_yorgunluk_sistemi.ipynb`) bu modüllerin ince bir sunum katmanıdır. Her bölüm `src/` içindeki tek
bir fonksiyonu çağırır (`run_phase1`, `run_system`, `scorecard`, `plot_session`, `create_pdf_report`), algoritma kodu
notebook'ta tekrarlanmaz. `%autoreload 2` sayesinde `src/` değişiklikleri çekirdeği yeniden başlatmadan yüklenir.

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

**Oturum başı poz kalibrasyonu:** Göz yapısı değişmez ama kamera açısı ve oturuş değişir. Gerçek kayıtlarda profildeki
Yaw_base +13.7° iken iki gün sonra düz bakan sürücünün Yaw değeri −8°…−16° ölçüldü. Fark 25°'lik eşiği aşıyordu, yani
düz bakış "yana bakma" sayılıyordu. Bu yüzden her oturumun ilk 3 saniyesinde yalnızca Pitch/Yaw/Roll bazalı yeniden
ölçülür (medyan). Baş ±6°'den fazla oynarsa ölçüm tekrarlanır.

### PERCLOS

```
Göz kapalı  ⇔  EAR_EMA < 0.75 · EAR_base

            gözün kapalı olduğu süre (son 60 sn)
PERCLOS = ──────────────────────────────────────
                   pencere süresi
```

Hesap kare sayısıyla değil **süreyle ağırlıklıdır**, bu yüzden FPS dalgalansa da sonuç değişmez. İlk 15 sn'de PERCLOS etkisi
kademeli artar, böylece başlangıçtaki tek bir göz kırpma sahte alarm üretmez. Gürültü için EMA kullanılır: `y_t = 0.4·x_t + 0.6·y_(t−1)`.

### Mikro uyku ve esneme olayları

PERCLOS 60 saniyelik bir ortalamadır. Tek bir 2 saniyelik göz kapanması bu ortalamada erir, oysa en tehlikeli andır.
Bu yüzden iki olay ayrıca izlenir:

| Olay | Koşul | Sonuç |
|---|---|---|
| **Mikro uyku** | Göz kesintisiz **≥ 1.5 sn** kapalı | Seviye anında Yüksek, bekleme ve tekrar sınırı olmadan kırmızı alarm |
| **Esneme** | MAR ≥ 0.50, en az 1 sn (histerezis: MAR < 0.35 olunca biter) | Sayılır. Son 5 dk'da ≥ 3 esneme → seviye en az Orta |

Konuşmada MAR genelde 0.1–0.3 aralığında ve kısa sürelidir, bu yüzden esneme sayılmaz. Her kesintisiz olay bir kez sayılır.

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
| Sarı | Yorgunluk Orta | tek kısa bip | "Yorgunluk tespit edildi, en geç 30 dakika içinde en yakın güvenli yerde mola verin" |
| Sarı | Dikkat Orta veya dikkat olayı | tek kısa bip | "Lütfen yola odaklanın" |
| Kırmızı | Yorgunluk Yüksek | 3'lü alarm | "Yüksek yorgunluk, en yakın güvenli yerde hemen mola verin" |
| Kırmızı | Dikkat Yüksek | 3'lü alarm | "Tehlikeli dikkat dağınıklığı, yola odaklanın" |
| Kırmızı (anında) | Mikro uyku | 3'lü alarm → kademeli alarm | "Uyuklama tespit edildi, gözlerinizi açın ve ilk güvenli yerde durun" |
| Sarı | Yüz ≥ 3 sn görülemedi | tek kısa bip | "Yüz algılanamıyor, lütfen yola bakın" |

Sarı seviyenin uyarıya dönüşmesi için **1.5 sn**, kırmızının **0.75 sn** kesintisiz sürmesi gerekir. Bu anlık titremeleri eler. Aynı seviyedeki uyarı
sarıda 12 sn, kırmızıda 6 sn geçmeden tekrarlanmaz. Mikro uyku ve yüz kaybı kendi süre şartlarıyla doğrulandığı için bu
beklemeye tabi değildir.

**Ses sırası ve gecikme:** Bip, ayrı bir kanalda beklemeden çalar ve kırmızı uyarı, bekleyen sarıyı geçer.
Sesli mesaj bip bittikten sonra okunur ve yeni bir mesaj eskisini keser. Türkçe ses (Microsoft Tolga, OneCore)
oturum başında bir kez hazırlanır (~0.3 sn). Kurulu değilse pyttsx3 sesine düşülür. Kamera görüntüsü donmaz.

**Kademeli alarm (mikro uyku):** Gözler kapalı kaldıkça alarm şiddetlenir.

| Aşama | Ne zaman | Ses |
|---|---|---|
| 1 | Mikro uyku başladı (göz ≥ 1.5 sn kapalı) | Orta şiddet (genlik 0.40), 200 ms bip / 600 ms ara + sesli mesaj |
| 2 | +1.5 sn sonra hâlâ kapalı | Yüksek şiddet (0.70), 150 ms bip / 150 ms ara |
| 3 | +3 sn sonra hâlâ kapalı | En yüksek şiddet (1.0), aralıksız düz ton |

Üç aşamada da aynı sabit frekanslı (1000 Hz) kokpit bip tonu kullanılır, siren dalgalanması yoktur. Aşama
arttıkça yalnızca şiddet artar ve bipler arasındaki ara kısalır.

**Konuşma kuralları (Tolga):**
- Aynı sesli mesaj 20 sn içinde tekrar okunmaz.
- Gözler açılınca ya da uyarı seviyesi düşünce bekleyen ve süren konuşma kesilir.
- Kırmızı uyarıdan (ör. mikro uyku) çıkınca **15 sn** boyunca daha düşük seviyenin mesajı okunmaz, yalnızca bip
  çalar ve ekranda yazar. Göz açıldığında PERCLOS hâlâ yüksek olduğu için seviye sarıya düşer; sürücü üst üste
  konuşma duymaz.

`winsound.Beep` ses şiddetini değiştiremediği için alarm sesleri `numpy` + `wave` ile bellekte WAV olarak üretilir.
Python, bellekteki sesi eşzamansız çalamadığından WAV'lar geçici klasöre yazılır. Dosya adı içeriğin özetini
taşır (`alarm_<aşama>_<özet>.wav`) ve eski dosyalar silinir; ses değişirse eski bir ses asla çalınmaz.
`PlaySound(SND_ASYNC | SND_LOOP)` ile döngüde çalınır. Genlik, sistem ses düzeyine göre bağıldır.
Gözler açılınca, `R` ya da `Q` ile `SND_PURGE` sesi hemen keser. Bu çağrılar ayrı bir iş parçacığında yapılır,
böylece kamera görüntüsü takılmaz. Yüz kameradan kaybolursa (baş düşmüş
olabilir) süren alarm kesilmez. Aşama arttıkça ekran kenarlığı da kalınlaşır.

**Kademeli vardiya önerisi:** İki şoförlü şehirlerarası otobüste vardiya saatleri bellidir, anında değişim her
zaman mümkün değildir. Bu yüzden öneri, son 10 dk'daki uyarılara göre kademelenir:

| Kademe | Koşul (son 10 dk) | Öneri |
|---|---|---|
| 1 | ≥ 2 kırmızı veya ≥ 3 uyarı | "Kısa mola / sürücü takibi önerilir" |
| 2 | ≥ 3 kırmızı veya ≥ 6 uyarı | "İlk güvenli durakta dinlenme ve yedek şoför hazırlığı önerilir" |
| 3 | ≥ 5 kırmızı, ≥ 2 mikro uyku veya kesintisiz sürüş ≥ 4.5 saat | "Şoför değişimi önerilir" |

Kademe yükselince öneri hemen duyurulur. Kademe CSV'de `vardiya_kademe` sütununa yazılır. Karnedeki
"şoför değişimi önerildi" bilgisi yalnızca kademe 3'te EVET olur.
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
| Mikro uyku | 10 | 30 |
| Esneme | 1 | 5 |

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
| 6 | **Tam sistem:** poz kalibrasyonu + yorgunluk + dikkat + uyarılar + vardiya önerisi + CSV kaydı + otomatik PDF |
| 7 | Sürücü Güvenlik Karnesi ve zaman grafikleri |
| 8 | PDF Sürücü Güvenlik Raporu: istenen kayıttan yeniden üretir ve açar |
| 9 | Otomatik doğrulama: `G` etiketli oturumdan TP/FP/FN ve `DOGRULAMA.md` satırı |

### Python

```python
from src.phase1_app import run_phase1
from src.app import run_system
from src.report import load_log, scorecard, print_scorecard, plot_session
from src.pdf_report import create_pdf_report

run_phase1("Ceren")                        # ilk kez: 5 sn kalibrasyon, profil kaydedilir
run_system("Ceren")                        # canlı izleme; bitince CSV + PDF rapor logs/ altında

df = load_log(run_system.last_log_path)
print_scorecard(scorecard(df), "Ceren")
plot_session(df)
create_pdf_report(run_system.last_log_path, "Ceren")   # herhangi bir kayıttan PDF
```

`run_system(name, attention=True, alerts=True, log=True, pose_recal=True)` ile modüller ayrı ayrı açılıp kapatılabilir.
Otomatik PDF üretimi `config.PDF_AUTO_REPORT` ile kapatılabilir.

### PDF Sürücü Güvenlik Raporu

Oturum bitince `logs/surus_<sürücü>_<tarih>_rapor.pdf` oluşturulur:

- **Sayfa 1:** sürücü, oturum zamanı ve süresi; 100 üzerinden puan ve not (A–D); olay özeti (mikro uyku, esneme,
  dikkat dağınıklığı, kırmızı/sarı uyarı, yüz görülemeyen süre, ortalama FPS, vardiya önerisi); puan dökümü; öneriler.
- **Sayfa 2:** ileriye yönelik önlem planı: yüksek riskli an özeti (en yüksek skor anı, en yoğun dakika),
  mikro uykuların görüldüğü saat dilimi, nota göre mola/vardiya planı, öneri kademesi, bir sonraki sürüş için
  aksiyonlar. Aynı plan filo panelinde oturum detayında da görünür.
- **Sayfa 3:** zaman grafikleri: yorgunluk ve dikkat skorları ile uyarı anları, PERCLOS/EAR ile mikro uyku ve
  esneme işaretleri, baş açıları ile dikkat olayları.

### Filo / Yönetici Paneli (Streamlit)

```bash
streamlit run dashboard.py
```

Tarayıcıda `http://localhost:8501` açılır. `logs/` altındaki tüm sürüş kayıtları okunur:

| Bölüm | İçerik |
|---|---|
| Süzgeçler | Sürücü ve tarih aralığı, **Yenile** (yeni kayıtları okur) |
| Özet | Oturum sayısı, toplam sürüş, ortalama karne, mikro uyku, vardiya önerisi alan oturum, en riskli saat |
| Sürüş karneleri | Oturum başına puan çubuğu, not (A–D), olay ve uyarı sayıları |
| Olay dağılımı ve karne trendi | Mikro uyku / esneme / dikkat dağınıklığı toplamları; oturumlara göre karne |
| Riskli saatler | Günün saatine göre olaylar (türe göre) ve ortalama yorgunluk skoru, tablo görünümü |
| Oturum detayı | Seçilen oturumun zaman grafikleri ve **PDF Sürücü Güvenlik Raporu indir** butonu |

Başka bir kayıt klasörü için: `KDS_LOG_DIR=yol/logs streamlit run dashboard.py` (Windows PowerShell:
`$env:KDS_LOG_DIR="yol\logs"; streamlit run dashboard.py`). Okunamayan kayıtlar atlanır ve adları uyarı olarak gösterilir.

### Vardiya değişiminde yeni şoför

Sistem yüz tanıma yapmaz. Profil `run_system("Ad")` başında adla yüklenir. Oturum ortasında şoför değişirse
yeni şoför, eskisinin göz/ağız bazalıyla izlenir; `R` yalnızca baş pozunu yeniler. Doğru kullanım: `Q` ile
oturumu kapatın (eski şoförün CSV ve PDF raporu ayrı kalır), yeni şoför için ilk kez `run_phase1("YeniAd")`,
ardından `run_system("YeniAd")`. Profiller ve kayıtlar ada göre ayrıdır, birbirine karışmaz.

### Hata ve uç durumlar

| Durum | Sistem davranışı |
|---|---|
| Kamera açılamıyor | Çökmez. Olası nedenler ve çözümler listelenir (başka uygulama, Windows izni, `CAMERA_INDEX`) |
| Kamera sürüş sırasında koptu | 3 sn sonra bir kez yeniden bağlanmayı dener, olmazsa oturumu kayıtları koruyarak kapatır |
| Model indirilemedi / bozuk | Elle indirme adresi ve dosya yolu gösterilir. Yarım inen dosya modeli bozmaz |
| Yüz algılanamıyor | Ekranda uyarı. 3 sn'yi geçerse sesli sarı uyarı ve kayıt. Ortam karanlıksa "kabin ışığını açın" yönlendirmesi |
| Kayıtlı profil yok | `run_phase1` ile kalibrasyon yapılması istenir |
| Hiç ölçüm yapılmadı | Boş CSV dosyası bırakılmaz |

### Klavye kısayolları (kamera penceresinde)

| Tuş | İşlev |
|---|---|
| Q / ESC | Çıkış |
| N | Gece simülasyonu (parlaklık %30) |
| C | CLAHE aç/kapat |
| M | Yüz ağını göster/gizle |
| R | Kalibrasyon ekranında yeniden kalibre eder. İzleme ekranında poz kalibrasyonunu tekrarlar ve skorları sıfırlar |
| S | Oturum başı poz kalibrasyonunu atlar (kayıtlı bazal kullanılır) |
| G | **Yalnızca test/doğrulama:** testi yapan kişi "şu an gerçekten göz kapatıyorum" diye işaretler (bas: başla, tekrar bas: bitir). Üst şeritte kırmızı rozet çıkar ve etiket CSV'ye yazılır. Uyarı ya da alarm üretmez, tespiti etkilemez. Gerçek sürüşte kullanılmaz; `src/evaluation.py`'ye doğru yanıtı (ground truth) verir |

## Testler

Kamera gerektirmeyen **104 test** vardır. Zaman dışarıdan verildiği için senaryolar sahte veriyle simüle edilir:

- **Algoritma:** uyanık sürücü, göz kırpma, mikro uyku, esneme ve konuşma, baş düşmesi, ayna kontrolü, uzun yana
  veya aşağı bakış, kişiselleştirme, poz kalibrasyonu.
- **Karar ve kayıt:** uyarı bekleme ve tekrar süreleri, kademeli alarmın aşamaları, ses şiddeti, frekansı ve sürekliliği ile susması, ses kanalının
  beklemeden çalması (taklit `winsound`), Türkçe ses seçimi, yüz kaybı uyarısı, vardiya önerisi, CSV yazımı, karne,
  eski kayıtlarla uyumluluk, PDF rapor.
- **Dayanıklılık:** kamera açılamaması, model indirilememesi veya bozuk olması, eksik profil.
- **Uçtan uca:** canlı döngü sahte kamera ve sahte saatle çalıştırılır. Poz kalibrasyonu, yüz kaybı, mikro uyku,
  kamera kopması ve yeniden bağlanma, `G` etiketiyle otomatik TP/FP/FN ve otomatik PDF bu test içinde doğrulanır.
- **Panel:** filo veri katmanı (süzgeçler, saatlik risk, bozuk kayıt), grafik renkleri ve Streamlit paneli
  (`streamlit.testing.AppTest` ile tarayıcısız çalıştırma; streamlit kurulu değilse atlanır).

```bash
python -m unittest discover -s tests -v
```

## Doğrulama

Gerçek kamera ve kişiyle doğruluk ölçümü için 12 senaryoluk protokol ve sonuç matrisi
[docs/DOGRULAMA.md](docs/DOGRULAMA.md) dosyasındadır. Senaryolar: normal sürüş, göz kırpma, mikro uyku, göz kısma,
esneme, konuşma, yana ve aşağı bakma, gözlük, düşük ışık, yüz kaybı, kamera kopması. Her senaryo için TP/FP/FN,
duyarlılık, kesinlik, yanlış alarm/dk ve gecikme hesaplanır. Mikro uyku senaryolarında sayım `G` tuşuyla etiketleme
ve `src/evaluation.py` (notebook bölüm 9) sayesinde otomatiktir.

**Sonuçlar (23.12.2026, 1 denek, dahili kamera):**

| Ölçüm | Sonuç |
|---|---|
| S3 mikro uyku (`G` etiketli, otomatik) | TP 2 · FN 0 · FP 3 · duyarlılık %100 · kesinlik %40 · gecikme 2.19 sn |
| S3 yorumu | 3 FP anında EAR 0.05–0.09 ve göz 1.5–2.6 sn kapalıydı; büyük olasılıkla etiketlenmemiş gerçek kapanmalar |
| Esneme, konuşma filtresi, yüz kaybı (sesli), uyarılar, vardiya önerisi | Canlıda çalıştığı gözlendi (konuşmada MAR en çok 0.42 < 0.50 eşik) |
| FPS | 10–17 canlı izleme, en iyi ölçüm 31.1 |

Ayrıntılar ve CSV incelemesi `docs/DOGRULAMA.md` bölüm 4.1–4.2'dedir.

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
│   ├── pdf_report.py       # PDF Sürücü Güvenlik Raporu
│   ├── evaluation.py       # G etiketlerinden otomatik TP/FP/FN
│   ├── fleet.py            # filo paneli veri katmanı
│   ├── dashboard_charts.py # filo paneli grafikleri
│   ├── app.py              # tam sistem canlı uygulama (run_system)
│   ├── phase1_app.py       # kalibrasyon uygulaması (run_phase1)
│   ├── camera.py, ui.py    # kamera oturumu, HUD
│   └── phase2_app.py       # geriye uyumluluk
├── dashboard.py            # Streamlit Filo / Yönetici Paneli
├── tests/                  # birim, dayanıklılık, uçtan uca ve panel testleri
├── docs/DOGRULAMA.md       # doğrulama protokolü ve sonuç matrisi
├── data/                   # driver_profiles.json (git dışı)
├── logs/                   # sürüş kayıtları ve PDF raporlar (git dışı)
├── models/                 # face_landmarker.task (otomatik indirilir)
└── surucu_yorgunluk_sistemi.ipynb
```

## Gizlilik

Görüntü kaydedilmez. Yalnızca sayısal ölçümler CSV'ye yazılır. Sürücü profilleri ve sürüş kayıtları kişisel veri sayıldığı için
`.gitignore` ile depo dışında tutulur.

## Sınırlamalar

- Kamera kalibre edilmemiştir. Odak uzaklığı görüntü genişliğine eşit varsayılır ve genel bir 3B yüz modeli kullanılır, bu yüzden açılar yaklaşıktır. Kararlar mutlak açılara değil, her oturum başında tazelenen kişisel bazalden sapmaya dayanır.
- Güneş gözlüğü veya güçlü yan ışık göz noktalarının doğruluğunu düşürebilir.
- Eşikler literatür değerleri ve sınırlı sayıda kişiyle yapılan denemelerle seçilmiştir. Gerçek kullanımdan önce daha geniş bir sürücü grubuyla doğrulanmaları gerekir.
- Sistem bir **karar destek** aracıdır, sürücünün ve işletmenin sorumluluğunu ortadan kaldırmaz.

## Gelecek Çalışmalar

- Kafa pozunu genel 3B model + `solvePnP` yerine MediaPipe'ın yüz dönüşüm matrisinden almak (daha kararlı Roll/Yaw).
- Göz kırpma hızı ve kırpma süresi gibi ek özellikler, hazır veri setleriyle (NTHU-DDD, DROZY) eğitilmiş bir sınıflandırıcı.
- Kızılötesi (IR) kamerayla gece testi ve güneş gözlüğü desteği.

## Kaynaklar

- T. Soukupová, J. Čech, *Real-Time Eye Blink Detection using Facial Landmarks*, CVWW 2016.
- W. W. Wierwille ve diğ., *Research on Vehicle-Based Driver Status/Performance Monitoring* (PERCLOS), NHTSA, 1994.
- Google MediaPipe Face Landmarker: https://ai.google.dev/edge/mediapipe/solutions/vision/face_landmarker
- (AB) 561/2006 sayılı Tüzük — sürüş ve dinlenme süreleri.
