"""Seyahat planlama asistanı için çekirdek veri modelleri."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class BudgetTier(str, Enum):
    """Kullanıcının tercih ettiği bütçe seviyesi."""

    EKONOMIK = "ekonomik"
    ORTA = "orta"
    LUKS = "luks"


class TransportMode(str, Enum):
    """Desteklenen ulaşım türleri."""

    UCAK = "ucak"
    OTOBUS = "otobus"
    TREN = "tren"
    ARAC = "arac"


class Season(str, Enum):
    """Seyahat dönemi yoğunluk katsayısı için sezon bilgisi."""

    DUSUK = "dusuk"
    NORMAL = "normal"
    YUKSEK = "yuksek"


@dataclass(frozen=True)
class ProvinceInfo:
    """Türkiye'deki bir ilin coğrafi ve ulaşım altyapısı özeti."""

    plate: int
    id: str
    name: str
    region: str
    lat: float
    lon: float
    has_airport: bool
    has_train: bool
    cost_index: float


@dataclass(frozen=True)
class TransportRoute:
    """Türkiye'deki bir çıkış şehrinden hedef şehre tek yön ulaşım seçeneği."""

    departure_city: str
    mode: TransportMode
    one_way_price_try: float
    duration_hours: float
    distance_km: int
    provider: str


@dataclass(frozen=True)
class Hotel:
    """Hedef şehirdeki bir konaklama seçeneği."""

    name: str
    tier: BudgetTier
    nightly_price_try: float
    rating: float
    district: str
    breakfast_included: bool = False
    amenities: tuple[str, ...] = ()
    source: str = "yerel"
    image_url: str = ""


@dataclass(frozen=True)
class Attraction:
    """Hedef şehirde gezilecek mekan bilgisi."""

    name: str
    category: str
    entry_fee_try: float
    duration_hours: float
    rating: float
    district: str
    lat: float
    lon: float
    description: str
    image_url: str = ""


@dataclass(frozen=True)
class City:
    """Destinasyon şehrinin tüm ulaşım, konaklama ve mekan verileri."""

    id: str
    name: str
    country: str
    is_domestic: bool
    currency: str
    visa_required: bool
    description: str
    best_seasons: tuple[str, ...]
    daily_food_cost_try: dict[str, float]
    daily_local_transport_try: float
    transport_routes: tuple[TransportRoute, ...]
    hotels: tuple[Hotel, ...]
    attractions: tuple[Attraction, ...]
    image_url: str = ""
    local_dishes: tuple[str, ...] = ()
    travel_tips: tuple[str, ...] = ()

    @property
    def center_coords(self) -> tuple[float, float]:
        """Şehirdeki mekanların ortalama enlem ve boylam koordinatını döndürür."""
        if not self.attractions:
            return (0.0, 0.0)
        avg_lat = sum(a.lat for a in self.attractions) / len(self.attractions)
        avg_lon = sum(a.lon for a in self.attractions) / len(self.attractions)
        return (round(avg_lat, 4), round(avg_lon, 4))


@dataclass
class TripRequest:
    """Kullanıcının seyahat planlama isteği."""

    departure_city: str
    destination_id: str
    days: int
    travelers: int = 1
    budget_tier: BudgetTier = BudgetTier.ORTA
    preferred_transport: Optional[TransportMode] = None
    season: Season = Season.NORMAL
    interests: list[str] = field(default_factory=list)
    max_budget_try: Optional[float] = None
    round_trip: bool = True

    def __post_init__(self) -> None:
        if self.days < 1 or self.days > 30:
            raise ValueError("Seyahat süresi 1 ile 30 gün arasında olmalıdır.")
        if self.travelers < 1 or self.travelers > 20:
            raise ValueError("Kişi sayısı 1 ile 20 arasında olmalıdır.")
        if self.max_budget_try is not None and self.max_budget_try <= 0:
            raise ValueError("Hedef bütçe sıfırdan büyük olmalıdır.")


@dataclass
class TransportEstimate:
    """Hesaplanmış ulaşım maliyeti ve süre özeti."""

    departure_city: str
    destination_name: str
    mode: TransportMode
    provider: str
    one_way_duration_hours: float
    distance_km: int
    round_trip: bool
    travelers: int
    season_multiplier: float
    per_person_cost_try: float
    total_cost_try: float
    source: str = "model"
    details: str = ""

    @property
    def one_way_per_person_try(self) -> float:
        """Tek yön kişi başı bilet/ulaşım maliyetini döndürür."""
        return round(self.per_person_cost_try / (2 if self.round_trip else 1), 2)


@dataclass
class DailyPlan:
    """Tek bir güne ait gezilecek mekan rotası."""

    day_number: int
    theme: str
    attractions: list[Attraction]
    estimated_hours: float
    estimated_activity_cost_try: float
    meals_suggestion: str = ""
    schedule_notes: str = ""


@dataclass
class BudgetBreakdown:
    """Seyahat bütçesinin kalem kalem dökümü ve tasarruf önerileri."""

    transport_try: float
    accommodation_try: float
    food_try: float
    activities_try: float
    local_transport_try: float
    contingency_try: float
    total_try: float
    per_person_try: float
    daily_average_try: float
    max_budget_try: Optional[float] = None
    is_within_budget: bool = True
    budget_difference_try: float = 0.0
    savings_tips: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class WeatherSummary:
    """Canlı hava durumu API'sinden çekilen anlık ve kısa vadeli özet bilgi."""

    city_name: str
    temperature_c: float
    condition_tr: str
    wind_kmh: float
    min_temp_c: float
    max_temp_c: float
    clothing_advice: str = ""


@dataclass(frozen=True)
class AffordableCityOption:
    """Kullanıcının bütçesine uygun bulunan bir şehir özeti."""

    city: City
    transport: TransportEstimate
    hotel: Hotel
    budget: BudgetBreakdown
    remaining_budget_try: float


@dataclass
class TripPlan:
    """Tüm modüllerin birleştirilmesiyle ortaya çıkan nihai seyahat planı."""

    request: TripRequest
    city: City
    transport: TransportEstimate
    hotel: Hotel
    daily_plans: list[DailyPlan]
    budget: BudgetBreakdown
    exchange_rates_try: dict[str, float] = field(default_factory=dict)
    weather: Optional[WeatherSummary] = None
    all_transport_options: list[TransportEstimate] = field(default_factory=list)
    alternative_hotels: list[Hotel] = field(default_factory=list)
