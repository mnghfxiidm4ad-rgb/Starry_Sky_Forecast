#!/usr/bin/env python3
"""Build a 16-day stargazing forecast for every spot in spots.json."""

from __future__ import annotations

import json
import math
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SPOTS_PATH = DATA_DIR / "spots.json"
FORECAST_PATH = DATA_DIR / "forecast.json"
FORECAST_JS_PATH = DATA_DIR / "forecast.js"

JST = timezone(timedelta(hours=9), name="JST")
API_URL = "https://api.open-meteo.com/v1/forecast"
USER_AGENT = "HoshizoraYosou/1.2 (16-day-forecast)"
SYNODIC_DAYS = 29.530588853
NIGHT_HOURS = (20, 21, 22, 23, 0, 1, 2, 3)
FORECAST_DAYS = 16
BATCH_SIZE = 25
SPOT_SLEEP = 0.4
MAX_RETRIES = 4
POLLUTION_TO_BORTLE = {"低": 3, "中": 4, "高": 6}
# Open-Meteo の wind_speed_unit=ms。10 m/s = 36 km/h。
WIND_CAUTION_MS = 10.0
PRECIP_MIN_MM = 0.1
VIS_LOW_M = 10000
VIS_HIGH_M = 20000
CLEAR_CLOUD = 25
THIN_CLOUD = 60
SCORE_CAP = 10
BLOCKING_WEATHER = frozenset({"雨", "雪", "霧"})
CLEAR_BLEND_AVG = 0.4
CLEAR_BLEND_WINDOW = 0.6


def log(msg: str) -> None:
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        print(str(msg).encode(encoding, errors="replace").decode(encoding, errors="replace"), flush=True)


def open_url(req: urllib.request.Request, timeout: int):
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context())
    except (ssl.SSLError, urllib.error.URLError) as exc:
        reason = str(exc)
        if "CERTIFICATE" not in reason and "SSL" not in reason and not isinstance(exc, ssl.SSLError):
            raise
        return urllib.request.urlopen(req, timeout=timeout, context=ssl._create_unverified_context())


def http_json(url: str, timeout: int = 90) -> dict | list:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            with open_url(req, timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            wait = min(20, 2**attempt)
            log(f"HTTP retry {attempt}/{MAX_RETRIES} after {exc}; sleep {wait}s")
            time.sleep(wait)
    raise last_error or RuntimeError("HTTP request failed")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=JST)
    return dt


def illumination_pct(phase: float) -> int:
    return int(round((1 - math.cos(2 * math.pi * phase)) / 2 * 100))


def moon_age_days(phase: float) -> float:
    return round(phase * SYNODIC_DAYS, 1)


def phase_name(age: float) -> str:
    if age < 1.5 or age >= 28.0:
        return "新月"
    if age < 6.0:
        return "三日月"
    if age < 9.0:
        return "上弦の月"
    if age < 13.5:
        return "十三夜"
    if age < 16.0:
        return "満月"
    if age < 21.0:
        return "十八夜"
    if age < 24.0:
        return "下弦の月"
    return "有明月"


def spot_bortle(spot: dict) -> int:
    if spot.get("bortle_scale") is not None:
        try:
            return int(spot["bortle_scale"])
        except (TypeError, ValueError):
            pass
    return POLLUTION_TO_BORTLE.get(str(spot.get("lightPollution", "中")), 4)


def night_dates(now: datetime | None = None) -> list[datetime]:
    now = now or datetime.now(JST)
    start_date = now.date() - timedelta(days=1) if now.hour < 4 else now.date()
    start = datetime(start_date.year, start_date.month, start_date.day, 20, 0, tzinfo=JST)
    return [start + timedelta(days=i) for i in range(FORECAST_DAYS)]


