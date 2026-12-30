#!/usr/bin/env python3
"""Build hosted reading pages for BoringBattlecry's X Articles.

Source of truth is the public fxtwitter copy of each X Article, which keeps
paragraphs, bold, italics, headers, scene-break text, and inline image order.
Images are stored in the repository so the pages do not hotlink X.
"""

from __future__ import annotations

import html
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from save_webp import save_as_webp, webp_filename

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/tmp/fx-articles")
SERIES_ID = "boringbattlecry-x-articles"
HANDLE = "BoringBattlecry"
USER_AGENT = "StoryReaderCheck/1.0"
SITE = "https://boringbattlecry.github.io/story-reader"

CHAPTER_IDS = [
    "2115502100440617297",
    "2116213114936971646",
    "2117473350230376565",
    "2119147300907819163",
    "2119857310864494647",
    "2121908440469504186",
    "2122675249569247718",
    "2122675490070671545",
    "2123151509945045032",
    "2124385906031222895",
    "2124386015397707789",
    "2124386095810965624",
    "2126576964949483944",
    "2126672315224097058",
    "2126772572503093704",
    "2126963559171035466",
    "2127069085049467032",
    "2127333144386802099",
    "2127341490556780637",
    "2128321373676154992",
    "2129297795303481384",
    "2130491982908686601",
    "2130492262106751458",
    "2132008830099726772",
    "2133832977708613653",
    "2133839026553573819",
    "2135945143874199767",
    "2135996914113921156",
    "2136509499754127538",
    "2136748139499393303",
]


def fetch_json(post_id: str) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{post_id}.json"
    if dest.exists() and dest.stat().st_size > 1000:
        return json.loads(dest.read_text())
    url = f"https://api.fxtwitter.com/{HANDLE}/status/{post_id}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                data = resp.read()
            dest.write_bytes(data)
            return json.loads(data)
        except Exception as error:  # noqa: BLE001
            last_error = error
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Could not fetch {post_id}: {last_error}")


