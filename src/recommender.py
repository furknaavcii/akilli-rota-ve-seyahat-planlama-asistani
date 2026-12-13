"""[Aşama 2] Otel ve gezilecek mekan öneri motoru.

Bu modül Aşama 2 kapsamında `feature/rota-ve-arayuz` dalında geliştirilecektir.
"""

from __future__ import annotations

from typing import Optional

from src.models import Attraction, BudgetTier, City, Hotel


class TravelRecommender:
    """Bütçe seviyesi ve ilgi alanlarına göre otel ve mekan önerileri üretir."""

    def recommend_hotel(self, city: City, budget_tier: BudgetTier) -> Hotel:
        """Seçilen şehirde bütçe seviyesine en uygun oteli döndürür.

        TODO (Aşama 2):
        - city.hotels içinden `budget_tier` ile eşleşen otelleri filtrele.
        - Birden fazla seçenek varsa puana (rating) göre en yüksek olanı seç.
        - Eşleşme yoksa fiyata göre en yakın oteli döndür.
        """
        raise NotImplementedError("TravelRecommender.recommend_hotel Aşama 2'de geliştirilecektir.")

    def rank_attractions(
        self,
        city: City,
        interests: Optional[list[str]] = None,
        max_entry_fee_try: Optional[float] = None,
    ) -> list[Attraction]:
        """Şehirdeki mekanları kullanıcının ilgi alanları ve puanına göre sıralar.

        TODO (Aşama 2):
        - `max_entry_fee_try` verildiyse bütçeyi aşan mekanları ele.
        - `interests` listesindeki kategorilere uyan mekanlara ek öncelik puanı ver.
        - Sonuçları skor ve puana göre büyükten küçüğe sırala.
        """
        raise NotImplementedError("TravelRecommender.rank_attractions Aşama 2'de geliştirilecektir.")