def fetch_open_meteo_batch(coords: list[tuple[float, float]]) -> list[dict]:
    if not coords:
        return []
    params = {
        "latitude": ",".join(f"{lat:.4f}" for lat, _ in coords),
        "longitude": ",".join(f"{lng:.4f}" for _, lng in coords),
        "hourly": "cloud_cover,relative_humidity_2m,weather_code,precipitation,visibility,wind_speed_10m",
        "daily": "moon_phase,moonrise,moonset",
        "timezone": "Asia/Tokyo",
        "wind_speed_unit": "ms",
        "forecast_days": FORECAST_DAYS,
    }
    data = http_json(f"{API_URL}?{urllib.parse.urlencode(params)}")
    if isinstance(data, list):
        if len(data) != len(coords):
            raise RuntimeError(f"Open-Meteo件数不一致: {len(data)} != {len(coords)}")
        return data
    if len(coords) != 1:
        raise RuntimeError("複数地点なのに単一応答でした")
    return [data]


def fetch_open_meteo(lat: float, lng: float) -> dict:
    return fetch_open_meteo_batch([(lat, lng)])[0]


def _at(seq: list, index: int):
    return seq[index] if index < len(seq) else None


def _as_int(value) -> int | None:
    if value is None:
        return None
    return int(round(float(value)))


def _as_float(value) -> float | None:
    if value is None:
        return None
    return float(value)


def hourly_index(api: dict) -> dict[str, dict]:
    hourly = api.get("hourly") or {}
    times = hourly.get("time") or []
    clouds = hourly.get("cloud_cover") or []
    hums = hourly.get("relative_humidity_2m") or []
    codes = hourly.get("weather_code") or []
    precips = hourly.get("precipitation") or []
    visibilities = hourly.get("visibility") or []
    winds = hourly.get("wind_speed_10m") or []
    out = {}
    for i, stamp in enumerate(times):
        out[stamp] = {
            "cloud": _as_int(_at(clouds, i)),
            "humidity": _as_int(_at(hums, i)),
            "weatherCode": _as_int(_at(codes, i)),
            "precipitation": _as_float(_at(precips, i)),
            "visibility": _as_int(_at(visibilities, i)),
            "wind": _as_float(_at(winds, i)),
        }
    return out


def daily_moon(api: dict) -> dict[str, dict]:
    days = api.get("daily", {}).get("time") or []
    phases = api.get("daily", {}).get("moon_phase") or []
    rises = api.get("daily", {}).get("moonrise") or [None] * len(days)
    sets = api.get("daily", {}).get("moonset") or [None] * len(days)
    out = {}
    for day, phase, rise, sett in zip(days, phases, rises, sets):
        phase_f = 0.0 if phase is None else float(phase)
        age = moon_age_days(phase_f)
        out[day] = {
            "phase": round(phase_f, 3),
            "age": age,
            "illumination": illumination_pct(phase_f),
            "phaseName": phase_name(age),
            "moonrise": rise,
            "moonset": sett,
        }
    return out


def moon_events(moon_by_day: dict) -> list[tuple[datetime, str]]:
    events = []
    for row in moon_by_day.values():
        rise = parse_iso(row.get("moonrise"))
        sett = parse_iso(row.get("moonset"))
        if rise:
            events.append((rise, "rise"))
        if sett:
            events.append((sett, "set"))
    events.sort(key=lambda item: item[0])
    return events


def moon_is_up(moment: datetime, events: list[tuple[datetime, str]]) -> bool:
    state = False
    for when, kind in events:
        if when <= moment:
            state = kind == "rise"
        else:
            break
    return state


def night_hours(night_start: datetime) -> list[datetime]:
    hours = []
    for offset in range(8):
        hour = night_start + timedelta(hours=offset)
        if hour.hour in NIGHT_HOURS:
            hours.append(hour)
    return hours


def humidity_penalty(avg_humidity: float | None) -> float:
    if avg_humidity is None:
        return 0.0
    if avg_humidity >= 85:
        return 10.0
    if avg_humidity >= 75:
        return 6.0
    if avg_humidity >= 65:
        return 3.0
    return 0.0


