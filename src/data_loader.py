"""Destinasyon veri setini JSON dosyasından yükleyen ve sorgulayan modül."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from src.models import Attraction, BudgetTier, City, Hotel, TransportMode, TransportRoute

DEFAULT_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "destinations.json"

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


def normalize_text(text: str) -> str:
    """Türkçe karakter duyarlılığını kaldırarak karşılaştırma için metni sadeleştirir."""
    return text.strip().translate(_TR_NORMALIZE_TABLE).lower()


class TravelDataRepository:
    """Şehir, ulaşım, otel, mekan ve döviz kuru verilerini yöneten depo sınıfı."""

    def __init__(self, data_path: Path | str = DEFAULT_DATA_PATH) -> None:
        self.data_path = Path(data_path)
        self._departure_cities: list[str] = []
        self._exchange_rates_try: dict[str, float] = {}
        self._cities: dict[str, City] = {}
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
        """Desteklenen Türkiye çıkış şehirlerinin listesi."""
        return list(self._departure_cities)

    @property
    def exchange_rates_try(self) -> dict[str, float]:
        """1 birim yabancı para biriminin TL karşılığı."""
        return dict(self._exchange_rates_try)

    def list_cities(
        self,
        domestic_only: Optional[bool] = None,
        visa_free_only: bool = False,
    ) -> list[City]:
        """Şehirleri yurt içi/dışı veya vizesiz olma durumuna göre filtreleyerek listeler."""
        result = list(self._cities.values())
        if domestic_only is True:
            result = [c for c in result if c.is_domestic]
        elif domestic_only is False:
            result = [c for c in result if not c.is_domestic]
        if visa_free_only:
            result = [c for c in result if not c.visa_required]
        return sorted(result, key=lambda c: (not c.is_domestic, c.name))

    def get_city(self, identifier: str) -> City:
        """Şehir kimliği veya adına göre (Türkçe karakter esnekliği ile) şehir döndürür."""
        key = normalize_text(identifier)
        if key in self._cities:
            return self._cities[key]
        for city in self._cities.values():
            if normalize_text(city.name) == key or key in normalize_text(city.name):
                return city
        available = ", ".join(c.name for c in self.list_cities())
        raise KeyError(f"'{identifier}' şehri bulunamadı. Mevcut şehirler: {available}")

    def resolve_departure_city(self, departure_city: str) -> str:
        """Kullanıcının girdiği çıkış şehrini veri setindeki standart isme eşler."""
        target = normalize_text(departure_city)
        for city in self._departure_cities:
            if normalize_text(city) == target:
                return city
        available = ", ".join(self._departure_cities)
        raise ValueError(f"Desteklenmeyen çıkış şehri: '{departure_city}'. Seçenekler: {available}")

    def list_categories(self) -> list[str]:
        """Veri setindeki tüm benzersiz mekan kategorilerini döndürür."""
        categories = {a.category for city in self._cities.values() for a in city.attractions}
        return sorted(categories)
