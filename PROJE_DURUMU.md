# PROJE_DURUMU — Takip ve Hafıza Dosyası

> Her faz/commit sonunda güncellenir. Yeni bir oturuma başlarken önce bu dosya okunur.

**Proje:** Kişiselleştirilmiş Şehirlerarası Otobüs Şoförü Yorgunluk, Dikkat ve Vardiya Karar Destek Sistemi
**Repo:** https://github.com/cerenn1/surucu-yorgunluk-kds (dal: `main`)
**Ortam:** Python + `.venv` (üst klasörde), Jupyter Notebook, OpenCV, MediaPipe Face Landmarker

## Genel Durum

| Faz | Konu | Durum |
|-----|------|-------|
| 1 | Altyapı: CLAHE, MediaPipe Face Mesh (478 nokta), kalibrasyon, JSON profil | ✅ Tamamlandı |
| 2 | PERCLOS + EAR/MAR/Pitch birleşik 0–100 Yorgunluk Risk Skoru | ⏳ Sırada |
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

- [ ] EMA filtresi (gürültü azaltma)
- [ ] PERCLOS: son 60 sn göz kapalı kalma yüzdesi (kapalı ⇔ EAR < 0.75·EAR_base)
- [ ] EAR + MAR + Pitch + PERCLOS birleşimi 0–100 risk skoru, 3 seviye (Yeşil/Sarı/Kırmızı)
- [ ] Canlı HUD'da skor
- [ ] Birim testler

## Faz 3–6 — Kontrol Listesi

- [ ] **Faz 3:** yoldan göz ayırma (Yaw), uzun süre aşağı bakma (Pitch), süre eşikleri
- [ ] **Faz 4:** Sarı = tek bip + "Lütfen yola odaklanın"; Kırmızı = alarm + "Yorgunluk tespit edildi, mola verin";
      süre/tekrar bazlı vardiya değişimi önerisi (config'den ayarlanabilir)
- [ ] **Faz 5:** `logs/` altına CSV, oturum sonu 100 üzerinden güvenlik karnesi + zaman grafikleri
- [ ] **Faz 6:** README (formüller, mimari, kurulum), kod temizliği

## Şu An Neredeyiz?

Faz 1 GitHub'da yayında (`4057ab7`). Faz 2 geliştirmesine başlanıyor.

## Sonraki Adım

Faz 2'yi tamamla, kullanıcı onayından sonra Faz 3'e geç.

## Notlar

- Git deposu `surucu_yorgunluk_kds/` klasöründedir (`.venv` bunun dışındadır).
- Kişisel veriler (`data/driver_profiles.json`, `logs/*.csv`) ve model dosyası `.gitignore` ile dışarıda tutulur.
- Notebook'ta modüller `%autoreload 2` ile yeniden yüklenir.
