#!/usr/bin/env python3
"""今夜の星空予報カード（1200x630 PNG）を描く。"""

from __future__ import annotations

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from city_forecast import SCORE_CYAN, SCORE_GOLD, NightReport

CARD_SIZE = (1200, 630)
OUTPUT_NAME = "nightly_card.png"

BG_TOP = (7, 11, 20)
BG_BOTTOM = (16, 28, 58)
PANEL = (16, 27, 48)
WHITE = (238, 242, 248)
MUTED = (147, 160, 181)
GOLD = (230, 195, 92)
GOLD_SCORE = (0xFA, 0xCC, 0x15)
CYAN_SCORE = (0x38, 0xBD, 0xF8)
GRAY_SCORE = (0x94, 0xA3, 0xB8)
PRECIP_COLOR = (0x60, 0xA5, 0xFA)
FOG_COLOR = (0x93, 0xC5, 0xFD)
WIND_COLOR = (0xFD, 0xBA, 0x74)

FONT_DIR = Path(__file__).resolve().parent / "fonts"

SYSTEM_BOLD = [
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc"),
    Path(r"C:\Windows\Fonts\meiryob.ttc"),
    Path(r"C:\Windows\Fonts\YuGothB.ttc"),
]
SYSTEM_REGULAR = [
    Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"),
    Path("/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc"),
    Path(r"C:\Windows\Fonts\meiryo.ttc"),
    Path(r"C:\Windows\Fonts\YuGothM.ttc"),
    Path(r"C:\Windows\Fonts\msgothic.ttc"),
]

_FACE: dict[bool, tuple[Path, int]] = {}


def score_color(score: int) -> tuple[int, int, int]:
    if score >= SCORE_GOLD:
        return GOLD_SCORE
    if score >= SCORE_CYAN:
        return CYAN_SCORE
    return GRAY_SCORE


def _is_bold_file(path: Path) -> bool:
    stem = path.stem.lower()
    name = path.name.lower()
    return "bold" in stem or name in {"meiryob.ttc", "yugothb.ttc"}


def _repo_fonts() -> list[Path]:
    if not FONT_DIR.is_dir():
        return []
    files = []
    for path in sorted(FONT_DIR.iterdir()):
        if path.suffix.lower() in {".otf", ".ttf", ".ttc", ".otc"} and not path.name.startswith("."):
            files.append(path)
    return files


def _linux_noto() -> list[Path]:
    root = Path("/usr/share/fonts")
    if not root.is_dir():
        return []
    found: list[Path] = []
    for pattern in ("NotoSansCJK*.ttc", "NotoSansCJK*.otf", "NotoSansJP*.otf", "NotoSansJP*.ttf"):
        found.extend(root.rglob(pattern))
    return found


def _candidates(bold: bool) -> list[Path]:
    repo = _repo_fonts()
    bold_repo = [path for path in repo if _is_bold_file(path)]
    regular_repo = [path for path in repo if not _is_bold_file(path)]
    system_bold = [path for path in SYSTEM_BOLD if path.is_file()]
    system_regular = [path for path in SYSTEM_REGULAR if path.is_file()]
    discovered = [path for path in _linux_noto() if path.is_file()]
    discovered_bold = [path for path in discovered if _is_bold_file(path)]
    discovered_regular = [path for path in discovered if not _is_bold_file(path)]
    if bold:
        ordered = bold_repo + system_bold + discovered_bold + regular_repo + system_regular + discovered_regular
    else:
        ordered = regular_repo + system_regular + discovered_regular + bold_repo + system_bold + discovered_bold
    unique: list[Path] = []
    seen: set[str] = set()
    for path in ordered:
        key = str(path).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _open_face(path: Path, size: int) -> tuple[ImageFont.FreeTypeFont, int]:
    if path.suffix.lower() not in {".ttc", ".otc"}:
        return ImageFont.truetype(str(path), size=size), 0

    fallback: tuple[ImageFont.FreeTypeFont, int] | None = None
    for index in range(12):
        try:
            font = ImageFont.truetype(str(path), size=size, index=index)
        except (OSError, ValueError):
            break
        family = " ".join(font.getname()).lower()
        if fallback is None:
            fallback = (font, index)
        if any(token in family for token in ("jp", "japanese", "meiryo", "gothic", "yu gothic", "ms gothic")):
            return font, index
    if fallback is None:
        raise OSError(f"フォントを開けません: {path}")
    return fallback


