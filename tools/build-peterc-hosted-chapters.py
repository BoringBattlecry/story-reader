#!/usr/bin/env python3
"""Build hosted reading pages for PeterC's Wattpad story.

Draconia Malfoy and the Boy Who Said No is taken from the staged Wattpad
storytext copy. Chapter covers and inline pictures are stored in the
repository so the pages do not hotlink Wattpad.
"""

from __future__ import annotations

import argparse
import binascii
import gzip
import html
import json
import shutil
import subprocess
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from save_webp import save_as_webp

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("/tmp/peterc_wattpad")
INLINE_CACHE = Path("/tmp/peterc-inline")
USER_AGENT = "StoryReaderCheck/1.0"
SITE = "https://boringbattlecry.github.io/story-reader"
AUTHOR = "PeterC"
SERIES_ID = "wattpad-nomoontwo-draconia-malfoy-and-the-boy-who-said-no"
SERIES_TITLE = "Draconia Malfoy and the Boy Who Said No"

THEME_SCRIPT = """  <script>
    (function () {
      var theme = "light";
      try {
        var stored = localStorage.getItem("story-reader.theme");
        if (stored === "light" || stored === "dark") theme = stored;
        else if (window.matchMedia("(prefers-color-scheme: dark)").matches) theme = "dark";
      } catch (e) {}
      var root = document.documentElement;
      root.setAttribute("data-theme", theme);
      root.style.colorScheme = theme;
      var meta = document.querySelector('meta[name="theme-color"]');
      if (meta) meta.setAttribute("content", theme === "dark" ? "#141210" : "#f4efe6");
    })();
  </script>"""

ICON = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='4' fill='%238f2f2a'/%3E%3Cpath fill='%23f4efe6' d='M8 7h9.2A2.8 2.8 0 0 1 20 9.8V25H11.2A3.2 3.2 0 0 0 8 28.2V7z'/%3E%3Cpath fill='%23f4efe6' d='M20 25h4V9.8A2.8 2.8 0 0 0 21.2 7H20v18z' opacity='.55'/%3E%3C/svg%3E"

FORMAT_TAGS = {
    "i": ("<em>", "</em>"),
    "em": ("<em>", "</em>"),
    "b": ("<strong>", "</strong>"),
    "strong": ("<strong>", "</strong>"),
    "u": ("<u>", "</u>"),
}


def fetch_bytes(url: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "gzip"},
    )
    last_error = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
            if data[:2] == b"\x1f\x8b" or encoding == "gzip":
                data = gzip.decompress(data)
            return data
        except Exception as error:  # noqa: BLE001
            last_error = error
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Could not fetch {url}: {last_error}")


def looks_like_image(path: Path) -> bool:
    header = path.read_bytes()[:12]
    return (
        header.startswith(b"\xff\xd8\xff")
        or header.startswith(b"\x89PNG\r\n\x1a\n")
        or header[:6] in {b"GIF87a", b"GIF89a"}
        or header.startswith(b"RIFF")
    )


def webp_dimensions(path: Path) -> tuple[int, int]:
    probe = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(path),
        ],
        text=True,
    ).strip()
    width, height = probe.split(",")
    return int(width), int(height)


def save_inline_webp(src: Path, dest: Path) -> tuple[int, int]:
    subprocess.check_call(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(src),
            "-vf",
            "scale='if(gt(iw,ih),min(1400,iw),-2)':'if(gte(ih,iw),min(1400,ih),-2)'",
            "-c:v",
            "libwebp",
            "-quality",
            "81",
            "-compression_level",
            "6",
            str(dest),
        ]
    )
    if not dest.exists() or dest.stat().st_size < 100:
        raise RuntimeError(f"webp conversion failed: {dest}")
    return webp_dimensions(dest)


def image_extension(path: Path, fallback: str = ".png") -> str:
    header = path.read_bytes()[:12]
    if header.startswith(b"\x89PNG"):
        return ".png"
    if header.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if header[:6] in {b"GIF87a", b"GIF89a"}:
        return ".gif"
    if header.startswith(b"RIFF"):
        return ".webp"
    suffix = path.suffix.lower()
    return suffix if suffix else fallback