def download(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return
    orig = url if "name=" in url else f"{url}?name=orig"
    req = urllib.request.Request(orig, headers={"User-Agent": USER_AGENT})
    last_error = None
    tmp = dest.with_name(dest.name + ".download")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                tmp.write_bytes(resp.read())
            if tmp.stat().st_size == 0:
                raise RuntimeError("empty image")
            save_as_webp(tmp, dest)
            tmp.unlink(missing_ok=True)
            return
        except Exception as error:  # noqa: BLE001
            last_error = error
            tmp.unlink(missing_ok=True)
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Could not download {url}: {last_error}")


def filename_from_url(url: str) -> str:
    name = url.rstrip("/").split("/")[-1].split("?")[0]
    return webp_filename(name, "image.webp")


def entity_map(content: dict) -> dict:
    raw = content.get("entityMap") or []
    mapped = {}
    if isinstance(raw, dict):
        for key, value in raw.items():
            mapped[str(key)] = value.get("value", value) if isinstance(value, dict) else value
        return mapped
    for item in raw:
        if isinstance(item, dict) and "key" in item:
            mapped[str(item["key"])] = item.get("value") or {}
    return mapped


def media_by_id(article: dict) -> dict:
    found = {}
    for item in article.get("media_entities") or []:
        media_id = str(item.get("media_id") or "")
        info = item.get("media_info") or {}
        url = info.get("original_img_url")
        if media_id and url:
            found[media_id] = {
                "url": url,
                "width": info.get("original_img_width"),
                "height": info.get("original_img_height"),
            }
    return found


def apply_styles(text: str, ranges: list) -> str:
    if not text:
        return ""
    events = []
    for item in ranges or []:
        style = item.get("style")
        start = int(item.get("offset") or 0)
        end = start + int(item.get("length") or 0)
        if style in {"Bold", "Italic"} and 0 <= start < end <= len(text):
            events.append((start, 1, style))
            events.append((end, 0, style))
    events.sort()
    pieces = []
    cursor = 0
    active = []
    index = 0
    while cursor < len(text) or index < len(events):
        next_pos = events[index][0] if index < len(events) else len(text)
        if next_pos > cursor:
            chunk = html.escape(text[cursor:next_pos])
            wrapped = chunk
            if "Italic" in active:
                wrapped = f"<em>{wrapped}</em>"
            if "Bold" in active:
                wrapped = f"<strong>{wrapped}</strong>"
            pieces.append(wrapped)
            cursor = next_pos
        while index < len(events) and events[index][0] == cursor:
            _, kind, style = events[index]
            if kind == 1:
                active.append(style)
            elif style in active:
                active.remove(style)
            index += 1
        if index >= len(events) and cursor >= len(text):
            break
        if next_pos == cursor and index < len(events) and events[index][0] == cursor:
            continue
        if cursor >= len(text):
            break
    return "".join(pieces)


def render_blocks(article: dict, image_dir: Path, rel_prefix: str) -> tuple[str, int, list]:
    content = article.get("content") or {}
    blocks = content.get("blocks") or []
    entities = entity_map(content)
    media = media_by_id(article)
    html_parts = []
    inline_count = 0
    missing = []
    for block in blocks:
        kind = block.get("type") or "unstyled"
        if kind == "atomic":
            ranges = block.get("entityRanges") or []
            placed = False
            for item in ranges:
                entity = entities.get(str(item.get("key"))) or {}
                if entity.get("type") != "MEDIA":
                    missing.append(f"unsupported entity {entity.get('type')}")
                    continue
                for media_item in (entity.get("data") or {}).get("mediaItems") or []:
                    media_id = str(media_item.get("mediaId") or "")
                    info = media.get(media_id)
                    if not info:
                        missing.append(f"missing media {media_id}")
                        continue
                    name = filename_from_url(info["url"])
                    download(info["url"], image_dir / name)
                    inline_count += 1
                    dims = ""
                    if info.get("width") and info.get("height"):
                        dims = f' width="{int(info["width"])}" height="{int(info["height"])}"'
                    html_parts.append(
                        '<figure class="story-figure">'
                        f'<img src="{html.escape(rel_prefix + name)}" alt="" '
                        f'loading="lazy" decoding="async"{dims}>'
                        "</figure>"
                    )
                    placed = True
            if not placed:
                missing.append("atomic block without a recoverable image")
            continue
        tag = {"header-one": "h2", "header-two": "h3"}.get(kind, "p")
        css = "story-heading" if tag != "p" else "story-p"
        inner = apply_styles(block.get("text") or "", block.get("inlineStyleRanges") or [])
        html_parts.append(f'<{tag} class="{css}">{inner}</{tag}>')
    return "\n".join(html_parts), inline_count, missing


def catalog_chapters() -> list:
    data = json.loads((ROOT / "data" / "series.json").read_text())
    series = next(item for item in data["series"] if item["id"] == SERIES_ID)
    chapters = list(series["chapters"])
    chapters.sort(key=lambda chapter: (chapter.get("published_date") or "", chapter.get("created_at") or ""))
    for index, chapter in enumerate(chapters, 1):
        chapter["number"] = index
    return chapters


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


def page_html(chapter: dict, article: dict, body: str, cover_name: str | None, prev_chapter: dict | None, next_chapter: dict | None) -> str:
    title = chapter["title"]
    post_id = chapter["id"]
    description = chapter.get("caption") or f"{title} by BoringBattlecry."
    words = chapter.get("word_count")
    date = chapter.get("published_date") or ""
    x_url = chapter["url"]
    wattpad = chapter.get("wattpad_url")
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
    wattpad_link = ""
    if wattpad:
        wattpad_link = (
            f'<a class="read-link" href="{html.escape(wattpad)}" target="_blank" rel="noopener noreferrer">Read on Wattpad</a>'
        )
    meta_bits = []
    if date:
        meta_bits.append(f'<time datetime="{html.escape(date)}">{html.escape(date)}</time>')
    if isinstance(words, int) and words > 0:
        meta_bits.append(f"{words:,} words")
    meta = " · ".join(meta_bits)
    caption = chapter.get("caption") or ""
    caption_html = f'<p class="caption">{html.escape(caption)}</p>' if caption.strip() else ""
    og_image = f"{SITE}/read/{post_id}/images/{cover_name}" if cover_name else f"{SITE}/assets/og-image.png"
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
  <meta property="og:url" content="{SITE}/read/{html.escape(post_id)}/">
  <meta property="og:image" content="{html.escape(og_image)}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title)}">
  <meta name="twitter:description" content="{html.escape(description)}">
  <meta name="twitter:image" content="{html.escape(og_image)}">
  <link rel="icon" href="{ICON}">
{THEME_SCRIPT}
  <link rel="stylesheet" href="../../styles.css">
</head>
<body class="page-read" data-page="read" data-series="{SERIES_ID}" data-chapter="{html.escape(post_id)}">
  <a class="skip" href="#story">Skip to story</a>

  <header class="masthead">
    <div class="wrap">
      <div class="brand-row">
        <a class="back" href="../../series/{SERIES_ID}/">← BoringBattlecry's X Articles</a>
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
        <a class="read-link" href="{html.escape(x_url)}" target="_blank" rel="noopener noreferrer">Read on X</a>
        {wattpad_link}
      </div>
      {cover_html}
      <div class="story-body">
{body}
      </div>
    </article>
    <nav class="story-nav" aria-label="Chapter navigation">
      {nav_prev}
      <a class="read-nav-link" href="../../series/{SERIES_ID}/">All chapters</a>
      {nav_next}
    </nav>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <p>This page hosts the original X Article text and pictures. The original post remains on X.</p>
    </div>
  </footer>

  <script src="../../read.js"></script>
</body>
</html>
"""


def main() -> None:
    chapters = catalog_chapters()
    by_id = {chapter["id"]: chapter for chapter in chapters}
    missing_ids = [post_id for post_id in CHAPTER_IDS if post_id not in by_id]
    if missing_ids:
        raise SystemExit(f"Catalog is missing chapters: {missing_ids}")
    report = []
    for index, chapter in enumerate(chapters):
        post_id = chapter["id"]
        payload = fetch_json(post_id)
        article = payload["tweet"]["article"]
        page_dir = ROOT / "read" / post_id
        image_dir = page_dir / "images"
        image_dir.mkdir(parents=True, exist_ok=True)
        cover_name = None
        cover_url = ((article.get("cover_media") or {}).get("media_info") or {}).get("original_img_url")
        if cover_url:
            cover_name = filename_from_url(cover_url)
            download(cover_url, image_dir / cover_name)
        body, inline_count, missing = render_blocks(article, image_dir, "images/")
        prev_chapter = chapters[index - 1] if index else None
        next_chapter = chapters[index + 1] if index + 1 < len(chapters) else None
        (page_dir / "index.html").write_text(
            page_html(chapter, article, body, cover_name, prev_chapter, next_chapter),
            encoding="utf-8",
        )
        report.append(
            {
                "id": post_id,
                "title": chapter["title"],
                "inline_images": inline_count,
                "cover": bool(cover_name),
                "missing": missing,
                "source": f"https://api.fxtwitter.com/{HANDLE}/status/{post_id}",
            }
        )
        print(f"{chapter['number']:02d} {chapter['title']}: {inline_count} inline images")
        time.sleep(0.05)
    Path("/tmp/hosted-chapters-report.json").write_text(json.dumps(report, indent=2) + "\n")
    problems = [item for item in report if item["missing"]]
    if problems:
        raise SystemExit(f"Recovered pages with missing media: {problems}")


if __name__ == "__main__":
    main()