def _choose_face(bold: bool) -> tuple[Path, int]:
    if bold in _FACE:
        return _FACE[bold]
    errors: list[str] = []
    for path in _candidates(bold):
        try:
            _font, index = _open_face(path, 32)
        except (OSError, ValueError) as exc:
            errors.append(f"{path}: {exc}")
            continue
        _FACE[bold] = (path, index)
        return path, index
    detail = "\n".join(errors[:6])
    raise RuntimeError(
        "日本語フォントが見つかりません。"
        f" {FONT_DIR} に NotoSansJP-Regular.otf と NotoSansJP-Bold.otf を置くか、"
        "Windows の meiryo.ttc / msgothic.ttc、または Ubuntu の fonts-noto-cjk を用意してください。"
        + (f"\n{detail}" if detail else "")
    )


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    path, index = _choose_face(bold)
    if path.suffix.lower() in {".ttc", ".otc"}:
        return ImageFont.truetype(str(path), size=size, index=index)
    return ImageFont.truetype(str(path), size=size)


def font_description() -> str:
    regular, regular_index = _choose_face(False)
    bold, bold_index = _choose_face(True)
    return f"{regular}#{regular_index} / bold {bold}#{bold_index}"


def _text_width(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    box = draw.textbbox((0, 0), text, font=font)
    return box[2] - box[0]


def weather_text_color(weather: str) -> tuple[int, int, int] | None:
    if weather in {"雨", "雪"}:
        return PRECIP_COLOR
    if weather == "霧":
        return FOG_COLOR
    return None


def _clock_label(value: str | None) -> str:
    if not value or ":" not in value:
        return ""
    return f"{int(value.split(':')[0])}時"


def _panel_detail(city: dict) -> tuple[str, tuple[int, int, int] | None]:
    start = _clock_label(city.get("best_time_start"))
    end = _clock_label(city.get("best_time_end"))
    bits = []
    if start and end:
        bits.append(f"{start}〜{end}")
    if city.get("wind_caution"):
        bits.append("強風注意")
    if bits:
        return "・".join(bits), WIND_COLOR if city.get("wind_caution") else None
    return city.get("label") or "", None


def _mix(a: tuple[int, int, int], b: tuple[int, int, int], ratio: float) -> tuple[int, int, int]:
    return tuple(int(a[i] * (1 - ratio) + b[i] * ratio) for i in range(3))


def _gradient(size: tuple[int, int]) -> Image.Image:
    width, height = size
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3))
        draw.line([(0, y), (width, y)], fill=color)
    return image


def _paint_sky(base: Image.Image) -> Image.Image:
    overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
    shapes = ImageDraw.Draw(overlay)
    shapes.ellipse((-180, 80, 820, 460), fill=(56, 78, 140, 28))
    shapes.ellipse((520, -80, 1320, 300), fill=(36, 52, 110, 34))
    image = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(image)
    rng = random.Random(42)
    for _ in range(110):
        x = rng.randrange(0, base.width)
        y = rng.randrange(0, base.height)
        radius = 1 if rng.random() < 0.82 else 2
        shade = rng.choice([(255, 255, 255), (226, 232, 240), (191, 219, 254)])
        draw.ellipse((x, y, x + radius, y + radius), fill=shade)
    for cx, cy, size in ((92, 36, 5), (1040, 28, 4), (980, 600, 4)):
        draw.line([(cx - size, cy), (cx + size, cy)], fill=(255, 255, 255), width=1)
        draw.line([(cx, cy - size), (cx, cy + size)], fill=(255, 255, 255), width=1)
    return image


