# Doğrulama ve Test Matrisi

Bu belge, sistemin gerçek kamerayla **ne kadar doğru tespit yaptığını** ve **ne sıklıkla yanlış alarm verdiğini**
ölçmek için kullanılan test protokolüdür. Birim testleri (`tests/`, 65 test) algoritmanın mantığını sahte veriyle
doğrular. Bu matris ise gerçek kişi, kamera ve ışık koşullarındaki performansı ölçer.

`____` ile işaretli alanlar test sırasında doldurulur.

## 1. Test Ortamı

| Alan | Değer |
|---|---|
| Test tarihi | ____ |
| Test eden / denek sayısı | ____ |
| Bilgisayar, işlemci | ____ |
| Kamera (dahili / harici, çözünürlük) | ____ |
| Kameraya uzaklık (cm) | ____ |
| Ortalama FPS (ekranın sol üstü, PDF raporu) | ____ |
| Ortam ışığı (gündüz / iç mekân / loş) | ____ |
| Gözlük | yok / numaralı / güneş gözlüğü |
| Sürücü profili | `run_phase1` ile kalibre edildi mi: evet / hayır |

**Her oturumdan önce:** `run_system` başlayınca 3 saniyelik poz kalibrasyonunda kameraya düz bakın.
Senaryolar arasında `R` tuşuyla skorları ve poz bazalını sıfırlayabilirsiniz.

## 2. Ölçütler

| Ölçüt | Tanım |
|---|---|
| **TP** (doğru pozitif) | Senaryo olayı yapıldı ve sistem doğru uyarıyı / olayı verdi |
| **FN** (kaçırılan) | Olay yapıldı, sistem tepki vermedi |
| **FP** (yanlış alarm) | Olay yapılmadığı hâlde sistem uyarı / olay üretti |
| **Duyarlılık** (recall) | TP / (TP + FN): yapılan olayların yüzde kaçı yakalandı |
| **Kesinlik** (precision) | TP / (TP + FP): verilen uyarıların yüzde kaçı gerçekti |
| **Yanlış alarm / dk** | FP / normal sürüş süresi (dk). Sürücü konforunun ana göstergesi |
| **Gecikme** | Olayın başlangıcından uyarının duyulmasına kadar geçen süre (sn) |

**Sayım yöntemi:** Her senaryoyu ayrı bir `run_system` oturumu olarak çalıştırın. Oturum sonunda notebook
bölüm 7 veya PDF raporundaki sayaçlar (mikro uyku, esneme, dikkat olayı, uyarılar) sistemin tespit sayısını verir.

```
TP = min(tespit, denenen)        FP = max(tespit − denenen, 0) + yanlış türdeki tespitler
FN = denenen − TP
```

Tek tek kontrol için CSV'de olay anları `mikro_uyku_olay`, `esneme_olay`, `dikkat_olay` ve `uyari_tetik`
sütunlarında `1` olarak işaretlidir, zamanı `t_sn` sütunundadır.

### Otomatik sayım: G tuşu ile etiketleme (mikro uyku / göz kapama)

Elle saymak yerine gerçek durumu test sırasında işaretleyin:

1. `run_system` oturumunda gözünüzü kapatmaya başlarken **G**'ye basın, açınca tekrar **G**'ye basın.
   Etiket açıkken ekranın sol üstünde kırmızı **ETİKET: GÖZ KAPALI** rozeti görünür. Etiket CSV'nin `etiket` sütununa yazılır.
2. Etiket dışındaki sürede normal sürün. Bu sürede gelen her mikro uyku alarmı yanlış alarm (FP) sayılır.
3. Oturum sonunda notebook bölüm 9 (`src/evaluation.py`) şunları hesaplar:
   - **Olay düzeyi:** etiket aralığında (bitişten sonra `EVAL_TOLERANCE_SEC` = 1 sn tolerans) mikro uyku alarmı → TP,
     yoksa FN. Etiket dışındaki alarm → FP. Duyarlılık, kesinlik, F1, ortalama tespit gecikmesi ve yanlış alarm/dk.
     1.5 sn'den kısa etiketler tasarım gereği mikro uyku olamayacağı için değerlendirme dışıdır.
   - **Süre düzeyi:** sistemin `goz_kapali` kararı ile etiket süre ağırlıklı karşılaştırılır.
4. Çıktının son satırı sonuç matrisine (bölüm 4) doğrudan yapıştırılacak biçimdedir.

Bu yöntem S3, S9a ve S10 senaryoları için önerilir. Tuşa basma tepki süresi (~0.2–0.3 sn) gecikmeye eklenir.

## 3. Senaryo Protokolü

