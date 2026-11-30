#!/usr/bin/env python3
"""星空予報カードを、URLなしの本投稿と自己リプライの2段でXへ出す。"""

from __future__ import annotations

import os
from pathlib import Path

from city_forecast import SCORE_CYAN, SCORE_GOLD, NightReport

SITE_URL = "https://starry-forecast.com/"
REQUIRED_ENV = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")


def _hour_ja(value: str | None) -> str:
    if not value or ":" not in value:
        return ""
    return f"{int(value.split(':')[0])}時"


def _advice(city: dict) -> str:
    parts: list[str] = []
    weather = city.get("weather") or ""
    start = _hour_ja(city.get("best_time_start"))
    end = _hour_ja(city.get("best_time_end"))
    if start and end and weather not in {"雨", "雪", "霧"}:
        parts.append(f"{city['name']}は{start}〜{end}が狙い目")
    if city.get("wind_caution"):
        parts.append("風が強いので三脚の固定に注意")
    if weather == "雪":
        parts.append("雪と冷え込みに備えて")
    elif weather == "雨":
        parts.append("雨の時間があり星は厳しめ")
    elif weather == "霧":
        parts.append("霧で見通しが落ちる時間あり")
    elif city.get("visibility") is not None and int(city["visibility"]) < 10000:
        parts.append("視程が短めです")
    return "。".join(parts)


def build_thread_text(report: NightReport) -> tuple[str, str]:
    """1投稿目（URLなし）と、自己リプライ用のサイト案内を返す。"""
    cities = report["cities"]
    if not cities:
        raise RuntimeError("投稿対象の都市がありません")
    best_score = max(city["score"] for city in cities)
    leaders = [city for city in cities if city["score"] == best_score][:3]
    names = "・".join(city["name"] for city in leaders)
    lead = leaders[0]
    weather = lead.get("weather") or ""
    best_cloud = min(city["cloud_cover"] for city in leaders)

    illum = int(report["moon_illumination"])
    phase = str(report["moon_phase_name"])
    bright_moon = illum >= 70 or phase in {"満月", "十三夜", "十八夜"}

    if weather in {"雨", "雪", "霧"}:
        hook = f"☔今夜の【{names}】は{weather}の時間があります。（星空指数 {best_score}点）"
    elif best_score >= SCORE_GOLD:
        hook = f"✨今夜は【{names}】などで絶好の天体観測日和！（星空指数 {best_score}点）"
    elif best_score >= SCORE_CYAN:
        hook = f"🌃今夜の星空は【{names}】が狙い目です。（星空指数 {best_score}点）"
    elif best_cloud <= 40:
        hook = f"🌙今夜は月明かりが重めです。8都市では【{names}】が最も高い星空指数（{best_score}点）です。"
    else:
        hook = f"☁️今夜は雲が多めです。8都市では【{names}】が最も高い星空指数（{best_score}点）です。"

    moon = f"月齢{report['moon_age']:.1f}・{phase}"
    advice = _advice(lead)
    if advice:
        sky = advice
    elif best_score >= SCORE_GOLD and best_cloud <= 40:
        sky = "雲が薄く、星が狙いやすい夜です。"
    elif bright_moon and best_cloud <= 40:
        sky = "雲は薄めですが、月明かりに注意です。"
    elif bright_moon:
        sky = "月明かりが強めです。明るい星を中心にどうぞ。"
    elif best_cloud <= 25:
        sky = "雲は薄めです。月の位置も見てみてください。"
    elif best_cloud <= 60:
        sky = "薄い雲の切れ間を見てみてください。"
    else:
        sky = "雲の多さを見て、無理のない範囲でどうぞ。"

    text = f"{hook}\n{moon}。{sky}\n#星空予報 #天体観測"
    if len(text) > 180:
        text = f"{hook}\n{moon}。{sky}"
    if len(text) > 180:
        text = f"{hook}\n{moon}。"
    if "http://" in text or "https://" in text or "starry-forecast.com" in text:
        raise RuntimeError("1投稿目に外部URLが含まれています")

    reply = f"全国の観測スポットと16日予報はこちら\n{SITE_URL}"
    return text, reply


def _credentials() -> dict[str, str]:
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            "X APIの環境変数が未設定です: " + ", ".join(missing)
        )
    return {name: os.environ[name] for name in REQUIRED_ENV}


def _tweet_id(response) -> str:
    data = getattr(response, "data", None)
    if data is None:
        raise RuntimeError("X APIから投稿IDが返りませんでした")
    if isinstance(data, dict):
        return str(data["id"])
    return str(data.id)


def _create_tweet(client, **kwargs):
    try:
        return client.create_tweet(**kwargs)
    except TypeError:
        media_ids = kwargs.pop("media_ids", None)
        reply_to = kwargs.pop("in_reply_to_tweet_id", None)
        if media_ids is not None:
            kwargs["media"] = {"media_ids": [str(media_id) for media_id in media_ids]}
        if reply_to is not None:
            kwargs["reply"] = {"in_reply_to_tweet_id": str(reply_to)}
        return client.create_tweet(**kwargs)


def publish_thread(text: str, reply: str, image_path: Path) -> dict[str, str]:
    """画像付きの1投稿目を出し、その自己リプライでサイトURLを出す。"""
    if "http://" in text or "https://" in text or "starry-forecast.com" in text:
        raise RuntimeError("1投稿目に外部URLは載せません")
    path = Path(image_path)
    if not path.is_file():
        raise RuntimeError(f"投稿画像がありません: {path}")

    import tweepy

    creds = _credentials()
    auth = tweepy.OAuth1UserHandler(
        creds["X_API_KEY"],
        creds["X_API_SECRET"],
        creds["X_ACCESS_TOKEN"],
        creds["X_ACCESS_SECRET"],
    )
    api = tweepy.API(auth)
    media = api.media_upload(filename=str(path), media_category="tweet_image")
    media_id = getattr(media, "media_id", None)
    if media_id is None:
        raise RuntimeError("画像アップロード後の media_id がありません")

    client = tweepy.Client(
        consumer_key=creds["X_API_KEY"],
        consumer_secret=creds["X_API_SECRET"],
        access_token=creds["X_ACCESS_TOKEN"],
        access_token_secret=creds["X_ACCESS_SECRET"],
    )
    root = _create_tweet(client, text=text, media_ids=[str(media_id)])
    root_id = _tweet_id(root)
    reply_response = _create_tweet(client, text=reply, in_reply_to_tweet_id=root_id)
    return {"tweet_id": root_id, "reply_id": _tweet_id(reply_response)}
