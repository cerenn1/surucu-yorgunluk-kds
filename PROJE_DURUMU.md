# PROJE_DURUMU — Takip ve Hafıza Dosyası

> Her faz/commit sonunda güncellenir. Yeni bir oturuma başlarken önce bu dosya okunur.

**Proje:** Kişiselleştirilmiş Şehirlerarası Otobüs Şoförü Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi
**Repo:** https://github.com/cerenn1/surucu-yorgunluk-kds (dal: `main`)
**Ortam:** Python + `.venv` (üst klasörde), Jupyter Notebook, OpenCV, MediaPipe Face Landmarker

## Genel Durum

| Faz | Konu | Durum |
|-----|------|-------|
| 1 | Altyapı: CLAHE, MediaPipe Face Mesh (478 nokta), kalibrasyon, JSON profil | ✅ Tamamlandı |
| 2 | PERCLOS + EAR/MAR/Pitch birleşik 0–100 Yorgunluk Risk Skoru | 🟡 Kod hazır, kamerayla test + commit bekliyor |
| 3 | Pitch/Yaw ile dikkat dağınıklığı tespiti | ⬜ Başlanmadı |
| 4 | Sesli uyarılar (müziksiz) + Şoför Vardiya Değişimi Önerisi | ⬜ Başlanmadı |
| 5 | CSV loglama + Sürücü Güvenlik Karnesi (Jupyter) | ⬜ Başlanmadı |
| 6 | README.md + son kod temizliği | ⬜ Başlanmadı |

## Faz 1 — Tamamlanan Altyapı

- [x] Kamera oturumu (`src/camera.py`) ve Türkçe karakter destekli HUD (`src/ui.py`, Pillow)
- [x] CLAHE ile ışık normalizasyonu + gece simülasyonu (`src/preprocessing.py`)
- [x] MediaPipe Face Landmarker, 478 nokta (`src/face_landmarks.py`); model `model_asset_buffer` ile
      yüklenir, böylece "Masaüstü" gibi Türkçe karakterli yollarda çalışır
- [x] EAR, MAR ve solvePnP ile Pitch/Yaw/Roll (`src/geometry.py`)
- [x] 5 sn kişisel kalibrasyon (medyan tabanlı) ve `data/driver_profiles.json` profil deposu (`src/calibration.py`)
- [x] Canlı uygulama: `src/phase1_app.py` → `run_phase1(driver_name)`
- [x] Tüm eşikler tek dosyada: `src/config.py`

## Faz 2 — Kontrol Listesi

- [x] EMA filtresi (`EMAFilter`, α = `config.EMA_ALPHA`)
- [x] PERCLOS: son 60 sn, süre-ağırlıklı, kapalı ⇔ EAR < 0.75·EAR_base (`PerclosTracker`)
- [x] 0–100 risk skoru: 0.45·PERCLOS + 0.20·EAR + 0.15·MAR + 0.20·Pitch; seviyeler <35 / 35–65 / ≥65 (`FatigueMonitor`)
- [x] Canlı HUD (`src/phase2_app.py` → `run_phase2(driver_name)`), notebook hücresi 5
- [x] Birim testler (`tests/test_fatigue.py`, 10 test geçti)
- [ ] Gerçek kamerayla elle test (kullanıcı) ve commit

Yeni dosyalar: `src/fatigue.py`, `src/phase2_app.py`, `tests/test_fatigue.py`; `src/config.py` sonuna Faz 2 bölümü eklendi.

## Faz 3–6 — Kontrol Listesi

- [ ] **Faz 3:** yoldan göz ayırma (Yaw), uzun süre aşağı bakma (Pitch), süre eşikleri
- [ ] **Faz 4:** Sarı = tek bip + "Lütfen yola odaklanın"; Kırmızı = alarm + "Yorgunluk tespit edildi, mola verin";
      süre/tekrar bazlı vardiya değişimi önerisi (config'den ayarlanabilir)
- [ ] **Faz 5:** `logs/` altına CSV, oturum sonu 100 üzerinden güvenlik karnesi + zaman grafikleri
- [ ] **Faz 6:** README (formüller, mimari, kurulum), kod temizliği

## Şu An Neredeyiz?

Faz 2 kodu yazıldı, birim testleri geçiyor. Kamerayla elle test ve commit kullanıcıda.

## Sonraki Adım

Kullanıcı Faz 2'yi onaylayınca **Faz 3** (Pitch/Yaw ile dikkat dağınıklığı). Faz 3 `FatigueMonitor`'ün
yanında ayrı bir `DistractionMonitor` olarak eklenecek; Faz 2 kodu değişmeyecek.

## Notlar

- Git deposu `surucu_yorgunluk_kds/` klasöründedir (`.venv` bunun dışındadır).
- Kişisel veriler (`data/driver_profiles.json`, `logs/*.csv`) ve model dosyası `.gitignore` ile dışarıda tutulur.
- Notebook'ta modüller `%autoreload 2` ile yeniden yüklenir.
