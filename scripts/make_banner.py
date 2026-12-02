"""Draws the /start banner (1280×640) and the bot avatar (640×640).

Run from the project folder:
    .venv\\Scripts\\python.exe -m scripts.make_banner
    .venv\\Scripts\\python.exe -m scripts.make_banner --title-font "C:/path/Font.ttf"

Output paths come from config.yaml (`assets.banner`, `assets.avatar`). Everything is drawn
here: a lavender gradient, lavender sprigs and the salon name. No photos, people or logos.
Fonts are looked up by file name in the system font folders (Georgia and Segoe UI on
Windows, DejaVu on Linux), so the script has no absolute paths.
"""

from __future__ import annotations

import argparse
import math
import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from bot.config import load_config

BANNER_SIZE = (1280, 640)
AVATAR_SIZE = (640, 640)
SCALE = 2  # drawn twice as large, then scaled down: smooth edges
SUBTITLE = "Онлайн-запись за 30 секунд"
RANDOM_SEED = 7

TITLE_FONTS = ("georgia.ttf", "Georgia.ttf", "DejaVuSerif.ttf")
TEXT_FONTS = ("segoeui.ttf", "SegoeUI.ttf", "DejaVuSans.ttf")

# Colors (RGB)
BACKGROUND_TOP = (247, 243, 252)
BACKGROUND_BOTTOM = (221, 208, 240)
GLOW = (255, 255, 255)
TITLE_COLOR = (74, 52, 112)
SUBTITLE_COLOR = (98, 82, 132)
ACCENT = (150, 120, 200)
STEM = (112, 140, 104)
LEAF = (140, 166, 128)
BUDS = ((126, 94, 186), (146, 112, 204), (168, 138, 218), (110, 80, 168), (186, 160, 228))

Point = tuple[float, float]
Color = tuple[int, int, int]


@dataclass(frozen=True, slots=True)
class Sprig:
    base: Point  # bottom of the stem
    length: float
    angle: float  # degrees from vertical, positive leans right
    bend: float  # sideways curve, share of the length
    buds: int


# --- drawing helpers ---


def load_font(names: Sequence[str], size: int, override: str | None) -> ImageFont.FreeTypeFont:
    for name in ([override] if override else []) + list(names):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    raise SystemExit(f"No font found ({', '.join(names)}). Pass a .ttf file with --title-font/--text-font.")


def gradient(size: tuple[int, int]) -> Image.Image:
    """Diagonal lavender gradient with a soft light spot at the top left."""
    width, height = size
    down = Image.linear_gradient("L").resize(size)  # 0 at the top, 255 at the bottom
    across = Image.linear_gradient("L").transpose(Image.Transpose.TRANSPOSE).resize(size)
    diagonal = Image.blend(across, down, height / (width + height))
    image = Image.composite(
        Image.new("RGB", size, BACKGROUND_BOTTOM), Image.new("RGB", size, BACKGROUND_TOP), diagonal
    )
    glow = Image.new("L", size, 0)
    ImageDraw.Draw(glow).ellipse((-width * 0.2, -height * 0.5, width * 0.6, height * 0.7), fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(width / 8))
    return Image.composite(Image.new("RGB", size, GLOW), image, glow)


def _bezier(start: Point, control: Point, end: Point, t: float) -> Point:
    u = 1 - t
    return (
        u * u * start[0] + 2 * u * t * control[0] + t * t * end[0],
        u * u * start[1] + 2 * u * t * control[1] + t * t * end[1],
    )


def _ellipse(center: Point, radii: Point, angle: float, steps: int = 24) -> list[Point]:
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    points = []
    for index in range(steps):
        t = 2 * math.pi * index / steps
        x, y = radii[0] * math.cos(t), radii[1] * math.sin(t)
        points.append((center[0] + x * cos_a - y * sin_a, center[1] + x * sin_a + y * cos_a))
    return points


def _leaf(draw: ImageDraw.ImageDraw, base: Point, length: float, angle: float, width: float) -> None:
    tip = (base[0] + math.sin(angle) * length, base[1] - math.cos(angle) * length)
    side = (math.cos(angle) * width, math.sin(angle) * width)
    middle = ((base[0] + tip[0]) / 2, (base[1] + tip[1]) / 2)
    points = [base, (middle[0] + side[0], middle[1] + side[1]), tip, (middle[0] - side[0], middle[1] - side[1])]
    draw.polygon(points, fill=LEAF)