def visibility_delta(visibility_m: float | None) -> float:
    """10km未満は霞、20km以上は透明度の加点。"""
    if visibility_m is None:
        return 0.0
    if visibility_m < VIS_LOW_M:
        return -5.0
    if visibility_m >= VIS_HIGH_M:
        return 3.0
    return 0.0


def cloud_weather_label(avg_cloud: float) -> str:
    if avg_cloud <= CLEAR_CLOUD:
        return "晴れ"
    if avg_cloud <= THIN_CLOUD:
        return "薄雲"
    return "厚雲"


def stars_for_score(score100: int) -> tuple[int, str]:
    if score100 >= 80:
        return 5, "観測・撮影ともに適"
    if score100 >= 62:
        return 4, "観測向き"
    if score100 >= 44:
        return 3, "条件つき可"
    if score100 >= 26:
        return 2, "やや不良"
    return 1, "不向き"


def apply_moon_label(label: str, stars: int, avg_cloud: float, illum: int, moon_down_ratio: float) -> str:
    if moon_down_ratio < 0.25 and illum >= 70 and stars >= 3:
        label = "月明かり注意"
    if avg_cloud <= CLEAR_CLOUD and moon_down_ratio >= 0.6 and stars >= 4:
        label = "新月級・観測適"
    return label


def raw_score(
    avg_cloud: float,
    illum: int,
    moon_down_ratio: float,
    bortle: int,
    avg_humidity: float | None = None,
    visibility_m: float | None = None,
    wind_ms: float | None = None,
) -> float:
    cloud_pts = 50 * (1 - max(0.0, min(100.0, avg_cloud)) / 100.0)
    moon_pts = 28 * (1 - illum / 100.0) + 12 * moon_down_ratio
    bortle_pts = max(0.0, 20 - max(1, bortle - 1) * 3)
    wind_penalty = 5.0 if wind_ms is not None and wind_ms >= WIND_CAUTION_MS else 0.0
    value = cloud_pts + moon_pts + bortle_pts - humidity_penalty(avg_humidity) + visibility_delta(visibility_m) - wind_penalty
    return max(0.0, min(100.0, value))


def score_night(
    avg_cloud: float,
    illum: int,
    moon_down_ratio: float,
    bortle: int,
    avg_humidity: float | None = None,
    visibility_m: float | None = None,
    wind_ms: float | None = None,
) -> tuple[int, int, str]:
    score100 = int(round(raw_score(avg_cloud, illum, moon_down_ratio, bortle, avg_humidity, visibility_m, wind_ms)))
    stars, label = stars_for_score(score100)
    label = apply_moon_label(label, stars, avg_cloud, illum, moon_down_ratio)
    return stars, score100, label


def _is_snow_code(code: int | None) -> bool:
    return code is not None and (71 <= code <= 77 or code in (85, 86))


def _is_rain_code(code: int | None) -> bool:
    return code is not None and (51 <= code <= 67 or code in (80, 81, 82) or 95 <= code <= 99)


def _is_fog_code(code: int | None) -> bool:
    return code is not None and code in (45, 48)


def classify_weather(hours: list[dict], avg_cloud: float) -> str:
    """雪 → 雨（コードまたは降水量）→ 霧 → 雲量ラベルの順で、夜全体を1語にする。"""
    codes = [hour.get("weatherCode") for hour in hours]
    if any(_is_snow_code(code) for code in codes):
        return "雪"
    precip = [hour.get("precipitation") for hour in hours if hour.get("precipitation") is not None]
    if any(_is_rain_code(code) for code in codes) or any(amount >= PRECIP_MIN_MM for amount in precip):
        return "雨"
    if any(_is_fog_code(code) for code in codes):
        return "霧"
    return cloud_weather_label(avg_cloud)


def _mean(values: list[float | None]) -> float | None:
    nums = [value for value in values if value is not None]
    if not nums:
        return None
    return sum(nums) / len(nums)


