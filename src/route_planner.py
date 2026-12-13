"""[Aşama 2] Gün bazlı akıllı rota planlayıcı.

Bu modül Aşama 2 kapsamında `feature/rota-ve-arayuz` dalında geliştirilecektir.
"""

from __future__ import annotations

from src.models import Attraction, City, DailyPlan


class RoutePlanner:
    """Mekanları süre, kategori ve coğrafi yakınlığa göre günlere paylaştırır."""

    DEFAULT_MAX_DAILY_HOURS = 7.5

    @staticmethod
    def calculate_distance_km(first: Attraction, second: Attraction) -> float:
        """İki mekan arasındaki kuş uçuşu mesafeyi (Haversine formülü ile km cinsinden) hesaplar.

        TODO (Aşama 2):
        - `math.radians`, `math.sin`, `math.cos`, `math.atan2` kullanarak
          first (lat, lon) ve second (lat, lon) arası mesafeyi km olarak döndür.
        """
        raise NotImplementedError("RoutePlanner.calculate_distance_km Aşama 2'de geliştirilecektir.")

    def build_daily_plans(
        self,
        city: City,
        attractions: list[Attraction],
        days: int,
        max_daily_hours: float = DEFAULT_MAX_DAILY_HOURS,
    ) -> list[DailyPlan]:
        """Önerilen mekanları gün sayısına göre dengeli bir rotaya dağıtır.

        TODO (Aşama 2):
        - Her gün için toplam süre `max_daily_hours` sınırını aşmayacak şekilde mekan ata.
        - Aynı gündeki mekanları coğrafi olarak birbirine yakın seç (en yakın komşu yaklaşımı).
        - Her gün için mekan kategorilerinden anlamlı bir `theme` başlığı üret.
        - Her günün toplam süresini ve aktivite maliyetini hesaplayıp `DailyPlan` listesi döndür.
        """
        raise NotImplementedError("RoutePlanner.build_daily_plans Aşama 2'de geliştirilecektir.")
