"""Türkiye çıkışlı ulaşım seçeneklerini ve maliyetlerini hesaplayan modül.

Kürasyonlu şehir çiftleri için doğrudan veri setindeki tarifeleri, Türkiye'nin
diğer tüm 81 il kombinasyonları ve yurt dışı aktarmaları için ise Haversine
mesafesine dayalı dinamik ulaşım modelini (Uçak, Otobüs, YHT/Doğu Ekspresi,
Kişisel Araç) kullanır.
"""

from __future__ import annotations

import math
from typing import Optional

from src.data_loader import TravelDataRepository, normalize_text
from src.models import City, ProvinceInfo, Season, TransportEstimate, TransportMode, TransportRoute

SEASON_MULTIPLIERS: dict[Season, float] = {
    Season.DUSUK: 0.85,
    Season.NORMAL: 1.00,
    Season.YUKSEK: 1.30,
}

CAR_CAPACITY = 4
ROAD_TORTUOSITY_FACTOR = 1.24

YHT_CORRIDOR_IDS = {
    "istanbul",
    "kocaeli",
    "sakarya",
    "bilecik",
    "eskisehir",
    "ankara",
    "konya",
    "karaman",
    "yozgat",
    "sivas",
}

DOGU_EKSPRESI_IDS = {"ankara", "kirikkale", "kayseri", "sivas", "erzincan", "erzurum", "kars"}
MAJOR_INTL_HUBS = {"istanbul", "ankara", "izmir", "antalya"}


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """İki coğrafi koordinat arasındaki kuş uçuşu mesafeyi kilometre cinsinden hesaplar."""
    earth_radius_km = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(d_lon / 2) ** 2
    )
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return earth_radius_km * c