def _header(draw: ImageDraw.ImageDraw, report: NightReport) -> None:
    month, day = (int(part) for part in report["date"].split("-")[1:])
    title = f"{month}月{day}日({report['weekday']}) 今夜の星空予報"
    moon = f"月齢 {report['moon_age']:.1f}・{report['moon_phase_name']}"
    title_font = load_font(34, bold=True)
    moon_font = load_font(22, bold=False)
    if _text_width(draw, title, title_font) > 760:
        title_font = load_font(30, bold=True)
    title_x = 58
    title_y = 36
    draw.polygon([(30, 52), (40, 42), (50, 52), (40, 62)], fill=GOLD)
    draw.text((title_x, title_y), title, font=title_font, fill=WHITE)
    moon_w = _text_width(draw, moon, moon_font)
    draw.text((CARD_SIZE[0] - 36 - moon_w, 42), moon, font=moon_font, fill=GOLD)
    draw.line([(32, 96), (CARD_SIZE[0] - 32, 96)], fill=(230, 195, 92), width=1)


def _panels(draw: ImageDraw.ImageDraw, report: NightReport) -> None:
    cities = report["cities"]
    if len(cities) != 8:
        raise RuntimeError(f"都市数が8ではありません: {len(cities)}")
    best = max(city["score"] for city in cities)
    left, right = 32, CARD_SIZE[0] - 32
    top, bottom = 112, 578
    gap_x, gap_y = 14, 10
    cols, rows = 2, 4
    panel_w = (right - left - gap_x) // cols
    panel_h = (bottom - top - gap_y * (rows - 1)) // rows
    name_font = load_font(30, bold=True)
    meta_font = load_font(20, bold=False)
    label_font = load_font(16, bold=False)
    score_font = load_font(36, bold=True)

    for index, city in enumerate(cities):
        col = index % cols
        row = index // cols
        x = left + col * (panel_w + gap_x)
        y = top + row * (panel_h + gap_y)
        color = score_color(city["score"])
        emphasize = city["score"] == best
        border = color if emphasize else _mix(PANEL, color, 0.72)
        draw.rounded_rectangle(
            (x, y, x + panel_w, y + panel_h),
            radius=16,
            fill=PANEL,
            outline=border,
            width=3 if emphasize else 2,
        )
        draw.rounded_rectangle((x + 14, y + 18, x + 20, y + panel_h - 18), radius=3, fill=color)
        text_x = x + 32
        draw.text((text_x, y + 16), city["name"], font=name_font, fill=WHITE)
        weather_name = city.get("weather") or ""
        weather = f"{weather_name}・雲量 {city['cloud_cover']}%"
        weather_fill = weather_text_color(weather_name) or MUTED
        draw.text((text_x, y + 54), weather, font=meta_font, fill=weather_fill)
        detail, detail_color = _panel_detail(city)
        max_label = panel_w - 180
        if detail and _text_width(draw, detail, label_font) <= max_label:
            fill = detail_color or _mix(MUTED, color, 0.35)
            draw.text((text_x, y + 82), detail, font=label_font, fill=fill)
        score_text = f"{city['score']}点"
        draw.text(
            (x + panel_w - 22, y + panel_h / 2),
            score_text,
            font=score_font,
            fill=color,
            anchor="rm",
        )


def _footer(draw: ImageDraw.ImageDraw) -> None:
    font = load_font(16, bold=False)
    domain_font = load_font(18, bold=True)
    items = (
        (GOLD_SCORE, "80点以上"),
        (CYAN_SCORE, "50〜79点"),
        (GRAY_SCORE, "49点以下"),
    )
    x = 36
    y = 596
    for color, label in items:
        draw.ellipse((x, y + 4, x + 10, y + 14), fill=color)
        draw.text((x + 16, y), label, font=font, fill=MUTED)
        x += 16 + _text_width(draw, label, font) + 22
    domain = "starry-forecast.com"
    domain_w = _text_width(draw, domain, domain_font)
    draw.text((CARD_SIZE[0] - 36 - domain_w, 592), domain, font=domain_font, fill=WHITE)


def render_card(report: NightReport) -> Image.Image:
    image = _paint_sky(_gradient(CARD_SIZE))
    draw = ImageDraw.Draw(image)
    _header(draw, report)
    _panels(draw, report)
    _footer(draw)
    return image


def generate_card(report: NightReport, output_path: Path | None = None) -> Path:
    path = Path(output_path) if output_path else Path(__file__).resolve().parent / OUTPUT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    image = render_card(report)
    if image.size != CARD_SIZE:
        raise RuntimeError(f"カードサイズが不正です: {image.size}")
    image.save(path, format="PNG", optimize=True)
    return path
