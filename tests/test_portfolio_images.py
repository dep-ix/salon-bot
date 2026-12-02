"""scripts/make_portfolio_images.py on generated placeholder screenshots, and the docs file list."""

from __future__ import annotations

import re
from pathlib import Path

from PIL import Image, ImageDraw

from bot.config import PROJECT_ROOT
from scripts.make_portfolio_images import (
    SIZE,
    SLIDES,
    build,
    cascade_boxes,
    fit_sizes,
    is_wide,
    row_boxes,
)

SCREENSHOTS = (
    "01-start.png",
    "02-time-slots.png",
    "03-confirm.png",
    "04-admin-card.png",
    "04b-confirmed.png",
    "05-sheet-records.png",
    "06-summary-chart.png",
    "07-stats.png",
    "08-reminder.png",
    "09-low-rating-alert.png",
    "demo.gif",
)
PHONE = (720, 1480)
SHEET = (1600, 900)
WIDE_SHOTS = ("05-sheet-records.png", "06-summary-chart.png")
DOCS_ONLY = ("04b-confirmed.png",)  # used by a portfolio image, not shown in the main README
LATER = ("demo.gif",)  # not recorded yet: the main README may show it once the file exists


def placeholder(path: Path, size: tuple[int, int]) -> None:
    image = Image.new("RGB", size, (90, 120, 200))
    ImageDraw.Draw(image).rectangle((20, 20, size[0] - 20, 120), fill=(255, 255, 255))
    image.save(path)


def make_docs(folder: Path, skip: str = "") -> Path:
    folder.mkdir()
    for name in SCREENSHOTS:
        if name.endswith(".png") and name != skip:
            placeholder(folder / name, SHEET if name in WIDE_SHOTS else PHONE)
    return folder


def test_builds_four_images(tmp_path: Path) -> None:
    saved, missing = build(make_docs(tmp_path / "docs"), tmp_path / "portfolio")
    assert missing == []
    assert [p.name for p in saved] == [s.file_name for s in SLIDES]
    for path in saved:
        with Image.open(path) as image:
            assert image.size == SIZE
            assert image.getpixel((5, 5)) != image.getpixel((SIZE[0] // 2, SIZE[1] // 2))


def test_a_missing_screenshot_skips_only_its_image(tmp_path: Path) -> None:
    saved, missing = build(make_docs(tmp_path / "docs", skip="04-admin-card.png"), tmp_path / "out")
    assert missing == ["04-admin-card.png"]
    assert len(saved) == len(SLIDES) - 1


def test_fit_keeps_aspect_and_never_enlarges() -> None:
    area = (1152, 520)
    phone, sheet = fit_sizes([PHONE, SHEET], area, 44)
    assert phone[1] == area[1] and abs(phone[0] / phone[1] - PHONE[0] / PHONE[1]) < 0.01
    assert sheet[0] <= (area[0] - 44) / 2 + 1
    assert fit_sizes([(100, 50)], area, 44) == [(100, 50)]


def test_wide_screenshots_overlap_inside_the_area() -> None:
    area = (1152, 520)
    assert is_wide([SHEET, SHEET]) and not is_wide([PHONE, PHONE]) and not is_wide([SHEET])
    first, second = cascade_boxes([SHEET, SHEET], area)
    assert first[:2] == (0, 0)
    assert second[0] + second[2] == area[0] and second[1] + second[3] == area[1]
    assert second[0] < first[0] + first[2]  # they overlap


def test_slides_use_the_documented_screenshots() -> None:
    used = {name for slide in SLIDES for name in slide.screenshots}
    assert used == {name for name in SCREENSHOTS if name.endswith(".png") and name != "demo.gif"}
    assert [slide.caption for slide in SLIDES] == [
        "Клиент записывается сам за 30 секунд",
        "Администратор подтверждает в один клик",
        "Все записи сразу в Google Таблице",
        "Напоминания, отзывы и статистика",
    ]


def test_readmes_list_every_screenshot() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    docs = (PROJECT_ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    for name in SCREENSHOTS:
        if name not in LATER:
            assert (f"docs/{name}" in readme) is (name not in DOCS_ONLY), name
        assert f"`{name}`" in docs, name


def test_every_image_in_the_readme_exists() -> None:
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", readme)
    assert images, "the README shows no images"
    missing = [path for path in images if not (PROJECT_ROOT / path).is_file()]
    assert missing == []


def test_admin_slide_shows_two_phone_screens_side_by_side() -> None:
    slide = next(s for s in SLIDES if s.file_name == "02-admin-confirms.png")
    assert slide.screenshots == ("04-admin-card.png", "04b-confirmed.png")
    left, right = row_boxes([PHONE, PHONE], (1152, 520))
    assert left[0] + left[2] < right[0]  # no overlap
    assert left[1] == right[1] and left[3] == right[3] == 520
