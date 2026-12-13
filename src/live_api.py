"""Canlı seyahat verisi istemcisi (Döviz Kuru, Hava Durumu, Gerçek Oteller ve Uçuşlar).

Veri Katmanları (tümü otomatik çevrimdışı yedekli / offline fallback):
1. Canlı Döviz Kuru (open.er-api.com)              — Ücretsiz, anahtarsız
2. Canlı Hava Durumu (Open-Meteo API)              — Ücretsiz, anahtarsız
3. Canlı Gerçek Otel & Mekan İsimleri (OSM Overpass) — Ücretsiz, anahtarsız
4. Opsiyonel Google Flights & Google Hotels (SerpApi) — `.env` içinde SERPAPI_KEY varsa
   doğrudan Google üzerinden gerçek zamanlı uçuş (AJet, Pegasus, THY vb.) ve otel fiyatları çeker.
"""

from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, timedelta
from pathlib import Path
from typing import Callable, Optional
from urllib.error import URLError
from urllib.parse import quote, quote_plus, urlencode
from urllib.request import Request, urlopen

from src.data_loader import normalize_text
from src.models import (
    Attraction,
    BudgetTier,
    City,
    Hotel,
    TransportEstimate,
    TransportMode,
    WeatherSummary,
)
from src.transport import get_iata_code, haversine_km

EXCHANGE_RATE_API_URL = "https://open.er-api.com/v6/latest/TRY"
OPEN_METEO_API_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}"
    "&current=temperature_2m,weather_code,wind_speed_10m"
    "&daily=temperature_2m_max,temperature_2m_min"
    "&timezone=auto&forecast_days=3"
)
OVERPASS_API_URLS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_API_URL = OVERPASS_API_URLS[0]
PHOTON_API_URL = "https://photon.komoot.io/api/"
NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
WIKIPEDIA_SUMMARY_URL = "https://tr.wikipedia.org/api/rest_v1/page/summary/{title}"
WIKIPEDIA_SEARCH_URL = (
    "https://tr.wikipedia.org/w/api.php"
    "?action=query&format=json&prop=pageimages&piprop=thumbnail&pithumbsize=640"
    "&generator=search&gsrlimit=3&gsrsearch={query}"
)
COMMONS_IMAGE_SEARCH_URL = (
    "https://commons.wikimedia.org/w/api.php"
    "?action=query&format=json&generator=search&gsrnamespace=6&gsrlimit=4"
    "&prop=imageinfo&iiprop=url|mime&iiurlwidth=640&gsrsearch={query}"
)
CATEGORY_PHOTO_KEYWORDS: dict[str, str] = {
    "tarih": "tarihi kale cami",
    "kultur": "müze tarihi çarşı",
    "doga": "doğa manzara park",
    "deniz": "sahil plaj deniz",
    "gastronomi": "yemek restoran kahve",
    "alisveris": "çarşı sokak",
}
SERPAPI_SEARCH_URL = "https://serpapi.com/search.json"

DEFAULT_ENV_PATH = Path(__file__).resolve().parent.parent / ".env"

WMO_WEATHER_TR: dict[int, str] = {
    0: "Açık ve Güneşli",
    1: "Az Bulutlu",
    2: "Parçalı Bulutlu",
    3: "Çok Bulutlu",
    45: "Sisli",
    48: "Kırağılı Sis",
    51: "Hafif Çiseleyen Yağmur",
    53: "Çiseleyen Yağmur",
    55: "Yoğun Çiseleyen Yağmur",
    61: "Hafif Yağmurlu",
    63: "Yağmurlu",
    65: "Şiddetli Yağmurlu",
    71: "Hafif Kar Yağışlı",
    73: "Kar Yağışlı",
    75: "Yoğun Kar Yağışlı",
    80: "Hafif Sağanak Yağışlı",
    81: "Sağanak Yağışlı",
    82: "Kuvvetli Sağanak",
    95: "Gök Gürültülü Fırtına",
    96: "Dolu İhtimalli Fırtına",
    99: "Şiddetli Fırtına",
}


def load_env_key(key_name: str, env_path: Path = DEFAULT_ENV_PATH) -> Optional[str]:
    """Önce ortam değişkeninden, yoksa yerel `.env` dosyasından API anahtarını okur."""
    value = os.environ.get(key_name, "").strip()
    if value:
        return value
    if not env_path.exists():
        return None
    try:
        for raw_line in env_path.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key_name:
                cleaned = v.strip().strip('"').strip("'")
                return cleaned or None
    except OSError:
        return None
    return None