def wattpad_original_url(src: str) -> str | None:
    tail = src.rstrip("/").split("/")[-1].split("?")[0]
    if len(tail) < 16 or any(ch not in "0123456789abcdefABCDEF" for ch in tail):
        return None
    try:
        decoded = binascii.unhexlify(tail).decode("utf-8")
    except Exception:  # noqa: BLE001
        return None
    if decoded.startswith("http://") or decoded.startswith("https://"):
        return decoded
    return None


def catalog_series() -> dict:
    data = json.loads((ROOT / "data" / "series.json").read_text())
    return next(item for item in data["series"] if item["id"] == SERIES_ID)


def numbered_chapters(series: dict) -> list:
    chapters = list(series["chapters"])
    for index, chapter in enumerate(chapters, 1):
        chapter["number"] = index
    return chapters


class WattpadConverter(HTMLParser):
    def __init__(self, image_dir: Path, inline_files: dict[str, Path]) -> None:
        super().__init__(convert_charrefs=True)
        self.image_dir = image_dir
        self.inline_files = inline_files
        self.parts: list[str] = []
        self.inline_count = 0
        self.missing: list[str] = []
        self._in_p = False
        self._p_is_image = False
        self._p_is_video = False
        self._p_center = False
        self._video_id = ""
        self._chunks: list[str] = []
        self._open: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {key: value for key, value in attrs}
        if tag == "p":
            self._in_p = True
            self._p_is_image = ad.get("data-media-type") == "image"
            self._p_is_video = ad.get("data-media-type") == "video"
            self._p_center = "text-align:center" in (ad.get("style") or "")
            self._video_id = ad.get("data-video-id") or ""
            self._chunks = []
            self._open = []
            return
        if tag in FORMAT_TAGS:
            self._open.append(tag)
            self._chunks.append(FORMAT_TAGS[tag][0])
            return
        if tag == "br":
            self._chunks.append("<br>")
            return
        if tag == "img":
            self._emit_image(ad)
            return
        self.missing.append(f"unsupported tag {tag}")

    def handle_endtag(self, tag: str) -> None:
        if tag in FORMAT_TAGS and self._open and self._open[-1] == tag:
            self._open.pop()
            self._chunks.append(FORMAT_TAGS[tag][1])
            return
        if tag == "p" and self._in_p:
            if self._p_is_video:
                self._emit_video()
            elif not self._p_is_image:
                inner = "".join(self._chunks)
                if inner or self._chunks:
                    style = ' style="text-align:center"' if self._p_center else ""
                    self.parts.append(f'<p class="story-p"{style}>{inner}</p>')
            self._in_p = False
            self._p_is_image = False
            self._p_is_video = False
            self._p_center = False
            self._video_id = ""
            self._chunks = []
            self._open = []

    def handle_data(self, data: str) -> None:
        if self._in_p and not self._p_is_image:
            self._chunks.append(html.escape(data))

    def _emit_video(self) -> None:
        text = "".join(self._chunks).strip()
        href = ""
        if self._video_id:
            href = f"https://www.youtube.com/watch?v={self._video_id}"
        elif text.startswith("http://") or text.startswith("https://"):
            href = html.unescape(text)
        style = ' style="text-align:center"' if self._p_center else ""
        if href:
            label = text or href
            self.parts.append(
                f'<p class="story-p"{style}><a href="{html.escape(href)}" '
                f'target="_blank" rel="noopener noreferrer">{label}</a></p>'
            )
        elif text:
            self.parts.append(f'<p class="story-p"{style}>{text}</p>')

    def _emit_image(self, attrs: dict) -> None:
        src = attrs.get("src") or ""
        if not src:
            self.missing.append("image without src")
            return
        cached = self.inline_files.get(src)
        if cached is None or not cached.exists():
            self.missing.append(f"missing inline image {src}")
            return
        saved_name = f"inline-{self.inline_count + 1:02d}.webp"
        dest = self.image_dir / saved_name
        width, height = save_inline_webp(cached, dest)
        self.inline_count += 1
        dims = f' width="{width}" height="{height}"'
        self.parts.append(
            '<figure class="story-figure">'
            f'<img src="images/{html.escape(saved_name)}" alt="" '
            f'loading="lazy" decoding="async"{dims}>'
            "</figure>"
        )

    def body(self) -> str:
        if self._in_p:
            self.missing.append("unclosed paragraph")
        return "\n".join(self.parts)


