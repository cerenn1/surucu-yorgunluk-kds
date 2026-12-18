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
| 3 | Pitch/Yaw ile dikkat dağınıklığı tespiti | ✅ Kod + testler hazır, kamerayla deneme bekliyor |
| 4 | Sesli uyarılar (müziksiz) + Şoför Vardiya Değişimi Önerisi | ✅ Kod + testler hazır, kamerayla deneme bekliyor |
| 5 | CSV loglama + Sürücü Güvenlik Karnesi (Jupyter) | ✅ Kod + testler hazır, gerçek oturumla deneme bekliyor |
| 6 | README.md + son kod temizliği | ⬜ Sırada |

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
- [x] Canlı HUD (`src/phase2_app.py` → `run_phase2(driver_name)`), notebook bölüm 5
- [x] Birim testler (`tests/test_fatigue.py`)

## Faz 3 — Dikkat Dağınıklığı (`src/attention.py`)

- [x] Yoldan göz ayırma: |Yaw − Yaw_base| > 25° ve ≥ 2 sn
- [x] Aşağı bakma: Pitch − Pitch_base > 20° ve ≥ 2 sn (yana bakmaya göre öncelikli)
- [x] Olay sayımı (her uzun bakış bir kez sayılır), son 60 sn dağınıklık oranı
- [x] Dikkat skoru 0–100 = 100·(0.6·anlık süre/5 sn + 0.4·60 sn oranı/%30)
- [x] HUD paneli: `run_phase2(name, attention=True)`
- [x] Testler (`tests/test_attention.py`)
- [ ] Kamerayla elle deneme

## Faz 4 — Uyarılar ve Vardiya Önerisi (`src/alerts.py`)

- [x] Sarı: tek bip + "Lütfen yola odaklanın" · Kırmızı: 3'lü alarm + "Yorgunluk tespit edildi, mola verin"
- [x] Müzik yok; `winsound` bip + `pyttsx3` kısa ses, ayrı iş parçacığında (kamera donmaz)
- [x] Titreme önleme (seviye ≥ 1.5 sn) ve cooldown (sarı 12 sn, kırmızı 6 sn)
- [x] Şoför Vardiya Değişimi Önerisi: sürüş ≥ 4.5 saat **veya** 10 dk içinde ≥ 3 kırmızı / ≥ 6 toplam uyarı
      (demo için `config.SHIFT_*` küçültülür; notebook bölüm 6'da `DEMO = True`)
- [x] HUD: renkli kenarlık + uyarı bandı + vardiya önerisi kutusu: `run_phase2(name, alerts=True)`
- [x] Testler (`tests/test_alerts.py`, sahte ses backend'iyle)
- [ ] Kamerayla elle deneme (ses seviyesi, Türkçe ses motoru var mı)

## Faz 5 — Kayıt ve Güvenlik Karnesi

- [x] `src/session_log.py`: `logs/surus_<sürücü>_<tarih>.csv`, 0.5 sn aralık + uyarı/olay anları, her satır flush
- [x] `src/report.py`: 100 üzerinden karne (A/B/C/D), ceza katsayıları `config.SCORE_PENALTY`
- [x] Zaman grafikleri: skorlar + uyarı işaretleri, PERCLOS/EAR, Pitch/Yaw + dikkat olayları
- [x] Canlı döngüde kayıt: `run_phase2(name, alerts=True, log=True)`; notebook bölüm 6–7
- [x] Testler (`tests/test_session_log.py`)
- [ ] Gerçek bir oturumla karne/grafik kontrolü

## Faz 6 — Kontrol Listesi

- [ ] README.md: formüller, mimari diyagramı, kurulum, kullanım, test komutu
- [ ] Kod temizliği: `phase2_app.py` → tüm fazları kapsadığı için `app.py`/`run_system` adıyla toparlama
- [ ] `requirements.txt` gözden geçirme

## Şu An Neredeyiz?

Faz 3, 4 ve 5'in kodu ve testleri commit'lendi (toplam 32 test geçiyor). Tümü notebook bölüm 6–7'den
tek çağrıyla çalışıyor. Kamerayla uçtan uca deneme kullanıcıda.

## Sonraki Adım

1. Notebook bölüm 6'yı `DEMO = True` ile çalıştır, gözleri kapatma / yana bakma / aşağı bakma dene, bölüm 7'de karneyi incele.
2. Eşik ayarı gerekirse yalnızca `src/config.py` değişir.
3. Ardından **Faz 6** (README + temizlik).

## Notlar

- Testler: `surucu_yorgunluk_kds/` içinde `..\.venv\Scripts\python.exe -m unittest discover -s tests -v`
- Git deposu `surucu_yorgunluk_kds/` klasöründedir (`.venv` bunun dışındadır).
- Kişisel veriler (`data/driver_profiles.json`, `logs/*.csv`) ve model dosyası `.gitignore` ile dışarıda tutulur.
- Notebook'ta modüller `%autoreload 2` ile yeniden yüklenir.
- Commit mesajlarında AI/Co-Authored-By satırı kullanılmaz; yazar yalnızca cerenn1.
