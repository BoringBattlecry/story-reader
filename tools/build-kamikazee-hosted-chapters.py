#!/usr/bin/env python3
"""Build hosted reading pages for Kamikazee's cartoon posts.

Images for this series live in BoringBattlecry/story-reader-media at the same
relative path and are referenced by absolute URL. Commit each new image there
and wait until it is live before merging the matching page in this repository.
"""

from __future__ import annotations

import argparse
import html
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from save_webp import save_as_webp, webp_filename

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://boringbattlecry.github.io/story-reader"
MEDIA_BASE = "https://boringbattlecry.github.io/story-reader-media"
SERIES_MEDIA_BASE = {
    "kamikazeeai-art-cartoons": MEDIA_BASE,
}
AUTHOR = "Kamikazee"
SERIES_ID = "kamikazeeai-art-cartoons"
HANDLE = "kamikazeeai_art"
MEDIA_CACHE = Path("/tmp/story-reader-media-kamikazee")
USER_AGENT = "StoryReaderCheck/1.0"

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


def looks_like_image(path: Path) -> bool:
    header = path.read_bytes()[:12]
    return (
        header.startswith(b"\xff\xd8\xff")
        or header.startswith(b"\x89PNG\r\n\x1a\n")
        or header[:6] in {b"GIF87a", b"GIF89a"}
        or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    )