def _hour_plus_label(moment: datetime) -> str:
    end = moment + timedelta(hours=1)
    return f"{end.hour:02d}:00"


def _clear_runs(hours: list[dict]) -> list[list[dict]]:
    runs: list[list[dict]] = []
    current: list[dict] = []
    for hour in hours:
        cloud = hour.get("cloudCover")
        clear = cloud is not None and cloud <= CLEAR_CLOUD
        continuous = not current or hour["at"] - current[-1]["at"] == timedelta(hours=1)
        if clear and continuous:
            current.append(hour)
            continue
        if len(current) >= 2:
            runs.append(current)
        current = [hour] if clear else []
    if len(current) >= 2:
        runs.append(current)
    return runs


def _window_from_hours(hours: list[dict]) -> dict:
    score = sum(hour["hourScore"] for hour in hours) / len(hours)
    return {
        "start": hours[0]["hour"],
        "end": _hour_plus_label(hours[-1]["at"]),
        "score": int(round(score)),
        "mean": score,
    }


def _best_block(hours: list[dict], width: int) -> dict | None:
    best: dict | None = None
    if len(hours) < width:
        return None
    for index in range(len(hours) - width + 1):
        chunk = hours[index : index + width]
        if any(chunk[pos + 1]["at"] - chunk[pos]["at"] != timedelta(hours=1) for pos in range(width - 1)):
            continue
        window = _window_from_hours(chunk)
        if best is None or window["mean"] > best["mean"]:
            best = window
    return best


