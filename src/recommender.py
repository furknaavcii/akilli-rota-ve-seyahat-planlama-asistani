"""[Aşama 2] Otel ve gezilecek mekan öneri motoru.

Bütçe seviyesine ve canlı API kaynaklarına göre en uygun oteli seçer,
kullanıcının ilgi alanlarına ve giriş ücreti sınırına göre mekanları puanlar.
"""

from __future__ import annotations

from typing import Optional

from src.data_loader import normalize_text
from src.models import Attraction, BudgetTier, City, Hotel


class TravelRecommender:
    """Bütçe seviyesi ve ilgi alanlarına göre otel ve mekan önerileri üretir."""

    SUPPORTED_INTERESTS: tuple[str, ...] = (
        "tarih",
        "doga",
        "kultur",
        "gastronomi",
        "deniz",
        "alisveris",
    )

    _INTEREST_ALIASES: dict[str, str] = {
        "muze": "kultur",
        "sanat": "kultur",
        "tiyatro": "kultur",
        "yemek": "gastronomi",
        "mutfak": "gastronomi",
        "lezzet": "gastronomi",
        "plaj": "deniz",
        "sahil": "deniz",
        "kumsal": "deniz",
        "carsi": "alisveris",
        "pazar": "alisveris",
        "manzara": "doga",
        "park": "doga",
        "yayla": "doga",
        "kale": "tarih",
        "antik": "tarih",
    }

    DEFAULT_TIER_PRICES: dict[BudgetTier, float] = {
        BudgetTier.EKONOMIK: 1800.0,
        BudgetTier.ORTA: 4000.0,
        BudgetTier.LUKS: 9000.0,
    }

    @classmethod
    def normalize_interests(cls, interests: Optional[list[str]]) -> set[str]:
        """Kullanıcının girdiği ilgi alanlarını standart kategori adlarına eşler."""
        if not interests:
            return set()
        normalized: set[str] = set()
        for raw in interests:
            token = normalize_text(raw)
            if not token:
                continue
            normalized.add(cls._INTEREST_ALIASES.get(token, token))
        return normalized

    @classmethod
    def _reference_tier_price(cls, city: City, budget_tier: BudgetTier) -> float:
        """Bütçe seviyesi için şehirdeki referans gecelik fiyatı döndürür."""
        matching = [h.nightly_price_try for h in city.hotels if h.tier == budget_tier]
        if matching:
            return sum(matching) / len(matching)
        return cls.DEFAULT_TIER_PRICES[budget_tier]

    def recommend_hotel(
        self,
        city: City,
        budget_tier: BudgetTier,
        hotels: Optional[list[Hotel]] = None,
    ) -> Hotel:
        """Seçilen şehirde bütçe seviyesine en uygun ve en yüksek puanlı oteli döndürür."""
        pool = list(hotels) if hotels is not None else list(city.hotels)
        if not pool:
            raise ValueError(f"{city.name} için önerilecek otel bulunamadı.")

        exact = [h for h in pool if h.tier == budget_tier]
        if exact:
            return min(
                exact,
                key=lambda h: (
                    -h.rating,
                    not h.breakfast_included,
                    h.nightly_price_try,
                    h.name,
                ),
            )

        ref_price = self._reference_tier_price(city, budget_tier)
        return min(
            pool,
            key=lambda h: (
                abs(h.nightly_price_try - ref_price),
                -h.rating,
                h.nightly_price_try,
                h.name,
            ),
        )

    def rank_hotels(
        self,
        city: City,
        budget_tier: BudgetTier,
        hotels: Optional[list[Hotel]] = None,
    ) -> list[Hotel]:
        """Otelleri bütçe seviyesi uyumu, puan, kahvaltı ve fiyat dengesine göre sıralar."""
        pool = list(hotels) if hotels is not None else list(city.hotels)
        if not pool:
            return []

        ref_price = self._reference_tier_price(city, budget_tier)
        exact = sorted(
            (h for h in pool if h.tier == budget_tier),
            key=lambda h: (-h.rating, not h.breakfast_included, h.nightly_price_try, h.name),
        )
        others = sorted(
            (h for h in pool if h.tier != budget_tier),
            key=lambda h: (abs(h.nightly_price_try - ref_price), -h.rating, h.nightly_price_try, h.name),
        )
        return exact + others

    def rank_attractions(
        self,
        city: City,
        interests: Optional[list[str]] = None,
        max_entry_fee_try: Optional[float] = None,
    ) -> list[Attraction]:
        """Şehirdeki mekanları kullanıcının ilgi alanları ve giriş ücreti sınırına göre sıralar."""
        if max_entry_fee_try is not None and max_entry_fee_try < 0:
            raise ValueError("Maksimum giriş ücreti negatif olamaz.")

        candidates = list(city.attractions)
        if max_entry_fee_try is not None:
            candidates = [a for a in candidates if a.entry_fee_try <= max_entry_fee_try]

        norm_interests = self.normalize_interests(interests)

        def _score(attraction: Attraction) -> tuple[float, float, float, str]:
            score = attraction.rating
            category_norm = normalize_text(attraction.category)
            if category_norm in norm_interests:
                score += 2.5
            elif norm_interests:
                haystack = normalize_text(f"{attraction.name} {attraction.description}")
                if any(term in haystack for term in norm_interests):
                    score += 0.4

            if attraction.entry_fee_try == 0:
                score += 0.15

            return (-score, -attraction.rating, attraction.entry_fee_try, attraction.name)

        return sorted(candidates, key=_score)
