#!/usr/bin/env python3
"""主要8都市の今夜の星空指数を、既存の採点ロジックで作る。"""

from __future__ import annotations

import math
import sys
from datetime import date, datetime
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import update_forecast as uf  # noqa: E402

# カードの色と投稿文の温度感は同じ境界を使う。
SCORE_GOLD = 80
SCORE_CYAN = 50

# 市役所・都庁付近。光害はサイトの区分「高」（Bortle 6）に合わせる。
CITIES: list[dict] = [
    {"name": "札幌", "lat": 43.0621, "lng": 141.3544, "lightPollution": "高"},
    {"name": "仙台", "lat": 38.2682, "lng": 140.8694, "lightPollution": "高"},
    {"name": "東京", "lat": 35.6895, "lng": 139.6917, "lightPollution": "高"},
    {"name": "名古屋", "lat": 35.1815, "lng": 136.9066, "lightPollution": "高"},
    {"name": "大阪", "lat": 34.6937, "lng": 135.5022, "lightPollution": "高"},
    {"name": "広島", "lat": 34.3853, "lng": 132.4553, "lightPollution": "高"},
    {"name": "福岡", "lat": 33.5904, "lng": 130.4017, "lightPollution": "高"},
    {"name": "那覇", "lat": 26.2124, "lng": 127.6809, "lightPollution": "高"},
]

WEEKDAYS = "月火水木金土日"
FALLBACK_MAX_KM = 50.0


class CityNight(TypedDict):
    name: str
    cloud_cover: int
    humidity: int | None
    weather: str
    score: int
    label: str
    star_score: int
    wind_caution: bool
    best_time_start: str | None
    best_time_end: str | None
    visibility: int | None
    wind_speed: float | None


class NightReport(TypedDict):
    date: str
    weekday: str
    moon_age: float
    moon_phase_name: str
    moon_illumination: int
    source: str
    cities: list[CityNight]


