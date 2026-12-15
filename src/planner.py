"""[Aşama 2] Tüm 1. ve 2. aşama modüllerini birleştiren seyahat planlama servisi."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

from src.budget import BudgetPlanner
from src.data_loader import TravelDataRepository, normalize_text
from src.exporter import TripExporter
from src.live_api import LiveTravelDataClient
from src.models import (
    AffordableCityOption,
    BudgetTier,
    City,
    Hotel,
    Season,
    TransportEstimate,
    TransportMode,
    TripPlan,
    TripRequest,
    WeatherSummary,
)
from src.recommender import TravelRecommender
from src.route_planner import RoutePlanner
from src.transport import TransportCalculator


class TripPlanService:
    """Veri deposu, ulaşım, öneri, rota, bütçe ve canlı veri istemcisini bir araya getirir."""

    def __init__(
        self,
        repository: Optional[TravelDataRepository] = None,
        transport_calculator: Optional[TransportCalculator] = None,
        recommender: Optional[TravelRecommender] = None,
        route_planner: Optional[RoutePlanner] = None,
        budget_planner: Optional[BudgetPlanner] = None,
        live_client: Optional[LiveTravelDataClient] = None,
        exporter: Optional[TripExporter] = None,
    ) -> None:
        self.repository = repository or TravelDataRepository()
        self.transport_calculator = transport_calculator or TransportCalculator(self.repository)
        self.recommender = recommender or TravelRecommender()
        self.route_planner = route_planner or RoutePlanner()
        self.budget_planner = budget_planner or BudgetPlanner(self.transport_calculator)
        self.live_client = live_client or LiveTravelDataClient()
        self.exporter = exporter or TripExporter()

    @staticmethod
    def _merge_transport_options(
        model_options: list[TransportEstimate],
        live_flights: list[TransportEstimate],
    ) -> list[TransportEstimate]:
        """Canlı uçuş sonuçlarını mevcut model seçenekleriyle tek listede birleştirir."""
        if not live_flights:
            return model_options
        combined = list(live_flights) + list(model_options)
        return sorted(combined, key=lambda opt: (opt.total_cost_try, opt.one_way_duration_hours))

    def _safe_fetch_live_bundle(
        self,
        city: City,
        departure_city: str,
        days: int,
        travelers: int,
        round_trip: bool,
        use_live_data: bool,
        enrich_media: bool,
    ) -> dict[str, Any]:
        """Canlı API çağrılarını paralel yürütür; ağ hatasında sessizce çevrimdışı yedeğe döner."""
        if not use_live_data:
            return {
                "city": city,
                "rates": self.repository.exchange_rates_try,
                "rates_is_live": False,
                "weather": None,
                "hotels": list(city.hotels),
                "hotels_source": (
                    city.hotels[0].source
                    if city.hotels and city.hotels[0].source != "yerel"
                    else "Yerel Katalog (Çevrimdışı)"
                ),
                "live_flights": [],
            }

        def _fetch_rates() -> tuple[dict[str, float], bool]:
            try:
                return self.live_client.fetch_exchange_rates(self.repository.exchange_rates_try)
            except Exception:
                return self.repository.exchange_rates_try, False

        def _fetch_weather() -> Optional[WeatherSummary]:
            try:
                return self.live_client.fetch_city_weather(city)
            except Exception:
                return None

        def _fetch_hotels() -> tuple[list[Hotel], str]:
            try:
                return self.live_client.fetch_live_hotels(
                    city=city, days=days, travelers=travelers
                )
            except Exception:
                return list(city.hotels), "Yerel Katalog (Çevrimdışı)"

        def _fetch_flights() -> list[TransportEstimate]:
            try:
                return self.live_client.fetch_live_flights(
                    departure_city=departure_city,
                    city=city,
                    days=days,
                    travelers=travelers,
                    round_trip=round_trip,
                )
            except Exception:
                return []

        def _enrich_city() -> City:
            if not enrich_media:
                return city
            try:
                return self.live_client.enrich_city_media(city)
            except Exception:
                return city

        with ThreadPoolExecutor(max_workers=5) as pool:
            f_rates = pool.submit(_fetch_rates)
            f_weather = pool.submit(_fetch_weather)
            f_hotels = pool.submit(_fetch_hotels)
            f_flights = pool.submit(_fetch_flights)
            f_city = pool.submit(_enrich_city)

            rates, rates_is_live = f_rates.result()
            weather = f_weather.result()
            hotels, hotels_source = f_hotels.result()
            live_flights = f_flights.result()
            enriched_city = f_city.result()

        return {
            "city": enriched_city,
            "rates": rates,
            "rates_is_live": rates_is_live,
            "weather": weather,
            "hotels": hotels or list(enriched_city.hotels),
            "hotels_source": hotels_source,
            "live_flights": live_flights,
        }

    def get_city_options(
        self,
        departure_city: str,
        destination_id: str,
        days: int = 3,
        travelers: int = 1,
        budget_tier: BudgetTier = BudgetTier.ORTA,
        season: Season = Season.NORMAL,
        round_trip: bool = True,
        use_live_data: bool = True,
    ) -> dict[str, Any]:
        """Seçilen şehir çifti için tüm ulaşım firmalarını, otelleri, hava durumunu ve linkleri döndürür."""
        resolved_dep = self.repository.resolve_departure_city(departure_city)
        city = self.repository.get_city(destination_id)

        model_options = self.transport_calculator.compare_options(
            city=city,
            departure_city=resolved_dep,
            travelers=travelers,
            round_trip=round_trip,
            season=season,
            sort_by="price",
        )
        live_bundle = self._safe_fetch_live_bundle(
            city=city,
            departure_city=resolved_dep,
            days=days,
            travelers=travelers,
            round_trip=round_trip,
            use_live_data=use_live_data,
            enrich_media=False,
        )

        all_transport = self._merge_transport_options(
            model_options, live_bundle["live_flights"]
        )
        ranked_hotels = self.recommender.rank_hotels(
            city=live_bundle["city"],
            budget_tier=budget_tier,
            hotels=live_bundle["hotels"],
        )
        recommended_hotel = (
            ranked_hotels[0]
            if ranked_hotels
            else self.recommender.recommend_hotel(city, budget_tier)
        )

        return {
            "departure_city": resolved_dep,
            "city": live_bundle["city"],
            "transport_options": all_transport,
            "hotels": ranked_hotels,
            "recommended_hotel": recommended_hotel,
            "hotels_source": live_bundle["hotels_source"],
            "weather": live_bundle["weather"],
            "exchange_rates_try": live_bundle["rates"],
            "rates_is_live": live_bundle["rates_is_live"],
            "links": {
                "google_flights": self.live_client.build_google_flights_url(
                    resolved_dep, city.name, days=days
                ),
                "google_hotels": self.live_client.build_google_hotels_url(city.name),
                "obilet": (
                    self.live_client.build_obilet_bus_url(resolved_dep, city.name)
                    if city.is_domestic
                    else ""
                ),
            },
        }

    @staticmethod
    def _select_transport(
        all_options: list[TransportEstimate],
        preferred_mode: Optional[TransportMode],
        preferred_provider: Optional[str],
        departure_city: str,
        city_name: str,
    ) -> TransportEstimate:
        """Kullanıcının tercih ettiği ulaşım türü ve firmasına en uygun seçeneği seçer."""
        filtered = list(all_options)
        if preferred_mode is not None:
            filtered = [opt for opt in filtered if opt.mode == preferred_mode]
            if not filtered:
                available_modes = ", ".join(sorted({opt.mode.value for opt in all_options}))
                raise ValueError(
                    f"{departure_city} -> {city_name} hattında '{preferred_mode.value}' seçeneği "
                    f"bulunmuyor. Kullanılabilir seçenekler: {available_modes}"
                )

        if preferred_provider:
            wanted = normalize_text(preferred_provider)
            exact = [opt for opt in filtered if normalize_text(opt.provider) == wanted]
            if exact:
                return exact[0]
            partial = [opt for opt in filtered if wanted in normalize_text(opt.provider)]
            if partial:
                return partial[0]

        return filtered[0]

    @staticmethod
    def _select_hotel(
        recommender: TravelRecommender,
        city: City,
        budget_tier: BudgetTier,
        hotels_pool: list[Hotel],
        preferred_hotel_name: Optional[str],
    ) -> Hotel:
        """Kullanıcının seçtiği oteli ya da öneri motorunun seçtiği oteli döndürür."""
        if preferred_hotel_name:
            wanted = normalize_text(preferred_hotel_name)
            for hotel in hotels_pool:
                if normalize_text(hotel.name) == wanted:
                    return hotel
            for hotel in hotels_pool:
                if wanted in normalize_text(hotel.name):
                    return hotel
        return recommender.recommend_hotel(city=city, budget_tier=budget_tier, hotels=hotels_pool)

    def create_trip_plan(
        self,
        request: TripRequest,
        preferred_provider: Optional[str] = None,
        preferred_hotel_name: Optional[str] = None,
        max_entry_fee_try: Optional[float] = None,
        max_daily_hours: float = RoutePlanner.DEFAULT_MAX_DAILY_HOURS,
        use_live_data: bool = True,
        enrich_media: bool = True,
        preloaded_options: Optional[dict[str, Any]] = None,
    ) -> TripPlan:
        """Tüm 1. ve 2. aşama sınıflarını birleştirerek eksiksiz bir TripPlan üretir."""
        resolved_dep = self.repository.resolve_departure_city(request.departure_city)
        raw_city = self.repository.get_city(request.destination_id)

        normalized_request = TripRequest(
            departure_city=resolved_dep,
            destination_id=raw_city.id,
            days=request.days,
            travelers=request.travelers,
            budget_tier=request.budget_tier,
            preferred_transport=request.preferred_transport,
            season=request.season,
            interests=list(request.interests),
            max_budget_try=request.max_budget_try,
            round_trip=request.round_trip,
        )

        if preloaded_options is not None:
            city = preloaded_options.get("city", raw_city)
            if enrich_media and use_live_data:
                try:
                    city = self.live_client.enrich_city_media(city)
                except Exception:
                    pass
            all_transport = list(preloaded_options.get("transport_options") or [])
            if not all_transport:
                all_transport = self.transport_calculator.compare_options(
                    city=raw_city,
                    departure_city=resolved_dep,
                    travelers=normalized_request.travelers,
                    round_trip=normalized_request.round_trip,
                    season=normalized_request.season,
                    sort_by="price",
                )
            live_bundle: dict[str, Any] = {
                "city": city,
                "rates": preloaded_options.get("exchange_rates_try") or self.repository.exchange_rates_try,
                "weather": preloaded_options.get("weather"),
                "hotels": list(preloaded_options.get("hotels") or city.hotels),
            }
        else:
            model_options = self.transport_calculator.compare_options(
                city=raw_city,
                departure_city=resolved_dep,
                travelers=normalized_request.travelers,
                round_trip=normalized_request.round_trip,
                season=normalized_request.season,
                sort_by="price",
            )

            live_bundle = self._safe_fetch_live_bundle(
                city=raw_city,
                departure_city=resolved_dep,
                days=normalized_request.days,
                travelers=normalized_request.travelers,
                round_trip=normalized_request.round_trip,
                use_live_data=use_live_data,
                enrich_media=enrich_media,
            )

            city = live_bundle["city"]
            all_transport = self._merge_transport_options(
                model_options, live_bundle["live_flights"]
            )
        chosen_transport = self._select_transport(
            all_options=all_transport,
            preferred_mode=normalized_request.preferred_transport,
            preferred_provider=preferred_provider,
            departure_city=resolved_dep,
            city_name=city.name,
        )

        hotels_pool = live_bundle["hotels"] or list(city.hotels)
        ranked_hotels = self.recommender.rank_hotels(
            city=city,
            budget_tier=normalized_request.budget_tier,
            hotels=hotels_pool,
        )
        chosen_hotel = self._select_hotel(
            recommender=self.recommender,
            city=city,
            budget_tier=normalized_request.budget_tier,
            hotels_pool=ranked_hotels or list(city.hotels),
            preferred_hotel_name=preferred_hotel_name,
        )

        ranked_attractions = self.recommender.rank_attractions(
            city=city,
            interests=normalized_request.interests,
            max_entry_fee_try=max_entry_fee_try,
        )
        daily_plans = self.route_planner.build_daily_plans(
            city=city,
            attractions=ranked_attractions,
            days=normalized_request.days,
            max_daily_hours=max_daily_hours,
        )
        budget = self.budget_planner.calculate_breakdown(
            request=normalized_request,
            city=city,
            transport=chosen_transport,
            hotel=chosen_hotel,
            daily_plans=daily_plans,
        )

        return TripPlan(
            request=normalized_request,
            city=city,
            transport=chosen_transport,
            hotel=chosen_hotel,
            daily_plans=daily_plans,
            budget=budget,
            exchange_rates_try=live_bundle["rates"],
            weather=live_bundle["weather"],
            all_transport_options=all_transport,
            alternative_hotels=ranked_hotels,
        )

    def find_affordable_cities(
        self,
        departure_city: str,
        max_budget_try: float,
        days: int = 3,
        travelers: int = 1,
        budget_tier: BudgetTier = BudgetTier.ORTA,
        season: Season = Season.NORMAL,
        round_trip: bool = True,
        domestic_only: Optional[bool] = None,
        visa_free_only: bool = False,
    ) -> list[AffordableCityOption]:
        """Kullanıcının bütçesine sığan şehirleri hesaplayıp sıralar."""
        resolved_dep = self.repository.resolve_departure_city(departure_city)
        return self.budget_planner.find_affordable_cities(
            cities=self.repository.list_cities(),
            departure_city=resolved_dep,
            max_budget_try=max_budget_try,
            days=days,
            travelers=travelers,
            budget_tier=budget_tier,
            season=season,
            round_trip=round_trip,
            domestic_only=domestic_only,
            visa_free_only=visa_free_only,
        )

    def export_plan(
        self,
        plan: TripPlan,
        output_dir: Path | str = "output",
        formats: tuple[str, ...] = ("md", "html"),
    ) -> dict[str, Path]:
        """Seyahat planını istenen formatlarda diske kaydeder."""
        base_dir = Path(output_dir)
        slug = (
            f"{normalize_text(plan.transport.departure_city).replace(' ', '_')}"
            f"_{plan.city.id}_{plan.request.days}gun"
        )
        saved: dict[str, Path] = {}
        if "md" in formats:
            saved["md"] = self.exporter.save_markdown(plan, base_dir / f"{slug}.md")
        if "html" in formats:
            saved["html"] = self.exporter.save_html(plan, base_dir / f"{slug}.html")
        return saved
