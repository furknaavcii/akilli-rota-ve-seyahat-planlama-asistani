"""Ücretsiz ve API anahtarı gerektirmeyen canlı döviz kuru ve hava durumu istemcisi.

Not:
- Uçak bileti ve otel fiyatları için Google Flights/Skyscanner/Booking servisleri
  ücretli veya onaylı API anahtarı gerektirdiğinden yerel JSON veri seti + dinamik
  sezon/kişi katsayısı modeli kullanılır.
- Döviz kurları (open.er-api.com) ve hava durumu (Open-Meteo) ise ücretsiz,
  anahtarsız gerçek REST API'lerden çekilir; internet kesintisinde otomatik olarak
  çevrimdışı yedek (offline fallback) devreye girer.
"""

from __future__ import annotations

import json
from typing import Callable, Optional
from urllib.error import URLError
from urllib.request import Request, urlopen

from src.models import City, WeatherSummary

EXCHANGE_RATE_API_URL = "https://open.er-api.com/v6/latest/TRY"
OPEN_METEO_API_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude={lat}&longitude={lon}"
    "&current=temperature_2m,weather_code,wind_speed_10m"
    "&daily=temperature_2m_max,temperature_2m_min"
    "&timezone=auto&forecast_days=3"
)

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


def _default_http_get_json(url: str, timeout: float = 4.0) -> dict:
    """Standart kütüphane ile güvenli HTTP GET isteği yapıp JSON döndürür."""
    request = Request(
        url,
        headers={"User-Agent": "AkilliSeyahatAsistani/1.0 (Python-urllib)"},
    )
    with urlopen(request, timeout=timeout) as response:
        payload = response.read().decode("utf-8")
        return json.loads(payload)


class LiveTravelDataClient:
    """Canlı döviz kuru ve hava durumu servislerine çevrimdışı yedekli erişim sağlar."""

    def __init__(
        self,
        http_get_json: Optional[Callable[[str, float], dict]] = None,
    ) -> None:
        self._http_get_json = http_get_json or _default_http_get_json

    @staticmethod
    def describe_weather_code(code: int) -> str:
        """Open-Meteo WMO hava kodunu Türkçe açıklamaya çevirir."""
        return WMO_WEATHER_TR.get(code, "Değişken Hava")

    def fetch_exchange_rates(
        self,
        fallback_rates_try: dict[str, float],
        timeout: float = 4.0,
    ) -> tuple[dict[str, float], bool]:
        """Güncel döviz kurlarını çeker; erişilemezse yedek kurları döndürür.

        Dönüş değeri:
            (kurlar_sozlugu, canli_mi) -> `kurlar_sozlugu["EUR"]` 1 EUR'nun TL karşılığıdır.
        """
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
            )
        except (URLError, TimeoutError, ValueError, KeyError, TypeError, OSError):
            return None
