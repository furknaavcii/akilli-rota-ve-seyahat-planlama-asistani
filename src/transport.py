"""Türkiye çıkışlı ulaşım seçeneklerini ve maliyetlerini hesaplayan modül."""

from __future__ import annotations

import math
from typing import Optional

from src.data_loader import normalize_text
from src.models import City, Season, TransportEstimate, TransportMode, TransportRoute

SEASON_MULTIPLIERS: dict[Season, float] = {
    Season.DUSUK: 0.85,
    Season.NORMAL: 1.00,
    Season.YUKSEK: 1.30,
}

CAR_CAPACITY = 4


class TransportCalculator:
    """Seçilen çıkış şehrinden hedef şehre ulaşım maliyetlerini ve sürelerini hesaplar."""

    def get_available_routes(self, city: City, departure_city: str) -> list[TransportRoute]:
        """Belirtilen çıkış şehrinden hedef şehre mevcut tüm ulaşım hatlarını döndürür."""
        target = normalize_text(departure_city)
        routes = [
            route
            for route in city.transport_routes
            if normalize_text(route.departure_city) == target
        ]
        if not routes:
            available = sorted({r.departure_city for r in city.transport_routes})
            raise ValueError(
                f"{departure_city} çıkışlı {city.name} ulaşım verisi bulunamadı. "
                f"Mevcut çıkış şehirleri: {', '.join(available)}"
            )
        return routes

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
