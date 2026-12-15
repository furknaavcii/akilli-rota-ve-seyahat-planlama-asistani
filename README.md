# Akıllı Rota ve Seyahat Planlama Asistanı

🌐 **Canlı Demo (Web Uygulaması):** https://akilli-rota-ve-seyahat-planlama-asistani.onrender.com

Kullanıcının seçtiği şehre göre gün bazlı gezi rotası oluşturan, Türkiye'den ulaşım masraflarını (uçak, otobüs, YHT/tren, araç) hesaplayan, konaklama ve gezilecek mekan önerileri sunan ve toplam gezi bütçesini planlayan Python tabanlı seyahat asistanı.

## Temel Özellikler

- **Türkiye'nin 81 İli + Yurt Dışı Ulaşım & Firma Seçimi:** Türkiye'nin 81 ilinin tamamı arasında ve 81 ilden yurt dışına **AJet, Pegasus, SunExpress, THY** (havalimanı IATA kodlarıyla), **Kamil Koç, Pamukkale, Metro**, **YHT / Doğu Ekspresi** ve kişisel araç seçeneklerini ayrı ayrı karşılaştırır.
- **Akıllı Bütçe Planlayıcı & Şehir Bulucu:** Ulaşım, konaklama, yeme-içme, müze/aktivite, şehir içi ulaşım ve %10 beklenmedik gider payını kalem kalem hesaplar; bütçe aşımı durumunda somut tasarruf önerileri üretir ve verilen bütçeye sığan şehirleri otomatik listeler.
- **Canlı Veri Katmanı (Çevrimdışı Yedekli):** API anahtarı gerektirmeyen ücretsiz servislerden **canlı hava durumu (Open-Meteo)**, **canlı döviz kuru (ExchangeRate API)** ve **gerçek otel/mekan isimleri (OpenStreetMap Overpass API)** çeker. Ayrıca yerel `.env` dosyasına opsiyonel ücretsiz `SERPAPI_KEY` tanımlandığında doğrudan **Google Flights ve Google Hotels** üzerinden gerçek zamanlı uçuş ve otel fiyatları çeker.
- **Otel ve Mekan Öneri Motoru:** Ekonomik, orta ve lüks bütçe profillerine uygun otel (yerel katalog + canlı API desteği) ve ilgi alanlarına (`tarih`, `doga`, `kultur`, `gastronomi`, `deniz`, `alisveris`) göre giriş ücreti filtreli gezilecek yer önerileri sunar.
- **Günlük Rota Planlayıcı:** Haversine mesafesi ve en yakın komşu yaklaşımıyla seçilen tüm günlere dengeli süre, benzersiz tema, yöresel yemek önerisi ve rota ipucu dağıtır.
- **Modern Fotoğraflı Web Arayüzü & Terminal (CLI) Modu:** `python main.py` ile harici paket gerektirmeyen `http.server` tabanlı yerel web arayüzü (şehir/mekan fotoğrafları, canlı hava durumu, tıklanabilir firma/otel seçimi, SVG bütçe grafiği, "Bütçeme Göre Şehir Bul" sekmesi, Türkçe/plaka araması ve HTML/Markdown indirme) veya etkileşimli terminal modu seçilebilir.
- **Rapor Dışa Aktarma:** Oluşturulan seyahat planını Markdown (`.md`) ve görsel HTML (`.html`) formatlarında kaydeder (`51` birim & entegrasyon testi ile doğrulanmıştır).

## Proje Yapısı

```text
akilli-rota-ve-seyahat-planlama-asistani/
├── api/
│   └── index.py                # Vercel Python Serverless giriş noktası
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
│   ├── recommender.py          # Otel ve mekan öneri motoru
│   ├── route_planner.py        # Haversine mesafeli gün bazlı akıllı rota oluşturucu
│   ├── planner.py              # 1. ve 2. aşama modüllerini birleştiren TripPlanService
│   ├── cli.py                  # Etkileşimli terminal (CLI) kullanıcı arayüzü
│   └── web_ui.py               # Python http.server tabanlı modern fotoğraflı web arayüzü
├── tests/
│   ├── __init__.py
│   ├── test_core.py            # Çekirdek modüller (Aşama 1) birim testleri
│   └── test_route_and_recommender.py # Öneri, rota, entegrasyon ve Web UI testleri
├── CONTRIBUTING.md             # Ekip iş akışı, branch kuralları ve Aşama 2 geliştirme rehberi
├── main.py                     # Uygulama giriş noktası (Web Arayüzü & Terminal CLI seçimi)
├── render.yaml                 # Render.com otomatik canlı yayın yapılandırması
├── requirements.txt            # Standart kütüphane bağımlılık bildirimi
├── vercel.json                 # Vercel yönlendirme yapılandırması
└── README.md
```

## Ekip İş Bölümü

| Aşama | Modüller | Sorumluluk Alanı | Durum |
| :--- | :--- | :--- | :--- |
| **Aşama 1** | `models.py`, `data_loader.py`, `destinations.json`, `turkey_81_provinces.json`, `transport.py`, `budget.py`, `live_api.py`, `exporter.py`, `test_core.py` | Proje mimarisi, Türkiye'nin 81 ili + 7 yurt dışı şehir veri seti, dinamik ulaşım/bütçe motoru, canlı döviz & hava durumu API, raporlama ve birim testleri | Tamamlandı |
| **Aşama 2** | `recommender.py`, `route_planner.py`, `planner.py`, `cli.py`, `web_ui.py`, `main.py`, `test_route_and_recommender.py` | Otel/mekan öneri algoritması, Haversine tabanlı gün bazlı rota planlama, etkileşimli CLI, modern fotoğraflı yerel Web arayüzü ve uçtan uca testler | Tamamlandı |

## Kurulum ve Çalıştırma

Proje yalnızca Python standart kütüphanelerini kullanır; ek paket kurulumu gerektirmez (Python 3.10+).

```bash
# Repoyu klonlayın
git clone https://github.com/furknaavcii/akilli-rota-ve-seyahat-planlama-asistani.git
cd akilli-rota-ve-seyahat-planlama-asistani

# Uygulamayı başlatın (Web Arayüzü veya Terminal CLI seçim menüsü açılır)
python main.py

# Doğrudan Modern Web Arayüzünü başlatmak için:
python main.py --web

# Doğrudan Terminal (CLI) modunu başlatmak için:
python main.py --cli

# Tüm birim ve entegrasyon testlerini çalıştırın
python -m unittest discover -s tests -v
```

## Canlı Yayın (Render.com & Vercel)

Projeyi herkese açık kalıcı bir HTTPS linkine (`https://...onrender.com` veya `https://...vercel.app`) ücretsiz yayınlamak için hazır yapılandırma dosyaları (`render.yaml`, `vercel.json`, `api/index.py`, `requirements.txt`) repoya eklenmiştir:

- **Render.com (Önerilen — `render.yaml` ile):**
  1. [render.com](https://render.com) üzerinde GitHub hesabınızla giriş yapın.
  2. **New +** → **Blueprint** seçip bu GitHub reposunu bağlayın.
  3. **Apply** butonuna bastığınızda `https://akilli-rota-ve-seyahat-planlama-asistani.onrender.com` adresinde otomatik yayınlanır.
- **Vercel (`vercel.json` & `api/index.py` ile):**
  1. [vercel.com](https://vercel.com) üzerinde **Add New → Project** ile bu GitHub reposunu seçip **Deploy**'a basın.

Geliştirme ve katkıda bulunma adımları için [CONTRIBUTING.md](CONTRIBUTING.md) dosyasına göz atabilirsiniz.
