"""Çekirdek modüller (veri yükleyici, ulaşım, bütçe, dışa aktarma) için birim testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.budget import BudgetPlanner
from src.data_loader import TravelDataRepository, normalize_text
from src.exporter import TripExporter
from src.models import (
    BudgetTier,
    DailyPlan,
    Season,
    TransportMode,
    TripPlan,
    TripRequest,
)
from src.transport import TransportCalculator


class TestDataLoader(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()

    def test_cities_loaded_and_filtered(self) -> None:
        all_cities = self.repo.list_cities()
        self.assertGreaterEqual(len(all_cities), 8)

        domestic = self.repo.list_cities(domestic_only=True)
        international = self.repo.list_cities(domestic_only=False)
        self.assertTrue(all(c.is_domestic for c in domestic))
        self.assertTrue(all(not c.is_domestic for c in international))
        self.assertEqual(len(domestic) + len(international), len(all_cities))

    def test_turkish_character_normalization_lookup(self) -> None:
        self.assertEqual(normalize_text("İstanbul"), "istanbul")
        self.assertEqual(normalize_text("İZMİR"), "izmir")
        izmir = self.repo.get_city("izmir")
        self.assertEqual(izmir.name, "İzmir")
        self.assertEqual(self.repo.resolve_departure_city("istanbul"), "İstanbul")

    def test_visa_free_filter_includes_belgrad(self) -> None:
        visa_free_abroad = self.repo.list_cities(domestic_only=False, visa_free_only=True)
        ids = [c.id for c in visa_free_abroad]
        self.assertIn("belgrad", ids)
        self.assertNotIn("paris", ids)

    def test_unknown_city_raises_key_error(self) -> None:
        with self.assertRaises(KeyError):
            self.repo.get_city("atlantis")


class TestTransportCalculator(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()
        self.calc = TransportCalculator()

    def test_compare_options_sorted_by_price_and_duration(self) -> None:
        antalya = self.repo.get_city("antalya")
        by_price = self.calc.compare_options(antalya, "İstanbul", travelers=2, sort_by="price")
        by_duration = self.calc.compare_options(antalya, "İstanbul", travelers=2, sort_by="duration")

        self.assertEqual(by_duration[0].mode, TransportMode.UCAK)
        self.assertLessEqual(by_price[0].total_cost_try, by_price[-1].total_cost_try)

    def test_personal_car_splits_cost_up_to_four_passengers(self) -> None:
        antalya = self.repo.get_city("antalya")
        car_2 = self.calc.select_option(
            antalya, "İstanbul", preferred_mode=TransportMode.ARAC, travelers=2
        )
        car_4 = self.calc.select_option(
            antalya, "İstanbul", preferred_mode=TransportMode.ARAC, travelers=4
        )
        car_5 = self.calc.select_option(
            antalya, "İstanbul", preferred_mode=TransportMode.ARAC, travelers=5
        )
        self.assertEqual(car_2.total_cost_try, car_4.total_cost_try)
        self.assertEqual(car_5.total_cost_try, car_4.total_cost_try * 2)

    def test_season_multiplier_applies_to_flights(self) -> None:
        roma = self.repo.get_city("roma")
        normal = self.calc.select_option(
            roma, "İstanbul", preferred_mode=TransportMode.UCAK, season=Season.NORMAL
        )
        high = self.calc.select_option(
            roma, "İstanbul", preferred_mode=TransportMode.UCAK, season=Season.YUKSEK
        )
        self.assertAlmostEqual(high.total_cost_try, normal.total_cost_try * 1.30, places=2)

    def test_unavailable_transport_mode_raises(self) -> None:
        paris = self.repo.get_city("paris")
        with self.assertRaises(ValueError):
            self.calc.select_option(paris, "İstanbul", preferred_mode=TransportMode.TREN)


class TestBudgetPlannerAndExporter(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()
        self.calc = TransportCalculator()
        self.planner = BudgetPlanner(self.calc)
        self.exporter = TripExporter()

    def test_budget_breakdown_and_over_budget_tips(self) -> None:
        city = self.repo.get_city("roma")
        request = TripRequest(
            departure_city="İstanbul",
            destination_id="roma",
            days=4,
            travelers=2,
            budget_tier=BudgetTier.LUKS,
            preferred_transport=TransportMode.UCAK,
            season=Season.YUKSEK,
            max_budget_try=40000.0,
        )
        transport = self.calc.select_option(
            city, request.departure_city, request.preferred_transport, request.travelers, True, request.season
        )
        hotel = next(h for h in city.hotels if h.tier == BudgetTier.LUKS)
        breakdown = self.planner.calculate_breakdown(request, city, transport, hotel)

        self.assertFalse(breakdown.is_within_budget)
        self.assertLess(breakdown.budget_difference_try, 0)
        self.assertGreater(breakdown.total_try, 40000.0)
        self.assertTrue(any("vize" in tip.lower() for tip in breakdown.savings_tips))
        self.assertTrue(any("tasarruf" in tip.lower() for tip in breakdown.savings_tips))

    def test_currency_conversion(self) -> None:
        eur = self.planner.convert_from_try(38500.0, "EUR", self.repo.exchange_rates_try)
        self.assertEqual(eur, 1000.0)

    def test_markdown_and_html_export(self) -> None:
        city = self.repo.get_city("kapadokya")
        request = TripRequest(
            departure_city="Ankara",
            destination_id="kapadokya",
            days=2,
            travelers=2,
            budget_tier=BudgetTier.ORTA,
        )
        transport = self.calc.select_option(city, request.departure_city, travelers=request.travelers)
        hotel = next(h for h in city.hotels if h.tier == BudgetTier.ORTA)
        daily_plans = [
            DailyPlan(
                day_number=1,
                theme="Tarih ve Doğa",
                attractions=list(city.attractions[:2]),
                estimated_hours=4.0,
                estimated_activity_cost_try=sum(a.entry_fee_try for a in city.attractions[:2]),
            )
        ]
        budget = self.planner.calculate_breakdown(request, city, transport, hotel, daily_plans)
        plan = TripPlan(
            request=request,
            city=city,
            transport=transport,
            hotel=hotel,
            daily_plans=daily_plans,
            budget=budget,
        )

        with tempfile.TemporaryDirectory() as tmp:
            md_path = self.exporter.save_markdown(plan, Path(tmp) / "plan.md")
            html_path = self.exporter.save_html(plan, Path(tmp) / "plan.html")

            md_text = md_path.read_text(encoding="utf-8")
            html_text = html_path.read_text(encoding="utf-8")

            self.assertIn("Kapadokya (Nevşehir), Türkiye — Seyahat Planı", md_text)
            self.assertIn("GENEL TOPLAM", md_text)
            self.assertIn("<!DOCTYPE html>", html_text)
            self.assertIn("Göreme Açık Hava Müzesi", html_text)


if __name__ == "__main__":
    unittest.main()
