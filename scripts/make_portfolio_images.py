"""Builds 4 portfolio images (1280×720) from the screenshots in docs/.

Run from the project folder after the real screenshots are in docs/ (docs/README.md
lists them):
    .venv\\Scripts\\python.exe -m scripts.make_portfolio_images

Each image: the lavender background of the banner, a large Russian caption and 1 to 3
screenshots with rounded corners and a soft shadow. Output goes to portfolio/ (ignored
by git). A slide whose screenshots are missing is skipped and named in the output.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from bot.config import PROJECT_ROOT
from scripts.make_banner import TITLE_COLOR, gradient, load_font

SIZE = (1280, 720)
MARGIN = 64  # left and right edge of the content
CAPTION_TOP = 52
CAPTION_FONT_SIZE = 54
CAPTION_MIN_FONT_SIZE = 36
SHOTS_TOP = 160  # screenshots area: from here to the bottom margin
SHOTS_BOTTOM_MARGIN = 40
GAP = 44  # between screenshots
CORNER_RADIUS = 18
SHADOW_OFFSET = (0, 12)
SHADOW_BLUR = 18
SHADOW_ALPHA = 70  # 0..255
WIDE_RATIO = 1.2  # wider than tall by this much: a sheet screenshot
CASCADE_SHARE = (0.74, 0.8)  # wide screenshots overlap; each gets this share of the area
CAPTION_FONTS = ("seguisb.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf")


@dataclass(frozen=True, slots=True)
class Slide:
    file_name: str
    caption: str
    screenshots: tuple[str, ...]


SLIDES = (
    Slide(
        "01-client-books.png",
        "Клиент записывается сам за 30 секунд",
        ("01-start.png", "02-time-slots.png", "03-confirm.png"),
    ),
    Slide(
        "02-admin-confirms.png",
        "Администратор подтверждает в один клик",
        ("04-admin-card.png", "04b-confirmed.png"),  # the group card, then the client's chat
    ),
    Slide(
        "03-google-sheet.png",
        "Все записи сразу в Google Таблице",
        ("05-sheet-records.png", "06-summary-chart.png"),
    ),
    Slide(
        "04-reminders-reviews-stats.png",
        "Напоминания, отзывы и статистика",
        ("08-reminder.png", "09-low-rating-alert.png", "07-stats.png"),
    ),
)


# --- layout ---


def fit_sizes(sizes: Sequence[tuple[int, int]], area: tuple[int, int], gap: int) -> list[tuple[int, int]]:
    """Each screenshot gets an equal column of the area; aspect ratio is kept, never enlarged."""
    width, height = area
    column = (width - gap * (len(sizes) - 1)) / len(sizes)
    fitted = []
    for w, h in sizes:
        scale = min(column / w, height / h, 1.0)
        fitted.append((max(1, round(w * scale)), max(1, round(h * scale))))
    return fitted


def is_wide(sizes: Sequence[tuple[int, int]]) -> bool:
    return len(sizes) > 1 and all(w > h * WIDE_RATIO for w, h in sizes)


def cascade_boxes(
    sizes: Sequence[tuple[int, int]], area: tuple[int, int]
) -> list[tuple[int, int, int, int]]:
    """Wide screenshots: larger, overlapping from the top left to the bottom right. (x, y, w, h)."""
    box = (area[0] * CASCADE_SHARE[0], area[1] * CASCADE_SHARE[1])
    fitted = [fit_sizes([size], (round(box[0]), round(box[1])), 0)[0] for size in sizes]
    steps = len(sizes) - 1
    boxes = []
    for i, (w, h) in enumerate(fitted):
        x = round((area[0] - w) * i / steps)
        y = round((area[1] - h) * i / steps)
        boxes.append((x, y, w, h))
    return boxes


def row_boxes(
    sizes: Sequence[tuple[int, int]], area: tuple[int, int]
) -> list[tuple[int, int, int, int]]:
    """Phone screenshots: side by side, centered. (x, y, w, h) inside the area."""
    fitted = fit_sizes(sizes, area, GAP)
    x = (area[0] - sum(w for w, _ in fitted) - GAP * (len(fitted) - 1)) // 2
    boxes = []
    for w, h in fitted:
        boxes.append((x, (area[1] - h) // 2, w, h))
        x += w + GAP
    return boxes


def _rounded_mask(size: tuple[int, int], radius: int) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=radius, fill=255)
    return mask


def _paste_with_shadow(canvas: Image.Image, shot: Image.Image, position: tuple[int, int]) -> None:
    x, y = position
    radius = min(CORNER_RADIUS, shot.width // 4, shot.height // 4)
    mask = _rounded_mask(shot.size, radius)
    pad = SHADOW_BLUR * 3
    shadow = Image.new("L", (shot.width + pad * 2, shot.height + pad * 2), 0)
    shadow.paste(mask.point(lambda v: v * SHADOW_ALPHA // 255), (pad, pad))
    shadow = shadow.filter(ImageFilter.GaussianBlur(SHADOW_BLUR))
    dx, dy = SHADOW_OFFSET
    canvas.paste(Image.new("RGB", shadow.size, (40, 24, 72)), (x - pad + dx, y - pad + dy), shadow)
    canvas.paste(shot, (x, y), mask)


def _caption_font(text: str, max_width: int, override: str | None) -> ImageFont.FreeTypeFont:
    size = CAPTION_FONT_SIZE
    while True:
        font = load_font(CAPTION_FONTS, size, override)
        if font.getlength(text) <= max_width or size <= CAPTION_MIN_FONT_SIZE:
            return font
        size -= 2


def _draw_caption(canvas: Image.Image, text: str, font_override: str | None) -> None:
    draw = ImageDraw.Draw(canvas)
    font = _caption_font(text, SIZE[0] - MARGIN * 2, font_override)
    left = (SIZE[0] - font.getlength(text)) / 2
    draw.text((left, CAPTION_TOP), text, font=font, fill=TITLE_COLOR)


def render(slide: Slide, shots: Sequence[Image.Image], font_override: str | None = None) -> Image.Image:
    canvas = gradient(SIZE)
    _draw_caption(canvas, slide.caption, font_override)
    area = (SIZE[0] - MARGIN * 2, SIZE[1] - SHOTS_TOP - SHOTS_BOTTOM_MARGIN)
    sizes = [s.size for s in shots]
    boxes = cascade_boxes(sizes, area) if is_wide(sizes) else row_boxes(sizes, area)
    for shot, (x, y, w, h) in zip(shots, boxes, strict=True):
        resized = shot.convert("RGB").resize((w, h), Image.Resampling.LANCZOS)
        _paste_with_shadow(canvas, resized, (MARGIN + x, SHOTS_TOP + y))
    return canvas


# --- files ---


def missing_screenshots(slide: Slide, docs: Path) -> list[str]:
    return [name for name in slide.screenshots if not (docs / name).is_file()]


def build(docs: Path, out: Path, font_override: str | None = None) -> tuple[list[Path], list[str]]:
    """Writes every slide whose screenshots exist. Returns (saved files, missing screenshots)."""
    saved: list[Path] = []
    missing: list[str] = []
    for slide in SLIDES:
        absent = missing_screenshots(slide, docs)
        if absent:
            missing.extend(absent)
            continue
        shots = []
        for name in slide.screenshots:
            with Image.open(docs / name) as image:
                shots.append(image.convert("RGB"))
        out.mkdir(parents=True, exist_ok=True)
        path = out / slide.file_name
        render(slide, shots, font_override).save(path, optimize=True)
        saved.append(path)
    return saved, missing


def run() -> None:
    parser = argparse.ArgumentParser(description="Build 1280x720 portfolio images from docs/ screenshots.")
    parser.add_argument("--docs", type=Path, default=PROJECT_ROOT / "docs", help="screenshots folder")
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "portfolio", help="output folder")
    parser.add_argument("--font", help="a .ttf for the captions (default: Segoe UI Semibold)")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    saved, missing = build(args.docs, args.out, args.font)
    for path in saved:
        print(f"Saved {path.name}")
    if missing:
        print("Missing screenshots (their images were skipped): " + ", ".join(missing))
        sys.exit(1)


if __name__ == "__main__":
    run()
