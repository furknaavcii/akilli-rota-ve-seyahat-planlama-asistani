"""Türkiye çıkışlı ulaşım seçeneklerini, havayolu/otobüs firmalarını ve maliyetlerini hesaplayan modül.

Kürasyonlu şehir çiftleri ve Türkiye'nin tüm 81 il kombinasyonları için
Haversine mesafesine dayalı dinamik ulaşım modeli sunar; uçaklarda AJet,
Pegasus, SunExpress ve THY gibi havayollarını, otobüslerde ise Kamil Koç,
Pamukkale ve Metro gibi firmaları ayrı ayrı karşılaştırmaya ve seçmeye imkan tanır.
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
EXPRESS_BUS_HUBS = {
    "istanbul",
    "ankara",
    "izmir",
    "antalya",
    "bursa",
    "adana",
    "konya",
    "kayseri",
    "eskisehir",
    "gaziantep",
    "mersin",
    "samsun",
    "trabzon",
    "kocaeli",
    "sakarya",
    "denizli",
    "erzurum",
    "diyarbakir",
    "malatya",
    "sivas",
}
SUNEXPRESS_HUBS = {"izmir", "antalya", "mugla", "fethiye", "trabzon", "gaziantep", "kayseri", "adana"}

# Türkiye havalimanları ve yurt dışı destinasyonlar için IATA kodları
AIRPORT_IATA_CODES: dict[str, str] = {
    "adana": "COV",
    "adiyaman": "ADF",
    "afyonkarahisar": "KZR",
    "agri": "AJI",
    "amasya": "MZH",
    "ankara": "ESB",
    "antalya": "AYT",
    "artvin": "RZV",
    "balikesir": "EDO",
    "batman": "BAL",
    "bingol": "BGG",
    "bursa": "YEI",
    "canakkale": "CKZ",
    "denizli": "DNZ",
    "diyarbakir": "DIY",
    "elazig": "EZS",
    "erzincan": "ERC",
    "erzurum": "ERZ",
    "eskisehir": "AOE",
    "fethiye": "DLM",
    "gaziantep": "GZT",
    "giresun": "OGU",
    "hakkari": "YKO",
    "hatay": "HTY",
    "igdir": "IGD",
    "isparta": "ISE",
    "istanbul": "IST",
    "izmir": "ADB",
    "kahramanmaras": "KCM",
    "kapadokya": "NAV",
    "kars": "KSY",
    "kastamonu": "KFS",
    "kayseri": "ASR",
    "kocaeli": "KCO",
    "konya": "KYA",
    "kutahya": "KZR",
    "malatya": "MLX",
    "mardin": "MQM",
    "mersin": "COV",
    "mugla": "DLM",
    "mus": "MSR",
    "nevsehir": "NAV",
    "ordu": "OGU",
    "rize": "RZV",
    "samsun": "SZF",
    "sanliurfa": "GNY",
    "siirt": "SXZ",
    "sinop": "NOP",
    "sirnak": "NKT",
    "sivas": "VAS",
    "tekirdag": "TEQ",
    "tokat": "TJK",
    "trabzon": "TZX",
    "usak": "USQ",
    "van": "VAN",
    "zonguldak": "ONQ",
    # Yurt dışı destinasyonlar
    "roma": "FCO",
    "paris": "CDG",
    "barselona": "BCN",
    "prag": "PRG",
    "viyana": "VIE",
    "atina": "ATH",
    "belgrad": "BEG",
}

# Havayolu bazlı gerçekçi tarife katsayıları ve hizmet notları
AIRLINE_PROFILES: list[tuple[str, float, str]] = [
    ("AJet", 0.90, "Ekonomik tarife • 15 kg bagaj dahil"),
    ("Pegasus", 0.94, "Süper Eko • Kabin bagajı dahil"),
    ("SunExpress", 0.97, "Standart • 15 kg bagaj dahil"),
    ("Türk Hava Yolları (THY)", 1.22, "Tam hizmet • 20 kg bagaj + ikram dahil"),
]

BUS_COMPANY_PROFILES: list[tuple[str, float, str]] = [
    ("Metro Turizm", 0.94, "2+1 / 2+2 standart şehirlerarası sefer"),
    ("Kamil Koç", 1.00, "2+1 Rahat Hat • Wi-Fi ve priz"),
    ("Pamukkale Turizm", 1.06, "2+1 Teknobüs • Ekran ve ikram"),
]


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


def get_iata_code(city_id_or_name: str) -> Optional[str]:
    """Şehir adı veya kimliği için IATA havalimanı kodunu döndürür (örn. Kars -> KSY)."""
    key = normalize_text(city_id_or_name)
    return AIRPORT_IATA_CODES.get(key)


class TransportCalculator:
    """Seçilen çıkış şehrinden hedef şehre ulaşım maliyetlerini ve firma seçeneklerini hesaplar."""

    def __init__(self, repository: Optional[TravelDataRepository] = None) -> None:
        self._repository = repository

    def _get_repository(self) -> TravelDataRepository:
        if self._repository is None:
            self._repository = TravelDataRepository()
        return self._repository

    def get_available_routes(
        self,
        city: City,
        departure_city: str,
        expand_carriers: bool = True,
    ) -> list[TransportRoute]:
        """Belirtilen çıkış şehrinden hedef şehre mevcut tüm ulaşım hatlarını döndürür."""
        target = normalize_text(departure_city)
        repo = self._get_repository()

        dep_prov = repo.get_province_info(departure_city)
        dest_prov = repo.get_province_info(city.id) if city.is_domestic else None

        if dep_prov is not None and dest_prov is not None and dep_prov.id == dest_prov.id:
            raise ValueError(f"Çıkış şehri ile hedef şehir aynı olamaz ({dep_prov.name}).")

        # 1. Öncelikle veri setinde kayıtlı doğrudan kürasyonlu hatları kontrol et.
        base_routes = [
            route
            for route in city.transport_routes
            if normalize_text(route.departure_city) == target
        ]

        # 2. Kayıtlı hat yoksa Türkiye'nin 81 il koordinatları üzerinden dinamik hesapla.
        if not base_routes:
            if dep_prov is None:
                raise ValueError(
                    f"Desteklenmeyen çıkış şehri: '{departure_city}'. "
                    "Türkiye'nin 81 ilinden herhangi birini girebilirsiniz."
                )
            base_routes = self._synthesize_routes(
                dep_prov=dep_prov, city=city, dest_prov=dest_prov
            )

        if not expand_carriers:
            return base_routes

        return self._expand_carrier_routes(
            base_routes=base_routes,
            dep_id=dep_prov.id if dep_prov else target,
            city=city,
        )

    @staticmethod
    def _expand_carrier_routes(
        base_routes: list[TransportRoute],
        dep_id: str,
        city: City,
    ) -> list[TransportRoute]:
        """Genel uçak ve otobüs hatlarını ayrı seçilebilir havayolu ve otobüs firmalarına ayırır."""
        expanded: list[TransportRoute] = []
        include_sunexpress = (
            dep_id in SUNEXPRESS_HUBS or city.id in SUNEXPRESS_HUBS or not city.is_domestic
        )

        for route in base_routes:
            if route.mode == TransportMode.UCAK and ("/" in route.provider or "Transfer" not in route.provider):
                is_transfer = "Transfer" in route.provider
                is_connecting = "Aktarmalı" in route.provider
                suffix = " (Aktarmalı)" if is_connecting else ""

                if is_transfer:
                    expanded.append(route)
                    continue

                for airline, factor, _note in AIRLINE_PROFILES:
                    if airline == "SunExpress" and not include_sunexpress:
                        continue
                    price = float(round((route.one_way_price_try * factor) / 50) * 50)
                    expanded.append(
                        TransportRoute(
                            departure_city=route.departure_city,
                            mode=TransportMode.UCAK,
                            one_way_price_try=price,
                            duration_hours=route.duration_hours,
                            distance_km=route.distance_km,
                            provider=f"{airline}{suffix}",
                        )
                    )
            elif route.mode == TransportMode.OTOBUS and city.is_domestic:
                for company, factor, _note in BUS_COMPANY_PROFILES:
                    price = max(250.0, float(round((route.one_way_price_try * factor) / 25) * 25))
                    expanded.append(
                        TransportRoute(
                            departure_city=route.departure_city,
                            mode=TransportMode.OTOBUS,
                            one_way_price_try=price,
                            duration_hours=route.duration_hours,
                            distance_km=route.distance_km,
                            provider=company,
                        )
                    )
            else:
                expanded.append(route)

        return expanded

    @staticmethod
    def _synthesize_routes(
        dep_prov: ProvinceInfo,
        city: City,
        dest_prov: Optional[ProvinceInfo],
    ) -> list[TransportRoute]:
        """Haversine mesafesi, havalimanı ve demiryolu verisine göre ulaşım seçenekleri üretir."""
        if city.is_domestic and dest_prov is not None:
            air_km = haversine_km(dep_prov.lat, dep_prov.lon, dest_prov.lat, dest_prov.lon)
            same_region = dep_prov.region == dest_prov.region
            both_express = dep_prov.id in EXPRESS_BUS_HUBS and dest_prov.id in EXPRESS_BUS_HUBS
            is_cross_regional_secondary = (not same_region) and (not both_express) and air_km >= 280

            # Dağlık/bölgeler arası ara güzergahlarda (örn. Kayseri -> Bartın) karayolu daha dolambaçlıdır.
            tortuosity = 1.38 if is_cross_regional_secondary else ROAD_TORTUOSITY_FACTOR
            road_km = max(35, int(round(air_km * tortuosity)))
            routes: list[TransportRoute] = []

            # Kişisel araç (2026 yakıt ~4.0 TL/km + otoyol tahmini)
            toll = 350 if road_km > 350 else (150 if road_km > 200 else 0)
            car_price = max(
                300.0,
                float(round((road_km * 4.0 + toll) / 50) * 50),
            )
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

            # Şehirlerarası otobüs (2026 Obilet tarife kalibrasyonu; ara bölgelerde aktarmalı güzergah payı)
            if is_cross_regional_secondary:
                bus_price = max(900.0, float(round((500 + road_km * 1.60 + 450) / 25) * 25))
                bus_duration = round(road_km / 62.0 + 0.8, 1)
            else:
                bus_price = max(450.0, float(round((450 + road_km * 1.05) / 25) * 25))
                bus_extra = 0.5 if road_km > 350 else 0.1
                bus_duration = round(road_km / 74.0 + bus_extra, 1)
            routes.append(
                TransportRoute(
                    departure_city=dep_prov.name,
                    mode=TransportMode.OTOBUS,
                    one_way_price_try=bus_price,
                    duration_hours=bus_duration,
                    distance_km=road_km,
                    provider="Şehirlerarası Otobüs",
                )
            )

            # İç hat uçuş (her iki ilde de havalimanı varsa ve mesafe uygunsa)
            if dep_prov.has_airport and dest_prov.has_airport and air_km >= 240:
                flight_price = float(round((1650 + air_km * 1.15) / 50) * 50)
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

            # Demiryolu (2026 TCDD YHT, Klasik Doğu Ekspresi veya Ana Hat tarifesi)
            if dep_prov.has_train and dest_prov.has_train and road_km >= 90:
                if dep_prov.id in YHT_CORRIDOR_IDS and dest_prov.id in YHT_CORRIDOR_IDS:
                    train_provider = "TCDD Yüksek Hızlı Tren (YHT)"
                    train_duration = round(road_km / 145.0 + 0.3, 1)
                    train_price = max(350.0, float(round((300 + road_km * 1.55) / 10) * 10))
                elif dep_prov.id in DOGU_EKSPRESI_IDS and dest_prov.id in DOGU_EKSPRESI_IDS:
                    train_provider = "TCDD Doğu Ekspresi (Pulman)"
                    train_duration = round(road_km / 52.0, 1)
                    train_price = max(450.0, float(round((350 + road_km * 0.65) / 25) * 25))
                else:
                    train_provider = "TCDD Ana Hat Treni"
                    train_duration = round(road_km / 58.0, 1)
                    train_price = max(300.0, float(round((220 + road_km * 0.72) / 25) * 25))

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
            flight_price = float(round((1400 + air_km * 1.25 + (0 if is_hub else 600)) / 100) * 100)
            duration = round(air_km / 740.0 + (0.6 if is_hub else 2.2), 1)
            provider = "THY / Pegasus / AJet" if is_hub else "THY / Pegasus / AJet (Aktarmalı)"
        else:
            flight_price = float(round((2200 + air_km * 1.25) / 100) * 100)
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

    @staticmethod
    def _build_details(city: City, route: TransportRoute) -> str:
        if route.mode == TransportMode.UCAK:
            dep_iata = get_iata_code(route.departure_city)
            dest_iata = get_iata_code(city.id)
            iata_prefix = f"{dep_iata} → {dest_iata} • " if dep_iata and dest_iata else ""
            for airline, _factor, note in AIRLINE_PROFILES:
                if airline in route.provider:
                    return f"{iata_prefix}{note}"
            return f"{iata_prefix}Uçuş tahmini"
        if route.mode == TransportMode.OTOBUS:
            for company, _factor, note in BUS_COMPANY_PROFILES:
                if company in route.provider:
                    return note
        return ""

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
            source="model",
            details=self._build_details(city, route),
        )

    def compare_options(
        self,
        city: City,
        departure_city: str,
        travelers: int = 1,
        round_trip: bool = True,
        season: Season = Season.NORMAL,
        sort_by: str = "price",
        expand_carriers: bool = True,
    ) -> list[TransportEstimate]:
        """Mevcut tüm ulaşım ve firma seçeneklerini fiyat veya süreye göre sıralar."""
        routes = self.get_available_routes(
            city, departure_city, expand_carriers=expand_carriers
        )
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
        preferred_provider: Optional[str] = None,
    ) -> TransportEstimate:
        """Kullanıcının tercih ettiği ulaşım türü/firmasını veya en ekonomik seçeneği döndürür."""
        options = self.compare_options(
            city=city,
            departure_city=departure_city,
            travelers=travelers,
            round_trip=round_trip,
            season=season,
            sort_by="price",
        )

        filtered = options
        if preferred_mode is not None:
            filtered = [opt for opt in filtered if opt.mode == preferred_mode]
            if not filtered:
                available_modes = ", ".join(sorted({opt.mode.value for opt in options}))
                raise ValueError(
                    f"{departure_city} -> {city.name} hattında '{preferred_mode.value}' seçeneği "
                    f"bulunmuyor. Kullanılabilir seçenekler: {available_modes}"
                )

        if preferred_provider is not None:
            wanted = normalize_text(preferred_provider)
            provider_matches = [
                opt for opt in filtered if wanted in normalize_text(opt.provider)
            ]
            if not provider_matches:
                available_providers = ", ".join(opt.provider for opt in filtered)
                raise ValueError(
                    f"'{preferred_provider}' firması bu hatta bulunamadı. "
                    f"Mevcut seçenekler: {available_providers}"
                )
            return provider_matches[0]

        return filtered[0]
