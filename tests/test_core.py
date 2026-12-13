"""Çekirdek modüller (veri yükleyici, ulaşım, bütçe, dışa aktarma) için birim testleri."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from urllib.error import URLError

from src.budget import BudgetPlanner
from src.data_loader import TravelDataRepository, normalize_text
from src.exporter import TripExporter
from src.live_api import LiveTravelDataClient
from src.models import (
    BudgetTier,
    DailyPlan,
    Season,
    TransportMode,
    TripPlan,
    TripRequest,
    WeatherSummary,
)
from src.transport import TransportCalculator


class TestDataLoader(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()

    def test_cities_loaded_and_filtered(self) -> None:
        featured = self.repo.list_cities(featured_only=True)
        self.assertEqual(len(featured), 12)

        provinces = self.repo.list_provinces()
        self.assertEqual(len(provinces), 81)
        self.assertEqual(len(self.repo.departure_cities), 81)

        all_cities = self.repo.list_cities()
        domestic = self.repo.list_cities(domestic_only=True)
        international = self.repo.list_cities(domestic_only=False)
        self.assertGreaterEqual(len(domestic), 81)
        self.assertEqual(len(international), 7)
        self.assertTrue(all(c.is_domestic for c in domestic))
        self.assertTrue(all(not c.is_domestic for c in international))
        self.assertEqual(len(domestic) + len(international), len(all_cities))

    def test_kars_plate_and_alias_lookups(self) -> None:
        kars = self.repo.get_city("Kars")
        self.assertEqual(kars.id, "kars")
        self.assertTrue(any("Ani" in a.name for a in kars.attractions))
        self.assertEqual(len(kars.hotels), 3)
        self.assertGreaterEqual(len(kars.attractions), 7)
        self.assertGreaterEqual(len(kars.local_dishes), 3)
        self.assertEqual(self.repo.get_city("36").id, "kars")
        self.assertEqual(self.repo.get_city("Urfa").id, "sanliurfa")
        self.assertEqual(self.repo.get_city("Safranbolu").id, "karabuk")
        self.assertEqual(self.repo.resolve_departure_city("eskisehir"), "Eskişehir")

        # Tüm öne çıkan şehirlerin de en az 6 oteli ve yöresel lezzetleri olmalı
        for featured in self.repo.list_cities(featured_only=True):
            self.assertGreaterEqual(len(featured.hotels), 6)
            self.assertGreaterEqual(len(featured.local_dishes), 3)

        # Kırşehir ve tüm 81 ilin kendine özgü yöresel yemekleri olmalı (başka ilin yemeği çıkmamalı)
        kirsehir = self.repo.get_city("Kırşehir")
        self.assertTrue(any("Çullama" in d for d in kirsehir.local_dishes))
        self.assertFalse(any("Kayseri Mantısı" in d for d in kirsehir.local_dishes))
        for prov in self.repo.list_provinces():
            city = self.repo.get_city(prov.id)
            self.assertGreaterEqual(len(city.local_dishes), 3)
            self.assertGreaterEqual(len(city.attractions), 6)
            self.assertFalse(
                any("Panoramik Seyir ve Akşam Yürüyüşü" in a.name for a in city.attractions)
            )

        bartin = self.repo.get_city("Bartın")
        self.assertGreaterEqual(len(bartin.attractions), 8)
        self.assertTrue(any("Amasra" in a.name for a in bartin.attractions))
        self.assertTrue(any("Ulukaya" in a.name for a in bartin.attractions))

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

    def test_dynamic_routes_for_kars_and_dogu_ekspresi(self) -> None:
        kars = self.repo.get_city("Kars")
        options = self.calc.compare_options(kars, "Ankara", travelers=2, sort_by="price")
        modes = {opt.mode for opt in options}
        self.assertEqual(
            modes,
            {TransportMode.UCAK, TransportMode.OTOBUS, TransportMode.TREN, TransportMode.ARAC},
        )
        train_opt = next(opt for opt in options if opt.mode == TransportMode.TREN)
        self.assertIn("Doğu Ekspresi", train_opt.provider)

    def test_dynamic_yht_and_abroad_from_any_province(self) -> None:
        ankara = self.repo.get_city("Ankara")
        yht = self.calc.select_option(ankara, "Eskişehir", preferred_mode=TransportMode.TREN)
        self.assertIn("YHT", yht.provider)

        roma = self.repo.get_city("Roma")
        bursa_roma = self.calc.select_option(roma, "Bursa", preferred_mode=TransportMode.UCAK)
        self.assertGreater(bursa_roma.total_cost_try, 0)

    def test_same_departure_and_destination_raises(self) -> None:
        kars = self.repo.get_city("Kars")
        with self.assertRaises(ValueError):
            self.calc.compare_options(kars, "Kars")

    def test_individual_airlines_and_preferred_provider_selection(self) -> None:
        kars = self.repo.get_city("Kars")
        ajet = self.calc.select_option(
            kars, "Ankara", preferred_mode=TransportMode.UCAK, preferred_provider="AJet"
        )
        thy = self.calc.select_option(
            kars, "Ankara", preferred_mode=TransportMode.UCAK, preferred_provider="THY"
        )
        self.assertIn("AJet", ajet.provider)
        self.assertIn("ESB → KSY", ajet.details)
        self.assertLess(ajet.total_cost_try, thy.total_cost_try)

        kamil = self.calc.select_option(
            kars, "Ankara", preferred_mode=TransportMode.OTOBUS, preferred_provider="Kamil Koç"
        )
        self.assertEqual(kamil.provider, "Kamil Koç")

    def test_kayseri_kirsehir_realistic_2026_bus_tariff(self) -> None:
        kirsehir = self.repo.get_city("Kırşehir")
        kamil = self.calc.select_option(
            kirsehir,
            "Kayseri",
            preferred_mode=TransportMode.OTOBUS,
            preferred_provider="Kamil Koç",
            travelers=2,
            round_trip=True,
        )
        # 2026 Obilet referansı: Kayseri-Kırşehir tek yön ~600-650 TL
        self.assertGreaterEqual(kamil.one_way_per_person_try, 550.0)
        self.assertLessEqual(kamil.one_way_per_person_try, 680.0)
        self.assertAlmostEqual(kamil.total_cost_try, kamil.one_way_per_person_try * 4, places=2)

    def test_kayseri_bartin_and_europe_2026_calibration(self) -> None:
        bartin = self.repo.get_city("Bartın")
        kamil = self.calc.select_option(
            bartin, "Kayseri", preferred_mode=TransportMode.OTOBUS, preferred_provider="Kamil Koç"
        )
        # 2026 Obilet referansı: Kayseri-Bartın aktarmalı/ara hat ~1.700-2.300 TL ve ~9.5-11 saat
        self.assertGreaterEqual(kamil.one_way_per_person_try, 1600.0)
        self.assertLessEqual(kamil.one_way_per_person_try, 2300.0)
        self.assertGreaterEqual(kamil.one_way_duration_hours, 9.0)

        viyana = self.repo.get_city("Viyana")
        ajet_vie = self.calc.select_option(
            viyana, "İstanbul", preferred_mode=TransportMode.UCAK, preferred_provider="AJet", round_trip=True
        )
        # 2026 İstanbul-Viyana gidiş-dönüş ~4.000-8.500 TL
        self.assertGreaterEqual(ajet_vie.per_person_cost_try, 4000.0)
        self.assertLessEqual(ajet_vie.per_person_cost_try, 8500.0)

        self.assertEqual(
            LiveTravelDataClient.build_obilet_bus_url("Kayseri", "Bartın"),
            "https://www.obilet.com/otobus-bileti/kayseri-bartin",
        )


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

    def test_find_affordable_cities_filters_and_sorts(self) -> None:
        all_cities = self.repo.list_cities()
        options = self.planner.find_affordable_cities(
            cities=all_cities,
            departure_city="İstanbul",
            max_budget_try=25000.0,
            days=3,
            travelers=2,
            budget_tier=BudgetTier.EKONOMIK,
        )
        self.assertGreaterEqual(len(options), 3)
        totals = [opt.budget.total_try for opt in options]
        self.assertEqual(totals, sorted(totals))
        self.assertTrue(all(opt.remaining_budget_try >= 0 for opt in options))

        visa_free_abroad = self.planner.find_affordable_cities(
            cities=all_cities,
            departure_city="İstanbul",
            max_budget_try=45000.0,
            days=3,
            travelers=1,
            domestic_only=False,
            visa_free_only=True,
        )
        self.assertEqual([opt.city.id for opt in visa_free_abroad], ["belgrad"])

    def test_dual_currency_and_weather_in_exports(self) -> None:
        city = self.repo.get_city("prag")
        request = TripRequest(
            departure_city="İstanbul",
            destination_id="prag",
            days=3,
            travelers=1,
            budget_tier=BudgetTier.ORTA,
        )
        transport = self.calc.select_option(city, request.departure_city, travelers=1)
        hotel = next(h for h in city.hotels if h.tier == BudgetTier.ORTA)
        budget = self.planner.calculate_breakdown(request, city, transport, hotel)
        plan = TripPlan(
            request=request,
            city=city,
            transport=transport,
            hotel=hotel,
            daily_plans=[],
            budget=budget,
            exchange_rates_try=self.repo.exchange_rates_try,
            weather=WeatherSummary(
                city_name="Prag",
                temperature_c=16.5,
                condition_tr="Az Bulutlu",
                wind_kmh=11.2,
                min_temp_c=9.0,
                max_temp_c=19.0,
            ),
        )
        md_text = self.exporter.to_markdown(plan)
        html_text = self.exporter.to_html(plan)

        self.assertIn("CZK)", md_text)
        self.assertIn("Güncel Hava Durumu (Canlı)", md_text)
        self.assertIn("16.5°C", html_text)
        self.assertIn("CZK)", html_text)

    def test_detailed_report_includes_photos_maps_tables_and_dishes(self) -> None:
        from dataclasses import replace

        kars = self.repo.get_city("Kars")
        kars_with_media = replace(
            kars,
            image_url="https://example.org/kars.jpg",
            attractions=tuple(
                replace(a, image_url=f"https://example.org/attr_{i}.jpg")
                for i, a in enumerate(kars.attractions)
            ),
        )
        req = TripRequest("Ankara", "kars", days=3, travelers=2, budget_tier=BudgetTier.ORTA)
        all_opts = self.calc.compare_options(kars_with_media, "Ankara", travelers=2)
        chosen = all_opts[0]
        hotel = next(h for h in kars_with_media.hotels if h.tier == BudgetTier.ORTA)
        daily = [
            DailyPlan(1, "Tarih Rotası", list(kars_with_media.attractions[0:2]), 7.0, 380, "Kars kazı ve peynir tadımı"),
            DailyPlan(2, "Şehir ve Kültür", list(kars_with_media.attractions[2:4]), 4.5, 80, "Hangel ve yöresel kahve"),
            DailyPlan(3, "Çarşı ve Gün Batımı", list(kars_with_media.attractions[4:7]), 5.5, 60, "Gravyer alışverişi"),
        ]
        budget = self.planner.calculate_breakdown(req, kars_with_media, chosen, hotel, daily)
        plan = TripPlan(
            request=req,
            city=kars_with_media,
            transport=chosen,
            hotel=hotel,
            daily_plans=daily,
            budget=budget,
            all_transport_options=all_opts,
            alternative_hotels=list(kars_with_media.hotels),
        )
        html_out = self.exporter.to_html(plan)
        md_out = self.exporter.to_markdown(plan)

        self.assertIn("https://example.org/kars.jpg", html_out)
        self.assertIn("https://example.org/attr_0.jpg", html_out)
        self.assertIn("google.com/maps/search", html_out)
        self.assertIn("Ulaşım & Firma Karşılaştırması", html_out)
        self.assertIn("Konaklama Alternatifleri", html_out)
        self.assertIn("3. Gün", html_out)
        self.assertIn("Ne Yenir?", md_out)
        self.assertIn("Tandırda Kars Kazı", md_out)


class TestLiveTravelDataClient(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()

    def test_live_exchange_rates_success(self) -> None:
        def fake_get(_url: str, _timeout: float) -> dict:
            return {"result": "success", "rates": {"EUR": 0.025, "USD": 0.028}}

        client = LiveTravelDataClient(http_get_json=fake_get)
        rates, is_live = client.fetch_exchange_rates({"TRY": 1.0, "EUR": 38.5, "USD": 35.8})
        self.assertTrue(is_live)
        self.assertAlmostEqual(rates["EUR"], 40.0, places=2)
        self.assertAlmostEqual(rates["USD"], 1.0 / 0.028, places=2)

    def test_live_exchange_rates_offline_fallback(self) -> None:
        def failing_get(_url: str, _timeout: float) -> dict:
            raise URLError("offline")

        client = LiveTravelDataClient(http_get_json=failing_get)
        fallback = {"TRY": 1.0, "EUR": 38.5, "USD": 35.8}
        rates, is_live = client.fetch_exchange_rates(fallback)
        self.assertFalse(is_live)
        self.assertEqual(rates, fallback)

    def test_live_weather_success_and_fallback(self) -> None:
        roma = self.repo.get_city("roma")

        def fake_weather(_url: str, _timeout: float) -> dict:
            return {
                "current": {
                    "temperature_2m": 21.4,
                    "weather_code": 0,
                    "wind_speed_10m": 8.5,
                },
                "daily": {
                    "temperature_2m_min": [14.0, 13.5, 15.0],
                    "temperature_2m_max": [23.0, 24.5, 22.0],
                },
            }

        client = LiveTravelDataClient(http_get_json=fake_weather)
        summary = client.fetch_city_weather(roma)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary.temperature_c, 21.4)
        self.assertEqual(summary.condition_tr, "Açık ve Güneşli")
        self.assertEqual(summary.min_temp_c, 13.5)
        self.assertEqual(summary.max_temp_c, 24.5)

        offline_client = LiveTravelDataClient(
            http_get_json=lambda _u, _t: (_ for _ in ()).throw(URLError("no network"))
        )
        self.assertIsNone(offline_client.fetch_city_weather(roma))

    def test_overpass_live_hotels_and_offline_fallback(self) -> None:
        kars = self.repo.get_city("Kars")

        def fake_overpass(_url: str, _form: dict, _timeout: float) -> dict:
            return {
                "elements": [
                    {"tags": {"name": "Cheltikov Hotel", "tourism": "hotel", "stars": "4", "addr:street": "Kars Merkez"}},
                    {"tags": {"name": "Grand Ani Hotel", "tourism": "hotel", "stars": "5"}},
                    {"tags": {"name": "Kars Butik Pansiyon", "tourism": "guest_house"}},
                ]
            }

        client = LiveTravelDataClient(
            http_get_json=lambda _u, _t: (_ for _ in ()).throw(URLError("skip photon")),
            http_post_json=fake_overpass,
            serpapi_key="",
        )
        hotels, source = client.fetch_live_hotels(kars)
        self.assertIn("OpenStreetMap", source)
        self.assertEqual(len(hotels), 3)
        self.assertTrue(any(h.name == "Cheltikov Hotel" for h in hotels))

        # Photon (Komoot OSM) canlı otel araması testi (Bartın / Amasra)
        bartin = self.repo.get_city("Bartın")

        def fake_photon(_url: str, _timeout: float) -> dict:
            return {
                "features": [
                    {
                        "geometry": {"coordinates": [32.386, 41.746]},
                        "properties": {
                            "osm_value": "hotel",
                            "name": "North Door Hotel",
                            "city": "Amasra",
                        },
                    },
                    {
                        "geometry": {"coordinates": [32.385, 41.748]},
                        "properties": {
                            "osm_value": "hotel",
                            "name": "Diamond Hotel Amasra",
                            "city": "Amasra",
                        },
                    },
                ]
            }

        photon_client = LiveTravelDataClient(http_get_json=fake_photon, serpapi_key="")
        p_hotels, p_source = photon_client.fetch_live_hotels(bartin)
        self.assertIn("Photon", p_source)
        self.assertTrue(any(h.name == "North Door Hotel" for h in p_hotels))

        offline = LiveTravelDataClient(
            http_get_json=lambda _u, _t: (_ for _ in ()).throw(URLError("offline")),
            http_post_json=lambda _u, _f, _t: (_ for _ in ()).throw(URLError("offline")),
            serpapi_key="",
        )
        fallback_hotels, fallback_source = offline.fetch_live_hotels(kars)
        self.assertIn("Çevrimdışı", fallback_source)
        self.assertEqual(len(fallback_hotels), len(kars.hotels))

    def test_google_flights_and_hotels_with_serpapi_key(self) -> None:
        kars = self.repo.get_city("Kars")

        def fake_serpapi(url: str, _timeout: float) -> dict:
            if "engine=google_flights" in url:
                return {
                    "best_flights": [
                        {
                            "price": 2450,
                            "total_duration": 105,
                            "flights": [
                                {
                                    "airline": "AJet",
                                    "departure_airport": {"time": "2026-12-27 08:20"},
                                    "arrival_airport": {"time": "2026-12-27 10:05"},
                                }
                            ],
                        }
                    ]
                }
            return {
                "properties": [
                    {
                        "name": "The Kars Park Hotel",
                        "rate_per_night": {"extracted_lowest": 3250},
                        "overall_rating": 4.6,
                        "amenities": ["Ücretsiz kahvaltı", "Wi-Fi"],
                    }
                ]
            }

        client = LiveTravelDataClient(http_get_json=fake_serpapi, serpapi_key="demo-key")
        flights = client.fetch_live_flights("Ankara", kars, days=3, travelers=2)
        self.assertEqual(len(flights), 1)
        self.assertEqual(flights[0].provider, "AJet")
        self.assertEqual(flights[0].source, "Google Flights (Canlı)")
        self.assertEqual(flights[0].total_cost_try, 4900.0)

        hotels, source = client.fetch_live_hotels(kars, days=3, travelers=2)
        self.assertEqual(source, "Google Hotels (Canlı)")
        self.assertEqual(hotels[0].name, "The Kars Park Hotel")
        self.assertEqual(hotels[0].nightly_price_try, 3250.0)

    def test_wikipedia_photo_enrichment_and_clothing_advice(self) -> None:
        kars = self.repo.get_city("Kars")

        def fake_wiki(url: str, _timeout: float) -> dict:
            if "page/summary/Kars" in url:
                return {"thumbnail": {"source": "https://upload.wikimedia.org/kars_cover.jpg"}}
            return {"thumbnail": {"source": "https://upload.wikimedia.org/landmark.jpg"}}

        client = LiveTravelDataClient(http_get_json=fake_wiki, serpapi_key="")
        enriched = client.enrich_city_media(kars, max_attraction_photos=2)
        self.assertEqual(enriched.image_url, "https://upload.wikimedia.org/kars_cover.jpg")
        self.assertEqual(enriched.attractions[0].image_url, "https://upload.wikimedia.org/landmark.jpg")

        advice = client.build_clothing_advice(temp_c=1.0, weather_code=73)
        self.assertIn("soğuk", advice.lower())
        self.assertIn("kar", advice.lower())


if __name__ == "__main__":
    unittest.main()