def collect_inline_sources(chapters: list[dict]) -> list[str]:
    sources: list[str] = []
    seen: set[str] = set()
    parser = HTMLParser()
    for chapter in chapters:
        text = (SOURCE / "chapters" / f"{chapter['id']}.html").read_text(encoding="utf-8")

        class Collector(HTMLParser):
            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if tag != "img":
                    return
                src = dict(attrs).get("src") or ""
                if src and src not in seen:
                    seen.add(src)
                    sources.append(src)

        collector = Collector()
        collector.feed(text)
        collector.close()
    parser.close()
    return sources


def download_inline(src: str) -> Path:
    INLINE_CACHE.mkdir(parents=True, exist_ok=True)
    original = wattpad_original_url(src)
    candidates = [url for url in (original, src) if url]
    last_error = None
    for url in candidates:
        name = url.rstrip("/").split("/")[-1].split("?")[0] or "image"
        dest = INLINE_CACHE / name
        if dest.exists() and dest.stat().st_size > 0 and looks_like_image(dest):
            return dest
        tmp = INLINE_CACHE / f".download-{name}"
        try:
            data = fetch_bytes(url)
            if not data:
                raise RuntimeError("empty download")
            tmp.write_bytes(data)
            if not looks_like_image(tmp):
                tmp.unlink(missing_ok=True)
                raise RuntimeError("not an image")
            ext = image_extension(tmp, ".png")
            final = dest.with_suffix(ext)
            tmp.replace(final)
            return final
        except Exception as error:  # noqa: BLE001
            last_error = error
            tmp.unlink(missing_ok=True)
    raise RuntimeError(f"could not download {src}: {last_error}")


def download_all_inline(sources: list[str]) -> dict[str, Path]:
    files: dict[str, Path] = {}
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(download_inline, src): src for src in sources}
        done = 0
        for future in as_completed(futures):
            src = futures[future]
            done += 1
            try:
                files[src] = future.result()
            except Exception as error:  # noqa: BLE001
                errors.append(str(error))
            if done % 25 == 0 or done == len(sources):
                print(f"Downloaded inline images {done}/{len(sources)}")
    if errors:
        raise SystemExit("Inline image downloads failed:\n" + "\n".join(errors[:20]))
    return files


def page_html(
    *,
    chapter: dict,
    body: str,
    cover_name: str | None,
    prev_chapter: dict | None,
    next_chapter: dict | None,
) -> str:
    title = chapter["title"]
    chapter_id = chapter["id"]
    description = f"{title} by {AUTHOR}."
    words = chapter.get("word_count")
    date = chapter.get("published_date") or ""
    cover_html = ""
    if cover_name:
        cover_html = (
            '<figure class="story-figure story-cover">'
            f'<img src="images/{html.escape(cover_name)}" alt="" decoding="async">'
            "</figure>"
        )
    nav_prev = (
        f'<a class="read-nav-link" href="../{html.escape(prev_chapter["id"])}/">← {html.escape(prev_chapter["title"])}</a>'
        if prev_chapter
        else "<span></span>"
    )
    nav_next = (
        f'<a class="read-nav-link" href="../{html.escape(next_chapter["id"])}/">{html.escape(next_chapter["title"])} →</a>'
        if next_chapter
        else "<span></span>"
    )
    meta_bits = [f"by {html.escape(AUTHOR)}"]
    if date:
        meta_bits.append(f'<time datetime="{html.escape(date)}">{html.escape(date)}</time>')
    if isinstance(words, int) and words > 0:
        meta_bits.append(f"{words:,} words")
    meta = " · ".join(meta_bits)
    og_image = (
        f"{SITE}/read/{chapter_id}/images/{cover_name}" if cover_name else f"{SITE}/assets/og-image.png"
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)} · The Malfoiding Malfoiders Story Reader</title>
  <meta name="description" content="{html.escape(description)}">
  <meta name="theme-color" content="#f4efe6">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(description)}">
  <meta property="og:type" content="article">
  <meta property="og:site_name" content="The Malfoiding Malfoiders Story Reader">
  <meta property="og:url" content="{SITE}/read/{html.escape(chapter_id)}/">
  <meta property="og:image" content="{html.escape(og_image)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title)}">
  <meta name="twitter:description" content="{html.escape(description)}">
  <meta name="twitter:image" content="{html.escape(og_image)}">
  <link rel="icon" href="{ICON}">
{THEME_SCRIPT}
  <link rel="stylesheet" href="../../styles.css">
