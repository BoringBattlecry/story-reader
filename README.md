# BoringBattlecry's Story Reader

A fast, static reading index for stories published as X Articles. The master page lists every story in `data/series.json`. Each story has its own chapter page. Progress stays in this browser, and every chapter links out to the original post on X.

There is no build step and no dependency. Paths are relative, so GitHub Pages can serve the repository from `https://boringbattlecry.github.io/story-reader/` without rewriting URLs.

## Pages

| Page | Role |
| --- | --- |
| `index.html` | Master index. One card per story: summary, chapter count, and “X of Y read”. The card opens that story. |
| `series/<id>/index.html` | Chapter list for one story. Includes **← All Stories** back to the master index. |

The series page reads its id from the folder name (`series/boringbattlecry-x-articles/` loads the series with that `id`). The HTML shell is the same for every story.

## Enable GitHub Pages

1. Push this project to the `main` branch.
2. Open the repository **Settings → Pages**.
3. Under **Build and deployment**, choose **Deploy from a branch** (not GitHub Actions).
4. Set the branch to **`main`** and the folder to **`/ (root)`**, then save.

The site will be published at `https://boringbattlecry.github.io/story-reader/`. `.nojekyll` is included so Pages serves every file directly. Do not prefix asset or data links with `/`; a root-absolute path would miss the `/story-reader/` subpath.

## Preview locally

Fetch will not load the catalog from a `file://` URL. From the repository root:

```bash
python3 -m http.server 8000
```

Open `http://localhost:8000/`, then open a story card. The chapter page should load styles, script, and `data/series.json` from relative paths, and **← All Stories** should return to the index.

## What the chapter page does

- Chronological chapter numbers, title, published date, caption, word count, and estimated reading time (230 words per minute, only when `word_count` is a positive number).
- **Read on X** opens the original post in a new tab.
- Light and dark themes. The first visit follows `prefers-color-scheme`; the toggle stores `light` or `dark` in `localStorage` and applies on both pages.
- Reading progress in `localStorage`: mark a chapter read or unread, see “X of Y read” on the story page and on its index card, filter All / Unread / Read, search titles and captions, and sort oldest or newest first.
- **Continue reading** jumps to the earliest unread chapter.

Progress keys, shared by the index and every story page:

| Key | Value |
| --- | --- |
| `story-reader.theme` | `"light"` or `"dark"` |
| `story-reader.read` | `{ "<series id>": { "<chapter id>": true } }` |

## Catalog schema

Edit `data/series.json`. Keep the file as JSON (no comments). Chapter order in the file does not matter: the site sorts by `published_date`, then `created_at`, and numbers chapters from the oldest. `mattredegar-a-different-kind-of-bravery` is the exception. Its chapters stay in the listed part order, because Part 2 is dated a day before Part 1.

```json
{
  "site_title": "BoringBattlecry's Story Reader",
  "description": "Short introduction shown under the site title.",
  "series": [
    {
      "id": "unique-series-id",
      "title": "Series title",
      "author": "Author Name",
      "author_handle": "@handle",
      "author_url": "https://x.com/handle/articles",
      "source_type": "x-articles",
      "description": "What this series is.",
      "chapters": [
        {
          "id": "unique-within-the-series",
          "title": "Chapter title",
          "url": "https://x.com/handle/status/123",
          "created_at": "2026-10-28T17:52:59.000Z",
          "published_date": "2026-10-28",
          "caption": "Optional blurb. Use an empty string when there is none.",
          "word_count": 4805,
          "cover_url": null
        }
      ]
    }
  ]
}
```

| Field | Notes |
| --- | --- |
| `series[].id` | Stable id. The folder `series/<id>/` must use this exact id. Reading progress is stored under it. |
| `author`, `author_handle`, `author_url` | Shown on the index and as the outbound author link. `author_url` must be `http` or `https`. |
| `source_type` | `x-articles` is labeled “X Articles”. Any other short slug is shown with hyphens turned into spaces. |
| `chapters[].id` | Stable id, unique inside the series. |
| `url` | “Read on X” target. Must be `http` or `https`. |
| `published_date` | `YYYY-MM-DD`. This is the date on the card. |
| `created_at` | ISO timestamp used as a tiebreaker when two chapters share a date. |
| `caption` | Blurb under the title. An empty string hides it. |
| `word_count` | Number, or `null` when unknown. `null` hides both the count and the reading time. |
| `cover_url` | Optional image URL, or `null`. A failed image falls back to the chapter number. The index uses the first available cover. |

### Add a story

1. Append a series object to `data/series.json`.
2. Copy `series/boringbattlecry-x-articles/index.html` to `series/<id>/index.html`. Leave the HTML unchanged. The folder name is the series id.

Add a chapter by appending an object to that series’ `chapters`. Reload; no other file needs to change.
