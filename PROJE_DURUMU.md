# PROJE_DURUMU — Takip ve Hafıza Dosyası

> Her faz/commit sonunda güncellenir. Yeni bir oturuma başlarken önce bu dosya okunur.

**Proje:** Kişiselleştirilmiş Şehirlerarası Otobüs Şoförü Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi
**Repo:** https://github.com/cerenn1/surucu-yorgunluk-kds (dal: `main`)
**Ortam:** Python + `.venv` (üst klasörde), Jupyter Notebook, OpenCV, MediaPipe Face Landmarker

## Genel Durum

| Faz | Konu | Durum |
|-----|------|-------|
| 1 | Altyapı: CLAHE, MediaPipe Face Mesh (478 nokta), kalibrasyon, JSON profil | ✅ Tamamlandı |
| 2 | PERCLOS + EAR/MAR/Pitch birleşik 0–100 Yorgunluk Risk Skoru | ✅ Tamamlandı |
| 3 | Pitch/Yaw ile dikkat dağınıklığı tespiti | ✅ Tamamlandı |
| 4 | Sesli uyarılar (müziksiz) + Şoför Vardiya Değişimi Önerisi | ✅ Tamamlandı |
| 5 | CSV loglama + Sürücü Güvenlik Karnesi (Jupyter) | ✅ Tamamlandı |
| 6 | README.md + son kod temizliği | ✅ Tamamlandı |
| 7 | Teslim öncesi iyileştirmeler (analiz → poz kalibrasyonu, mikro uyku/esneme, hata yönetimi, performans, PDF rapor, doğrulama) | ✅ Kod + testler tamam, kamerayla deneme ve doğrulama sayıları kullanıcıda |
| 8 | Son gün: HUD şeridi, `G` etiketleme + otomatik TP/FP/FN, Streamlit filo paneli, PDF öneri metni düzeltmesi | ✅ Tamamlandı, kamerayla doğrulandı |
| 9 | Ses ve uyarı iyileştirmeleri: Türkçe ses, kademeli alarm (sabit ton), yönlendirici mesajlar, kademeli vardiya önerisi, önlem planı | ✅ Kod + testler tamam (104 test); Tolga, yeni mesaj ve kalın çerçeve canlıda doğrulandı |

## Faz 1 — Tamamlanan Altyapı

- [x] Kamera oturumu (`src/camera.py`) ve Türkçe karakter destekli HUD (`src/ui.py`, Pillow)
- [x] CLAHE ile ışık normalizasyonu + gece simülasyonu (`src/preprocessing.py`)
- [x] MediaPipe Face Landmarker, 478 nokta (`src/face_landmarks.py`); model `model_asset_buffer` ile
      yüklenir, böylece "Masaüstü" gibi Türkçe karakterli yollarda çalışır
- [x] EAR, MAR ve solvePnP ile Pitch/Yaw/Roll (`src/geometry.py`)
- [x] 5 sn kişisel kalibrasyon (medyan tabanlı) ve `data/driver_profiles.json` profil deposu (`src/calibration.py`)
- [x] Canlı uygulama: `src/phase1_app.py` → `run_phase1(driver_name)`
- [x] Tüm eşikler tek dosyada: `src/config.py`

## Faz 2 — PERCLOS ve Yorgunluk Risk Skoru

- [x] EMA filtresi (`EMAFilter`, α = `config.EMA_ALPHA`)
- [x] PERCLOS: son 60 sn, süre-ağırlıklı, kapalı ⇔ EAR < 0.75·EAR_base (`PerclosTracker`)
- [x] 0–100 risk skoru: 0.45·PERCLOS + 0.20·EAR + 0.15·MAR + 0.20·Pitch; seviyeler <35 / 35–65 / ≥65 (`FatigueMonitor`)
- [x] Canlı HUD (şimdi `src/app.py`; `run_phase2(driver_name)` geriye uyumlu), notebook bölüm 5
- [x] Birim testler (`tests/test_fatigue.py`)

## Faz 3 — Dikkat Dağınıklığı (`src/attention.py`)

- [x] Yoldan göz ayırma: |Yaw − Yaw_base| > 25° ve ≥ 2 sn
- [x] Aşağı bakma: Pitch − Pitch_base > 20° ve ≥ 2 sn (yana bakmaya göre öncelikli)
- [x] Olay sayımı (her uzun bakış bir kez sayılır), son 60 sn dağınıklık oranı
- [x] Dikkat skoru 0–100 = 100·(0.6·anlık süre/5 sn + 0.4·60 sn oranı/%30)
- [x] HUD paneli: `run_phase2(name, attention=True)`
- [x] Testler (`tests/test_attention.py`)
- [x] Kamerayla elle deneme (kullanıcı, tüm senaryolar başarılı)