</head>
<body class="page-read" data-page="read" data-series="{html.escape(SERIES_ID)}" data-chapter="{html.escape(chapter_id)}">
  <a class="skip" href="#story">Skip to story</a>

  <header class="masthead">
    <div class="wrap">
      <div class="brand-row">
        <a class="back" href="../../series/{html.escape(SERIES_ID)}/">← {html.escape(SERIES_TITLE)}</a>
        <button type="button" id="theme-toggle" aria-pressed="false" aria-label="Switch to dark theme">
          <svg class="icon icon-moon" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <path fill="currentColor" d="M14.5 2.4a9.2 9.2 0 1 0 7.1 14.6A8.1 8.1 0 0 1 14.5 2.4z"/>
          </svg>
          <svg class="icon icon-sun" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
            <circle cx="12" cy="12" r="4" fill="currentColor"/>
            <g fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round">
              <path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M4.8 4.8l1.6 1.6M17.6 17.6l1.6 1.6M19.2 4.8l-1.6 1.6M6.4 17.6l-1.6 1.6"/>
            </g>
          </svg>
          <span id="theme-label">Dark theme</span>
        </button>
      </div>
    </div>
  </header>

  <main class="wrap story-main">
    <article id="story" class="story">
      <p class="chapter-kicker">Chapter {chapter["number"]}</p>
      <h1>{html.escape(title)}</h1>
      <p class="meta">{meta}</p>
      <div class="chapter-actions story-source-links">
        <button type="button" class="read-toggle" id="read-toggle" aria-pressed="false">Mark as read</button>
        <a class="read-link" href="{html.escape(chapter["url"])}" target="_blank" rel="noopener noreferrer">Read on Wattpad</a>
      </div>
      {cover_html}
      <div class="story-body">
{body}
      </div>
    </article>
    <nav class="story-nav" aria-label="Chapter navigation">
      {nav_prev}
      <a class="read-nav-link" href="../../series/{html.escape(SERIES_ID)}/">All chapters</a>
      {nav_next}
    </nav>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <p>This page hosts the original Wattpad chapter text and pictures. The original chapter remains on Wattpad.</p>
    </div>
  </footer>

  <script src="../../read.js"></script>