def build_daily(api: dict, night_starts: list[datetime], bortle: int) -> list[dict]:
    clouds = hourly_index(api)
    moon_by_day = daily_moon(api)
    events = moon_events(moon_by_day)
    rows = []
    for index, start in enumerate(night_starts):
        day_key = start.date().isoformat()
        next_key = (start + timedelta(days=1)).date().isoformat()
        moon = moon_by_day.get(day_key) or moon_by_day.get(next_key)
        if moon is None and moon_by_day:
            moon = next(iter(moon_by_day.values()))
        if moon is None:
            moon = {
                "phase": 0,
                "age": 0,
                "illumination": 50,
                "phaseName": "—",
                "moonrise": None,
                "moonset": None,
            }
        hourly = []
        for moment in night_hours(start):
            stamp = moment.strftime("%Y-%m-%dT%H:00")
            rec = clouds.get(stamp) or {}
            cover = rec.get("cloud") if isinstance(rec, dict) else rec
            if cover is None:
                continue
            up = moon_is_up(moment, events)
            wind = rec.get("wind") if isinstance(rec, dict) else None
            visibility = rec.get("visibility") if isinstance(rec, dict) else None
            humidity = rec.get("humidity") if isinstance(rec, dict) else None
            precip = rec.get("precipitation") if isinstance(rec, dict) else None
            code = rec.get("weatherCode") if isinstance(rec, dict) else None
            down_flag = 0.0 if up else 1.0
            base_score = int(round(raw_score(
                cover, moon["illumination"], down_flag, bortle, humidity, visibility
            )))
            hour_score = int(round(raw_score(
                cover, moon["illumination"], down_flag, bortle, humidity, visibility, wind
            )))
            hourly.append(
                {
                    "time": stamp,
                    "hour": f"{moment.hour:02d}:00",
                    "at": moment,
                    "cloudCover": cover,
                    "humidity": humidity,
                    "weatherCode": code,
                    "precipitation": None if precip is None else round(precip, 2),
                    "visibility": visibility,
                    "windSpeed": None if wind is None else round(wind, 1),
                    "moonUp": up,
                    "hourScore": hour_score,
                    "baseScore": base_score,
                }
            )
        if not hourly:
            continue
        covers = [hour["cloudCover"] for hour in hourly]
        hums = [hour["humidity"] for hour in hourly if hour["humidity"] is not None]
        vis_values = [hour["visibility"] for hour in hourly if hour["visibility"] is not None]
        winds = [hour["windSpeed"] for hour in hourly if hour["windSpeed"] is not None]
        precips = [hour["precipitation"] for hour in hourly if hour["precipitation"] is not None]
        down = sum(1 for hour in hourly if not hour["moonUp"])
        avg = int(round(sum(covers) / len(covers)))
        avg_hum = int(round(sum(hums) / len(hums))) if hums else None
        avg_vis = int(round(sum(vis_values) / len(vis_values))) if vis_values else None
        wind_max = max(winds) if winds else None
        wind_caution = wind_max is not None and wind_max >= WIND_CAUTION_MS
        down_ratio = down / len(hourly)
        _, average_score, _ = score_night(avg, moon["illumination"], down_ratio, bortle, avg_hum, avg_vis)
        weather = classify_weather(hourly, avg)
        runs = _clear_runs(hourly)
        if runs:
            clear = max(runs, key=lambda run: sum(hour["hourScore"] for hour in run) / len(run))
            best = _window_from_hours(clear)
            window_base = sum(hour["baseScore"] for hour in clear) / len(clear)
            blended = int(round(average_score * CLEAR_BLEND_AVG + window_base * CLEAR_BLEND_WINDOW))
            score100 = max(average_score, min(100, blended))
        else:
            best = _best_block(hourly, 2) or _best_block(hourly, 1)
            score100 = average_score
        if wind_caution:
            score100 = max(0, score100 - 5)
        if weather in BLOCKING_WEATHER:
            score100 = min(score100, SCORE_CAP)
        stars, label = stars_for_score(score100)
        label = apply_moon_label(label, stars, avg, moon["illumination"], down_ratio)
        public_hours = [
            {key: value for key, value in hour.items() if key not in {"at", "baseScore"}}
            for hour in hourly
        ]
        row = {
            "date": day_key,
            "offset": index,
            "starScore": stars,
            "score100": score100,
            "scoreAverage": average_score,
            "label": label,
            "weather": weather,
            "cloudCover": avg,
            "humidity": avg_hum,
            "visibility": avg_vis,
            "windSpeed": wind_max,
            "windCaution": wind_caution,
            "precipitation": round(sum(precips), 2) if precips else 0.0,
            "bestTimeStart": None if best is None else best["start"],
            "bestTimeEnd": None if best is None else best["end"],
            "bestTimeScore": None if best is None else best["score"],
            "clearWindow": bool(runs),
            "moonAge": moon["age"],
            "moonIllumination": moon["illumination"],
            "moonPhase": moon["phase"],
            "moonPhaseName": moon["phaseName"],
            "moonrise": moon.get("moonrise"),
            "moonset": moon.get("moonset"),
            "moonDownHours": down,
            "moonDownRatio": round(down_ratio, 2),
        }
        if index < 7:
            row["hourlyCloud"] = public_hours
        rows.append(row)
    return rows


def load_spots() -> list[dict]:
    data = json.loads(SPOTS_PATH.read_text(encoding="utf-8"))
    spots = data.get("spots") or []
    if not spots:
        raise RuntimeError("spots.json に spots がありません")
    return spots


