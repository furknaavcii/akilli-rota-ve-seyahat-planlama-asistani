# Katkıda Bulunma ve Aşama 2 Geliştirme Rehberi

Bu belge, projedeki Git çalışma akışını ve **Aşama 2** kapsamında tamamlanacak modüllerin teknik beklentilerini özetler.

## Git Branch ve Commit Akışı

Doğrudan `main` dalına push yapmak yerine her özellik grubu için ayrı bir dal (branch) açıp Pull Request (PR) ile birleştirelim:

```bash
# 1. Güncel main dalını çekin
git checkout main
git pull origin main

# 2. Aşama 2 için yeni bir branch oluşturun
git checkout -b feature/rota-ve-arayuz

# 3. Değişiklikleri küçük ve anlamlı commit'ler halinde kaydedin
git add src/recommender.py
git commit -m "feat(recommender): otel ve mekan oneri motoru eklendi"

# 4. Branch'i GitHub'a gönderin ve Pull Request açın
git push -u origin feature/rota-ve-arayuz
```

### Önerilen Commit Mesaj Formatı
- `feat(kapsam): yeni özellik açıklaması`
- `fix(kapsam): hata düzeltme açıklaması`
- `test(kapsam): eklenen testlerin açıklaması`
- `docs(kapsam): dokümantasyon güncellemesi`

---

## Aşama 2 Görev Listesi

Aşağıdaki taslak dosyalar projeye hazır olarak eklenmiştir ve mevcut Aşama 1 veri modelleriyle (`src/models.py`) doğrudan uyumludur:

1. **`src/recommender.py` (`TravelRecommender`)**
   - `recommend_hotel(city, budget_tier) -> Hotel`: Bütçe seviyesine göre en uygun ve yüksek puanlı oteli seçer.
   - `rank_attractions(city, interests, max_entry_fee_try) -> list[Attraction]`: İlgi alanlarına ve giriş ücretine göre mekanları önceliklendirir.

2. **`src/route_planner.py` (`RoutePlanner`)**
   - `calculate_distance_km(first, second) -> float`: İki mekan arası mesafeyi enlem/boylam üzerinden hesaplar.
   - `build_daily_plans(city, attractions, days, max_daily_hours) -> list[DailyPlan]`: Mekanları günlere süre ve konum dengesiyle dağıtır.

3. **`src/cli.py` ve `main.py`**
   - Kullanıcıdan seyahat tercihlerini (çıkış şehri, hedef şehir, gün, kişi sayısı, bütçe seviyesi, sezon, ilgi alanları, hedef bütçe) adım adım alır.
   - `TransportCalculator`, `TravelRecommender`, `RoutePlanner`, `BudgetPlanner`, `LiveTravelDataClient` (canlı kur ve hava durumu) ve `TripExporter` sınıflarını bir araya getirerek sonucu ekranda gösterir ve isteğe bağlı olarak `output/` klasörüne `.md` / `.html` raporu kaydeder.
   - İsteğe bağlı olarak "Bütçeme Göre Şehir Öner" menü seçeneğinde `BudgetPlanner.find_affordable_cities(...)` metodunu kullanabilir.

4. **`tests/test_route_and_recommender.py`**
   - Otel/mekan öneri ve günlük rota planlama fonksiyonları için birim testleri eklenir.

## Testleri Çalıştırma

Her commit öncesinde tüm testlerin geçtiğini doğrulayın:

```bash
python -m unittest discover -s tests -v
```
