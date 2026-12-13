"""Destinasyon ve Türkiye 81 il veri setlerini yükleyen ve sorgulayan modül."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from src.models import (
    Attraction,
    BudgetTier,
    City,
    Hotel,
    ProvinceInfo,
    TransportMode,
    TransportRoute,
)

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "destinations.json"
DEFAULT_PROVINCES_PATH = (
    Path(__file__).resolve().parent.parent / "data" / "turkey_81_provinces.json"
)

_TR_NORMALIZE_TABLE = str.maketrans(
    {
        "İ": "i",
        "I": "i",
        "ı": "i",
        "Ş": "s",
        "ş": "s",
        "Ğ": "g",
        "ğ": "g",
        "Ü": "u",
        "ü": "u",
        "Ö": "o",
        "ö": "o",
        "Ç": "c",
        "ç": "c",
    }
)

# Günlük konuşmada sık kullanılan şehir/turistik bölge kısaltmaları
CITY_ALIASES: dict[str, str] = {
    "urfa": "sanliurfa",
    "antep": "gaziantep",
    "maras": "kahramanmaras",
    "afyon": "afyonkarahisar",
    "safranbolu": "karabuk",
    "bodrum": "mugla",
    "marmaris": "mugla",
    "datca": "mugla",
    "akyaka": "mugla",
    "oludeniz": "fethiye",
    "alacati": "izmir",
    "cesme": "izmir",
    "efes": "izmir",
    "pamukkale": "denizli",
    "abant": "bolu",
    "yedigoller": "bolu",
    "sapanca": "sakarya",
    "amasra": "bartin",
    "ayvalik": "balikesir",
    "cunda": "balikesir",
    "bozcaada": "canakkale",
    "uludag": "bursa",
    "palandoken": "erzurum",
    "erciyes": "kayseri",
    "uzungol": "trabzon",
    "sumela": "trabzon",
    "ayder": "rize",
    "nemrut": "adiyaman",
    "gobeklitepe": "sanliurfa",
    "salda": "burdur",
    "alanya": "antalya",
    "kas": "antalya",
    "side": "antalya",
    "goreme": "kapadokya",
    "urgup": "kapadokya",
    "nevsehir": "kapadokya",
    "izmit": "kocaeli",
    "adapazari": "sakarya",
    "antakya": "hatay",
    "icel": "mersin",
}

_REGION_BEST_SEASONS: dict[str, tuple[str, ...]] = {
    "Akdeniz": ("ilkbahar", "yaz", "sonbahar"),
    "Ege": ("ilkbahar", "yaz", "sonbahar"),
    "Marmara": ("ilkbahar", "yaz", "sonbahar"),
    "Karadeniz": ("ilkbahar", "yaz", "sonbahar"),
    "İç Anadolu": ("ilkbahar", "sonbahar"),
    "Doğu Anadolu": ("ilkbahar", "yaz", "kis"),
    "Güneydoğu Anadolu": ("ilkbahar", "sonbahar"),
}

_REGION_LOCAL_DISHES: dict[str, tuple[str, ...]] = {
    "Akdeniz": ("Tahinli Piyaz", "Adana / Şiş Kebap", "Tantuni", "Künefe & Yanıksı Dondurma"),
    "Ege": ("Zeytinyağlı Ege Otları", "Boyoz & Kumru", "Çökertme Kebabı", "Sakızlı Muhallebi"),
    "Marmara": ("İskender Kebap", "Tava Ciğer & Tekirdağ Köfte", "Taze Boğaz Balığı", "Kemalpaşa & Kestane Şekeri"),
    "Karadeniz": ("Tereyağlı Kuymak / Muhlama", "Karadeniz Pidesi", "Hamsi Tava", "Hamsiköy Sütlacı"),
    "İç Anadolu": ("Kayseri Mantısı", "Etli Ekmek & Testi Kebabı", "Çibörek", "Höşmerim"),
    "Doğu Anadolu": ("Kars Kazı & Gravyer Peyniri", "Erzurum Cağ Kebabı", "Van Otlu Peynirli Kahvaltı", "Kadayıf Dolması"),
    "Güneydoğu Anadolu": ("Antep Baklavası & Katmer", "Beyran & Çiğ Köfte", "Kaburga Dolması", "Mırra & Menengiç Kahvesi"),
}

_CITY_SPECIFIC_DISHES: dict[str, tuple[str, ...]] = {
    "istanbul": ("Eminönü Balık Ekmek", "Sultanahmet Köftesi", "Ortaköy Kumpiri & Waffle", "Türk Kahvesi, Boza & Lokum"),
    "ankara": ("Ankara Tavası", "Aspava & Yaprak Döner", "Beypazarı Kurusu & Güveç", "Çubuk Turşusu & Kokoreç"),
    "bursa": ("Tarihi Bursa İskender Kebabı", "Pideli Köfte", "Cantık", "Kestane Şekeri & Kemalpaşa"),
    "adana": ("Zırh Kıyması Adana Kebabı", "Şalgam & Ciğer", "Şırdan", "Bici Bici & Halka Tatlısı"),
    "hatay": ("Közde Antakya Künefesi", "Tepsi & Kağıt Kebabı", "Humus, Babagannuş & Muhammara", "Oruk & Zahter Salatası"),
    "konya": ("Taş Fırın Etli Ekmek", "Konya Fırın Kebabı", "Bamya Çorbası", "Saç Arası Tatlısı"),
    "van": ("Meşhur Serpme Van Kahvaltısı", "Otlu Peynir & Murtuğa", "Kavut", "İnci Kefali Izgara"),
    "erzurum": ("Oltu Cağ Kebabı", "Ayran Aşı Çorbası", "Lor Dolması", "Kadayıf Dolması"),
    "kayseri": ("El Açması Kayseri Mantısı", "Pastırma & Sucuk", "Yağlama", "Nevzine Tatlısı"),
    "rize": ("Tereyağlı Muhlama", "Rize Kavurması", "Karalahana Sarması", "Laz Böreği & Rize Çayı"),
    "diyarbakir": ("Diyarbakır Ciğer Kebabı", "Kaburga Dolması", "Meftune", "Burma Kadayıf"),
    "mugla": ("Çökertme Kebabı", "Kabak Çiçeği Dolması", "Taze Ege Balıkları", "Muğla Saraylısı"),
    "canakkale": ("Bozcaada Deniz Ürünleri", "Sardalya Izgara", "Ezine Peyniri", "Peynir Helvası"),
    "antalya": ("Tahinli Antalya Piyazı", "Şiş Köfte", "Hibeş", "Yanıksı Dondurma & Kabak Tatlısı"),
    "kapadokya": ("Çömlekte Testi Kebabı", "Nevşehir Tavası", "Düğü Çorbası", "Ürgüp Köftür & Kabak Çekirdeği"),
    "izmir": ("Sıcak Boyoz & Yumurta", "Çeşme Kumrusu", "İzmir Bomba", "Zeytinyağlı Enginar & Deniz Ürünleri"),
    "trabzon": ("Tereyağlı Kuymak", "Akçaabat Köftesi", "Sürmene Pidesi", "Hamsiköy Sütlacı"),
    "fethiye": ("Taze Balık Pazarı Izgara", "Ege Mezeleri", "Sıkma & Gözleme", "Tahinli Kabak Tatlısı"),
    "kars": ("Tandırda Kars Kazı", "Eski Kaşar & Gravyer Peyniri", "Hangel (Kars Mantısı)", "Umaç Helvası & Bal-Kaymak"),
    "gaziantep": ("Sabah Katmeri", "Beyran Çorbası", "Ali Nazik & Küşleme", "Fıstıklı Antep Baklavası"),
    "sanliurfa": ("Urfa Kebabı & Ciğer", "Etsiz Çiğ Köfte", "Ağzı Açık & Borani", "Şıllık Tatlısı & Mırra"),
    "mardin": ("Kaburga Dolması", "Sembusek (Kapalı Lahmacun)", "İkbebet (İçli Köfte)", "Süryani Çöreği & Badem Şekeri"),
    "eskisehir": ("Çıtır Çibörek", "Balaban Köfte", "Met Helvası", "Kalabak Suyu & Boza"),
    "roma": ("Cacio e Pepe & Carbonara", "Roma Usulü İnce Pizza", "Supplì", "Artisan İtalyan Gelato & Tiramisu"),
    "paris": ("Taze Tereyağlı Kruvasan", "Soğan Çorbası (Soupe à l'Oignon)", "Crêpe & Galette", "Makaron & Crème Brûlée"),
    "barselona": ("Deniz Ürünlü Paella", "Patatas Bravas & Tapas", "Churros con Chocolate", "Crema Catalana"),
    "prag": ("Gulaş & Ekmek Köftesi (Knedlíky)", "Svíčková", "Sıcak Tarçınlı Trdelník", "Çek Hamur İşleri"),
    "viyana": ("Viyana Şinitzeli (Wiener Schnitzel)", "Sachertorte", "Apfelstrudel", "Viyana Melange Kahvesi"),
    "atina": ("Souvlaki & Gyros", "Yunan Salatası (Horiatiki)", "Moussaka", "Loukoumades & Freddo Espresso"),
    "belgrad": ("Balkan Ćevapi & Pljeskavica", "Kajmak & Boşnak Böreği", "Sarma", "Trileçe & Balkan Kahvesi"),
}

_CITY_EXTRA_HOTELS: dict[str, tuple[tuple[str, str, float, float, str, bool, tuple[str, ...]], ...]] = {
    "antalya": (
        ("Alp Paşa Hotel", "ekonomik", 2900, 4.5, "Kaleiçi", True, ("Tarihi Konak", "Havuz", "Kahvaltı")),
        ("Crowne Plaza Antalya", "orta", 5400, 4.6, "Konyaaltı", True, ("Deniz Manzarası", "Spa", "Kahvaltı")),
        ("Rixos Downtown Antalya", "luks", 10400, 4.7, "Konyaaltı", True, ("5 Yıldız", "Özel Plaj", "Spa", "Havuz")),
    ),
    "kapadokya": (
        ("Kelebek Special Cave Hotel", "ekonomik", 3200, 4.7, "Göreme", True, ("Mağara Oda", "Hamam", "Kahvaltı")),
        ("Cappadocia Cave Suites", "orta", 5900, 4.7, "Göreme", True, ("Balon Seyir Terası", "Kaya Oda", "Kahvaltı")),
        ("Argos in Cappadocia", "luks", 14200, 4.9, "Uçhisar", True, ("Vadi Manzarası", "Lüks Süit", "Restoran")),
    ),
    "izmir": (
        ("Park Inn by Radisson İzmir", "ekonomik", 3100, 4.4, "Konak / Kordon", True, ("Deniz Manzarası", "Kahvaltı", "Wi-Fi")),
        ("Key Hotel", "orta", 5600, 4.7, "Konak", True, ("Butik Tasarım", "Körfez Manzarası", "Kahvaltı")),
        ("Mövenpick Hotel İzmir", "luks", 7400, 4.6, "Alsancak", True, ("5 Yıldız", "Spa", "Kapalı Havuz", "Kahvaltı")),
    ),
    "trabzon": (
        ("Uzungöl İnan Kardeşler Hotel", "ekonomik", 2600, 4.4, "Uzungöl", True, ("Göl Yakını", "Karadeniz Kahvaltısı", "Wi-Fi")),
        ("Ramada Plaza by Wyndham Trabzon", "orta", 4900, 4.5, "Yalıncak", True, ("Özel Plaj", "Spa", "Havuz", "Kahvaltı")),
        ("Radisson Blu Hotel Trabzon", "luks", 6400, 4.6, "Boztepe", True, ("Panoramik Manzara", "Spa", "Havuz", "Kahvaltı")),
    ),
    "fethiye": (
        ("Alesta Yacht Hotel", "ekonomik", 3100, 4.5, "Fethiye Marina", True, ("Spa", "Havuz", "Kahvaltı")),
        ("Ece Saray Marina Resort", "orta", 6200, 4.6, "Fethiye Marina", True, ("Marina Manzarası", "Spa", "Kahvaltı")),
        ("Liberty Lykia", "luks", 13200, 4.8, "Ölüdeniz / Kıdrak", True, ("Her Şey Dahil", "Özel Plaj", "Aquapark", "Spa")),
    ),
    "roma": (
        ("The Hive Hotel", "ekonomik", 5400, 4.4, "Termini / Santa Maria", True, ("Çatı Terası", "Spa", "Wi-Fi")),
        ("Hotel Quirinale", "orta", 9200, 4.5, "Via Nazionale", True, ("Tarihi Otel", "İç Bahçe", "Kahvaltı")),
        ("Hotel Santa Maria", "luks", 12500, 4.8, "Trastevere", True, ("Avlu Bahçe", "Butik", "Kahvaltı")),
    ),
    "paris": (
        ("Hôtel Le Mareuil", "ekonomik", 6800, 4.5, "11. Bölge", True, ("Butik", "Hammam", "Wi-Fi")),
        ("Citadines Tour Eiffel Paris", "orta", 10200, 4.5, "15. Bölge", False, ("Eyfel Yakını", "Mutfaklı Oda", "Wi-Fi")),
        ("Hôtel Lutetia", "luks", 26000, 4.8, "Saint-Germain-des-Prés", True, ("5 Yıldız Saray", "Akasha Spa", "Fine Dining")),
    ),
    "barselona": (
        ("Praktik Bakery", "ekonomik", 5200, 4.5, "Eixample", True, ("Kendi Fırını", "Merkezi", "Wi-Fi")),
        ("H10 Cubik", "orta", 9600, 4.7, "Via Laietana", True, ("Çatı Havuzu", "Modern Tasarım", "Kahvaltı")),
        ("Hotel Arts Barcelona", "luks", 19800, 4.7, "Port Olímpic", True, ("5 Yıldız", "Deniz Manzarası", "Michelin Restoran")),
    ),
    "prag": (
        ("Sophie's Hostel", "ekonomik", 2400, 4.5, "Nové Město", False, ("Butik Hostel & Özel Oda", "Wi-Fi", "Merkezi")),
        ("Hotel Kings Court", "orta", 8600, 4.7, "Cumhuriyet Meydanı", True, ("5 Yıldız", "Spa", "Kahvaltı")),
        ("Augustine, a Luxury Collection Hotel", "luks", 15800, 4.8, "Malá Strana", True, ("Tarihi Manastır", "Spa", "Kale Yakını")),
    ),
    "viyana": (
        ("Wombat's City Hostel Vienna", "ekonomik", 2600, 4.5, "Naschmarkt", False, ("Özel Oda & Hostel", "Wi-Fi", "Merkezi")),
        ("Hotel Rathaus Wein & Design", "orta", 8900, 4.7, "Josefstadt", True, ("Butik Tasarım", "Kahvaltı", "Wi-Fi")),
        ("Park Hyatt Vienna", "luks", 22500, 4.8, "Am Hof (1. Bölge)", True, ("Tarihi Banka Binası", "Kapalı Havuz", "Spa")),
    ),
    "atina": (
        ("Athens Studios", "ekonomik", 2500, 4.4, "Makrygianni", False, ("Akropolis Yakını", "Wi-Fi", "Teras")),
        ("A for Athens", "orta", 6800, 4.6, "Monastiraki", True, ("Akropolis Manzaralı Teras", "Kahvaltı", "Merkezi")),
        ("King George, a Luxury Collection Hotel", "luks", 16400, 4.7, "Syntagma", True, ("5 Yıldız", "Tudor Hall Restoran", "Concierge")),
    ),
    "belgrad": (
        ("Garni Hotel Nevski", "ekonomik", 3100, 4.5, "Stari Grad", True, ("Kahvaltı", "Merkezi Konum", "Wi-Fi")),
        ("Metropol Palace Belgrade", "orta", 7200, 4.6, "Tašmajdan", True, ("5 Yıldız", "Kapalı Havuz", "Spa", "Kahvaltı")),
        ("Hilton Belgrade", "luks", 8900, 4.6, "Slavija Meydanı", True, ("SkyLounge Teras", "Spa", "Kahvaltı")),
    ),
}


def normalize_text(text: str) -> str:
    """Türkçe karakter duyarlılığını kaldırarak karşılaştırma için metni sadeleştirir."""
    return text.strip().translate(_TR_NORMALIZE_TABLE).lower()


class TravelDataRepository:
    """Öne çıkan destinasyonlar, Türkiye'nin 81 ili ve döviz kurlarını yöneten depo sınıfı."""

    def __init__(
        self,
        data_path: Path | str = DEFAULT_DATA_PATH,
        provinces_path: Path | str = DEFAULT_PROVINCES_PATH,
    ) -> None:
        self.data_path = Path(data_path)
        self.provinces_path = Path(provinces_path)
        self._departure_cities: list[str] = []
        self._exchange_rates_try: dict[str, float] = {}
        self._featured_ids: set[str] = set()
        self._cities: dict[str, City] = {}
        self._provinces: dict[str, ProvinceInfo] = {}
        self._load()

    def _load(self) -> None:
        if not self.data_path.exists():
            raise FileNotFoundError(f"Veri dosyası bulunamadı: {self.data_path}")

        with self.data_path.open("r", encoding="utf-8") as file:
            raw = json.load(file)

        self._departure_cities = list(raw.get("departure_cities", []))
        self._exchange_rates_try = {
            k: float(v) for k, v in raw.get("exchange_rates_try", {"TRY": 1.0}).items()
        }

        for item in raw.get("cities", []):
            city = self._parse_city(item)
            self._cities[city.id] = city
            self._featured_ids.add(city.id)

        if self.provinces_path.exists():
            self._load_provinces()

    def _load_provinces(self) -> None:
        with self.provinces_path.open("r", encoding="utf-8") as file:
            raw = json.load(file)

        for item in raw.get("provinces", []):
            short_name = item["name"].split(" (")[0]
            province = ProvinceInfo(
                plate=int(item["plate"]),
                id=item["id"],
                name=short_name,
                region=item["region"],
                lat=float(item["lat"]),
                lon=float(item["lon"]),
                has_airport=bool(item["has_airport"]),
                has_train=bool(item["has_train"]),
                cost_index=float(item["cost_index"]),
            )
            self._provinces[province.id] = province

            if short_name not in self._departure_cities:
                self._departure_cities.append(short_name)

            # Detaylı kürasyonlu veri setinde zaten olmayan illeri otomatik City modeline çevir.
            if province.id not in self._cities and province.id != "nevsehir":
                self._cities[province.id] = self._build_city_from_province(item, province)

    @staticmethod
    def _build_city_from_province(item: dict, province: ProvinceInfo) -> City:
        """81 il kataloğundaki bir ili otel, mekan ve günlük giderleriyle City nesnesine dönüştürür."""
        idx = province.cost_index
        city_label = province.name

        # Uydurma otel ismi üretilmez: çevrimiçi modda canlı Photon/Nominatim/Google Hotels'ten
        # gerçek oteller çekilir; çevrimdışı modda dürüstçe bütçe profili tahmini sunulur.
        hotels = (
            Hotel(
                name=f"Ekonomik Konaklama Profili ({city_label} — Pansiyon / 2-3★)",
                tier=BudgetTier.EKONOMIK,
                nightly_price_try=float(round(1350 * idx / 50) * 50),
                rating=4.2,
                district=city_label,
                breakfast_included=True,
                amenities=("Wi-Fi", "Kahvaltı", "Çevrimdışı Bütçe Tahmini"),
                source="Bütçe Profili (Çevrimdışı)",
            ),
            Hotel(
                name=f"Orta Segment Konaklama Profili ({city_label} — 3-4★ Otel)",
                tier=BudgetTier.ORTA,
                nightly_price_try=float(round(2900 * idx / 50) * 50),
                rating=4.5,
                district=city_label,
                breakfast_included=True,
                amenities=("Kahvaltı", "Wi-Fi", "Çevrimdışı Bütçe Tahmini"),
                source="Bütçe Profili (Çevrimdışı)",
            ),
            Hotel(
                name=f"Üst Segment Konaklama Profili ({city_label} — 4-5★ Otel / Spa)",
                tier=BudgetTier.LUKS,
                nightly_price_try=float(round(6100 * idx / 50) * 50),
                rating=4.8,
                district=city_label,
                breakfast_included=True,
                amenities=("Spa / Havuz", "Kahvaltı", "Çevrimdışı Bütçe Tahmini"),
                source="Bütçe Profili (Çevrimdışı)",
            ),
        )

        # Her mekan için şehir merkezi çevresinde gerçekçi küçük koordinat dağılımı oluşturulur.
        offsets = [
            (0.008, -0.006),
            (-0.012, 0.014),
            (0.015, 0.011),
            (-0.006, -0.012),
            (0.004, 0.009),
            (-0.009, -0.004),
            (0.011, -0.014),
        ]
        attractions: list[Attraction] = []
        for i, hl in enumerate(item.get("highlights", [])):
            name, category, fee, duration, desc = hl
            dlat, dlon = offsets[i % len(offsets)]
            attractions.append(
                Attraction(
                    name=name,
                    category=category,
                    entry_fee_try=float(fee),
                    duration_hours=float(duration),
                    rating=round(4.6 + (i % 3) * 0.1, 1),
                    district=city_label,
                    lat=round(province.lat + dlat, 4),
                    lon=round(province.lon + dlon, 4),
                    description=desc,
                )
            )

        raw_dishes = item.get("local_dishes")
        dishes = (
            tuple(raw_dishes)
            if raw_dishes
            else _CITY_SPECIFIC_DISHES.get(
                province.id,
                _REGION_LOCAL_DISHES.get(province.region, ("Yöresel Ana Yemek", "Ev Yemekleri", "Yöresel Tatlı")),
            )
        )
        tips = (
            f"{city_label} için en ideal dönemler: {', '.join(_REGION_BEST_SEASONS.get(province.region, ('ilkbahar', 'sonbahar')))}.",
            "Müzekart ile T.C. Kültür ve Turizm Bakanlığı'na bağlı müze ve ören yerlerinde büyük indirim sağlayabilirsiniz.",
            "Şehir içi ulaşımda yerel kart veya merkezi otel seçimi yürüyerek gezmeyi kolaylaştırır.",
        )

        return City(
            id=province.id,
            name=item["name"],
            country="Türkiye",
            is_domestic=True,
            currency="TRY",
            visa_required=False,
            description=item["description"],
            best_seasons=_REGION_BEST_SEASONS.get(
                province.region, ("ilkbahar", "yaz", "sonbahar")
            ),
            daily_food_cost_try={
                "ekonomik": float(round(450 * idx / 10) * 10),
                "orta": float(round(900 * idx / 10) * 10),
                "luks": float(round(1900 * idx / 10) * 10),
            },
            daily_local_transport_try=float(round(140 * idx / 10) * 10),
            transport_routes=(),
            hotels=hotels,
            attractions=tuple(attractions),
            local_dishes=dishes,
            travel_tips=tips,
        )

    @staticmethod
    def _parse_city(item: dict) -> City:
        routes = tuple(
            TransportRoute(
                departure_city=r["departure_city"],
                mode=TransportMode(r["mode"]),
                one_way_price_try=float(r["one_way_price_try"]),
                duration_hours=float(r["duration_hours"]),
                distance_km=int(r["distance_km"]),
                provider=r["provider"],
            )
            for r in item.get("transport_routes", [])
        )

        hotels_list = [
            Hotel(
                name=h["name"],
                tier=BudgetTier(h["tier"]),
                nightly_price_try=float(h["nightly_price_try"]),
                rating=float(h["rating"]),
                district=h["district"],
                breakfast_included=bool(h.get("breakfast_included", False)),
                amenities=tuple(h.get("amenities", [])),
            )
            for h in item.get("hotels", [])
        ]
        for extra_h in _CITY_EXTRA_HOTELS.get(item["id"], ()):
            h_name, h_tier, h_price, h_rating, h_dist, h_brk, h_am = extra_h
            hotels_list.append(
                Hotel(
                    name=h_name,
                    tier=BudgetTier(h_tier),
                    nightly_price_try=float(h_price),
                    rating=float(h_rating),
                    district=h_dist,
                    breakfast_included=h_brk,
                    amenities=h_am,
                )
            )
        hotels = tuple(sorted(hotels_list, key=lambda h: h.nightly_price_try))

        attractions = tuple(
            Attraction(
                name=a["name"],
                category=a["category"],
                entry_fee_try=float(a["entry_fee_try"]),
                duration_hours=float(a["duration_hours"]),
                rating=float(a["rating"]),
                district=a["district"],
                lat=float(a["lat"]),
                lon=float(a["lon"]),
                description=a["description"],
            )
            for a in item.get("attractions", [])
        )

        is_domestic = bool(item["is_domestic"])
        dishes = _CITY_SPECIFIC_DISHES.get(item["id"], ("Yöresel Ana Yemek", "Sokak Lezzetleri", "Yerel Tatlı"))
        if is_domestic:
            tips = (
                "Müzekart ile ören yeri ve müze girişlerinde ciddi tasarruf sağlayabilirsiniz.",
                "Popüler dönemlerde erken otel rezervasyonu bütçeyi %15-%25 azaltır.",
                "Yerel lezzetler için turistik ana caddeler yerine mahalle lokantalarını deneyin.",
            )
        else:
            tips = (
                "Pasaport geçerlilik sürenizin dönüş tarihinden itibaren en az 6 ay olmasına dikkat edin.",
                "Büyük müzeler için biletleri online önceden almak sıra beklemenizi önler.",
                "Yurt dışında komisyonsuz kart veya nakit yerel para birimi bulundurmak avantaj sağlar.",
            )

        return City(
            id=item["id"],
            name=item["name"],
            country=item["country"],
            is_domestic=is_domestic,
            currency=item["currency"],
            visa_required=bool(item["visa_required"]),
            description=item["description"],
            best_seasons=tuple(item.get("best_seasons", [])),
            daily_food_cost_try={
                k: float(v) for k, v in item.get("daily_food_cost_try", {}).items()
            },
            daily_local_transport_try=float(item.get("daily_local_transport_try", 0.0)),
            transport_routes=routes,
            hotels=hotels,
            attractions=attractions,
            local_dishes=dishes,
            travel_tips=tips,
        )

    @property
    def departure_cities(self) -> list[str]:
        """Desteklenen tüm Türkiye çıkış şehirlerinin (81 il) listesi."""
        return list(self._departure_cities)

    @property
    def exchange_rates_try(self) -> dict[str, float]:
        """1 birim yabancı para biriminin TL karşılığı."""
        return dict(self._exchange_rates_try)

    def list_provinces(self) -> list[ProvinceInfo]:
        """Türkiye'nin 81 ilini plaka sırasına göre döndürür."""
        return sorted(self._provinces.values(), key=lambda p: p.plate)

    def get_province_info(self, identifier: str) -> Optional[ProvinceInfo]:
        """İl adı, kimliği veya plaka koduna göre ProvinceInfo döndürür."""
        key = normalize_text(identifier)
        if key.isdigit():
            plate = int(key)
            for prov in self._provinces.values():
                if prov.plate == plate:
                    return prov

        alias_target = CITY_ALIASES.get(key)
        if alias_target == "kapadokya":
            return self._provinces.get("nevsehir")
        if alias_target == "fethiye":
            return self._provinces.get("mugla")
        if alias_target and alias_target in self._provinces:
            return self._provinces[alias_target]

        if key == "kapadokya":
            return self._provinces.get("nevsehir")
        if key == "fethiye":
            return self._provinces.get("mugla")
        if key in self._provinces:
            return self._provinces[key]

        for prov in self._provinces.values():
            if normalize_text(prov.name) == key:
                return prov
        return None

    def list_cities(
        self,
        domestic_only: Optional[bool] = None,
        visa_free_only: bool = False,
        featured_only: bool = False,
    ) -> list[City]:
        """Şehirleri filtreleyerek listeler (featured_only=True ile öne çıkan 12 şehir döner)."""
        result = list(self._cities.values())
        if featured_only:
            result = [c for c in result if c.id in self._featured_ids]
        if domestic_only is True:
            result = [c for c in result if c.is_domestic]
        elif domestic_only is False:
            result = [c for c in result if not c.is_domestic]
        if visa_free_only:
            result = [c for c in result if not c.visa_required]
        return sorted(result, key=lambda c: (not c.is_domestic, c.name))

    def get_city(self, identifier: str) -> City:
        """Şehir kimliği, adı, plaka kodu veya popüler kısaltmasına göre şehir döndürür."""
        key = normalize_text(identifier)

        # Plaka kodu ile doğrudan erişim (örn. "36" -> Kars)
        if key.isdigit():
            prov = self.get_province_info(key)
            if prov is not None:
                city_id = "kapadokya" if prov.id == "nevsehir" else prov.id
                if city_id in self._cities:
                    return self._cities[city_id]

        if key in CITY_ALIASES:
            key = CITY_ALIASES[key]

        if key in self._cities:
            return self._cities[key]

        for city in self._cities.values():
            if normalize_text(city.name) == key:
                return city

        for city in self._cities.values():
            if key in normalize_text(city.name):
                return city

        raise KeyError(
            f"'{identifier}' şehri bulunamadı. Türkiye'nin 81 ilinden herhangi birini "
            "veya yurt dışı şehirlerinden (Roma, Paris, Barselona, Prag, Viyana, Atina, Belgrad) "
            "birini girebilirsiniz."
        )

    def resolve_departure_city(self, departure_city: str) -> str:
        """Kullanıcının girdiği çıkış şehrini (81 il dahil) standart isme eşler."""
        prov = self.get_province_info(departure_city)
        if prov is not None:
            return prov.name

        target = normalize_text(departure_city)
        for city in self._departure_cities:
            if normalize_text(city) == target:
                return city

        raise ValueError(
            f"Desteklenmeyen çıkış şehri: '{departure_city}'. "
            "Türkiye'nin 81 ilinden herhangi birini girebilirsiniz."
        )

    def list_categories(self) -> list[str]:
        """Veri setindeki tüm benzersiz mekan kategorilerini döndürür."""
        categories = {a.category for city in self._cities.values() for a in city.attractions}
        return sorted(categories)
