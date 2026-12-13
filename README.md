# Akıllı Rota ve Seyahat Planlama Asistanı

Kullanıcının seçtiği şehre göre gün bazlı gezi rotası oluşturan, Türkiye'den ulaşım masraflarını (uçak, otobüs, YHT/tren, araç) hesaplayan, konaklama ve gezilecek mekan önerileri sunan ve toplam gezi bütçesini planlayan Python tabanlı seyahat asistanı.

## Temel Özellikler

- **Türkiye'nin 81 İli + Yurt Dışı Ulaşım & Firma Seçimi:** Türkiye'nin 81 ilinin tamamı arasında ve 81 ilden yurt dışına **AJet, Pegasus, SunExpress, THY** (havalimanı IATA kodlarıyla), **Kamil Koç, Pamukkale, Metro**, **YHT / Doğu Ekspresi** ve kişisel araç seçeneklerini ayrı ayrı karşılaştırır.
- **Akıllı Bütçe Planlayıcı & Şehir Bulucu:** Ulaşım, konaklama, yeme-içme, müze/aktivite, şehir içi ulaşım ve %10 beklenmedik gider payını kalem kalem hesaplar; bütçe aşımı durumunda somut tasarruf önerileri üretir ve verilen bütçeye sığan şehirleri otomatik listeler.
- **Canlı Veri Katmanı (Çevrimdışı Yedekli):** API anahtarı gerektirmeyen ücretsiz servislerden **canlı hava durumu (Open-Meteo)**, **canlı döviz kuru (ExchangeRate API)** ve **gerçek otel/mekan isimleri (OpenStreetMap Overpass API)** çeker. Ayrıca yerel `.env` dosyasına opsiyonel ücretsiz `SERPAPI_KEY` tanımlandığında doğrudan **Google Flights ve Google Hotels** üzerinden gerçek zamanlı uçuş ve otel fiyatları çeker.
- **Otel ve Mekan Öneri Motoru:** Ekonomik, orta ve lüks bütçe profillerine uygun otel ve ilgi alanlarına göre gezilecek yer önerileri sunar.
- **Günlük Rota Planlayıcı:** Seyahat süresine göre her günü dengeli süre ve coğrafi yakınlık dikkate alınarak planlar.
- **Rapor Dışa Aktarma:** Oluşturulan seyahat planını Markdown (`.md`) ve görsel HTML (`.html`) formatlarında kaydeder.

## Proje Yapısı

```text
akilli-rota-ve-seyahat-planlama-asistani/
├── data/
│   ├── destinations.json       # Öne çıkan 12 yurt içi/yurt dışı şehir için detaylı tarife ve mekan seti
│   └── turkey_81_provinces.json # Türkiye'nin 81 ili (koordinat, havalimanı, tren, maliyet ve öne çıkan yerler)
├── src/
│   ├── __init__.py
│   ├── models.py               # Veri modelleri (City, Hotel, Attraction, BudgetBreakdown, TripPlan vb.)
│   ├── data_loader.py          # JSON veri seti yükleme ve filtreleme yardımcıları
│   ├── transport.py            # Türkiye çıkışlı ulaşım maliyet ve süre hesaplama motoru
│   ├── budget.py               # Bütçe planlama, tasarruf önerisi ve bütçeye göre şehir bulucu
│   ├── live_api.py             # Çevrimdışı yedekli canlı döviz kuru ve Open-Meteo hava durumu istemcisi
│   ├── exporter.py             # Çift para birimli Markdown ve HTML seyahat planı dışa aktarma modülü
│   ├── recommender.py          # [Aşama 2] Otel ve mekan öneri motoru
│   ├── route_planner.py        # [Aşama 2] Gün bazlı akıllı rota oluşturucu
│   └── cli.py                  # [Aşama 2] Etkileşimli kullanıcı arayüzü
├── tests/
│   ├── __init__.py
│   └── test_core.py            # Çekirdek modüller için birim testleri
├── CONTRIBUTING.md             # Ekip iş akışı, branch kuralları ve Aşama 2 geliştirme rehberi
├── main.py                     # Uygulama giriş noktası
└── README.md
```

## Ekip İş Bölümü

| Aşama | Modüller | Sorumluluk Alanı | Durum |
| :--- | :--- | :--- | :--- |
| **Aşama 1** | `models.py`, `data_loader.py`, `destinations.json`, `turkey_81_provinces.json`, `transport.py`, `budget.py`, `live_api.py`, `exporter.py`, `test_core.py` | Proje mimarisi, Türkiye'nin 81 ili + 7 yurt dışı şehir veri seti, dinamik ulaşım/bütçe motoru, canlı döviz & hava durumu API, raporlama ve birim testleri | Tamamlandı |
| **Aşama 2** | `recommender.py`, `route_planner.py`, `cli.py`, `main.py` ve ilgili testler | Otel/mekan öneri algoritması, gün bazlı rota planlama ve etkileşimli arayüz | Geliştirilecek |

## Kurulum ve Çalıştırma

Proje yalnızca Python standart kütüphanelerini kullanır; ek paket kurulumu gerektirmez (Python 3.10+).

```bash
# Repoyu klonlayın
git clone https://github.com/furknaavcii/akilli-rota-ve-seyahat-planlama-asistani.git
cd akilli-rota-ve-seyahat-planlama-asistani

# Birim testlerini çalıştırın
python -m unittest discover -s tests -v
```

Geliştirme ve katkıda bulunma adımları için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına göz atabilirsiniz.
