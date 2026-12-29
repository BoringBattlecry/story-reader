#!/usr/bin/env python3
"""Render assets/og-image.png from tools/og-card.html and data/series.json.

The banner uses the site palette, assets/og-art.png on the right of the title,
and the same author order as the index: BoringBattlecry first, then other
authors by display name. Requires Chrome or Chromium on PATH. ffmpeg is used
when present so the artwork is scaled once with Lanczos instead of in the browser.

    python3 tools/render-og-image.py
"""

from __future__ import annotations

import html
import json
import os
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "data" / "series.json"
TEMPLATE = ROOT / "tools" / "og-card.html"
ART = ROOT / "assets" / "og-art.png"
OUTPUT = ROOT / "assets" / "og-image.png"
WIDTH = 1200
HEIGHT = 630
# Display width for the 414px-wide artwork. 468px is about 1.13x, under the 1.3x cap.
ART_DISPLAY_WIDTH = 468
MAX_ART_SCALE = 1.3
MAX_BYTES = 1_000_000

BROWSERS = (
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
)


def handle_key(handle: str) -> str:
    return str(handle or "").lstrip("@").strip().lower()


def author_names(catalog: dict) -> list[str]:
    groups: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for series in catalog.get("series") or []:
        if series.get("hidden") is True:
            continue
        author = str(series.get("author") or "").strip()
        handle = str(series.get("author_handle") or "").strip()
        name = author or handle.lstrip("@")
        if not name:
            continue
        key = (author, handle)
        if key in seen:
            continue
        seen.add(key)
        groups.append((name, handle))

    def sort_key(item: tuple[str, str]) -> tuple:
        name, handle = item
        owner = 0 if handle_key(handle) == "boringbattlecry" else 1
        return (owner, name.lower(), name)

    ordered = sorted(groups, key=sort_key)
    return [name for name, _handle in ordered]


def author_html(names: list[str]) -> str:
    """Break only between names so a display name never splits, and lines stay near 70 characters."""
    budget = 70
    lines: list[list[str]] = [[]]
    length = 0
    for name in names:
        extra = len(name) if not lines[-1] else len(name) + 3
        if lines[-1] and length + extra > budget:
            lines.append([])
            length = 0
            extra = len(name)
        lines[-1].append(name)
        length += extra

    parts: list[str] = []
    for line_index, line in enumerate(lines):
        if line_index:
            parts.append("<br>")
        for index, name in enumerate(line):
            if index:
                parts.append(' <span class="dot">·</span> ')
            parts.append('<span class="name">%s</span>' % html.escape(name))
    return "".join(parts)


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise SystemExit(f"{path} is not a PNG")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def stage_art(dest: Path) -> int:
    """Place the artwork beside the card HTML at ART_DISPLAY_WIDTH pixels wide."""
    if not ART.is_file():
        raise SystemExit("Missing artwork at %s" % ART.relative_to(ROOT))
    source_width, source_height = png_size(ART)
    if source_width < 1 or source_height < 1:
        raise SystemExit("Artwork has no pixels")
    scale = ART_DISPLAY_WIDTH / source_width
    if scale > MAX_ART_SCALE:
        raise SystemExit(
            "Refusing to draw %s at %dpx (%.2fx). The cap is %.1fx."
            % (ART.name, ART_DISPLAY_WIDTH, scale, MAX_ART_SCALE)
        )
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        subprocess.run(
            [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-i",
                str(ART),
                "-vf",
                "scale=%d:-1:flags=lanczos" % ART_DISPLAY_WIDTH,
                str(dest),
            ],
            check=True,
        )
        drawn_width, drawn_height = png_size(dest)
        if drawn_width != ART_DISPLAY_WIDTH or drawn_height < 1:
            raise SystemExit("Scaled artwork is %dx%d, expected width %d" % (drawn_width, drawn_height, ART_DISPLAY_WIDTH))
        return drawn_width
    shutil.copyfile(ART, dest)
    return source_width


def find_browser() -> str:
    for name in BROWSERS:
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("Chrome or Chromium is required to render the preview banner.")


def render(browser: str, html_path: Path, png_path: Path) -> None:
    """Chrome writes the screenshot, then sometimes stays running. Stop it once the PNG is valid."""
    cmd = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--disable-dev-shm-usage",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--force-device-scale-factor=1",
        "--window-size=%d,%d" % (WIDTH, HEIGHT),
        "--default-background-color=FFF4EFE6",
        "--screenshot=" + str(png_path),
        html_path.as_uri(),
    ]
    env = os.environ.copy()
    env["DBUS_SESSION_BUS_ADDRESS"] = "/dev/null"
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        start_new_session=True,
    )
    deadline = time.monotonic() + 25
    last_size = -1
    stable = 0
    try:
        while time.monotonic() < deadline:
            if png_path.exists():
                size = png_path.stat().st_size
                if size > 8 and size == last_size:
                    stable += 1
                    try:
                        if png_size(png_path) == (WIDTH, HEIGHT) and stable >= 2:
                            return
                    except (OSError, struct.error, SystemExit):
                        pass
                else:
                    stable = 0
                last_size = size
            if proc.poll() is not None:
                if png_path.exists() and png_size(png_path) == (WIDTH, HEIGHT):
                    return
                err = proc.stderr.read().decode("utf-8", "replace") if proc.stderr else ""
                raise SystemExit("Chrome exited %s before writing a %dx%d PNG.\n%s" % (proc.returncode, WIDTH, HEIGHT, err[-2000:]))
            time.sleep(0.15)
        raise SystemExit("Timed out waiting for Chrome to write %s" % png_path)
    finally:
        if proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)


def main() -> int:
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    names = author_names(catalog)
    if not names:
        raise SystemExit("No authors found in data/series.json")

    markup = TEMPLATE.read_text(encoding="utf-8").replace("{{AUTHORS}}", author_html(names))
    markup = markup.replace("{{ART_WIDTH}}", str(ART_DISPLAY_WIDTH))
    if "{{AUTHORS}}" in markup or "{{ART_WIDTH}}" in markup:
        raise SystemExit("A template placeholder was not replaced")

    browser = find_browser()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="og-card-") as tmp:
        page = Path(tmp) / "og-card.html"
        shot = Path(tmp) / "og-image.png"
        art_width = stage_art(Path(tmp) / "og-art.png")
        if art_width != ART_DISPLAY_WIDTH:
            markup = markup.replace('width="%d"' % ART_DISPLAY_WIDTH, 'width="%d"' % art_width)
            markup = markup.replace("width: %dpx" % ART_DISPLAY_WIDTH, "width: %dpx" % art_width)
        page.write_text(markup, encoding="utf-8")
        render(browser, page, shot)
        width, height = png_size(shot)
        if (width, height) != (WIDTH, HEIGHT):
            raise SystemExit("Rendered %dx%d, expected %dx%d" % (width, height, WIDTH, HEIGHT))
        size = shot.stat().st_size
        if size > MAX_BYTES:
            raise SystemExit("Rendered PNG is %d bytes, over the 1 MB budget" % size)
        shutil.copyfile(shot, OUTPUT)

    print("Wrote %s (%d bytes, %dx%d)" % (OUTPUT.relative_to(ROOT), OUTPUT.stat().st_size, WIDTH, HEIGHT))
    print("Authors: " + " · ".join(names))
    return 0


if __name__ == "__main__":
    sys.exit(main())