| # | Senaryo | Nasıl yapılır | Beklenen tepki | Tekrar |
|---|---|---|---|---|
| S1 | Normal sürüş | 5 dk düz bakın, doğal göz kırpın, arada aynalara 1 sn bakın | **Hiçbir uyarı yok** (yalnızca FP sayılır) | 1 × 5 dk |
| S2 | Hızlı göz kırpma | 20 kez bilinçli ama kısa göz kırpın | Mikro uyku **yok** | 20 |
| S3 | Göz kapama / mikro uyku | Gözleri 2–3 sn kapatın, 10 sn açık bekleyin | Kırmızı alarm + mikro uyku sayacı +1 | 10 |
| S4 | Göz kısma (uyuklama) | 60 sn gözleri yarı kapalı tutun | Yorgunluk skoru ≥ 35 (sarı), PERCLOS yükselir | 3 |
| S5 | Esneme | Doğal bir esneme yapın (ağız ≥ 1 sn açık), 20 sn bekleyin | Esneme sayacı +1 | 10 |
| S6 | Konuşma / gülme | 60 sn yüksek sesle konuşun, gülün | Esneme **yok** | 3 × 60 sn |
| S7 | Yana bakma | Başı yana çevirip 3 sn tutun | Sarı uyarı, dikkat olayı +1 | 10 |
| S8 | Aşağı bakma (telefon) | Kucağa / telefona 3 sn bakın | Sarı uyarı, dikkat olayı +1 | 10 |
| S9 | Gözlükle S3 + S5 | Numaralı gözlükle S3 ve S5'i tekrarlayın | S3 ve S5 ile aynı | 10 + 10 |
| S10 | Düşük ışık | Oda ışığını kapatın (veya `N` gece simülasyonu), S3'ü tekrarlayın | S3 ile aynı. Yüz kaybolursa "Ortam çok karanlık" yönlendirmesi | 10 |
| S11 | Yüz kaybı | Kameranın görüş alanından 5 sn çıkın | "Yüz algılanamıyor" sarı uyarısı (3 sn sonra) | 5 |
| S12 | Kamera kopması | Harici kamerayı çıkarıp 2 sn içinde takın (dahili kamerada atlayın) | Yeniden bağlanma mesajı, oturum devam eder | 3 |

## 4. Sonuç Matrisi

| # | Senaryo | Denenen | Tespit | TP | FN | FP | Duyarlılık | Kesinlik | Ort. gecikme (sn) | Not |
|---|---|---|---|---|---|---|---|---|---|---|
| S1 | Normal sürüş (5 dk) | 0 | ____ | – | – | ____ | – | – | – | FP/dk = ____ |
| S2 | Hızlı göz kırpma | 20 | ____ | – | – | ____ | – | – | – | |
| S3 | Mikro uyku | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S4 | Göz kısma | 3 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S5 | Esneme | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S6 | Konuşma / gülme | 0 | ____ | – | – | ____ | – | – | – | |
| S7 | Yana bakma | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S8 | Aşağı bakma | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S9a | Gözlük + mikro uyku | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S9b | Gözlük + esneme | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S10 | Düşük ışık + mikro uyku | 10 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | Yüz kaybı %: ____ |
| S11 | Yüz kaybı | 5 | ____ | ____ | ____ | ____ | ____ | ____ | ____ | |
| S12 | Kamera kopması | 3 | ____ | ____ | ____ | – | ____ | – | – | |

### Özet

| Ölçüt | Değer |
|---|---|
| Ortalama duyarlılık (S3, S5, S7, S8) | ____ |
| Ortalama kesinlik (S3, S5, S7, S8) | ____ |
| Normal sürüşte yanlış alarm / dk (S1) | ____ |
| En zayıf koşul ve olası nedeni | ____ |

## 5. Eşik Ayarı

Sonuçlar beklentiyi karşılamazsa yalnızca `src/config.py` değiştirilir:

| Sorun | Ayarlanacak parametre |
|---|---|
| Göz kırpma mikro uyku sayılıyor (S2 FP) | `MICROSLEEP_SEC` ↑ veya `EYE_CLOSED_RATIO` ↓ |
| Göz kapama kaçırılıyor (S3 FN) | `EYE_CLOSED_RATIO` ↑ (ör. 0.80) |
| Konuşma esneme sayılıyor (S6 FP) | `YAWN_MAR` ↑ veya `YAWN_MIN_SEC` ↑ |
| Esneme kaçırılıyor (S5 FN) | `YAWN_MAR` ↓ (ör. 0.40) |
| Ayna kontrolleri uyarı veriyor (S1 FP) | `AWAY_MIN_SEC` ↑ veya `YAW_AWAY_DEG` ↑ |
| Yana / aşağı bakış kaçırılıyor (S7/S8 FN) | `YAW_AWAY_DEG` / `PITCH_DOWN_DEG` ↓ |

Bir eşik değiştirilirse ilgili senaryolar yeniden koşulur ve tablo güncellenir.

## 6. Bilinen Ölçümler (geliştirme sırasında)

| Ölçüm | Önce | Sonra |
|---|---|---|
| Profildeki Yaw bazalı ile sürüş sırasında düz bakış farkı | 22–30° (eşik 25°, yanlış "yana bakma") | ~0° (oturum başı poz kalibrasyonu) |
| HUD çizimi (kare başına) | ~63 ms | ~7 ms (harf önbelleği) |
| Yüz ağı çizimi (kare başına) | ~23 ms | ~3 ms (tek `polylines`) |
| Kalibrasyon sırasında FPS | ~9 FPS (45 kare / 5 sn) | ____ (yeni kalibrasyonla ölçün) |
