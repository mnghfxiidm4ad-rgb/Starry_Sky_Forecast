#!/usr/bin/env python3
"""都道府県ページ・スポットページ・sitemap.xml・robots.txt を静的生成する。"""

from __future__ import annotations

import html
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
PREF_DIR = ROOT / "pref"
SPOT_DIR = ROOT / "spot"
SITE = "https://starry-forecast.com"
WEEKDAYS = "月火水木金土日"

PREFECTURES: list[tuple[str, str]] = [
    ("北海道", "hokkaido"),
    ("青森県", "aomori"),
    ("岩手県", "iwate"),
    ("宮城県", "miyagi"),
    ("秋田県", "akita"),
    ("山形県", "yamagata"),
    ("福島県", "fukushima"),
    ("茨城県", "ibaraki"),
    ("栃木県", "tochigi"),
    ("群馬県", "gunma"),
    ("埼玉県", "saitama"),
    ("千葉県", "chiba"),
    ("東京都", "tokyo"),
    ("神奈川県", "kanagawa"),
    ("新潟県", "niigata"),
    ("富山県", "toyama"),
    ("石川県", "ishikawa"),
    ("福井県", "fukui"),
    ("山梨県", "yamanashi"),
    ("長野県", "nagano"),
    ("岐阜県", "gifu"),
    ("静岡県", "shizuoka"),
    ("愛知県", "aichi"),
    ("三重県", "mie"),
    ("滋賀県", "shiga"),
    ("京都府", "kyoto"),
    ("大阪府", "osaka"),
    ("兵庫県", "hyogo"),
    ("奈良県", "nara"),
    ("和歌山県", "wakayama"),
    ("鳥取県", "tottori"),
    ("島根県", "shimane"),
    ("岡山県", "okayama"),
    ("広島県", "hiroshima"),
    ("山口県", "yamaguchi"),
    ("徳島県", "tokushima"),
    ("香川県", "kagawa"),
    ("愛媛県", "ehime"),
    ("高知県", "kochi"),
    ("福岡県", "fukuoka"),
    ("佐賀県", "saga"),
    ("長崎県", "nagasaki"),
    ("熊本県", "kumamoto"),
    ("大分県", "oita"),
    ("宮崎県", "miyazaki"),
    ("鹿児島県", "kagoshima"),
    ("沖縄県", "okinawa"),
]
PREF_BY_NAME = {name: slug for name, slug in PREFECTURES}


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def clip(text: str, limit: int = 150) -> str:
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1] + "…"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def as_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:
        return None
    return number


def as_int(value):
    number = as_float(value)
    if number is None:
        return None
    return int(round(number))


def category_label(spot: dict) -> str:
    cat = str(spot.get("category") or "")
    if cat in ("camp_site", "キャンプ場"):
        return "キャンプ場"
    if cat in ("viewpoint", "展望台"):
        return "展望台"
    if cat in ("michinoeki", "道の駅"):
        return "道の駅"
    if cat in ("curated", "厳選", "厳選スポット"):
        return "厳選スポット"
    if cat:
        return cat
    return "厳選スポット" if spot.get("overview") and not spot.get("source") else "観測スポット"


def weather_of(day: dict | None) -> str | None:
    if not day:
        return None
    weather = day.get("weather")
    if weather:
        return str(weather)
    cloud = as_float(day.get("cloudCover"))
    if cloud is None:
        return None
    if cloud <= 25:
        return "晴れ"
    if cloud <= 60:
        return "薄雲"
    return "厚雲"


def best_time_of(day: dict | None) -> str | None:
    if not day:
        return None
    start = day.get("bestTimeStart")
    end = day.get("bestTimeEnd")
    if start and end:
        return f"{start}〜{end}"
    return None


def stars_text(score) -> str:
    number = as_int(score)
    if number is None:
        return "—"
    number = max(1, min(5, number))
    return "★" * number + "☆" * (5 - number)


