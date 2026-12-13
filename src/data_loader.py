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

        hotels = (
            Hotel(
                name=f"{city_label} Merkez Butik Pansiyon",
                tier=BudgetTier.EKONOMIK,
                nightly_price_try=round(1350 * idx / 50) * 50,
                rating=4.2,
                district="Merkez",
                breakfast_included=True,
                amenities=("Wi-Fi", "Kahvaltı", "Merkezi Konum"),
            ),
            Hotel(
                name=f"{city_label} Park City Hotel",
                tier=BudgetTier.ORTA,
                nightly_price_try=round(2900 * idx / 50) * 50,
                rating=4.6,
                district="Merkez",
                breakfast_included=True,
                amenities=("Kahvaltı", "Wi-Fi", "Otopark", "Restoran"),
            ),
            Hotel(
                name=f"Grand {city_label} Thermal & Spa Hotel",
                tier=BudgetTier.LUKS,
                nightly_price_try=round(6200 * idx / 50) * 50,
                rating=4.8,
                district="Merkez",
                breakfast_included=True,
                amenities=("Spa", "Kapalı Havuz", "Açık Büfe Kahvaltı", "Fitness"),
            ),
        )

        # Her mekan için şehir merkezi çevresinde gerçekçi küçük koordinat dağılımı oluşturulur.
        offsets = [(0.008, -0.006), (-0.012, 0.014), (0.015, 0.011), (-0.006, -0.012)]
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

        hotels = tuple(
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
        )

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

        return City(
            id=item["id"],
            name=item["name"],
            country=item["country"],
            is_domestic=bool(item["is_domestic"]),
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
