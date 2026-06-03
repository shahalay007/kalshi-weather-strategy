from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time
from math import inf
from typing import Dict, Iterable, List, Tuple
from zoneinfo import ZoneInfo

import requests

from .models import ForecastDistribution


@dataclass(frozen=True, slots=True)
class City:
    canonical: str
    lat: float
    lon: float
    tz: str


CITY_ALIASES = {
    "new york": "new_york",
    "new york city": "new_york",
    "nyc": "new_york",
    "chicago": "chicago",
    "seattle": "seattle",
    "atlanta": "atlanta",
    "dallas": "dallas",
    "miami": "miami",
    "denver": "denver",
    "austin": "austin",
    "houston": "houston",
    "los angeles": "los_angeles",
    "philadelphia": "philadelphia",
    "san antonio": "san_antonio",
}

CITIES: Dict[str, City] = {
    "new_york": City("new_york", 40.7829, -73.9654, "America/New_York"),
    "chicago": City("chicago", 41.8781, -87.6298, "America/Chicago"),
    "seattle": City("seattle", 47.6062, -122.3321, "America/Los_Angeles"),
    "atlanta": City("atlanta", 33.7490, -84.3880, "America/New_York"),
    "dallas": City("dallas", 32.7767, -96.7970, "America/Chicago"),
    "miami": City("miami", 25.7617, -80.1918, "America/New_York"),
    "denver": City("denver", 39.7392, -104.9903, "America/Denver"),
    "austin": City("austin", 30.2672, -97.7431, "America/Chicago"),
    "houston": City("houston", 29.7604, -95.3698, "America/Chicago"),
    "los_angeles": City("los_angeles", 34.0522, -118.2437, "America/Los_Angeles"),
    "philadelphia": City("philadelphia", 39.9526, -75.1652, "America/New_York"),
    "san_antonio": City("san_antonio", 29.4241, -98.4936, "America/Chicago"),
}


class NOAAError(RuntimeError):
    pass


class NOAAClient:
    def __init__(self, user_agent: str, timeout_seconds: int = 20):
        self.timeout_seconds = timeout_seconds
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept": "application/geo+json",
            }
        )
        self._hourly_url_cache: Dict[Tuple[float, float], str] = {}

    @staticmethod
    def normalize_city(city_text: str) -> str | None:
        text = city_text.strip().lower()
        for alias, canonical in CITY_ALIASES.items():
            if alias in text:
                return canonical
        return None

    @staticmethod
    def horizon_to_sigma(hours_ahead: float) -> float:
        if hours_ahead <= 12:
            return 1.0
        if hours_ahead <= 24:
            return 1.5
        if hours_ahead <= 36:
            return 2.0
        if hours_ahead <= 48:
            return 2.5
        if hours_ahead <= 72:
            return 3.5
        return 4.5

    def _fetch_json(self, url: str) -> Dict:
        response = self.session.get(url, timeout=self.timeout_seconds)
        if response.status_code >= 400:
            raise NOAAError(f"NOAA request failed ({response.status_code}): {url} -> {response.text}")
        return response.json()

    def _hourly_url(self, city: City) -> str:
        key = (city.lat, city.lon)
        cached = self._hourly_url_cache.get(key)
        if cached:
            return cached

        payload = self._fetch_json(f"https://api.weather.gov/points/{city.lat},{city.lon}")
        hourly_url = payload.get("properties", {}).get("forecastHourly")
        if not hourly_url:
            raise NOAAError(f"No forecastHourly URL for city {city.canonical}")

        self._hourly_url_cache[key] = hourly_url
        return hourly_url

    def _hourly_periods(self, city: City) -> List[Dict]:
        payload = self._fetch_json(self._hourly_url(city))
        periods = payload.get("properties", {}).get("periods", [])
        if not periods:
            raise NOAAError(f"No hourly forecast periods for city {city.canonical}")
        return periods

    def estimate_daily_high_distribution(self, city_key: str, target_date: date) -> ForecastDistribution:
        city = CITIES[city_key]
        tz = ZoneInfo(city.tz)

        periods = self._hourly_periods(city)

        temps_for_target: List[float] = []
        closest_distance_days = inf
        fallback_temps: List[float] = []

        for period in periods:
            start_time_raw = period.get("startTime")
            temp = period.get("temperature")
            if start_time_raw is None or temp is None:
                continue

            start_dt = datetime.fromisoformat(start_time_raw)
            local_date = start_dt.astimezone(tz).date()
            if local_date == target_date:
                temps_for_target.append(float(temp))
            else:
                distance = abs((local_date - target_date).days)
                if distance < closest_distance_days:
                    closest_distance_days = distance
                    fallback_temps = [float(temp)]
                elif distance == closest_distance_days:
                    fallback_temps.append(float(temp))

        temperatures = temps_for_target if temps_for_target else fallback_temps
        if not temperatures:
            raise NOAAError(f"No usable forecast temperatures for city {city.canonical} and date {target_date}")

        mean_high = max(temperatures)

        now_local = datetime.now(tz)
        target_anchor = datetime.combine(target_date, time(hour=15, minute=0), tzinfo=tz)
        horizon_hours = (target_anchor - now_local).total_seconds() / 3600.0
        sigma = self.horizon_to_sigma(horizon_hours)

        return ForecastDistribution(mean_f=mean_high, sigma_f=sigma, horizon_hours=horizon_hours)