def date_label(iso: str) -> str:
    try:
        day = datetime.fromisoformat(iso[:10])
    except ValueError:
        return iso
    return f"{day.month}/{day.day}（{WEEKDAYS[day.weekday()]}）"


def stamp_label(iso: str | None) -> str:
    if not iso:
        return ""
    try:
        moment = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    return moment.strftime("%Y/%m/%d %H:%M")


def tonight_of(forecast_spot: dict | None) -> dict | None:
    if not forecast_spot:
        return None
    daily = forecast_spot.get("daily") or []
    if daily:
        return daily[0]
    return None


def merge_record(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        if value not in (None, ""):
            out[key] = value
    if out.get("lng") is None and out.get("lon") is not None:
        out["lng"] = out["lon"]
    if out.get("elevation") in (None, "") and out.get("elevation_m") not in (None, ""):
        out["elevation"] = out["elevation_m"]
    return out


def load_catalog() -> tuple[dict, list[dict], str]:
    spots_doc = load_json(DATA_DIR / "spots.json")
    auto_doc = load_json(DATA_DIR / "auto_spots.json")
    forecast_doc = load_json(DATA_DIR / "forecast.json")
    forecast_by_id = {spot["id"]: spot for spot in forecast_doc.get("spots") or [] if spot.get("id")}

    catalog: dict[str, dict] = {}
    for raw in (auto_doc.get("spots") or []) + (spots_doc.get("spots") or []):
        spot_id = raw.get("id")
        if not spot_id:
            continue
        current = catalog.get(spot_id, {})
        catalog[spot_id] = merge_record(current, raw)

    page_ids = []
    for raw in spots_doc.get("spots") or []:
        spot_id = raw.get("id")
        if spot_id and spot_id not in page_ids:
            page_ids.append(spot_id)
            catalog[spot_id] = merge_record(catalog.get(spot_id, {}), raw)

    for spot_id, spot in catalog.items():
        live = forecast_by_id.get(spot_id)
        if live:
            spot["forecast"] = live
            for key in ("overview", "viewDirection", "surroundings", "accessNotes", "description", "lightPollution"):
                if not spot.get(key) and live.get(key):
                    spot[key] = live[key]
    ordered = [catalog[spot_id] for spot_id in page_ids if spot_id in catalog]
    return catalog, ordered, forecast_doc.get("updatedAt") or ""


def group_by_prefecture(catalog: dict[str, dict]) -> dict[str, list[dict]]:
    grouped = {name: [] for name, _slug in PREFECTURES}
    unknown = []
    for spot in catalog.values():
        name = spot.get("prefecture") or ""
        if name in grouped:
            grouped[name].append(spot)
        else:
            unknown.append(name or "(空)")
    if unknown:
        sample = ", ".join(sorted(set(unknown))[:8])
        raise SystemExit(f"都道府県名を47件に割り当てられません: {sample}")
    return grouped


def sort_spots(spots: list[dict]) -> list[dict]:
    def key(spot: dict):
        night = tonight_of(spot.get("forecast"))
        score = as_int(night.get("score100")) if night else None
        return (0 if score is not None else 1, -(score or 0), spot.get("name") or "")

    return sorted(spots, key=key)


def json_ld(data: dict) -> str:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return payload.replace("<", "\\u003c")


def breadcrumb_ld(crumbs: list[tuple[str, str]]) -> str:
    items = []
    for index, (name, url) in enumerate(crumbs, start=1):
        items.append(
            {
                "@type": "ListItem",
                "position": index,
                "name": name,
                "item": url,
            }
        )
    return json_ld(
        {
            "@context": "https://schema.org",
            "@type": "BreadcrumbList",
            "itemListElement": items,
        }
    )


def head(title: str, description: str, canonical: str, crumbs: list[tuple[str, str]]) -> str:
    return f"""<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{esc(title)}</title>
  <meta name="description" content="{esc(description)}">
  <link rel="canonical" href="{esc(canonical)}">
  <meta property="og:type" content="website">
  <meta property="og:locale" content="ja_JP">
  <meta property="og:site_name" content="星空予想">
  <meta property="og:title" content="{esc(title)}">
  <meta property="og:description" content="{esc(description)}">
  <meta property="og:url" content="{esc(canonical)}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Zen+Kaku+Gothic+New:wght@400;500;700&family=Zen+Old+Mincho:wght@500;600;700&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../css/style.css?v=20261130a">
  <script type="application/ld+json">{breadcrumb_ld(crumbs)}</script>
</head>"""


def chrome(title: str, description: str, canonical: str, crumbs: list[tuple[str, str]], body: str) -> str:
    def to_rel(url: str) -> str:
        if url.rstrip('/') == SITE:
            return '../index.html'
        prefix = SITE + '/'
        if url.startswith(prefix):
            return '../' + url[len(prefix):]
        return url

    crumb_html = ' / '.join(
        f'<span>{esc(name)}</span>' if url == canonical else f'<a href="{esc(to_rel(url))}">{esc(name)}</a>'
        for name, url in crumbs
    )
    # 相対リンクはページの階層に合わせ、構造化データだけ絶対URLにする。
    return f"""<!DOCTYPE html>
<html lang="ja">
{head(title, description, canonical, crumbs)}
<body class="seo-page">
  <a class="skip-link" href="#seo-body">本文へスキップ</a>
  <header class="site-header">
    <a class="site-header__brand site-header__home" href="../index.html">
      <span class="site-header__mark" aria-hidden="true">✦</span>
      <div>
        <p class="site-header__title">星空予想</p>
        <p class="site-header__sub">観測・天体撮影コンディションマップ</p>
      </div>
    </a>
    <p class="site-header__meta">
      <a class="site-header__link" href="../index.html">地図へ戻る</a>
    </p>
  </header>
  <main class="seo-main" id="seo-body">
    <nav class="seo-breadcrumb" aria-label="パンくず">{crumb_html}</nav>
    {body}
  </main>
  <footer class="site-footer">
    <a href="../index.html">地図トップ</a>
    <a href="../index.html#prefectures">都道府県一覧</a>
    <a href="../privacy.html">プライバシーポリシー</a>
    <span>© 星空予想</span>
  </footer>
</body>
</html>
"""


def rel_crumb(name: str, href: str, canonical: str) -> tuple[str, str]:
    return name, canonical if href == canonical else href


def map_href(spot: dict | None = None, lat: float | None = None, lng: float | None = None, zoom: int = 9) -> str:
    if spot is not None:
        lat = as_float(spot.get("lat"))
        lng = as_float(spot.get("lng"))
        spot_id = esc(spot.get("id"))
        if lat is None or lng is None:
            return f"../index.html?spot={spot_id}"
        return f"../index.html?spot={spot_id}&lat={lat:.5f}&lng={lng:.5f}&zoom={zoom}"
    if lat is None or lng is None:
        return "../index.html"
    return f"../index.html?lat={lat:.5f}&lng={lng:.5f}&zoom={zoom}"


def center_of(spots: list[dict]) -> tuple[float, float] | None:
    lats = []
    lngs = []
    for spot in spots:
        lat = as_float(spot.get("lat"))
        lng = as_float(spot.get("lng"))
        if lat is None or lng is None:
            continue
        lats.append(lat)
        lngs.append(lng)
    if not lats:
        return None
    return sum(lats) / len(lats), sum(lngs) / len(lngs)


def score_bits(spot: dict) -> dict:
    night = tonight_of(spot.get("forecast"))
    if not night:
        return {
            "has": False,
            "stars": "予報なし",
            "star_class": "",
            "points": "—",
            "weather": "予報なし",
            "best": "—",
            "cloud": "—",
            "label": "予報なし",
        }
    star = as_int(night.get("starScore"))
    points = as_int(night.get("score100"))
    cloud = as_int(night.get("cloudCover"))
    return {
        "has": True,
        "stars": stars_text(star),
        "star_class": f" score-{star}" if star else "",
        "points": "—" if points is None else f"{points}点",
        "weather": weather_of(night) or "—",
        "best": best_time_of(night) or "—",
        "cloud": "—" if cloud is None else f"{cloud}%",
        "label": night.get("label") or "",
    }


def spot_card(spot: dict, linked: bool) -> str:
    bits = score_bits(spot)
    name = esc(spot.get("name") or spot.get("id"))
    if linked:
        name_html = f'<a class="seo-spot-card__name" href="../spot/{esc(spot.get("id"))}.html">{name}</a>'
    else:
        name_html = f'<span class="seo-spot-card__name">{name}</span>'
    elevation = as_int(spot.get("elevation"))
    elevation_text = "—" if elevation is None else f"{elevation} m"
    light = spot.get("lightPollution") or "—"
    bortle = spot.get("bortle_scale")
    if bortle is None and spot.get("forecast"):
        bortle = spot["forecast"].get("bortle_scale")
    light_text = esc(light) if bortle in (None, "") else f"{esc(light)} / Bortle {esc(bortle)}"
    return f"""<li class="seo-spot-card">
      <div class="seo-spot-card__title">{name_html}<span class="seo-kicker">{esc(category_label(spot))}</span></div>
      <p class="seo-metrics"><span class="seo-score{bits['star_class']}">{esc(bits['stars'])}</span><span>{esc(bits['points'])}</span><span>{esc(bits['weather'])}</span><span>見頃 {esc(bits['best'])}</span></p>
      <p class="seo-meta">標高 {esc(elevation_text)} ／ 光害 {light_text} ／ 雲量 {esc(bits['cloud'])}</p>
      <p class="seo-card-links"><a href="{map_href(spot, zoom=12)}">地図で開く</a></p>
    </li>"""


def pref_links(current: str | None = None) -> str:
    links = []
    for name, slug in PREFECTURES:
        href = f"../pref/{slug}.html" if current is None else f"./{slug}.html"
        mark = ' aria-current="page"' if current == slug else ""
        links.append(f'<a href="{href}"{mark}>{esc(name)}</a>')
    return '<nav class="seo-pref-links" aria-label="他の都道府県">' + "".join(links) + "</nav>"


def render_prefecture(name: str, slug: str, spots: list[dict], updated_at: str, page_ids: set[str]) -> str:
    ordered = sort_spots(spots)
    forecasted = [spot for spot in ordered if tonight_of(spot.get("forecast"))]
    top = forecasted[0] if forecasted else (ordered[0] if ordered else None)
    night_date = ""
    if top and tonight_of(top.get("forecast")):
        night_date = tonight_of(top["forecast"]).get("date") or ""
    night_label = date_label(night_date) if night_date else "今夜"
    top_name = top.get("name") if top else "登録スポット"
    description = clip(
        f"{name}の{night_label}の星空指数と観測スポット一覧。"
        f"登録{len(ordered)}件、うち16日予報がある地点は{len(forecasted)}件。"
        f"雲量・月齢・光害の目安を公開。注目は{top_name}。"
    )
    title = f"【今夜の星空予報】{name}の星空指数・おすすめ観測スポット一覧｜星空予想"
    canonical = f"{SITE}/pref/{slug}.html"
    crumbs = [
        ("星空予想", f"{SITE}/"),
        (name, canonical),
    ]
    center = center_of(ordered)
    if center:
        area_href = map_href(lat=center[0], lng=center[1], zoom=8)
    else:
        area_href = "../index.html"
    cards = "\n".join(spot_card(spot, spot.get("id") in page_ids) for spot in ordered)
    if not cards:
        cards = '<li class="seo-spot-card"><p>この都道府県の登録スポットはまだありません。</p></li>'
    updated = stamp_label(updated_at)
    body = f"""
    <h1>【今夜の星空予報】{esc(name)}の星空指数</h1>
    <p class="seo-lead">{esc(name)}に登録している観測スポットの、{esc(night_label)}の星空指数です。個別ページがある地点は名前から詳細へ進めます。自動収集のみの地点は地図で開けます。</p>
    <p class="seo-updated"><time datetime="{esc(updated_at)}">{esc(updated)} 更新</time> ／ 全{len(ordered)}件（予報あり {len(forecasted)}件）</p>
    <p class="seo-actions"><a class="legal-page-btn" href="{area_href}">地図で{esc(name)}を開く</a></p>
    <ul class="seo-spot-list">
      {cards}
    </ul>
    <section class="seo-section">
      <h2>他の都道府県</h2>
      {pref_links(slug)}
    </section>
    """
    page = chrome(title, description, canonical, crumbs, body)
    # 都道府県ページ内のパンくず先頭は ../index.html にする。
    return page


def hourly_table(night: dict | None) -> str:
    hours = []
    if night:
        hours = night.get("hourlyCloud") or []
    if not hours:
        return "<p>この夜の時間帯別雲量はまだありません。直近7日以内の予報がある夜に表示します。</p>"
    rows = []
    for hour in hours:
        if isinstance(hour, (int, float)):
            rows.append(f"<tr><td>—</td><td>{esc(hour)}%</td><td>—</td><td>—</td></tr>")
            continue
        label = hour.get("hour") or "—"
        cloud = hour.get("cloudCover")
        humidity = hour.get("humidity")
        moon = "空に出ている" if hour.get("moonUp") else "地平線下"
        cloud_text = "—" if cloud is None else f"{esc(cloud)}%"
        humidity_text = "—" if humidity is None else f"{esc(humidity)}%"
        rows.append(
            f"<tr><td>{esc(label)}</td><td>{cloud_text}</td><td>{humidity_text}</td><td>{moon}</td></tr>"
        )
    return f"""<table class="seo-table">
      <caption>20時から翌3時の時間帯別雲量</caption>
      <thead><tr><th>時刻</th><th>雲量</th><th>湿度</th><th>月</th></tr></thead>
      <tbody>
        {''.join(rows)}
      </tbody>
    </table>"""


def calendar_list(forecast_spot: dict | None) -> str:
    daily = (forecast_spot or {}).get("daily") or []
    if not daily:
        return "<p>16日間の予報はまだありません。</p>"
    items = []
    for day in daily:
        weather = weather_of(day) or "—"
        star = as_int(day.get("starScore"))
        points = as_int(day.get("score100"))
        cloud = as_int(day.get("cloudCover"))
        age = day.get("moonAge")
        star_class = f" score-{star}" if star else ""
        points_text = "—" if points is None else f"{points}点"
        cloud_text = "—" if cloud is None else f"雲量{cloud}%"
        age_text = "—" if age in (None, "") else f"月齢{age}"
        items.append(
            f'<li class="seo-day{star_class}"><time datetime="{esc(day.get("date"))}">{esc(date_label(str(day.get("date") or "")))}</time>'
            f"<strong>{esc(stars_text(star))}</strong><span>{esc(points_text)}</span>"
            f"<span>{esc(weather)}</span><span>{esc(cloud_text)}</span><span>{esc(age_text)}</span></li>"
        )
    return f'<ol class="seo-cal">{"".join(items)}</ol>'


def paragraph(title: str, text: str) -> str:
    if not text:
        return ""
    return f"<section class='seo-section'><h2>{esc(title)}</h2><p>{esc(text)}</p></section>"


def render_spot(spot: dict, siblings: list[dict], updated_at: str) -> str:
    name = spot.get("name") or spot.get("id")
    pref = spot.get("prefecture") or ""
    slug = PREF_BY_NAME[pref]
    forecast_spot = spot.get("forecast") or {}
    night = tonight_of(forecast_spot)
    bits = score_bits(spot)
    night_date = (night or {}).get("date") or ""
    night_label = date_label(night_date) if night_date else "今夜"
    moon_name = (night or {}).get("moonPhaseName") or (forecast_spot.get("condition") or {}).get("moonPhase") or "—"
    moon_age = (night or {}).get("moonAge")
    moon_illum = (night or {}).get("moonIllumination")
    if moon_illum is None:
        moon_illum = (forecast_spot.get("condition") or {}).get("moonIllumination")
    elevation = as_int(spot.get("elevation"))
    light = spot.get("lightPollution") or forecast_spot.get("lightPollution") or "—"
    bortle = spot.get("bortle_scale")
    if bortle is None:
        bortle = forecast_spot.get("bortle_scale")
    title = f"{name}（{pref}）の今夜の星空指数・雲量・16日間予報｜星空予想"
    description = clip(
        f"{pref}{name}の{night_label}の星空指数は{bits['stars']}、{bits['points']}、天気は{bits['weather']}。"
        f"見頃は{bits['best']}。月相は{moon_name}。標高{elevation if elevation is not None else '—'}m、光害{light}。"
    )
    canonical = f"{SITE}/spot/{spot.get('id')}.html"
    crumbs = [
        ("星空予想", f"{SITE}/"),
        (pref, f"{SITE}/pref/{slug}.html"),
        (name, canonical),
    ]
    wind = ""
    if night and night.get("windCaution"):
        speed = night.get("windSpeed")
        speed_text = "" if speed is None else f"（最大 {speed} m/s）"
        wind = f"<p class='seo-note'>強風注意{esc(speed_text)}</p>"
    visibility = ""
    if night and night.get("visibility") not in (None, ""):
        visibility = f"<div class='stat'><dt>視程</dt><dd>{esc(night.get('visibility'))} m</dd></div>"
    moon_age_text = "—" if moon_age in (None, "") else f"{moon_age} 日"
    moon_illum_text = "—" if moon_illum in (None, "") else f"{moon_illum}%"
    light_text = esc(light) if bortle in (None, "") else f"{esc(light)} / Bortle {esc(bortle)}"
    sibling_cards = "\n".join(
        spot_card(other, True) for other in siblings if other.get("id") != spot.get("id")
    )
    if not sibling_cards:
        sibling_cards = "<li class='seo-spot-card'><p>同じ都道府県のほかの予報対象スポットはまだありません。</p></li>"
    updated = stamp_label(updated_at)
    body = f"""
    <h1>{esc(name)}の今夜の星空指数</h1>
    <p class="seo-kicker">{esc(pref)} ／ {esc(category_label(spot))} ／ {esc(night_label)}</p>
    <p class="seo-lead">{esc(description)}</p>
    <p class="seo-updated"><time datetime="{esc(updated_at)}">{esc(updated)} 更新</time></p>
    <p class="seo-actions"><a class="legal-page-btn" href="{map_href(spot, zoom=12)}">地図でこの地点を開く</a> <a class="legal-page-btn" href="../pref/{esc(slug)}.html">{esc(pref)}の一覧</a></p>
    <dl class="stats seo-stats">
      <div class="stat"><dt>星空指数</dt><dd class="seo-score{bits['star_class']}">{esc(bits['stars'])}</dd></div>
      <div class="stat"><dt>点数</dt><dd>{esc(bits['points'])}</dd></div>
      <div class="stat"><dt>天気</dt><dd>{esc(bits['weather'])}</dd></div>
      <div class="stat"><dt>見頃</dt><dd>{esc(bits['best'])}</dd></div>
      <div class="stat"><dt>平均雲量</dt><dd>{esc(bits['cloud'])}</dd></div>
      <div class="stat"><dt>判定</dt><dd>{esc(bits['label'] or '—')}</dd></div>
      <div class="stat"><dt>月相</dt><dd>{esc(moon_name)}</dd></div>
      <div class="stat"><dt>月齢</dt><dd>{esc(moon_age_text)}</dd></div>
      <div class="stat"><dt>月明かり</dt><dd>{esc(moon_illum_text)}</dd></div>
      <div class="stat"><dt>標高</dt><dd>{'—' if elevation is None else esc(str(elevation) + ' m')}</dd></div>
      <div class="stat"><dt>光害</dt><dd>{light_text}</dd></div>
      {visibility}
    </dl>
    {wind}
    <section class="seo-section">
      <h2>時間帯別の雲量</h2>
      {hourly_table(night)}
    </section>
    <section class="seo-section">
      <h2>16日間の星空予報</h2>
      {calendar_list(forecast_spot)}
    </section>
    {paragraph('スポットの概要', spot.get('overview') or spot.get('description') or '')}
    {paragraph('開けている方角', spot.get('viewDirection') or '')}
    {paragraph('光害と周辺', spot.get('surroundings') or '')}
    {paragraph('現地の注意点', spot.get('accessNotes') or spot.get('notes') or '')}
    <section class="seo-section">
      <h2>{esc(pref)}のほかの観測スポット</h2>
      <ul class="seo-spot-list">{sibling_cards}</ul>
    </section>
    <section class="seo-section">
      <h2>都道府県から探す</h2>
      {pref_links(None)}
    </section>
    """
    page = chrome(title, description, canonical, crumbs, body)
    return page


def write_pages(directory: Path, pages: dict[str, str]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    keep = set(pages)
    for name, content in pages.items():
        path = directory / name
        path.write_text(content, encoding="utf-8", newline="\n")
    for path in directory.glob("*.html"):
        if path.name not in keep:
            path.unlink()


def write_sitemap(updated_at: str, pref_slugs: list[str], spot_ids: list[str]) -> None:
    lastmod = (updated_at or "")[:10]
    urls = [f"{SITE}/", f"{SITE}/privacy.html"]
    urls.extend(f"{SITE}/pref/{slug}.html" for slug in pref_slugs)
    urls.extend(f"{SITE}/spot/{spot_id}.html" for spot_id in spot_ids)
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for url in urls:
        lines.append("  <url>")
        lines.append(f"    <loc>{esc(url)}</loc>")
        if lastmod:
            lines.append(f"    <lastmod>{esc(lastmod)}</lastmod>")
        lines.append("  </url>")
    lines.append("</urlset>")
    (ROOT / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (ROOT / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\nSitemap: https://starry-forecast.com/sitemap.xml\n",
        encoding="utf-8",
        newline="\n",
    )


def main() -> int:
    catalog, page_spots, updated_at = load_catalog()
    grouped = group_by_prefecture(catalog)
    page_ids = {spot["id"] for spot in page_spots}
    by_pref_pages: dict[str, list[dict]] = {name: [] for name, _slug in PREFECTURES}
    for spot in page_spots:
        by_pref_pages[spot["prefecture"]].append(spot)

    pref_pages = {}
    for name, slug in PREFECTURES:
        pref_pages[f"{slug}.html"] = render_prefecture(name, slug, grouped[name], updated_at, page_ids)
    spot_pages = {}
    for spot in page_spots:
        siblings = sort_spots(by_pref_pages[spot["prefecture"]])
        spot_pages[f"{spot['id']}.html"] = render_spot(spot, siblings, updated_at)

    write_pages(PREF_DIR, pref_pages)
    write_pages(SPOT_DIR, spot_pages)
    write_sitemap(updated_at, [slug for _name, slug in PREFECTURES], [spot["id"] for spot in page_spots])
    print(f"pref {len(pref_pages)} / spot {len(spot_pages)} / catalog {len(catalog)} / updated {updated_at}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
