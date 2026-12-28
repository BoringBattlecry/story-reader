#!/usr/bin/env python3
"""Build hosted reading pages for Guardbro's Harry Potter and the Sorcerer's Tsundere.

The Wattpad story was removed. Guardbro now keeps the books in published Google
Docs. This script fetches those docs, copies the story text faithfully, stores
images locally, and writes one hosted page per book under read/.
"""

from __future__ import annotations

import gzip
import html
import json
import re
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path("/tmp/guardbro-docs")
USER_AGENT = "StoryReaderCheck/1.0"
SITE = "https://boringbattlecry.github.io/story-reader"
AUTHOR = "Guardbro"
SERIES_ID = "wattpad-guardbro-harry-potter-and-the-sorcerers-tsundere"
SERIES_TITLE = "Harry Potter and the Sorcerer's Tsundere"
COVER_URL = "https://img.wattpad.com/cover/418450817-256-k565184.jpg"

DOCS = {
    "doc1": "https://docs.google.com/document/d/e/2PACX-1vTCyvYG20DIbcuwXhC1nOdRzQLF4YL5JF5B6mlpToCP34eKcuRZqQX7ykxruu-hLMGr-ZWEi8dptgu3/pub",
    "doc2": "https://docs.google.com/document/d/e/2PACX-1vReZgHoNJHJCGJNUmrz6JCzmPZE9tKBppyeyCPLkwqIdIsMhfg2IFiikzQ8boUkILLy8_wyhsBNlLIx/pub",
    "doc3": "https://docs.google.com/document/d/e/2PACX-1vSpRIU7tqFGzFsRhoI4dpyrOCTARma7n4GbvxKAUtx3543oWiPIDv0r1XtOwhiBHIK4HZ4zCejYVBFe/pub",
    "doc4": "https://docs.google.com/document/d/e/2PACX-1vT1gapnBmwT20IxSnSGw_XO9X1npspJf3k7O9oOXC19TBi1cztXdApIIdn4khk7ckD7LBvNAsu5IXug/pub",
    "doc5": "https://docs.google.com/document/d/e/2PACX-1vT-qEpoLhSZ5tiFcGScOUsnWvuYaP2PREhoysplKVRAyyaQfwPTxrw5_lp1SmB3Kb4WMvnDjuyb1KbP/pub",
}

UPLOAD_FALLBACKS = {
    "doc1": Path("/home/ubuntu/.cursor/projects/agent-repos-story-reader/uploads/doc1_0429.html"),
    "doc2": Path("/home/ubuntu/.cursor/projects/agent-repos-story-reader/uploads/doc2_ba51.html"),
    "doc3": Path("/home/ubuntu/.cursor/projects/agent-repos-story-reader/uploads/doc3_43c8.html"),
}

STOP_HEADINGS = {
    "bottom",
    "working",
    "working line (dont read below here ya gits)",
    "work line do not read below",
    "work line do not read below`",
}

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
            with urllib.request.urlopen(req, timeout=90) as resp:
                data = resp.read()
                encoding = (resp.headers.get("Content-Encoding") or "").lower()
            if data[:2] == b"\x1f\x8b" or encoding == "gzip":
                data = gzip.decompress(data)
            return data
        except Exception as error:  # noqa: BLE001
            last_error = error
            time.sleep(2 ** attempt)
    raise RuntimeError(f"Could not fetch {url}: {last_error}")


def load_doc_html(doc_id: str) -> str:
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = CACHE / f"{doc_id}.html"
    try:
        data = fetch_bytes(DOCS[doc_id], accept="text/html")
        dest.write_bytes(data)
        return data.decode("utf-8", errors="replace")
    except Exception as error:  # noqa: BLE001
        if dest.exists() and dest.stat().st_size > 0:
            print(f"Using cached {doc_id}: {error}")
            return dest.read_text(errors="replace")
        fallback = UPLOAD_FALLBACKS.get(doc_id)
        if fallback and fallback.exists():
            print(f"Using uploaded fallback for {doc_id}: {error}")
            return fallback.read_text(errors="replace")
        raise


def looks_like_image(path: Path) -> bool:
    header = path.read_bytes()[:16]
    return (
        header.startswith(b"\xff\xd8\xff")
        or header.startswith(b"\x89PNG\r\n\x1a\n")
        or header.startswith(b"GIF87a")
        or header.startswith(b"GIF89a")
        or header.startswith(b"RIFF")
    )