def _default_http_get_json(url: str, timeout: float = 5.0) -> dict:
    """Standart kütüphane ile güvenli HTTP GET isteği yapıp JSON döndürür."""
    request = Request(
        url,
        headers={"User-Agent": "AkilliSeyahatAsistani/1.0 (Python-urllib)"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
        return json.loads(payload)


def _default_http_post_json(url: str, form_data: dict[str, str], timeout: float = 8.0) -> dict:
    """Standart kütüphane ile güvenli HTTP POST isteği yapıp JSON döndürür."""
    encoded = urlencode(form_data).encode("utf-8")
    request = Request(
        url,
        data=encoded,
        headers={
            "User-Agent": "AkilliSeyahatAsistani/1.0 (Python-urllib)",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
        return json.loads(payload)


class LiveTravelDataClient:
    """Canlı döviz kuru, hava durumu, gerçek otel ve Google Flights/Hotels erişimi sağlar."""

    def __init__(
        self,
        http_get_json: Optional[Callable[[str, float], dict]] = None,
        http_post_json: Optional[Callable[[str, dict[str, str], float], dict]] = None,
        serpapi_key: Optional[str] = None,
    ) -> None:
        self._http_get_json = http_get_json or _default_http_get_json
        self._http_post_json = http_post_json or _default_http_post_json
        self._serpapi_key = (
            serpapi_key if serpapi_key is not None else load_env_key("SERPAPI_KEY")
        )

    @property
    def has_google_api_key(self) -> bool:
        """SerpApi Google Flights / Hotels anahtarının tanımlı olup olmadığını döndürür."""
        return bool(self._serpapi_key)

    @staticmethod
    def describe_weather_code(code: int) -> str:
        """Open-Meteo WMO hava kodunu Türkçe açıklamaya çevirir."""
        return WMO_WEATHER_TR.get(code, "Değişken Hava")

    @staticmethod
    def build_clothing_advice(temp_c: float, weather_code: int) -> str:
        """Sıcaklık ve hava koduna göre pratik kıyafet/valiz önerisi üretir."""
        parts: list[str] = []
        if temp_c <= 5:
            parts.append("Hava soğuk; kalın mont, bere, eldiven ve termal katman almanız önerilir.")
        elif temp_c <= 14:
            parts.append("Hava serin; ceket/trençkot ve katmanlı giyim idealdir.")
        elif temp_c <= 24:
            parts.append("Ilıman ve gezmeye çok uygun hava; ince bir hırka akşam için yeterli olur.")
        else:
            parts.append("Hava sıcak; ince pamuklu kıyafetler, şapka ve güneş kremi unutmayın.")

        if weather_code in {51, 53, 55, 61, 63, 65, 80, 81, 82, 95, 96, 99}:
            parts.append("Yağış ihtimaline karşı şemsiye veya yağmurluk bulundurun.")
        elif weather_code in {71, 73, 75}:
            parts.append("Kar yağışı bekleniyor; su geçirmez ve kaymaz tabanlı bot tercih edin.")
        return " ".join(parts)

    def _search_commons_image(self, query: str, timeout: float = 3.5) -> str:
        """Wikimedia Commons üzerinden gerçek JPEG/PNG fotoğraf URL'si arar."""
        try:
            url = COMMONS_IMAGE_SEARCH_URL.format(query=quote_plus(query))
            data = self._http_get_json(url, timeout)
            pages = (data.get("query") or {}).get("pages") or {}
            for page in pages.values():
                infos = page.get("imageinfo") or []
                if not infos:
                    continue
                info = infos[0]
                mime = str(info.get("mime", "")).lower()
                if mime not in {"image/jpeg", "image/png", "image/webp"}:
                    continue
                thumb = info.get("thumburl") or info.get("url")
                if isinstance(thumb, str) and thumb.startswith("http"):
                    return thumb
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            pass
        return ""

    def fetch_wikipedia_image(
        self,
        query: str,
        timeout: float = 3.5,
        city_context: str = "",
        category: str = "",
    ) -> str:
        """4 aşamalı (Wikipedia özet → Wikipedia arama → Commons → Şehir+kategori) fotoğraf çözücü."""
        cleaned = query.split("(")[0].split("&")[0].strip()
        if not cleaned:
            return ""

        # "Galata Kulesi ve İstiklal Caddesi" gibi birleşik adlarda ilk bölümü de dene
        candidates = [cleaned]
        if " ve " in cleaned:
            candidates.append(cleaned.split(" ve ")[0].strip())

        # 1. Doğrudan Türkçe Wikipedia sayfa özeti
        for cand in candidates:
            title_encoded = quote(cand.replace(" ", "_"), safe="")
            try:
                data = self._http_get_json(WIKIPEDIA_SUMMARY_URL.format(title=title_encoded), timeout)
                thumb = (data.get("thumbnail") or {}).get("source")
                if isinstance(thumb, str) and thumb.startswith("http"):
                    return thumb
            except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
                pass

        # 2. Türkçe Wikipedia arama (şehir bağlamıyla birlikte)
        search_queries = []
        city_short = city_context.split("(")[0].strip()
        if city_short and city_short.lower() not in cleaned.lower():
            search_queries.append(f"{candidates[0]} {city_short}")
        search_queries.append(candidates[-1])

        for sq in search_queries:
            try:
                search_url = WIKIPEDIA_SEARCH_URL.format(query=quote_plus(sq))
                data = self._http_get_json(search_url, timeout)
                pages = (data.get("query") or {}).get("pages") or {}
                for page in pages.values():
                    thumb = (page.get("thumbnail") or {}).get("source")
                    if isinstance(thumb, str) and thumb.startswith("http"):
                        return thumb
            except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
                pass

        # 3. Wikimedia Commons gerçek fotoğraf araması
        commons_query = f"{candidates[-1]} {city_short}".strip() if city_short else candidates[-1]
        img = self._search_commons_image(commons_query, timeout=timeout)
        if img:
            return img

        # 4. Küçük/genel yerel mekanlar için şehir + kategori bazlı gerçek Commons fotoğrafı
        if city_short and category:
            cat_kw = CATEGORY_PHOTO_KEYWORDS.get(category, "turizm")
            img = self._search_commons_image(f"{city_short} {cat_kw}", timeout=timeout)
            if img:
                return img

        return ""

    def enrich_city_media(
        self,
        city: City,
        max_attraction_photos: int = 20,
        timeout: float = 3.5,
    ) -> City:
        """Şehir ve tüm gezilecek mekanlara paralel olarak canlı fotoğraflar ekler."""
        city_short = city.name.split("(")[0].strip()

        def _resolve_city() -> str:
            return city.image_url or self.fetch_wikipedia_image(city_short, timeout=timeout)

        def _resolve_attr(idx_attr: tuple[int, Attraction]) -> Attraction:
            idx, attr = idx_attr
            if attr.image_url or idx >= max_attraction_photos:
                return attr
            img = self.fetch_wikipedia_image(
                attr.name,
                timeout=timeout,
                city_context=city_short,
                category=attr.category,
            )
            return replace(attr, image_url=img) if img else attr

        with ThreadPoolExecutor(max_workers=6) as pool:
            city_future = pool.submit(_resolve_city)
            attr_results = list(pool.map(_resolve_attr, enumerate(city.attractions)))
            city_img = city_future.result()

        # Herhangi bir mekan hâlâ boş kaldıysa (çevrimiçi şehir fotoğrafı varsa) şehir fotoğrafıyla tamamla
        final_attrs = [
            replace(a, image_url=city_img) if (not a.image_url and city_img) else a
            for a in attr_results
        ]
        return replace(city, image_url=city_img, attractions=tuple(final_attrs))

    @staticmethod
    def build_google_flights_url(
        departure_city: str,
        destination_city: str,
        days: int = 3,
    ) -> str:
        """Seçilen hat için doğrudan Google Flights arama bağlantısı oluşturur."""
        query = quote_plus(f"Flights from {departure_city} to {destination_city}")
        return f"https://www.google.com/travel/flights?q={query}&curr=TRY&hl=tr"

    @staticmethod
    def build_google_hotels_url(destination_city: str) -> str:
        """Seçilen şehir için doğrudan Google Hotels arama bağlantısı oluşturur."""
        query = quote_plus(f"{destination_city} otelleri")
        return f"https://www.google.com/travel/hotels?q={query}&curr=TRY&hl=tr"

    @staticmethod
    def build_obilet_bus_url(departure_city: str, destination_city: str) -> str:
        """Yurt içi iki şehir için doğrudan Obilet sefer arama bağlantısı oluşturur."""
        dep_slug = normalize_text(departure_city.split("(")[0]).replace(" ", "-")
        dest_slug = normalize_text(destination_city.split("(")[0]).replace(" ", "-")
        return f"https://www.obilet.com/otobus-bileti/{dep_slug}-{dest_slug}"

    def fetch_exchange_rates(
        self,
        fallback_rates_try: dict[str, float],
        timeout: float = 4.0,
    ) -> tuple[dict[str, float], bool]:
        """Güncel döviz kurlarını çeker; erişilemezse yedek kurları döndürür."""
        merged = dict(fallback_rates_try)
        merged["TRY"] = 1.0

        try:
            data = self._http_get_json(EXCHANGE_RATE_API_URL, timeout)
            raw_rates = data.get("rates", {})
            if not isinstance(raw_rates, dict) or not raw_rates:
                return merged, False

            updated = False
            for currency in list(merged.keys()):
                if currency == "TRY":
                    continue
                rate_per_try = raw_rates.get(currency)
                if isinstance(rate_per_try, (int, float)) and rate_per_try > 0:
                    merged[currency] = round(1.0 / float(rate_per_try), 4)
                    updated = True

            return merged, updated
        except (URLError, TimeoutError, ValueError, KeyError, OSError):
            return merged, False

    def fetch_city_weather(
        self,
        city: City,
        timeout: float = 4.0,
    ) -> Optional[WeatherSummary]:
        """Seçilen şehrin Open-Meteo üzerinden canlı hava durumunu döndürür."""
        lat, lon = city.center_coords
        if lat == 0.0 and lon == 0.0:
            return None

        url = OPEN_METEO_API_URL.format(lat=lat, lon=lon)
        try:
            data = self._http_get_json(url, timeout)
            current = data["current"]
            daily = data.get("daily", {})

            temp_c = float(current["temperature_2m"])
            weather_code = int(current["weather_code"])
            wind_kmh = float(current["wind_speed_10m"])

            mins = daily.get("temperature_2m_min") or [temp_c]
            maxs = daily.get("temperature_2m_max") or [temp_c]

            return WeatherSummary(
                city_name=city.name,
                temperature_c=round(temp_c, 1),
                condition_tr=self.describe_weather_code(weather_code),
                wind_kmh=round(wind_kmh, 1),
                min_temp_c=round(float(min(mins)), 1),
                max_temp_c=round(float(max(maxs)), 1),
                clothing_advice=self.build_clothing_advice(temp_c, weather_code),
            )
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return None

    def fetch_live_hotels(
        self,
        city: City,
        days: int = 3,
        travelers: int = 2,
        limit: int = 12,
        timeout: float = 7.0,
    ) -> tuple[list[Hotel], str]:
        """Seçilen şehir için canlı GERÇEK otelleri getirir.

        Öncelik sırası:
        1. SERPAPI_KEY varsa -> Google Hotels (gerçek zamanlı isim + canlı fiyat + puan + fotoğraf)
        2. Anahtar yoksa     -> Photon (Komoot OSM) API — çok hızlı gerçek otel araması
        3. Yedek 1           -> OpenStreetMap Nominatim API — il geneli gerçek otel araması
        4. Yedek 2           -> Overpass API (20 km yarıçap)
        5. Çevrimdışıysa     -> Yerel gerçek katalog / bütçe profili (`city.hotels`)

        Dönüş: (oteller_listesi, kaynak_etiketi)
        """
        if self._serpapi_key:
            google_hotels = self._fetch_google_hotels(
                city=city, days=days, travelers=travelers, limit=limit, timeout=timeout
            )
            if google_hotels:
                return google_hotels, "Google Hotels (Canlı)"

        photon_hotels = self._fetch_photon_hotels(city=city, limit=limit, timeout=timeout)
        if photon_hotels:
            return photon_hotels, "OpenStreetMap / Photon (Canlı Gerçek Oteller)"

        nominatim_hotels = self._fetch_nominatim_hotels(city=city, limit=limit, timeout=timeout)
        if nominatim_hotels:
            return nominatim_hotels, "OpenStreetMap / Nominatim (Canlı Gerçek Oteller)"

        osm_hotels = self._fetch_osm_hotels(city=city, limit=limit, timeout=timeout)
        if osm_hotels:
            return osm_hotels, "OpenStreetMap / Overpass (Canlı Gerçek Oteller)"

        fallback_source = (
            city.hotels[0].source if city.hotels and city.hotels[0].source != "yerel" else "Yerel Gerçek Katalog"
        )
        return list(city.hotels), fallback_source

    def _classify_live_hotel(
        self,
        city: City,
        name: str,
        district: str,
        source: str,
        index: int,
        stars: int = 0,
        tourism_type: str = "hotel",
    ) -> Hotel:
        """Gerçek API'den gelen otel adını şehir referans fiyatlarına göre sınıflandırır."""
        tier_ref: dict[BudgetTier, float] = {h.tier: h.nightly_price_try for h in city.hotels}
        ekonomik_ref = tier_ref.get(BudgetTier.EKONOMIK, 1600.0)
        orta_ref = tier_ref.get(BudgetTier.ORTA, 3400.0)
        luks_ref = tier_ref.get(BudgetTier.LUKS, 7500.0)

        lower_name = name.lower()
        if stars >= 5 or any(
            k in lower_name
            for k in ("grand", "resort", "palace", "hilton", "marriott", "radisson", "sheraton", "rixos", "swiss", "ramada", "thermal", "termal", "deluxe", "spa", "luxury", "four seasons")
        ):
            tier = BudgetTier.LUKS
            price = luks_ref
            rating = 4.7
        elif tourism_type in {"guest_house", "hostel", "motel"} or any(
            k in lower_name for k in ("pansiyon", "hostel", "apart", "motel", "konukevi", "öğretmenevi", "ogretmenevi")
        ):
            tier = BudgetTier.EKONOMIK
            price = ekonomik_ref
            rating = 4.2
        else:
            tier = BudgetTier.ORTA
            price = orta_ref
            rating = 4.5

        variance = ((index % 3) - 1) * 150
        price = max(900.0, float(round((price + variance) / 50) * 50))
        amenities = ["Wi-Fi"]
        if stars:
            amenities.append(f"{stars} Yıldız")
        if tier != BudgetTier.EKONOMIK:
            amenities.append("Kahvaltı Seçeneği")

        return Hotel(
            name=name,
            tier=tier,
            nightly_price_try=price,
            rating=rating,
            district=district or city.name.split(" (")[0],
            breakfast_included=(tier != BudgetTier.EKONOMIK),
            amenities=tuple(amenities),
            source=source,
        )

    def _fetch_photon_hotels(
        self,
        city: City,
        limit: int = 12,
        timeout: float = 5.0,
    ) -> list[Hotel]:
        """Photon (Komoot OSM) API üzerinden hızlı şekilde şehirdeki gerçek otelleri çeker."""
        lat, lon = city.center_coords
        city_short = city.name.split("(")[0].strip()
        seen: set[str] = set()
        hotels: list[Hotel] = []

        queries = [f"otel {city_short}", f"hotel {city_short}"] if city.is_domestic else [f"hotel {city_short}"]
        for q in queries:
            params = urlencode({"q": q, "lat": f"{lat:.4f}", "lon": f"{lon:.4f}", "limit": str(limit * 2)})
            try:
                data = self._http_get_json(f"{PHOTON_API_URL}?{params}", timeout)
            except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
                continue

            for feat in data.get("features") or []:
                props = feat.get("properties") or {}
                osm_val = str(props.get("osm_value", "")).lower()
                if osm_val not in {"hotel", "guest_house", "motel", "hostel", "resort", "chalet"}:
                    continue
                name = str(props.get("name", "")).strip()
                if not name or name.lower() in seen:
                    continue
                # Şehir koordinatına makul mesafede (en fazla 45 km — ör. Bartın-Amasra 17 km) olsun
                coords = (feat.get("geometry") or {}).get("coordinates") or []
                if len(coords) == 2 and (lat != 0.0 or lon != 0.0):
                    dist = haversine_km(lat, lon, float(coords[1]), float(coords[0]))
                    if dist > 45.0:
                        continue
                seen.add(name.lower())
                district = str(props.get("district") or props.get("city") or props.get("street") or city_short)
                hotels.append(
                    self._classify_live_hotel(
                        city=city,
                        name=name,
                        district=district,
                        source="OpenStreetMap / Photon (Canlı)",
                        index=len(hotels),
                        tourism_type=osm_val,
                    )
                )
                if len(hotels) >= limit:
                    break
            if len(hotels) >= limit:
                break

        return sorted(hotels, key=lambda h: h.nightly_price_try)

    def _fetch_nominatim_hotels(
        self,
        city: City,
        limit: int = 12,
        timeout: float = 5.0,
    ) -> list[Hotel]:
        """OpenStreetMap Nominatim API ile il genelindeki gerçek otelleri çeker."""
        city_short = city.name.split("(")[0].strip()
        lat, lon = city.center_coords
        q = f"otel {city_short} {city.country}" if city.is_domestic else f"hotel {city_short} {city.country}"
        params = urlencode({"q": q, "format": "json", "limit": str(limit * 2), "addressdetails": "1"})
        try:
            data = self._http_get_json(f"{NOMINATIM_SEARCH_URL}?{params}", timeout)
            if not isinstance(data, list):
                return []
            seen: set[str] = set()
            hotels: list[Hotel] = []
            for item in data:
                if item.get("class") != "tourism" and item.get("type") not in {"hotel", "guest_house", "motel", "hostel"}:
                    continue
                raw_name = str(item.get("name") or "").strip()
                if not raw_name:
                    raw_name = str(item.get("display_name", "")).split(",")[0].strip()
                if not raw_name or raw_name.lower() in seen:
                    continue
                if lat != 0.0 or lon != 0.0:
                    dist = haversine_km(lat, lon, float(item.get("lat", lat)), float(item.get("lon", lon)))
                    if dist > 50.0:
                        continue
                seen.add(raw_name.lower())
                addr = item.get("address") or {}
                district = str(addr.get("town") or addr.get("suburb") or addr.get("city_district") or addr.get("road") or city_short)
                hotels.append(
                    self._classify_live_hotel(
                        city=city,
                        name=raw_name,
                        district=district,
                        source="OpenStreetMap / Nominatim (Canlı)",
                        index=len(hotels),
                        tourism_type=str(item.get("type", "hotel")),
                    )
                )
                if len(hotels) >= limit:
                    break
            return sorted(hotels, key=lambda h: h.nightly_price_try)
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return []

    def _fetch_google_hotels(
        self,
        city: City,
        days: int,
        travelers: int,
        limit: int,
        timeout: float,
    ) -> list[Hotel]:
        check_in = date.today() + timedelta(days=14)
        check_out = check_in + timedelta(days=max(1, days - 1))
        params = urlencode(
            {
                "engine": "google_hotels",
                "q": f"{city.name} {city.country} otelleri",
                "check_in_date": check_in.isoformat(),
                "check_out_date": check_out.isoformat(),
                "adults": str(max(1, travelers)),
                "currency": "TRY",
                "hl": "tr",
                "gl": "tr",
                "api_key": self._serpapi_key or "",
            }
        )
        try:
            data = self._http_get_json(f"{SERPAPI_SEARCH_URL}?{params}", timeout)
            properties = data.get("properties", [])
            if not isinstance(properties, list):
                return []

            parsed: list[Hotel] = []
            for item in properties:
                name = str(item.get("name", "")).strip()
                rate_obj = item.get("rate_per_night") or {}
                price = rate_obj.get("extracted_lowest")
                if not name or not isinstance(price, (int, float)) or price <= 0:
                    continue

                price_f = float(price)
                if price_f < 2500:
                    tier = BudgetTier.EKONOMIK
                elif price_f < 6500:
                    tier = BudgetTier.ORTA
                else:
                    tier = BudgetTier.LUKS

                rating = float(item.get("overall_rating") or 4.3)
                amenities_raw = item.get("amenities") or []
                amenities = tuple(str(a) for a in amenities_raw[:4])
                breakfast = any("kahvalt" in a.lower() or "breakfast" in a.lower() for a in amenities)
                district = str(item.get("neighborhood") or city.name)
                images = item.get("images") or []
                image_url = ""
                if images and isinstance(images[0], dict):
                    image_url = str(images[0].get("thumbnail") or images[0].get("original_image") or "")

                parsed.append(
                    Hotel(
                        name=name,
                        tier=tier,
                        nightly_price_try=round(price_f, 2),
                        rating=round(rating, 1),
                        district=district,
                        breakfast_included=breakfast,
                        amenities=amenities or ("Wi-Fi",),
                        source="Google Hotels (Canlı)",
                        image_url=image_url,
                    )
                )
                if len(parsed) >= limit:
                    break
            return sorted(parsed, key=lambda h: h.nightly_price_try)
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return []

    def _query_overpass(self, query: str, timeout: float) -> Optional[dict]:
        """Ana ve yedek Overpass sunucularını sırayla dener."""
        for endpoint in OVERPASS_API_URLS:
            try:
                data = self._http_post_json(endpoint, {"data": query}, timeout)
                if isinstance(data, dict) and data.get("elements"):
                    return data
            except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
                continue
        return None

    def _fetch_osm_hotels(
        self,
        city: City,
        limit: int = 12,
        timeout: float = 7.0,
    ) -> list[Hotel]:
        """OpenStreetMap Overpass API üzerinden şehirdeki gerçek otel isimlerini çeker."""
        lat, lon = city.center_coords
        if lat == 0.0 and lon == 0.0:
            return []

        query = (
            f"[out:json][timeout:6];"
            f"(nwr['tourism'~'hotel|guest_house']['name'](around:20000,{lat},{lon}););"
            f"out center {limit * 3};"
        )
        data = self._query_overpass(query, timeout)
        if not data:
            return []
        try:
            elements = data.get("elements", [])
            if not isinstance(elements, list) or not elements:
                return []

            # Şehir referans fiyatlarını baz alarak yıldız/sınıfa göre gecelik tahmini fiyatlandır
            tier_ref: dict[BudgetTier, float] = {
                h.tier: h.nightly_price_try for h in city.hotels
            }
            ekonomik_ref = tier_ref.get(BudgetTier.EKONOMIK, 1600.0)
            orta_ref = tier_ref.get(BudgetTier.ORTA, 3400.0)
            luks_ref = tier_ref.get(BudgetTier.LUKS, 7500.0)

            seen_names: set[str] = set()
            hotels: list[Hotel] = []

            for elem in elements:
                tags = elem.get("tags") or {}
                name = str(tags.get("name", "")).strip()
                if not name or name.lower() in seen_names:
                    continue
                seen_names.add(name.lower())

                tourism_type = str(tags.get("tourism", "hotel"))
                stars_raw = str(tags.get("stars", "")).strip()
                stars = int(stars_raw[0]) if stars_raw and stars_raw[0].isdigit() else 0

                lower_name = name.lower()
                if stars >= 5 or any(k in lower_name for k in ("grand", "resort", "palace", "hilton", "marriott", "radisson", "sheraton", "deluxe", "spa", "luxury")):
                    tier = BudgetTier.LUKS
                    price = luks_ref
                    rating = 4.8
                elif stars == 4 or (tourism_type == "hotel" and not any(k in lower_name for k in ("pansiyon", "hostel", "motel", "apart"))):
                    tier = BudgetTier.ORTA
                    price = orta_ref
                    rating = 4.5
                else:
                    tier = BudgetTier.EKONOMIK
                    price = ekonomik_ref
                    rating = 4.2

                # Küçük doğal fiyat farklılaşması (aynı kategorideki oteller birebir aynı görünmesin)
                variance = ((len(hotels) % 3) - 1) * 150
                price = max(800.0, float(round((price + variance) / 50) * 50))

                district = (
                    tags.get("addr:suburb")
                    or tags.get("addr:district")
                    or tags.get("addr:street")
                    or city.name.split(" (")[0]
                )
                amenities: list[str] = ["Wi-Fi"]
                if stars:
                    amenities.append(f"{stars} Yıldız")
                if tags.get("internet_access") == "wlan":
                    amenities.append("Ücretsiz Wi-Fi")
                if tourism_type == "guest_house":
                    amenities.append("Butik / Pansiyon")
                if tier != BudgetTier.EKONOMIK:
                    amenities.append("Kahvaltı Seçeneği")

                hotels.append(
                    Hotel(
                        name=name,
                        tier=tier,
                        nightly_price_try=price,
                        rating=rating,
                        district=str(district),
                        breakfast_included=(tier != BudgetTier.EKONOMIK),
                        amenities=tuple(amenities),
                        source="OpenStreetMap (Canlı)",
                    )
                )
                if len(hotels) >= limit:
                    break

            return sorted(hotels, key=lambda h: h.nightly_price_try)
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return []

    def fetch_live_flights(
        self,
        departure_city: str,
        city: City,
        days: int = 3,
        travelers: int = 1,
        round_trip: bool = True,
        timeout: float = 8.0,
    ) -> list[TransportEstimate]:
        """SERPAPI_KEY tanımlıysa Google Flights üzerinden gerçek zamanlı uçuşları çeker."""
        if not self._serpapi_key:
            return []

        dep_iata = get_iata_code(departure_city)
        dest_iata = get_iata_code(city.id)
        if not dep_iata or not dest_iata or dep_iata == dest_iata:
            return []

        outbound = date.today() + timedelta(days=14)
        params_dict = {
            "engine": "google_flights",
            "departure_id": dep_iata,
            "arrival_id": dest_iata,
            "outbound_date": outbound.isoformat(),
            "type": "1" if round_trip else "2",
            "adults": str(max(1, travelers)),
            "currency": "TRY",
            "hl": "tr",
            "gl": "tr",
            "api_key": self._serpapi_key,
        }
        if round_trip:
            params_dict["return_date"] = (outbound + timedelta(days=max(1, days - 1))).isoformat()

        try:
            data = self._http_get_json(f"{SERPAPI_SEARCH_URL}?{urlencode(params_dict)}", timeout)
            raw_flights = list(data.get("best_flights") or []) + list(data.get("other_flights") or [])
            if not raw_flights:
                return []

            results: list[TransportEstimate] = []
            dest_lat, dest_lon = city.center_coords
            # Mesafe tahmini (yaklaşık)
            approx_km = max(300, int(round(haversine_km(39.9, 32.8, dest_lat, dest_lon))))

            for item in raw_flights[:6]:
                price = item.get("price")
                legs = item.get("flights") or []
                if not isinstance(price, (int, float)) or price <= 0 or not legs:
                    continue

                first_leg = legs[0]
                last_leg = legs[-1]
                airline = str(first_leg.get("airline") or "Havayolu")
                dep_time = str((first_leg.get("departure_airport") or {}).get("time", ""))[-5:]
                arr_time = str((last_leg.get("arrival_airport") or {}).get("time", ""))[-5:]
                total_min = int(item.get("total_duration") or first_leg.get("duration") or 90)
                stops = max(0, len(legs) - 1)
                stop_text = "Direkt" if stops == 0 else f"{stops} Aktarma"

                total_cost = round(float(price) * travelers, 2)
                per_person = round(float(price), 2)

                results.append(
                    TransportEstimate(
                        departure_city=departure_city,
                        destination_name=city.name,
                        mode=TransportMode.UCAK,
                        provider=airline,
                        one_way_duration_hours=round(total_min / 60.0, 2),
                        distance_km=approx_km,
                        round_trip=round_trip,
                        travelers=travelers,
                        season_multiplier=1.0,
                        per_person_cost_try=per_person,
                        total_cost_try=total_cost,
                        source="Google Flights (Canlı)",
                        details=f"{dep_iata} → {dest_iata} • {stop_text} ({dep_time}-{arr_time})",
                    )
                )

            return sorted(results, key=lambda e: e.total_cost_try)
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return []

    def fetch_live_attractions(
        self,
        city: City,
        limit: int = 5,
        timeout: float = 7.0,
    ) -> list[Attraction]:
        """OpenStreetMap Overpass API üzerinden yalnızca Wikipedia/Wikidata onaylı simge yapıları ekler."""
        lat, lon = city.center_coords
        if lat == 0.0 and lon == 0.0:
            return list(city.attractions)

        query = (
            f"[out:json][timeout:6];"
            f"(nwr['tourism'~'museum|attraction']['wikipedia'](around:8000,{lat},{lon});"
            f"nwr['historic'~'castle|monument|ruins']['wikipedia'](around:8000,{lat},{lon}););"
            f"out center {limit * 2};"
        )
        data = self._query_overpass(query, timeout)
        if not data:
            return list(city.attractions)
        try:
            elements = data.get("elements", [])
            if not isinstance(elements, list) or not elements:
                return list(city.attractions)

            existing_names = {normalize_text(a.name) for a in city.attractions}
            merged = list(city.attractions)

            for elem in elements:
                tags = elem.get("tags") or {}
                name = str(tags.get("name", "")).strip()
                norm_name = normalize_text(name)
                if not name or norm_name in existing_names:
                    continue
                if any(norm_name in ex or ex in norm_name for ex in existing_names):
                    continue
                existing_names.add(norm_name)

                center = elem.get("center") or elem
                e_lat = float(center.get("lat") or lat)
                e_lon = float(center.get("lon") or lon)
                is_museum = tags.get("tourism") == "museum"
                category = "tarih" if "historic" in tags else "kultur"
                desc = (
                    f"{city.name.split(' (')[0]} bölgesinde Wikipedia kayıtlı tarihi ve kültürel müze."
                    if is_museum
                    else f"{city.name.split(' (')[0]} bölgesinde Wikipedia kayıtlı tarihi simge yapı."
                )

                merged.append(
                    Attraction(
                        name=name,
                        category=category,
                        entry_fee_try=100.0 if is_museum else 0.0,
                        duration_hours=1.5,
                        rating=4.6,
                        district=city.name.split(" (")[0],
                        lat=round(e_lat, 4),
                        lon=round(e_lon, 4),
                        description=desc,
                    )
                )
                if len(merged) >= len(city.attractions) + limit:
                    break
            return merged
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return list(city.attractions)
