"""[Aşama 2] Öneri motoru, rota planlayıcı, uçtan uca entegrasyon ve Web UI testleri."""

from __future__ import annotations

import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from api.index import handler as vercel_handler
from main import build_parser
from src.cli import _parse_numeric_input, _prompt_float_optional, run_cli
from src.data_loader import TravelDataRepository
from src.live_api import LiveTravelDataClient
from src.models import Attraction, BudgetTier, Hotel, Season, TransportMode, TripPlan, TripRequest
from src.planner import TripPlanService
from src.recommender import TravelRecommender
from src.route_planner import RoutePlanner
from src.transport import haversine_km
from src.web_ui import TravelWebRequestHandler, create_server


class TestTravelRecommender(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()
        self.recommender = TravelRecommender()

    def test_recommend_hotel_selects_highest_rated_in_tier(self) -> None:
        antalya = self.repo.get_city("antalya")
        ekonomik = self.recommender.recommend_hotel(antalya, BudgetTier.EKONOMIK)
        orta = self.recommender.recommend_hotel(antalya, BudgetTier.ORTA)
        luks = self.recommender.recommend_hotel(antalya, BudgetTier.LUKS)

        self.assertEqual(ekonomik.tier, BudgetTier.EKONOMIK)
        self.assertEqual(orta.tier, BudgetTier.ORTA)
        self.assertEqual(luks.tier, BudgetTier.LUKS)

        tier_ekonomik = [h for h in antalya.hotels if h.tier == BudgetTier.EKONOMIK]
        self.assertEqual(ekonomik.rating, max(h.rating for h in tier_ekonomik))

    def test_recommend_hotel_supports_live_hotels_and_closest_price_fallback(self) -> None:
        kars = self.repo.get_city("kars")
        live_hotels = [
            Hotel("Canlı Lüks Otel", BudgetTier.LUKS, 7200.0, 4.9, "Merkez", True),
            Hotel("Canlı Ekonomik Pansiyon", BudgetTier.EKONOMIK, 1550.0, 4.3, "Merkez", False),
            Hotel("Canlı Butik Pansiyon", BudgetTier.EKONOMIK, 1650.0, 4.7, "Kaleiçi", True),
        ]

        best_eco = self.recommender.recommend_hotel(kars, BudgetTier.EKONOMIK, hotels=live_hotels)
        self.assertEqual(best_eco.name, "Canlı Butik Pansiyon")

        # Listede ORTA seviyesi yoksa referans fiyata en yakın otel seçilmeli
        closest_orta = self.recommender.recommend_hotel(kars, BudgetTier.ORTA, hotels=live_hotels)
        self.assertEqual(closest_orta.name, "Canlı Butik Pansiyon")

    def test_recommend_hotel_empty_list_raises(self) -> None:
        kars = self.repo.get_city("kars")
        with self.assertRaises(ValueError):
            self.recommender.recommend_hotel(kars, BudgetTier.ORTA, hotels=[])

    def test_rank_hotels_places_matching_tier_first(self) -> None:
        istanbul = self.repo.get_city("istanbul")
        ranked = self.recommender.rank_hotels(istanbul, BudgetTier.ORTA)
        self.assertEqual(len(ranked), len(istanbul.hotels))
        self.assertEqual(ranked[0].tier, BudgetTier.ORTA)

    def test_rank_attractions_prioritizes_interests_and_filters_fee(self) -> None:
        istanbul = self.repo.get_city("istanbul")
        # Türkçe karakter ve eş anlamlı kelime ("müze" -> "kultur", "doğa" -> "doga")
        ranked = self.recommender.rank_attractions(
            istanbul,
            interests=["Tarih", "Müze"],
            max_entry_fee_try=400.0,
        )
        self.assertGreater(len(ranked), 0)
        self.assertTrue(all(a.entry_fee_try <= 400.0 for a in ranked))
        self.assertIn(ranked[0].category, {"tarih", "kultur"})

        free_only = self.recommender.rank_attractions(istanbul, max_entry_fee_try=0.0)
        self.assertTrue(all(a.entry_fee_try == 0.0 for a in free_only))

    def test_rank_attractions_negative_fee_raises(self) -> None:
        kars = self.repo.get_city("kars")
        with self.assertRaises(ValueError):
            self.recommender.rank_attractions(kars, max_entry_fee_try=-50.0)


class TestRoutePlanner(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = TravelDataRepository()
        self.planner = RoutePlanner()

    def test_calculate_distance_km_matches_haversine_and_zero_for_same_point(self) -> None:
        istanbul = self.repo.get_city("istanbul")
        first = istanbul.attractions[0]
        second = istanbul.attractions[1]

        self.assertEqual(self.planner.calculate_distance_km(first, first), 0.0)
        expected = round(haversine_km(first.lat, first.lon, second.lat, second.lon), 3)
        self.assertAlmostEqual(
            self.planner.calculate_distance_km(first, second), expected, places=3
        )

    def test_build_daily_plans_populates_all_days_without_empty_days(self) -> None:
        for city_id in ("kars", "antalya", "roma"):
            city = self.repo.get_city(city_id)
            for days in (1, 3, 5, 7, 10):
                plans = self.planner.build_daily_plans(
                    city=city,
                    attractions=list(city.attractions),
                    days=days,
                )
                self.assertEqual(len(plans), days)
                self.assertEqual([p.day_number for p in plans], list(range(1, days + 1)))
                for day in plans:
                    self.assertGreaterEqual(len(day.attractions), 1)
                    self.assertGreater(day.estimated_hours, 0.0)

    def test_build_daily_plans_nearest_neighbor_and_max_hours(self) -> None:
        kars = self.repo.get_city("kars")
        p_start = Attraction("Başlangıç", "tarih", 0, 2.0, 4.9, "Merkez", 41.000, 29.000, "Merkez")
        p_far = Attraction("Uzak Nokta", "doga", 0, 2.0, 4.8, "Uzak", 41.180, 29.220, "Uzak")
        p_near = Attraction("Yakın Nokta", "kultur", 0, 2.0, 4.5, "Yakın", 41.005, 29.004, "Yakın")
        p_too_long = Attraction("Uzun Tur", "doga", 0, 5.0, 4.9, "Kıyı", 41.006, 29.005, "Uzun")

        plans = self.planner.build_daily_plans(
            city=kars,
            attractions=[p_start, p_far, p_near, p_too_long],
            days=2,
            max_daily_hours=5.0,
        )
        self.assertEqual(plans[0].attractions[0].name, "Başlangıç")
        self.assertEqual(plans[0].attractions[1].name, "Yakın Nokta")
        for day in plans:
            self.assertLessEqual(day.estimated_hours, 5.0)

    def test_build_daily_plans_themes_local_dishes_and_notes(self) -> None:
        gaziantep = self.repo.get_city("gaziantep")
        plans = self.planner.build_daily_plans(
            city=gaziantep,
            attractions=list(gaziantep.attractions),
            days=3,
        )
        for day in plans:
            self.assertTrue(bool(day.theme.strip()))
            self.assertTrue(
                any(dish in day.meals_suggestion for dish in gaziantep.local_dishes)
            )
            self.assertTrue(bool(day.schedule_notes.strip()))

    def test_build_daily_plans_invalid_arguments_raise(self) -> None:
        kars = self.repo.get_city("kars")
        with self.assertRaises(ValueError):
            self.planner.build_daily_plans(kars, list(kars.attractions), days=0)
        with self.assertRaises(ValueError):
            self.planner.build_daily_plans(
                kars, list(kars.attractions), days=2, max_daily_hours=0.0
            )


class TestEndToEndIntegration(unittest.TestCase):
    @staticmethod
    def _offline_service() -> TripPlanService:
        offline_client = LiveTravelDataClient(
            http_get_json=lambda _u, _t: (_ for _ in ()).throw(URLError("offline")),
            http_post_json=lambda _u, _f, _t: (_ for _ in ()).throw(URLError("offline")),
            serpapi_key="",
        )
        return TripPlanService(live_client=offline_client)

    def test_end_to_end_trip_plan_offline_fallback_and_export(self) -> None:
        service = self._offline_service()
        request = TripRequest(
            departure_city="Ankara",
            destination_id="kars",
            days=4,
            travelers=2,
            budget_tier=BudgetTier.ORTA,
            preferred_transport=TransportMode.TREN,
            season=Season.NORMAL,
            interests=["tarih", "gastronomi"],
        )
        plan = service.create_trip_plan(request=request, use_live_data=True, enrich_media=True)
        self.assertIsInstance(plan, TripPlan)
        self.assertEqual(plan.city.id, "kars")
        self.assertEqual(len(plan.daily_plans), 4)
        self.assertIn("Doğu Ekspresi", plan.transport.provider)
        self.assertGreater(plan.budget.total_try, 0.0)
        self.assertIsNone(plan.weather)

        md_text = service.exporter.to_markdown(plan)
        html_text = service.exporter.to_html(plan)
        self.assertIn("4. Gün", md_text)
        self.assertIn("Doğu Ekspresi", html_text)
        self.assertIn("GENEL TOPLAM", md_text)

    def test_end_to_end_trip_plan_with_mocked_live_data_and_provider_selection(self) -> None:
        def fake_get(url: str, _timeout: float) -> dict:
            if "open.er-api.com" in url:
                return {"result": "success", "rates": {"EUR": 0.025, "USD": 0.028}}
            if "open-meteo.com" in url:
                return {
                    "current": {"temperature_2m": 18.0, "weather_code": 1, "wind_speed_10m": 9.0},
                    "daily": {"temperature_2m_min": [11.0], "temperature_2m_max": [21.0]},
                }
            if "photon.komoot.io" in url:
                return {
                    "features": [
                        {
                            "geometry": {"coordinates": [43.095, 40.602]},
                            "properties": {"osm_value": "hotel", "name": "Kars Konak Hotel", "city": "Kars"},
                        }
                    ]
                }
            if "tr.wikipedia.org/api/rest_v1/page/summary" in url:
                return {"thumbnail": {"source": "https://upload.wikimedia.org/kars_mock.jpg"}}
            return {}

        live_client = LiveTravelDataClient(
            http_get_json=fake_get,
            http_post_json=lambda _u, _f, _t: {},
            serpapi_key="",
        )
        service = TripPlanService(live_client=live_client)
        request = TripRequest(
            departure_city="Ankara",
            destination_id="kars",
            days=3,
            travelers=2,
            budget_tier=BudgetTier.ORTA,
            preferred_transport=TransportMode.UCAK,
            interests=["tarih"],
        )
        plan = service.create_trip_plan(
            request=request,
            preferred_provider="AJet",
            preferred_hotel_name="Kars Konak Hotel",
            use_live_data=True,
            enrich_media=True,
        )
        self.assertIn("AJet", plan.transport.provider)
        self.assertEqual(plan.hotel.name, "Kars Konak Hotel")
        self.assertIsNotNone(plan.weather)
        self.assertEqual(plan.city.image_url, "https://upload.wikimedia.org/kars_mock.jpg")
        self.assertAlmostEqual(plan.exchange_rates_try["EUR"], 40.0, places=2)

    def test_web_ui_api_endpoints_end_to_end(self) -> None:
        service = self._offline_service()
        server = create_server(host="127.0.0.1", port=0, service=service)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        base = f"http://127.0.0.1:{port}"
        try:
            with urlopen(f"{base}/", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                home_html = resp.read().decode("utf-8")
                self.assertIn("Akıllı Rota ve Seyahat Planlama Asistanı", home_html)
                self.assertNotIn("/\\/g", home_html)

            with urlopen(f"{base}/api/meta", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                meta = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(len(meta["departure_cities"]), 81)
                self.assertGreaterEqual(len(meta["cities"]), 88)

            def post_json(path: str, body: dict) -> dict:
                req = Request(
                    f"{base}{path}",
                    data=json.dumps(body).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(req, timeout=5) as r:
                    self.assertEqual(r.status, 200)
                    return json.loads(r.read().decode("utf-8"))

            options_data = post_json(
                "/api/options",
                {"departure_city": "İstanbul", "destination_id": "kapadokya", "days": 3, "travelers": 2},
            )
            self.assertGreaterEqual(len(options_data["transport_options"]), 3)
            self.assertGreaterEqual(len(options_data["hotels"]), 3)

            plan_data = post_json(
                "/api/plan",
                {
                    "departure_city": "İstanbul",
                    "destination_id": "kapadokya",
                    "days": 3,
                    "travelers": 2,
                    "budget_tier": "orta",
                    "interests": ["tarih", "doga"],
                    "use_live_data": False,
                },
            )
            plan_id = plan_data["plan_id"]
            self.assertEqual(len(plan_data["daily_plans"]), 3)
            self.assertGreater(plan_data["budget"]["total_try"], 0)

            aff_data = post_json(
                "/api/affordable",
                {
                    "departure_city": "İstanbul",
                    "max_budget_try": 30000,
                    "days": 3,
                    "travelers": 2,
                    "budget_tier": "ekonomik",
                },
            )
            self.assertGreater(aff_data["count"], 0)

            with urlopen(f"{base}/api/export/html?plan_id={plan_id}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("<!DOCTYPE html>", resp.read().decode("utf-8"))

            with urlopen(f"{base}/api/export/md?plan_id={plan_id}", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("GENEL TOPLAM", resp.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_all_81_provinces_and_abroad_cities_plan_without_error(self) -> None:
        repo = TravelDataRepository()
        recommender = TravelRecommender()
        route_planner = RoutePlanner()

        all_cities = repo.list_cities()
        self.assertGreaterEqual(len(all_cities), 88)
        for city in all_cities:
            hotel = recommender.recommend_hotel(city, BudgetTier.ORTA)
            self.assertIsNotNone(hotel)
            ranked = recommender.rank_attractions(city, interests=["tarih", "doga"])
            daily = route_planner.build_daily_plans(city=city, attractions=ranked, days=3)
            self.assertEqual(len(daily), 3)
            self.assertTrue(all(len(day.attractions) >= 1 for day in daily))
            summary = route_planner.summarize_route(daily)
            self.assertEqual(summary["days"], 3)
            self.assertGreaterEqual(summary["total_attractions"], 3)

    def test_web_ui_error_handling_and_export_plan_to_dir(self) -> None:
        service = self._offline_service()
        server = create_server(host="127.0.0.1", port=0, service=service)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            bad_req = Request(
                f"{base}/api/plan",
                data=json.dumps({"departure_city": "Kars", "destination_id": "kars"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(HTTPError) as ctx:
                urlopen(bad_req, timeout=5)
            self.assertEqual(ctx.exception.code, 400)
            ctx.exception.close()

            with self.assertRaises(HTTPError) as ctx_404:
                urlopen(f"{base}/api/export/html?plan_id=olmayan", timeout=5)
            self.assertEqual(ctx_404.exception.code, 404)
            ctx_404.exception.close()

            plan = service.create_trip_plan(
                TripRequest("Ankara", "kars", days=2, travelers=1),
                use_live_data=False,
                enrich_media=False,
            )
            with tempfile.TemporaryDirectory() as tmp_dir:
                saved = service.export_plan(plan, output_dir=Path(tmp_dir))
                self.assertTrue(saved["md"].exists())
                self.assertTrue(saved["html"].exists())
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_preloaded_options_avoids_duplicate_live_fetch(self) -> None:
        calls = {"weather": 0, "hotels": 0}

        def counting_get(url: str, _timeout: float) -> dict:
            if "open-meteo.com" in url:
                calls["weather"] += 1
                return {
                    "current": {"temperature_2m": 15.0, "weather_code": 0, "wind_speed_10m": 5.0},
                    "daily": {"temperature_2m_min": [10.0], "temperature_2m_max": [19.0]},
                }
            if "photon.komoot.io" in url:
                calls["hotels"] += 1
            raise URLError("skip")

        client = LiveTravelDataClient(
            http_get_json=counting_get,
            http_post_json=lambda _u, _f, _t: {},
            serpapi_key="",
        )
        service = TripPlanService(live_client=client)
        bundle = service.get_city_options("Ankara", "kars", days=3, travelers=2, use_live_data=True)
        before_weather = calls["weather"]
        before_hotels = calls["hotels"]

        plan = service.create_trip_plan(
            TripRequest("Ankara", "kars", days=3, travelers=2),
            use_live_data=True,
            enrich_media=False,
            preloaded_options=bundle,
        )
        self.assertEqual(calls["weather"], before_weather)
        self.assertEqual(calls["hotels"], before_hotels)
        self.assertIsNotNone(plan.weather)


class TestCLIAndLauncher(unittest.TestCase):
    @staticmethod
    def _offline_service() -> TripPlanService:
        offline_client = LiveTravelDataClient(
            http_get_json=lambda _u, _t: (_ for _ in ()).throw(URLError("offline")),
            http_post_json=lambda _u, _f, _t: (_ for _ in ()).throw(URLError("offline")),
            serpapi_key="",
        )
        return TripPlanService(live_client=offline_client)

    def test_prompt_float_optional_handles_turkish_and_decimal_formats(self) -> None:
        self.assertEqual(_parse_numeric_input("25.000"), 25000.0)
        self.assertEqual(_parse_numeric_input("25.000,50"), 25000.5)
        self.assertEqual(_parse_numeric_input("250,5"), 250.5)
        self.assertEqual(_parse_numeric_input("250.5"), 250.5)

        inputs = iter(["250.5", ""])
        self.assertEqual(_prompt_float_optional("Ücret", min_val=0.0, input_fn=lambda _p: next(inputs)), 250.5)
        self.assertIsNone(_prompt_float_optional("Ücret", min_val=0.0, input_fn=lambda _p: next(inputs)))

    def test_cli_full_plan_and_list_and_exit_with_mock_input(self) -> None:
        answers = iter([
            "3",          # Şehir listesi
            "1",          # Yeni plan oluştur
            "Ankara",     # Çıkış şehri
            "Kars",       # Hedef şehir
            "3",          # Gün
            "2",          # Kişi
            "2",          # Bütçe seviyesi (Orta)
            "2",          # Sezon (Normal)
            "e",          # Gidiş-dönüş
            "tarih",      # İlgi alanları
            "",           # Maks bütçe yok
            "",           # Maks giriş ücreti yok
            "h",          # Canlı veri kapalı
            "1",          # Ulaşım seçimi
            "1",          # Otel seçimi
            "h",          # Rapor kaydetme hayır
            "0",          # Çıkış
        ])
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_cli(service=self._offline_service(), input_fn=lambda _p: next(answers))

        out = buf.getvalue()
        self.assertIn("DESTEKLENEN ŞEHİRLER VE 81 İL", out)
        self.assertIn("KARS,", out)
        self.assertIn("SEYAHAT PLANI", out)
        self.assertIn("Hızlı Bilet & Otel Linkleri", out)
        self.assertIn("İyi yolculuklar dileriz!", out)

    def test_cli_affordable_cities_flow_with_mock_input(self) -> None:
        answers = iter([
            "2",          # Bütçeme göre şehir bul
            "İstanbul",   # Çıkış
            "25000",      # Maks bütçe
            "3",          # Gün
            "2",          # Kişi
            "1",          # Ekonomik
            "2",          # Normal sezon
            "2",          # Sadece yurt içi
            "h",          # Plan oluşturmaya geçme
            "0",          # Çıkış
        ])
        buf = io.StringIO()
        with redirect_stdout(buf):
            run_cli(service=self._offline_service(), input_fn=lambda _p: next(answers))

        out = buf.getvalue()
        self.assertIn("Bütçenize uygun", out)

    def test_main_parser_flags(self) -> None:
        parser = build_parser()
        web_args = parser.parse_args(["--web", "--port", "8080", "--no-browser"])
        self.assertTrue(web_args.web)
        self.assertFalse(web_args.cli)
        self.assertEqual(web_args.port, 8080)
        self.assertTrue(web_args.no_browser)

        cli_args = parser.parse_args(["--cli"])
        self.assertTrue(cli_args.cli)
        self.assertFalse(cli_args.web)

    def test_main_parser_host_and_port_env(self) -> None:
        with patch.dict(os.environ, {"PORT": "10000", "HOST": "0.0.0.0"}):
            parser = build_parser()
            args = parser.parse_args(["--web", "--no-browser"])
            self.assertEqual(args.port, 10000)
            self.assertEqual(args.host, "0.0.0.0")

            explicit = parser.parse_args(["--web", "--host", "127.0.0.1", "--port", "9090"])
            self.assertEqual(explicit.host, "127.0.0.1")
            self.assertEqual(explicit.port, 9090)

    def test_health_and_stateless_export_endpoints(self) -> None:
        service = self._offline_service()
        server = create_server(host="127.0.0.1", port=0, service=service)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urlopen(f"{base}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(json.loads(resp.read().decode("utf-8")), {"status": "ok"})

            body = json.dumps({
                "departure_city": "İstanbul",
                "destination_id": "kapadokya",
                "days": 3,
                "travelers": 2,
                "budget_tier": "orta",
                "use_live_data": False,
            }).encode("utf-8")

            html_req = Request(
                f"{base}/api/export/html",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(html_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("<!DOCTYPE html>", resp.read().decode("utf-8"))

            md_req = Request(
                f"{base}/api/export/md",
                data=body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(md_req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("GENEL TOPLAM", resp.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_vercel_handler_module_imports_cleanly(self) -> None:
        self.assertTrue(issubclass(vercel_handler, TravelWebRequestHandler))
        self.assertTrue(hasattr(vercel_handler.server, "service"))


if __name__ == "__main__":
    unittest.main()
