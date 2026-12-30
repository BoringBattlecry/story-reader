# The Malfoiding Malfoiders Story Reader

A fast, static reading index for stories published as X Articles, on Wattpad, as Plastic Skillet download pages, on Archive of Our Own, and in published Google Docs. The master page lists every story in `data/series.json`, except a series marked `"hidden": true`. Each story has its own chapter page. Progress stays in this browser, and every chapter links out to the original post on X or Wattpad, to the Plastic Skillet download page, to the AO3 chapter, or to the Google Doc. A members-only section stays off the public catalog until a password is entered. Every cataloged series also has hosted reading pages on this site, with the original text and pictures. That includes BoringBattlecry's X Articles and the stories from DK, Cliff Cosmic, Nate, Veydrick, Sketchie, NomdyPlume, David Ford, Sensurround Q. Catgirl, QXR Game Master, Stories for the Road, and the other listed authors.

There is no build step and no dependency. Paths are relative, so GitHub Pages can serve the repository from `https://boringbattlecry.github.io/story-reader/` without rewriting URLs. Images for the `kamikazeeai-art-cartoons` series are hosted in [BoringBattlecry/story-reader-media](https://github.com/BoringBattlecry/story-reader-media) at the same relative path and referenced by absolute URL `https://boringbattlecry.github.io/story-reader-media/...`. New Kamikazee chapter images must be committed to the media repo first, and live, before the main page referencing them merges.

Link previews use `assets/og-image.png` (1200×630). The portrait on that banner is `assets/og-art.png`. Regenerate the banner with `python3 tools/render-og-image.py` after author names in `data/series.json` change. The script needs Chrome or Chromium.

## Pages

| Page | Role |
| --- | --- |
| `index.html` | Master index. The front page shows a uniform author grid (portrait, name, and a compact series count). Authors are grouped by the exact `author` string, so a writer with two handles still has one tile. BoringBattlecry stays first; every other author is alphabetical by display name (case-insensitive). Clicking an author opens that author’s stories below the grid (`#author=<slug>`). Search filters authors and matching stories. **Show all stories** lists every visible story. Stories inside a group follow that story’s newest chapter (`published_date`, then `created_at`), except Nate (@CristoTheRanger), whose trilogy stays in catalog order: Wedding Day, Honeymoon, then First Year of Marriage. Each story is a compact row: cover, title, chapter count, total words (or total pages, when the story has image pages and no positive word count), status, and “X of Y read”, plus a Continue link and a compact **Mark read** / **Mark unread** control that toggles every chapter in that series. Author portraits live in `assets/avatars/` and are mapped in `data/avatars.json`. Locked series stay off this grid and appear in a small **Locked section** at the bottom of the front page, above the bilingual letter. |
| `series/<id>/index.html` | Chapter list for one story. Includes **← All Stories** back to the master index. |
| `read/<chapter id>/index.html` | Hosted reading page for a cataloged chapter. Each card also keeps its original outbound link. |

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

Open `http://localhost:8000/`, then open a story. The chapter page should load styles, script, and `data/series.json` from relative paths, and **← All Stories** should return to the index. To preview the GitHub Pages subpath, serve the parent directory and open `/story-reader/`.

## What the chapter page does

- Chapter numbers, title, published date, caption, word count, and estimated reading time (230 words per minute, only when `word_count` is a positive number). A chapter with no positive word count and an `image_urls` list shows “N pages” instead, and the card shows every image in that list (or `cover_url` when none of those URLs can be used). X series are numbered in publication order. Wattpad and AO3 series keep the catalog order.
- **Read on X**, **Read on Wattpad**, **Read on Plastic Skillet**, **Read on AO3**, or **Read on Google Docs** opens the original post, download page, AO3 chapter, or Google Doc in a new tab. The author link uses `author_url`, and its label follows that URL: X, Wattpad, or AO3. A series may also set `wattpad_url`; that story is a **Wattpad** link beside the author link, and in the author’s section on the index. An X chapter may set its own `wattpad_url`; the card then shows **Read on Wattpad** beside **Read on X**. Each card also shows **Read here**, which opens the hosted page at `read/<chapter id>/`.
- Light and dark themes. The first visit follows `prefers-color-scheme`; the toggle stores `light` or `dark` in `localStorage` and applies on both pages.
- Reading progress in `localStorage`: mark a chapter read or unread, see “X of Y read” on the story page and on its index row, filter All / Unread / Read, and search titles and captions. The sort control defaults to **Newest first**. **Oldest first** is still the reading order. Choosing a sort applies for that view only; it is not stored. On X series, newest-first is most recent `published_date`, then `created_at`. On Wattpad series, AO3 series, and A Different Kind of Bravery, newest-first reverses the catalog order. It does not sort those by date, and it does not renumber chapters.
- **Toggle read/unread all** sits beside **Continue reading** on the story page. If any chapter is unread, it marks every chapter in that series read. If every chapter is already read, it marks every chapter unread. The same `story-reader.read` object is updated, so the index row, chapter cards, progress bar, and hosted reader stay in sync after a reload.
- **Continue reading** jumps to the earliest unread chapter in reading order. The sort control does not change that.

Progress keys, shared by the index and every story page:

| Key | Value |
| --- | --- |
| `story-reader.theme` | `"light"` or `"dark"` |
| `story-reader.read` | `{ "<series id>": { "<chapter id>": true } }` |

## Catalog schema

Edit `data/series.json`. Keep the file as JSON (no comments). For X series, chapter order in the file does not matter: the site sorts by `published_date`, then `created_at`, and numbers chapters from the oldest. These catalogs keep the listed order instead: `mattredegar-a-different-kind-of-bravery` (Part 2 is dated a day before Part 1), every `source_type` of `wattpad` (parts are already in reading order), and every `source_type` of `ao3` (chapters are already in reading order).

```json
{
  "site_title": "The Malfoiding Malfoiders Story Reader",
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
| `wattpad_url` | Optional `http` or `https` link to a Wattpad story, labeled **Wattpad**. Shown beside the X label in that author’s index section and beside the author link on the story page. |
| `source_type` | `x-articles`, `x-posts`, and `x-posts-and-articles` link out with “Read on X”. `x-posts` uses the same X label as long posts. `wattpad` links out with “Read on Wattpad” and keeps chapter order. `plasticskillet` links out with “Read on Plastic Skillet”. `ao3` links out with “Read on AO3” and keeps chapter order. `googledocs` links out with “Read on Google Docs” and keeps book order. |
| `platform`, `completed`, `mature` | Wattpad and AO3 fields. `completed` shows Ongoing or Completed. `mature: true` shows a Mature badge. Omitted on X series. |
| `hidden` | Optional. `true` keeps the series in the catalog and on its direct series and hosted-book URLs, and omits it from the main index, including author groups and the visible story count. |
| members-only | Stories in the members-only section are omitted from `data/series.json`, the author grid, search, and story lists. The front page shows a **Login** button. After the password is entered, that section lists the series and links to password-protected reading pages. |
| `story_cover_url` | Wattpad or AO3 cover used on the index. X series use the first chapter `cover_url`. |
| `ao3_work_id`, `ao3_author`, `ao3_username` | Optional AO3 work id and the AO3 byline, when they differ from the catalog author. |
| `chapters[].id` | Stable id, unique inside the series. |
| `url` | “Read on X”, “Read on Wattpad”, “Read on Plastic Skillet”, “Read on AO3”, or “Read on Google Docs” target. Must be `http` or `https`. |
| `chapters[].wattpad_url` | Optional `http` or `https` mirror on an X chapter. The card shows **Read on Wattpad** beside **Read on X**. Omitted on Wattpad series, which already use `url`. |
| `published_date` | `YYYY-MM-DD`. This is the date on the card. |
| `created_at` | ISO timestamp used as a tiebreaker when two chapters share a date. |
| `caption` | Blurb under the title. An empty string hides it. |
| `word_count` | Number, or `null` when unknown. A positive number shows the count and the reading time. `null` and `0` hide both. `0` with `image_urls` shows “N pages” instead, and a story whose chapters are all like that shows a page total on the index instead of a word total. |
| `cover_url` | Optional image URL, a site-root-relative hosted path such as `read/<chapter id>/images/<file>.webp`, an absolute `https://boringbattlecry.github.io/story-reader-media/read/<chapter id>/images/<file>.webp` URL for `kamikazeeai-art-cartoons`, or `null`. A failed image falls back to the chapter number. On the index, X series use the first available chapter cover. |
| `image_urls` | Optional list of image URLs for an image chapter, such as a comic. The chapter card shows each `http` or `https` URL, or hosted relative path, full width, in order. If the list is present but none of the URLs can be used, the card uses `cover_url`. Prose chapters omit this field and keep the small cover thumbnail. Kamikazee's cartoon list shows the cover thumbnail instead of every panel, because that archive has hundreds of chapters; the hosted reader page still shows every image from the media URLs. |

### Add a story

1. Append a series object to `data/series.json`.
2. Copy `series/boringbattlecry-x-articles/index.html` to `series/<id>/index.html`. Set `og:url` to `https://boringbattlecry.github.io/story-reader/series/<id>/` and leave the rest of the HTML unchanged. The folder name is the series id.

Add a chapter by appending an object to that series’ `chapters`. Reload; no other file needs to change.

Hosted pages for `boringbattlecry-x-articles` are generated with `python3 tools/build-hosted-chapters.py`. That script reads each original X Article through the public fxtwitter copy, stores the cover and inline images as WebP under `read/<chapter id>/images/`, and writes `read/<chapter id>/index.html`. After adding a chapter to that series, run the script so the new hosted page and the previous/next links stay in reading order.

Hosted pages for `wattpad-legyarn-the-girl-who-noticed` and `legyarn6480-little-hogwarts-adventures` are generated with `python3 tools/build-legyarn-hosted-chapters.py`. That script reads each Wattpad chapter from the public storytext copy, stores chapter covers and inline pictures locally as WebP, and reads each comic post through the public fxtwitter copy so the comic images can be stored in reading order. After adding a chapter to either series, run the script so the new hosted page and the previous/next links stay in reading order.

Hosted pages for `wattpad-nomoontwo-draconia-malfoy-and-the-boy-who-said-no` are generated with `python3 tools/build-peterc-hosted-chapters.py`. That script reads each staged Wattpad chapter, stores chapter covers and inline pictures locally, and writes `read/<chapter id>/index.html`. After adding a chapter to that series, run the script so the new hosted page and the previous/next links stay in reading order.

Hosted pages for `gremfoid-gremfoids-cartoons` are generated with `python3 tools/build-gremfoid-hosted-chapters.py`. That script reads each cartoon post through the public fxtwitter copy, stores the cartoon image as WebP under `read/<chapter id>/images/`, and writes `read/<chapter id>/index.html`. After adding a chapter to that series, run the script so the new hosted page and the previous/next links stay in reading order.

Hosted pages for `kamikazeeai-art-cartoons` are generated with `python3 tools/build-kamikazee-hosted-chapters.py`. Images for this series are hosted in BoringBattlecry/story-reader-media at the same relative path (`read/<chapter id>/images/<file>.webp`) and referenced by absolute URL `https://boringbattlecry.github.io/story-reader-media/...`. After adding a chapter to that series, commit the image files to the media repo first and wait until those URLs are live, then run the script so the new hosted page and the previous/next links stay in reading order. Point the script at a local media checkout with `--media-root` or `STORY_READER_MEDIA_ROOT` when copying new source files.

Hosted pages for the members-only section are password-protected. Each reading page stores only AES-256-GCM ciphertext and asks for the password through `assets/locked.js`. The public catalog does not list those series, and the front page shows only a Login button until the password is entered.

Hosted pages for Eol Mittnacht's `eolmittnacht-ronsy` series and for the Wattpad and dual X/Wattpad series from LazAndLaffi, Mathias, Outlauzhe, Reynn Diavolos, Gaia, Tintillor, Fiction, Kanzaki Nami, Gregory Lemon, Hulk7d3, and Lucky_Guy were imported from a staged local-reader bundle. Each chapter lives at `read/<chapter id>/index.html`, with local WebP covers and inline pictures. Dual X/Wattpad chapters keep both the original X link and the Wattpad mirror.

Hosted pages for the remaining cataloged authors — DK, Cliff Cosmic, Nate, Veydrick, Sketchie, NomdyPlume, David Ford, Sensurround Q. Catgirl, QXR Game Master, and Stories for the Road — were imported the same way. Those 30 series keep their original outbound links, and each chapter now also has a local `read/<chapter id>/` page.
