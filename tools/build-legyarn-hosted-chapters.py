#!/usr/bin/env python3
"""Build hosted reading pages for Legyarn's cataloged stories.

The Girl Who Noticed is taken from Wattpad's public storytext copy, which keeps
paragraphs, italics, and inline image order. Little Hogwarts Adventures is taken
from the public fxtwitter copy of each comic post. Images are stored in the
repository so the pages do not hotlink Wattpad or X.
"""

from __future__ import annotations

import binascii
import gzip
import html
import json
import sys
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from save_webp import save_as_webp, webp_filename

ROOT = Path(__file__).resolve().parents[1]
WATTPAD_CACHE = Path("/tmp/wattpad-legyarn")
FX_CACHE = Path("/tmp/fx-legyarn")
USER_AGENT = "StoryReaderCheck/1.0"
SITE = "https://boringbattlecry.github.io/story-reader"
AUTHOR = "Legyarn"

WATTPAD_SERIES_ID = "wattpad-legyarn-the-girl-who-noticed"
COMIC_SERIES_ID = "legyarn6480-little-hogwarts-adventures"
COMIC_HANDLE = "Legyarn6480"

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


def fetch_bytes(url: str, accept: str = "*/*") -> bytes:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "gzip"},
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


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return
    data = fetch_bytes(url)
    if not data:
        raise RuntimeError(f"empty download {url}")
    dest.write_bytes(data)


def filename_from_url(url: str) -> str:
    name = url.rstrip("/").split("/")[-1].split("?")[0]
    return webp_filename(name, "image.webp")


def looks_like_image(path: Path) -> bool:
    header = path.read_bytes()[:12]
    return header.startswith(b"\xff\xd8\xff") or header.startswith(b"\x89PNG\r\n\x1a\n") or header[:6] in {b"GIF87a", b"GIF89a"} or header.startswith(b"RIFF")


def catalog_series(series_id: str) -> dict:
    data = json.loads((ROOT / "data" / "series.json").read_text())
    return next(item for item in data["series"] if item["id"] == series_id)


def numbered_chapters(series: dict, sort_x: bool) -> list:
    chapters = list(series["chapters"])
    if sort_x:
        chapters.sort(key=lambda chapter: (chapter.get("published_date") or "", chapter.get("created_at") or ""))
    for index, chapter in enumerate(chapters, 1):
        chapter["number"] = index
    return chapters


def wattpad_storytext(part_id: str) -> str:
    WATTPAD_CACHE.mkdir(parents=True, exist_ok=True)
    dest = WATTPAD_CACHE / f"{part_id}.html"
    if dest.exists() and dest.stat().st_size > 100:
        return dest.read_text(encoding="utf-8")
    data = fetch_bytes(f"https://www.wattpad.com/apiv2/storytext?id={part_id}", accept="text/html")
    text = data.decode("utf-8")
    if "<p" not in text:
        raise RuntimeError(f"Wattpad storytext for {part_id} had no paragraphs")
    dest.write_text(text, encoding="utf-8")
    return text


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


def image_extension(path: Path, fallback: str = ".jpg") -> str:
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


class WattpadConverter(HTMLParser):
    def __init__(self, image_dir: Path) -> None:
        super().__init__(convert_charrefs=True)
        self.image_dir = image_dir
        self.parts: list[str] = []
        self.inline_count = 0
        self.missing: list[str] = []
        self._in_p = False
        self._p_is_image = False
        self._chunks: list[str] = []
        self._italic = 0
        self._unsupported: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {key: value for key, value in attrs}
        if tag == "p":
            self._in_p = True
            self._p_is_image = ad.get("data-media-type") == "image"
            self._chunks = []
            return
        if tag == "i":
            self._italic += 1
            self._chunks.append("<em>")
            return
        if tag == "img":
            self._emit_image(ad)
            return
        self._unsupported.append(tag)
        self.missing.append(f"unsupported tag {tag}")

    def handle_endtag(self, tag: str) -> None:
        if tag == "i" and self._italic:
            self._italic -= 1
            self._chunks.append("</em>")
            return
        if tag == "p" and self._in_p:
            if not self._p_is_image:
                inner = "".join(self._chunks)
                self.parts.append(f'<p class="story-p">{inner}</p>')
            self._in_p = False
            self._p_is_image = False
            self._chunks = []

    def handle_data(self, data: str) -> None:
        if self._in_p and not self._p_is_image:
            self._chunks.append(html.escape(data))

    def _emit_image(self, attrs: dict) -> None:
        src = attrs.get("src") or ""
        if not src:
            self.missing.append("image without src")
            return
        original = wattpad_original_url(src)
        candidates = [url for url in (original, src) if url]
        last_error = None
        saved_name = None
        for url in candidates:
            raw_name = filename_from_url(url)
            tmp = self.image_dir / f".download-{self.inline_count + 1}-{raw_name}"
            try:
                download(url, tmp)
                if not looks_like_image(tmp):
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("not an image")
                saved_name = f"inline-{self.inline_count + 1:02d}.webp"
                dest = self.image_dir / saved_name
                save_as_webp(tmp, dest)
                tmp.unlink(missing_ok=True)
                break
            except Exception as error:  # noqa: BLE001
                last_error = error
                tmp.unlink(missing_ok=True)
        if not saved_name:
            self.missing.append(f"could not download {src}: {last_error}")
            return
        self.inline_count += 1
        dims = ""
        width = attrs.get("data-original-width")
        height = attrs.get("data-original-height")
        if width and height and str(width).isdigit() and str(height).isdigit():
            dims = f' width="{int(width)}" height="{int(height)}"'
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