def webp_size(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return width, height
    if chunk == b"VP8 " and len(data) >= 30:
        # Lossy frames store a 3-byte tag, then the 0x9d012a start code, then size.
        start = 23
        if data[start : start + 3] != b"\x9d\x01\x2a":
            return None
        width = int.from_bytes(data[start + 3 : start + 5], "little") & 0x3FFF
        height = int.from_bytes(data[start + 5 : start + 7], "little") & 0x3FFF
        return width, height
    if chunk == b"VP8L" and len(data) >= 25:
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return width, height
    return None


def image_size(path: Path) -> tuple[int, int] | None:
    size = webp_size(path)
    if size:
        return size
    return None


def catalog_series(series_id: str) -> dict:
    data = json.loads((ROOT / "data" / "series.json").read_text())
    return next(item for item in data["series"] if item["id"] == series_id)


def numbered_chapters(series: dict) -> list:
    chapters = list(series["chapters"])
    chapters.sort(key=lambda chapter: (chapter.get("published_date") or "", chapter.get("created_at") or ""))
    for index, chapter in enumerate(chapters, 1):
        chapter["number"] = index
    return chapters


def filename_from_url(url: str) -> str:
    name = url.rstrip("/").split("/")[-1].split("?")[0]
    return webp_filename(name, "image.webp")


def series_media_base(series_id: str = SERIES_ID) -> str:
    return SERIES_MEDIA_BASE[series_id]


def media_image_url(chapter_id: str, name: str) -> str:
    return f"{series_media_base()}/read/{chapter_id}/images/{webp_filename(name)}"


def media_repo_root() -> Path | None:
    env = os.environ.get("STORY_READER_MEDIA_ROOT")
    candidates = []
    if env:
        candidates.append(Path(env))
    candidates.append(ROOT.parent / "story-reader-media")
    for path in candidates:
        if path.is_dir():
            return path
    return None


def fetch_media_bytes(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            if getattr(resp, "status", 200) != 200:
                raise RuntimeError(f"{url} returned {resp.status}")
            return resp.read()
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"{url} returned {error.code}") from error


def ensure_live_media(url: str) -> None:
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            status = getattr(resp, "status", 200)
            if status != 200:
                raise RuntimeError(f"{url} returned {status}")
    except urllib.error.HTTPError as error:
        if error.code in {403, 405, 501}:
            fetch_media_bytes(url)
            return
        raise RuntimeError(
            f"{url} is not live ({error.code}). Commit the image to "
            "BoringBattlecry/story-reader-media and wait for GitHub Pages."
        ) from error


def local_media_image(chapter_id: str, name: str) -> Path | None:
    filename = webp_filename(name)
    roots = []
    media_root = media_repo_root()
    if media_root is not None:
        roots.append(media_root)
    roots.append(MEDIA_CACHE)
    for root in roots:
        for candidate in (root / "read" / chapter_id / "images" / filename, root / "read" / chapter_id / "images" / name):
            if candidate.exists() and candidate.stat().st_size > 0:
                return candidate
    return None


def ensure_media_image(chapter_id: str, name: str) -> Path:
    filename = webp_filename(name)
    found = local_media_image(chapter_id, filename)
    if found is not None:
        dest = found
        if found.suffix.lower() != ".webp":
            dest = MEDIA_CACHE / "read" / chapter_id / "images" / filename
            save_as_webp(found, dest)
        ensure_live_media(media_image_url(chapter_id, filename))
        return dest
    url = media_image_url(chapter_id, filename)
    data = fetch_media_bytes(url)
    dest = MEDIA_CACHE / "read" / chapter_id / "images" / filename
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    return dest


def page_html(
    *,
    series_id: str,
    series_title: str,
    chapter: dict,
    body: str,
    prev_chapter: dict | None,
    next_chapter: dict | None,
    source_url: str,
    og_image_name: str | None,
) -> str:
    title = chapter["title"]
    chapter_id = chapter["id"]
    description = f"{title} by {AUTHOR}."
    date = chapter.get("published_date") or ""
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
    meta = " · ".join(meta_bits)
    caption = chapter.get("caption") or ""
    caption_html = f'<p class="caption">{html.escape(caption)}</p>' if caption.strip() else ""
    og_image = media_image_url(chapter_id, og_image_name) if og_image_name else f"{SITE}/assets/og-image.png"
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
        <a class="read-link" href="{html.escape(source_url)}" target="_blank" rel="noopener noreferrer">Read on X</a>
      </div>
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
      <p>This page hosts the original comic images. The original post remains on X.</p>
    </div>
  </footer>

  <script src="../../read.js"></script>
</body>
</html>
"""


def chapter_image_names(chapter: dict, image_dir: Path) -> list[str]:
    names: list[str] = []
    for url in chapter.get("image_urls") or []:
        names.append(Path(str(url).split("?")[0]).name)
    if names:
        return names
    if image_dir.exists():
        return sorted(path.name for path in image_dir.iterdir() if path.is_file())
    return []


def copy_source_images(findings: dict, source_dir: Path) -> None:
    media_root = media_repo_root()
    if media_root is None:
        raise SystemExit(
            "Set STORY_READER_MEDIA_ROOT to a checkout of BoringBattlecry/story-reader-media. "
            "Kamikazee images are committed there, not in this repository."
        )
    for entry in findings["entries"]:
        dest_dir = media_root / "read" / entry["id"] / "images"
        dest_dir.mkdir(parents=True, exist_ok=True)
        for name in entry["images"]:
            src = source_dir / name
            dest = dest_dir / webp_filename(name)
            if not src.exists():
                raise FileNotFoundError(src)
            if dest.exists() and dest.stat().st_size > 0 and src.suffix.lower() == ".webp" and dest.stat().st_size == src.stat().st_size:
                continue
            save_as_webp(src, dest)


def catalog_from_findings(findings: dict) -> dict:
    series_meta = findings["series"]
    chapters = []
    for entry in findings["entries"]:
        local_images = [media_image_url(entry["id"], name) for name in entry["images"]]
        chapters.append(
            {
                "id": entry["id"],
                "title": entry["title"],
                "url": entry["url"],
                "created_at": entry["created_at"],
                "published_date": entry["published_date"],
                "caption": entry.get("caption") or "",
                "word_count": 0,
                "cover_url": local_images[0],
                "image_urls": local_images,
            }
        )
    return {
        "id": series_meta["id"],
        "title": series_meta["title"],
        "author": series_meta["author"],
        "author_handle": series_meta["author_handle"],
        "author_url": series_meta["author_url"],
        "source_type": series_meta["source_type"],
        "tags": list(series_meta.get("tags") or []),
        "description": series_meta["description"],
        "chapters": chapters,
    }


def insert_series(series: dict) -> None:
    catalog_path = ROOT / "data" / "series.json"
    text = catalog_path.read_text(encoding="utf-8")
    data = json.loads(text)
    existing = next((item for item in data["series"] if item["id"] == series["id"]), None)
    if existing is not None:
        existing.clear()
        existing.update(series)
        catalog_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    fragment = json.dumps(series, indent=2, ensure_ascii=False)
    indented = "\n".join(("    " + line if line else line) for line in fragment.splitlines())
    needle = "\n    }\n  ]\n}\n"
    if not text.endswith(needle) and not text.endswith(needle[:-1]):
        # Fall back to a structured rewrite only if the catalog ending is unexpected.
        data["series"].append(series)
        catalog_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    if text.endswith("\n"):
        stripped = text[:-1]
    else:
        stripped = text
    if not stripped.endswith("    }\n  ]\n}"):
        data["series"].append(series)
        catalog_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return
    updated = stripped[: -len("    }\n  ]\n}")] + "    },\n" + indented + "\n  ]\n}\n"
    catalog_path.write_text(updated, encoding="utf-8")
    json.loads(catalog_path.read_text(encoding="utf-8"))


def write_series_page() -> None:
    source = ROOT / "series" / "gremfoid-gremfoids-cartoons" / "index.html"
    dest_dir = ROOT / "series" / SERIES_ID
    dest_dir.mkdir(parents=True, exist_ok=True)
    html_text = source.read_text(encoding="utf-8").replace(
        "https://boringbattlecry.github.io/story-reader/series/gremfoid-gremfoids-cartoons/",
        f"https://boringbattlecry.github.io/story-reader/series/{SERIES_ID}/",
    )
    (dest_dir / "index.html").write_text(html_text, encoding="utf-8")


def build_cartoons() -> list[dict]:
    series = catalog_series(SERIES_ID)
    chapters = numbered_chapters(series)
    report = []
    for index, chapter in enumerate(chapters):
        post_id = chapter["id"]
        page_dir = ROOT / "read" / post_id
        page_dir.mkdir(parents=True, exist_ok=True)
        media_root = media_repo_root()
        image_dir = (media_root / "read" / post_id / "images") if media_root is not None else (MEDIA_CACHE / "read" / post_id / "images")
        names = chapter_image_names(chapter, image_dir)
        missing: list[str] = []
        figures = []
        cover_name = None
        if not names:
            missing.append("post has no recoverable cartoon images")
        for photo_index, name in enumerate(names, 1):
            dest_name = webp_filename(name)
            try:
                dest = ensure_media_image(post_id, dest_name)
            except Exception as error:  # noqa: BLE001
                missing.append(f"image {photo_index}: {error}")
                continue
            if not dest.exists() or dest.stat().st_size == 0:
                missing.append(f"image {photo_index}: missing {name}")
                continue
            if not looks_like_image(dest):
                missing.append(f"image {photo_index}: not an image")
                continue
            if cover_name is None:
                cover_name = dest.name
            dims = ""
            size = image_size(dest)
            if size:
                dims = f' width="{int(size[0])}" height="{int(size[1])}"'
            alt = html.escape(f"{chapter['title']}, page {photo_index} of {len(names)}")
            figures.append(
                '<figure class="story-figure">'
                f'<img src="{html.escape(media_image_url(post_id, dest.name))}" alt="{alt}" '
                f'loading="lazy" decoding="async"{dims}>'
                "</figure>"
            )
        body = "\n".join(figures)
        prev_chapter = chapters[index - 1] if index else None
        next_chapter = chapters[index + 1] if index + 1 < len(chapters) else None
        (page_dir / "index.html").write_text(
            page_html(
                series_id=SERIES_ID,
                series_title=series["title"],
                chapter=chapter,
                body=body,
                prev_chapter=prev_chapter,
                next_chapter=next_chapter,
                source_url=chapter["url"],
                og_image_name=cover_name,
            ),
            encoding="utf-8",
        )
        report.append(
            {
                "series": SERIES_ID,
                "id": post_id,
                "title": chapter["title"],
                "inline_images": len(figures),
                "cover": bool(cover_name),
                "missing": missing,
            }
        )
        if chapter["number"] % 50 == 0 or chapter["number"] == len(chapters):
            print(f"Cartoon {chapter['number']:03d}/{len(chapters)} {chapter['title']}: {len(figures)} images")
    return report


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--findings", type=Path, help="Curated findings.json used to seed the catalog")
    parser.add_argument("--images", type=Path, help="Directory of local WebP files named in findings.json")
    parser.add_argument(
        "--media-root",
        type=Path,
        help="Checkout of BoringBattlecry/story-reader-media (or set STORY_READER_MEDIA_ROOT)",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.media_root:
        os.environ["STORY_READER_MEDIA_ROOT"] = str(args.media_root)
    if args.findings:
        findings = json.loads(args.findings.read_text(encoding="utf-8"))
        if args.images:
            copy_source_images(findings, args.images)
        insert_series(catalog_from_findings(findings))
        write_series_page()
    report = build_cartoons()
    Path("/tmp/kamikazee-hosted-chapters-report.json").write_text(json.dumps(report, indent=2) + "\n")
    problems = [item for item in report if item["missing"] or item["inline_images"] == 0]
    if problems:
        raise SystemExit(f"Recovered pages with problems: {problems[:8]} ({len(problems)} total)")
    print(f"Wrote {len(report)} hosted pages")


if __name__ == "__main__":
    main()
