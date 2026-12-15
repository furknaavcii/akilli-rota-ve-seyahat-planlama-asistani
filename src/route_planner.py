"""[Aşama 2] Gün bazlı akıllı rota planlayıcı.

Mekanları süre, kategori ve coğrafi yakınlığa (Haversine + en yakın komşu) göre
seçilen tüm günlere dengeli şekilde dağıtır.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from src.models import Attraction, City, DailyPlan


class RoutePlanner:
    """Mekanları süre, kategori ve coğrafi yakınlığa göre günlere paylaştırır."""

    EARTH_RADIUS_KM = 6371.0
    DEFAULT_MAX_DAILY_HOURS = 7.5

    CATEGORY_LABELS: dict[str, str] = {
        "tarih": "Tarih",
        "kultur": "Kültür",
        "doga": "Doğa",
        "gastronomi": "Gastronomi",
        "deniz": "Deniz & Sahil",
        "alisveris": "Çarşı & Alışveriş",
    }

    CATEGORY_THEME_TITLES: dict[str, str] = {
        "tarih": "Tarihi Miras ve Anıtlar Rotası",
        "kultur": "Kültür, Müze ve Sanat Keşfi",
        "doga": "Doğa ve Manzara Yürüyüşü",
        "gastronomi": "Yerel Lezzetler ve Mutfak Turu",
        "deniz": "Sahil, Koy ve Deniz Keyfi",
        "alisveris": "Tarihi Çarşı ve Şehir Sokakları",
    }

    @staticmethod
    def calculate_distance_km(first: Attraction, second: Attraction) -> float:
        """İki mekan arasındaki kuş uçuşu mesafeyi (Haversine formülü ile km cinsinden) hesaplar."""
        if first.lat == second.lat and first.lon == second.lon:
            return 0.0

        d_lat = math.radians(second.lat - first.lat)
        d_lon = math.radians(second.lon - first.lon)
        lat1 = math.radians(first.lat)
        lat2 = math.radians(second.lat)

        a = (
            math.sin(d_lat / 2) ** 2
            + math.cos(lat1) * math.cos(lat2) * math.sin(d_lon / 2) ** 2
        )
        c = 2 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
        return round(RoutePlanner.EARTH_RADIUS_KM * c, 3)

    @classmethod
    def calculate_route_distance_km(cls, attractions: list[Attraction]) -> float:
        """Bir günün ardışık durakları arasındaki toplam kuş uçuşu mesafesini döndürür."""
        if len(attractions) < 2:
            return 0.0
        total = sum(
            cls.calculate_distance_km(attractions[idx], attractions[idx + 1])
            for idx in range(len(attractions) - 1)
        )
        return round(total, 2)

    @classmethod
    def summarize_route(cls, daily_plans: list[DailyPlan]) -> dict[str, Any]:
        """Günlük planların toplam durak, süre, maliyet, mesafe ve kategori özetini döndürür."""
        categories: Counter[str] = Counter()
        total_attractions = 0
        total_hours = 0.0
        total_cost = 0.0
        total_distance = 0.0

        for day in daily_plans:
            total_attractions += len(day.attractions)
            total_hours += day.estimated_hours
            total_cost += day.estimated_activity_cost_try
            total_distance += cls.calculate_route_distance_km(day.attractions)
            for attr in day.attractions:
                categories[attr.category] += 1

        return {
            "days": len(daily_plans),
            "total_attractions": total_attractions,
            "total_hours": round(total_hours, 2),
            "total_activity_cost_try": round(total_cost, 2),
            "total_route_distance_km": round(total_distance, 2),
            "categories": dict(categories),
        }

    @staticmethod
    def _build_free_exploration_stop(
        city: City,
        day_number: int,
        max_daily_hours: float,
    ) -> Attraction:
        """Mekan listesi gün sayısından az olduğunda boş gün bırakmamak için serbest keşif durağı üretir."""
        city_short = city.name.split(" (")[0].strip()
        lat, lon = city.center_coords
        dish_hint = (
            city.local_dishes[(day_number - 1) % len(city.local_dishes)]
            if city.local_dishes
            else f"{city_short} yöresel mutfağı"
        )
        templates = (
            (
                f"{city_short} Yöresel Lezzet ve Çarşı Yürüyüşü",
                "gastronomi",
                f"{city_short} merkezinde {dish_hint} tadımı, yerel kahve molası ve çarşı gezisi.",
            ),
            (
                f"{city_short} Fotoğraf ve Mahalle Keşfi",
                "kultur",
                f"{city_short} tarihi sokaklarında yürüyüş, yerel yaşamı gözlemleme ve fotoğraf molaları.",
            ),
            (
                f"{city_short} Park, Seyir ve Hediyelik Alışverişi",
                "alisveris",
                f"{city_short} manzara noktalarında dinlenme ve şehre özgü el sanatları/hediyelik seçimi.",
            ),
        )
        title, category, desc = templates[(day_number - 1) % len(templates)]
        return Attraction(
            name=title,
            category=category,
            entry_fee_try=0.0,
            duration_hours=round(min(3.0, max_daily_hours), 1),
            rating=4.6,
            district=city_short,
            lat=lat,
            lon=lon,
            description=desc,
            image_url=city.image_url,
        )

    def _build_day_theme(
        self,
        day_number: int,
        places: list[Attraction],
        used_themes: set[str],
    ) -> str:
        """Gündeki mekan kategorilerinden anlamlı ve benzersiz bir tema başlığı üretir."""
        counts = Counter(p.category for p in places)
        top_cats = [cat for cat, _ in counts.most_common(2)]

        if len(top_cats) == 1:
            base = self.CATEGORY_THEME_TITLES.get(
                top_cats[0],
                f"{self.CATEGORY_LABELS.get(top_cats[0], top_cats[0].capitalize())} Keşfi",
            )
        elif len(top_cats) >= 2:
            first_label = self.CATEGORY_LABELS.get(top_cats[0], top_cats[0].capitalize())
            second_label = self.CATEGORY_LABELS.get(top_cats[1], top_cats[1].capitalize())
            base = f"{first_label} & {second_label} Rotası"
        else:
            base = "Şehir Keşfi"

        if base not in used_themes:
            used_themes.add(base)
            return base

        district = next((p.district for p in places if p.district), "").split("/")[0].strip()
        candidate = f"{base} — {district}" if district else f"{base} ({day_number}. Gün)"
        if candidate in used_themes:
            candidate = f"{base} ({day_number}. Etap)"
        used_themes.add(candidate)
        return candidate

    def _build_meals_suggestion(self, city: City, day_number: int) -> str:
        """city.local_dishes listesinden güne özel yöresel yemek ve mola önerisi üretir."""
        dishes = list(city.local_dishes)
        if not dishes:
            city_short = city.name.split(" (")[0].strip()
            return f"{city_short} merkezindeki yerel lokantalarda yöresel lezzetleri ve kahve molasını deneyin."

        primary = dishes[(day_number - 1) % len(dishes)]
        if len(dishes) > 1:
            secondary = dishes[day_number % len(dishes)]
            return (
                f"Öğle veya akşam molasında mutlaka '{primary}' tadın; "
                f"günün tatlı/ara öğün durağı olarak '{secondary}' önerilir."
            )
        return f"Günün lezzet durağı olarak '{primary}' denemeniz önerilir."

    def _build_schedule_notes(
        self,
        city: City,
        places: list[Attraction],
        day_number: int,
    ) -> str:
        """Mesafe, bilet ve şehre özel ipuçlarından günün pratik notunu oluşturur."""
        notes: list[str] = []
        route_km = self.calculate_route_distance_km(places)
        if len(places) >= 2:
            if route_km <= 3.5:
                notes.append(
                    f"Duraklar birbirine oldukça yakın (toplam ~{route_km:.1f} km); yürüyerek rahatça gezebilirsiniz."
                )
            else:
                notes.append(
                    f"Duraklar arası toplam kuş uçuşu mesafe ~{route_km:.1f} km; uzak noktalar için toplu taşıma veya taksi önerilir."
                )

        paid_places = [p for p in places if p.entry_fee_try > 0]
        if paid_places:
            if city.is_domestic:
                notes.append("Ücretli müze ve ören yerlerinde sabah erken gitmek veya Müzekart kullanmak avantaj sağlar.")
            else:
                notes.append("Ücretli popüler müzeler için biletinizi önceden online almak sıra beklemenizi önler.")

        if city.travel_tips:
            notes.append(city.travel_tips[(day_number - 1) % len(city.travel_tips)])

        return " ".join(notes)

    def build_daily_plans(
        self,
        city: City,
        attractions: list[Attraction],
        days: int,
        max_daily_hours: float = DEFAULT_MAX_DAILY_HOURS,
    ) -> list[DailyPlan]:
        """Önerilen mekanları tüm günlere süre dengesi ve en yakın komşu algoritmasıyla dağıtır."""
        if days < 1:
            raise ValueError("Seyahat günü sayısı en az 1 olmalıdır.")
        if max_daily_hours <= 0:
            raise ValueError("Günlük maksimum gezi süresi sıfırdan büyük olmalıdır.")

        remaining = list(attractions)
        daily_plans: list[DailyPlan] = []
        used_themes: set[str] = set()

        for day_number in range(1, days + 1):
            remaining_days = days - day_number + 1
            day_places: list[Attraction] = []
            day_hours = 0.0

            if remaining:
                first_place = remaining.pop(0)
                day_places.append(first_place)
                day_hours = first_place.duration_hours

                # Gelecek günlerin boş kalmaması için her kalan güne en az 1 mekan sakla.
                max_slots = max(1, len(remaining) + 1 - max(0, remaining_days - 1))
                target_count = math.ceil((len(remaining) + 1) / remaining_days)

                while remaining and len(day_places) < max_slots:
                    if remaining_days > 1 and len(day_places) >= target_count:
                        break
                    fitting = [
                        cand
                        for cand in remaining
                        if day_hours + cand.duration_hours <= max_daily_hours + 1e-9
                    ]
                    if not fitting:
                        break

                    last_place = day_places[-1]
                    nearest = min(
                        fitting,
                        key=lambda cand: (
                            self.calculate_distance_km(last_place, cand),
                            -cand.rating,
                            cand.duration_hours,
                            cand.name,
                        ),
                    )
                    remaining.remove(nearest)
                    day_places.append(nearest)
                    day_hours += nearest.duration_hours
            else:
                free_stop = self._build_free_exploration_stop(
                    city=city,
                    day_number=day_number,
                    max_daily_hours=max_daily_hours,
                )
                day_places.append(free_stop)
                day_hours = free_stop.duration_hours

            theme = self._build_day_theme(day_number, day_places, used_themes)
            activity_cost = round(sum(p.entry_fee_try for p in day_places), 2)
            daily_plans.append(
                DailyPlan(
                    day_number=day_number,
                    theme=theme,
                    attractions=day_places,
                    estimated_hours=round(day_hours, 2),
                    estimated_activity_cost_try=activity_cost,
                    meals_suggestion=self._build_meals_suggestion(city, day_number),
                    schedule_notes=self._build_schedule_notes(city, day_places, day_number),
                )
            )

        return daily_plans