</body>
</html>
"""


def save_cover(src: Path, image_dir: Path) -> str:
    if not src.exists() or not looks_like_image(src):
        raise RuntimeError(f"cover is not an image: {src}")
    name = "cover.webp"
    save_as_webp(src, image_dir / name)
    return name


def update_catalog_covers(chapters: list[dict], cover_names: dict[str, str]) -> None:
    path = ROOT / "data" / "series.json"
    text = path.read_text(encoding="utf-8")
    start = text.find(f'      "id": "{SERIES_ID}"')
    if start < 0:
        raise RuntimeError("series id not found in catalog")
    end = text.find('\n    {\n      "id": "', start + 1)
    if end < 0:
        end = text.rfind("\n  ]\n}")
    block = text[start:end]
    first_id = chapters[0]["id"]
    old_story = None
    for line in block.splitlines():
        if '"story_cover_url"' in line:
            old_story = line
            break
    if not old_story:
        raise RuntimeError("story_cover_url missing")
    new_story = f'      "story_cover_url": "read/{first_id}/images/story-cover.webp",'
    if old_story.strip() != new_story.strip():
        block = block.replace(old_story, new_story, 1)
    for chapter in chapters:
        chapter_id = chapter["id"]
        cover_name = cover_names[chapter_id]
        needle = f'          "id": "{chapter_id}"'
        pos = block.find(needle)
        if pos < 0:
            raise RuntimeError(f"chapter {chapter_id} missing from catalog block")
        cover_pos = block.find('"cover_url":', pos)
        line_end = block.find("\n", cover_pos)
        old_line = block[cover_pos:line_end]
        new_line = f'"cover_url": "read/{chapter_id}/images/{cover_name}"'
        block = block[:cover_pos] + new_line + block[line_end:]
    path.write_text(text[:start] + block + text[end:], encoding="utf-8")
    json.loads(path.read_text(encoding="utf-8"))


def build(download: bool) -> list[dict]:
    series = catalog_series()
    chapters = numbered_chapters(series)
    if len(chapters) != 89:
        raise SystemExit(f"expected 89 catalog chapters, found {len(chapters)}")
    sources = collect_inline_sources(chapters)
    print(f"Found {len(sources)} unique inline images")
    inline_files = download_all_inline(sources) if download else {}
    if not download:
        for src in sources:
            original = wattpad_original_url(src) or src
            name = original.rstrip("/").split("/")[-1].split("?")[0]
            matches = list(INLINE_CACHE.glob(name + ".*")) + list(INLINE_CACHE.glob(name))
            match = next((path for path in matches if path.exists() and looks_like_image(path)), None)
            if match is None:
                raise SystemExit(f"cached inline image missing for {src}")
            inline_files[src] = match

    report = []
    cover_names: dict[str, str] = {}
    for index, chapter in enumerate(chapters):
        part_id = chapter["id"]
        page_dir = ROOT / "read" / part_id
        image_dir = page_dir / "images"
        if page_dir.exists():
            shutil.rmtree(page_dir)
        image_dir.mkdir(parents=True, exist_ok=True)
        missing: list[str] = []
        cover_name = None
        try:
            cover_src = SOURCE / "images" / f"part-{part_id}.webp"
            cover_name = save_cover(cover_src, image_dir)
            cover_names[part_id] = cover_name
        except Exception as error:  # noqa: BLE001
            missing.append(f"cover: {error}")
        if index == 0:
            story_cover = SOURCE / "images" / "story-cover.webp"
            if story_cover.exists() and looks_like_image(story_cover):
                save_as_webp(story_cover, image_dir / "story-cover.webp")
            else:
                missing.append("story cover missing")
        source_html = (SOURCE / "chapters" / f"{part_id}.html").read_text(encoding="utf-8")
        parser = WattpadConverter(image_dir, inline_files)
        parser.feed(source_html)
        parser.close()
        body = parser.body()
        if not body.strip():
            missing.append("empty chapter body")
        missing.extend(parser.missing)
        prev_chapter = chapters[index - 1] if index else None
        next_chapter = chapters[index + 1] if index + 1 < len(chapters) else None
        (page_dir / "index.html").write_text(
            page_html(
                chapter=chapter,
                body=body,
                cover_name=cover_name,
                prev_chapter=prev_chapter,
                next_chapter=next_chapter,
            ),
            encoding="utf-8",
        )
        report.append(
            {
                "id": part_id,
                "title": chapter["title"],
                "inline_images": parser.inline_count,
                "cover": bool(cover_name),
                "missing": missing,
            }
        )
        print(f"{chapter['number']:02d} {chapter['title']}: {parser.inline_count} inline images")
    update_catalog_covers(chapters, cover_names)
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    args = parser.parse_args()
    if not (SOURCE / "chapters").is_dir():
        raise SystemExit(f"staged chapters missing at {SOURCE}")
    report = build(download=not args.skip_download)
    Path("/tmp/peterc-hosted-chapters-report.json").write_text(json.dumps(report, indent=2) + "\n")
    problems = [item for item in report if item["missing"] or not item["cover"]]
    if problems:
        raise SystemExit(f"Recovered pages with problems: {problems}")
    print(f"Wrote {len(report)} hosted pages")


if __name__ == "__main__":
    main()