def log(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(str(msg).encode(encoding, errors="replace").decode(encoding, errors="replace"), flush=True)


def _night_fields(row: dict, cloud: int) -> dict:
    weather = row.get("weather") or uf.cloud_weather_label(cloud)
    wind = row.get("windSpeed")
    wind_caution = bool(row.get("windCaution"))
    if wind is not None and float(wind) >= uf.WIND_CAUTION_MS:
        wind_caution = True
    return {
        "weather": weather,
        "wind_caution": wind_caution,
        "best_time_start": row.get("bestTimeStart"),
        "best_time_end": row.get("bestTimeEnd"),
        "visibility": None if row.get("visibility") is None else int(row["visibility"]),
        "wind_speed": None if wind is None else float(wind),
    }


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    radius = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lng = math.radians(lng2 - lng1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lng / 2) ** 2
    return 2 * radius * math.asin(math.sqrt(a))


def _city_row(city: dict, row: dict, bortle: int) -> CityNight:
    cloud = int(row["cloudCover"])
    extra = _night_fields(row, cloud)
    stars, score, label = uf.score_night(
        float(cloud),
        int(row["moonIllumination"]),
        float(row.get("moonDownRatio") or 0),
        bortle,
        row.get("humidity"),
        extra["visibility"],
    )
    if extra["wind_caution"]:
        score = max(0, int(score) - 5)
    if extra["weather"] in uf.BLOCKING_WEATHER:
        score = min(int(score), uf.SCORE_CAP)
    stars, label = uf.stars_for_score(int(score))
    label = uf.apply_moon_label(
        label,
        stars,
        float(cloud),
        int(row["moonIllumination"]),
        float(row.get("moonDownRatio") or 0),
    )
    return {
        "name": city["name"],
        "cloud_cover": cloud,
        "humidity": None if row.get("humidity") is None else int(row["humidity"]),
        "score": int(score),
        "label": str(label),
        "star_score": int(stars),
        **extra,
    }


def _report_from_rows(night: datetime, rows: list[dict], source: str) -> NightReport:
    tokyo = next((row for row in rows if row["name"] == "東京"), rows[0])
    night_date: date = night.date()
    age = float(tokyo["moonAge"])
    return {
        "date": night_date.isoformat(),
        "weekday": WEEKDAYS[night_date.weekday()],
        "moon_age": age,
        "moon_phase_name": str(tokyo["moonPhaseName"]),
        "moon_illumination": int(tokyo["moonIllumination"]),
        "source": source,
        "cities": [
            {
                "name": row["name"],
                "cloud_cover": int(row["cloudCover"]),
                "humidity": None if row.get("humidity") is None else int(row["humidity"]),
                "score": int(row["score100"]),
                "label": str(row["label"]),
                "star_score": int(row["starScore"]),
                **_night_fields(row, int(row["cloudCover"])),
            }
            for row in rows
        ],
    }


def _from_open_meteo(night: datetime) -> NightReport:
    nights = uf.night_dates(night)
    coords = [(float(city["lat"]), float(city["lng"])) for city in CITIES]
    try:
        payloads = uf.fetch_open_meteo_batch(coords)
    except Exception as exc:
        log(f"8都市の一括取得に失敗したため、1都市ずつ再試行します: {exc}")
        payloads = [uf.fetch_open_meteo(lat, lng) for lat, lng in coords]

    scored: list[dict] = []
    for city, payload in zip(CITIES, payloads):
        bortle = uf.spot_bortle({"lightPollution": city["lightPollution"]})
        daily = uf.build_daily(payload, nights, bortle)
        if not daily:
            raise RuntimeError(f"{city['name']}の夜間雲量が空です")
        tonight = daily[0]
        scored.append({"name": city["name"], **tonight})
        log(
            f"{city['name']}: {tonight.get('weather')} {tonight['score100']}点 "
            f"雲量{tonight['cloudCover']}% 見頃{tonight.get('bestTimeStart')}〜{tonight.get('bestTimeEnd')} "
            f"風{tonight.get('windSpeed')}m/s 視程{tonight.get('visibility')}m 月{tonight.get('moonPhaseName')} {tonight['label']}"
        )
    return _report_from_rows(night, scored, "Open-Meteo")


def _from_forecast_json(tonight_iso: str) -> NightReport:
    path = ROOT / "data" / "forecast.json"
    if not path.is_file():
        raise RuntimeError("Open-Meteoの取得に失敗し、data/forecast.json もありません")
    import json

    payload = json.loads(path.read_text(encoding="utf-8"))
    spots = payload.get("spots") or []
    if not spots:
        raise RuntimeError("forecast.json に spots がありません")

    scored: list[dict] = []
    for city in CITIES:
        nearest = None
        nearest_km = 1e9
        for spot in spots:
            lat = float(spot["lat"])
            lng = float(spot.get("lng", spot.get("lon")))
            km = _haversine_km(float(city["lat"]), float(city["lng"]), lat, lng)
            if km < nearest_km:
                nearest_km = km
                nearest = spot
        if nearest is None or nearest_km > FALLBACK_MAX_KM:
            raise RuntimeError(
                f"{city['name']}の{FALLBACK_MAX_KM:.0f}km以内に予報スポットがありません"
                f"（最短 {nearest_km:.0f}km、forecast更新 {payload.get('updatedAt')}）"
            )
        row = next((day for day in (nearest.get("daily") or []) if day.get("date") == tonight_iso), None)
        if row is None:
            raise RuntimeError(
                f"forecast.json に {tonight_iso} の予報がありません（更新日時 {payload.get('updatedAt')}）"
            )
        bortle = uf.spot_bortle({"lightPollution": city["lightPollution"]})
        rebuilt = _city_row(city, row, bortle)
        scored.append(
            {
                "name": city["name"],
                "cloudCover": rebuilt["cloud_cover"],
                "humidity": rebuilt["humidity"],
                "score100": rebuilt["score"],
                "label": rebuilt["label"],
                "starScore": rebuilt["star_score"],
                "weather": rebuilt["weather"],
                "windCaution": rebuilt["wind_caution"],
                "windSpeed": rebuilt["wind_speed"],
                "visibility": rebuilt["visibility"],
                "bestTimeStart": rebuilt["best_time_start"],
                "bestTimeEnd": rebuilt["best_time_end"],
                "moonAge": row.get("moonAge") or 0,
                "moonPhaseName": row.get("moonPhaseName") or "—",
                "moonIllumination": row.get("moonIllumination") or 0,
            }
        )
        log(
            f"{city['name']}: forecast.jsonの{nearest.get('name')}（{nearest_km:.1f}km）から"
            f"都市の光害で再採点 → {rebuilt['score']}点"
        )

    year, month, day = (int(part) for part in tonight_iso.split('-'))
    night = datetime(year, month, day, 20, 0, tzinfo=uf.JST)
    return _report_from_rows(night, scored, "forecast.json")


def fetch_city_report(now: datetime | None = None) -> NightReport:
    """今夜（20時始まり。0〜3時台は進行中の夜）の8都市予報を返す。"""
    night = uf.night_dates(now)[0]
    try:
        return _from_open_meteo(night)
    except Exception as exc:
        log(f"Open-Meteoを使えないため data/forecast.json を確認します: {exc}")
        return _from_forecast_json(night.date().isoformat())