def to_output_spot(spot: dict, daily: list[dict]) -> dict:
    tonight = daily[0] if daily else {}
    lat = float(spot["lat"])
    lng = float(spot.get("lng", spot.get("lon")))
    elevation = int(round(float(spot.get("elevation", spot.get("elevation_m", 0)))))
    return {
        "id": spot["id"],
        "name": spot["name"],
        "subtitle": spot.get("subtitle") or ("キャンプ場" if spot.get("category") == "camp_site" else ""),
        "category": spot.get("category", ""),
        "prefecture": spot.get("prefecture", ""),
        "lat": lat,
        "lng": lng,
        "lon": lng,
        "elevation": elevation,
        "elevation_m": elevation,
        "lightPollution": spot.get("lightPollution", ""),
        "bortle_scale": spot_bortle(spot),
        "description": spot.get("description", ""),
        "overview": spot.get("overview", ""),
        "viewDirection": spot.get("viewDirection", ""),
        "surroundings": spot.get("surroundings", ""),
        "accessNotes": spot.get("accessNotes", ""),
        "starScore": tonight.get("starScore", spot.get("starScore", 3)),
        "condition": {
            "label": tonight.get("label", "判定なし"),
            "weather": tonight.get("weather"),
            "cloudCover": tonight.get("cloudCover", 0),
            "humidity": tonight.get("humidity"),
            "visibility": tonight.get("visibility"),
            "windSpeed": tonight.get("windSpeed"),
            "windCaution": tonight.get("windCaution", False),
            "precipitation": tonight.get("precipitation"),
            "bestTimeStart": tonight.get("bestTimeStart"),
            "bestTimeEnd": tonight.get("bestTimeEnd"),
            "moonPhase": tonight.get("moonPhaseName", "—"),
            "moonIllumination": tonight.get("moonIllumination", 0),
            "moonAge": tonight.get("moonAge", 0),
        },
        "hourlyCloud": tonight.get("hourlyCloud", []),
        "daily": daily,
    }


def write_outputs(payload: dict) -> None:
    FORECAST_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    FORECAST_JS_PATH.write_text(
        "window.HOSHIZORA_DATA = window.HOSHIZORA_DATA || {};\n"
        "window.HOSHIZORA_DATA.forecast = "
        + json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        + ";\n",
        encoding="utf-8",
    )
    log(f"wrote {FORECAST_PATH}")
    log(f"wrote {FORECAST_JS_PATH}")


def fetch_batch_with_fallback(coords: list[tuple[float, float]]) -> list[dict | Exception]:
    try:
        return list(fetch_open_meteo_batch(coords))
    except Exception as exc:
        log(f"batch of {len(coords)} failed ({exc}); fallback one-by-one")
        results: list[dict | Exception] = []
        for index, coord in enumerate(coords):
            try:
                results.append(fetch_open_meteo_batch([coord])[0])
            except Exception as one_exc:
                results.append(one_exc)
            if index < len(coords) - 1:
                time.sleep(SPOT_SLEEP)
        return results


def main() -> int:
    spots = load_spots()
    nights = night_dates()
    generated = datetime.now(JST)
    out_spots = []
    errors = []
    for start in range(0, len(spots), BATCH_SIZE):
        batch = spots[start : start + BATCH_SIZE]
        coords: list[tuple[float, float]] = []
        for spot in batch:
            lat = float(spot["lat"])
            lng = float(spot.get("lng", spot.get("lon")))
            coords.append((lat, lng))
        apis = fetch_batch_with_fallback(coords)
        for offset, (spot, api) in enumerate(zip(batch, apis)):
            index = start + offset + 1
            name = spot.get("name", spot.get("id"))
            try:
                if isinstance(api, Exception):
                    raise api
                daily = build_daily(api, nights, spot_bortle(spot))
                if not daily:
                    raise RuntimeError("夜間雲量が空です")
                out_spots.append(to_output_spot(spot, daily))
                tonight = daily[0]
                log(
                    f"[{index}/{len(spots)}] {name}: "
                    f"{tonight.get('weather', '')} ★{tonight['starScore']} {tonight['score100']}点 "
                    f"雲量{tonight['cloudCover']}%"
                )
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                log(f"[{index}/{len(spots)}] {name}: ERROR {exc}")
        if start + BATCH_SIZE < len(spots):
            time.sleep(SPOT_SLEEP)

    if not out_spots:
        log("ERROR: 予報を1件も作れませんでした")
        return 1

    payload = {
        "updatedAt": generated.isoformat(timespec="seconds"),
        "source": "Open-Meteo",
        "forecastDays": FORECAST_DAYS,
        "nightWindow": {
            "startHour": 20,
            "endHour": 3,
            "nights": [n.date().isoformat() for n in nights],
        },
        "spots": out_spots,
        "errors": errors,
    }
    write_outputs(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