class TransportCalculator:
    """Seçilen çıkış şehrinden hedef şehre ulaşım maliyetlerini ve sürelerini hesaplar."""

    def __init__(self, repository: Optional[TravelDataRepository] = None) -> None:
        self._repository = repository

    def _get_repository(self) -> TravelDataRepository:
        if self._repository is None:
            self._repository = TravelDataRepository()
        return self._repository

    def get_available_routes(self, city: City, departure_city: str) -> list[TransportRoute]:
        """Belirtilen çıkış şehrinden hedef şehre mevcut tüm ulaşım hatlarını döndürür."""
        target = normalize_text(departure_city)
        repo = self._get_repository()

        dep_prov = repo.get_province_info(departure_city)
        dest_prov = repo.get_province_info(city.id) if city.is_domestic else None

        if dep_prov is not None and dest_prov is not None and dep_prov.id == dest_prov.id:
            raise ValueError(f"Çıkış şehri ile hedef şehir aynı olamaz ({dep_prov.name}).")

        # 1. Öncelikle veri setinde kayıtlı doğrudan kürasyonlu hatları kontrol et.
        curated = [
            route
            for route in city.transport_routes
            if normalize_text(route.departure_city) == target
        ]
        if curated:
            return curated

        # 2. Kayıtlı hat yoksa Türkiye'nin 81 il koordinatları üzerinden dinamik hesapla.
        if dep_prov is None:
            raise ValueError(
                f"Desteklenmeyen çıkış şehri: '{departure_city}'. "
                "Türkiye'nin 81 ilinden herhangi birini girebilirsiniz."
            )

        return self._synthesize_routes(dep_prov=dep_prov, city=city, dest_prov=dest_prov)

    @staticmethod
    def _synthesize_routes(
        dep_prov: ProvinceInfo,
        city: City,
        dest_prov: Optional[ProvinceInfo],
    ) -> list[TransportRoute]:
        """Haversine mesafesi, havalimanı ve demiryolu verisine göre ulaşım seçenekleri üretir."""
        if city.is_domestic and dest_prov is not None:
            air_km = haversine_km(dep_prov.lat, dep_prov.lon, dest_prov.lat, dest_prov.lon)
            road_km = max(35, int(round(air_km * ROAD_TORTUOSITY_FACTOR)))
            routes: list[TransportRoute] = []

            # Kişisel araç (yakıt + otoyol)
            car_price = max(250.0, float(round((road_km * 3.4 + (150 if road_km > 250 else 0)) / 50) * 50))
            routes.append(
                TransportRoute(
                    departure_city=dep_prov.name,
                    mode=TransportMode.ARAC,
                    one_way_price_try=car_price,
                    duration_hours=round(max(0.6, road_km / 82.0), 1),
                    distance_km=road_km,
                    provider="Kişisel Araç (Yakıt + Geçiş Tahmini)",
                )
            )

            # Şehirlerarası otobüs (81 ilin tamamı arasında mevcut)
            bus_price = max(250.0, float(round((180 + road_km * 1.15) / 50) * 50))
            routes.append(
                TransportRoute(
                    departure_city=dep_prov.name,
                    mode=TransportMode.OTOBUS,
                    one_way_price_try=bus_price,
                    duration_hours=round(road_km / 68.0 + 0.5, 1),
                    distance_km=road_km,
                    provider="Şehirlerarası Otobüs (Kamil Koç / Pamukkale / Yerel)",
                )
            )

            # İç hat uçuş (her iki ilde de havalimanı varsa ve mesafe uygunsa)
            if dep_prov.has_airport and dest_prov.has_airport and air_km >= 240:
                flight_price = float(round((1250 + air_km * 1.05) / 50) * 50)
                routes.append(
                    TransportRoute(
                        departure_city=dep_prov.name,
                        mode=TransportMode.UCAK,
                        one_way_price_try=flight_price,
                        duration_hours=round(air_km / 720.0 + 0.55, 2),
                        distance_km=road_km,
                        provider="THY / Pegasus / AJet",
                    )
                )

            # Demiryolu (YHT, Doğu Ekspresi veya Ana Hat)
            if dep_prov.has_train and dest_prov.has_train and road_km >= 90:
                if dep_prov.id in YHT_CORRIDOR_IDS and dest_prov.id in YHT_CORRIDOR_IDS:
                    train_provider = "TCDD Yüksek Hızlı Tren (YHT)"
                    train_duration = round(road_km / 145.0 + 0.3, 1)
                    train_price = max(250.0, float(round((150 + road_km * 1.25) / 50) * 50))
                elif dep_prov.id in DOGU_EKSPRESI_IDS and dest_prov.id in DOGU_EKSPRESI_IDS:
                    train_provider = "TCDD Doğu Ekspresi"
                    train_duration = round(road_km / 52.0, 1)
                    train_price = max(350.0, float(round((200 + road_km * 0.65) / 50) * 50))
                else:
                    train_provider = "TCDD Ana Hat Treni"
                    train_duration = round(road_km / 58.0, 1)
                    train_price = max(200.0, float(round((120 + road_km * 0.70) / 50) * 50))

                routes.append(
                    TransportRoute(
                        departure_city=dep_prov.name,
                        mode=TransportMode.TREN,
                        one_way_price_try=train_price,
                        duration_hours=train_duration,
                        distance_km=road_km,
                        provider=train_provider,
                    )
                )

            return routes

        # Yurt dışı destinasyonlar için Türkiye'nin 81 ilinden uçuş / aktarmalı uçuş tahmini
        dest_lat, dest_lon = city.center_coords
        air_km = max(300, int(round(haversine_km(dep_prov.lat, dep_prov.lon, dest_lat, dest_lon))))

        if dep_prov.has_airport:
            is_hub = dep_prov.id in MAJOR_INTL_HUBS
            flight_price = float(round((3000 + air_km * 1.95 + (0 if is_hub else 900)) / 100) * 100)
            duration = round(air_km / 740.0 + (0.6 if is_hub else 2.2), 1)
            provider = "THY / Pegasus / AJet" if is_hub else "THY / Pegasus (İstanbul/Ankara Aktarmalı)"
        else:
            flight_price = float(round((3600 + air_km * 1.95) / 100) * 100)
            duration = round(air_km / 740.0 + 3.0, 1)
            provider = "En Yakın Havalimanı Transfer + Uçak"

        return [
            TransportRoute(
                departure_city=dep_prov.name,
                mode=TransportMode.UCAK,
                one_way_price_try=flight_price,
                duration_hours=duration,
                distance_km=air_km,
                provider=provider,
            )
        ]

    def estimate_route(
        self,
        city: City,
        route: TransportRoute,
        travelers: int = 1,
        round_trip: bool = True,
        season: Season = Season.NORMAL,
    ) -> TransportEstimate:
        """Tek bir ulaşım seçeneği için toplam ve kişi başı maliyeti hesaplar."""
        if travelers < 1:
            raise ValueError("Yolcu sayısı en az 1 olmalıdır.")

        trip_factor = 2 if round_trip else 1

        if route.mode == TransportMode.ARAC:
            # Kişisel araçta yakıt/otoyol masrafı araç başına hesaplanır (4 kişiye kadar 1 araç).
            season_multiplier = 1.0
            vehicle_count = math.ceil(travelers / CAR_CAPACITY)
            total_cost = round(route.one_way_price_try * trip_factor * vehicle_count, 2)
            per_person_cost = round(total_cost / travelers, 2)
        else:
            season_multiplier = SEASON_MULTIPLIERS[season]
            per_person_cost = round(
                route.one_way_price_try * trip_factor * season_multiplier, 2
            )
            total_cost = round(per_person_cost * travelers, 2)

        return TransportEstimate(
            departure_city=route.departure_city,
            destination_name=city.name,
            mode=route.mode,
            provider=route.provider,
            one_way_duration_hours=route.duration_hours,
            distance_km=route.distance_km,
            round_trip=round_trip,
            travelers=travelers,
            season_multiplier=season_multiplier,
            per_person_cost_try=per_person_cost,
            total_cost_try=total_cost,
        )

    def compare_options(
        self,
        city: City,
        departure_city: str,
        travelers: int = 1,
        round_trip: bool = True,
        season: Season = Season.NORMAL,
        sort_by: str = "price",
    ) -> list[TransportEstimate]:
        """Mevcut tüm ulaşım seçeneklerini fiyat veya süreye göre sıralı olarak karşılaştırır."""
        routes = self.get_available_routes(city, departure_city)
        estimates = [
            self.estimate_route(
                city=city,
                route=route,
                travelers=travelers,
                round_trip=round_trip,
                season=season,
            )
            for route in routes
        ]

        if sort_by == "duration":
            return sorted(estimates, key=lambda e: (e.one_way_duration_hours, e.total_cost_try))
        if sort_by == "price":
            return sorted(estimates, key=lambda e: (e.total_cost_try, e.one_way_duration_hours))
        raise ValueError("sort_by yalnızca 'price' veya 'duration' olabilir.")

    def select_option(
        self,
        city: City,
        departure_city: str,
        preferred_mode: Optional[TransportMode] = None,
        travelers: int = 1,
        round_trip: bool = True,
        season: Season = Season.NORMAL,
    ) -> TransportEstimate:
        """Kullanıcının tercih ettiği ulaşım türünü veya en ekonomik seçeneği döndürür."""
        options = self.compare_options(
            city=city,
            departure_city=departure_city,
            travelers=travelers,
            round_trip=round_trip,
            season=season,
            sort_by="price",
        )

        if preferred_mode is None:
            return options[0]

        for option in options:
            if option.mode == preferred_mode:
                return option

        available_modes = ", ".join(opt.mode.value for opt in options)
        raise ValueError(
            f"{departure_city} -> {city.name} hattında '{preferred_mode.value}' seçeneği "
            f"bulunmuyor. Kullanılabilir seçenekler: {available_modes}"
        )