def convert_wattpad(part_id: str, image_dir: Path) -> tuple[str, int, list]:
    parser = WattpadConverter(image_dir)
    parser.feed(wattpad_storytext(part_id))
    parser.close()
    body = parser.body()
    if not body.strip():
        parser.missing.append("empty chapter body")
    return body, parser.inline_count, parser.missing


def fetch_comic(post_id: str) -> dict:
    FX_CACHE.mkdir(parents=True, exist_ok=True)
    dest = FX_CACHE / f"{post_id}.json"
    if dest.exists() and dest.stat().st_size > 200:
        return json.loads(dest.read_text())
    data = fetch_bytes(f"https://api.fxtwitter.com/{COMIC_HANDLE}/status/{post_id}")
    dest.write_bytes(data)
    return json.loads(data)


def comic_photos(payload: dict) -> list[dict]:
    tweet = payload.get("tweet") or {}
    media = tweet.get("media") or {}
    photos = media.get("photos") if isinstance(media, dict) else None
    if not photos:
        photos = tweet.get("photos") or []
    found = []
    for item in photos:
        url = item.get("url") or ""
        if not url:
            continue
        found.append(
            {
                "url": url,
                "width": item.get("width"),
                "height": item.get("height"),
            }
        )
    return found


def page_html(
    *,
    series_id: str,
    series_title: str,
    chapter: dict,
    body: str,
    cover_name: str | None,
    prev_chapter: dict | None,
    next_chapter: dict | None,
    source_label: str,
    source_url: str,
    footer: str,
    show_caption: bool,
    show_cover: bool = True,
    og_image_name: str | None = None,
) -> str:
    title = chapter["title"]
    chapter_id = chapter["id"]
    description = f"{title} by {AUTHOR}."
    words = chapter.get("word_count")
    date = chapter.get("published_date") or ""
    cover_html = ""
    if show_cover and cover_name:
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
    caption = chapter.get("caption") or ""
    caption_html = f'<p class="caption">{html.escape(caption)}</p>' if show_caption and caption.strip() else ""
    preview_name = og_image_name or cover_name
    og_image = f"{SITE}/read/{chapter_id}/images/{preview_name}" if preview_name else f"{SITE}/assets/og-image.png"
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
<body class="page-read" data-page="read" data-series="{html.escape(series_id)}" data-chapter="{html.escape(chapter_id)}">
  <a class="skip" href="#story">Skip to story</a>

  <header class="masthead">
    <div class="wrap">
      <div class="brand-row">
        <a class="back" href="../../series/{html.escape(series_id)}/">← {html.escape(series_title)}</a>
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
      {caption_html}
      <div class="chapter-actions story-source-links">
        <button type="button" class="read-toggle" id="read-toggle" aria-pressed="false">Mark as read</button>
        <a class="read-link" href="{html.escape(source_url)}" target="_blank" rel="noopener noreferrer">{html.escape(source_label)}</a>
      </div>
      {cover_html}
      <div class="story-body">
{body}
      </div>
    </article>
    <nav class="story-nav" aria-label="Chapter navigation">
      {nav_prev}
      <a class="read-nav-link" href="../../series/{html.escape(series_id)}/">All chapters</a>
      {nav_next}
    </nav>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <p>{html.escape(footer)}</p>
    </div>
  </footer>

  <script src="../../read.js"></script>