def _sprig(draw: ImageDraw.ImageDraw, sprig: Sprig, rng: random.Random, unit: float) -> None:
    lean = math.radians(sprig.angle)
    end = (sprig.base[0] + math.sin(lean) * sprig.length, sprig.base[1] - math.cos(lean) * sprig.length)
    middle = ((sprig.base[0] + end[0]) / 2, (sprig.base[1] + end[1]) / 2)
    control = (middle[0] + sprig.bend * sprig.length, middle[1])
    stem = [_bezier(sprig.base, control, end, i / 60) for i in range(61)]
    draw.line(stem, fill=STEM, width=max(2, round(unit * 2.2)), joint="curve")
    _leaf(draw, stem[14], sprig.length * 0.22, lean - 0.5, unit * 2.6)
    _leaf(draw, stem[22], sprig.length * 0.18, lean + 0.55, unit * 2.2)
    for index in range(sprig.buds):
        t = 0.45 + 0.55 * index / max(1, sprig.buds - 1)
        point = _bezier(sprig.base, control, end, t)
        size = unit * (9 - 4.5 * t)
        for side in (-1, 1):
            offset = side * size * 0.75
            center = (point[0] + offset * math.cos(lean), point[1] + offset * math.sin(lean))
            tilt = lean + side * 0.5 + rng.uniform(-0.15, 0.15)
            draw.polygon(_ellipse(center, (size * 0.62, size), tilt), fill=rng.choice(BUDS))
    draw.polygon(_ellipse(end, (unit * 2.6, unit * 4.2), lean), fill=BUDS[0])


def _bouquet(draw: ImageDraw.ImageDraw, sprigs: Sequence[Sprig], unit: float) -> None:
    rng = random.Random(RANDOM_SEED)
    for sprig in sprigs:
        _sprig(draw, sprig, rng, unit)


def _render(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    return image.resize(size, Image.Resampling.LANCZOS)


# --- the two pictures ---


def banner(title_font: str | None, text_font: str | None, name: str) -> Image.Image:
    width, height = (side * SCALE for side in BANNER_SIZE)
    unit = 2.4 * SCALE
    image = gradient((width, height))
    draw = ImageDraw.Draw(image)
    base_y = height * 1.02
    sprigs = [
        Sprig((width * 0.78, base_y), height * 0.78, -14, 0.05, 12),
        Sprig((width * 0.805, base_y), height * 0.90, -4, 0.04, 14),
        Sprig((width * 0.83, base_y), height * 0.84, 7, -0.03, 13),
        Sprig((width * 0.855, base_y), height * 0.72, 15, -0.05, 11),
        Sprig((width * 0.875, base_y), height * 0.58, 22, -0.04, 9),
    ]
    _bouquet(draw, sprigs, unit)

    left = width * 0.075
    title = load_font(TITLE_FONTS, round(height * 0.24), title_font)
    subtitle = load_font(TEXT_FONTS, round(height * 0.068), text_font)
    title_box = draw.textbbox((0, 0), name, font=title)
    title_height = title_box[3] - title_box[1]
    top = height * 0.5 - title_height * 0.85
    draw.text((left, top - title_box[1]), name, font=title, fill=TITLE_COLOR)
    line_y = top + title_height + height * 0.06
    draw.line([(left + 4, line_y), (left + width * 0.07, line_y)], fill=ACCENT, width=round(3 * SCALE))
    draw.text((left, line_y + height * 0.035), SUBTITLE, font=subtitle, fill=SUBTITLE_COLOR)
    return _render(image, BANNER_SIZE)


def avatar(title_font: str | None, name: str) -> Image.Image:
    """Square, with everything inside the circle Telegram crops to."""
    size = AVATAR_SIZE[0] * SCALE
    unit = 2.2 * SCALE
    image = gradient((size, size))
    draw = ImageDraw.Draw(image)
    base = (size * 0.5, size * 0.66)
    sprigs = [
        Sprig(base, size * 0.40, -24, 0.03, 9),
        Sprig(base, size * 0.46, -8, 0.02, 11),
        Sprig(base, size * 0.46, 8, -0.02, 11),
        Sprig(base, size * 0.40, 24, -0.03, 9),
    ]
    _bouquet(draw, sprigs, unit)
    title = load_font(TITLE_FONTS, round(size * 0.13), title_font)
    box = draw.textbbox((0, 0), name, font=title)
    x = (size - (box[2] - box[0])) / 2 - box[0]
    draw.text((x, size * 0.70 - box[1]), name, font=title, fill=TITLE_COLOR)
    return _render(image, AVATAR_SIZE)


def run() -> None:
    parser = argparse.ArgumentParser(description="Draw the /start banner and the bot avatar.")
    parser.add_argument("--title-font", help="a .ttf for the salon name (default: Georgia)")
    parser.add_argument("--text-font", help="a .ttf for the subtitle (default: Segoe UI)")
    args = parser.parse_args()
    config = load_config()
    outputs: list[tuple[Path, Image.Image]] = [
        (config.assets.banner_path, banner(args.title_font, args.text_font, config.salon.name)),
        (config.assets.avatar_path, avatar(args.title_font, config.salon.name)),
    ]
    for path, image in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path, optimize=True)
        print(f"Saved {path.name} ({image.width}x{image.height})")


if __name__ == "__main__":
    run()