def image_extension(path: Path) -> str:
    header = path.read_bytes()[:16]
    if header.startswith(b"\x89PNG"):
        return ".png"
    if header.startswith(b"GIF8"):
        return ".gif"
    if header.startswith(b"RIFF"):
        return ".webp"
    return ".jpg"


def download_image(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0 and looks_like_image(dest):
        return
    data = fetch_bytes(url)
    dest.write_bytes(data)
    if not looks_like_image(dest):
        dest.unlink(missing_ok=True)
        raise RuntimeError(f"not an image: {url}")


def normalize_heading(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip().lower().replace("’", "'")


def is_stop_heading(text: str) -> bool:
    return normalize_heading(text) in STOP_HEADINGS


def is_book_heading(text: str) -> bool:
    return bool(re.fullmatch(r"book\s+[0-9]+", normalize_heading(text)))


def is_chapter_heading(text: str) -> bool:
    value = normalize_heading(text)
    if not value:
        return False
    if is_book_heading(value):
        return False
    return bool(
        re.match(r"^(ch|chapter)", value)
        or re.match(r"^\[.+\]$", value)
    )


class GoogleDocParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_contents = False
        self.depth = 0
        self.in_style = False
        self.css = []
        self.italic_classes: set[str] = set()
        self.bold_classes: set[str] = set()
        self.underline_classes: set[str] = set()
        self.blocks: list[dict] = []
        self._block_tag: str | None = None
        self._chunks: list[str] = []
        self._plain: list[str] = []
        self._span_stack: list[tuple[bool, bool, bool]] = []
        self._fmt = (False, False, False)
        self.images: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        ad = {key: value or "" for key, value in attrs}
        if tag == "div" and ad.get("id") == "contents":
            self.in_contents = True
            self.depth = 1
            return
        if not self.in_contents:
            return
        if tag == "div":
            self.depth += 1
        if tag == "style":
            self.in_style = True
            return
        if tag in {"p", "h1", "h2", "h3", "h4", "h5", "h6"}:
            self._block_tag = tag
            self._chunks = []
            self._plain = []
            return
        if self._block_tag is None:
            if tag == "img" and ad.get("src"):
                self.blocks.append({"type": "img", "src": ad["src"]})
                self.images.append(ad["src"])
            return
        if tag == "br":
            self._chunks.append("<br>")
            self._plain.append("\n")
            return
        if tag == "img" and ad.get("src"):
            self.blocks.append({"type": "img", "src": ad["src"]})
            self.images.append(ad["src"])
            return
        if tag == "span":
            classes = set((ad.get("class") or "").split())
            italic = self._fmt[0] or bool(classes & self.italic_classes)
            bold = self._fmt[1] or bool(classes & self.bold_classes)
            underline = self._fmt[2] or bool(classes & self.underline_classes)
            self._span_stack.append(self._fmt)
            self._open_fmt((italic, bold, underline))
            return
        if tag in {"i", "em"}:
            self._span_stack.append(self._fmt)
            self._open_fmt((True, self._fmt[1], self._fmt[2]))
            return
        if tag in {"b", "strong"}:
            self._span_stack.append(self._fmt)
            self._open_fmt((self._fmt[0], True, self._fmt[2]))
            return
        if tag == "u":
            self._span_stack.append(self._fmt)
            self._open_fmt((self._fmt[0], self._fmt[1], True))

    def handle_endtag(self, tag: str) -> None:
        if not self.in_contents:
            return
        if tag == "style":
            self.in_style = False
            self._parse_css("".join(self.css))
            return
        if tag in {"span", "i", "em", "b", "strong", "u"} and self._span_stack:
            previous = self._span_stack.pop()
            self._open_fmt(previous)
            return
        if tag == self._block_tag:
            self._close_fmt()
            text = "".join(self._plain)
            inner = "".join(self._chunks)
            self.blocks.append(
                {
                    "type": self._block_tag,
                    "text": text,
                    "html": inner,
                }
            )
            self._block_tag = None
            self._chunks = []
            self._plain = []
            self._fmt = (False, False, False)
            return
        if tag == "div":
            self.depth -= 1
            if self.depth <= 0:
                self.in_contents = False

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self.css.append(data)
            return
        if not self.in_contents or self._block_tag is None:
            return
        self._plain.append(data)
        self._chunks.append(html.escape(data))

    def _open_fmt(self, nxt: tuple[bool, bool, bool]) -> None:
        italic, bold, underline = self._fmt
        n_italic, n_bold, n_underline = nxt
        if underline and not n_underline:
            self._chunks.append("</u>")
        if bold and not n_bold:
            self._chunks.append("</strong>")
        if italic and not n_italic:
            self._chunks.append("</em>")
        if n_italic and not italic:
            self._chunks.append("<em>")
        if n_bold and not bold:
            self._chunks.append("<strong>")
        if n_underline and not underline:
            self._chunks.append("<u>")
        self._fmt = nxt

    def _close_fmt(self) -> None:
        self._open_fmt((False, False, False))
        self._span_stack = []

    def _parse_css(self, css: str) -> None:
        for class_name, body in re.findall(r"\.(c\d+)\{([^}]+)\}", css):
            if "font-style:italic" in body:
                self.italic_classes.add(class_name)
            if "font-weight:700" in body or "font-weight:bold" in body:
                self.bold_classes.add(class_name)
            if "text-decoration:underline" in body:
                self.underline_classes.add(class_name)


def parse_doc(doc_html: str) -> GoogleDocParser:
    parser = GoogleDocParser()
    parser.feed(doc_html)
    parser.close()
    return parser


def split_books(doc1: GoogleDocParser) -> dict[int, list[dict]]:
    books: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    current = 1
    started = False
    for block in doc1.blocks:
        if block["type"].startswith("h") and is_stop_heading(block.get("text") or ""):
            break
        heading = block.get("text") or ""
        if block["type"].startswith("h") and is_book_heading(heading):
            current = int(re.search(r"[0-9]+", heading).group())
            started = True
            continue
        if not started:
            books[1].append(block)
            continue
        books[current].append(block)
    return books


def take_until_stop(blocks: list[dict], skip_book_heading: bool = True) -> list[dict]:
    kept = []
    for block in blocks:
        text = block.get("text") or ""
        if block["type"].startswith("h") and is_stop_heading(text):
            break
        if skip_book_heading and block["type"].startswith("h") and is_book_heading(text):
            continue
        kept.append(block)
    return kept


def render_blocks(blocks: list[dict], image_dir: Path, image_map: dict[str, str]) -> tuple[str, int, int]:
    parts = []
    words = 0
    chapters = 0
    inline_index = 0
    for block in blocks:
        if block["type"] == "img":
            src = block["src"]
            name = image_map.get(src)
            if not name:
                inline_index += 1
                tmp = image_dir / f".inline-{inline_index}"
                download_image(src, tmp)
                name = f"inline-{inline_index:02d}{image_extension(tmp)}"
                tmp.replace(image_dir / name)
                image_map[src] = name
            parts.append(
                '<figure class="story-figure">'
                f'<img src="images/{html.escape(name)}" alt="" loading="lazy" decoding="async">'
                "</figure>"
            )
            continue
        text = (block.get("text") or "").replace("\xa0", " ").strip()
        inner = block.get("html") or ""
        inner_text = re.sub(r"<[^>]+>", "", inner).replace("\xa0", " ").strip()
        if not text and not inner_text:
            continue
        words += len(re.findall(r"\S+", text))
        tag = block["type"]
        if tag.startswith("h"):
            if is_chapter_heading(text):
                chapters += 1
            level = "h2" if tag in {"h1", "h2"} else "h3"
            parts.append(f'<{level} class="story-heading">{inner}</{level}>')
        else:
            parts.append(f'<p class="story-p">{inner}</p>')
    return "\n".join(parts), words, chapters


def page_html(
    *,
    book_number: int,
    chapter_id: str,
    body: str,
    words: int,
    cover_name: str | None,
    source_links: list[tuple[str, str]],
    prev_book: dict | None,
    next_book: dict | None,
) -> str:
    title = f"Book {book_number}"
    description = f"{title} of {SERIES_TITLE} by {AUTHOR}."
    cover_html = ""
    og_image = f"{SITE}/assets/og-image.png"
    if cover_name:
        cover_html = (
            '<figure class="story-figure story-cover">'
            f'<img src="images/{html.escape(cover_name)}" alt="" decoding="async">'
            "</figure>"
        )
        og_image = f"{SITE}/read/{chapter_id}/images/{cover_name}"
    source_html = "\n        ".join(
        f'<a class="read-link" href="{html.escape(url)}" target="_blank" rel="noopener noreferrer">{html.escape(label)}</a>'
        for label, url in source_links
    )
    nav_prev = (
        f'<a class="read-nav-link" href="../{html.escape(prev_book["id"])}/">← {html.escape(prev_book["title"])}</a>'
        if prev_book
        else "<span></span>"
    )
    nav_next = (
        f'<a class="read-nav-link" href="../{html.escape(next_book["id"])}/">{html.escape(next_book["title"])} →</a>'
        if next_book
        else "<span></span>"
    )
    meta = f"by {html.escape(AUTHOR)} · {words:,} words"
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
      <p class="chapter-kicker">{html.escape(title)}</p>
      <h1>{html.escape(title)}</h1>
      <p class="meta">{meta}</p>
      <div class="chapter-actions story-source-links">
        <button type="button" class="read-toggle" id="read-toggle" aria-pressed="false">Mark as read</button>
        {source_html}
      </div>
      {cover_html}
      <div class="story-body">
{body}
      </div>
    </article>
    <nav class="story-nav" aria-label="Book navigation">
      {nav_prev}
      <a class="read-nav-link" href="../../series/{html.escape(SERIES_ID)}/">All books</a>
      {nav_next}
    </nav>
  </main>

  <footer class="site-footer">
    <div class="wrap">
      <p>This page hosts a local copy of Guardbro's book. The original text remains in the linked Google Doc.</p>
    </div>
  </footer>

  <script src="../../read.js"></script>
</body>
</html>
"""


def save_cover(image_dir: Path) -> str:
    tmp = image_dir / ".cover-download"
    download_image(COVER_URL, tmp)
    name = f"cover{image_extension(tmp)}"
    tmp.replace(image_dir / name)
    return name


def main() -> None:
    parsed = {doc_id: parse_doc(load_doc_html(doc_id)) for doc_id in DOCS}
    books_from_doc1 = split_books(parsed["doc1"])
    book_blocks = {
        1: take_until_stop(books_from_doc1[1], skip_book_heading=False),
        2: take_until_stop(books_from_doc1[2], skip_book_heading=False),
        3: take_until_stop(books_from_doc1[3], skip_book_heading=False),
        4: take_until_stop(parsed["doc2"].blocks),
        5: take_until_stop(parsed["doc3"].blocks) + take_until_stop(parsed["doc4"].blocks, skip_book_heading=False),
        6: take_until_stop(parsed["doc5"].blocks),
    }
    sources = {
        1: [("Read on Google Docs", DOCS["doc1"])],
        2: [("Read on Google Docs", DOCS["doc1"])],
        3: [("Read on Google Docs", DOCS["doc1"])],
        4: [("Read on Google Docs", DOCS["doc2"])],
        5: [("Read on Google Docs", DOCS["doc3"]), ("Continued in Google Doc 4", DOCS["doc4"])],
        6: [("Read on Google Docs", DOCS["doc5"])],
    }
    catalog_books = []
    report = []
    for number in range(1, 7):
        chapter_id = f"guardbro-book-{number}"
        catalog_books.append({"id": chapter_id, "title": f"Book {number}", "number": number})

    for index, number in enumerate(range(1, 7)):
        chapter_id = f"guardbro-book-{number}"
        page_dir = ROOT / "read" / chapter_id
        image_dir = page_dir / "images"
        image_dir.mkdir(parents=True, exist_ok=True)
        cover_name = save_cover(image_dir)
        image_map: dict[str, str] = {}
        body, words, chapters = render_blocks(book_blocks[number], image_dir, image_map)
        prev_book = catalog_books[index - 1] if index else None
        next_book = catalog_books[index + 1] if index + 1 < len(catalog_books) else None
        (page_dir / "index.html").write_text(
            page_html(
                book_number=number,
                chapter_id=chapter_id,
                body=body,
                words=words,
                cover_name=cover_name,
                source_links=sources[number],
                prev_book=prev_book,
                next_book=next_book,
            ),
            encoding="utf-8",
        )
        report.append(
            {
                "book": number,
                "id": chapter_id,
                "path": f"read/{chapter_id}/",
                "words": words,
                "chapters": chapters,
                "sources": [url for _, url in sources[number]],
            }
        )
        print(f"Wrote Book {number}: {words} words, {chapters} chapter headings")

    report_path = Path("/tmp/guardbro-hosted-books-report.json")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {report_path}")


if __name__ == "__main__":
    main()