## Faz 4 — Uyarılar ve Vardiya Önerisi (`src/alerts.py`)

- [x] Sarı: tek bip + "Lütfen yola odaklanın" · Kırmızı: 3'lü alarm + "Yorgunluk tespit edildi, mola verin"
- [x] Müzik yok; `winsound` bip + `pyttsx3` kısa ses, ayrı iş parçacığında (kamera donmaz)
- [x] Titreme önleme (seviye ≥ 1.5 sn) ve cooldown (sarı 12 sn, kırmızı 6 sn)
- [x] Şoför Vardiya Değişimi Önerisi: sürüş ≥ 4.5 saat **veya** 10 dk içinde ≥ 3 kırmızı / ≥ 6 toplam uyarı
      (demo için `config.SHIFT_*` küçültülür; notebook bölüm 6'da `DEMO = True`)
- [x] HUD: renkli kenarlık + uyarı bandı + vardiya önerisi kutusu: `run_phase2(name, alerts=True)`
- [x] Testler (`tests/test_alerts.py`, sahte ses backend'iyle)
- [x] Kamerayla elle deneme (sarı/kırmızı bant, sesler ve vardiya önerisi doğrulandı)

## Faz 5 — Kayıt ve Güvenlik Karnesi

- [x] `src/session_log.py`: `logs/surus_<sürücü>_<tarih>.csv`, 0.5 sn aralık + uyarı/olay anları, her satır flush
- [x] `src/report.py`: 100 üzerinden karne (A/B/C/D), ceza katsayıları `config.SCORE_PENALTY`
- [x] Zaman grafikleri: skorlar + uyarı işaretleri, PERCLOS/EAR, Pitch/Yaw + dikkat olayları
- [x] Canlı döngüde kayıt: `run_phase2(name, alerts=True, log=True)`; notebook bölüm 6–7
- [x] Testler (`tests/test_session_log.py`)
- [x] Gerçek bir oturumla karne/grafik kontrolü

## Faz 6 — README ve Son Temizlik

- [x] HUD: "PERCLOS ısınıyor" yazısına yarı saydam koyu kutu
- [x] HUD: sağ panellerde koyu zemin + konturlu (siyah dış çizgili) uyarı yazıları; bileşen etiketleri 2×2 ızgara
- [x] Kod temizliği: canlı uygulama `src/app.py` → `run_system(name, attention=True, alerts=True, log=True)`;
      HUD renkleri `src/ui.py`'de; `src/phase2_app.py` yalnızca geriye uyumluluk; sürüm 1.0.0
- [x] Notebook bölüm 6–7 `run_system` kullanıyor; karne hücresi tek başına çalışabiliyor
- [x] `requirements.txt` gözden geçirildi (Python 3.13, paket açıklamaları, winsound notu)
- [x] README.md: formüller, mimari, kurulum, kullanım, kısayollar, testler, gizlilik, sınırlamalar, kaynaklar

## Faz 7 — Teslim Öncesi İyileştirmeler (22.12.2026, teslim: bugün gün sonu)

Gerçek kayıt analizinden çıkan bulgular: (1) profildeki Yaw_base eskimiş → düz bakış "yana bakma" sayılıyordu,
(2) ~9 FPS (HUD çizimi darboğaz), (3) esneme hiç ölçülmemiş ve sayılmıyordu, (4) mikro uyku PERCLOS ortalamasında eriyordu.

- [x] **1. Oturum başı 3 sn poz kalibrasyonu** (`PoseRecalibrator`, S: atla, R: yeniden), güncel bazal profile kaydedilir
- [x] **2. Mikro uyku** (≥ 1.5 sn → anında kırmızı, cooldown'a takılmaz) ve **histerezisli esneme** sayacı;
      CSV kolonları, karne cezaları, grafik işaretleri, HUD sayaçları
- [x] **3. Hata/uç durumlar:** `CameraError`/`ModelError` ile Türkçe çözüm önerili mesajlar (traceback yok),
      kamera kopunca yeniden bağlanma, yüz ≥ 3 sn yoksa sarı uyarı + kayıt, karanlık ortam yönlendirmesi,
      boş CSV temizliği, cp1254 konsolda çöken `⚠`/`→` karakterleri kaldırıldı
- [x] **7. Performans:** harf önbellekli HUD metni (~63 → ~7 ms), tek `polylines` yüz ağı (~23 → ~3 ms),
      ekranda ve CSV'de FPS
- [x] **4. PDF Sürücü Güvenlik Raporu** (`src/pdf_report.py`, ek paket yok), oturum sonunda otomatik
      (`config.PDF_AUTO_REPORT`), notebook bölüm 8
- [x] **5. Doğrulama matrisi** `docs/DOGRULAMA.md` (12 senaryo, TP/FP/FN, duyarlılık, yanlış alarm/dk)
- [x] **6. README** güncellendi (canlı akış, notebook bağlantısı, PDF, hata durumları, testler, doğrulama)
- [x] Testler: 65 test (uçtan uca kamerasız döngü testi dahil), hepsi geçiyor
- [x] Kamerayla doğrulandı (23.12, ekran görüntüleri): **31.1 FPS** (önce ~9), **mikro uyku** 3.2 sn → anında kırmızı,
      **poz kalibrasyonu** ekranı
- [x] **Kamerayla denendi (23.12, aşağıdaki listeye bakın):** esneme sayacı, konuşma filtresi (konuşma esneme sayılmamalı),
      kameradan çıkınca 3 sn sonra sarı uyarı, sesli alarmların duyulması (güncel liste: aşağıda "Ertelenen Kamera / Ses Testleri")
- [x] PDF raporun gerçek oturumla kontrolü (kullanıcı 23.12'de `surus_Ceren_20261222_005226_rapor.pdf` ile yaptı; bulunan tutarsızlık Faz 8 madde 4'te giderildi)
- [x] `docs/DOGRULAMA.md` tablosunu gerçek sayılarla doldurma (S3 otomatik + canlı gözlemler, 23.12)
- [x] (İsteğe bağlı, 8. madde) `G` tuşuyla gerçek durumu işaretleyip TP/FP/FN'yi otomatik hesaplama → Faz 8 madde 2

## Faz 8 — Son Gün (23.12.2026 Çarşamba, son commit: 23:59)

- [x] 1. HUD okunurluk: sol üst kısayol satırı ve FPS yazısı koyu yarı saydam şerit üzerinde (`render_top_bar`)
- [x] 2. Etiketleme tuşu (`G`): gerçek göz kapama işaretlenir (üst şeritte kırmızı rozet), CSV'ye `etiket` ve
      `goz_kapali` sütunları yazılır; `src/evaluation.py` mikro uyku TP/FP/FN, duyarlılık, kesinlik, gecikme,
      yanlış alarm/dk ve süre düzeyi doğruluğu hesaplar; notebook bölüm 9; `docs/DOGRULAMA.md` yöntemi.
      Testler: `tests/test_evaluation.py` + uçtan uca döngü testinde G basışı (71 test geçiyor)
      - [x] Gerçek kamerayla G etiketli bir S3 oturumu koşup tabloya otomatik satırı yapıştırmak
- [x] 3. Streamlit Filo / Yönetici Paneli: `streamlit run dashboard.py`. Sürücü/tarih süzgeci, özet kutucukları
      (oturum, toplam sürüş, ortalama karne, mikro uyku, vardiya önerisi, en riskli saat), karne tablosu,
      olay dağılımı, karne trendi, saatlik olaylar ve ortalama yorgunluk, oturum detayı + PDF indirme.
      Hesaplar `src/fleet.py`, grafikler `src/dashboard_charts.py` (sabit, renk körlüğüne uygun olay renkleri).
      Testler: `tests/test_fleet.py`, `tests/test_dashboard.py` (AppTest). Gerçek `logs/` ile ve gerçek
      Streamlit sunucusuyla (sağlık kontrolü 200) çalıştırıldı. `requirements.txt`'e `streamlit` eklendi
      - [x] Panel tarayıcıda gözle kontrol edildi (kullanıcı, 23.12)
- [x] 4. PDF rapor tutarlılık düzeltmesi: özet tabloda "Kırmızı uyarı: 6" yazarken "Değerlendirme ve Öneri" kısmı
      "Son 10 dk içinde 2 kırmızı uyarı" diyordu. Neden: CSV'deki vardiya gerekçesi o anki 10 dk penceresini
      anlatır ve her yeni uyarıda güncellenir (2→3→…→6), rapor ilk satırı alıyordu. Artık öneri
      "ilk öneri 00:11, o anda son 10 dk içinde 2 kırmızı uyarı" + "Oturum boyunca toplam 6 kırmızı ve 4 sarı
      uyarı" olarak yazılır; tabloda "EVET (ilk öneri 00:11)" (`shift_info`, `src/pdf_report.py`). Gerçek kayıtla
      kontrol edildi, `logs/` içindeki rapor yeniden üretildi. Test: `test_shift_text_uses_session_totals` (80 test)

## Faz 9 — Ses ve Uyarı İyileştirmeleri (23.12.2026, 22:00–23:59)

- [x] **Türkçe ses:** Sistemde Microsoft Tolga (tr-TR) kurulu, ama yalnızca OneCore kataloğunda olduğu için
      pyttsx3 (SAPI5) onu görmüyor ve İngilizce Zira sesine düşüyordu. SAPI'ye OneCore kataloğu verilerek Tolga
      ek paket ve internet olmadan seçiliyor (`_find_tts`, `config.TTS_LANGUAGE`). Bulunamazsa pyttsx3'e düşülür.
      Ses iş parçacığında bir kez hazırlanıyor (~0.3 sn), yeni mesaj eskisini kesiyor. Çevrimiçi TTS'e gerek kalmadı
- [x] **Kademeli alarm** (`AlarmEscalator`, `config.ALARM_STAGE2_SEC`/`ALARM_STAGE3_SEC`):
      1. aşama mikro uyku anında 3'lü bip + mesaj; 2. aşama +1.5 sn sonra tiz ve sık bip; 3. aşama +3 sn sonra
      aralıksız alarm. Gözler açılınca, R ya da Q/çıkışta ~0.15 sn içinde susuyor. Yüz kaybolursa süren alarm
      kesilmiyor (baş düşmüş olabilir). Kenarlık aşamayla kalınlaşıyor
- [x] **Mesajlar seviyeye göre:** Orta → "... en geç 30 dakika içinde en yakın güvenli yerde mola verin",
      Yüksek → "... en yakın güvenli yerde hemen mola verin", mikro uyku → "Uyuklama tespit edildi, gözlerinizi
      açın ve ilk güvenli yerde durun". Dikkat mesajları aynı kaldı. Uzun mesajlar bantta 2 satıra kayıyor
- [x] **Gecikme:** (1) Hata düzeltildi: önceki ses (konuşma dahil) bitene kadar gelen yeni uyarı, kırmızı da olsa,
      tamamen atlanıyordu. Artık bip ayrı kanalda beklemeden çalıyor ve kırmızı öne geçiyor. (2) Önce bip, sonra
      konuşma. (3) Ses motoru her mesajda değil, bir kez kuruluyor. (4) Kırmızı bekleme 1.5 → 0.75 sn.
      `MICROSLEEP_SEC` 1.5 sn korundu: S3 kaydında kendiliğinden göz kapanmaları 1.08 sn'ye kadar çıktı, 1.2 sn'de
      yanlış alarm payı 0.12 sn kalıyordu
- [x] **`G` tuşu teyidi:** `label` yalnızca CSV'ye ve rozete gidiyor; uyarı/tespit modülleri okumuyor.
      README ve DOGRULAMA'da "yalnızca test/doğrulama aracı" diye açıkça yazıldı
- [x] S11 notu güncellendi: tam sistemde sarı çerçeve, uyarı bandı ve ses doğrulandı (FPS 17.2)
- [x] Testler: 91 test (kademeli alarm, susma, taklit `winsound` ile kanal zamanlaması, Türkçe ses seçimi)
- [x] Canlı test (bölüm 6, mikro uyku 35.7 sn): kalın kırmızı çerçeve, yeni mesaj ve Tolga sesi doğrulandı
- [x] **Düzeltme: alarm sesi gerçekten şiddetleniyor.** Canlıda 3 aşama ayırt edilemedi, çünkü `winsound.Beep`
      ses şiddetini değiştiremiyor ve tonlar arasında boşluk kalıyordu. Alarm artık `numpy` + `wave` ile bellekte
      3 WAV olarak üretiliyor (`alarm_samples`/`alarm_wav`, `config.ALARM_GAIN` = 0.35 / 0.70 / 1.0):
      1. aşama aralıklı 3'lü bip, 2. aşama tiz (2400 Hz) ve ardışık sık bip, 3. aşama aralıksız siren
      (2000–3200 Hz, dikişsiz döngü). `PlaySound(SND_FILENAME | SND_ASYNC | SND_LOOP)` ile çalınıyor; `SND_MEMORY`
      eşzamansız çalınamadığı (RuntimeError) için dosyalar bir kez geçici klasöre yazılıyor. Gözler açılınca,
      R ya da Q ile `SND_PURGE`. PlaySound çağrıları ayrı iş parçacığında (durdurma ölçümde 0.3–205 ms sürdü,
      kamera döngüsü beklemesin diye). Alarm çalarken ek bip yok, yalnızca mesaj. Testler: şiddetin aşamayla
      artması, frekans, bip sıklığı, 3. aşamada sessiz an olmaması, döngü dikişi, WAV biçimi, bayraklar (96 test)
- [x] Canlı geri bildirim (23.12, ~22:45): siren "komik" duyuldu, Tolga mesajı göz açılınca susmadı ve tekrarladı,
      "ŞOFÖR DEĞİŞİMİ ÖNERİLİR" çok erken çıkıyordu. Düzeltmeler:
  - [x] **Alarm sesi:** üç aşamada da sabit 2000 Hz kokpit bip tonu (`config.ALARM_FREQ_HZ`). Genlik
        0.40 / 0.70 / 1.0; ara 600 → 150 ms → aralıksız düz ton (`config.ALARM_BEEP_MS`). Frekans taraması kaldırıldı
  - [x] **TTS:** Gözler açılınca ya da uyarı seviyesi düşünce bekleyen mesaj silinir ve süren konuşma kesilir
        (`silence_voice`, SAPI purge). Aynı mesaj 20 sn içinde tekrar okunmaz (`config.VOICE_REPEAT_SEC`). Neden:
        kırmızı seviye sürdükçe 6 sn cooldown'la aynı mesaj yeniden okunuyordu
  - [x] **Kademeli vardiya önerisi** (`ShiftAdvisor`, `ALERT_MSG_SHIFT_TIER`): 1 kısa mola/takip (≥ 2 kırmızı ya da
        ≥ 3 uyarı), 2 dinlenme + yedek şoför (≥ 3 kırmızı ya da ≥ 6 uyarı), 3 şoför değişimi (≥ 5 kırmızı, ≥ 2 mikro
        uyku ya da 4.5 saat). HUD kutusunun rengi kademeye göre değişir. CSV'de `vardiya_kademe` sütunu var (eski
        kayıtlar kademe 3 sayılır). Karne/panelde "şoför değişimi" yalnızca kademe 3'te EVET
  - [x] **Önlem planı** (`report.action_plan`): yüksek riskli an, mikro uyku saat dilimi, nota göre mola/vardiya
        planı, öneri kademesi, sonraki sürüş aksiyonları. PDF'in yeni 2. sayfası (rapor artık 3 sayfa) ve filo
        panelinde oturum detayı
  - [x] Testler: 102 test (sabit frekans, kademeler, mikro uyku → kademe 3, konuşmanın susması ve tekrar sınırı,
        önlem planı, eski kayıt uyumu)
- [x] Canlı geri bildirim (~23:05): kademe 2 öneri kutusu çalıştı. İki sorun düzeltildi:
  - [x] **Eski siren hâlâ çalıyordu (hata):** WAV dosyası yalnızca boyut değişince yenileniyordu; eski siren ile
        yeni düz ton ikisi de 0.5 sn olduğundan boyutları aynıydı ve eski dosya kaldı. Dosya adı artık içerik
        özeti taşıyor (`alarm_<aşama>_<özet>.wav`) ve klasördeki eski WAV'lar siliniyor. Ton 2000 → 1000 Hz
  - [x] **Göz açılınca Tolga hemen konuşuyordu:** PERCLOS %69.8 → seviye sarıya düşüyor ve sarı mesaj okunuyordu.
        Kırmızıdan çıkınca 15 sn düşük seviye mesajı okunmuyor, yalnızca bip çalıyor (`config.VOICE_QUIET_AFTER_RED_SEC`)
  - [x] README: proje aşamaları, doğrulama sonuçları, konuşma kuralları, şoför değişimi kullanımı. 104 test
- [x] Canlı testte doğrulandı (23.12, ~23:20): kademeli öneri kutusu, 1000 Hz sabit tonlu alarm, Tolga'nın
      susması ve sessizlik süresi, 3 sayfalık PDF (İleriye Yönelik Önlem Planı dahil)
- [x] Notebook açıklamaları güncellendi (faz tablosu, Faz 4 mesajları ve alarm, kademeli öneri, şoför değişimi,
      3 sayfalık PDF, `G` notu). Kod hücreleri ve çıktılar değiştirilmedi
- Not (vardiya değişiminde yeni şoför): Yüz tanıma yok. Profil `run_system(ad)` başında adla yüklenir; oturum
  ortasında şoför değişirse sistem bunu anlamaz ve eski şoförün EAR/MAR bazalıyla devam eder (R yalnızca pozu
  yeniler). Doğru kullanım: Q ile oturumu kapat (eski şoförün CSV ve PDF'i ayrı kalır), yeni şoför için
  `run_phase1(yeni_ad)` (ilk kez) ve `run_system(yeni_ad)`. Profiller ve kayıtlar ada göre ayrıdır, birbirine karışmaz
- Not: Notebook'taki Faz 4 açıklama metninde eski mesaj yazıyor. Notebook'ta kullanıcının kaydedilmemiş
  çıktıları olduğu için ona dokunulmadı.

## Şu An Neredeyiz?

Tüm fazlar tamamlandı (Faz 9: ses ve uyarı iyileştirmeleri, 23.12 gece). 104 test geçiyor.
Projede yazılı olup yapılmamış görev kalmadı (README "Gelecek Çalışmalar" kapsam dışı fikirlerdir).

## Kamera / Ses Testleri (23.12.2026 akşam, kullanıcı)

- [x] Esneme sayacı: HUD'da MAR 100 iken "esniyor" uyarısı ve sayaç artışı görüldü
- [x] Konuşma filtresi: konuşmada MAR en çok 42 (eşik 50), esneme sayılmadı
- [x] Yüz kaybı: "YÜZ ALGILANAMADI — kameraya bakın" + "Ölçüm bekleniyor..." görüldü.
      Not: sesli sarı uyarı fark edilmedi. Kod kontrolüne göre bu uyarı yalnızca `run_system` (notebook bölüm 6)
      ile çalışır; bölüm 5'teki `run_phase2` uyarıları ve kaydı kapalı çalıştırır. 23.12 kaydında (S3) yüz kaybı
      satırı yok. Uçtan uca testte doğrulanıyor. İstenirse bölüm 6 ile bir kez daha dinlenebilir
- [x] Sesli/görsel alarmlar: "Yorgunluk tespit edildi, mola verin" ve "ŞOFÖR DEĞİŞİMİ ÖNERİLİR" canlıda görüldü
- [x] G etiketli S3 oturumu (`surus_Ceren_20261223_214913.csv`) → bölüm 9: TP/FN/FP 2/0/3, duyarlılık %100,
      kesinlik %40, gecikme 2.19 sn. CSV'ye göre 3 FP'de EAR 0.05–0.09 ve göz 1.5–2.6 sn kapalıydı;
      büyük olasılıkla etiketlenmemiş gerçek kapanmalar (`docs/DOGRULAMA.md` 4.1)
- [x] `docs/DOGRULAMA.md`: test ortamı, S3 satırı, S5/S6/S11 gözlemleri, özet, kalibrasyon FPS (~10.0)
      (S1, S2, S4, S7–S10, S12 için tekrar sayımı yapılmadı, tabloda boş)
- [x] Filo paneli tarayıcıda kontrol edildi
- [x] Üst şerit ve etiket rozeti gerçek kamera görüntüsünde net okunuyor
- FPS: kalibrasyon ~10.0, canlı 10.1–16.9, yüz yokken 17.3 (22.12 ölçümü 31.1 idi; fark kamera ve ışık koşullarından olabilir)

## Sonraki Adım

Teslim (23.12.2026, 23:59). İsteğe bağlı olarak S3, her kapanmada `G`'ye basılarak tekrarlanabilir (kesinliği netleştirmek için).

## Notlar

- Testler: `surucu_yorgunluk_kds/` içinde `..\.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Git deposu `surucu_yorgunluk_kds/` klasöründedir (`.venv` bunun dışındadır).
- Kişisel veriler (`data/driver_profiles.json`, `logs/*.csv`, `logs/*.pdf`) ve model dosyası `.gitignore` ile dışarıda tutulur.
- Notebook'ta modüller `%autoreload 2` ile yeniden yüklenir.
- Commit mesajlarında AI/Co-Authored-By satırı kullanılmaz; yazar yalnızca cerenn1.
