#!/usr/bin/env python3
"""主要8都市の今夜の星空予報を画像化し、Xへスレッド投稿する。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

BOT_DIR = Path(__file__).resolve().parent
ROOT = BOT_DIR.parent
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from card_generator import font_description, generate_card  # noqa: E402
from city_forecast import fetch_city_report, log  # noqa: E402
from x_publisher import build_thread_text, publish_thread  # noqa: E402


def _write_preview(text: str, reply: str) -> Path:
    path = BOT_DIR / "nightly_post.txt"
    body = f"[1投稿目]\n{text}\n\n[2投稿目・自己リプライ]\n{reply}\n"
    path.write_text(body, encoding="utf-8", newline="\n")
    return path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="主要8都市の今夜の星空予報をXへ投稿します。")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Xへ投稿せず、nightly_card.png と投稿予定テキストだけを出力します。",
    )
    args = parser.parse_args(argv)

    report = fetch_city_report()
    log(f"データ源: {report['source']} / {report['date']}({report['weekday']})")
    log(f"フォント: {font_description()}")
    image_path = generate_card(report, BOT_DIR / "nightly_card.png")
    text, reply = build_thread_text(report)
    preview_path = _write_preview(text, reply)

    log(f"画像: {image_path}")
    log(f"投稿文: {preview_path}")
    log("--- 1投稿目 ---")
    log(text)
    log("--- 2投稿目 ---")
    log(reply)

    if args.dry_run:
        log("dry-run: Xへの投稿はスキップしました")
        return 0

    result = publish_thread(text, reply, image_path)
    log(f"投稿しました tweet={result['tweet_id']} reply={result['reply_id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
