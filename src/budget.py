"""Toplam gezi bütçesini planlayan, kontrol eden ve tasarruf önerileri sunan modül."""

from __future__ import annotations

import math
from typing import Optional

from src.models import (
    AffordableCityOption,
    BudgetBreakdown,
    BudgetTier,
    City,
    DailyPlan,
    Hotel,
    Season,
    TransportEstimate,
    TripRequest,
)
from src.transport import SEASON_MULTIPLIERS, TransportCalculator


class BudgetPlanner:
    """Ulaşım, konaklama, yeme-içme, aktivite ve acil durum bütçesini hesaplar."""

    CONTINGENCY_RATE = 0.10
    BREAKFAST_DISCOUNT_RATE = 0.20
    GUESTS_PER_ROOM = 2

    def __init__(self, transport_calculator: Optional[TransportCalculator] = None) -> None:
        self.transport_calculator = transport_calculator or TransportCalculator()

    @staticmethod
    def calculate_nights(days: int) -> int:
        """Gün sayısına göre konaklama gece sayısını hesaplar (günübirlik = 0 gece)."""
        return max(0, days - 1)

    @classmethod
    def calculate_rooms(cls, travelers: int) -> int:
        """Kişi sayısına göre çift kişilik oda ihtiyacını hesaplar."""
        return math.ceil(travelers / cls.GUESTS_PER_ROOM)

    def calculate_breakdown(
        self,
        request: TripRequest,
        city: City,
        transport: TransportEstimate,
        hotel: Hotel,
        daily_plans: Optional[list[DailyPlan]] = None,
    ) -> BudgetBreakdown:
        """Tüm gezi harcamalarını kalem kalem hesaplar ve bütçe analizini döndürür."""
        nights = self.calculate_nights(request.days)
        rooms = self.calculate_rooms(request.travelers)
        season_multiplier = SEASON_MULTIPLIERS[request.season]

        accommodation_try = round(
            hotel.nightly_price_try * nights * rooms * season_multiplier, 2
        )

        daily_food_base = city.daily_food_cost_try.get(
            request.budget_tier.value,
            city.daily_food_cost_try.get(BudgetTier.ORTA.value, 1000.0),
        )
        # Otelde kahvaltı dahilse günlük yeme-içme maliyetinde %20 tasarruf varsayılır.
        if hotel.breakfast_included and nights > 0:
            daily_food_effective = daily_food_base * (1.0 - self.BREAKFAST_DISCOUNT_RATE)
        else:
            daily_food_effective = daily_food_base
        food_try = round(daily_food_effective * request.days * request.travelers, 2)

        if daily_plans:
            activities_per_person = sum(
                attraction.entry_fee_try
                for day in daily_plans
                for attraction in day.attractions
            )
        else:
            # Günlük rota henüz oluşturulmadıysa günde ortalama 2 mekan üzerinden tahmin yapılır.
            estimated_count = min(len(city.attractions), request.days * 2)
            activities_per_person = sum(
                a.entry_fee_try for a in city.attractions[:estimated_count]
            )
        activities_try = round(activities_per_person * request.travelers, 2)

        local_transport_try = round(
            city.daily_local_transport_try * request.days * request.travelers, 2
        )

        transport_try = round(transport.total_cost_try, 2)
        subtotal = (
            transport_try
            + accommodation_try
            + food_try
            + activities_try
            + local_transport_try
        )
        contingency_try = round(subtotal * self.CONTINGENCY_RATE, 2)
        total_try = round(subtotal + contingency_try, 2)
        per_person_try = round(total_try / request.travelers, 2)
        daily_average_try = round(total_try / request.days, 2)

        is_within_budget = True
        budget_difference_try = 0.0
        if request.max_budget_try is not None:
            budget_difference_try = round(request.max_budget_try - total_try, 2)
            is_within_budget = budget_difference_try >= 0

        tips = self._generate_tips(
            request=request,
            city=city,
            transport=transport,
            hotel=hotel,
            nights=nights,
            rooms=rooms,
            season_multiplier=season_multiplier,
            is_within_budget=is_within_budget,
            budget_difference_try=budget_difference_try,
        )

        return BudgetBreakdown(
            transport_try=transport_try,
            accommodation_try=accommodation_try,
            food_try=food_try,
            activities_try=activities_try,
            local_transport_try=local_transport_try,
            contingency_try=contingency_try,
            total_try=total_try,
            per_person_try=per_person_try,
            daily_average_try=daily_average_try,
            max_budget_try=request.max_budget_try,
            is_within_budget=is_within_budget,
            budget_difference_try=budget_difference_try,
            savings_tips=tips,
        )

    def _generate_tips(
        self,
        request: TripRequest,
        city: City,
        transport: TransportEstimate,
        hotel: Hotel,
        nights: int,
        rooms: int,
        season_multiplier: float,
        is_within_budget: bool,
        budget_difference_try: float,
    ) -> list[str]:
        """Kullanıcının bütçesini optimize edebilmesi için somut öneriler üretir."""
        tips: list[str] = []

        if city.visa_required:
            tips.append(
                f"{city.country} seyahati için vize gereklidir. Vize harcı ve seyahat sağlık "
                "sigortası bu bütçeye dahil edilmemiştir."
            )

        if is_within_budget:
            return tips

        deficit = abs(budget_difference_try)
        tips.append(
            f"Planlanan bütçe hedefinizi {deficit:,.0f} TL aşıyor. Maliyeti düşürmek için:"
        )

        # Daha ekonomik otel önerisi
        cheaper_hotels = [
            h for h in city.hotels if h.nightly_price_try < hotel.nightly_price_try
        ]
        if cheaper_hotels and nights > 0:
            cheapest_hotel = min(cheaper_hotels, key=lambda h: h.nightly_price_try)
            saving = (
                (hotel.nightly_price_try - cheapest_hotel.nightly_price_try)
                * nights
                * rooms
                * season_multiplier
            )
            tips.append(
                f"Konaklamayı '{cheapest_hotel.name}' ({cheapest_hotel.tier.value}) "
                f"seçeneğine çekerek yaklaşık {saving:,.0f} TL tasarruf edebilirsiniz."
            )

        # Daha ekonomik ulaşım önerisi
        try:
            all_options = self.transport_calculator.compare_options(
                city=city,
                departure_city=request.departure_city,
                travelers=request.travelers,
                round_trip=request.round_trip,
                season=request.season,
                sort_by="price",
            )
            cheapest_transport = all_options[0]
            if cheapest_transport.total_cost_try < transport.total_cost_try:
                saving = transport.total_cost_try - cheapest_transport.total_cost_try
                tips.append(
                    f"Ulaşımda '{cheapest_transport.mode.value}' seçeneğini tercih ederek "
                    f"yaklaşık {saving:,.0f} TL tasarruf edebilirsiniz."
                )
        except ValueError:
            pass

        # Yüksek sezon uyarısı
        if request.season == Season.YUKSEK:
            tips.append(
                "Seyahati yüksek sezon yerine normal veya düşük sezona kaydırmak ulaşım ve "
                "konaklama maliyetlerini %20-%35 oranında azaltabilir."
            )

        if request.days > 2:
            tips.append(
                f"Gezi süresini {request.days} günden {request.days - 1} güne indirmek "
                "konaklama ve günlük giderlerde belirgin tasarruf sağlar."
            )

        return tips

    @staticmethod
    def convert_from_try(
        amount_try: float,
        target_currency: str,
        exchange_rates_try: dict[str, float],
    ) -> float:
        """TL tutarını hedef para birimine çevirir."""
        code = target_currency.upper()
        if code not in exchange_rates_try:
            raise ValueError(f"Desteklenmeyen para birimi: {target_currency}")
        rate = exchange_rates_try[code]
        if rate <= 0:
            raise ValueError(f"Geçersiz döviz kuru: {rate}")
        return round(amount_try / rate, 2)

    def find_affordable_cities(
        self,
        cities: list[City],
        departure_city: str,
        max_budget_try: float,
        days: int,
        travelers: int = 1,
        budget_tier: BudgetTier = BudgetTier.ORTA,
        season: Season = Season.NORMAL,
        round_trip: bool = True,
        domestic_only: Optional[bool] = None,
        visa_free_only: bool = False,
    ) -> list[AffordableCityOption]:
        """Belirtilen bütçeye sığan şehirleri en ekonomik olandan başlayarak sıralar."""
        if max_budget_try <= 0:
            raise ValueError("Maksimum bütçe sıfırdan büyük olmalıdır.")

        affordable: list[AffordableCityOption] = []
        for city in cities:
            if domestic_only is True and not city.is_domestic:
                continue
            if domestic_only is False and city.is_domestic:
                continue
            if visa_free_only and city.visa_required:
                continue
            if not city.hotels:
                continue

            try:
                transport = self.transport_calculator.select_option(
                    city=city,
                    departure_city=departure_city,
                    preferred_mode=None,
                    travelers=travelers,
                    round_trip=round_trip,
                    season=season,
                )
            except ValueError:
                continue

            tier_hotels = [h for h in city.hotels if h.tier == budget_tier]
            hotel = (
                max(tier_hotels, key=lambda h: h.rating)
                if tier_hotels
                else min(city.hotels, key=lambda h: h.nightly_price_try)
            )

            request = TripRequest(
                departure_city=departure_city,
                destination_id=city.id,
                days=days,
                travelers=travelers,
                budget_tier=budget_tier,
                season=season,
                max_budget_try=max_budget_try,
                round_trip=round_trip,
            )
            breakdown = self.calculate_breakdown(
                request=request,
                city=city,
                transport=transport,
                hotel=hotel,
            )
            if breakdown.is_within_budget:
                affordable.append(
                    AffordableCityOption(
                        city=city,
                        transport=transport,
                        hotel=hotel,
                        budget=breakdown,
                        remaining_budget_try=breakdown.budget_difference_try,
                    )
                )

        return sorted(affordable, key=lambda item: item.budget.total_try)