</body>
</html>
"""


def save_cover(url: str | None, image_dir: Path) -> str | None:
    if not url:
        return None
    raw_name = filename_from_url(url)
    tmp = image_dir / f".cover-{raw_name}"
    download(url, tmp)
    if not looks_like_image(tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"cover is not an image: {url}")
    name = "cover.webp"
    save_as_webp(tmp, image_dir / name)
    tmp.unlink(missing_ok=True)
    return name


def build_wattpad() -> list[dict]:
    series = catalog_series(WATTPAD_SERIES_ID)
    chapters = numbered_chapters(series, sort_x=False)
    report = []
    for index, chapter in enumerate(chapters):
        part_id = chapter["id"]
        page_dir = ROOT / "read" / part_id
        image_dir = page_dir / "images"
        image_dir.mkdir(parents=True, exist_ok=True)
        missing: list[str] = []
        cover_name = None
        try:
            cover_name = save_cover(chapter.get("cover_url"), image_dir)
        except Exception as error:  # noqa: BLE001
            missing.append(f"cover: {error}")
        body, inline_count, body_missing = convert_wattpad(part_id, image_dir)
        missing.extend(body_missing)
        prev_chapter = chapters[index - 1] if index else None
        next_chapter = chapters[index + 1] if index + 1 < len(chapters) else None
        (page_dir / "index.html").write_text(
            page_html(
                series_id=WATTPAD_SERIES_ID,
                series_title=series["title"],
                chapter=chapter,
                body=body,
                cover_name=cover_name,
                prev_chapter=prev_chapter,
                next_chapter=next_chapter,
                source_label="Read on Wattpad",
                source_url=chapter["url"],
                footer="This page hosts the original Wattpad chapter text and pictures. The original chapter remains on Wattpad.",
                show_caption=True,
            ),
            encoding="utf-8",
        )
        report.append(
            {
                "series": WATTPAD_SERIES_ID,
                "id": part_id,
                "title": chapter["title"],
                "inline_images": inline_count,
                "cover": bool(cover_name),
                "missing": missing,
                "source": f"https://www.wattpad.com/apiv2/storytext?id={part_id}",
            }
        )
        print(f"Wattpad {chapter['number']:02d} {chapter['title']}: {inline_count} inline images")
        time.sleep(0.05)
    return report


def build_comics() -> list[dict]:
    series = catalog_series(COMIC_SERIES_ID)
    chapters = numbered_chapters(series, sort_x=True)
    report = []
    for index, chapter in enumerate(chapters):
        post_id = chapter["id"]
        payload = fetch_comic(post_id)
        photos = comic_photos(payload)
        catalog_urls = chapter.get("image_urls") or []
        missing: list[str] = []
        if not photos:
            missing.append("post has no recoverable comic images")
        if catalog_urls and len(photos) != len(catalog_urls):
            missing.append(f"photo count {len(photos)} does not match catalog {len(catalog_urls)}")
        page_dir = ROOT / "read" / post_id
        image_dir = page_dir / "images"
        image_dir.mkdir(parents=True, exist_ok=True)
        figures = []
        cover_name = None
        for photo_index, photo in enumerate(photos, 1):
            url = photo["url"]
            if "name=" not in url:
                url = f"{url}?name=orig"
            raw_name = filename_from_url(photo["url"])
            dest = image_dir / raw_name
            tmp = image_dir / f".download-{photo_index}-{raw_name}"
            try:
                download(url, tmp)
                if not looks_like_image(tmp):
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError("not an image")
                save_as_webp(tmp, dest)
                tmp.unlink(missing_ok=True)
            except Exception as error:  # noqa: BLE001
                tmp.unlink(missing_ok=True)
                missing.append(f"image {photo_index}: {error}")
                continue
            if cover_name is None:
                cover_name = dest.name
            dims = ""
            if photo.get("width") and photo.get("height"):
                dims = f' width="{int(photo["width"])}" height="{int(photo["height"])}"'
            alt = html.escape(f"{chapter['title']}, page {photo_index} of {len(photos)}")
            figures.append(
                '<figure class="story-figure">'
                f'<img src="images/{html.escape(dest.name)}" alt="{alt}" '
                f'loading="lazy" decoding="async"{dims}>'
                "</figure>"
            )
        body = "\n".join(figures)
        prev_chapter = chapters[index - 1] if index else None
        next_chapter = chapters[index + 1] if index + 1 < len(chapters) else None
        (page_dir / "index.html").write_text(
            page_html(
                series_id=COMIC_SERIES_ID,
                series_title=series["title"],
                chapter=chapter,
                body=body,
                cover_name=None,
                prev_chapter=prev_chapter,
                next_chapter=next_chapter,
                source_label="Read on X",
                source_url=chapter["url"],
                footer="This page hosts the original comic images. The original post remains on X.",
                show_caption=True,
                show_cover=False,
                og_image_name=cover_name,
            ),
            encoding="utf-8",
        )
        report.append(
            {
                "series": COMIC_SERIES_ID,
                "id": post_id,
                "title": chapter["title"],
                "inline_images": len(figures),
                "cover": bool(cover_name),
                "missing": missing,
                "source": f"https://api.fxtwitter.com/{COMIC_HANDLE}/status/{post_id}",
            }
        )
        print(f"Comic {chapter['number']:02d} {chapter['title']}: {len(figures)} images")
        time.sleep(0.05)
    return report


def main() -> None:
    report = build_wattpad() + build_comics()
    Path("/tmp/legyarn-hosted-chapters-report.json").write_text(json.dumps(report, indent=2) + "\n")
    problems = [item for item in report if item["missing"] or item["inline_images"] == 0 and item["series"] == COMIC_SERIES_ID]
    wattpad_empty = [item for item in report if item["series"] == WATTPAD_SERIES_ID and not (ROOT / "read" / item["id"] / "index.html").exists()]
    if problems or wattpad_empty:
        raise SystemExit(f"Recovered pages with problems: {problems or wattpad_empty}")
    print(f"Wrote {len(report)} hosted pages")


if __name__ == "__main__":
    main()
